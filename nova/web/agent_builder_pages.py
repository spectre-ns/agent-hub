"""Agents that answer from chosen documents: make one (``/agents/new``), review one, change one.

Only a policy owner proposes one, and a different policy owner approves it on its page, which shows everything it will
be: what it is for, its model, who may talk with it, and its whole source list (what each source names, and how many
documents), never a word from a document. Until then there is no agent to talk to (``Hub.propose_custom_agent``,
``Hub.approve_custom_agent``). Everything shown here that a person typed, or that came from a record (a name, a title, a
file's name), is escaped.
"""

from __future__ import annotations

import html
import re

from .. import sources
from ..hub import EVERYONE, Denied, Invalid, NotFound
from ..models import default_model

e = html.escape
AID = r"(?P<aid>docs-[a-z0-9-]+)"
SHOWN_FIND = 40

STYLE = ("<style>.ab-text{white-space:pre-wrap;overflow-wrap:anywhere;margin:0}"
         ".ab-src{display:flex;gap:8px;align-items:flex-start;margin:4px 0}.ab-src input{width:auto;min-height:0;"
         "margin:3px 0 0}.ab-src span{overflow-wrap:anywhere}.ab-facts{display:grid;grid-template-columns:max-content 1fr;"
         "gap:4px 16px;margin:0 0 12px}.ab-facts dt{font-weight:600}.ab-facts dd{margin:0;overflow-wrap:anywhere}"
         ".ab-find{display:flex;gap:8px;align-items:flex-end;flex-wrap:wrap}.ab-find label{flex:1 1 220px}"
         ".ab-find button{flex:0 0 auto}.ab-diff-del{background:var(--danger-bg)}.ab-diff-add{background:var(--success-bg)}"
         ".ab-chosen,.ab-results{list-style:none;margin:0;padding:0;border:1px solid var(--border);border-radius:4px}"
         ".ab-chosen li,.ab-results li{display:flex;gap:12px;align-items:center;justify-content:space-between;"
         "padding:8px 12px;border-bottom:1px solid var(--border)}.ab-chosen li:last-child,.ab-results li:last-child"
         "{border-bottom:0}.ab-chosen .what,.ab-results label{flex:1 1 auto;min-width:0;overflow-wrap:anywhere;margin:0}"
         ".ab-chosen button,.ab-results input{flex:0 0 auto}.ab-results input{width:auto;min-height:0;margin:0 8px 0 0}"
         ".ab-results label{display:flex;align-items:center;font-weight:400}.ab-empty{margin:0;padding:12px;border:1px dashed "
         "var(--border);border-radius:4px}.ab-row{display:flex;gap:8px;align-items:center}.ab-row input,.ab-row select"
         "{flex:1 1 auto;min-width:0;margin:0}.ab-row button{flex:0 0 auto}.ab-actions{display:flex;gap:8px;"
         "flex-wrap:wrap;align-items:center}.ab-actions form{margin:0}.ab-default{position:absolute;left:-9999px;"
         "width:1px;height:1px;overflow:hidden}.ab-block{display:flex;flex-direction:column;gap:8px}"
         ".ab-block>h3,.ab-block>h4{margin:0}"
         "@media (max-width:640px){.ab-facts{grid-template-columns:1fr}.ab-facts dt{margin-top:8px}"
         ".ab-chosen li{flex-wrap:wrap}.ab-row{flex-wrap:wrap}}</style>")


