"""Talking to an agent, on every page a person works in: the button bottom right, and the panel it opens.

A conversation is between one person and one agent, and is not tied to any one record (``nova/chat.py`` keeps
it, and holds its rules). The panel asks the hub for the agents the person may talk with, their past conversations,
and one conversation's messages; the agent's answer comes while the page waits for it (``GET`` with ``since``, held
open until there is something new, like the live editor's poll). What each tool call did shows as one quiet line, and
the records the conversation used are listed with links, the person seeing each as they may.

The same conversations have a whole page, ``/chat`` and ``/chat/<id>``: the person's conversations on the left, the
open one in the middle, the agent and the records used on the right. The page and the panel are drawn by one script
(``NovaChat`` in ``assets.py``), which also draws a message's ``parts``: a drafted configuration change (a card with
its diff and the person's own Propose and Discard) and the sources an answer used. A person keeps one agent answer as a
record of a type that says so (``[keep]``, through the person's own create form), or as a comment on a record they name
(``POST /api/chats/<id>/messages/<id>/keep-on``): ``nova/keep.py``, always in the person's name. Beside the message
box, the person chooses how hard the agent thinks in this chat (``POST /api/chats/<id>/thinking``), among the levels
its model takes and within its profile's limit; the control is not shown for a model that has no thinking setting.
"""

from __future__ import annotations

import html
import threading

from ..hub import Denied, Invalid
from .. import schema, visibility

e = html.escape
C = r"(?P<cid>ch-[0-9a-f]{12})"
M = r"(?P<mid>cm-[0-9a-f]{16})"


