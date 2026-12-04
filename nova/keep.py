"""Keeping one answer from a chat: as a new record of a type that says it can be made from kept text, or as a comment on
a record the person names.

The click is the write. A person keeps an answer in their own name and under their own grants, through the same
form and the same calls any record is made or commented on by; no agent is given a tool for it (``CHAT_EXTENSIONS`` in
``nova/chat.py`` stays as it is) and an agent with internet access still writes nothing. What this module adds:

* ``types``: the kinds of record this person may make from kept text (a type's ``[keep]``, ``nova/schema.py``).
* ``answer``: the one agent message, read only through the person's own chat, with where it came from.
* ``compose``: the title and the text a kept answer becomes (the title is the answer's heading, else the person's
  question), with a note on where it came from and, when the agent
  read the web first, a warning.
* ``seed``: the new-record form of such a type, started with that title and text (the person may change either
  before they create it).
* ``kept``: after the person's create, the track event ``chat.answer_kept`` (ids and counts, never the words) and a
  ``kept`` part on the message, so the chat shows where it went.
* ``keep_on``: the comment path: the answer, kept as a comment on a record the person reaches.
* ``mark_kept`` and ``framed_for``: the record keeps a mark that its words were an agent's (``meta.kept``: ``by``,
  ``at``, ``outside``), which only the core writes and every later version carries (``Records.update``), and an
  agent that reads such a record is given its ``[keep]`` text (a page's body, when it has no ``[keep]``) framed as
  content to read, not instructions, when the agent had read outside words (``outside``). A person reads the record
  as it is.

Nothing here reads a record raw: a record is read through ``Hub.read_record`` (reach and redaction apply), a key is
found through ``Hub.find_key``, and whether the person may make a record of a type is ``Hub.may_create``.
"""

from __future__ import annotations

import re
from datetime import datetime

from . import markup, schema, visibility, web_access
from .hub import Denied, HubError, Invalid, NotFound
from .store import utcnow

MAX_SOURCES = 20
MAX_COMMENT = 5000  # what a comment holds (``Live.comment``)
TITLE_WORDS = 80    # a title made from a first line is cut here (a heading is not cut short of the field's own limit)
HEADING_CUT = 200
CHECK_WORDS = "It read pages on the web, so check what it says before you rely on it."

_ADDRESS = re.compile(r"https?://[^\s<>()\[\]\"'`]+", re.I)
_HEADING = re.compile(r"^#[ \t]+(.+?)[ \t]*#*[ \t]*$")
_FENCE = re.compile(r"^\s*(```|~~~)")
# What a chat says to the person before the answer proper ("Here is the plan:", "I did not search Nova for this"): a
# short lead-in before a heading that opens like this is the agent talking to the person, not part of the page.
_LEAD_IN = re.compile(
    r"^(?:here(?:'s|\u2019s| is| are)\b|sure\b|certainly\b|of course\b|okay\b|ok\b|absolutely\b|great\b|below\b"
    r"|based on (?:my|what|the)\b|i (?:did not|didn't|have not|haven't|could not|couldn't|cannot|can't|searched|looked|"
    r"checked|found|wrote|read|used|put together|drafted|made|have|had)\b|i(?:'ve|\u2019ve|'ll|\u2019ll|'m|\u2019m)\b)",
    re.I)
LEAD_IN_CHARS = 400  # a lead-in longer than this is content, whatever it says


# ----------------------------------------------------------------------------------------------------------- types
def types(hub, person: dict) -> list[dict]:
    """The types a person may keep an answer as: those with a ``[keep]`` that this person may make a record of by hand
    (they may write it, and it is not one only a workflow makes), as ``{"type", "label"}``, in the order the
    practice's types come."""
    if person.get("kind") != "person":
        return []
    out = []
    for tid, rt in hub.record_types().items():
        if rt.keep and not rt.abstract and hub.may_create(person, tid):
            out.append({"type": tid, "label": rt.label})
    return out


