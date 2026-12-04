"""Talking to an agent: a conversation between one person and one agent, about no one record.

A person opens a chat with an agent (any active agent whose sponsor is active) and asks it things in their own words.
The agent answers with its profile's model, and may use a small fixed set of tools: find a record by its key, search
a type, read a record, describe a type, make, change or move a record, and start a workflow. Each one is the agent's
own MCP tool for that type or workflow (:func:`nova.mcp.run_tool`), run as the agent: its grants, its approved
profile (``direct_writes``: a record only at its start, and no move), the lifecycle's ``by`` and the moves that put
something into force (never an agent's) apply as they do over MCP, and a workflow it starts gives its steps to
whoever they name, under the usual risk tiers and reviews. Nothing here signs or approves.

Both members: in a chat the agent reaches a record only when the person may too (:meth:`Chat.may_reach`). A type, a
workflow or a move is offered only when both members' tool lists have it; a call on a record a subject's directive
keeps from the person is refused before it is made; a write sets only fields both may write; what comes back is
redacted for the person as well, and a search hit the person would not find is dropped. The model sees only what
both may see.

An agent the pack gives internet access (``nova/web_access.py``, a web agent) is given the read tools and, only when the
server allows it too, ``web_search``, ``web_fetch`` and the tools of the outside MCP servers approved for it; never a
write. What those bring back is framed as untrusted, and each call is on the track (``agent.internet``). No other agent
is given an internet tool.

A chat is its person's: nobody else reads it. It keeps which records it used (``resources``: listed, read, created,
updated, moved or started), and the track has each step: ``chat.started`` and ``chat.asked`` (the person), each tool
as ``mcp.called`` with how ``chat``, caused by the question it answers, and ``chat.answered`` or ``chat.failed`` (the
agent). Chat events carry ids, never what was said.

The model is given the whole conversation (every message of the person's and the agent's and every tool's result, whole)
for as long as its context window holds it (:meth:`Chat._fit`); only when it would not fit are earlier tool results put
as one-line stand-ins, then the oldest messages left out (the person's first never), then this answer's own oldest
results. The chat keeps how much of the window the last call used (``context``: numbers, never words) for its meter.

How hard the agent's model thinks (``thinking_level``: low, medium, high or max) is the person's to choose for their chat,
between turns, among the levels its model takes and none above its profile's ``max_thinking``
(:meth:`Chat.set_thinking`); unchosen, the profile's ``thinking`` applies, else the model's own default. Each answer's
events say the level it was asked at.

An agent whose profile says ``settle`` keeps a research list in its own words and does not end a turn on an answer while a
question on it is open (:mod:`nova.settle`): it is asked to carry on, at most ``settle.ROUNDS`` times and only while it may
still call tools. Each message that holds a list carries a ``research`` part, which the chat page draws as progress.

A person may attach records and wiki pages to a message (``@`` or ``[[`` in the message box: ``nova/chat_attach.py``). The
message keeps only their refs, never their words; each time the agent answers, the ones both members may read are read as
the agent, the way its ``read`` tool reads them, and given to the model with the message (the same rule for every agent,
a web agent too: no agent gains a tool or a write). One that is refused or missing is a plain note to the agent, and the
chat tells the person it was not added. They count in what is fitted: an earlier turn's become stand-ins, this turn's are
cut only when they alone overflow.

A conversation is only itself: nothing carries over to another, and nothing said in one changes the agent. What an
agent is and may do changes only through its approved profile and skills.

The model's tool calls are data: a name from the list it was given, with arguments checked against that tool's schema.
Anything else goes back to the model as an error, and nothing is run.
"""

from __future__ import annotations

import bisect
import json
import os
import re
import secrets
import socket
import threading
import time

from . import chat_attach, mcp, settle, sources, visibility, web_access
from .db import utcnow
from .hub import Denied, HubError, Invalid, NotFound

MAX_CALLS = 100        # tool calls in one answer: a backstop against a model calling in a loop, not a budget
CONTEXT_MARGIN = 0.9   # of a model's window a request may fill (what is counted is an estimate)
TRIM_TO = 0.7          # of that, a conversation that would not fit is trimmed down to: the trim then stays put for many rounds
HOSTED_CHARS_PER_TOKEN = 2.5   # to estimate what Claude reads: its newer tokenizer takes 1 to 1.35 times the tokens
LOCAL_CHARS_PER_TOKEN = 2      # and a small local model's. A call's own usage (and a refusal for size) corrects both
LAST_ROUND = ("(No more tools are available for this answer: you have used all you may. Answer now, in words, from what "
              "you have already found, and say what you could not look up. Do not ask to use a tool.)")
LEFT_OUT = ("(Earlier messages of this conversation are left out here, to fit the model's context window. The "
            "person's first message is kept above.)")
RESULT_CHARS = 4000    # of one tool's result, for a model on the premises (a small local model's room)
HOSTED_RESULT_CHARS = 24000   # of one tool's result, for a model off the premises (a hosted model has room for more)
MAX_BODY = 4000        # of one message from the person
ARCHIVED = "This conversation is archived. Restore it to continue."
SEARCH_LIMIT = 25
BEAT_SECONDS = 60      # how often a turn being answered says so (a model has no time limit, so a turn may be long)
STALE_SECONDS = 300    # a turn another machine has not said it is answering for this long died with it

REF_TEXT = re.compile(r"[A-Z][A-Za-z0-9]*/[A-Za-z0-9_.-]+")
REF = {"type": "string", "pattern": r"^[A-Z][A-Za-z0-9]*/[A-Za-z0-9_.-]+$", "description": "the record, as Type/id"}
TEXT = {"type": "string", "maxLength": 500}
FIELDS = {"type": "object", "description": "the fields by name, as describe gives them"}
COMMENT = {"type": "string", "maxLength": 2000, "description": "why (kept with the version)"}
VERSION = {"type": "string", "description": "the version you read (from read): a change to another one is refused"}

# What other parts of Nova add to a chat (the one extension point: ``nova/config_chat.py`` and ``nova/sources.py`` each
# add one object). It has ``tools(chat, offer)`` (the tools this person is given in this chat), ``handles(name)`` (the
# names it owns, offered or not), ``prompt(chat, offer)`` (words for the system prompt) and ``run(chat, person, agent,
# offer, cid, tool, args, cause)``, and may have ``bad_args(chat, person, agent, cid, cause, name, args, why)``, told when a call
# to a tool it offered fails its schema. The chat checks the arguments of an offered tool against its schema before
# ``run``, as for any tool: ``run`` is given arguments that fit. A tool of an extension is a data call as any other:
# named from the list the model was given, run as the member; one it was not given reaches ``run`` with only its name
# and is refused there (and kept on the track if the extension must).
CHAT_EXTENSIONS: list = []
_RUNNING: set[str] = set()  # the chats this process is answering now
_LOCK = threading.Lock()
_NEWS = threading.Condition()  # told whenever a chat of this process has a new message or is free again
WAIT = 25.0


def _news() -> None:
    with _NEWS:
        _NEWS.notify_all()


class Offer:
    """What the person and the agent may both do: each of the agent's MCP tools that the person's list also has,
    by what it does (``("search", type)``, ``("start", workflow)``), with the person's own copy of it."""

    def __init__(self, hub, person: dict, agent: dict):
        self.person, self.agent = person, agent
        self.calls: dict[tuple, tuple[str, dict, dict]] = {}
        self.ts: dict[str, list[dict]] = {}
        # an agent with internet access (the pack lists it, and the server allows it) is given its internet tools; any
        # other agent none, ever. Its Nova tools are the reads (``mcp.tools``): it writes only its reply here.
        self.web: dict[str, dict] = {t["name"]: t for t in web_access.chat_tools(hub, agent)}
        self.pages: dict = {}  # the pages its web reads fetched (``web_access.run``), in memory: the turn gives its own
        for s in mcp.servers(hub):
            sid = s["id"]
            if s.get("unavailable"):
                continue
            mine = mcp.tools(hub, sid, agent)
            theirs = {t["_call"]: t for t in mcp.tools(hub, sid, person)}
            self.ts[sid] = mine
            for t in mine:
                if t["_call"] in theirs and t["_call"][0] in ("key", "search", "read", "create", "update", "move",
                                                              "start"):
                    self.calls.setdefault(t["_call"], (sid, t, theirs[t["_call"]]))

    def having(self, what: str) -> list[str]:
        return sorted(k[1] for k in self.calls if k[0] == what)

    def get(self, what: str, target, label: str) -> tuple[str, dict, dict]:
        got = self.calls.get((what, target))
        if got is None:
            raise Denied(f"you and the person you are talking with may not both {label}")
        return got