class AgentBuilderPages:
    def agent_builder_routes(self, R) -> None:
        R("GET", r"/agents", self.page_agents)
        R("GET", r"/agents/new", self.page_agent_new)
        R("POST", r"/agents/new", self.post_agent_new)
        R("GET", rf"/agents/{AID}", self.page_agent)
        R("GET", rf"/agents/{AID}/edit", self.page_agent_edit)
        R("POST", rf"/agents/{AID}/edit", self.post_agent_edit)
        R("POST", rf"/agents/{AID}/(?P<verb>approve|withdraw)", self.post_agent_verb)
        R("GET", rf"/api/agents/{AID}/sources", self.api_agent_sources)

    # ------------------------------------------------------------------------------------------------ who
    def _owner(self, req, what: str) -> dict:
        me = req["me"]
        if me.get("kind") != "person" or not self.hub.is_policy_owner(me):
            raise Denied(f"a policy owner {what}")
        return me

    # ------------------------------------------------------------------------------------------------ the list
    def page_agents(self, req):
        me = self._owner(req, "makes and approves agents that answer from documents")
        hub = self.hub
        rows = []
        for aid in hub.custom_agents():
            vers = hub.custom_agent_versions(aid)
            cur = next((v for v in vers if v["status"] == "active"), None)
            prop = next((v for v in vers if v["status"] == "proposed"), None)
            row = cur or prop or vers[0]
            state = ("<span class=\"badge active\">in force</span>" if cur else
                     "<span class=\"badge proposed\">waiting for approval</span>" if prop else
                     '<span class="badge">not in force</span>')
            if cur and prop:
                state += ' <span class="badge proposed">a change waits</span>'
            rows.append(f'<tr><td data-label="Agent"><a href="/agents/{e(aid)}">{e(row["name"])}</a></td>'
                        f'<td data-label="State">{state}</td><td data-label="Sources" class="num">'
                        f'{len(row["sources"])}</td><td data-label="Proposed by">{self.who(row["author"])}</td></tr>')
        table = ("<div class='tablewrap'><table><thead><tr><th scope='col'>Agent</th><th scope='col'>State</th>"
                 "<th scope='col' class='num'>Sources</th><th scope='col'>Proposed by</th></tr></thead><tbody>"
                 + "".join(rows) + "</tbody></table></div>") if rows else (
            "<p class='muted'>No agent answers from documents yet.</p>")
        body = (STYLE + "<p class='muted'>An agent made here answers questions from the documents you choose, and "
                "from nothing else. It changes nothing in Nova. You propose it; a different policy owner approves it "
                "before anyone can talk to it.</p><p><a class='btn primary' href='/agents/new'>New agent</a></p>" + table)
        return self.layout(req, "Agents that answer from documents", body, crumbs=[("/settings", "Settings"),
                                                                                   (None, "Document agents")])

    # ------------------------------------------------------------------------------------------------ the form
    def _models_on_premises(self, current: str = "") -> list[str]:
        got = [r["spec"] for r in self.hub.models.offered()["models"] if not r.get("hosted")]
        default = default_model()
        out = [m for m in dict.fromkeys([default, *got]) if not self.hub.off_premises(m)]
        if current and current not in out:
            out.append(current)
        return out

    @staticmethod
    def _ab_many(f: dict, k: str) -> list:
        return f.get(k, []) if isinstance(f.get(k), list) else ([f[k]] if f.get(k) else [])

    def _chosen(self, f: dict, fixed: list[dict] | None = None, *, pending: bool = True) -> list[str]:
        """The sources chosen: those kept in the form, and (``pending``) what was ticked, picked or typed but not yet
        added; a change form not yet touched starts from what is in force."""
        out = list(self._ab_many(f, "src"))
        if pending:
            out += self._ab_many(f, "pick") + self._ab_typed(f) + ([str(f["add_type"])] if f.get("add_type") else [])
        if fixed is not None and not f:
            out = [sources.source_id(x) for x in fixed]
        return list(dict.fromkeys(out))

    @staticmethod
    def _ab_typed(f: dict) -> list[str]:
        return [ln.strip() for ln in str(f.get("extra", "")).splitlines() if ln.strip()]

    def _found(self, me: dict, q: str) -> list[dict]:
        """Records a person may read that hold words or files, matching ``q`` (as the search box finds them)."""
        hub, out = self.hub, []
        if not q.strip():
            return out
        for rec in hub.search_records(me, None, text=q, limit=SHOWN_FIND):
            ref = f"{rec['resourceType']}/{rec['id']}"
            rt = hub.record_type_for_reading(rec["resourceType"])
            if rt is None or not (any(x["type"] in ("markdown", "text", "attachment") for x in rt.fields)):
                continue
            out.append({"ref": ref, "title": hub.title(rec) or ref, "type": rt.label, "tree": bool(rt.parent)})
        return out

    def _types_offered(self, me: dict) -> list[dict]:
        hub, out = self.hub, []
        for tid, rt in sorted(hub.record_types().items()):
            if rt.abstract or not hub.may_read(me, tid):
                continue
            if any(x["type"] in ("markdown", "text", "attachment") for x in rt.fields):
                out.append({"id": tid, "label": rt.plural})
        return out

    def _form(self, req, *, action: str, f: dict, error: str = "", aid: str = "", fixed_model: str = "") -> str:
        me, hub = req["me"], self.hub
        base = hub.db.agent_source_versions.find_one({"agent_id": aid, "status": "active"}) if aid else None
        chosen = self._chosen(f, base["sources"] if base else None, pending=False)
        found = self._found(me, str(f.get("q", "")))
        rows = []
        for sid in chosen:
            try:
                d = sources.describe(hub, me, sources.parse_source(sid))
            except sources.SourceError:
                d = {"id": sid, "label": sid + " (not a source)", "readable": False, "documents": None, "kind_word": ""}
            warn = "" if d["readable"] else ' <span class="badge">you may not read this</span>'
            n = "" if d["documents"] is None else f'; {d["documents"]} document{"" if d["documents"] == 1 else "s"}'
            rows.append(f'<li><span class="what"><input type="hidden" name="src" value="{e(sid)}">{e(d["label"])} '
                        f'<small class="muted">({e(d["kind_word"])}{n})</small>{warn}</span>'
                        f'<button name="remove" value="{e(sid)}" class="secondary" formnovalidate '
                        f'aria-label="Remove {e(d["label"])}">Remove</button></li>')
        chosen_html = (f'<ul class="ab-chosen">{"".join(rows)}</ul>' if rows else
                       '<p class="ab-empty muted">Nothing chosen yet. Add documents below.</p>')
        hits = []
        for r in found:
            for sid, word in ((f"record:{r['ref']}", ""), (f"tree:{r['ref']}", " and everything under it")):
                if sid in chosen or (word and not r["tree"]):
                    continue
                hits.append(f'<li><label><input type="checkbox" name="pick" value="{e(sid)}">'
                            f'<span>{e(r["type"])}: {e(r["title"])}{e(word)}</span></label></li>')
        q = str(f.get("q", "")).strip()
        results = (f'<ul class="ab-results">{"".join(hits)}</ul><div><button name="action" value="add" '
                   f'class="secondary" formnovalidate>Add ticked</button></div>' if hits else
                   (f'<p class="muted">No record you may read matches &ldquo;{e(q)}&rdquo;.</p>' if q else ""))
        types = [t for t in self._types_offered(me) if f"type:{t['id']}" not in chosen]
        every = "".join(f'<option value="type:{e(t["id"])}">All {e(t["label"].lower())}</option>' for t in types)
        talk = list(f.get("roles", [])) if isinstance(f.get("roles"), list) else ([f["roles"]] if f.get("roles") else [])
        if not talk and not f.get("name"):
            talk = base["talk_roles"] if base else [EVERYONE]
        roles = [{"id": EVERYONE, "name": "Everyone who works here"}] + [r for r in hub.roles() if r["id"] != EVERYONE]
        boxes = "".join(f'<label class="radio multi"><input type="checkbox" class="opt-input" name="roles" '
                        f'value="{e(r["id"])}"{" checked" if r["id"] in talk else ""}> {e(r["name"])}</label>'
                        for r in roles)
        model = fixed_model or str(f.get("model") or default_model())
        if fixed_model:
            model_field = (f'<p><b>Model</b>: {e(fixed_model)} <small class="muted">(on the premises; changed by '
                           f'proposing a change to its profile on its page in the team)</small></p>')
        else:
            opts = "".join(f'<option value="{e(m)}"{" selected" if m == model else ""}>{e(m)}</option>'
                           for m in self._models_on_premises(model))
            model_field = (f'<div class="field"><label>Model<select name="model">{opts}</select></label>'
                           f'<small class="help">Only models on the premises are offered: what a document says does '
                           f'not leave them.</small></div>')
        err = f'<div class="flash error" role="alert"><p>{e(error)}</p></div>' if error else ""
        what = "Propose the change" if aid else "Propose the agent"
        return (STYLE + err + f'<form method="post" action="{e(action)}" class="card stack">'
                f'<button name="action" value="find" class="ab-default" tabindex="-1" aria-hidden="true" '
                f'formnovalidate>Find</button>'
                f'<div class="field"><label>Name *<input name="name" required maxlength="80" '
                f'value="{e(str(f.get("name", base["name"] if base else "")))}"></label></div>'
                f'<div class="field"><label>One line about it<input name="title" maxlength="120" '
                f'value="{e(str(f.get("title", base["title"] if base else "")))}"></label></div>'
                f'<div class="field"><label>What it is for *<textarea name="instructions" rows="6" required '
                f'minlength="20" maxlength="6000">{e(str(f.get("instructions", base["instructions"] if base else "")))}'
                f'</textarea></label><small class="help">It is told this, and the policy owner who approves it reads '
                f'it. It always answers only from its sources and says when they do not cover a question.</small></div>'
                f'<div class="ab-block"><h3>Chosen sources</h3><p class="muted">What it reads: only these, and only '
                f'what you may read. Each person who asks sees only the passages of sources they may read '
                f'themselves.</p>{chosen_html}</div>'
                f'<div class="ab-block"><h3>Add documents</h3><div class="ab-row"><input type="search" name="q" '
                f'aria-label="Find records by their words" value="{e(q)}" placeholder="Find a page or document by its '
                f'words: handbook, onboarding, policy"><button name="action" value="find" class="secondary" '
                f'formnovalidate>Find</button></div>{results}</div>'
                f'<div class="ab-block"><h3>Add every record of a type</h3><div class="ab-row"><select name="add_type" '
                f'aria-label="A type of record"><option value="">Choose a type</option>{every}</select>'
                f'<button name="action" value="add" class="secondary" formnovalidate>Add</button></div></div>'
                f'<details class="advanced"><summary>Advanced: type sources by reference</summary><div class="field">'
                f'<label>One on each line<textarea name="extra" rows="3" class="mono" '
                f'placeholder="record:Type/&hellip;">{e(str(f.get("extra", "")))}</textarea></label>'
                f'<small class="help">record:Type/id, files:Type/id, tree:Type/id or type:Type. Press Add (above) to '
                f'put them in the list.</small><button name="action" value="add" class="secondary" '
                f'formnovalidate>Add</button></div></details>'
                f'<fieldset class="choices options"><legend>Who may talk with it</legend>{boxes}</fieldset>'
                f'{model_field}'
                f'<div class="field"><label>Why (for the reviewer)<input name="note" maxlength="300" '
                f'value="{e(str(f.get("note", "")))}"></label></div>'
                f'<div><button name="action" value="propose" class="primary">{what}</button></div></form>')

    def page_agent_new(self, req, f=None, error: str = ""):
        self._owner(req, "makes agents that answer from documents")
        body = ("<p class='muted'>You propose it and a different policy owner approves it. Nobody can talk with it "
                "until then.</p>" + self._form(req, action="/agents/new", f=f or {}, error=error))
        return self.layout(req, "New agent", body, crumbs=[("/agents", "Document agents"), (None, "New agent")])

    def _spec(self, f: dict, req) -> dict:
        return {"name": f.get("name", ""), "title": f.get("title", ""), "instructions": f.get("instructions", ""),
                "sources": self._chosen(f), "talk_roles": self._ab_many(f, "roles"), "model": f.get("model") or ""}

    def _post_form(self, req, aid: str = ""):
        from .server import Rendered, Redirect
        me, hub = self._owner(req, "proposes agents that answer from documents"), self.hub
        f = self.form(req)
        again = (lambda msg="": self.page_agent_edit(req, aid, f, msg) if aid else self.page_agent_new(req, f, msg))
        act = f.get("action")
        if "remove" in f or act in ("find", "add"):
            chosen = self._chosen(f, pending=False)
            problem = ""
            if "remove" in f:
                chosen = [c for c in chosen if c != f["remove"]]
            elif act == "add":
                for sid in self._ab_many(f, "pick") + self._ab_typed(f) + ([str(f["add_type"])] if f.get("add_type") else []):
                    try:
                        sources.parse_source(sid)
                    except sources.SourceError as exc:
                        problem = str(exc)
                        continue
                    chosen.append(sid)
                if not problem:
                    for k in ("pick", "extra", "add_type"):
                        f.pop(k, None)
                else:
                    f.pop("pick", None)
                    f.pop("add_type", None)
            f.pop("remove", None)
            f["src"] = list(dict.fromkeys(chosen))
            return again(problem)
        try:
            row = hub.propose_custom_agent(me, self._spec(f, req), str(f.get("note", "")), agent_id=aid or None)
        except (Denied, Invalid, NotFound, sources.SourceError) as exc:
            raise Rendered(422, again(str(exc))) from None
        try:
            sources.warm(hub, row["sources"], budget=10.0)  # the author's own reading, so the reviewer sees it indexed
        except Exception:  # noqa: BLE001 - it is read when first asked for
            pass
        raise Redirect(f"/agents/{row['agent_id']}")

    def post_agent_new(self, req):
        return self._post_form(req)

    def page_agent_edit(self, req, aid, f=None, error: str = ""):
        self._owner(req, "proposes changes to agents that answer from documents")
        hub = self.hub
        agent = hub.member(aid)
        base = hub.db.agent_source_versions.find_one({"agent_id": aid, "status": "active"})
        if base is None or agent["status"] != "active":
            raise NotFound("there is no such agent in force")
        body = ("<p class='muted'>A change is a new proposal: what is in force stays so until a different policy owner "
                "approves it.</p>" + self._form(req, action=f"/agents/{aid}/edit", f=f or {}, error=error, aid=aid,
                                               fixed_model=agent["profile"].get("model") or ""))
        return self.layout(req, f"Change {agent['name']}", body, crumbs=[("/agents", "Document agents"),
                                                                         (f"/agents/{aid}", agent["name"]),
                                                                         (None, "Change")])

    def post_agent_edit(self, req, aid):
        return self._post_form(req, aid)

    # ------------------------------------------------------------------------------------------------ the review page
    def _role_names(self, ids: list[str]) -> str:
        names = {r["id"]: r["name"] for r in self.hub.roles()}
        names[EVERYONE] = "Everyone who works here"
        return ", ".join(e(names.get(r, r)) for r in ids) or "nobody"

    def _source_table(self, me: dict, specs: list[dict], diff: list[dict] | None = None) -> str:
        """The whole source list: what each names and how many documents. One the viewer may not read is shown by its
        kind and ref alone (no title, no count): never a word of what is in them."""
        rows, old = [], {sources.source_id(x) for x in diff or []}
        for spec in specs:
            d = sources.describe(self.hub, me, spec)
            mark = "" if diff is None or d["id"] in old else ' <span class="badge proposed">added</span>'
            note = "" if d["readable"] else ' <span class="badge">you may not read it</span>'
            rows.append(f'<tr><td data-label="Source">{e(d["label"])}{mark}{note}</td>'
                        f'<td data-label="What it takes">{e(d["kind_word"])}</td>'
                        f'<td data-label="Documents" class="num">{"" if d["documents"] is None else d["documents"]}</td>'
                        f'<td data-label="Ref"><code>{e(d["id"])}</code></td></tr>')
        for sid in sorted(old - {sources.source_id(x) for x in specs}):
            rows.append(f'<tr class="ab-diff-del"><td data-label="Source">{e(sid)} <span class="badge">taken away'
                        f'</span></td><td></td><td></td><td></td></tr>')
        return ("<div class='tablewrap'><table><thead><tr><th scope='col'>Source</th><th scope='col'>What it takes"
                "</th><th scope='col' class='num'>Documents</th><th scope='col'>Ref</th></tr></thead><tbody>"
                + "".join(rows) + "</tbody></table></div>")

    def _version_view(self, me: dict, v: dict, *, base: dict | None) -> str:
        model_on = not self.hub.off_premises(v["model"])
        facts = (f'<dl class="ab-facts"><dt>Name</dt><dd>{e(v["name"])}</dd>'
                 f'<dt>About</dt><dd>{e(v["title"] or "")}</dd>'
                 f'<dt>Model</dt><dd>{e(v["model"])} <span class="badge {"active" if model_on else ""}">'
                 f'{"on the premises" if model_on else "OFF THE PREMISES"}</span></dd>'
                 f'<dt>Who may talk with it</dt><dd>{self._role_names(v["talk_roles"])}</dd>'
                 f'<dt>Sponsor</dt><dd>{self.who(v["sponsor"])}</dd></dl>')
        before = ""
        if base and base["instructions"] != v["instructions"]:
            before = (f'<h3>Instructions in force now</h3><div class="card"><p class="ab-text">'
                      f'{e(base["instructions"])}</p></div>')
        return (facts + f'<h3>What it is for{" (proposed)" if base else ""}</h3><div class="card">'
                f'<p class="ab-text">{e(v["instructions"])}</p></div>{before}'
                f'<h3>Sources ({len(v["sources"])})</h3>' + self._source_table(me, v["sources"],
                                                                                  base["sources"] if base else None))

    def page_agent(self, req, aid):
        me, hub = self._owner(req, "reviews agents that answer from documents"), self.hub
        vers = hub.custom_agent_versions(aid)
        if not vers:
            raise NotFound("there is no such agent")
        cur = next((v for v in vers if v["status"] == "active"), None)
        prop = next((v for v in vers if v["status"] == "proposed"), None)
        member = hub.db.members.get(aid)
        out = [STYLE]
        if prop:
            btns, cannot = "", ""
            if prop["author"] != me["id"]:
                hidden = sources.unreadable(hub, me, prop["sources"])
                if hidden:
                    them = "it" if len(hidden) == 1 else "them"
                    cannot = (f'<p class="flash error" role="alert">You may not read {e(", ".join(hidden))}, so you '
                              f'cannot approve this agent: a policy owner who can read {them} must approve it.</p>')
                else:
                    btns += (f'<form method="post" action="/agents/{e(aid)}/approve" class="inline"><input '
                             f'type="hidden" name="version" value="{prop["version"]}"><button class="primary" '
                             f'data-confirm="Approve this agent? You sign it, and it will answer from every source '
                             f'listed here.">Approve version {prop["version"]}</button></form>')
            btns += (f'<form method="post" action="/agents/{e(aid)}/withdraw" class="inline"><input type="hidden" '
                     f'name="version" value="{prop["version"]}"><button class="secondary">'
                     f'{"Withdraw" if prop["author"] == me["id"] else "Decline"}</button></form>')
            who = "You proposed" if prop["author"] == me["id"] else f'{self.member_name(prop["author"])} proposed'
            out.append(f'<div class="card" id="proposed"><p><b>Waiting for a second policy owner.</b> {e(who)} '
                       f'{"this agent" if cur is None else "a change to this agent"}'
                       f'{": " + e(prop["note"].rstrip(". ")) if prop["note"] else ""}. '
                       + ("Nobody can talk with it until it is approved. " if cur is None else
                          "What is in force stays so until then. ")
                       + 'Read everything below: its instructions, its model, who may talk with it, and every source '
                         'it will read.</p>' + self._version_view(me, prop, base=cur)
                       + f'{cannot}<div class="ab-actions">{btns}</div></div>')
        if cur:
            may = ""
            if member and member["status"] == "active":
                talk = (f'<a class="btn primary" href="/chat?new=1&amp;agent={e(aid)}">Talk with it</a> '
                        if hub.may_talk(hub.member(me["id"]), member) else "")
                may = f'<p>{talk}<a class="btn" href="/agents/{e(aid)}/edit">Propose a change</a></p>'
            else:
                may = '<p class="muted">It is switched off.</p>'
            out.append(f'<h2>In force: version {cur["version"]}</h2>' + self._version_view(me, cur, base=None) + may)
            idx = sources.indexed_for(hub, me, cur["sources"])  # of the documents this owner may read, not all of them
            out.append(f"<p class='muted'>{idx} document(s) you may read are in its index so far.</p>")
        hist = "".join(f'<tr><td data-label="Version">v{v["version"]}</td><td data-label="Status"><span class="badge '
                       f'{e(v["status"])}">{e(v["status"])}</span></td><td data-label="Proposed by">'
                       f'{self.who(v["author"])}</td><td data-label="Approved by">'
                       f'{self.who(v["approved_by"]) if v["approved_by"] else ""}</td>'
                       f'<td data-label="Why">{e(v["note"] or "")}</td></tr>' for v in vers)
        out.append(f"<details><summary>Versions ({len(vers)})</summary><div class='tablewrap'><table><thead><tr>"
                   f"<th scope='col'>Version</th><th scope='col'>Status</th><th scope='col'>Proposed by</th>"
                   f"<th scope='col'>Approved by</th><th scope='col'>Why</th></tr></thead><tbody>{hist}</tbody></table>"
                   f"</div></details>")
        name = (cur or prop or vers[0])["name"]
        return self.layout(req, name, "".join(out), crumbs=[("/agents", "Document agents"), (None, name)])

    def post_agent_verb(self, req, aid, verb):
        from .server import Redirect
        me, hub = req["me"], self.hub
        f = self.form(req)
        try:
            version = int(f.get("version", ""))
        except ValueError:
            raise Invalid("which version?") from None
        if verb == "approve":
            hub.approve_custom_agent(me, aid, version)
            ver = sources.active_version(hub, aid)
            try:
                sources.warm(hub, ver["sources"], budget=20.0)  # read once now, so the first question is not slow
            except Exception:  # noqa: BLE001 - it is read when first asked for
                pass
        else:
            hub.withdraw_custom_agent(me, aid, version, str(f.get("reason", "")))
        raise Redirect(f"/agents/{aid}")

    # ------------------------------------------------------------------------------------------------ for the chat page
    def _readable_sources(self, me: dict, aid: str) -> dict | None:
        """What a person talking with a document agent may be told of it: its purpose, its model, and the sources they
        may read (``sources.describe`` gives a source they may not read no title: it is only counted). None when there
        is no such agent in force or the person may not talk with it."""
        hub = self.hub
        agent = hub.db.members.get(aid)
        ver = sources.active_version(hub, aid) if agent else None
        if ver is None or me.get("kind") != "person" or not hub.may_talk(hub.member(me["id"]), agent):
            return None
        items, hidden = [], 0
        for spec in ver["sources"]:
            d = sources.describe(hub, me, spec)
            if d["readable"]:
                items.append({k: d[k] for k in ("id", "kind", "label", "href", "documents")})
            else:
                hidden += 1
        return {"agent": aid, "name": ver["name"], "purpose": ver["instructions"], "model": ver["model"],
                "kind": "documents", "sources": items, "hidden": hidden}

    def api_agent_sources(self, req, aid):
        got = self._readable_sources(req["me"], aid)
        if got is None:
            raise NotFound("there is no such agent")
        return got