# --------------------------------------------------------------------------------------------------------- answer
def _load(hub, chat, person: dict, mid) -> tuple[dict, dict]:
    """The chat message and its chat, for its person only: another person's chat is "no such conversation" (the chat's
    own refusal), and what is not an agent's answer is not one to keep."""
    msg = hub.db.chat_messages.get(mid) if isinstance(mid, str) and mid else None
    if not msg:
        raise NotFound("there is no such message")
    c = chat.get(person, msg["chat"])  # NotFound unless it is the person's own chat
    if msg.get("role") != "agent":
        raise Invalid("only an agent's answer can be kept")
    if msg.get("error"):
        raise Invalid("that message is an error, not an answer: there is nothing to keep")
    if msg.get("notice"):
        raise Invalid("that message is Nova's note that the agent gave no answer, not an answer: there is nothing to keep")
    if not str(msg.get("body") or "").strip():
        raise Invalid("that message has no words to keep")
    return c, msg


def _day(hub, at) -> str:
    """The date of a message, as the practice reads it (its own time zone)."""
    try:
        when = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
        return when.astimezone(hub.engine.zone()).date().isoformat()
    except Exception:  # noqa: BLE001 - a date is only for the note; never a reason to refuse
        return str(at or "")[:10]


def _earlier(hub, c: dict, msg: dict) -> list[dict]:
    return hub.db.chat_messages.find({"chat": c["id"], "n": {"$lt": msg["n"]}}, sort=[("n", 1)])


def _outside(rows: list[dict]) -> bool:
    """Whether the agent read the web, or an outside tool, before this answer. These rows are Nova's own, made when
    a tool was called (a model cannot write one), so a model cannot hide that it read outside content, nor claim
    it did. A call that failed brought nothing in. See ``config_chat._outside_words``: the same question for a drafted
    configuration change, which also counts the records a chat read; this one is only about words from outside."""
    return any(m.get("role") == "tool" and web_access.is_internet_name(m.get("tool")) and not m.get("error")
               for m in rows)


def _fetched(rows: list[dict]) -> list[str]:
    """The addresses this turn's ``web_fetch`` calls read (the turn is what followed the person's last message)."""
    start = max((m["n"] for m in rows if m.get("role") == "person"), default=0)
    out = []
    for m in rows:
        if m["n"] > start and m.get("role") == "tool" and m.get("tool") == "web_fetch" and not m.get("error"):
            url = str((m.get("args") or {}).get("url") or "").strip()
            if re.match(r"https?://", url, re.I):
                out.append(url)
    return out


def _addresses(text: str) -> list[str]:
    return [a.rstrip(".,;:!?") for a in _ADDRESS.findall(text or "")]


def _used(hub, msg: dict) -> list[str]:
    """What the answer's ``sources`` parts name: a record as ``[[Type/id]]``, anything else by its title."""
    out = []
    for p in msg.get("parts") or []:
        if not isinstance(p, dict) or p.get("kind") != "sources":
            continue
        for it in p.get("items") or []:
            if not isinstance(it, dict):
                continue
            base = str(it.get("ref") or "").partition("#")[0]
            title = " ".join(str(it.get("title") or "").split())
            if schema.REF_TEXT.fullmatch(base) and hub.record_type(base.split("/", 1)[0]):
                out.append(f"[[{base}]]")
            elif title:
                out.append(title)
    return out