class ChatPages:
    def chat_routes(self, R) -> None:
        R("GET", r"/api/chats", self.api_chats)
        R("POST", r"/api/chats", self.api_chat_start)
        R("GET", rf"/api/chats/{C}", self.api_chat)
        R("POST", rf"/api/chats/{C}/messages", self.api_chat_say)
        R("POST", rf"/api/chats/{C}/messages/{M}/keep-on", self.api_chat_keep_on)
        R("POST", rf"/api/chats/{C}/thinking", self.api_chat_thinking)
        R("POST", rf"/api/chats/{C}/archive", self.api_chat_archive)
        R("POST", rf"/api/chats/{C}/restore", self.api_chat_restore)
        R("GET", r"/chat", self.page_chat)
        R("GET", rf"/chat/{C}", self.page_chat)

    @property
    def chat(self):
        from ..chat import chat_of
        return chat_of(self.hub)

    @staticmethod
    def _chatter(req) -> dict:
        me = req["me"]
        if me["kind"] != "person":
            raise Denied("only a person talks with an agent")
        return me

    # ------------------------------------------------------------------------------------------------ routes
    def api_chats(self, req):
        me = self._chatter(req)
        members = {a["id"]: a for a in self.hub.members("agent")}
        names = {i: a["name"] for i, a in members.items()}
        return {"agents": [{**a, **self._agent_card(members.get(a["id"]))} for a in self.chat.agents(me)],
                "chats": [{**c, "agent_name": names.get(c["agent"], c["agent"])}
                          for c in self.chat.list(me, archived=req["query"].get("archived") == "1")]}

    def api_chat_start(self, req):
        me = self._chatter(req)
        agent = self.body_json(req).get("agent")
        if not isinstance(agent, str) or not agent:
            raise Invalid("choose the agent to talk with")
        return {"chat": self._chat_out(me, self.chat.start(me, agent))}

    def api_chat(self, req, cid):
        """The conversation and its messages after ``since``; with ``wait``, held until there is a message after it,
        or the agent starts or stops answering (``busy`` is what the page last saw), or, with ``tick`` (the tick of
        the thinking the page shows, 0 for none), its model has thought more, for at most 25 seconds."""
        me = self._chatter(req)
        q = req["query"]
        try:
            since, wait = int(q.get("since", 0)), float(q.get("wait", 0))
            tick = int(q["tick"]) if q.get("tick") not in (None, "") else None
        except ValueError:
            raise Invalid("since, wait and tick are numbers") from None
        c = (self.chat.wait(me, cid, since, q.get("busy") == "1", wait, tick) if wait > 0
             else self.chat.get(me, cid))
        return {"chat": self._chat_out(me, c),
                "messages": [self._chat_msg(me, m) for m in self.chat.messages(me, cid, since)]}

    def api_chat_say(self, req, cid):
        """The person's message, stored; the agent answers on a thread of its own, and the page waits for it. ``attach``
        (optional): the refs of the records and pages attached to it with ``@``; the message keeps those and no words of
        them (``nova/chat_attach.py``), each part saying ``why`` when it was not added."""
        me = self._chatter(req)
        b = self.body_json(req)
        msg, seq = self.chat.ask(me, cid, b.get("body"), b.get("attach"))
        threading.Thread(target=self.chat.answer, args=(me["id"], cid, seq), name=f"chat-{cid}",
                         daemon=True).start()
        return {"message": self._chat_msg(me, msg)}

    def api_chat_keep_on(self, req, cid, mid):
        """The person keeps one answer of their own chat as a comment on a record they name (by key or as Type/id),
        in their own name (``nova/keep.py``). A person's session only. A record they cannot reach is "not there"; an
        answer too long for a comment is refused, in words, never cut. The part that now says where it went comes back."""
        from .. import keep
        me = self._chatter(req)
        part = keep.keep_on(self.hub, self.chat, me, cid, mid, self.body_json(req).get("to"))
        return {"part": self._kept_part(me, part)}

    def api_chat_archive(self, req, cid):
        """The person archives their own conversation (``Chat.archive``): it leaves their list and is kept. Anyone
        else's is "no such conversation", and one whose agent is answering is refused, in words."""
        me = self._chatter(req)
        return {"chat": self._chat_out(me, self.chat.archive(me, cid))}

    def api_chat_restore(self, req, cid):
        """The person brings an archived conversation of their own back to their list (``Chat.restore``)."""
        me = self._chatter(req)
        return {"chat": self._chat_out(me, self.chat.restore(me, cid))}

    def api_chat_thinking(self, req, cid):
        """How hard the agent thinks in the person's own chat, from its next answer (``{"level": "low" | "medium" |
        "high" | null}``, null for the agent's default): ``Chat.set_thinking``."""
        me = self._chatter(req)
        return {"chat": self._chat_out(me, self.chat.set_thinking(me, cid, self.body_json(req).get("level")))}

    def page_chat(self, req, cid=None):
        """The whole page: ``/chat`` (the conversations, and the agents to start one with) and ``/chat/<id>`` (one of
        them; not the person's own, there is none). The page fills the window and has no floating button."""
        me = self._chatter(req)
        if cid:
            self.chat.get(me, cid)  # NotFound unless it is theirs
        view = "chat" if cid else "pick" if req["query"].get("new") else "list"
        body = self._chat_page_html(cid, self.hub.is_policy_owner(me), view)
        return self.layout(req, "Chat", body, heading=False, bleed=True, dock=False)

    @staticmethod
    def _chat_page_html(cid: str | None, owner: bool, view: str) -> str:
        """The page's skeleton: the script (``NovaChat`` in ``assets.py``) fills it from ``/api/chats``. ``view`` is
        what a narrow window shows: ``list`` (the conversations), ``pick`` (the agents) or ``chat``."""
        new_agent = ('<a class="cp-foot-link" href="/agents/new">New agent</a>'
                     '<a class="cp-foot-link" href="/agents">Document agents</a>' if owner else "")
        return (f'<div class="chatpage" data-chat-page data-cid="{e(cid or "")}" data-owner="{int(owner)}" '
                f'data-view="{view}">'
                '<h1 class="visually-hidden">Chat</h1>'
                '<div class="visually-hidden" role="status" aria-live="polite" data-chat-announce></div>'
                '<nav class="cp-rail" aria-label="Conversations"><div class="cp-rail-top">'
                '<a class="btn primary cp-new" href="/chat?new=1">New conversation</a>'
                '<label class="visually-hidden" for="cp-search">Search conversations</label>'
                '<input id="cp-search" class="cp-search" type="search" placeholder="Search conversations" '
                'autocomplete="off"></div><div class="cp-rail-list"></div>'
                f'<div class="cp-rail-foot">{new_agent}</div></nav>'
                '<section class="cp-main" aria-label="Conversation">'
                '<header class="cp-head"><a class="btn subtle cp-back" href="/chat">'
                '<span aria-hidden="true">&larr;</span><span class="cp-back-text"> Conversations</span></a>'
                '<div class="cp-title"><h2 class="cp-name">Chat</h2><p class="cp-sub chat-quiet"></p></div>'
                '<button type="button" class="btn subtle cp-details-toggle" aria-controls="cp-details" '
                'aria-expanded="false" hidden>Details</button></header>'
                '<div class="cp-scroll"><div class="cp-col"></div></div>'
                '<form class="chat-say cp-say" hidden><label class="visually-hidden" for="cp-text">Your message</label>'
                '<textarea id="cp-text" name="body" rows="1" maxlength="4000" '
                'placeholder="Ask, or tell it what to do" aria-describedby="cp-hint"></textarea>'
                '<button type="submit" class="btn primary">Send</button>'
                '<p id="cp-hint" class="cp-hint chat-quiet">Enter sends. Shift and Enter start a new line. Type @ to attach a record or page.</p></form>'
                '</section>'
                '<aside id="cp-details" class="cp-side" aria-label="About this conversation" hidden></aside></div>')

    # ------------------------------------------------------------------------------------------------ shown
    # What an agent is for, said once: the picker and the page's side panel draw these. A reviewed profile says which
    # (``drafts_config``: it drafts configuration changes for a person to propose), the member row (``answers_from``: it
    # answers from chosen documents) and the pack says which agents have internet access (``nova/web_access.py``).
    KINDS = {"configuration": ("Configuration", "Drafts changes to how this practice is set up, for you to propose."),
             "documents": ("Documents", "Answers from the documents it was given, and says when they do not cover it."),
             "internet": ("Internet", "Reads the web. It writes nothing in Nova but its reply.")}

    def _agent_kinds(self, member: dict | None) -> list[str]:
        """Which kinds an agent is, from what Nova itself knows of it (not from a guess at its profile): one that
        answers from documents is a mark on its member row (``Hub.is_document_agent``), one that drafts configuration is
        one whose reviewed profile says so and that answers more than nothing (``config_chat.drafting_agent``), one with
        internet access is the pack's (``Hub.is_web_agent``)."""
        from .. import config_chat
        if not member:
            return []
        who = {"id": member["id"], "kind": member.get("kind")}
        kinds = []
        if config_chat.drafting_agent(self.hub, {**member, "status": member.get("status") or "active"}):
            kinds.append("configuration")
        if self.hub.is_document_agent(member):
            kinds.append("documents")
        if self.hub.is_web_agent(who):
            kinds.append("internet")
        return kinds

    def _agent_card(self, member: dict | None) -> dict:
        """What the picker shows of an agent: its kinds and one line on what it is (its title, else what its kind does)."""
        kinds = self._agent_kinds(member)
        about = ((member or {}).get("title") or "").strip()
        if not about and kinds:
            about = self.KINDS[kinds[0]][1]
        if not about and member:
            skills = self._skill_titles(member)
            about = (("Skill: " if len(skills) == 1 else "Skills: ") + ", ".join(skills[:3])
                     + ("." if len(skills) <= 3 else ", and more.") if skills else "Works on the records you and it may both read.")
        return {"kinds": [{"id": k, "label": self.KINDS[k][0]} for k in kinds], "about": about}

    def _skill_titles(self, member: dict) -> list[str]:
        pack = self.hub.pack
        known = pack.all_skills() if pack else {}
        return [(known[s].title if s in known else s.replace("-", " ").replace("_", " ").capitalize())
                for s in (member.get("profile") or {}).get("skills") or []]

    def _agent_facts(self, me: dict, member: dict) -> dict:
        """The page's side panel on the agent: what it is, what it may do, its skills and, for an agent that answers
        from documents, the sources ``me`` may read (the rest only counted: never a title ``me`` may not read)."""
        kinds = self._agent_kinds(member)
        skills = self._skill_titles(member)
        facts = {"id": member["id"], "name": member["name"], "title": member.get("title") or "",
                 "kinds": [{"id": k, "label": self.KINDS[k][0]} for k in kinds], "skills": skills,
                 "href": f"/team/{member['id']}"}
        if "documents" in kinds:
            facts["may"] = ["Answers only from the documents listed here, and only from what you may read of them.",
                            "Changes nothing in Nova: it writes only its reply."]
            got = self._readable_sources(me, member["id"])
            facts["documents"] = {"items": got["sources"], "hidden": got["hidden"]} if got else {"items": [], "hidden": 0}
            facts["skills"] = []
            if self.hub.is_policy_owner(me):
                facts["href"] = f"/agents/{member['id']}"
            return facts
        may = ["Reads the records you and it may both read; each one it uses is listed here."]
        if "internet" in kinds:
            may.append(self.KINDS["internet"][1])
            from .. import web_access
            if not web_access.server_allows():
                may.append("Web access is off on this server, so it cannot read the web here.")
        else:
            may.append("Changes anything only as its role and yours both allow; what it does is on the track in its name.")
        may += [self.KINDS[k][1] for k in kinds if k != "internet"]
        return {**facts, "may": may}

    def _chat_out(self, me: dict, c: dict) -> dict:
        """A conversation for its person: each record it used named as they may see it (a record they may no longer
        read, or one withheld from them, is only its reference)."""
        try:
            agent = self.hub.member(c["agent"])
            who = {"agent_name": agent["name"], "agent_title": agent.get("title") or "",
                   "agent_facts": self._agent_facts(me, agent), "thinking_choices": self.chat.thinking_choices(agent),
                   "can_attach": not self.hub.is_document_agent(agent)}
        except Exception:  # noqa: BLE001 - an agent removed since: the conversation is still theirs to read
            who = {"agent_name": c["agent"], "agent_title": "", "can_attach": False}
        used, seen = [], {}
        for r in c.get("resources") or []:
            ref = r["ref"]
            if ref not in seen:
                seen[ref] = self._chat_ref(me, ref)
            used.append({**r, **seen[ref]})
        return {**c, **who, "resources": used, "keep": self._keep_types(me)}

    def _keep_types(self, me: dict) -> list[dict]:
        """What this person may keep an answer as (``keep.types``): the type, its label, the words "a ..." for it and
        where its new-record form is. A person who may make none is offered none."""
        from .. import keep
        from .records_pages import a_an
        return [{"type": k["type"], "label": k["label"], "phrase": a_an(schema.mid_sentence(k["label"])),
                 "href": f"/records/{k['type']}/new"} for k in keep.types(self.hub, me)]

    def _kept_part(self, me: dict, part: dict) -> dict:
        """A ``kept`` part for its viewer: where it went, named as they may see it (a record they may no longer
        reach is only its reference), so the page draws a link or plain words."""
        return {**part, **self._chat_ref(me, part.get("ref") or "")}

    def _chat_ref(self, me: dict, ref: str) -> dict:
        rtype, _, rid = ref.partition("/")
        rt = self.hub.record_type_for_reading(rtype)
        if not rt or not self.hub.may_read(me, rtype) or self.hub.kept_from(me, ref, reaching=True):
            return {"label": ref}
        rec = self.hub.records.read(rtype, rid)
        if not rec:
            return {"label": ref}
        rec = self.hub.redact(me, rec)
        key = (rec.get("meta") or {}).get("key")
        title = "" if visibility.withheld(rec) else self.hub.title(rec)
        label = " · ".join(x for x in (key, title) if x) or ref
        return {"label": label, "type": rt.label, "href": self.record_href(ref)}

    def _chat_msg(self, me: dict, m: dict) -> dict:
        out = {k: v for k, v in m.items() if v not in (None, [], False)}
        if any(p.get("kind") in ("kept", "attached") for p in out.get("parts") or ()):
            out["parts"] = [self._kept_part(me, p) if p.get("kind") in ("kept", "attached") else p
                            for p in out["parts"]]
        if m["role"] == "tool":
            out["line"] = self._chat_line(me, m)
            out["links"] = [{"ref": r, "href": self.record_href(r)} for r in m.get("refs") or []]
        return out

    def _chat_line(self, me: dict, m: dict) -> str:
        """What a tool call did, in a few words: a record it names, named as the fold of records the conversation
        used names it (``_chat_ref``); a reference that names no record, as the model wrote it."""
        a = m.get("args") if isinstance(m.get("args"), dict) else {}
        s = lambda k: str(a.get(k) or "").strip()

        def r(k):
            ref = self.hub.resolve_ref(s(k))
            return self._chat_ref(me, ref)["label"] if ref else s(k)
        plural = lambda t: ((self.hub.record_type(t) and self.hub.record_type(t).plural) or t or "records").lower()
        one = lambda t: schema.mid_sentence((self.hub.record_type(t) and self.hub.record_type(t).label) or t or "record")
        line = {"find": lambda: f"Looked up {s('key').upper()}",
                "search": lambda: (f"Searched {plural(s('type'))}" + (f" about {r('about')}" if s("about") else "")
                                   + (f" for “{s('text')}”" if s("text") else "")),
                "read": lambda: f"Read {r('ref')}",
                "describe": lambda: f"Looked at how {plural(s('type'))} are kept",
                "create": lambda: f"Created a {one(s('type'))}",
                "update": lambda: f"Changed {r('ref')}",
                "move": lambda: f"Moved {r('ref')} to {s('to')}",
                "start": lambda: f"Started {s('workflow')}" + (f" on {r('record')}" if s("record") else ""),
                # what other parts of Nova add to a chat (``CHAT_EXTENSIONS``): drafting configuration, reading documents
                "list_definitions": lambda: f"Listed the {self._defs_noun(s('what'))}s in force",
                "read_definition": lambda: f"Read the {self._defs_noun(s('what'))} {s('target')}",
                "draft_change": lambda: f"Drafted a change to the {self._defs_noun(s('what'))} {s('target')}",
                "sources_search": lambda: f"Searched its documents for “{s('query')}”",
                "sources_read": lambda: "Read more of a document",
                # the web: what was searched for, and the site read (never the whole address)
                "web_search": lambda: f"Searched the web for “{s('query')}”",
                "web_fetch": lambda: f"Read {self._host(s('url'))}"
                }.get(m.get("tool") or "")
        text = line() if line else f"Used {m.get('tool') or 'a tool'}"
        if not m.get("error"):
            return text
        # "Tried" is only for a call that failed or was refused, and it says why
        for past, plain in self._TRIED:
            if text.startswith(past + " ") or text == past:
                text = "to " + plain + text[len(past):]
                break
        else:
            text = "to " + text[0].lower() + text[1:]
        why = " ".join(str(m.get("body") or "").split())
        why = why.split(". ")[0].rstrip(".")
        why = why if len(why) <= 120 else why[:119].rstrip() + "…"
        return f"Tried {text}" + (f": {why}" if why else "")

    _TRIED = (("Looked up", "look up"), ("Looked at", "look at"), ("Searched", "search"), ("Read", "read"),
              ("Created", "create"), ("Changed", "change"), ("Moved", "move"), ("Started", "start"),
              ("Listed", "list"), ("Drafted", "draft"), ("Used", "use"))

    @staticmethod
    def _host(url: str) -> str:
        from urllib.parse import urlsplit
        try:
            return urlsplit(url).hostname or "a web page"
        except ValueError:
            return "a web page"

    @staticmethod
    def _defs_noun(what: str) -> str:
        return {"type": "record type", "agent_profile": "agent profile"}.get(what, what or "definition")

    def chat_dock(self, me: dict | None) -> str:
        """The button bottom right and its panel, on a person's pages only (not an agent's or a service's session,
        and not signed out)."""
        if not me or me.get("kind") != "person":
            return ""
        return ('<div class="chat-dock" data-chat-dock>'
                '<button type="button" class="chat-fab" aria-expanded="false" aria-controls="chat-panel" '
                'aria-keyshortcuts="Alt+K" accesskey="k" title="Talk to an agent">'
                '<svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" '
                'stroke-width="2" stroke-linejoin="round"><path d="M4 5h16v11H9l-5 4z"/><path d="M8 9h8M8 12h5"/>'
                '</svg><span class="visually-hidden">Talk to an agent</span></button>'
                '<section id="chat-panel" class="chat-panel" role="dialog" aria-modal="false" '
                'aria-labelledby="chat-head" hidden>'
                '<header class="chat-top"><button type="button" class="btn subtle chat-back" hidden>'
                '<span aria-hidden="true">&larr;</span><span class="visually-hidden"> Conversations</span></button>'
                '<h2 id="chat-head">Talk to an agent</h2><span class="spacer"></span>'
                '<a class="btn subtle chat-full" href="/chat" aria-label="Open in full window">'
                '<svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" '
                'stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 4h6v6M20 4l-8 8"/>'
                '<path d="M18 14v6H4V6h6"/></svg><span>Open in full window</span></a>'
                '<button type="button" class="btn subtle chat-close" aria-label="Close">&times;</button></header>'
                '<div class="chat-body"></div>'
                '<div class="visually-hidden" role="status" aria-live="polite" data-chat-announce></div>'
                '<form class="chat-say" hidden><label class="visually-hidden" for="chat-text">Your message</label>'
                '<textarea id="chat-text" name="body" rows="2" maxlength="4000" '
                'placeholder="Ask, or tell it what to do"></textarea>'
                '<button type="submit" class="btn primary">Send</button></form>'
                '</section></div>')
