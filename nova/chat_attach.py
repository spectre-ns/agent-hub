"""Records and pages a person attaches to a message in a chat: ``@`` (or ``[[``) in the message box picks one.

What the message keeps is the ref and nothing else: a ``attached`` part (``{"kind": "attached", "ref": "Type/id"}``, with
``why`` when it was not added). Never a copy of the record's words. The words are read each time the agent answers, as
the agent, by the way the chat's own ``read`` tool reads (``Chat._look``: both members must reach the record and have its
read tool, the agent's reading is redacted for the person too, an agent's kept words written after it read outside ones
are framed as untrusted, and the result is cut to the same room), so a record that changed, or one either member may no
longer read, is given as it is now. A ref that is refused, or is not there, is a plain note in the agent's context
instead, and the chat tells the person it was not added.

Every agent is given an attachment only under the rule its own lookup tools have, and no agent gains a tool or a write: a
web agent only answers, as before, and an agent that answers from documents is given no record. Each read is
written as a tool's read is (``mcp.called``, ``chat.records_read``, the chat's ``resources``), ids and counts, never words.

In the model's conversation the words go with the person's message that attached them (:meth:`Chat._fit` counts them with
it): whole while they fit; an earlier turn's become a one-line stand-in, as earlier tool results do; this turn's are cut
only when they alone overflow the window.
"""

from __future__ import annotations

from .hub import HubError
from .mcp import Refused

KIND = "attached"
MAX_ATTACH = 8          # records or pages attached to one message
HOW = "attached"        # how the chat's ``resources`` say the record was used
TOOL = "attach"         # what ``chat.records_read`` says read it
CUT = " ... (cut to fit the model's context window: ask for less)"
MIN_KEPT = 400          # of an attachment, at the least, when this turn's are cut to fit


def refs_of(parts) -> list[str]:
    """The refs a message's parts attach, in order."""
    return [p["ref"] for p in parts or () if isinstance(p, dict) and p.get("kind") == KIND and isinstance(p.get("ref"), str)]


def block(a: dict, who: str) -> str:
    """One attachment as the model is given it, after the person's words."""
    if a.get("note"):
        return f"[Not attached: {a['note']}]"
    if a["text"].startswith("(earlier: "):  # not repeated: it says so, and how to read it again
        return a["text"]
    ref = a["ref"]
    return f"[Attached by {who}: {ref}]\n{a['text']}\n[End of attached {ref}]"


def standin(a: dict) -> str:
    """What an earlier turn's attachment is put as when it is not repeated: what it was and how to get it again."""
    name = f"{a['key']} ({a['ref']})" if a.get("key") else a["ref"]
    return f"(earlier: attached {name} — call read again if you need it)"


def size(items: list[dict]) -> int:
    """The characters a message's attachments are about to cost the model."""
    return sum(len(a.get("text") or a.get("note") or "") + 80 for a in items)


def cut(items: list[dict], over: int) -> bool:
    """Cut this turn's attachments by about ``over`` characters, the longest first, each left with at least ``MIN_KEPT``
    and a note that it was cut. Returns whether anything was cut."""
    have = [a for a in items if a.get("text") and len(a["text"]) > MIN_KEPT]
    if over <= 0 or not have:
        return False

    def removed(k: int) -> int:
        return sum(max(0, len(a["text"]) - k) for a in have)
    keep = MIN_KEPT
    if removed(MIN_KEPT) > over:  # the most each may keep so that at least ``over`` comes off
        lo, hi = MIN_KEPT, max(len(a["text"]) for a in have)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if removed(mid) >= over:
                lo = mid
            else:
                hi = mid - 1
        keep = lo
    for a in have:
        if len(a["text"]) > keep:
            a["text"] = a["text"][:keep - len(CUT)] + CUT
    return True


class Attachments:
    """What one answer reads of the records its person attached, once for each record however many calls the model makes
    in it (and however many messages attached it). ``bind`` is given what each call has: who, the offer, the room."""

    def __init__(self, chat, cid: str, cause: int):
        self.chat, self.cid, self.cause = chat, cid, cause
        self.person = self.agent = self.offer = None
        self.room = 0
        self.known: dict[str, dict] = {}

    def bind(self, person: dict, agent: dict, offer, room: int) -> None:
        self.person, self.agent, self.offer, self.room = person, agent, offer, room

    def items(self, parts) -> list[dict]:
        """One entry for each ref the parts attach: ``{"ref", "key", "text"}`` (the record as the read tool gives it) or
        ``{"ref", "note"}`` (why it is not given)."""
        return [dict(self._one(r)) for r in dict.fromkeys(refs_of(parts))]

    def _one(self, raw: str) -> dict:
        got = self.known.get(raw)
        if got is None:
            got = self.known[raw] = self._read(raw)
        return got

    def _read(self, raw: str) -> dict:
        from .chat import _cut
        chat, person, agent = self.chat, self.person, self.agent
        ref = chat.hub.resolve_ref(raw)
        if not ref:
            return {"ref": raw, "note": f"there is no {raw}"}
        try:
            why = chat.attachable(person, agent, self.offer, ref)
            if why:
                chat._reach(person, agent, ref)  # on the track as any refusal of the read tool is
                return {"ref": ref, "note": why}
            seq, body, summary = chat._look(person, agent, self.offer, self.cid, ref, self.cause)
        except (HubError, Refused) as exc:
            return {"ref": ref, "note": chat._told(exc)["body"]}
        chat._used(self.cid, ref, HOW, seq)
        chat._reads(person, agent, self.cid, TOOL, [ref], seq)
        return {"ref": ref, "key": summary.get("key") or "", "text": _cut(body, self.room)}


def counts(parts) -> dict:
    """What the track says of a message's attachments: how many were added and how many were not."""
    mine = [p for p in parts or () if isinstance(p, dict) and p.get("kind") == KIND]
    return {"attached": sum(1 for p in mine if not p.get("why")), "not_added": sum(1 for p in mine if p.get("why"))} \
        if mine else {}