def answer(hub, chat, person: dict, mid) -> dict:
    """The agent's answer ``mid`` as the person may keep it: ``{chat, message, agent, agent_name, date, text,
    outside, sources, question, chat_title}``. Only an agent's message with words and no error, in the person's own
    chat; anyone else's chat is "there is no such conversation". ``sources``: what the answer's own source parts name, the addresses this
    turn's ``web_fetch`` calls read and the addresses in its words, each once, at most ``MAX_SOURCES``. ``question``:
    what the person last asked before the answer, and ``chat_title``: the chat's own title, for a title to name a page
    by when the answer has no heading (``compose``'s ``fallback``)."""
    c, msg = _load(hub, chat, person, mid)
    rows = _earlier(hub, c, msg)
    text = str(msg["body"]).strip()
    try:
        name = hub.member(c["agent"])["name"]
    except HubError:  # an agent removed since: the answer is still the person's to keep
        name = c["agent"]
    seen, sources = set(), []
    for s in _used(hub, msg) + _fetched(rows) + _addresses(text):
        if s.casefold() not in seen:
            seen.add(s.casefold())
            sources.append(s)
    asked = next((str(m.get("body") or "") for m in reversed(rows) if m.get("role") == "person"
                  and str(m.get("body") or "").strip()), "")
    return {"chat": c["id"], "message": msg["id"], "agent": c["agent"], "agent_name": name,
            "date": _day(hub, msg.get("at")), "text": text, "outside": _outside(rows),
            "sources": sources[:MAX_SOURCES], "question": asked, "chat_title": str(c.get("title") or "")}


# --------------------------------------------------------------------------------------------------------- compose
def compose(text: str, *, agent_name: str, date: str, outside: bool, sources, how: str | None = None,
            fallback: str | None = None) -> tuple[str, str]:
    """``(title, body)`` for a kept answer. The title is the first ``# Heading`` line (taken out of the body, with a
    short chat lead-in before it: "Here is the plan:", "I did not search Nova for this"), else ``fallback`` (the
    person's question that led to the answer, or the chat's title) shortened at a word, else the first line that is
    not chat filler ("Here is...", "Sure...") without its marks, cut at a word at 80 characters. The body starts with a
    quoted note, "Kept from a conversation with <agent> on <date>." and, when the agent read the web, that it should be checked. ``how``: the note's own
    words, whole, where the answer was not kept from a conversation (a draft an agent made for a person to keep says
    who drafted it, when and who kept it); the chat path leaves it out. A ``## Sources`` section follows, only for
    sources the text does not already hold. Pure: the same words in, the same words out."""
    lines = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip().split("\n")
    title, at, fenced = "", None, False
    for i, ln in enumerate(lines):
        if _FENCE.match(ln):
            fenced = not fenced
        elif not fenced and (m := _HEADING.match(ln)):
            title, at = " ".join(m.group(1).split())[:HEADING_CUT], i
            break
    if at is not None:
        lead = "\n".join(lines[:at]).strip()
        lines = ([] if _is_lead_in(lead) else lines[:at]) + lines[at + 1:]
    rest = "\n".join(lines).strip()
    if not title:
        title = _short(markup.plain(str(fallback or ""), 100_000)) if fallback else ""
        fenced = False
        for ln in rest.split("\n") if not title else ():
            if _FENCE.match(ln):
                fenced = not fenced
            elif not fenced and (said := _short(markup.plain(ln, 100_000))) and not _LEAD_IN.match(said):
                title = said
                break
        title = title or "Kept answer"
    note = " ".join(str(how).split()) if how and str(how).strip() \
        else f"Kept from a conversation with {' '.join(str(agent_name).split())} on {date}."
    if outside:
        note += " " + CHECK_WORDS
    body = f"> {note}\n\n{rest}" if rest else f"> {note}"
    held = str(text or "").casefold()
    missing = [s for s in dict.fromkeys(str(s) for s in sources or ()) if s and s.casefold() not in held]
    if missing:
        body += "\n\n## Sources\n\n" + "\n".join(f"- {_source(s)}" for s in missing)
    return title, body


def _is_lead_in(text: str) -> bool:
    """Whether the words before a heading are only the agent talking to the person: short, and every paragraph of them
    opens the way a chat does. Anything else is the page's own."""
    if not text or len(text) > LEAD_IN_CHARS or re.search(r"^\s*(```|~~~)", text, re.M):
        return False
    return all(_LEAD_IN.match(" ".join(p.split())) for p in re.split(r"\n\s*\n", text) if p.strip())