class Chat:
    def __init__(self, hub, gateway=None):
        self.hub = hub
        self._gateway = gateway

    @property
    def gateway(self):
        """The hub's models, unless this chat was given its own."""
        return self._gateway if self._gateway is not None else self.hub.models

    @property
    def db(self):
        return self.hub.db

    def room(self, spec) -> int:
        """How much of one tool's result the model ``spec`` is given: ``HOSTED_RESULT_CHARS`` for a model off the
        premises (``ModelGateway.external``), ``RESULT_CHARS`` for one here (and for one the gateway cannot place)."""
        external = getattr(self.gateway, "external", None)
        return HOSTED_RESULT_CHARS if spec and external is not None and external(spec) else RESULT_CHARS

    # ------------------------------------------------------------------------------------------------ who
    def _pair(self, person_id: str, agent_id: str) -> tuple[dict, dict]:
        """The person and the agent, both as they are now: each turn and each call asks again."""
        person, agent = self.hub.member(person_id), self.hub.member(agent_id)
        if person["kind"] != "person" or person["status"] != "active":
            raise Denied(f"{person['name']} is not an active person: only a person talks with an agent")
        if agent["kind"] != "agent" or agent["status"] != "active":
            raise Denied(f"{agent['name']} is not an active agent")
        if not self.hub.may_talk(person, agent):  # an agent made for some roles (``nova/sources.py``)
            raise Denied(f"{agent['name']} is not one you may talk with")
        sponsor = self.db.members.get(agent.get("sponsor") or "")
        if not sponsor or sponsor["kind"] != "person" or sponsor["status"] != "active":
            raise Denied(f"{agent['name']}'s sponsor is not active: it does nothing until it has one")
        return person, agent

    def agents(self, person: dict) -> list[dict]:
        """The agents this person may talk with."""
        out = []
        for a in self.hub.members("agent"):
            try:
                self._pair(person["id"], a["id"])
            except HubError:
                continue
            out.append({"id": a["id"], "name": a["name"], "title": a.get("title") or ""})
        return out

    def may_reach(self, person: dict, agent: dict, ref: str) -> bool:
        """Whether, in a chat between them, the agent may reach this record: both read its type, and no subject's
        directive keeps it from either (what each would otherwise read)."""
        rtype = ref.split("/", 1)[0]
        if self.hub.record_type_for_reading(rtype) is None:
            return False
        return all(self.hub.may_read(m, rtype) and not self.hub.kept_from(m, ref, reaching=True)
                   for m in (person, agent))

    def _reach(self, person, agent, ref: str) -> None:
        if not self.may_reach(person, agent, ref):
            self.hub.track.append(agent, "access.denied", ref, data={"relation": "reader", "what": "chat",
                                                                      "with": person["id"]})
            raise Denied(f"{ref} is not one you and {person['name']} may both read")

    def attachable(self, person: dict, agent: dict, offer: Offer, ref: str) -> str | None:
        """Why ``ref`` may not be attached to a message in a chat between them, or None when it may: the agent is given
        it only as its own ``read`` tool would give it (both may reach it, both tool lists read its type), and an agent that
        answers from documents is given no record at all."""
        if self.hub.is_document_agent(agent):
            return f"{agent['name']} answers from its documents only, so it is not given records"
        if not self.may_reach(person, agent, ref) or ("read", ref.split("/", 1)[0]) not in offer.calls:
            return f"{ref} is not one you and {person['name']} may both read"
        return None

    def _attached(self, person: dict, agent: dict, attach) -> list[dict]:
        """The ``attached`` parts for a message's refs: each ref once, in order, with ``why`` for one not added."""
        if attach in (None, [], ()):
            return []
        if not isinstance(attach, list) or any(not isinstance(a, str) for a in attach):
            raise Invalid("attach is a list of records, each as Type/id")
        bad = next((a for a in attach if not REF_TEXT.fullmatch(a.strip())), None)
        if bad is not None:
            raise Invalid(f"{bad.strip()[:60]!r} is not a record: attach one by its ref (Type/id)")
        offer, parts, seen = Offer(self.hub, person, agent), [], set()
        for raw in dict.fromkeys(a.strip() for a in attach):
            ref = self.hub.resolve_ref(raw)
            why = f"there is no {raw}" if not ref else self.attachable(person, agent, offer, ref)
            if (ref or raw) in seen:
                continue
            seen.add(ref or raw)
            parts.append({"kind": chat_attach.KIND, "ref": ref or raw, **({"why": why} if why else {})})
        if len(parts) > chat_attach.MAX_ATTACH:
            raise Invalid(f"at most {chat_attach.MAX_ATTACH} records or pages in one message")
        return parts

    # ------------------------------------------------------------------------------------------------ the chat
    def start(self, person: dict, agent_id: str) -> dict:
        person, agent = self._pair(person["id"], agent_id)
        now = utcnow()
        cid = "ch-" + secrets.token_hex(6)
        doc = {"_id": cid, "id": cid, "person": person["id"], "agent": agent["id"], "title": "", "at": now,
               "updated_at": now, "busy": None, "n": 0, "resources": [], "thinking_level": None, "context": None}
        self.db.chats.insert(doc)
        self.hub.track.append(person, "chat.started", f"chat:{cid}", data={"chat": cid, "agent": agent["id"]})
        return self._out(doc)

    def list(self, person: dict, limit: int = 50, archived: bool = False) -> list[dict]:
        """The person's conversations, the latest first: those they archived only with ``archived``."""
        if person.get("kind") != "person":
            return []
        flt = {"person": person["id"], "archived": {"$ne": None} if archived else None}
        return [self._out(c) for c in self.db.chats.find(flt, sort=[("updated_at", -1)], limit=limit)]

    def get(self, person: dict, cid: str) -> dict:
        """The chat, for its person only (anyone else is told there is none). A turn left unfinished by a hub that
        stopped is closed here, said so in the chat."""
        c = self.db.chats.get(cid) if isinstance(cid, str) else None
        if not c or c["person"] != person["id"] or person.get("kind") != "person":
            if c and person.get("kind") == "agent":  # an agent reads no one's chat: not a web agent's, nor any other's
                self.hub.track.append(person, "access.denied", f"chat:{cid}", data={"relation": "reader",
                                                                                    "what": "a conversation"})
            raise NotFound("there is no such conversation")
        if c.get("busy") and self._stale(cid, c["busy"]):
            if self.db.chats.update({"_id": cid, "busy": c["busy"]}, {"$set": {"busy": None, "thinking": None}}):
                self._add(cid, "agent", "My answer was cut off: Nova stopped while I was working on it. Please "
                                        "ask again.", error=True)
            c = self.db.chats.get(cid)
        return self._out(c)

    def wait(self, person: dict, cid: str, since: int, busy: bool, wait: float = WAIT, tick=None) -> dict:
        """The chat once it has a message after ``since``, or is no longer (or now) answering, or after ``wait``
        seconds: what a page waiting for the answer asks. A turn another process runs is seen within a second.
        With ``tick`` (that of the thinking the page has, 0 for none), thinking that has grown since is news too."""
        deadline = time.monotonic() + max(0.0, min(float(wait), WAIT))
        while True:
            c = self.get(person, cid)
            left = deadline - time.monotonic()
            now = (c["thinking"] or {}).get("tick") or 0
            if c["n"] > since or c["busy"] != busy or left <= 0 or (tick is not None and now != tick):
                return c
            with _NEWS:
                _NEWS.wait(min(left, 1.0))

    def messages(self, person: dict, cid: str, since: int = 0) -> list[dict]:
        self.get(person, cid)
        return [self._msg(m) for m in self.db.chat_messages.find({"chat": cid, "n": {"$gt": int(since)}},
                                                                 sort=[("n", 1)])]

    def archive(self, person: dict, cid: str) -> dict:
        """The person archives their own conversation: it leaves their list, and nothing of it is deleted (its
        messages, the changes drafted in it and the records its agent read are kept, for the practice). ``archived``
        says when and by whom; the track gains ``chat.archived`` (the chat, its person, how many messages). Only its
        person archives it (anyone else, an agent too, is told there is none), and not while its agent is answering."""
        c = self.get(person, cid)  # NotFound unless it is the person's own; a turn a stopped hub left is closed here
        if c["archived"]:
            return c

        def put() -> None:
            if not self.db.chats.update({"_id": cid, "person": person["id"], "busy": None, "archived": None},
                                        {"$set": {"archived": {"at": utcnow(), "by": person["id"]}}}):
                if (self.db.chats.get(cid) or {}).get("archived"):
                    return
                raise Invalid("Wait for the answer to finish, then archive the conversation.")
            self.hub.track.append(person, "chat.archived", f"chat:{cid}",
                                  data={"chat": cid, "person": person["id"], "messages": c["n"]})
        self.db.atomic(put)
        return self.get(person, cid)

    def restore(self, person: dict, cid: str) -> dict:
        """The person brings an archived conversation of their own back to their list (``chat.restored``)."""
        if self.get(person, cid)["archived"]:
            def put() -> None:
                if self.db.chats.update({"_id": cid, "person": person["id"], "archived": {"$ne": None}},
                                        {"$set": {"archived": None}}):
                    self.hub.track.append(person, "chat.restored", f"chat:{cid}",
                                          data={"chat": cid, "person": person["id"]})
            self.db.atomic(put)
        return self.get(person, cid)

    @staticmethod
    def _out(c: dict) -> dict:
        return {k: c.get(k) for k in ("id", "person", "agent", "title", "at", "updated_at", "n", "resources",
                                      "thinking_level", "archived", "context")} | {
            "busy": bool(c.get("busy")), "thinking": c.get("thinking") if c.get("busy") else None}

    @staticmethod
    def _msg(m: dict) -> dict:
        return {k: m.get(k) for k in ("id", "n", "role", "body", "tool", "args", "refs", "error", "at", "thinking",
                                      "parts", "notice")}

    def _stale(self, cid: str, busy: dict) -> bool:
        if cid in _RUNNING:
            return False
        if busy.get("host") != socket.gethostname():
            from datetime import datetime, timezone
            try:
                at = datetime.fromisoformat(str(busy.get("at")).replace("Z", "+00:00"))
            except ValueError:
                return True
            return (datetime.now(timezone.utc) - at).total_seconds() > STALE_SECONDS  # its beat stopped
        if busy.get("pid") == os.getpid():
            return True  # this process is not answering it: the thread that was is gone
        try:
            os.kill(int(busy.get("pid") or 0), 0)
        except (OSError, ValueError):
            return True
        return False

    def _add(self, cid: str, role: str, body: str, **extra) -> dict:
        c = self.db.chats.find_one_and_update({"_id": cid}, {"$inc": {"n": 1}, "$set": {"updated_at": utcnow()}})
        mid = "cm-" + secrets.token_hex(8)
        doc = {"_id": mid, "id": mid, "chat": cid, "n": c["n"], "role": role, "body": body, "at": utcnow(),
               **{k: v for k, v in extra.items() if v not in (None, [], False)}}
        self.db.chat_messages.insert(doc)
        _news()
        return self._msg(doc)

    def _used(self, cid: str, ref: str, how: str, seq: int) -> None:
        """A record the chat used, once for each way it used it."""
        self.db.chats.update({"_id": cid, "resources": {"$not": {"$elemMatch": {"ref": ref, "how": how}}}},
                             {"$push": {"resources": {"ref": ref, "how": how, "at": utcnow(), "seq": seq}}})

    def _reads(self, person: dict, agent: dict, cid: str, tool: str, refs: list[str], seq: int) -> None:
        """The records a chat's call showed its agent, on the track as ids (``chat.records_read``: the chat, its
        person, the tool, the refs; caused by the ``mcp.called``), so the practice can say what was read in it."""
        if refs:
            self.hub.track.append(agent, "chat.records_read", f"chat:{cid}", cause=seq,
                                  data={"chat": cid, "person": person["id"], "tool": tool, "refs": list(refs)})

    # ------------------------------------------------------------------------------------------------ a turn
    def ask(self, person: dict, cid: str, body: str, attach=None) -> tuple[dict, int]:
        """The person's message, stored, and the chat marked busy until the agent has answered: returns the message
        and its ``chat.asked`` event (what the answer's calls are caused by). One answer at a time in a chat.
        ``attach``: the refs (``Type/id``) of records and pages attached to it, at most ``MAX_ATTACH``; the message
        keeps them as ``attached`` parts (refs only), each saying ``why`` when it was not added."""
        c = self.get(person, cid)
        body = str(body or "").strip()
        if not body:
            raise Invalid("say something to the agent")
        if len(body) > MAX_BODY:
            raise Invalid(f"a message is at most {MAX_BODY} characters")
        if c["archived"]:
            raise Invalid(ARCHIVED)
        person, agent = self._pair(person["id"], c["agent"])
        parts = self._attached(person, agent, attach)
        busy = {"at": utcnow(), "host": socket.gethostname(), "pid": os.getpid()}
        with _LOCK:
            if not self.db.chats.update({"_id": cid, "busy": None, "archived": None}, {"$set": {"busy": busy}}):
                if (self.db.chats.get(cid) or {}).get("archived"):
                    raise Invalid(ARCHIVED)
                raise Invalid(f"{agent['name']} is still answering: wait for it")
            _RUNNING.add(cid)
        try:
            if not c["title"]:
                self.db.chats.set(cid, {"title": " ".join(body.split())[:80]})
            msg = self._add(cid, "person", body, parts=parts)
            seq = self.hub.track.append(person, "chat.asked", f"chat:{cid}",
                                        data={"chat": cid, "agent": agent["id"], "message": msg["id"],
                                              **chat_attach.counts(parts)})
        except BaseException:
            self._idle(cid)
            raise
        return msg, seq

    def say(self, person: dict, cid: str, body: str, attach=None) -> dict:
        """Ask and wait for the answer: the agent's last message."""
        _, seq = self.ask(person, cid, body, attach)
        return self.answer(person["id"], cid, seq)

    # ------------------------------------------------------------------------------------------------ how hard it thinks
    def thinking_choices(self, agent: dict) -> dict:
        """What a person may choose for how hard the agent's model thinks in a chat: ``levels`` (those its model takes,
        none above its profile's ``max_thinking``: none at all when the model has no thinking setting), ``labels``
        (Ollama's are Off and On), ``cap``, and ``default``: the profile's ``thinking`` (None: the model's own)."""
        from .models import THINKING_LEVELS
        profile = agent.get("profile") or {}
        levels_of = getattr(self.gateway, "thinking_levels", None)
        takes = tuple(levels_of(profile.get("model") or "standin")) if levels_of else ()
        cap = profile.get("max_thinking") if profile.get("max_thinking") in THINKING_LEVELS else None
        top = THINKING_LEVELS.index(cap) if cap else len(THINKING_LEVELS)
        on_off = takes == ("low", "medium")  # thinking is on or off: high is on, as medium is
        return {"levels": [lv for lv in takes if THINKING_LEVELS.index(lv) <= top],
                "labels": {"low": "Off", "medium": "On", "high": "On", "max": "On"} if on_off
                else {lv: lv.capitalize() for lv in THINKING_LEVELS},
                "cap": cap, "default": profile.get("thinking") if profile.get("thinking") in THINKING_LEVELS else None}

    def set_thinking(self, person: dict, cid: str, level) -> dict:
        """The person sets how hard the agent thinks in their own chat, from its next answer: ``low``, ``medium``,
        ``high`` or ``max``, or None (``""``, ``default``) for the agent's default. One above the profile's ``max_thinking`` is
        refused, saying so, and so is one the agent's model does not take."""
        from .models import THINKING_LEVELS
        c = self.get(person, cid)
        person, agent = self._pair(person["id"], c["agent"])
        level = None if level in (None, "", "default") else level
        if level is not None:
            if level not in THINKING_LEVELS:
                raise Invalid("choose low, medium, high or max thinking, or the agent's default")
            got = self.thinking_choices(agent)
            if got["cap"] and THINKING_LEVELS.index(level) > THINKING_LEVELS.index(got["cap"]):
                raise Invalid(f"This agent's thinking is limited to {got['cap']} by the practice.")
            if not got["levels"]:
                raise Invalid(f"{agent['name']}'s model has no thinking setting: it thinks as it does by default.")
            if level not in got["levels"]:
                raise Invalid(f"{agent['name']}'s model does not take {level} thinking: choose "
                              f"{' or '.join(got['levels'])}, or the agent's default.")
        self.db.chats.set(cid, {"thinking_level": level})
        return self.get(person, cid)

    def _level(self, agent: dict, c: dict) -> str | None:
        """The level a turn is asked at: the chat's, while the agent's model and cap still allow it; else the
        profile's ``thinking``; None for the model's own default."""
        chosen = c.get("thinking_level")
        if chosen and chosen in self.thinking_choices(agent)["levels"]:
            return chosen
        return self.thinking_choices(agent)["default"]

    def _idle(self, cid: str) -> None:
        self.db.chats.set(cid, {"busy": None, "thinking": None})
        _RUNNING.discard(cid)
        _news()

    def _sent(self, agent: dict, cid: str, cause: int):
        """Writes on the track what a model off the premises was sent in this chat (``chat.model_used``: the model,
        who served it, the tokens it used), so the practice can say what went where."""
        def told(data: dict) -> None:
            usage = {k: v for k, v in (data.get("usage") or {}).items() if isinstance(v, int)}
            self.hub.track.append(agent, "chat.model_used", f"chat:{cid}", cause=cause,
                                  data={"chat": cid, **{k: data.get(k) for k in ("spec", "served_by", "provider",
                                                                                 "region", "outcome", "error", "thinking")
                                                        if data.get(k) is not None}, "usage": usage})
        return told

    def answer(self, person_id: str, cid: str, cause: int) -> dict:
        """The agent's turn: it asks its model, runs the calls the model makes (at most ``MAX_CALLS``), and ends
        with its answer. Returns the agent's message. The chat is free again however the turn ends.

        What the model thinks is shown as it comes (the chat's ``thinking``, saved about once a second), and kept
        with the first message that call made: its words, else its first tool call, else the failure. Thinking that
        goes round in a loop stops the call, and the turn fails, saying so."""
        from .models import Looped, ModelError, NotAllowed, NotReady, chat_system
        first = True  # the meter is told what is being sent before the first call only: later calls tell it once, after
        c = self.db.chats.get(cid)
        agent_id, made, spec, level = c["agent"], 0, None, None
        thought = None  # the last call's thinking, until a message carries it
        turn_parts: list[dict] = []  # what this turn's tools say the answer used (the ``sources`` parts)
        listed: list[dict] = []  # the agent's own research list as its latest message left it (``nova/settle.py``)
        asked, nudge = 0, None   # the rounds this turn was asked to carry on for questions still open, and what it says
        pages: dict = {}  # the pages fetched in this turn, so one read in parts is fetched once; kept nowhere else
        attached = chat_attach.Attachments(self, cid, cause)  # what the person attached, read once in this answer
        done = threading.Event()
        threading.Thread(target=self._beat, args=(cid, done), daemon=True).start()
        try:
            person, agent = self._pair(person_id, agent_id)
            level = self._level(agent, c)  # as the chat says when the turn starts: a change applies to the next one
            settling = bool((agent.get("profile") or {}).get("settle"))  # it keeps a research list, and settles it
            of = getattr(self.gateway, "spec_of", None)
            spec = of(agent) if of else None  # the model it will ask: its window is known before the first call
            while True:
                offer = Offer(self.hub, person, agent)
                offer.pages = pages
                offered = self.tools(offer)
                tools = offered if made < MAX_CALLS else []
                system = chat_system(agent, person, self.hub.practice.get("name") or "the practice",
                                     self._rules(agent, offer), self._menu(offer))
                thought = _Thought(self, cid)
                attached.bind(person, agent, offer, self.room(spec))
                fixed = len(system) + len(json.dumps(offered, default=str))
                history, fit = self._fit(cid, spec, fixed, attached)
                notes = (([{"id": "settle", "role": "person", "body": nudge}] if nudge else [])
                         + ([] if tools else [{"id": "last-round", "role": "person", "body": LAST_ROUND}]))
                if notes:  # told after the results it has, and nobody's message: it must settle, or answer with them
                    history = history + notes
                if first:  # what is being sent, for the meter, until the model says what it read
                    self._context(cid, fit)
                    first = False

                def ask():
                    return self.gateway.chat(agent, system, history, tools, {"chat": cid}, thinking=thought.thinking,
                                             audit=self._sent(agent, cid, cause),
                                             **({"level": level} if level else {}), **({} if tools else {"held": offered}))
                try:
                    out = ask()
                except ModelError as exc:  # a request the model's window does not hold: learn its size, fit once more
                    if not self._learn(cid, fit, exc):
                        raise
                    history, fit = self._fit(cid, spec, fixed, attached)
                    history = history + notes
                    out = ask()
                nudge = None
                spec = out.get("model") or spec
                self._context(cid, fit, out.get("usage"))
                room = self.room(spec)
                calls = out["calls"][:MAX_CALLS - made] if tools else []
                text = (out.get("text") or "").strip()
                found = settle.items(text) if settling else []  # the research list this message holds, if it holds one
                listed = found or listed
                mark = [settle.part(found)] if found else []
                if not calls:
                    left = settle.unsettled(listed)
                    if left and tools and asked < settle.ROUNDS:  # an answer with a question still open: carry on
                        asked += 1
                        nudge = settle.nudge(left)
                        if text:
                            self._add(cid, "agent", text, thinking=thought.done("answered"), parts=mark)
                        continue
                    msg = self._add(cid, "agent", text or self._unanswered(cid, made >= MAX_CALLS), notice=not text,
                                    thinking=thought.done("answered"), parts=sources.merge(turn_parts, text) + mark)
                    self.hub.track.append(agent, "chat.answered", f"chat:{cid}", cause=cause,
                                          data={"chat": cid, "message": msg["id"], "calls": made, "model": spec,
                                                **({"thinking": level} if level else {}),
                                                **({"settled_after": asked} if asked else {})})
                    return msg
                if text:
                    self._add(cid, "agent", text, thinking=thought.done("answered"), parts=mark)
                for call in calls:
                    person, agent = self._pair(person_id, agent_id)
                    got = self.call(person, agent, offer, cid, call, cause, room)
                    turn_parts += got.get("parts") or []
                    # a tool's own parts (a drafted change's card) stay on its line; the sources an answer used are on
                    # the answer, once (``sources.merge``)
                    self._add(cid, "tool", _cut(got["body"], max(got.get("limit", RESULT_CHARS), room)),
                              tool=str(call.get("name") or "")[:64],
                              args=call.get("args") if isinstance(call.get("args"), dict) else None,
                              refs=got.get("refs"), error=got.get("error"),
                              parts=[p for p in got.get("parts") or [] if p.get("kind") != "sources"],
                              thinking=thought.done("answered"))
                    made += 1
        except Exception as exc:  # noqa: BLE001 - however the turn fails, the person is told, and the track has it
            if isinstance(exc, Looped):
                why = "my model's thinking went round in a loop, so it was stopped"
            elif isinstance(exc, NotAllowed):  # nothing was sent; the rule is the practice's to change
                why = f"my model is not one the practice allows me: {exc}"
            elif isinstance(exc, NotReady):  # nothing was sent; the server's owner has a key to set
                why = f"my model is not set up on this server: {exc}"
            elif isinstance(exc, ModelError):
                why = "my model did not answer"
            elif isinstance(exc, HubError):
                why = str(exc).rstrip(".")
            else:  # a failure of the hub itself: the detail goes to the server's log
                import traceback
                traceback.print_exc()
                why = "Nova could not finish it (an internal error, logged)"
            msg = self._add(cid, "agent", f"I can't answer this: {why}.", error=True,
                            thinking=thought.done("looped" if isinstance(exc, Looped) else "failed") if thought else None)
            try:
                actor = self.hub.member(agent_id)
            except HubError:
                actor = {"id": agent_id, "kind": "agent"}
            self.hub.track.append(actor, "chat.failed", f"chat:{cid}", cause=cause,
                                  data={"chat": cid, "message": msg["id"], "calls": made, "model": spec,
                                        "error": type(exc).__name__, **({"thinking": level} if level else {})})
            return msg
        finally:
            done.set()
            self._idle(cid)

    def _beat(self, cid: str, done: threading.Event) -> None:
        """While this process answers a turn, its busy mark is renewed, so another machine reading the chat sees it
        is still being answered however long the model takes, and only one whose machine stopped looks stale."""
        while not done.wait(BEAT_SECONDS):
            self.db.chats.update({"_id": cid, "busy.host": socket.gethostname(), "busy.pid": os.getpid()},
                                 {"$set": {"busy.at": utcnow()}})

    def _rules(self, agent: dict | None = None, offer: Offer | None = None) -> list[str]:
        pack = self.hub.pack
        rules = list((pack.practice.get("agent_rules") if pack else None) or [])
        if agent is not None and self.hub.is_web_agent(agent):  # what it reads is untrusted; it writes only here
            rules += web_access.system_rules(self.hub, agent)
        if agent is not None:
            rules += self.skill_rules(agent)
            if (agent.get("profile") or {}).get("settle"):  # it keeps a research list and settles it (nova/settle.py)
                rules.append(settle.RULE)
        if offer is not None:
            rules += [t for t in (ext.prompt(self, offer) for ext in CHAT_EXTENSIONS) if t]
        return rules

    def skill_rules(self, agent: dict) -> list[str]:
        """The words of the skills the agent's approved profile names that say ``chat = true`` (how it talks with a
        person), as ``"<title>: <instructions>"``, for any agent. A web agent whose profile has none that says so is
        told all of its skills, as before; one that has some is told only those, its step skills being for the step."""
        skills = [self.hub.skill(sid) for sid in (agent.get("profile") or {}).get("skills") or []]
        skills = [sk for sk in skills if sk is not None and sk.instructions.strip()]
        chatty = [sk for sk in skills if sk.chat]
        if not chatty and self.hub.is_web_agent(agent):
            chatty = skills
        return [f"{sk.title}: {sk.instructions.strip()}" for sk in chatty]

    def _menu(self, offer: Offer) -> dict:
        """What both may use, and the kinds of records the agent reads that this conversation does not reach (the
        person may not read them): named so the agent says it cannot see them, rather than that they hold nothing."""
        hub = self.hub
        types = [{"id": t, "label": hub.record_type(t).plural} for t in offer.having("search")]
        both = {t["id"] for t in types}
        own = sorted({t["_call"][1] for ts in offer.ts.values() for t in ts if t["_call"][0] == "search"} - both)
        unseen = [{"id": t, "label": hub.record_type(t).plural} for t in own if hub.record_type(t)]
        flows = []
        for w in offer.having("start"):
            try:
                flows.append({"id": w, "label": hub.workflow(w)[0].title})
            except HubError:
                continue
        return {"types": types, "workflows": flows, "unseen": unseen}

    def _window(self, spec) -> tuple[int, int, float]:
        """``(window, room, chars_per_token)`` of the model ``spec``: the tokens a request to it may hold, those kept
        free for its answer and thinking, and how many characters are taken for a token (a model here or one
        the gateway cannot place is given the smaller window and the harder count)."""
        from .models import num_ctx
        gw = self.gateway
        window = getattr(gw, "context_window", None)
        room = getattr(gw, "answer_room", None)
        window = int(window(spec)) if window and spec else num_ctx()
        external = getattr(gw, "external", None)
        hosted = bool(spec and external is not None and external(spec))
        return (window, int(room(spec)) if room and spec else min(8192, window // 4),
                HOSTED_CHARS_PER_TOKEN if hosted else LOCAL_CHARS_PER_TOKEN)

    def _history(self, cid: str, spec=None, fixed: int = 0, attached=None) -> list[dict]:
        """The conversation the model is given (:meth:`_fit`)."""
        return self._fit(cid, spec, fixed, attached)[0]

    def _fit(self, cid: str, spec=None, fixed: int = 0, attached=None) -> tuple[list[dict], dict]:
        """``(messages, info)``: the conversation the model ``spec`` is given, all of it (every message of the
        person's and the agent's and every tool's result, whole) when it fits the model's context window with
        ``fixed`` characters (the system prompt and the tools) and room for the answer. When it does not it is trimmed
        down to :data:`TRIM_TO` of what fits, so that the trim stays as it is for many rounds (the model's cache of
        the conversation, and Ollama's, keep hitting) instead of moving with every message:

        1. the tool results of earlier turns, the oldest first, become a one-line stand-in (:func:`_standin`: the
           message stays, with its tool and arguments, so the calls and their results still pair for every
           provider);
        2. then the oldest messages go, whole turns of them, but never the person's first message (it usually
           says the goal), with a marker after it saying that earlier messages are left out;
        3. then the current turn's own tool results (everything since the person's latest message), the oldest
           first, become stand-ins as well;
        4. last, only if what the person attached to their latest message alone overflows, those are cut, the longest
           first, and say so.

        What the person attached (``attached``: :class:`nova.chat_attach.Attachments`) is given after the words of the
        message that attached it, and counts with it: the attachments of earlier turns become stand-ins with the tool
        results (step 1), as the message goes with the oldest (step 2); this turn's are kept whole until step 4.

        What was trimmed is kept on the chat (``context``: up to which message each went) and applied as it was while
        the model is the same, so only a conversation that grows past the window is trimmed again. A window the
        model's own refusal or usage showed smaller, and the characters a token was seen to be, are kept there too.

        ``info``: ``used`` (the estimate, in tokens), ``window``, ``model`` and ``trimmed`` (which of ``results``,
        ``messages`` and ``current`` stand), and what :meth:`_context` keeps. Counts only; never words."""
        window, room, per = self._window(spec)
        name = (spec or "standin").partition("/")[2] or spec or "standin"
        seen = (self.db.chats.get(cid) or {}).get("context") or {}
        if seen.get("model") != name:
            seen = {}
        if isinstance(seen.get("limit"), int) and seen["limit"] > 0:
            window = min(window, seen["limit"])  # what the model's own refusal said it holds
        if isinstance(seen.get("chars_per_token"), (int, float)):
            per = min(per, float(seen["chars_per_token"]))  # the smaller: a count too high is the one that fails
        avail = int((window - room) * CONTEXT_MARGIN * per) - fixed
        rows = self.db.chat_messages.find({"chat": cid}, sort=[("n", 1)],
                                          fields=["id", "n", "role", "body", "tool", "args", "error", "parts"])
        msgs = [{k: m[k] for k in ("id", "role", "body", "tool", "args", "error") if m.get(k) is not None}
                for m in rows]
        ns = [m["n"] for m in rows]
        who = {}  # whose words each attachment says it is
        if attached is not None:  # what the person attached to a message: read now, not copied into it
            for m, row in zip(msgs, rows):
                if m["role"] == "person" and chat_attach.refs_of(row.get("parts")):
                    m["attached"] = attached.items(row.get("parts"))
                    who[m["id"]] = attached.person["name"]
        while msgs and msgs[0]["role"] != "person":
            msgs.pop(0)
            ns.pop(0)
        stood, gone = int(seen.get("standin_to") or 0), int(seen.get("dropped_to") or 0)  # as they were trimmed
        turn = max([i for i, m in enumerate(msgs) if m["role"] == "person"] or [0])  # the current turn starts here
        mark = {"id": "left-out", "role": "agent", "body": LEFT_OUT}
        cut = min(bisect.bisect_right(ns, gone, 1), turn) if gone else 1  # the oldest messages, as they were left out
        if cut > 1:
            msgs, ns, turn = [msgs[0], mark] + msgs[cut:], [ns[0], 0] + ns[cut:], turn - cut + 2
        for i, m in enumerate(msgs):
            if ns[i] <= stood and (m["role"] == "tool" or i < turn):  # this turn's attachments stay whole
                msgs[i] = _stood(m)
        sizes = [_size(m) for m in msgs]
        total = sum(sizes)

        def stand(i: int) -> None:  # an earlier result, or what was attached then, is not repeated
            nonlocal total, stood
            msgs[i] = _stood(msgs[i])
            total += _size(msgs[i]) - sizes[i]
            sizes[i] = _size(msgs[i])
            stood = max(stood, ns[i])

        def old(i: int) -> bool:
            if msgs[i]["role"] == "tool":
                return not (msgs[i].get("body") or "").startswith(STAND_IN)
            return any(a.get("text") and not a["text"].startswith(STAND_IN) for a in msgs[i].get("attached") or ())

        if total > avail:
            target = int(avail * TRIM_TO)
            for i in range(turn):  # 1. earlier turns' results
                if total <= target:
                    break
                if old(i):
                    stand(i)
            marked = msgs[1] is mark if len(msgs) > 1 else False
            base = 2 if marked else 1
            if total > target and turn > base:  # 2. the oldest messages, never the first
                cut, extra = base, 0 if marked else len(LEFT_OUT)
                while cut < turn and (total + extra > target or msgs[cut]["role"] != "person"):
                    total -= sizes[cut]
                    cut += 1
                if cut > base:
                    gone = max(gone, ns[cut - 1])
                    total += extra
                    head = 2 if marked else 1
                    msgs = msgs[:head] + ([] if marked else [mark]) + msgs[cut:]
                    sizes = sizes[:head] + ([] if marked else [len(LEFT_OUT)]) + sizes[cut:]
                    ns = ns[:head] + ([] if marked else [0]) + ns[cut:]
                    turn -= cut - 2
            for i in range(turn + 1, len(msgs)):  # 3. this turn's own results
                if total <= target:
                    break
                if old(i):
                    stand(i)
        cut_now = False
        mine = msgs[turn].get("attached") if msgs else None
        if total > avail and mine and chat_attach.cut(mine, total - avail):  # 4. this turn's attachments, alone
            total += _size(msgs[turn]) - sizes[turn]
            sizes[turn] = _size(msgs[turn])
            cut_now = True
        trimmed = [k for k, on in (
            ("results", any(m["role"] == "tool" and m["body"].startswith(STAND_IN) for m in msgs[:turn])),
            ("attached", any(_stood_attach(m) for m in msgs[:turn])),
            ("messages", len(msgs) > 1 and msgs[1].get("id") == "left-out"),
            ("current", any(m["role"] == "tool" and m["body"].startswith(STAND_IN) for m in msgs[turn + 1:])),
            ("cut", cut_now)) if on]
        for m in msgs:  # what the model is given: the words, then each attachment
            if "attached" in m:
                items = m.pop("attached")
                m["body"] = "\n\n".join([m.get("body") or "", *(chat_attach.block(a, who[m["id"]]) for a in items)])
        chars = total + fixed
        return msgs, {"used": int(-(-chars // per)), "window": window, "model": name, "trimmed": trimmed,
                      "chars": chars, "standin_to": stood, "dropped_to": gone,
                      "observed": seen.get("chars_per_token"), "limit": seen.get("limit")}

    def _context(self, cid: str, fit: dict, usage: dict | None = None) -> None:
        """What the chat's model was given by its last call, for the meter on the chat: the tokens it read (what the
        model says it used, else the estimate), its window and whether anything was left out; and what the next call
        needs of this one (how the conversation was trimmed, how many characters a token was seen to be, the window
        the model said it holds). Numbers only."""
        used, source, observed = fit["used"], "estimate", fit.get("observed")
        if isinstance(usage, dict) and isinstance(usage.get("input_tokens"), int):
            used = sum(usage[k] for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
                       if isinstance(usage.get(k), int))
            source = "usage"
            if used > 0:
                observed = min(8.0, max(1.0, fit["chars"] / used))
        self.db.chats.update({"_id": cid}, {"$set": {"context": {
            "used": used, "window": fit["window"], "model": fit["model"], "trimmed": fit["trimmed"],
            "source": source, "at": utcnow(), "standin_to": fit["standin_to"], "dropped_to": fit["dropped_to"],
            **({"chars_per_token": observed} if observed else {}), **({"limit": fit["limit"]} if fit.get("limit") else {})}}})

    def _learn(self, cid: str, fit: dict, exc: Exception) -> bool:
        """Whether ``exc`` is the model's refusal of a request longer than its window (Claude's "prompt is too long:
        N tokens > M maximum"); if so, what it says is kept (the window, and how many characters a token was), for
        :meth:`_fit` to fit the request again."""
        got = re.search(r"([\d,]+)\s+tokens?\s*>\s*([\d,]+)\s+maximum", str(exc))
        if not got:
            return False
        n, m = (int(g.replace(",", "")) for g in got.groups())
        if n <= 0 or m <= 0 or n <= m:
            return False
        self.db.chats.update({"_id": cid}, {"$set": {"context": {
            "used": n, "window": min(fit["window"], m), "model": fit["model"], "trimmed": fit["trimmed"],
            "source": "usage", "at": utcnow(), "standin_to": fit["standin_to"], "dropped_to": fit["dropped_to"],
            "chars_per_token": min(8.0, max(1.0, fit["chars"] / n)), "limit": m}}})
        return True

    # ------------------------------------------------------------------------------------------------ the tools
    def tools(self, offer: Offer) -> list[dict]:
        """The tools the model is given: ``{name, description, schema}``, each over what both members may do."""
        types = offer.having("search")
        out = [{"name": "find", "description": "What a key names (like T1-12): its record's ref, title and state.",
                "schema": _obj({"key": {"type": "string", "maxLength": 20}}, ["key"])}]
        if types:
            ty = {"type": "string", "enum": types}
            out += [
                {"name": "search", "description": "Search one type's records by words in them, by state, or by "
                                                  "the record they are about (about: its ref, from an earlier search "
                                                  "or read). Gives each one's ref (Type/id), key, title and state.",
                 "schema": _obj({"type": ty, "text": TEXT,
                                 "state": {"type": "string", "maxLength": 80,
                                           "description": "one of the type's states (describe lists them); leave "
                                                          "it out for records in any state"},
                                 "about": {**REF, "description": "the record they are about: its ref (Type/id) "
                                                                 "from an earlier search or read, never made up"},
                                 "limit": {"type": "integer", "minimum": 1, "maximum": SEARCH_LIMIT}}, ["type"])},
                {"name": "read", "description": "Read one record, whole, by its ref.",
                 "schema": _obj({"ref": REF}, ["ref"])},
                {"name": "describe", "description": "A type's fields, states and moves, and what you may do with "
                                                    "it.", "schema": _obj({"type": ty}, ["type"])}]
        if offer.having("create"):
            out.append({"name": "create", "description": "Make a record of a type, with its fields.",
                        "schema": _obj({"type": {"type": "string", "enum": offer.having("create")},
                                        "fields": FIELDS}, ["type", "fields"])})
        if offer.having("update"):
            out.append({"name": "update", "description": "Change fields of a record (read it first for its "
                                                         "version); fields left out stay, null clears one.",
                        "schema": _obj({"ref": REF, "version": VERSION, "fields": FIELDS, "comment": COMMENT},
                                       ["ref", "version", "fields"])})
        if offer.having("move"):
            out.append({"name": "move", "description": "Move a record along its lifecycle to a state (describe "
                                                       "gives its moves).",
                        "schema": _obj({"ref": REF, "version": VERSION, "to": {"type": "string", "maxLength": 80},
                                        "fields": FIELDS, "comment": COMMENT}, ["ref", "version", "to"])})
        if offer.having("start"):
            out.append({"name": "start", "description": "Start a workflow: its steps go to whoever they name, "
                                                        "checked as all work is.",
                        "schema": _obj({"workflow": {"type": "string", "enum": offer.having("start")},
                                        "record": REF, "input": {"type": "object"}}, ["workflow"])})
        out += [{k: t[k] for k in ("name", "description", "schema")} for t in offer.web.values()]
        for ext in CHAT_EXTENSIONS:
            out.extend(ext.tools(self, offer))
        if self.hub.is_document_agent(offer.agent):  # it answers from its documents: no record to look up
            out = [t for t in out if t["name"] in sources.NAMES]
        return out

    def call(self, person: dict, agent: dict, offer: Offer, cid: str, call: dict, cause: int,
             room: int = RESULT_CHARS) -> dict:
        """One of the model's calls, as data: ``{"body", "refs", "error"}``. A call that is not one of its tools,
        or whose arguments are not that tool's, is told so and not run; a refusal is told why. ``room``: how much of
        a result the model is given (:meth:`room`); a page from the web is read up to it."""
        name, args = call.get("name"), call.get("args")
        spec = next((t for t in self.tools(offer) if t["name"] == name), None)
        ext = next((e for e in CHAT_EXTENSIONS if e.handles(name)), None)
        if ext is not None:
            return self._extension(ext, person, agent, offer, cid, spec, name, args, cause)
        if spec is None:
            if web_access.is_internet_name(name):  # an internet tool it was not given: refused, and on the track
                why = ("you have no internet access: you cannot search or read the web" if not self.hub.is_web_agent(agent)
                       else f"internet access is off on this server ({web_access.ENV} is not set)"
                       if not web_access.server_allows() else f"{str(name)[:60]} is not an internet tool the "
                                                                "practice approved for you")
                return web_access.refused(self.hub, agent, person, cid, name, args, cause, why)
            return {"body": f"there is no tool called {str(name)[:60]!r}: use one of the tools you were given",
                    "error": True}
        problems = mcp.check_args(spec["schema"], args)
        if problems:
            return {"body": "the arguments have problems: " + "; ".join(problems), "error": True}
        if name in offer.web:  # the web, or an outside tool: what comes back is untrusted, and it is on the track
            return web_access.run(self.hub, agent, person, cid, offer.web[name], args, cause, room=room,
                                  pages=offer.pages)
        try:
            return getattr(self, f"_{name}")(person, agent, offer, cid, args, cause)
        except (HubError, mcp.Refused) as exc:
            return self._told(exc)

    @staticmethod
    def _told(exc) -> dict:
        """A refusal as the model is told it: the message once, and the problems that say more than it does (an
        ``Invalid`` without any has its own message as its one problem)."""
        extra = [p for p in getattr(exc, "problems", None) or [] if p != str(exc)]
        return {"body": str(exc) + (": " + "; ".join(extra) if extra else ""), "error": True}

    def _unanswered(self, cid: str, capped: bool) -> str:
        """What the person is told when the model ends its turn without a word: what it looked up in this turn (each
        call's tool and main argument), and that they may ask for more, so a turn's findings are not lost with it."""
        last = self.db.chat_messages.find_one({"chat": cid, "role": "person"}, sort=[("n", -1)])
        rows = self.db.chat_messages.find({"chat": cid, "role": "tool", "n": {"$gt": (last or {}).get("n", 0)}},
                                          sort=[("n", 1)], fields=["tool", "args"])
        looked = [" ".join(x for x in (m.get("tool") or "a tool", _main_arg(m.get("args"))) if x) for m in rows]
        if not looked:
            return "(no answer)"
        shown = "; ".join(looked[:15]) + (f"; and {len(looked) - 15} more" if len(looked) > 15 else "")
        return (("I used as many tools as I may for one answer, and have not yet put what I found into words. "
                 if capped else "I looked things up but did not put what I found into words. ")
                + f"What I looked up: {shown}. Ask me to go on and I will answer from it, or tell me what to look at "
                  "next.")

    def _extension(self, ext, person, agent, offer, cid, spec, name, args, cause) -> dict:
        """A call to a tool an extension owns (``CHAT_EXTENSIONS``). One it offered this person is checked here against
        its schema, as any tool's; one it did not offer reaches its ``run`` by name alone, for it to refuse."""
        if spec is not None:
            problems = mcp.check_args(spec["schema"], args)
            if problems:
                why = "the arguments have problems: " + "; ".join(problems)
                bad = getattr(ext, "bad_args", None)
                if bad:
                    bad(self, person, agent, cid, cause, str(name), args if isinstance(args, dict) else {}, why)
                return {"body": why, "error": True}
        try:
            return ext.run(self, person, agent, offer, cid, spec or {"name": name}, args, cause)
        except (HubError, mcp.Refused) as exc:
            return self._told(exc)

    def _run(self, agent, offer, sid, tool, a, cause) -> tuple[int, dict]:
        seq, res = mcp.run_tool(self.hub, sid, agent, tool["name"], a, ts=offer.ts[sid], how="chat", cause=cause)
        if res["isError"]:
            raise mcp.Refused(res["content"][0]["text"])
        return seq, res["structuredContent"]

    def _seen(self, person, agent, rec: dict | None) -> dict | None:
        """A record as both members may see it: redacted for each (a title made of a field either may not read
        would tell the model that field)."""
        return self.hub.redact(person, self.hub.redact(agent, rec)) if rec else None

    def _record_for(self, person, agent, ref: str) -> dict | None:
        return self._seen(person, agent, self.hub.records.read(*ref.split("/", 1)))

    def _summary(self, person, agent, ref: str) -> dict:
        rec = self._record_for(person, agent, ref)
        rt = self.hub.record_type_for_reading(ref.split("/", 1)[0])
        return mcp._summary(self.hub, rt, rec) if rec else {"ref": ref}

    def _fields(self, person, agent, tools: tuple[dict, dict], fields: dict, fixed=()) -> dict:
        """The fields a write sets: only those both members' tools take, and no record either may not reach."""
        _, mine, theirs = tools
        both = set(mine["inputSchema"]["properties"]) & set(theirs["inputSchema"]["properties"]) - set(fixed)
        bad = sorted(set(fields or {}) - both)
        if bad:
            raise Invalid("these are not fields you and the person may both write here", bad)
        self._refs_reached(person, agent, fields)
        return dict(fields or {})

    def _refs_reached(self, person, agent, value) -> None:
        """Every record a write names: one either member may not reach is refused."""
        if isinstance(value, dict):
            for v in value.values():
                self._refs_reached(person, agent, v)
        elif isinstance(value, list):
            for v in value:
                self._refs_reached(person, agent, v)
        elif isinstance(value, str) and REF_TEXT.fullmatch(value) and self.hub.resolve_ref(value):
            self._reach(person, agent, self.hub.resolve_ref(value))

    def _find(self, person, agent, offer, cid, a, cause) -> dict:
        sid, tool, _ = offer.get("key", None, "look up keys")
        none = NotFound(f"nothing you and {person['name']} may both read has the key {a['key'].strip().upper()}")
        theirs = self.hub.find_key(person, a["key"])
        if not theirs:
            raise none
        if theirs.get("ref"):
            self._reach(person, agent, theirs["ref"])
        seq, out = self._run(agent, offer, sid, tool, a, cause)
        if theirs.get("ref") != out.get("ref") or theirs.get("item") != out.get("item"):
            raise none
        if out.get("item"):
            return {"body": f"{out['key']} is a work item, not a record: it is in the inbox of whoever has it"}
        self._used(cid, out["ref"], "listed", seq)
        self._reads(person, agent, cid, "find", [out["ref"]], seq)
        return {"body": _json(self._summary(person, agent, out["ref"])), "refs": [out["ref"]]}

    def _search(self, person, agent, offer, cid, a, cause) -> dict:
        rtype = a["type"]
        sid, tool, _ = offer.get("search", rtype, f"search {self.hub.records_words(rtype)}")
        limit = min(int(a.get("limit") or 10), SEARCH_LIMIT)
        about = None
        if a.get("about"):  # the records about one the person and the agent may both reach
            if "about" not in tool["inputSchema"]["properties"]:
                raise Invalid(f"{self.hub.record_type(rtype).plural.lower()} are not about another record: search "
                              f"them by words or state")
            about = self.hub.resolve_ref(a["about"])
            if not about:
                raise NotFound(f"there is no {a['about']}: a ref comes from a search or a read, never made up; "
                               f"search for that record first and use the ref it gives")
            self._reach(person, agent, about)
        q = {k: v for k, v in {"text": a.get("text"), "state": a.get("state"), "about": about,
                               "limit": limit}.items() if v}
        seq, out = self._run(agent, offer, sid, tool, q, cause)
        theirs = None
        if a.get("text"):  # words match only what each may read: a hit only the agent's reading finds is dropped
            theirs = {f"{r['resourceType']}/{r['id']}" for r in
                      self.hub.search_records(person, rtype, text=a["text"], limit=mcp.MAX_LIMIT, subject=about)}
        recs = [x for x in (self._record_for(person, agent, r["ref"]) for r in out["records"]
                            if (theirs is None or r["ref"] in theirs) and self.may_reach(person, agent, r["ref"])) if x]
        refs = [f"{x['resourceType']}/{x['id']}" for x in recs]
        found = [mcp._summary(self.hub, self.hub.record_type_for_reading(rtype), x) for x in recs]
        self.hub.note_list(person, recs, how="chat", what=f"records:{rtype}", text=a.get("text") or None)
        for r in refs:
            self._used(cid, r, "listed", seq)
        self._reads(person, agent, cid, "search", refs, seq)
        return {"body": _json({"records": found, "count": len(found)}), "refs": refs}

    def _look(self, person, agent, offer, cid, ref: str, cause) -> tuple[int, str, dict]:
        """One record as the agent reads it for the person (the one way a chat reads a record, for the ``read`` tool
        and for what a person attaches): ``(the mcp call's event, what the model is given, its summary)``. Both must
        reach it and both tool lists must read its type; the agent's reading is redacted for the person as well, and an
        agent's kept words written after it read outside ones are framed as untrusted (``mcp._run``)."""
        rtype, rid = ref.split("/", 1)
        self._reach(person, agent, ref)
        sid, tool, _ = offer.get("read", rtype, f"read {self.hub.records_words(rtype)}")
        seq, out = self._run(agent, offer, sid, tool, {"id": rid}, cause)
        rec = self.hub.redact(person, out["record"])  # what both may see: the agent's reading, then the person's
        gone = visibility.withheld(rec)
        self.hub.note_view(person, ref, how="withheld" if gone and gone.get("whole") else "chat")
        summary = mcp._summary(self.hub, self.hub.record_type_for_reading(rtype), rec)
        return seq, _json({**summary, "record": _bare(rec)}), summary

    def _read(self, person, agent, offer, cid, a, cause) -> dict:
        ref = self.hub.resolve_ref(a["ref"])
        if not ref:
            raise NotFound(f"there is no {a['ref']}")
        seq, body, _ = self._look(person, agent, offer, cid, ref, cause)
        self._used(cid, ref, "read", seq)
        self._reads(person, agent, cid, "read", [ref], seq)
        return {"body": body, "refs": [ref]}

    def _describe(self, person, agent, offer, cid, a, cause) -> dict:
        rtype = a["type"]
        offer.get("search", rtype, f"read {self.hub.records_words(rtype)}")
        rt = self.hub.record_type(rtype)
        hidden = {f["path"] for m in (person, agent) for f in visibility.hidden_fields(self.hub, m, rt)}
        fields = [{k: f[k] for k in ("name", "type", "label", "required", "help", "choices") if f.get(k)}
                  for f in rt.fields if f["path"] not in hidden and mcp.SIMPLE.fullmatch(f["path"])]

        def writes(what):
            got = offer.calls.get((what, rtype))
            return sorted(set(got[1]["inputSchema"]["properties"]) & set(got[2]["inputSchema"]["properties"])
                          - {"id", "version", "comment", "to"}) if got else None
        move = offer.calls.get(("move", rtype))
        out = {"type": rtype, "label": rt.label, "summary": rt.summary, "states": rt.states(), "fields": fields,
               "you_may": [w for w in ("search", "read", "create", "update", "move") if (w, rtype) in offer.calls],
               **({"create_fields": writes("create")} if writes("create") is not None else {}),
               **({"update_fields": writes("update")} if writes("update") is not None else {}),
               **({"moves": move[1]["description"]} if move else {})}
        return {"body": _json(out)}

    def _create(self, person, agent, offer, cid, a, cause) -> dict:
        got = offer.get("create", a["type"], f"make {a['type']} records")
        fields = self._fields(person, agent, got, a["fields"])
        seq, out = self._run(agent, offer, got[0], got[1], fields, cause)
        self._used(cid, out["ref"], "created", seq)
        return {"body": _json(self._summary(person, agent, out["ref"])), "refs": [out["ref"]]}

    def _change(self, person, agent, offer, cid, a, cause, what: str) -> dict:
        ref = self.hub.resolve_ref(a["ref"])
        if not ref:
            raise NotFound(f"there is no {a['ref']}")
        rtype, rid = ref.split("/", 1)
        self._reach(person, agent, ref)
        got = offer.get(what, rtype, f"{what} {rtype} records")
        q = {"id": rid, "version": a["version"],
             **self._fields(person, agent, got, a.get("fields") or {}, ("id", "version", "comment", "to"))}
        if what == "move":
            both = set(got[1]["inputSchema"]["properties"]["to"]["enum"]) & set(
                got[2]["inputSchema"]["properties"]["to"]["enum"])
            if a["to"] not in both:
                raise Denied(f"moving {ref} to {a['to']!r} is not a move you and {person['name']} may both make")
            q["to"] = a["to"]
        if a.get("comment"):
            q["comment"] = a["comment"]
        seq, out = self._run(agent, offer, got[0], got[1], q, cause)
        self._used(cid, ref, "moved" if what == "move" else "updated", seq)
        return {"body": _json(self._summary(person, agent, ref)), "refs": [ref]}

    def _update(self, person, agent, offer, cid, a, cause) -> dict:
        return self._change(person, agent, offer, cid, a, cause, "update")

    def _move(self, person, agent, offer, cid, a, cause) -> dict:
        return self._change(person, agent, offer, cid, a, cause, "move")

    def _start(self, person, agent, offer, cid, a, cause) -> dict:
        got = offer.get("start", a["workflow"], f"start {a['workflow']}")
        q = {"input": a.get("input") or {}}
        if a.get("record"):
            ref = self.hub.resolve_ref(a["record"])
            if not ref:
                raise NotFound(f"there is no {a['record']}")
            self._reach(person, agent, ref)
            q["record"] = ref
        self._refs_reached(person, agent, q["input"])
        seq, out = self._run(agent, offer, got[0], got[1], q, cause)
        run = self.hub.engine.run(out["run"]["id"])
        ref = run.get("record") or q.get("record")
        if ref:
            self._used(cid, ref, "started", seq)
        return {"body": _json({"run": out["run"]["id"], "status": out["run"]["status"], "record": ref}),
                "refs": [ref] if ref else []}


class _Thought:
    """One model call's thinking in a chat: shown on the chat while it comes (at most about once a second), then
    handed, once, to the message the call made."""

    EVERY = 1.0

    def __init__(self, chat: Chat, cid: str):
        from .models import Thinking
        self.chat, self.cid, self.t0, self.last, self.given = chat, cid, time.monotonic(), 0.0, False
        self.thinking = Thinking(self._seen)

    def _seen(self, thinking) -> None:
        now = time.monotonic()
        if now - self.last < self.EVERY and not thinking.looped:
            return
        self.last = now
        from .models import kept
        text, cut = kept(thinking.text)
        self.chat.db.chats.update({"_id": self.cid, "busy": {"$ne": None}}, {"$set": {"thinking": {
            "text": text, "cut": cut, "model": thinking.model, "tick": time.time_ns(),
            "seconds": int(now - self.t0)}}})
        _news()

    def done(self, end: str) -> dict | None:
        """The thinking, for the first message that asks (later ones get None), and the chat's live copy gone."""
        if self.given:
            return None
        self.given = True
        self.chat.db.chats.update({"_id": self.cid}, {"$set": {"thinking": None}})
        if not self.thinking.text:
            return None
        from .models import kept
        text, cut = kept(self.thinking.text)
        return {"text": text, "cut": cut, "model": self.thinking.model, "end": end,
                "seconds": int(time.monotonic() - self.t0)}


STAND_IN = "(earlier: "


def _size(m: dict) -> int:
    """The characters one message is about to cost a model: its words, its call's arguments and a little for its
    envelope."""
    return (len(m.get("body") or "") + (len(json.dumps(m["args"], default=str)) if m.get("args") else 0) + 40
            + chat_attach.size(m.get("attached") or ()))


def _stood(m: dict) -> dict:
    """``m`` with what it carries put as a stand-in: a tool's result, or what a person attached to their message."""
    if m["role"] == "tool":
        return {**m, "body": _standin(m)}
    if m.get("attached"):
        return {**m, "attached": [a if not a.get("text") else {**a, "text": chat_attach.standin(a)} for a in m["attached"]]}
    return m


def _stood_attach(m: dict) -> bool:
    return any((a.get("text") or "").startswith(STAND_IN) for a in m.get("attached") or ())


def _main_arg(args) -> str:
    """The one argument of a tool call that says what it was about (an address, a query, a record), short; or none."""
    args = args if isinstance(args, dict) else {}
    key = next((k for k in ("url", "query", "ref", "key", "text", "type", "workflow", "id") if args.get(k)), None)
    if key is None:
        key = next((k for k, v in args.items() if isinstance(v, str) and v), None)
    return " ".join(str(args[key]).split())[:120] if key else ""


def _standin(m: dict) -> str:
    """What a tool's result is put as when it is not repeated: the tool and its main argument, and how to get it
    again. The message keeps its tool, arguments and error flag, so it is as well formed as the result it stands for."""
    main = _main_arg(m.get("args"))
    return f"{STAND_IN}{m.get('tool') or 'a tool'}{' ' + main if main else ''} \u2014 its result is not repeated; " \
           f"call it again if you need it)"


def _obj(props: dict, required=()) -> dict:
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


def _bare(rec: dict) -> dict:
    """A record as the model is given it: its fields, its version and key, and what is withheld from it."""
    meta = rec.get("meta") or {}
    return {**{k: v for k, v in rec.items() if k != "meta"},
            "meta": {k: meta[k] for k in ("versionId", "key", "withheld") if meta.get(k)}}


def _json(v) -> str:
    from . import decimals
    return json.dumps(v, default=decimals.jsonable, ensure_ascii=False)


def _cut(text: str, limit: int) -> str:
    """A tool's result as the model is given it: at most ``limit`` characters, saying so when it was cut."""
    return text if len(text) <= limit else text[:limit - 40] + " ... (cut: ask for less)"


def chat_of(hub, gateway=None) -> Chat:
    c = getattr(hub, "_chat", None)
    if c is None:
        c = hub._chat = Chat(hub, gateway)
    elif gateway is not None:
        c._gateway = gateway
    return c


from . import config_chat  # noqa: E402  (the two extensions: ``CHAT_EXTENSIONS``)

config_chat.install()  # drafting configuration (``nova/config_chat.py``)
sources.install()  # the document agents' two tools (``nova/sources.py``)