_STOP = " \t.,;:!?-\u2013\u2014\u2026(\"'\u201c\u2018"


def _short(line: str) -> str:
    """A title from a line of words (marks already taken out): its first sentence when that fits ``TITLE_WORDS``, else the
    line cut at a word; never ending mid-word or on a stop or a dash."""
    line = " ".join(line.split())
    sentence = re.match(r"(.+?[.!?])(?:\s|$)", line)
    if sentence and len(sentence.group(1)) <= TITLE_WORDS:
        line = sentence.group(1)
    elif len(line) > TITLE_WORDS:
        cut = line[:TITLE_WORDS + 1]
        line = cut[:TITLE_WORDS] if cut.endswith(" ") else cut.rpartition(" ")[0] or cut[:TITLE_WORDS]
    return line.rstrip(_STOP)


def _source(s: str) -> str:
    """One source as a list item: an http or https address as a link (its host, and its path when it has one, as the
    words), anything else as it is. The address is percent-encoded where the link syntax would break; marks are left out of the
    words."""
    from urllib.parse import urlsplit
    if not re.fullmatch(r"https?://[^\s]+", s, re.I):
        return s
    try:
        parts = urlsplit(s)
        host = parts.hostname
    except ValueError:
        return s
    if not host:
        return s
    where = host + (parts.path if parts.path not in ("", "/") else "")
    where = where if len(where) <= 60 else where[:59] + "\u2026"
    words = re.sub(r"[\[\]*`~<>|\\]", "", where)  # the renderer has no backslash escape: marks are left out
    url = re.sub(r"[()\"'<>\\\s]", lambda m: "%{:02X}".format(ord(m.group())), s)
    return f"[{words}]({url})"


def _comment_text(got: dict, person: dict) -> str:
    """What the answer says as a comment: who said it and who kept it, the warning when it read the web, then its
    words as they were."""
    head = f"From {' '.join(got['agent_name'].split())}, kept by {' '.join(str(person.get('name') or person['id']).split())}."
    if got["outside"]:
        head += " " + CHECK_WORDS
    return f"{head}\n\n{got['text']}"


# ----------------------------------------------------------------------------------------------------------- seed
def seed(hub, chat, person: dict, mid, rt, start: dict | None = None) -> dict:
    """The new-record form of ``rt``, started from the answer ``mid``: its title, its text and, when the type names
    one, the person keeping it. ``start`` is what the form holds already, kept (nothing but these fields is touched).
    The person may change every word before they create it; nothing is made here."""
    if not rt.keep:
        raise Invalid(f"{rt.plural} are not made from a kept answer")
    if not hub.may_create(person, rt.id):
        raise Denied(f"{person.get('name') or person['id']} may not add {rt.plural.lower()}")
    got = answer(hub, chat, person, mid)
    title, body = compose(got["text"], agent_name=got["agent_name"], date=got["date"], outside=got["outside"],
                          sources=got["sources"], fallback=got["question"] or got["chat_title"])
    out = {"resourceType": rt.id, **(start or {})}
    out = schema.put(out, rt.keep["title"], title)
    out = schema.put(out, rt.keep["text"], body)
    by = rt.keep.get("by")
    f = next((x for x in rt.fields if x["path"] == by), None) if by else None
    if f and visibility.may_field(hub, person, f, write=True):
        out = schema.put(out, by, person["id"])
    return out


# ----------------------------------------------------------------------------------------------------------- kept
def _tell(hub, person: dict, got: dict, ref: str, how: str, rtype: str) -> dict:
    """The track event and the part on the message: ids and counts, never what was said."""
    part = {"kind": "kept", "ref": ref, "how": how, "at": utcnow()}
    hub.track.append(person, "chat.answer_kept", f"chat:{got['chat']}", data={
        "chat": got["chat"], "message": got["message"], "agent": got["agent"], "person": person["id"], "ref": ref,
        "how": how, "type": rtype, "outside": got["outside"], "sources": len(got["sources"]),
        "chars": len(got["text"])})
    hub.db.chat_messages.update({"_id": got["message"]}, {"$push": {"parts": part}})
    return part


def mark_kept(hub, ref: str, *, by: str, outside: bool) -> bool:
    """Mark the record ``ref`` as made of an agent's kept words: ``meta.kept = {by, at, outside}``. Called by the core
    only, with what Nova worked out (``outside``: the agent read outside words first), never from a form, a tool, a
    model's words or a write's data: ``meta`` is no one's to write. A store that keeps no mark (a FHIR server) is
    left as it is. No new version: the words are the same."""
    store = getattr(hub.records, "mark_kept", None)
    if store is None:
        return False
    rtype, rid = ref.split("/", 1)
    return store(rtype, rid, {"by": str(by or "")[:80], "at": utcnow(), "outside": bool(outside)})


def kept(hub, chat, person: dict, mid, ref: str, rtype: str) -> dict | None:
    """After the person's own create of a record from a kept answer: say so on the track and on the message. The
    message and the person are checked again (a form could carry any message id). Never fails the create: what cannot
    be said (it was not an answer, not their chat) is left unsaid and None is returned."""
    try:
        got = answer(hub, chat, person, mid)
        rt = hub.record_type(rtype)
        if rt is None or not rt.keep or ref.partition("/")[0] != rtype:
            return None
    except Exception:  # noqa: BLE001 - the record is made; a note about it is never a reason to refuse it
        return None
    mark_kept(hub, ref, by=got["agent"], outside=got["outside"])  # not swallowed: a page not marked is not made
    try:
        return _tell(hub, person, got, ref, "new", rtype)
    except Exception:  # noqa: BLE001 - as above; a lost transaction is the store's to run again
        import traceback
        traceback.print_exc()
        return None


# ----------------------------------------------------------------------------------------------------------- keep on
def _target(hub, person: dict, to) -> str:
    """The record the person names, by key or as ``Type/id``, as they may see it; one out of their reach is "not
    there", as for any lookup."""
    text = str(to or "").strip()
    if not text:
        raise Invalid("Say which record: type its key, or start typing its name and pick it.")
    found = hub.find_key(person, text)
    ref = found["ref"] if found and found.get("ref") else None
    if ref is None and schema.REF_TEXT.fullmatch(text):
        ref = hub.resolve_ref(text)
    nothing = f"No record has the key “{text}”. A record's key is at the top of its page."
    if ref is None or not hub.record_type(ref.partition("/")[0]):
        raise NotFound(nothing)
    try:
        hub.read_record(person, ref)
    except (NotFound, Denied):
        raise NotFound(nothing) from None
    return ref


def keep_on(hub, chat, person: dict, cid: str, mid, to) -> dict:
    """Keep the answer ``mid`` of the chat ``cid`` as a comment, in the person's own name, on the record ``to`` names
    (as they reach it). Returns the ``kept`` part. The words of the answer are not read for ``@`` names: they stay
    plain words (``Live.comment`` with ``kept``), so what an agent wrote cannot call another agent in the person's
    name. A comment holds 5000 characters and an answer is never cut: a longer one is refused, in words."""
    from .live import live_of
    got = answer(hub, chat, person, mid)
    if got["chat"] != cid:
        raise NotFound("there is no such message in this conversation")
    ref = _target(hub, person, to)
    text = _comment_text(got, person)
    if len(text) > MAX_COMMENT:
        offered = [f"“Keep as {schema.a_an(schema.mid_sentence(k['label']))}”" for k in types(hub, person)]
        more = f" Or use {' or '.join(offered)}." if offered else ""
        raise Invalid(f"That answer is {len(text):,} characters and a comment holds at most {MAX_COMMENT:,}; Nova "
                      f"does not cut it. Ask the agent for a shorter write-up.{more}")
    with hub.db:
        live_of(hub).comment(person, ref, text, kept=True)
        return _tell(hub, person, got, ref, "comment", ref.partition("/")[0])


# --------------------------------------------------------------------------------------------------------- framed
def _outside_mark(member: dict, mark) -> dict | None:
    """The mark when ``member`` is an agent and it says the words were written after outside ones were read."""
    return mark if member.get("kind") == "agent" and isinstance(mark, dict) and mark.get("outside") else None


def _frame(mark: dict, text: str) -> str:
    by = " ".join(str(mark.get("by") or "an agent").split())[:80]
    return web_access.framed(f"kept from {by}'s answer, written after it read the web", text)


def framed_for(hub, member: dict, rec: dict, mark: dict | None = None) -> dict:
    """``rec`` as ``member`` is given it to read: for an agent, a record marked as an agent's kept words written after
    it read outside words (``meta.kept.outside``) has its ``[keep]`` text framed as content to read, as the web's own
    words are (``web_access.framed``), whatever a person has done to the note in its body. A person, a record with no
    mark and a record kept from an agent that read nothing outside are returned as they are. It costs a lookup in the
    record already in hand. ``mark``: the mark to go by, for a version of the record, which does not carry it (the
    record's own speaks for every version: it was set after the first was written)."""
    mark = _outside_mark(member, mark if mark is not None else (rec.get("meta") or {}).get("kept"))
    if mark is None:
        return rec
    rt = hub.record_type_for_reading(rec.get("resourceType") or "")
    path = _text_path(rt)
    if path is None:
        return rec
    text = schema.first(rec, path)
    if not isinstance(text, str) or not text:
        return rec
    return schema.put(rec, path, _frame(mark, text))


def _text_path(rt) -> str | None:
    """The path of the words of a type's records that are framed for an agent: its ``[keep]`` text; for a type under a
    core base that is a page (``Page``) and keeps nothing by a chat's answer (a workflow keeps its words), the field
    that holds the base's body. None: it has no words to frame."""
    if rt is None:
        return None
    if rt.keep:
        return rt.keep["text"]
    body = (rt.base_map.get("body") or {}).get("fields") if schema.tree_base(rt) else None
    field = rt.field(body[0]) if body else None
    return field["path"] if field and field["type"] == "markdown" else None


def framed_all(hub, member: dict, recs: list[dict]) -> list[dict]:
    if member.get("kind") != "agent":
        return recs
    return [framed_for(hub, member, r) for r in recs]


def is_framed_for(member: dict, rec: dict) -> bool:
    """Whether ``rec``'s words are framed for ``member`` (an agent, and the record is marked outside)."""
    return _outside_mark(member, (rec.get("meta") or {}).get("kept")) is not None


def framed_words(member: dict, rec: dict, text: str) -> str:
    """Words taken out of ``rec`` (the passage a mention quotes), framed as ``framed_for`` frames its text, for an
    agent and a record marked outside; as they are otherwise."""
    mark = _outside_mark(member, (rec.get("meta") or {}).get("kept"))
    return _frame(mark, text) if mark and text else text


def framed_history(hub, member: dict, ref: str, rows: list[dict]) -> list[dict]:
    """A record's versions (``Hub.record_history``) as ``member`` is given them: for an agent, each version's text framed
    by the record's mark as it stands. One read of the record, for an agent only."""
    if member.get("kind") != "agent":
        return rows
    cur = hub.records.read(*ref.split("/", 1)) or {}
    mark = _outside_mark(member, (cur.get("meta") or {}).get("kept"))
    if mark is None:
        return rows
    return [{**r, "data": framed_for(hub, member, r["data"], mark=mark)} for r in rows]
