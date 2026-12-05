"""Pages for any record of any type (a patient, a controlled document, a CAPA), and for modules.

Nothing here knows a type: the page is drawn from the record type (its fields, lifecycle and signatures), and every
read, write, move and signature goes through the hub, which checks it. The server adds no permissions.
"""

from __future__ import annotations

import html
import itertools
import json
import logging
import re
import urllib.parse

from .. import markup
from .. import pack as packmod
from .. import export as exportmod
from .. import defaults, keep, listing, schema, visibility
from ..schema import a_an  # noqa: F401  (said here too: pages and web modules import it from this module)
from ..hub import Conflict, HubError, Denied, Invalid, NotFound
from .. import clock, decimals

e = html.escape
log = logging.getLogger(__name__)
SIMPLE, NESTED, SCALAR = schema.FORM_SIMPLE, schema.FORM_NESTED, schema.SCALAR  # what a form can edit
# shown in the browser; anything else is downloaded. Every file is served sandboxed, with no scripts.
INLINE = {"application/pdf", "image/png", "image/jpeg", "image/gif", "image/webp", "text/plain"}


def lines_html(text: str) -> str:
    """Text as a reader reads it: in the page's own type, its line breaks kept (never a code box)."""
    return f'<div class="lines">{e(text)}</div>' if "\n" in text else e(text)


DATE_IN_TEXT = re.compile(r"\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2})?")


def keep_dates(text: str) -> str:
    """A title as HTML whose dates are never broken across lines ("due 2026-" / "12-29"): each date it holds is
    kept whole, the rest wraps as words do."""
    return DATE_IN_TEXT.sub(lambda m: f'<span class="nobr">{m.group(0)}</span>', e(str(text)))


def ran_summary(ran: list[dict]) -> str:
    """What a move ran, in one line: "3 automations ran, 1 record started" (and what did not go through or waits)."""
    n = lambda k, one, many: f"{k} {one if k == 1 else many}"
    done = sum(1 for a in ran if a.get("state") == "done")
    failed = sum(1 for a in ran if a.get("state") == "failed")
    held = sum(1 for a in ran if a.get("state") == "held")
    going = sum(1 for a in ran if a.get("state") in ("queued", "running"))
    started = sum(len(a.get("started") or []) for a in ran if not a.get("hidden"))
    unsent = sum(1 for a in ran if a.get("message") in ("failed", "refused") and not a.get("hidden"))
    parts = ([n(done, "automation", "automations") + " ran"] if done else []) \
        + ([n(going, "automation", "automations") + " under way"] if going else []) \
        + ([n(failed, "automation", "automations") + " did not go through"] if failed else []) \
        + ([n(held, "automation", "automations") + " waiting"] if held else []) \
        + ([n(unsent, "message", "messages") + " not delivered"] if unsent else []) \
        + ([n(started, "record", "records") + " started"] if started else [])
    return ", ".join(parts) or "Nothing ran"


class Download(tuple):
    """(headers, body): bytes a route returns as they are, on a page or on the API."""


def file_response(data: bytes, meta: dict) -> Download:
    ctype = meta["contentType"]
    name = meta["name"]
    ascii_name = re.sub(r'[^A-Za-z0-9._ -]', "_", name)[:100] or "file"
    how = "inline" if ctype in INLINE else "attachment"
    csp = "default-src 'none'" + ("" if ctype == "application/pdf" else "; sandbox")  # a PDF viewer needs no sandbox
    return Download(({"Content-Type": ctype + ("; charset=utf-8" if ctype == "text/plain" else ""),
                      "Content-Disposition": f'{how}; filename="{ascii_name}"; '
                                             f"filename*=UTF-8''{urllib.parse.quote(name)}",
                      "Content-Security-Policy": csp}, data))


def multipart(req) -> dict:
    """A multipart/form-data body: {name: str} for fields, {name: (filename, content_type, bytes)} for files; a
    repeated field becomes a list, as in a plain form, and so do the files of one input that takes several."""
    import email.parser
    import email.policy
    ctype = (req.get("headers") or {}).get("content-type", "")
    if not ctype.lower().startswith("multipart/form-data"):
        raise Invalid("send the file as multipart/form-data")
    msg = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(
        b"Content-Type: " + ctype.encode("latin-1") + b"\r\n\r\n" + (req["body"] or b""))
    out: dict = {}
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        data = part.get_payload(decode=True) or b""
        v = (part.get_filename(), part.get_content_type(), data) if part.get_filename() is not None else \
            data.decode("utf-8", "replace")
        out[name] = v if name not in out else (out[name] if isinstance(out[name], list) else [out[name]]) + [v]
    return out


PICK = 300  # options a picker lists; past this it is a search box
REQ = '<span class="req" aria-hidden="true"> *</span>'  # a required field's marker (the control says required)
REQ_NOTE = f'<p class="muted req-note">{REQ.replace(" *", "*")} required</p>'
_IDS = itertools.count(1)  # control ids: unique on a page, and against a page a dialog opens over


class _Without:
    """A record type seen without some of its fields (those a form does not offer)."""

    def __init__(self, rt, skip):
        self._rt, self.fields = rt, [f for f in rt.fields if f["name"] not in skip]

    def __getattr__(self, k):
        return getattr(self._rt, k)


class RecordPages:
    @staticmethod
    def refusal_html(error, lead: str = "", doing: str = "") -> str:
        """A refusal in words, as every page that was refused shows it: its message (after ``lead``), then each of
        the reasons it carries (``HubError.problems``) that is not the message itself, as a list: what was wrong, not
        only that something was. ``error``: the refusal, or its words. ``doing``: for a record's form ("save",
        "create"), the refusal that only says "the bug has problems" reads "Can't save this bug" instead."""
        msg = str(error)
        probs_of = getattr(error, "problems", None)
        if doing and probs_of and (m := re.fullmatch(r"the (.+) has problems", msg)):
            msg = f"Can't {doing} this {m.group(1)}"
        probs = list(dict.fromkeys(str(p) for p in (probs_of or []) if str(p) not in ("", msg)))
        return (f"<p>{e(lead)}{e(msg)}</p>"
                + (f'<ul class="problems">{"".join(f"<li>{e(p)}</li>" for p in probs)}</ul>' if probs else ""))

    def member_choices(self, f: dict, current=None) -> list[dict]:
        """Whom a member field, or a table's member column, offers: the active people, and the active agents too
        when the field says an agent may be chosen (``agents = true``); of those, only who holds one of its ``roles``
        when it has them; with whoever it names now kept, so a form saved again keeps them. A save that adds anyone
        else is refused (``Hub._check_people_named``, ``Hub._role_problems``; a step's, ``Engine._pick_problems``).
        A step's answer field may carry ``_agents``, the ids of the agents that could take the work it names
        (``Engine.answer_agents``): no other agent is offered. ``_about``: the record the step's work is about, from
        ``Engine.fields_for``: only those who may be given work about it (``Engine.may_be_given``) are offered.
        ``_team_of``: the scope record a record's own field falls under, when it lists its members or is limited
        (``Hub.scope_to_name_in``): only those it may name are offered, whoever is named now kept and shown;
        ``_reach_of``: the same for a field that stamps who raised the record, bound by who reaches the scope alone."""
        kinds = ("person", "agent") if f.get("agents") else ("person",)
        out = [m for k in kinds for m in self.hub.members(k) if m["status"] == "active"]
        if "_agents" in f:
            out = [m for m in out if m["kind"] != "agent" or m["id"] in f["_agents"]]
        if f.get("roles"):
            held = {m["id"] for r in f["roles"] for m in self.hub.active_holders(r)}
            out = [m for m in out if m["id"] in held]
        if f.get("_about"):  # a step's answer about a record: only those it may be given to (its scope's members)
            out = [m for m in out if self.hub.engine.may_be_given(m, f["_about"])]
        if f.get("_team_of"):  # a record's own field, its scope listing members: only those (``Hub.may_be_named_in``)
            out = [m for m in out if self.hub.may_be_named_in(m, f["_team_of"])]
        if f.get("_reach_of"):  # a stamp field (who raised it): not the team, but those who reach the scope
            out = [m for m in out if self.hub.reach(m).reaches(f["_reach_of"])]
        have = {m["id"] for m in out}
        for v in current if isinstance(current, list) else [current]:
            mid = v.removeprefix("member:") if isinstance(v, str) and v else None
            if mid and mid not in have and self.hub.db.members.exists({"_id": mid}) and (
                    not f.get("_about") or self.hub.engine.may_be_given(self.hub.member(mid), f["_about"])):
                out.append(self.hub.member(mid))
                have.add(mid)
        return sorted(out, key=lambda m: m["name"].lower())

    def record_routes(self, R):
        R("GET", r"/records", self.page_record_types)
        R("GET", r"/records/(?P<rtype>[A-Za-z][\w]*)", self.page_records)
        R("POST", r"/records/(?P<rtype>[A-Za-z][\w]*)", self.post_record_create)
        R("GET", r"/records/(?P<rtype>[A-Za-z][\w]*)/new", self.page_record_new)
        R("GET", r"/create", self.page_create)
        R("GET", r"/me/filters", self.page_saved_filters)
        R("POST", r"/me/filters", self.post_filter_save)
        R("POST", r"/me/filters/(?P<fid>[\w-]+)/(?P<verb>rename|delete)", self.post_filter_change)
        R("GET", r"/records/(?P<rtype>[A-Za-z][\w]*)/export", self.page_export_list)  # before a record's own page
        R("GET", r"/records/(?P<rtype>[A-Za-z][\w]*)/import", self.page_import)
        R("POST", r"/records/(?P<rtype>[A-Za-z][\w]*)/import", self.post_import)
        R("POST", r"/api/records/(?P<rtype>[A-Za-z][\w]*)/(?:\$|%24)import", self.api_import)
        R("GET", r"/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/export", self.page_export_record)
        R("GET", r"/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/trace", self.get_trace)
        R("GET", r"/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)", self.page_record)
        R("GET", r"/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/activity", self.page_record_activity)
        R("GET", r"/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/journey", self.page_record_journey)
        R("POST", r"/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/(?P<verb>edit|move|sign)", self.post_record)
        R("GET", r"/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/move", self.page_move)
        R("POST", r"/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/place", self.post_place)
        R("POST", r"/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/attach", self.post_attach)
        R("GET", r"/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/link", self.page_link)
        R("POST", r"/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/(?P<verb>link|unlink)", self.post_link)
        R("POST", r"/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/(?P<verb>follow|unfollow)", self.post_follow)
        R("POST", r"/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/override", self.post_override)
        R("GET", r"/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/kind", self.page_kind)
        R("POST", r"/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/kind", self.post_kind)
        R("POST", r"/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/repin", self.post_repin)
        R("GET", r"/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/files/(?P<blob>[0-9a-f]{64})", self.get_file)
        R("GET", r"/api/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/files/(?P<blob>[0-9a-f]{64})", self.get_file)
        R("POST", r"/api/files/(?P<rtype>[A-Za-z][\w]*)", self.api_add_file)
        R("GET", r"/api/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/signatures", self.api_signatures)
        R("POST", r"/api/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/signatures", self.api_sign)
        R("GET", r"/api/records/(?P<rtype>[A-Za-z][\w]*)/(?P<rid>[\w.-]+)/history", self.api_history)
        R("GET", r"/views/(?P<vid>[a-z][a-z0-9-]*)", self.page_view)
        R("GET", r"/modules", self.page_modules)
        R("POST", r"/modules", self.post_module)
        R("GET", r"/modules/(?P<mid>[a-z][a-z0-9-]*)", self.page_module)
        R("POST", r"/modules/(?P<mid>[a-z][a-z0-9-]*)/(?P<verb>upgrade|remove|review-code)", self.post_module_verb)

    # ------------------------------------------------------------------------------------------ export
    # Each is a small dialog (``data-modal``) listing the formats in plain words; choosing one downloads the file
    # (``?format=``). What goes out is a read on the track, as opening it is (nova/export.py).
    def _export_pick(self, items: list[tuple[str, str, str]]) -> str:
        """``items``: (href, format, hint). The print view opens in a tab of its own, the rest download."""
        out = []
        for href, fmt, hint in items:
            label, _, ext, what = exportmod.FORMATS[fmt]
            how = ' target="_blank" rel="noopener"' if fmt == "print" else " download"
            out.append(f'<li><a href="{e(href)}"{how} data-export="{e(fmt)}"><b>{e(label)}</b>'
                       f'<span class="muted">{e(hint or what)}</span></a></li>')
        return f'<ul class="pick">{"".join(out)}</ul>'

    def _export_page(self, req, title: str, intro: str, picks: str, crumbs, note: str = "") -> str:
        body = (f'<div data-modal-body><p>{intro}</p>{picks}'
                + (f'<p class="muted" role="note">{e(note)}</p>' if note else "")
                + '<p class="muted">Each record in the file is recorded as read by you, as opening it is. Keep the '
                  'file as safely as the record itself.</p></div>')
        return self.layout(req, title, body, crumbs=crumbs)

    @staticmethod
    def _download(x) -> Download:
        return Download((x.headers(), x.body))

    def _format(self, req) -> str | None:
        return (req["query"].get("format") or "").strip().lower() or None

    def page_export_record(self, req, rtype, rid):
        me, hub = req["me"], self.hub
        ref = f"{rtype}/{rid}"
        fmt = self._format(req)
        if fmt:
            return self._download(exportmod.record(hub, me, ref, fmt))
        rt = hub.record_type(rtype)
        if not rt or rtype in hub.member_types():
            raise NotFound(f"there is no {ref}")
        hub.require(me, "reader", f"data_class:{rt.data_class}", f"read {hub.records_words(rtype)}")
        rec = hub.read_record(me, ref)  # refused when out of their reach, as opening it is
        base = f"/records/{rtype}/{urllib.parse.quote(rid)}/export?format="
        hints = {"json": "Its fields as JSON, for another system"}
        picks = self._export_pick([(base + f, f, hints.get(f, "")) for f in exportmod.offered(hub, rtype, "record")])
        return self._export_page(req, "Export", f"Export <b>{e(hub.short_title(rec))}</b> ({e(self._lower(rt.label))}):",
                                 picks, [("/records", "Records"), (f"/records/{rtype}", rt.plural),
                                         (self.record_href(ref), hub.short_title(rec)), (None, "Export")])

    def get_trace(self, req, rtype, rid):
        """A graph's whole reach from a record, as CSV (``?graph=<field>&way=down|up``): every level, past the rows
        its page shows (export.trace)."""
        q = req["query"]
        return self._download(exportmod.trace(self.hub, req["me"], f"{rtype}/{rid}", q.get("graph") or "",
                                              q.get("way") or "down"))

    def page_export_list(self, req, rtype):
        me, hub, q = req["me"], self.hub, req["query"]
        from .server import SHOWN
        text = (q.get("q") or "").lower() or None
        every = q.get("all") in ("1", "true", "yes")
        fmt = self._format(req)
        if fmt:
            return self._download(exportmod.records_list(hub, me, rtype, fmt, text=text, limit=SHOWN, every=every))
        rt = hub.record_type(rtype)
        if not rt or rt.abstract or rtype in hub.member_types():
            raise NotFound(f"there is no record type {rtype}")
        hub.require(me, "reader", f"data_class:{rt.data_class}", f"read {hub.records_words(rtype)}")
        n = len(hub.search_records(me, rtype, limit=SHOWN, text=text))
        qs = f"q={urllib.parse.quote(text)}&" if text else ""
        fmts = exportmod.offered(hub, rtype, "list")
        hints = {"ndjson": "One FHIR resource a line, for another system (FHIR Bulk Data)"}
        what = (f'the {n} {e(self._lower(rt.plural if n != 1 else rt.label))} matching “{e(text)}”' if text
                else f'the {n} {e(self._lower(rt.plural if n != 1 else rt.label))} this list shows')
        picks = self._export_pick([(f"/records/{rtype}/export?{qs}format={f}", f, hints.get(f, "")) for f in fmts])
        if hub.is_policy_owner(me):  # a bulk export: every record of the type, for the privacy officer
            total = hub.count_records(me, [rtype])  # the same reach as the list
            picks += (f'<h2 class="pick-head">Every {e(self._lower(rt.label))} record ({total})</h2>'
                      f'<p class="muted">A bulk export, which a policy owner may make. It is recorded as one.</p>'
                      + self._export_pick([(f"/records/{rtype}/export?all=1&format={f}", f, hints.get(f, ""))
                                           for f in fmts if f != "print"]))
        return self._export_page(req, f"Export {self._lower(rt.plural)}", f"Export {what}, with the list's columns, "
                                 "id, status and dates:", picks,
                                 [("/records", "Records"), (f"/records/{rtype}", rt.plural), (None, "Export")])

    # ------------------------------------------------------------------------------------------ import
    # Records from a file, as a mapping says (nova/importer.py): every row checked as a form's write is, and
    # nothing written if any row has a problem. A dry run first is the default.
    def may_import(self, me, rtype) -> bool:
        rt = self.hub.record_type(rtype)
        return bool(rt and not rt.abstract and me.get("kind") != "agent" and rtype not in self.hub.member_types()
                    and self.hub.may_write(me, rtype))

    def _import_page(self, req, rtype, *, mapping: str | None = None, dry: bool = True, flash: str = "",
                     code: int = 200) -> str:
        from .server import Rendered
        from .. import importer
        me, hub = req["me"], self.hub
        rt = hub.record_type(rtype)
        if not rt or rt.abstract or rtype in hub.member_types():
            raise NotFound(f"there is no record type {rtype} to import")
        if not self.may_import(me, rtype):
            raise Denied(f"{me['name']} may not import {rt.plural.lower()}")
        text = importer.template(rt) if mapping is None else mapping
        body = (f'<div data-modal-body>{flash}<form method="post" action="/records/{e(rtype)}/import" '
                f'enctype="multipart/form-data" class="card stack" id="import">'
                f'<p class="muted">Bring {e(self._lower(rt.plural))} in from a CSV file (or NDJSON, a JSON object a '
                f'line). Each row is checked as a form\'s change is; if any row has a problem, nothing is written and '
                f'each one is listed. A blank cell leaves its field as it is.</p>'
                f'<label>Mapping <span class="muted">(which column fills which field, and how a row finds a '
                f'{e(self._lower(rt.label))} already there)</span><textarea class="mono" name="mapping" '
                f'rows="{min(18, text.count(chr(10)) + 2)}" spellcheck="false">{e(text)}</textarea></label>'
                f'<label>File<input type="file" name="file" required accept=".csv,.ndjson,.jsonl,.txt,text/csv">'
                f'</label><label class="check"><input type="checkbox" name="dry_run" value="1"'
                f'{" checked" if dry else ""}> Check only: say what it would do, and write nothing</label>'
                f'<div class="filters"><button class="primary">Import</button>'
                f'<a class="btn secondary" href="/records/{e(rtype)}" data-modal-close>Cancel</a></div>'
                f'</form></div>')
        page = self.layout(req, f"Import {self._lower(rt.plural)}", body,
                           crumbs=[("/records", "Records"), (f"/records/{rtype}", rt.plural), (None, "Import")])
        if code != 200:
            raise Rendered(code, page)
        return page

    def page_import(self, req, rtype):
        return self._import_page(req, rtype)

    @staticmethod
    def _import_form(form: dict) -> tuple[str, bytes, str, bool]:
        """The mapping (a field, or a file), the data file, its name, and whether it is a dry run."""
        mapping = form.get("mapping")
        if isinstance(mapping, tuple):
            mapping = mapping[2].decode("utf-8", "replace")
        f = form.get("file")
        if not isinstance(f, tuple) or not f[2]:
            raise Invalid("choose the file to import")
        return str(mapping or ""), f[2], f[0] or "", str(form.get("dry_run") or "").lower() in ("1", "true", "on",
                                                                                              "yes")

    def post_import(self, req, rtype):
        from .. import importer
        me, hub = req["me"], self.hub
        form = multipart(req)
        mapping = form.get("mapping") if isinstance(form.get("mapping"), str) else None
        try:
            mapping, data, name, dry = self._import_form(form)
            got = importer.run(hub, me, mapping, data, name=name, dry_run=dry, of=rtype)
        except Invalid as exc:
            said = [p for p in exc.problems or [] if p != str(exc)]
            flash = (f'<div class="flash error" role="alert"><p>{e(str(exc))}</p>'
                     + (f'<ul>{"".join(f"<li>{e(p)}</li>" for p in said)}</ul>' if said else "") + '</div>')
            return self._import_page(req, rtype, mapping=mapping, dry=True, flash=flash, code=422)
        rt = hub.record_type(rtype)
        counts = ", ".join(f"{len(got[k])} {k}" for k in ("created", "updated", "unchanged", "skipped") if got[k])
        rows = f"{got['rows']} row{'' if got['rows'] == 1 else 's'}"
        if got["problems"]:
            flash = (f'<div class="flash error" role="alert"><p>Nothing was imported: {len(got["problems"])} of '
                     f'{got["records"]} {e(self._lower(rt.plural if got["records"] != 1 else rt.label))} have a '
                     f'problem. Put them right in the file and try again.</p><ul>'
                     + "".join(f"<li>{e(p)}</li>" for p in got["problems"]) + "</ul></div>")
            return self._import_page(req, rtype, mapping=mapping, dry=dry, flash=flash, code=422)
        if got["dry_run"]:
            flash = (f'<div class="flash info" role="status"><p>Every row is in order: the {rows} would '
                     f'give {e(counts or "no change")}. Nothing was written; choose the file again and clear '
                     f'<b>Check only</b> to import it.</p></div>')
            return self._import_page(req, rtype, mapping=mapping, dry=False, flash=flash)
        def listed(k, words):
            refs = got[k]
            if not refs:
                return ""
            def title(r):
                return hub.short_title(hub.redact(me, hub.records.read(*r.split("/", 1))) or {})
            items = "".join(f'<li><a href="{e(self.record_href(r))}">{e(title(r))}</a></li>' for r in refs[:50])
            more = f'<p class="muted">and {len(refs) - 50} more</p>' if len(refs) > 50 else ""
            return f"<h2>{e(words)} ({len(refs)})</h2><ul>{items}</ul>{more}"
        body = (f'<div class="flash info" role="status"><p>Import {got["import"]}: {rows} of '
                f'{e(got["file"]["name"])} gave {e(counts or "no change")}. The file is kept with the import.</p></div>'
                + listed("created", "Created") + listed("updated", "Changed")
                + f'<p><a class="btn secondary" href="/records/{e(rtype)}">Back to {e(self._lower(rt.plural))}</a> '
                  f'<a class="btn secondary" href="/records/{e(rtype)}/import">Import another file</a></p>')
        return self.layout(req, f"Imported {self._lower(rt.plural)}", body,
                           crumbs=[("/records", "Records"), (f"/records/{rtype}", rt.plural), (None, "Imported")])

    def api_import(self, req, rtype):
        """Records from a file: multipart/form-data with ``mapping`` (TOML, a field or a file; its type is this one
        when it names none), ``file`` and ``dry_run`` (1: only check). What it did, or with any row's problem the
        same report as a 422, nothing written (``importer.run``)."""
        from .server import Rendered, _json
        from .. import importer
        mapping, data, name, dry = self._import_form(multipart(req))
        got = importer.run(self.hub, req["me"], mapping, data, name=name, dry_run=dry, of=rtype)
        if got["problems"]:
            raise Rendered(422, _json(got).decode(), headers={"Content-Type": "application/json"})
        return got

    def page_export_subject(self, req, sp, pid):
        """A subject's whole file: what a person may ask to be given, or what goes to whoever takes the file over."""
        me, hub = req["me"], self.hub
        sc = self._subject_at(sp)
        ref = self.subject_ref(pid, sp)
        st = ref.split("/", 1)[0]
        fmt = self._format(req)
        if fmt:
            return self._download(exportmod.subject_file(hub, me, ref, fmt))
        recs, hidden = exportmod.gather(hub, me, ref)
        word = sc["label"].lower()
        base = f"/{sc['path']}/{urllib.parse.quote(pid)}/export?format="
        others = sum(1 for r in recs if not exportmod.is_fhir(hub.record_type(r["resourceType"])))
        hints = {"fhir": f"A FHIR Bundle of the whole file, for whoever takes it over"
                         + (f" ({others} record{'s' if others != 1 else ''} of other kinds go in the document only)"
                            if others else ""),
                 "odt": "Every record's fields as a labelled table, to give to the person who asked",
                 "json": "The whole file as JSON, for another system"}
        picks = self._export_pick([(base + f, f, hints.get(f, "")) for f in exportmod.offered(hub, st, "file")])
        name = hub.title(recs[0])
        return self._export_page(req, f"Export this {word}'s file",
                                 f"The whole file of <b>{e(name)}</b>: {len(recs)} record{'s' if len(recs) != 1 else ''}"
                                 f" — the {e(word)}, what is part of the file and what links to it.", picks,
                                 [(f"/{sc['path']}", sc["plural"]),
                                  (f"/{sc['path']}/{pid}", name), (None, "Export")],
                                 note=exportmod.left_out_words(hidden))

    # ------------------------------------------------------------------------------------------ helpers
    @staticmethod
    def _redirect(to: str):
        from .server import Redirect
        return Redirect(to)

    def is_subject_type(self, t: str) -> bool:
        """Whether records of ``t`` are one of the practice's subjects: a type it declares, or a type under it (an
        individual, where the subject type is Client)."""
        return bool(self.subject_cfg(t))

    def subject_ref(self, pid: str, sp: str) -> str:
        """A subject's ref from its id in the address (``/clients/7f3a``, ``sp`` the path ``clients``), as
        ``Type/id`` of its own type."""
        st = self._subject_at(sp)["type"]
        return self.hub.resolve_ref(f"{st}/{pid}") or f"{st}/{pid}"

    def record_href(self, ref: str) -> str:
        t, _, rid = ref.partition("/")
        if t in self.hub.member_types():  # a member of the practice: their page on the team
            return f"/team/{rid}"
        sc = self.subject_cfg(t)
        if sc:
            return f'/{sc["path"]}/{rid}'
        rt = self.hub.record_type(t)
        if rt and rt.part_of and rid != "new":  # a part lives under its owner: /patients/7f3a/lab-results/b147
            owner = self.hub.owner_ref(ref)
            if owner:
                return f"{self.record_href(owner)}/{rt.slug}/{rid}"
        return f"/records/{t}/{rid}"

    def flat_path(self, path: str) -> str:
        """A part's nested address (``/patients/7f3a/visits/91c2/notes/44de/edit``) as the one its pages are routed
        by (``/records/Composition/44de/edit``); any other path as it is. Each layer must be the part of the one above
        it: a part named under a record that does not own it is not found."""
        sp = "|".join(re.escape(sd["path"]) for sd in self.subjects)
        m = re.fullmatch(rf"/(?:(?P<sp>{sp})/(?P<pid>[\w.-]+)|records/(?P<t>[A-Za-z]\w*)/(?P<rid>[\w.-]+))"
                         rf"(?P<rest>(?:/[\w.-]+)*)/?", path)
        if not m or not m.group("rest"):
            return path
        cur = (self.subject_ref(m.group("pid"), m.group("sp")) if m.group("pid")
               else f'{m.group("t")}/{m.group("rid")}')
        segs, i = m.group("rest").split("/")[1:], 0
        while i + 1 < len(segs):
            rt = self.hub.part_slugs(cur.split("/", 1)[0]).get(segs[i])
            if not rt:
                break
            ref = f"{rt.id}/{segs[i + 1]}"
            if self.hub.owner_ref(ref) != cur:
                return "/not-found"
            cur, i = ref, i + 2
        if i == 0:
            return path
        return f"/records/{cur}" + "".join(f"/{x}" for x in segs[i:])

    def reader(self) -> dict | None:
        """Who this request is for: set per request, per thread."""
        local = getattr(self, "_local", None)
        return getattr(local, "me", None) if local is not None else None

    def reach_of(self, me):
        """What ``me`` may reach under scopes, built once for the request (a page that checks many records asks
        once); never kept past it: the next request builds its own."""
        local = getattr(self, "_local", None)
        held = getattr(local, "reach", None) if local is not None else None
        if held is not None and held[0] is me:
            return held[1]
        reach = self.hub.reach(me)
        if local is not None:
            local.reach = (me, reach)
        return reach

    def start_buttons(self, me, rtype: str, ref: str, *, walks: bool | None = None, kind: str = "") -> str:
        """The workflows this member may start about a record of this type: one button each, opening its start
        form in the dialog with the record already chosen. Every page that offers work about a record uses these.
        A locked record's own workflow is not offered: it is not started again (``Engine.start_over_refusal``); nor
        is a scheduled one on a record its ``trigger.where`` leaves out (``Engine.where_refusal``).

        ``walks``: True, only the work that walks this record itself and is not its type's own workflow (that one is
        its moves): offered beside its moves, on the record (making a wiki page a controlled document); False, only
        the rest (the Work tab's, so the record's page offers each once). ``kind``: the buttons' look (``secondary``)."""
        hub = self.hub
        rt = hub.record_type(rtype)
        own = hub.own_workflows(rt) if rt else set()  # its moves, not work about it: each one its scope may choose

        def walking(wf) -> bool:
            return bool(wf.record) and not wf.new_record and wf.id not in own

        return "".join(
            f'<a class="btn{" " + e(kind) if kind else ""}" href="/start/{e(wf.id)}?record='
            f'{e(urllib.parse.quote(ref, safe=""))}" data-modal>{e(wf.title)}</a>'
            for wf in (w["workflow"] for w in hub.workflows())
            if (walks is None or walking(wf) == walks)
            and rtype in hub.engine.start_on(wf) and hub.can(me, "starter", f"workflow:{wf.id}")
            and not hub.engine.start_over_refusal(wf, ref) and not hub.engine.where_refusal(wf, ref)
            and not self._open_twin(wf, ref))

    def _open_twin(self, wf, ref: str) -> bool:
        """A workflow that allows one open run for each record (``trigger.one_open_per = "record"``), with one open on
        this record already: starting another is refused, so it is not offered (its own work is on the record's page)
        unless the trigger lets a starter confirm another."""
        return (getattr(wf, "one_open_per", None) == "record" and not wf.allow_duplicate
                and self.hub.engine.open_duplicate(wf, ref, {}) is not None)

    def key_tag_of(self, rec: dict | None, text: str = "", *, seen: bool = False) -> str:
        """A record's key, muted, to go before its name wherever a page lists records related to the one it shows
        (its children, what links to it, what was made from it): ``CatalogMixin.key_shown`` says which key, or none
        (a type that keys none, a record a restriction withholds, a name that already begins with it)."""
        key = self.hub.key_shown(rec, seen=seen)
        return f'<span class="key">{e(key)}</span> ' if key and not text.startswith(key) else ""

    def record_link(self, ref: str) -> str:
        t, _, rid = ref.partition("/")
        if t in self.hub.member_types():
            return self.who(rid) if self.hub.db.members.exists({"_id": rid}) else e(ref)
        me = self.reader()
        rt = self.hub.record_type(t)
        if rt and (me is None or not self.hub.may_read(me, t)):  # its title is what it holds: not for this reader
            return f'<span class="muted">{e(rt.label)} you may not open</span>'
        if rt and me is not None and self.reach_of(me).keeps_from(ref):  # out of their reach: no title, no link
            return f'<span class="muted">{e(rt.label)} you may not open</span>'
        rec = self.hub.records.read(t, rid) if self.hub.record_type(t) else None
        if rec:  # named by its title; the field's label says what it is
            name = self.hub.short_title(rec)
            return f'{self.key_tag_of(rec, name)}<a href="{e(self.record_href(ref))}">{e(name)}</a>'
        return f'<a href="{e(self.record_href(ref))}">{e(rt.label if rt else ref)}</a>'

    def _ref_text_html(self, ref: str) -> str:
        """A record a text field holds as its reference (the record a workflow wrote in as what posted this one):
        linked by its key and title (JOB-4 Fix the autoclave), not as ``Type/id``; one the reader may not open, or
        that is gone, as ``record_link`` gives it."""
        from ..views import ref_words
        me = self.reader()
        if me is None or ref.partition("/")[0] in self.hub.member_types():
            return self.record_link(ref)
        words = ref_words(self.hub, me, ref)
        return self.record_link(ref) if words == ref else f'<a href="{e(self.record_href(ref))}">{e(str(words))}</a>'

    @staticmethod
    def _lower(label: str) -> str:
        """Lower-case a label for a sentence, keeping acronyms (CAPA, SOP) as they are."""
        return schema.mid_sentence(label)

    @staticmethod
    def _control_id(name: str, described: bool) -> tuple[str, str]:
        """An id for a form control, and its attributes (``aria-describedby`` its help, when it has some)."""
        cid = f"f-{re.sub(r'[^A-Za-z0-9_-]', '-', name)}-{next(_IDS)}"
        return cid, f' id="{cid}"' + (f' aria-describedby="{cid}-help"' if described else "")

    @staticmethod
    def _label_words(f) -> str:
        return e(str(f.get("label") or f.get("name") or "")) + (REQ if f.get("required") else "")

    def _labelled(self, f, ctl: str, cid: str, helps: list[str]) -> str:
        """A control in its label; its help below the label, read with the control (``aria-describedby``)."""
        if not helps:
            return f"<label>{self._label_words(f)}{ctl}</label>"
        return (f'<div class="field"><label>{self._label_words(f)}{ctl}</label>'
                f'<small id="{cid}-help" class="help">{" · ".join(e(h) for h in helps)}</small></div>')

    CARDS = 5   # a single choice of this many or fewer is a row of option cards, not a drop-down
    CHIPS = 12  # a choice of several, of this many or fewer, is a row of chips to tick

    @staticmethod
    def _sent(name: str) -> str:
        """An empty value sent with a choice of several, so a form that showed it says so even with none ticked
        (unticking every one clears the list; a form that did not show it leaves it as it is)."""
        return f'<input type="hidden" name="{e(name)}" value="">'

    def _option_cards(self, f, options: list[tuple[str, str]], chosen: list[str], *, multi: bool = False) -> str:
        """A short choice as option cards (one of them) or chips (several): the native radio or checkbox is kept,
        hidden, for the keyboard, screen readers, ``required`` and posting; the card around it is what shows."""
        name = f["name"]
        cid, ids = self._control_id(name, bool(f.get("help")))
        kind, req = ("checkbox", "") if multi else ("radio", " required" if f.get("required") else "")
        if not multi and not f.get("required"):  # an optional choice can be left unset, as the empty option was
            options = [("", self._unset_words(f, options))] + list(options)
            chosen = chosen or [""]
        cards = (self._sent(name) if multi else "") + "".join(
            f'<label class="radio{" multi" if multi else ""}"><input type="{kind}" class="opt-input" '
            f'name="{e(name)}" value="{e(v)}"{req}{" checked" if v in chosen else ""}> <span>{e(lbl)}</span></label>'
            for v, lbl in options)
        group = (f'<fieldset class="choices options"{ids}><legend>{self._label_words(f)}</legend>{cards}</fieldset>')
        if not f.get("help"):
            return group
        return f'<div class="field">{group}<small id="{cid}-help" class="help">{e(f["help"])}</small></div>'

    @staticmethod
    def _unset_words(f, options=()) -> str:
        """What a form's empty choice says: the field's own words for empty (``empty``: "As its level sets"), else
        None, or Not set where one of its choices is itself None (signed off by none)."""
        if f.get("empty"):
            return f["empty"]
        return "Not set" if any(str(lbl).strip().lower() == "none" for _, lbl in options) else "None"

    @staticmethod
    def _req_note(controls: str) -> str:
        """The one "* required" note a form with a required field starts with."""
        return REQ_NOTE if REQ in controls else ""

    @staticmethod
    def _editable(rt, moves: bool = False) -> list[dict]:
        """What a form edits; ``moves``: also what a lifecycle move decides (``by = "move"``), for its own screen."""
        return schema.form_fields(rt, moves=moves)

    def _value_html(self, f, rec) -> str:
        vals = [v for v in schema.get(rec, schema.locate(rec, f["path"], f.get("with"))) if v not in (None, "", [], {})]
        if f["type"] == "table":
            return self._table_html(f, vals[0]) if vals else "<span class='muted'>—</span>"
        out = []
        for v in vals:
            for item in (v if isinstance(v, list) else [v]):
                if f["type"] in ("decimal", "number") and decimals.number(item) is not None:
                    shown = decimals.words(item, f.get("unit")) if isinstance(item, decimals.Decimal) else str(item)
                    out.append(e(shown) + (f' <span class="unit">{e(f["unit"])}</span>' if f.get("unit") else ""))
                elif isinstance(item, bool):  # a yes or no, in words
                    out.append("Yes" if item else "No")
                elif f["type"] == "attachment" and isinstance(item, dict):
                    out.append(self._attachment_html(rec, item))
                elif f["type"] == "markdown" and isinstance(item, str):
                    out.append(self.markdown_html(item, rec))
                elif f["type"] == "reference" and schema.ref_of(item):
                    out.append(self.record_link(schema.ref_of(item)) + self._pin_html(f, rec, item))
                elif (isinstance(item, str) and schema.REF_TEXT.fullmatch(item)
                      and self.hub.record_type(item.partition("/")[0])):  # a record kept as text (what posted it)
                    out.append(self._ref_text_html(item))
                elif f["type"] == "member" and isinstance(item, str):
                    out.append(self.who(item.removeprefix("member:")))
                elif f.get("people") and isinstance(item, str):  # a role or a member, by name: never an id
                    out.append(self._named_html(item))
                elif f["type"] == "datetime" and isinstance(item, str) and self._datetime_words(item):
                    out.append(f'<time datetime="{e(item)}">{e(self._datetime_words(item))}</time>')
                elif (f["type"] == "choice" and f["path"].endswith(".code") and str(item) not in (f.get("labels") or {})
                      and self._display_of(rec, f, item)):  # the type's own words for a code come first
                    out.append(e(self._display_of(rec, f, item)))  # a coded value: its display, not its code
                elif isinstance(item, (dict, list)):
                    out.append(self._plain_html(item))
                elif isinstance(item, str) and "\n" in item:
                    out.append(self._paras_html(schema.unlabelled(item, f.get("label"))))
                elif f["type"] == "choice":
                    out.append(e(self._choice_label(f, item)))
                elif isinstance(item, str):
                    out.append(lines_html(schema.unlabelled(item, f.get("label"))))
                else:
                    out.append(e(str(item)))
        return "<br>".join(out) if out else "<span class='muted'>—</span>"

    def _prose_html(self, prose, rec) -> str:
        """A page's long-text fields, read: each under its label when the type has two or more. One with nothing in
        it is left out, as an empty field is no row of the details table (never a bare dash)."""
        return "".join((f"<h2 class='prose-label'>{e(f['label'])}</h2>" if len(prose) > 1 else "") + self._value_html(f, rec)
                       for f in prose if self._has_value(f, rec))

    def _named_html(self, value: str) -> str:
        """One value of a ``people = true`` field: a role by its name, marked a role; a member as ``who`` shows
        them; anything else as written."""
        kind, words = self.hub.named_by(value)
        if kind == "role":
            return f'{e(words)} <span class="muted small">(role)</span>'
        if kind == "member":
            return self.who(value.strip())
        return e(words)

    # a table column's room: a date, a number, a yes or no stays as narrow as its words; a text column takes what is left
    _SHORT_COLUMNS = ("number", "decimal", "boolean", "date", "datetime", "choice")
    # a string longer than this in a column (a title, a sentence) makes it a column that wraps at its spaces, not a short one
    _LONG_STRING = 40
    _ADDRESS = re.compile(r"https?://\S+")

    @staticmethod
    def _cell_values(c, row) -> list:
        """What a table row holds in column ``c``, as ``_value_html`` reads it: its values with the empty ones left out."""
        return [v for v in schema.get(row, schema.locate(row, c["path"], c.get("with"))) if v not in (None, "", [], {})]

    def _table_html(self, f, rows) -> str:
        """A table field's rows as a table: a column's values right-aligned when they are numbers, and each column given
        room by what it holds. A date or a yes or no is no wider than its words (``col-short``), and so is a text column
        with nothing in any row, which would only take room to show a dash. A text column with words, or a string with
        a long value in these rows (a title), is given room to wrap at its spaces (``col-long``); the rest are
        ``col-mid``. A cell whose whole value is a web address is marked ``url``, so it may break anywhere (it has no
        spaces to wrap at), and one whose whole value is a short key, id or date is marked ``tok``, so it stays on one line. Each cell carries its column's label (``data-label``) for a phone, where a row is stacked."""
        if not isinstance(rows, list):
            return self._plain_html(rows)
        cols = f["columns"]
        rows = [row for row in rows if isinstance(row, dict)]

        def kind(c):
            if c["type"] in self._SHORT_COLUMNS:
                return "col-short"
            vals = [v for row in rows for v in self._cell_values(c, row)]
            if c["type"] == "text":
                return "col-long" if vals else "col-short"
            return "col-long" if any(isinstance(v, str) and len(v) > self._LONG_STRING for v in vals) else "col-mid"
        kinds = {c["name"]: kind(c) for c in cols}

        def cls(c, row=None):
            names = (["num"] if c["type"] in ("number", "decimal") else []) + [kinds[c["name"]]]
            vals = self._cell_values(c, row) if row is not None else []
            if len(vals) == 1 and isinstance(vals[0], str):
                if self._ADDRESS.fullmatch(vals[0].strip()):
                    names.append("url")
                elif c["type"] not in self._SHORT_COLUMNS and markup.cell_class(vals[0]) == "tok":
                    names.append("tok")                   # a key, an id or a date in a string: one line, never ``DEMO-`` over ``C01-01``
            return f' class="{" ".join(names)}"'
        head = "".join(f"<th{cls(c)} scope='col'>{e(c['label'])}"
                       + (f" <span class='unit'>({e(c['unit'])})</span>" if c.get("unit") else "") + "</th>"
                       for c in cols)
        body = "".join("<tr>" + "".join(f"<td{cls(c, row)} data-label=\"{e(c['label'])}\">{self._value_html({**c, 'unit': None}, row)}</td>"
                                        for c in cols)
                       + "</tr>" for row in rows)
        return (f'<div class="tablewrap"><table class="rows"><thead><tr>{head}</tr></thead><tbody>{body}</tbody>'
                f'</table></div>')

    def _kv_row(self, f, rec, label: str | None = None) -> str:
        """One field of a record's details, as a row of its table of labels and values. A field that is a table of
        rows takes the whole width under its label (Jira's and Confluence's way): squeezed into the value column its
        long text would wrap a word to a line and its last column would run over the side panel."""
        label = label or f["label"]
        html = self._value_html(f, rec)
        if f["type"] == "table" and html.startswith('<div class="tablewrap">'):
            return (f"<tr class='kv-wide'><th colspan=2 scope=colgroup>{e(label)}</th></tr>"
                    f"<tr class='kv-wide'><td colspan=2>{html}</td></tr>")
        return f"<tr><th>{e(label)}</th><td>{html}</td></tr>"

    @staticmethod
    def _grid_fixed(f) -> bool:
        """Whether a table's rows are the workflow's alone: its row key is written only by the workflow, so a person
        cannot make a row (nor take one away) and the grid offers no blank rows, "Add a row" or "Remove"."""
        return any(c.get("row_key") and c.get("by") == "workflow" for c in f["columns"])

    @staticmethod
    def _grid_labels(f) -> list[dict]:
        """The columns that say which row is which in a grid of fixed rows, shown read-only on each row: the row key
        and the first text column the workflow writes (a topic's number and its title)."""
        cols = [c for c in f["columns"] if c.get("by") == "workflow"]
        keys = [c for c in cols if c.get("row_key")]
        text = next((c for c in cols if not c.get("row_key") and c["type"] in ("string", "text")), None)
        return keys + ([text] if text else [])

    def _table_grid(self, f, rows, me) -> str:
        """A table field as a grid of inputs: each row's cells named ``<table>.<row>.<column>``, its rows and a few
        blank ones (left blank, a row is dropped). The "Add a row" button adds more; without the script, saving and
        editing again does. A column only a workflow writes is not in it (the record's page shows it), except in a
        table whose rows only the workflow makes (``_grid_fixed``): there its row key and title are shown on each
        row, read-only, to say which row is which, and no blank rows are offered."""
        name = f["path"]
        rows = [r for r in (rows or []) if isinstance(r, dict)]
        fixed = self._grid_fixed(f)
        blank = 0 if fixed else max(0, min(3, (f.get("max_rows") or schema.MAX_ROWS) - len(rows)))
        cols = [c for c in f["columns"] if c.get("by") != "workflow"]
        labels = self._grid_labels(f) if fixed else []
        if fixed and not (rows and cols):
            return ""

        def cell(c, i, row):
            n = f"{name}.{i}.{c['name']}"
            v = row.get(c["name"])
            lab = f' aria-label="{e(c["label"])}, row {i + 1}"'
            if c["type"] == "boolean":  # a tick; unticked sends the hidden "false" before it, so it saves as no
                return (f'<input type="hidden" name="{e(n)}" value="false">'
                        f'<input type="checkbox" name="{e(n)}" value="true"{lab}{" checked" if v is True else ""}>')
            if c["type"] in ("choice", "member"):
                opts = ([(str(x), self._choice_label(c, x)) for x in c["choices"]] if c["type"] == "choice" else
                        [(m["id"], m["name"]) for m in self.member_choices(c, v)])
                cur = "" if v is None else str(v).removeprefix("member:")
                return (f'<select name="{e(n)}"{lab}><option value=""></option>' + "".join(
                    f'<option value="{e(o)}"{" selected" if o == cur else ""}>{e(lbl)}</option>' for o, lbl in opts)
                        + "</select>")
            if c["type"] == "reference":
                shown = schema.ref_of(v) or ""
                return f'<input name="{e(n)}"{lab} value="{e(shown)}" placeholder="a name or key">'
            if c["type"] == "decimal":
                shown = decimals.text(v) if isinstance(v, decimals.Decimal) else "" if v is None else str(v)
                return (f'<input name="{e(n)}"{lab} inputmode="decimal" value="{e(shown)}" '
                        f'placeholder="{e(decimals.example(c["scale"]))}">')
            kind = {"number": "number", "date": "date", "datetime": "datetime-local"}.get(c["type"], "text")
            step = ' step="any"' if c["type"] == "number" else ""
            shown = "" if v is None else str(v)[:16] if c["type"] == "datetime" else str(v)
            return f'<input type="{kind}" name="{e(n)}"{lab}{step} value="{e(shown)}">'

        def unit(c):
            return f" <span class='unit'>({e(c['unit'])})</span>" if c.get("unit") else ""
        head = ("".join(f"<th scope='col'>{e(c['label'])}</th>" for c in labels)
                + "".join(f"<th scope='col'>{self._label_words(c)}{unit(c)}</th>" for c in cols))
        body = "".join(
            "<tr>" + "".join(f"<td class='grid-label'>{e('' if row.get(c['name']) is None else str(row[c['name']]))}</td>"
                             for c in labels)
            + "".join(f"<td>{cell(c, i, row)}</td>" for c in cols) + "</tr>"
            for i, row in enumerate(rows + [{}] * blank))
        keyed = [c["label"] for c in cols if c.get("row_key")]
        helps = ([f["help"]] if f.get("help") else []) + (
            [] if fixed else ["A row left blank is dropped" + (f", and so is one with no {keyed[0].lower()}." if keyed else ".")])
        # each help a sentence of its own (a capital, a full stop), so they read apart under the grid
        says = " ".join(h[:1].upper() + h[1:] + ("" if h[-1:] in ".!?" else ".") for h in (x.strip() for x in helps) if h)
        add = "" if fixed else '<button type="button" class="btn subtle" data-grid-add hidden>Add a row</button>'
        # data-wide: a row of inputs side by side asks the dialog it opens in for room, as a broad map does
        return (f'<fieldset class="grid" data-grid="{e(name)}" data-wide data-rows="{len(rows) + blank}" '
                f'data-max="{f.get("max_rows") or schema.MAX_ROWS}"><legend>{self._label_words(f)}</legend>'
                f'<input type="hidden" name="{e(name)}" value="rows">'
                f'<div class="tablewrap"><table class="rows"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'
                f'</div>{add}' + (f'<small class="help">{e(says)}</small>' if says else "") + '</fieldset>')

    def _rows_from_form(self, f, form: dict, before=None) -> list[dict]:
        """A grid's rows as the form sent them, each cell as its column's type; a blank row is dropped. ``before``:
        the rows the record holds, which the grid shows in order: a datetime cell sent back as it was shown (to the
        minute) keeps its seconds and zone, and a row kept keeps what a column only a workflow writes holds in it
        (never taken from the form)."""
        name, found = f["path"], {}
        old = before if isinstance(before, list) else []
        for k in form:
            m = re.fullmatch(re.escape(name) + r"\.(\d{1,4})\.([A-Za-z_][A-Za-z0-9_]*)", k)
            if m:
                found.setdefault(int(m.group(1)), {})[m.group(2)] = form[k]
        old = [r for r in old if isinstance(r, dict)]  # the grid shows the rows that are rows, in order
        cols = {c["name"]: c for c in f["columns"] if c.get("by") != "workflow"}
        hubs = [c["name"] for c in f["columns"] if c.get("by") == "workflow"]
        fixed = self._grid_fixed(f)
        rows = []
        # a table whose rows only the workflow makes: every row the record holds stays (a person edits its cells, never
        # adds or drops one), one the form did not mention as it was
        for i in (range(len(old)) if fixed else sorted(found)):
            row = {}
            if i not in found:
                rows.append(dict(old[i]))
                continue
            for col, raw in found[i].items():
                c = cols.get(col)
                if c is None:
                    continue
                was = old[i].get(col) if i < len(old) and isinstance(old[i], dict) else None
                if c["type"] == "datetime" and isinstance(was, str) and isinstance(raw, str) and raw \
                        and raw == was[:16]:
                    row[col] = was     # shown to the minute and not changed
                    continue
                try:
                    v = self._coerce(c, raw)
                except Invalid as exc:
                    raise Invalid(f"{f['label']}, row {len(rows) + 1}: {exc}") from None
                if v not in (None, ""):
                    row[col] = v
            if fixed:
                row.update({n: old[i][n] for n in hubs if old[i].get(n) not in (None, "")})
                rows.append(row)
                continue
            if all(v is False for v in row.values()):
                row = {}  # a box left unticked is no cell: a row of only those is a row left blank
            kept = old[i] if row and i < len(old) else {}
            row.update({n: kept[n] for n in hubs if kept.get(n) not in (None, "")})
            if row and not all(row.get(n) not in (None, "") for n, c in cols.items() if c.get("row_key")):
                continue  # a row left without its key cell (``row_key``) is dropped, as one left blank
            if row:
                rows.append(row)
        return rows

    @staticmethod
    def _same_rows(new: list, old) -> bool:
        """Whether rows as sent are the rows the record holds: a reference held as {reference} or Type/id alike, and
        an empty cell (which a grid sends back as nothing) the same as none."""
        flat = lambda rows: [{k: (schema.ref_of(v) or v) if isinstance(v, dict) else v for k, v in x.items()  # noqa: E731
                              if v not in (None, "")} if isinstance(x, dict) else x for x in (rows or [])]
        return flat(new) == flat(old)

    def _pin_html(self, f, rec, item) -> str:
        """A pinned reference's version, named as its readers know it ("revision 4" where its type numbers its
        versions, ``Hub.version_words``; else the hub's "version 1"), and, when its record has changed since, the
        version now and a button that moves the pin on ("Use revision 5", "Use version 2"; "Use it as it is now"
        where its number is the same) for someone who may change the record."""
        if not f.get("pin") or not isinstance(item, dict) or "version" not in item:
            return ""
        ref = schema.ref_of(item)
        me = self.reader()
        word, was = self.hub.version_words(me, ref, item["version"])
        out = f' <span class="muted">{e(word)} {e(was)}'
        if self.hub.record_version(ref) == item["version"]:
            return out + "</span>"
        now = self.hub.version_words(me, ref)
        same = now == (word, was)
        out += (" (changed since)" if same else f" (now {e(now[1])})" if now[0] == word
                else f" (now {e(now[0])} {e(now[1])})") + "</span>"
        if rec.get("id") and rec.get("resourceType") and self.hub.may_write(me, rec["resourceType"]):
            out += (f'<form method="post" action="/records/{e(rec["resourceType"])}/{e(rec["id"])}/repin" class="inline">'
                    f'<input type="hidden" name="field" value="{e(f["name"])}">'
                    f'<input type="hidden" name="target" value="{e(ref)}">'
                    f'<button class="btn subtle">{"Use it as it is now" if same else f"Use {e(now[0])} {e(now[1])}"}'
                    f'</button></form>')
        return out

    def _datetime_words(self, v: str) -> str:
        """A stored date and time in words: Sun 22 Nov 2026, 09:44 (as kept; one with a zone in the practice's)."""
        from datetime import datetime
        try:
            d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            return ""
        d = clock.local(d, self.hub.engine.zone())
        return f"{d:%a} {d.day} {d:%b %Y}, {d:%H:%M}"

    @staticmethod
    def _display_of(rec, f, code) -> str:
        """The words a coding keeps beside its code (``class.display`` beside ``class.code``), if any."""
        for c in schema.get(rec, f["path"][:-5]):
            for x in (c if isinstance(c, list) else [c]):
                if isinstance(x, dict) and x.get("code") == code and isinstance(x.get("display"), str) and x["display"]:
                    return x["display"]
        return ""

    def markdown_html(self, text: str, rec: dict | None, me: dict | None = None) -> str:
        """Formatted text as HTML for the member reading it: a ``[[link]]`` to what they may not read shows only its
        words, as a link that goes nowhere."""
        from .. import markup
        hub = self.hub
        me = me or self.reader()
        rt = hub.record_type((rec or {}).get("resourceType", "")) if rec else None
        reach = self.reach_of(me) if me is not None else None

        def resolve(target):
            if target.startswith("work:"):
                rid = target[5:].strip()
                try:  # anyone may open a piece of work; its title names its record only to who may read it
                    run = hub.engine.run(rid) if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", rid) else None
                except Exception:  # noqa: BLE001 - no such work
                    run = None
                return (self.run_href(run), hub.run_title(me, run), True) if run else None
            ref = hub.mention_ref(rt, target)  # no record (a draft's text): a ref or a key (WIKI-9) still resolves
            if not ref:
                return None
            t = ref.split("/")[0]
            if me is None or not hub.may_read(me, t) or reach.keeps_from(ref):
                return "", target, False
            r = hub.records.read(*ref.split("/", 1))
            return (self.record_href(ref), hub.title(r), True) if r else None
        return f'<div class="prose">{markup.render(text, resolve)}</div>'

    @staticmethod
    def _has_value(f, rec) -> bool:
        return any(v not in (None, "", [], {}) for v in schema.get(rec, schema.locate(rec, f["path"], f.get("with"))))

    def _attachment_html(self, rec, a: dict) -> str:
        name = str(a.get("name") or a.get("title") or "file")
        if isinstance(a.get("blob"), str) and re.fullmatch(r"[0-9a-f]{64}", a["blob"]) and rec.get("id"):
            size = a.get("size")
            kb = f' <span class="muted">{max(1, round(size / 1024))} KB</span>' if isinstance(size, int) else ""
            href = f"/records/{urllib.parse.quote(str(rec.get('resourceType', '')))}/{urllib.parse.quote(rec['id'])}/files/{a['blob']}"
            office = self.office_buttons(rec, a) if hasattr(self, "office_buttons") else ""  # Collabora, if set up
            return f'<a href="{e(href)}">{e(name)}</a>{kb}{office}'
        url = str(a.get("url") or "")
        if re.match(r"https?://", url):
            return f'<a href="{e(url)}" rel="noopener noreferrer">{e(name if a.get("name") else url)}</a>'
        return e(name)

    HIDDEN_KEYS = {"resourceType", "id", "meta", "implicitRules", "contained", "extension", "modifierExtension"}

    @staticmethod
    def _plain_of(item):
        """A common shape as one short phrase, or None: a code, an amount, a name, a span of time."""
        if not isinstance(item, dict):
            return None
        keys = set(item)
        if keys & {"coding", "text"} and keys <= {"coding", "text"}:  # a coded concept: its words
            codes = item.get("coding") or []
            return item.get("text") or next((c.get("display") or c.get("code") for c in codes if isinstance(c, dict)
                                             and (c.get("display") or c.get("code"))), None)
        if "code" in keys and keys <= {"system", "code", "display", "version", "userSelected"}:
            return item.get("display") or item.get("code")
        if "value" in keys and keys <= {"value", "unit", "system", "code", "comparator"}:  # an amount
            return " ".join(str(x) for x in (item.get("comparator"), item.get("value"), item.get("unit") or
                                             item.get("code")) if x not in (None, ""))
        if keys & {"given", "family"} and keys <= {"given", "family", "prefix", "suffix", "use", "text"}:
            return item.get("text") or " ".join([*(item.get("prefix") or []), *(item.get("given") or []),
                                                 item.get("family") or "", *(item.get("suffix") or [])]).strip()
        if keys & {"start", "end"} and keys <= {"start", "end"}:
            return " – ".join(RecordPages._when(item.get(k)) for k in ("start", "end") if item.get(k))
        if "value" in keys and keys <= {"system", "value", "use", "rank", "period", "type"}:  # a phone, an id
            how = item.get("system")
            return f"{item['value']}" + (f" ({how}{', ' + item['use'] if item.get('use') else ''})" if how else "")
        return None

    @staticmethod
    def _when(v) -> str:
        v = str(v)
        return v[:16].replace("T", " ") if re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d.*", v) else v

    def _key_words(self, k) -> str:
        k = str(k)
        if re.fullmatch(r"(value|effective|onset|abatement|deceased|multipleBirth|occurrence|performed|born)[A-Z]\w*", k):
            k = re.match(r"[a-z]+(?:Birth)?", k).group(0)  # valueQuantity is the value; effectiveDateTime is when
        return {"effective": "When", "issued": "Reported", "authoredOn": "Written"}.get(k, self.human(k))

    @staticmethod
    def _paras_html(text: str) -> str:
        """Words of more than one line, as the person wrote them: a paragraph for each part a blank line ends, a
        line break for each other new line, in the page's own type (not a box of code)."""
        parts = [p.strip("\n") for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
        return '<div class="paras">' + "".join(f"<p>{'<br>'.join(e(x) for x in p.split(chr(10)))}</p>"
                                               for p in parts) + "</div>"

    def _plain_html(self, item, depth: int = 0) -> str:
        """A nested value in words, not JSON: a {title, text} section as a heading and its text, a {text} as its
        text, a reference as a link, a code or amount or name as its words, other objects as labelled lines."""
        if isinstance(item, list):
            return "".join(f"<div>{self._plain_html(x, depth + 1)}</div>" for x in item if x not in (None, "", {}, []))
        if not isinstance(item, dict):
            if isinstance(item, bool):
                return "Yes" if item else "No"
            text = "" if item is None else self._when(item) if isinstance(item, str) else str(item)
            return f"<span class='wrap'>{e(text)}</span>" if "\n" not in text else self._paras_html(text)
        if schema.ref_of(item) and set(item) <= {"reference", "display", "type"}:
            return self.record_link(schema.ref_of(item))
        if "text" in item and set(item) <= {"title", "text", "status", "div"}:
            head = f"<h4 class='section-title'>{e(item['title'])}</h4>" if item.get("title") else ""
            body = str(item.get("text") or "")
            return head + (f"<p class='wrap'>{e(body)}</p>" if body else "<p class='muted'>—</p>")
        phrase = self._plain_of(item)
        if phrase:
            return f"<span class='wrap'>{e(phrase)}</span>"
        shown = {k: v for k, v in item.items() if v not in (None, "", {}, []) and k not in self.HIDDEN_KEYS}
        if depth > 3:  # deep: its words on one line, never JSON
            return "<span class='wrap'>" + e("; ".join(f"{self._key_words(k)}: {self._flat(v)}" for k, v in shown.items())) + "</span>"
        rows = "".join(f"<div><span class='muted'>{e(self._key_words(k))}:</span> {self._plain_html(v, depth + 1)}</div>"
                       for k, v in shown.items())
        return f"<div class='kv'>{rows}</div>"

    def record_words_html(self, rec) -> str:
        """A whole record in words, as its Details tab says it (a peek at it, what a step reads): its state, and each
        field that holds something by its label, a reference by its title, a member by name, a choice in words. A
        field of a class the reader may not read is not there; a value of no known type is said as ``_plain_html``."""
        rt = self.hub.record_type_for_reading(rec.get("resourceType") or "") if isinstance(rec, dict) else None
        if rt is None:
            return self._plain_html(rec)
        unseen = visibility.hidden_fields(self.hub, self.reader(), rt)
        lc = rt.lifecycle
        st = schema.first(rec, lc["path"]) if lc else None
        lf = rt.field(lc["path"]) if lc else None  # its state, by its field's own name (a lab result's Review)
        rows = [((lf or {}).get("label") or "Status", e(rt.state_label(st)))] if st else []
        for f in rt.fields:
            if (f.get("show", True) is False or f.get("advanced") or f in unseen or (lc and f["path"] == lc["path"])
                    or (f["type"] == "list" and any(g["path"] == f["path"] + ".*" for g in rt.fields))
                    or not self._has_value(f, rec) or not schema.shows(rt, f, rec)):
                continue
            rows.append((f["label"], self._value_html(f, rec)))
        if not rows:
            return "<p class='muted'>Nothing filled in.</p>"
        return "<div class='kv'>" + "".join(f"<div><span class='muted'>{e(lbl)}:</span> {v}</div>" for lbl, v in rows) + "</div>"

    def _flat(self, v) -> str:
        if isinstance(v, dict):
            if schema.ref_of(v):
                return v.get("display") or schema.ref_of(v)
            return self._plain_of(v) or ", ".join(self._flat(x) for k, x in v.items() if k not in self.HIDDEN_KEYS)
        if isinstance(v, list):
            return ", ".join(self._flat(x) for x in v)
        return self._when(v) if isinstance(v, str) else str(v)

    def _resolve_ref(self, f, typed: str) -> str:
        """A reference as the form sent it: ``Type/id``; a key (REQ-12), an own number or an identifier, which names
        its record as ``[[...]]`` does, when that record is one the field may point at; or a name typed into a search
        box, found in the store by its words."""
        typed = str(typed).strip()
        targets = self.hub.concrete(f["target"])  # a base type's target (Subject) takes each type extending it
        if "/" in typed and typed.split("/", 1)[0] in (set(targets) | self.hub.member_types()):
            return typed
        if "*" in targets and "/" in typed and self.hub.record_type(typed.split("/", 1)[0]):
            return typed  # a reference to any record: its address, of a type the hub has
        me = getattr(getattr(self, "_local", None), "me", None)
        if "*" in targets:  # any record: picked from the suggestions ("its title · its key"), or its key typed
            tail = typed.rsplit(" · ", 1)[1].strip() if " · " in typed else typed
            if "/" in tail and self.hub.record_type(tail.split("/", 1)[0]):
                return tail
            hit = self.hub.find_key(me, tail) if me is not None else None  # None would be the hub's unchecked lookup
            if hit and hit.get("ref"):
                return hit["ref"]
        elif me is not None:  # a key names its record, never another whose words merely hold it (REQ-12 in "REQ-120")
            hit = self.hub.find_key(me, typed)
            if hit and str(hit.get("ref") or "").split("/", 1)[0] in targets:
                return hit["ref"]
        if all(t == "*" for t in targets):
            if str(f.get("path") or "").endswith(".*") or not typed:
                raise Invalid(f"{f['label']}: {typed!r} is not a record's address (Type/id, as its page's address "
                              f"ends) or key")
            # one record, by its name: found among the records the member reads, of any type
            words = re.split(r" \(| · ", typed, maxsplit=1)[0].strip()
            found = self.hub.search_records(getattr(getattr(self, "_local", None), "me", None), None, limit=50,
                                            text=words)  # (a member's own: only what they reach)
            exact = [r for r in found if words.lower() == self.hub.title(r).strip().lower()]
            hits = list(dict.fromkeys(f"{r['resourceType']}/{r['id']}" for r in (exact or found)))
            if len(hits) == 1:
                return hits[0]
            raise Invalid(f"{f['label']}: " + (f"no record is called {typed!r}: type its name or key, or pick one of "
                                               f"those suggested" if not hits else
                                               f"{len(hits)} records are called {typed!r}: type its key, or pick it "
                                               f"from those suggested"))
        hits = []
        if " · " in typed:  # picked from the suggestions: the id after the dot decides
            rid = typed.rsplit(" · ", 1)[1].strip()
            for t in targets:
                if t != "*" and t not in self.hub.member_types() and self.hub.records.read(t, rid):
                    return f"{t}/{rid}"
        lead = lambda text: re.sub(r"^[A-Za-z][A-Za-z0-9]{0,7}-\d+\s+(?=\S)", "", re.split(
            r" \(| · ", text, maxsplit=1)[0].strip())  # "WEB-3 Name (born …) · card …": its name part, without the key
        for t in targets:
            if t == "*" or t in self.hub.member_types() or not self.hub.record_type(t):
                continue
            words = lead(typed)  # a title as shown is searched by its name part
            try:  # as the member (their reach is in the query); no member: what every reader sees, no stub of what is closed
                found = self.hub.within_reach(me, self.hub.search_records(me, t, limit=50, text=words))
            except Denied:  # a type they may not read has no record called so, for them
                found = []
            name = lambda r: self.hub.title(r).strip().lower()
            exact = [r for r in found if r["id"] == typed or typed.lower() in (name(r), lead(name(r)))]
            hits += [f"{r.get('resourceType') or t}/{r['id']}" for r in (exact or found)]
        hits = list(dict.fromkeys(hits))  # a type and one under it are both targets: a record is found by each
        if len(hits) == 1:
            return hits[0]
        raise Invalid(f"{f['label']}: " + (f"no record is called {typed!r}" if not hits else
                                           f"{len(hits)} records are called {typed!r}: type more of it (a date "
                                           f"or number), or open the one you mean and link it from there"))

    def _ref_options(self, f, refs: list[str], me, rec: dict | None = None) -> tuple[list[tuple[str, str]], bool]:
        """The records a reference field may be set to, as (Type/id, key and title), and whether there are too many to
        list (then a name is typed). What it points at now (``refs``) is always one, even beyond the list or not
        readable by this member: saving the form never drops a link the member did not touch. A field with ``same``
        offers only the records that share that field's value with ``rec`` (a parcel's crate at its own site);
        while ``rec`` has none yet, all of them are offered, told apart, and saving refuses one that is not of its
        own. Records that still share a name are told apart."""
        options, many = [], False
        scope = None  # the value of the field ``same`` names, in the record the form is for
        if f.get("same") and rec:
            own = self.hub.record_type(rec.get("resourceType") or "")
            sf = own.field(f["same"]) if own else None
            if sf is not None:
                scope = schema.ref_of(schema.first(rec, sf["path"])) if sf["type"] == "reference" \
                    else schema.first(rec, sf["path"])
        members = self.hub.member_types()
        for t in self.hub.concrete(f["target"]):
            if t in members and f.get("roles"):  # only the people who hold one of the field's roles
                held = {f"{t}/{m['id']}": m["name"] for rid in f["roles"]
                        for m in self.hub.active_holders(rid, persons_only=True)}
                options += sorted(held.items(), key=lambda o: o[1])
            elif t in members:  # a reference to a member of the practice: the people on the team
                options += [(f"{t}/{m['id']}", m["name"]) for m in self.hub.members("person")
                            if m["status"] == "active"]
            elif t != "*" and self.hub.record_type(t) and self._may_read(me, t):
                tt = self.hub.record_type(t)
                tsf = tt.field(f["same"]) if f.get("same") and tt else None
                if tsf is not None and scope:  # only the records of the same scope (a crate at its own site)
                    found = [r for r in self.hub.records.search(t, limit=None, **self.hub._reach_arg(me, [t]))
                             if (schema.ref_of(schema.first(r, tsf["path"])) if tsf["type"] == "reference"
                                 else schema.first(r, tsf["path"])) == scope]
                else:
                    found = self.hub.records.search(t, limit=PICK + 1, **self.hub._reach_arg(me, [t]))
                many = many or len(found) > PICK
                # no scope yet: every one, each with the record it is of, to tell them apart
                options += [(f"{t}/{r['id']}", self._with_scope(self.hub.labelled(r), r, tsf)
                             if tsf is not None and not scope else self.hub.labelled(r)) for r in found[:PICK]]
        have = {v for v, _ in options}

        reach = self.reach_of(me)

        def shown(r):
            t, _, rid = r.partition("/")
            if t in members:
                m = self.hub.db.members.find_one({"_id": rid}, fields=["name"])
                return m["name"] if m else r
            return (self.hub.labelled(self.hub.records.read(t, rid) or {}) or r) \
                if self._may_read(me, t) and not reach.keeps_from(r) else r
        options = [(r, shown(r)) for r in refs if r not in have] + options
        names: dict[str, int] = {}
        for _, lbl in options:
            names[lbl] = names.get(lbl, 0) + 1
        # records that still share a name are told apart by the end of their address
        return [(v, f"{lbl} · {v.split('/', 1)[1][-6:]}" if names[lbl] > 1 else lbl) for v, lbl in options], many

    def _with_scope(self, label: str, r: dict, sf: dict) -> str:
        """A record's label with the record it is of (``same``): Crate 1 (North site)."""
        ref = schema.ref_of(schema.first(r, sf["path"])) if sf["type"] == "reference" else None
        if not ref or "/" not in ref:
            return label
        t, _, rid = ref.partition("/")
        me = self.reader()
        there = self.hub.records.read(t, rid) if self.hub.record_type(t) and (
            me is None or not self.reach_of(me).keeps_from(ref)) else None
        return f"{label} ({self.hub.title(there)})" if there else label

    def _any_record_input(self, f, name: str, refs: list[str], me) -> str:
        """A reference to one record of any type (what an enquiry became): a search box suggesting the records the
        member reads, each as its title, its type and its key (or address). Saving finds the one picked, a key typed
        (CLI-3), an address (Type/id) or a name that only one record has."""
        def tag(r: dict) -> str:
            ref = f"{r['resourceType']}/{r['id']}"
            rt = self.hub.record_type(r["resourceType"])
            return (f"{self.hub.title(r) or ref}" + (f" ({rt.label})" if rt else "")
                    + f" · {self.hub.key_of(ref) or ref}")
        found = [r for r in self.hub.search_records(me, None, limit=PICK)
                 if r.get("resourceType") and r.get("id")]
        cur = ""
        if refs:
            t, _, rid = refs[0].partition("/")
            rec = self.hub.records.read(t, rid) if self.hub.record_type(t) and self._may_read(me, t) \
                and not self.reach_of(me).keeps_from(refs[0]) else None
            cur = tag(rec) if rec else refs[0]
        dl = f"dl-{abs(hash(name)) % 10**8}"
        req = " required" if f.get("required") else ""
        cid, ids = self._control_id(name, True)
        ctl = (f'<input name="{e(name)}"{ids} list="{dl}" value="{e(cur)}" autocomplete="off"{req} '
               f'placeholder="type a name or key"><datalist id="{dl}">'
               + "".join(f'<option value="{e(tag(r))}">' for r in found) + '</datalist>')
        helps = ([f["help"]] if f.get("help") else []) + [
            "Type a name or key; recent records are suggested, and any record you read can be found."]
        return self._labelled(f, ctl, cid, helps)

    def _input(self, f, rec, me) -> str:
        """A form control for a field, filled from the record (none for a field of a class they may not write)."""
        if not visibility.may_field(self.hub, me, f, write=True):
            return ""
        name = f["path"].removesuffix(".*")
        vals = [v for v in schema.get(rec, schema.locate(rec, f["path"], f.get("with"))) if v not in (None, "")] \
            if rec else []
        if f.get("required_unless") and rec:  # not required while the record is in the state that excuses it
            f = {**f, "required": schema.is_required(f, rec)}
        spec = {**f, "name": name}
        if f["type"] == "member" and rec and rec.get("resourceType") and (
                rt := self.hub.record_type(rec["resourceType"])) is not None:
            if team := self.hub.scope_to_name_in(rt, rec):  # the people its scope lists are those it may name
                # a stamp field (who raised it) is not given work, so no team limits it: only who reaches the scope
                spec["_reach_of" if f.get("form_default") == "me" else "_team_of"] = team
        if f["type"] == "table":
            return self._table_grid(f, vals[0] if vals else [], me)
        if f["type"] == "reference":
            # a list field (list = true) holds its references as one list; a path through a list (x.*) one each
            refs = [schema.ref_of(x) for v in vals for x in (v if isinstance(v, list) else [v]) if schema.ref_of(x)]
            multi = f["path"].endswith(".*") or bool(f.get("list"))
            if all(t == "*" for t in f["target"]) and not multi:
                return self._any_record_input(f, name, refs, me)
            if all(t == "*" for t in f["target"]):  # any records, several: their addresses are typed
                req = " required" if f.get("required") else ""
                cid, ids = self._control_id(name, True)
                ctl = (f'<input name="{e(name)}"{ids} value="{e(", ".join(refs))}" autocomplete="off" '
                       f'spellcheck="false" placeholder="Type/id"{req}>')
                helps = ([f["help"]] if f.get("help") else []) + [
                    "Its address, Type/id, as its page's address ends" + (": several, separated by commas." if multi
                                                                          else ".")]
                return self._labelled(f, ctl, cid, helps)
            options, many = self._ref_options(f, refs, me, rec)
            own = self.hub.record_type((rec or {}).get("resourceType", ""))
            if own and own.parent == f["path"] and rec.get("id"):  # a record is never its own parent
                options = [(v, lbl) for v, lbl in options if v != f"{own.id}/{rec['id']}"]
            if many and not multi:  # too many to list: type a name; the store is searched when the form is saved
                dl = f"dl-{abs(hash(name)) % 10**8}"
                cur = refs[0] if refs else ""
                tag = lambda v, l: f"{l} · {v.split('/', 1)[1]}"  # a name and its id: two people may share a name
                lbl = tag(cur, dict(options).get(cur, cur)) if cur else ""
                req = " required" if f.get("required") else ""
                cid, ids = self._control_id(name, True)
                ctl = (f'<input name="{e(name)}"{ids} list="{dl}" value="{e(lbl)}" autocomplete="off"{req} '
                       f'placeholder="type a name or number"><datalist id="{dl}">'
                       + "".join(f'<option value="{e(tag(v, l))}">' for v, l in options) + '</datalist>')
                helps = ([f["help"]] if f.get("help") else []) + [
                    "Type a name; the closest few are suggested, and any record can be found."]
                return self._labelled(f, ctl, cid, helps)
            if multi and len(options) <= self.CHIPS and options:  # a few to choose several of: chips to tick
                return self._option_cards({**f, "name": name}, options, refs, multi=True)
            opts = "".join(f'<option value="{e(v)}"{" selected" if v in refs else ""}>{e(lbl)}</option>'
                           for v, lbl in options)
            req = " required" if f.get("required") else ""
            cid, ids = self._control_id(name, bool(f.get("help")))
            ctl = (self._sent(name) if multi else "") + (
                f'<select name="{e(name)}"{ids}{" multiple size=4" if multi else ""}{req}>'
                f'{"" if multi else "<option value=></option>"}{opts}</select>')
            return self._labelled(f, ctl, cid, [f["help"]] if f.get("help") else [])
        val = vals[0] if vals else None
        if self._as_json(f, val):  # structured values are edited as JSON, never as Python's repr
            txt = json.dumps(val, indent=1, ensure_ascii=False, default=decimals.jsonable) if val not in (None, "", [], {}) else ""
            req = " required" if f.get("required") else ""
            cid, ids = self._control_id(name, True)
            ctl = (f'<textarea class="mono" name="{e(name)}"{ids} rows="{min(12, txt.count(chr(10)) + 2)}" '
                   f'spellcheck="false"{req}>{e(txt)}</textarea>')
            return self._labelled(f, ctl, cid, ["JSON"] + ([f["help"]] if f.get("help") else []))
        if f["type"] == "datetime" and isinstance(val, str):
            if "T" in val:
                val = val[:16]  # what a datetime-local input shows; seconds and zone are kept unless changed
            elif val:  # a date-only value: a date input, so saving does not blank it
                spec = {**spec, "type": "date"}
        if f["type"] == "member" and isinstance(val, str):
            val = val.removeprefix("member:")
        if f["type"] == "boolean" and not f.get("required"):  # not ticked is not "no": unknown stays unknown
            cur = "" if val is None else ("true" if val else "false")
            opts = "".join(f'<option value="{v}"{" selected" if v == cur else ""}>{lbl}</option>'
                           for v, lbl in (("", e(f.get("empty") or "Not recorded")), ("true", "Yes"), ("false", "No")))
            cid, ids = self._control_id(name, bool(f.get("help")))
            return self._labelled(f, f'<select name="{e(name)}"{ids}>{opts}</select>', cid,
                                  [f["help"]] if f.get("help") else [])
        choices = ([{"value": c, "label": self._choice_label(f, c)} for c in f["choices"]]
                   if f["type"] == "choice" else None)
        if choices is not None and f.get("choices_from") and val not in (None, "") and \
                str(val) not in [str(c["value"]) for c in choices]:  # one the list no longer gives: kept as it is
            choices.append({"value": val, "label": str(val)})
        if f["type"] == "markdown":  # the editor starts from the text as its reader sees it, and offers the titles
            rt = self.hub.record_type((rec or {}).get("resourceType", "")) if rec else None
            spec["_start"] = self.markdown_html(str(val or ""), rec if rt else None, me)
            if rt:
                spec["_type"] = rt.id
            if rt and self._may_read(me, rt.id):
                spec["_titles"] = sorted({self.hub.title(r) for r in self.hub.records.search(rt.id, limit=300, **self.hub._reach_arg(me, [rt.id]))})
        return self._field(spec, choices, val)

    def _new_files(self, rt, me) -> list[dict]:
        """The attachment fields a new record's form takes a file for: shown, at a path a form writes, not a
        workflow's, of a class the member may write, and on the type's create screen when it has one."""
        screen = rt.screen("create")
        named = {n for t in screen for n in t["fields"]} if screen is not None else None
        hidden = {f["name"] for f in visibility.hidden_fields(self.hub, me, rt, write=True)}
        return [f for f in rt.fields if f["type"] == "attachment" and SIMPLE.fullmatch(f["path"])
                and f.get("show", True) is not False and schema.written_by(rt, f) == "anyone" and f["name"] not in hidden
                and (named is None or f["name"] in named)]

    def _new_files_html(self, rt, me, kept: dict | None) -> str:
        """A file box for each of them; a form shown again after a refusal asks for its files again (a browser
        never fills a file box in)."""
        out = []
        for f in self._new_files(rt, me):
            name = f["path"].removesuffix(".*")
            helps = ([f["help"]] if f.get("help") else []) + [f"at most {self.hub.MAX_FILE // (1024 * 1024)} MB"] + (
                ["choose the file again"] if (kept or {}).get("_files") else [])
            cid, ids = self._control_id(name, True)
            req = " required" if f.get("required") else ""
            out.append(self._labelled(f, f'<input type="file" name="{e(name)}"{ids}{req}>', cid, helps))
        return "".join(out)

    def _graph_panels(self, me, rt, rec, ref: str) -> str:
        """For each graph (``graph``; fields sharing the same words are one, as a lot's parts and what it was split
        from), where it leads from this record at every level, both ways: down (what it points at, and what those
        point at), shown when it goes deeper than the record's own fields; up (everything that leads here). A row's
        other values (how many, which positions) go beside each record, and the field it came by when the graph has
        several. Past ``TRACE_ROWS`` the rest are counted, and the trace export has them all."""
        out = []
        held = {ref: rec}
        for g in rt.graph_groups:
            by_rel = {f["rel"]: f for f in g["fields"]}
            for way in ("down", "up"):
                got = self.hub.graph_reach(me, ref, g["rels"], way)
                rows, hidden, more = got["rows"], got["hidden"], got["more"]
                if way == "down" and not more and not any(d > 1 for d, *_ in rows):
                    continue  # one level: the record's own fields show it already
                if not rows and not hidden:
                    continue
                for _, r, x, _, _ in rows:
                    held[r] = x
                items = []
                for d, r, x, via, rel in rows:
                    f = by_rel.get(rel) or g["fields"][0]
                    holder, target = (held.get(via), r) if way == "down" else (x, via)
                    words = [f["label"]] if len(g["fields"]) > 1 and not f.get("table") else []
                    if f.get("table") and holder:
                        words += schema.row_words(rt, f, holder, target)
                    items.append(f'<li style="--depth:{d - 1}">{self.record_link(r)}'
                                 + (f' <span class="muted">{e(" · ".join(words))}</span>' if words else "") + "</li>")
                notes = []
                if more:
                    href = (f"{self.record_href(ref)}/trace?graph={urllib.parse.quote(g['fields'][0]['path'])}"
                            f"&amp;way={way}")
                    notes.append(f"And more: the first {len(rows)} are shown. <a href=\"{href}\">Download the whole "
                                 f"trace</a> (CSV).")
                if hidden:
                    notes.append(f"And {hidden} you may not see.")
                note = "".join(f"<p class='muted'>{n}</p>" for n in notes)
                out.append(f"<section class='section graph'><h2>{e(g[way])}</h2>"
                           + (f"<ul class='tree'>{''.join(items)}</ul>" if items else "") + note + "</section>")
        return "".join(out)

    def _on_screen(self, rt, op: str) -> list[dict] | None:
        """The tabs of the type's screen for ``op``, each with the editable fields it shows (None: no screen)."""
        editable = {f["name"]: f for f in self._editable(rt)}
        tabs = rt.screen(op)
        if tabs is None and op in ("create", "edit"):  # none of its own: one built from its fields (``nova/defaults.py``)
            tabs = defaults.screen(self.hub, rt, list(editable.values()))
        if tabs is None:
            return None
        return [{"label": t["label"], "fields": [editable[n] for n in t["fields"] if n in editable]} for t in tabs]

    def _advanced_off_screen(self, rt, op: str) -> list[dict]:
        shown = {n for t in rt.screen(op) or [] for n in t["fields"]}
        return [f for f in self._editable(rt) if f.get("advanced") and f["name"] not in shown]

    def _tabbed(self, tabs: list[dict], draw, key: str) -> str:
        """Tabs drawn as labelled groups, with links between them when there are several (no script needed)."""
        tabs = [t for t in tabs if t["fields"]]
        if len(tabs) == 1 and not tabs[0]["label"]:
            return "".join(draw(f) for f in tabs[0]["fields"])
        ids = [f"{key}-{i}" for i in range(len(tabs))]
        nav = ('<nav class="tabs form-tabs" aria-label="Parts of the form">' + "".join(
            f'<a href="#{i}">{e(t["label"] or "Details")}</a>' for i, t in zip(ids, tabs)) + "</nav>") \
            if len(tabs) > 1 else ""
        return nav + "".join(f'<fieldset id="{i}" class="tabpanel"><legend>{e(t["label"] or "Details")}</legend>'
                             f'{"".join(draw(f) for f in t["fields"])}</fieldset>' for i, t in zip(ids, tabs))

    def _inputs(self, rt, rec, me, op: str = "edit", skip=()) -> str:
        """The form's controls: the type's screen for ``op`` (create, edit) in its tabs, or, with no screen, every
        field with the pack's ``advanced`` ones (whole structures, as JSON) folded away below. ``skip``: names of
        fields the form does not offer (a part's owner, set already)."""
        tabs = self._on_screen(rt, op)
        rec = {"resourceType": rt.id, **rec} if rec else rec  # (a new record's seed names its type: its scope's team)
        if skip:
            tabs = [{**t, "fields": [f for f in t["fields"] if f["name"] not in skip]} for t in tabs] \
                if tabs is not None else None
            rt = _Without(rt, skip)
        if tabs is not None:
            out = self._tabbed(tabs, lambda f: self._input(f, rec, me), f"{op}-{rt.id.lower()}")
            if op == "edit":  # the whole values (as JSON) stay in reach below the screen, as without one
                adv = "".join(self._input(f, rec, me) for f in self._advanced_off_screen(rt, op))
                if adv:
                    out += f'<details class="advanced"><summary>All values, as JSON</summary>{adv}</details>'
            return out
        plain = "".join(self._input(f, rec, me) for f in self._editable(rt) if not f.get("advanced"))
        adv = "".join(self._input(f, rec, me) for f in self._editable(rt) if f.get("advanced"))
        if adv:
            plain += (f'<details class="advanced"><summary>All values, as JSON</summary><p class="muted">Only for what '
                      f'the fields above do not cover (a second phone, an old address).</p>{adv}</details>')
        return plain

    @staticmethod
    def _as_json(f, val) -> bool:
        return f["type"] in ("object", "json") or (f["type"] == "list" and isinstance(val, list)
                                                   and any(isinstance(x, (dict, list)) for x in val))

    def _coerce(self, f, raw):
        """A form value as the field's type; None clears it."""
        if f["type"] == "reference":
            vals = raw if isinstance(raw, list) else [raw]
            if all(t == "*" for t in f["target"]) and (f["path"].endswith(".*") or f.get("list")):  # typed, several
                vals = [x for v in vals if v for x in re.split(r"[,\s]+", str(v)) if x]
            vals = list(dict.fromkeys(self._resolve_ref(f, v) for v in vals if v))
            if f["path"].endswith(".*") or f.get("list"):
                return vals
            return vals[-1] if vals else None
        if f.get("list") and f["type"] not in ("list", "table", "object", "json"):
            # a list of members, choices or values: every one sent (ticked, picked, or a line each), not the last
            sent = [x.strip() for v in (raw if isinstance(raw, list) else [raw]) if v not in (None, "")
                    for x in str(v).splitlines() if x.strip()]
            one = {**f, "list": False}
            return list(dict.fromkeys(v for v in (self._coerce(one, x) for x in sent) if v not in (None, "")))
        raw = raw[-1] if isinstance(raw, list) else raw  # a checked box sends "false" then "true"
        if raw in (None, ""):
            return None
        if f["type"] == "number":
            try:
                n = float(raw)
            except ValueError:
                raise Invalid(f"{f['label']}: {raw!r} is not a number") from None
            return int(n) if n.is_integer() else n
        if f["type"] == "decimal":
            try:
                return decimals.to_decimal(raw, f["scale"])
            except ValueError as exc:
                raise Invalid(f"{f['label']}: {exc}") from None
        if f["type"] == "boolean":
            return raw == "true"
        text = str(raw).strip()
        if f["type"] in ("object", "json") or (f["type"] == "list" and text.startswith("[")):
            try:
                val = json.loads(text)
            except ValueError as exc:
                raise Invalid(f"{f['label']}: this is not valid JSON ({exc.msg}, line {exc.lineno})") from None
            if f["type"] == "list" and not isinstance(val, list):
                raise Invalid(f"{f['label']}: a list, in [ ]")
            if f["type"] == "object" and not isinstance(val, dict):
                raise Invalid(f"{f['label']}: an object, in {{ }}")
            return val
        if f["type"] == "list":
            return [x.strip() for x in text.splitlines() if x.strip()]
        return raw

    def _from_form(self, rt, form: dict, *, partial: bool, before: dict | None = None, op: str | None = None,
                   only: list[str] | None = None, lenient: bool = False) -> dict:
        """The values a form sent, for the fields it showed: the screen for ``op``, or ``only`` these names.
        ``lenient``: a value that is not of its field's type is left out, not refused (to show a refused form again)."""
        def coerce(f, raw):
            try:
                return True, self._coerce(f, raw)
            except Invalid:
                if not lenient:
                    raise
                return False, None
        data = {}
        fields = self._editable(rt, moves=only is not None)  # ``only``: a move's screen, which gives what it decides
        if only is None and op is not None and rt.screen(op) is not None:
            only = [n for t in rt.screen(op) for n in t["fields"]]
            if op == "edit":
                only += [f["name"] for f in self._advanced_off_screen(rt, op)]
        if only is not None:
            fields = [f for f in fields if f["name"] in only]
        # whole values first, then the plain values inside them, so a field for name.0.family edits the name
        fields = [f for f in fields if not NESTED.fullmatch(f["path"])] + [f for f in fields if NESTED.fullmatch(f["path"])]
        for f in fields:
            key = f["path"].removesuffix(".*")
            if NESTED.fullmatch(f["path"]):
                if key not in form:
                    continue
                ok, val = coerce(f, form.get(key, []))
                if not ok:
                    continue
                top = key.split(".", 1)[0]
                current = {top: data[top]} if top in data else (before or {})
                where = schema.locate(current, key, f.get("with"))
                old = schema.first(before or {}, schema.locate(before or {}, key, f.get("with")))
                if f["type"] == "reference":  # one inside a list or object (participant.0.actor): sent as Type/id
                    if val == schema.ref_of(old):
                        continue
                    if isinstance(old, dict) and val:  # kept in the shape the record holds it in, display dropped
                        val = {**{k: v for k, v in old.items() if k != "display"}, "reference": val}
                if f["type"] == "datetime" and isinstance(old, str) and isinstance(val, str) and old.startswith(val):
                    continue  # the input shows minutes; an unchanged value keeps its seconds and zone
                if val == old or (val in (None, "") and old in (None, "")):
                    continue
                rest = where.split(".", 1)[1]
                data[top] = schema.set_in(current.get(top), rest.split("."), val, f.get("with"))
                continue
            if key not in form and not (f["type"] == "reference" and f["path"].endswith(".*") and partial):
                continue
            if f["type"] == "table":
                try:
                    val = self._rows_from_form(f, form, (before or {}).get(key))
                except Invalid:
                    if not lenient:
                        raise
                    continue
                if before is not None and self._same_rows(val, before.get(key)):
                    continue
                data[key] = val or None
                continue
            ok, val = coerce(f, form.get(key, []))
            if not ok:
                continue
            if before is not None:
                old = before.get(key)
                if f["type"] == "datetime" and isinstance(old, str) and isinstance(val, str) and old.startswith(val):
                    continue  # the input shows minutes; an unchanged value keeps its seconds and zone
                if f["type"] == "reference" and old is not None:  # the form sends Type/id; the record holds {reference}
                    old = [schema.ref_of(x) for x in old] if isinstance(old, list) else schema.ref_of(old)
                if val == old or (val in (None, []) and old in (None, "", [], {})):
                    continue  # unchanged: leave it as it is
            data[key] = val
        if not partial:
            data = {k: v for k, v in data.items() if v is not None}
        return data

    # ------------------------------------------------------------------------------------------ lists
    def page_record_types(self, req):
        me, hub = req["me"], self.hub
        rows: list[str] = []
        rts = hub.record_types()
        under: dict[str | None, list[str]] = {}  # each type under the nearest of the hub's types above it
        for t, rt in rts.items():
            up = next((a for a in rt.ancestors if a in rts and a not in schema.bases()), None)
            under.setdefault(up, []).append(t)

        def walk(t: str, depth: int) -> None:
            rt = rts[t]
            if not self._may_read(me, t) or rt.part_of:  # a part is reached through its owner (and so are its kinds)
                return
            n = hub.count_records(me, t)  # what its list shows (its kinds' records too), by the same reach
            kinds = ' <span class="muted">(each is one of the kinds under it)</span>' if rt.abstract else ""
            rows.append(f'<tr><td>{"&emsp;" * depth}{"↳ " if depth else ""}<a href="/records/{e(t)}">{e(rt.plural)}</a>'
                        f'{kinds}</td><td>{e(rt.summary)}</td><td class="muted">{e(rt.data_class)}</td><td>{n}</td></tr>')
            for c in sorted(under.get(t, []), key=lambda c: (rts[c].order, c)):
                walk(c, depth + 1)
        for t in sorted(under.get(None, []), key=lambda t: (rts[t].order, t)):
            walk(t, 0)
        body = ('<div class="tablewrap"><table><tr><th>Records</th><th>What they are</th><th>Data class</th>'
                '<th>Count</th></tr>' + "".join(rows) + "</table></div>") if rows else (
            "<p class='muted'>You may not read any record types.</p>")
        return self.layout(req, "Records", body)

    def page_records(self, req, rtype):
        me, hub = req["me"], self.hub
        if rtype in hub.member_types():  # members are the team, not records
            from .server import Redirect
            raise Redirect("/team")
        rt = hub.record_type(rtype)
        if not rt:
            raise Invalid(f"there is no record type {rtype}")
        if not hub.may_read(me, rtype):
            raise Denied(f"{me['name']} may not read {rt.plural.lower()}")
        q = req["query"].get("q", "").lower()
        from .server import SHOWN
        linked = req["query"].get("linked", "")
        if "add" in req["query"]:  # the filter form: a filter added to the address, which then says it plainly
            carry = {k: v for k, v in req["query"].items() if k not in ("add", "value") and not k.startswith("value.")}
            added = req["query"]["add"]  # what was typed, else what was picked from the field's own list
            said = (req["query"].get("value", "").strip() or req["query"].get(f"value.{added}", "").strip()) if added else ""
            if said:
                carry[f"f.{added}"] = said
            raise self._redirect(self._list_href(rtype, carry))
        lst = listing.parse(hub, me, rt, req["query"])
        if lst.active and not hasattr(hub.records, "reindex"):  # a store that cannot filter in its database
            lst = listing.Listing(problems=["This practice keeps its records elsewhere, so a list cannot be filtered "
                                            "or sorted here."])
        listed = {"match": lst.match, "order": lst.order}
        # a booked thing (a visit): in time order, and Today, the day's in the order they come
        timed = bool(rt.date and "start" in (rt.base_map or {}))
        today = timed and req["query"].get("when") == "today"
        if linked:  # every one linked to a record ("Show all" under its links): the record's page shows 50
            recs, more = self._linked_records(me, rtype, rt, linked), False
        elif today:
            day = hub.engine.now().date().isoformat()
            recs = [r for r in keep.framed_all(hub, me, hub.search_records(me, rtype, limit=None, text=q or None, **listed))
                    if schema.record_date(rt, r)[:10] == day]
            if not lst.order:
                recs.sort(key=lambda r: schema.record_date(rt, r))
            more = False
        else:
            # a search of a tree of kinds (the wiki's pages) takes in every kind of page the member may read, as the tree does
            tree = schema.tree_base(rt) if q and not lst.active else None
            recs = keep.framed_all(hub, me, hub.search_records(me, tree.id if tree else rtype, limit=SHOWN + 1,
                                                               text=q or None, **listed))  # without what they may not read
            more, recs = len(recs) > SHOWN, recs[:SHOWN]
            if timed and not lst.order:
                recs.sort(key=lambda r: schema.record_date(rt, r), reverse=True)
        hub.note_list(me, recs, how="search" if q else "list", what=f"records:{rtype}", text=q or None)
        lc = rt.lifecycle
        heads = visibility.shown(hub, me, rt, schema.list_columns(rt))  # a part: which record it is part of, first; the export has the same
        keyed = any((r.get("meta") or {}).get("key") for r in recs)  # a store that keeps keys: a Key column
        kinds = len(hub.family(rtype)) > 1 or any(r.get("resourceType") not in (None, rtype) for r in recs)  # a type with kinds under it lists theirs too: a Type column says which

        def own(r):  # a kind of the tree is read by its own type: its states, its fields
            return hub.record_type(r.get("resourceType") or rtype) or rt

        def fields_of(r):
            return {f["path"] for f in own(r).fields}

        def kind(r):
            k = hub.record_type(r.get("resourceType") or rtype)
            return f"<td>{e(k.label if k else r.get('resourceType') or '')}</td>" if kinds else ""
        rows = "".join(
            "<tr>" + (f'<td class="key">{e((r.get("meta") or {}).get("key") or "")}</td>' if keyed else "")
            + f'<td><a href="{e(self.record_href(f"{r.get("resourceType") or rtype}/{r["id"]}"))}">{e(hub.title(r))}</a></td>'
            + kind(r)
            + (f'<td>{self._state_loz(schema.first(r, lc["path"]), own(r))}</td>' if lc else "")
            + "".join(f"<td>{self._value_html(f, r) if schema.shows(own(r), f, r) and (own(r).id == rt.id or f['path'] in fields_of(r)) else ''}</td>"
                      for f in heads)
            + "</tr>" for r in recs)
        said_q = req["query"].get("q", "").strip()  # what was searched for: an empty result then says nothing matches it
        table = (f'<div class="tablewrap"><table><tr>' + ("<th>Key</th>" if keyed else "") + f'<th>{e(rt.label)}</th>'
                 + ("<th>Type</th>" if kinds else "") + ("<th>Status</th>" if lc else "")
                 + "".join(f"<th>{e(f['label'])}</th>" for f in heads) + f"</tr>{rows}</table></div>") if recs else (
            f"<p class='muted'>No {e(self._lower(rt.plural))} "
            + (f"match '{e(said_q)}'" if said_q else "match" if lst.chips else "yet") + ".</p>")
        if req["query"].get("parent"):  # the old way to add under a record: its create form now has its own page
            raise self._redirect(f"/records/{rtype}/new?parent={urllib.parse.quote(req['query']['parent'])}")
        create = (f'<a class="btn primary" href="/records/{e(rtype)}/new" data-modal>Create</a>'
                  if self._may_create(me, rtype) and not self.is_subject_type(rtype) and not rt.part_of else "")
        if rt.part_of:
            ol = self._owner_label(rt)
            table = (f'<div class="flash info"><p>Each {e(self._lower(rt.label))} is part of {e(a_an(ol))}: open one '
                     f'from its {e(ol)}, and add one there.</p></div>' + table)
        search = (f'<form class="inline"><input name="q" value="{e(q)}" placeholder="Search {e(self._lower(rt.plural))}" aria-label="Search {e(self._lower(rt.plural))}">'
                  + (f'<input type="hidden" name="when" value="today">' if today else "")
                  + "".join(f'<input type="hidden" name="{e(k)}" value="{e(v)}">' for k, v in lst.query().items())
                  + f'<button class="secondary">Search</button></form>')
        if not linked:
            search += self._filter_bar(me, rtype, rt, lst, req["query"])
        if timed and not linked:  # all of them, latest first, or today's in the order they come
            qq = f"&q={urllib.parse.quote(q)}" if q else ""
            qq += "".join(f"&{urllib.parse.quote(k)}={urllib.parse.quote(v)}" for k, v in lst.query().items())
            search += (f'<nav class="filters when" aria-label="Which ones">'
                       f'<a class="btn {"secondary" if today else "selected"}" href="/records/{e(rtype)}{"?q=" + e(urllib.parse.quote(q)) if q else ""}"'
                       f'{"" if today else " aria-current=page"}>All, latest first</a>'
                       f'<a class="btn {"selected" if today else "secondary"}" href="/records/{e(rtype)}?when=today{e(qq)}"'
                       f'{" aria-current=page" if today else ""}>Today</a></nav>')
        note = (f"<p class='muted'>The {SHOWN} most recently changed are shown: search to find any other.</p>"
                if more else "")
        if today and not recs:
            table = f"<p class='muted'>No {e(self._lower(rt.plural))} today.</p>"
        qs = f"?q={urllib.parse.quote(q)}" if q else ""
        export = (f'<a class="btn secondary" href="/records/{e(rtype)}/export{e(qs)}" data-modal>Export</a>'
                  if recs or hub.is_policy_owner(me) else "")
        if not linked and self.may_import(me, rtype):
            export += f'<a class="btn secondary" href="/records/{e(rtype)}/import" data-modal>Import</a>'

        if linked:
            owner = hub.short_title(self._seen(me, linked) or {})
            title = f"{rt.plural} linked to {owner}"
            back = f'<p><a href="{e(self.record_href(linked))}">Back to {e(owner)}</a></p>'
            return self.layout(req, title, back + table, crumbs=[("/records", "Records"), (f"/records/{rtype}", rt.plural),
                                                                 (self.record_href(linked), owner), (None, "Linked")],
                               subnav=self.navigator(me, rtype))
        export += "".join(f'<a class="btn secondary" href="{e(l["href"])}">{e(l["text"])}</a>'
                          for l in self.pack_page_links(me, list_of=rtype))   # a module's own page for this kind
        return self.layout(req, rt.plural, search + table + note,
                           crumbs=[("/records", "Records"), (None, rt.plural)], subnav=self.navigator(me, rtype),
                           actions=export + create)

    # ---------------------------------------------------------------- a list's filters and sort, and saved filters
    @staticmethod
    def _list_href(rtype: str, query: dict) -> str:
        return f"/records/{rtype}" + (f"?{listing.encode(query)}" if query else "")

    def _filter_bar(self, me, rtype: str, rt, lst, query: dict) -> str:
        """The list's filters as chips (each clears alone, the rest staying in the address), what was left out and
        why, the form that adds a filter or a sort, and the one that keeps them under a name."""
        hub = self.hub
        # the address as it is used: what was left out is no longer in it, and the filters and sort are the list's own
        rest = {**{k: v for k, v in query.items() if k not in ("add", "value") and not k.startswith("value.")
                   and not listing.is_filter_key(k)},
                **lst.query()}
        out = []
        if lst.problems:
            out.append('<div class="flash warning" role="status"><ul>' + "".join(f"<li>{e(p)}</li>" for p in lst.problems)
                       + "</ul></div>")
        chips = []
        for c in lst.chips:
            gone = {k: v for k, v in rest.items() if k != c.key}
            chips.append(f'<a class="chip on{" bad" if c.unresolved else ""}" href="{e(self._list_href(rtype, gone))}" '
                         f'title="Clear this filter" '
                         f'aria-label="Clear the filter {e(c.field["label"])}: {e(c.words)}'
                         f'{" (no record found)" if c.unresolved else ""}">'
                         f'{e(c.field["label"])}: {e(c.words)} <span aria-hidden="true">×</span></a>')
        if lst.sort:
            f, desc = lst.sort
            gone = {k: v for k, v in rest.items() if k != "sort"}
            chips.append(f'<a class="chip on" href="{e(self._list_href(rtype, gone))}" title="Clear the sort" '
                         f'aria-label="Clear the sort by {e(f["label"])}">Sorted by {e(f["label"])}'
                         f'{" (high to low)" if desc else ""} <span aria-hidden="true">×</span></a>')
        if chips:
            out.append('<nav class="filters" aria-label="Filters on this list">' + "".join(chips) + "</nav>")
        fields = listing.filterable(hub, me, rt)
        sorts = listing.sortable(hub, me, rt)
        if fields or sorts:
            hidden = "".join(f'<input type="hidden" name="{e(k)}" value="{e(v)}">' for k, v in rest.items() if k != "sort")
            again = next((c for c in lst.chips if c.unresolved), None)  # a value that found nothing: the form has it to correct
            pick = "".join(f'<option value="{e(f["name"])}"{" selected" if again and again.field["name"] == f["name"] else ""}>'
                           f'{e(f["label"])}</option>' for f in fields)
            how = ("".join(f'<option value="{e(f["name"])}"{" selected" if lst.sort and lst.sort[0] is f and not lst.sort[1] else ""}>'
                           f'{e(f["label"])}, low to high</option>'
                           f'<option value="-{e(f["name"])}"{" selected" if lst.sort and lst.sort[0] is f and lst.sort[1] else ""}>'
                           f'{e(f["label"])}, high to low</option>' for f in sorts))
            picks = "".join(self._filter_pick(me, rt, f) for f in fields)  # a reference's records, a choice's options
            out.append(
                f'<details class="addfilter"{" open" if lst.problems else ""}><summary>Filter and sort</summary>'
                f'<form method="get" action="/records/{e(rtype)}" class="filters">{hidden}'
                + (f'<label>Filter by <select name="add" data-filter-field><option value="">(none)</option>{pick}</select></label>'
                   f'<label data-filter-text>is <input name="value" placeholder="open,review  !done  2026-01-01..  me  none  '
                   f'a name, key or code" aria-label="Value to filter by"'
                   f'{f" value={chr(34)}{e(again.text)}{chr(34)}" if again else ""}></label>{picks}' if fields else "")
                + (f'<label>Sort by <select name="sort"><option value="">(newest first)</option>{how}</select></label>'
                   if sorts else "")
                + '<button class="secondary">Apply</button></form></details>')
        if lst.active:
            out.append(
                f'<form method="post" action="/me/filters" class="filters"><input type="hidden" name="type" value="{e(rtype)}">'
                f'<input type="hidden" name="query" value="{e(listing.encode(lst.query()))}">'
                f'<label>Save this list as <input name="name" maxlength="{listing.MAX_NAME}" required '
                f'aria-label="Name of the saved filter"></label><button class="secondary">Save filter</button></form>')
        if listing.saved(hub, me["id"]):
            out.append('<p class="muted"><a href="/me/filters">Your saved filters</a></p>')
        return "".join(out)

    def _filter_pick(self, me, rt, f: dict) -> str:
        """The list a filter's value is picked from, for a field that has one: a reference's records (a name, and its
        key), a choice's or a state's options. Hidden until the filter's field is chosen (a box to type in stays for
        several values, ``!`` and the rest); none for a field with no list, or too many records to show."""
        from .. import views as viewmod
        opts: list[tuple[str, str]] = []
        if f["type"] == "reference":
            options, many = self._ref_options(f, [], me)
            if many or not options or len(options) > 100:
                return ""
            for v, lbl in options:
                key = self.hub.key_of(v)
                opts.append((v, f"{lbl} ({key})" if key and key not in lbl else lbl))
        elif f["type"] == "choice" and (f.get("choices") or rt.lifecycle):
            state = bool(rt.lifecycle) and f["path"] == rt.lifecycle.get("path")
            opts = [(str(c), rt.state_label(c) if state else self._choice_label(f, c))
                    for c in ((viewmod.list_states(self.hub, rt, me) if state else None) or f.get("choices") or [])]
        else:
            return ""
        name = f"value.{f['name']}"
        return (f'<label data-filter-pick="{e(f["name"])}" hidden>is <select name="{e(name)}" disabled '
                f'aria-label="{e(f["label"])} to filter by"><option value="">(choose)</option>'
                + "".join(f'<option value="{e(v)}">{e(lbl)}</option>' for v, lbl in opts) + '</select></label>')

    def page_saved_filters(self, req, error: str = "", done: str = ""):
        me, hub = req["me"], self.hub
        rows = listing.saved(hub, me["id"])
        err = f'<div class="error" role="alert">{e(error)}</div>' if error else ""
        ok = f'<div class="ok" role="status">{e(done)}</div>' if done else ""
        items = []
        for s in rows:
            rt = hub.record_type(s["type"])
            readable = rt is not None and self._may_read(me, rt.id)
            href = self._list_href(s["type"], dict(urllib.parse.parse_qsl(s["query"])))
            name = f'<a href="{e(href)}">{e(s["name"])}</a>' if readable else e(s["name"])
            what = e(rt.plural if rt else s["type"]) + ("" if readable else " (you may not read these now)")
            items.append(
                f'<li class="card"><b>{name}</b> <span class="muted">{what}</span>'
                f'<form method="post" action="/me/filters/{e(s["id"])}/rename" class="inline">'
                f'<input name="name" value="{e(s["name"])}" maxlength="{listing.MAX_NAME}" aria-label="New name">'
                f'<button class="secondary">Rename</button></form>'
                f'<form method="post" action="/me/filters/{e(s["id"])}/delete" class="inline">'
                f'<button class="secondary">Delete</button></form></li>')
        body = (f'{ok}{err}<p>Up to {listing.MAX_SAVED} lists you filtered and sorted, kept for you only and shown in the '
                f'sidebar on the list each was saved on. You have {len(rows)}. To keep one, filter a list and save it from there.</p>'
                + (f'<ul class="plain">{"".join(items)}</ul>' if items else '<p class="muted">None saved yet.</p>'))
        return self.layout(req, "Saved filters", body, crumbs=[("/records", "Records"), (None, "Saved filters")])

    def post_filter_save(self, req):
        from .server import Rendered
        f = self.form(req)
        rtype = str(f.get("type") or "")
        query = dict(urllib.parse.parse_qsl(str(f.get("query") or "")))
        try:
            self.hub.save_filter(req["me"], f.get("name", ""), rtype, query)
        except (Invalid, Denied, NotFound) as exc:
            raise Rendered(422 if isinstance(exc, Invalid) else 403, self.page_saved_filters(req, error=str(exc))) from None
        raise self._redirect(self._list_href(rtype, query))

    def post_filter_change(self, req, fid, verb):
        from .server import Rendered
        f = self.form(req)
        try:
            if verb == "rename":
                self.hub.rename_filter(req["me"], fid, f.get("name", ""))
            else:
                self.hub.delete_filter(req["me"], fid)
        except (Invalid, NotFound) as exc:
            raise Rendered(422, self.page_saved_filters(req, error=str(exc))) from None
        return self.page_saved_filters(req, done="Renamed." if verb == "rename" else "Deleted.")

    def _seen(self, me, ref: str) -> dict | None:
        """The record ``ref`` as the member may see it (redacted), or None: there is none, or it is out of their
        reach under scopes (a page that names a record it reads says nothing of one that is)."""
        if me is not None and self.reach_of(me).keeps_from(ref):
            return None
        rec = self.hub.redact(me, self.hub.records.read(*ref.split("/", 1)))
        return rec if rec and self.hub.reachable([rec]) else None

    def _linked_records(self, me, rtype, rt, ref) -> list[dict]:
        """Every record of ``rtype`` that points at ``ref`` and that the member may read, newest first."""
        hub = self.hub
        t, _, rid = ref.partition("/")
        if not rid or not hub.record_type(t):
            raise Invalid("say which record, as Type/id")
        if not hub.may_read(me, t):
            raise NotFound(f"there is no record {ref}")
        try:
            hub.read_record(me, ref)  # out of their reach is refused as opening it is
        except NotFound:
            raise NotFound(f"there is no record {ref}") from None
        out: dict = {}
        kin = set(hub.family(rtype))
        for x in hub.linked(me, ref):
            xt, _, xid = x["ref"].partition("/")
            if xt not in kin or xid in out:
                continue
            r = self._seen(me, f"{xt}/{xid}")
            if r:
                out[xid] = r
                hub.note_view(me, x["ref"], how=f"linked to {ref}")
        return sorted(out.values(), key=lambda r: schema.record_date(rt, r), reverse=True)

    def page_record_new(self, req, rtype, kept: dict | None = None, error: Exception | None = None):
        """A record type's create form, on its own: the Create dialog shows it over the page (``data-modal``), and
        without the script it is a page. A refusal shows it again, saying why, with what was typed kept."""
        from ..chat import chat_of
        me, hub = req["me"], self.hub
        rt = hub.record_type(rtype)
        if not rt or rtype in hub.member_types():
            raise Invalid(f"there is no record type {rtype}")
        if not hub.may_write(me, rtype):
            raise Denied(f"{me['name']} may not add {rt.plural.lower()}")
        lc = rt.lifecycle
        q = req["query"]
        kinds = [t for t in hub.concrete([rtype]) if self._may_create(me, t)]
        if (rt.abstract or len(kinds) > 1) and kept is None and error is None and q.get("kind") != rtype:
            return self._kind_pick(req, rt, kinds)
        if (why := schema.made_only_by_workflow(rt)) and not rt.abstract:  # a page never makes one: say who does
            one = a_an(self._lower(rt.label))
            raise Denied(f"{one[0].upper()}{one[1:]} is made by a workflow, not by hand: {why}")
        under = q.get("parent", "") or (kept or {}).get("_parent", "")
        seed = {k: v for k, v in (kept or {}).items() if k not in ("_parent", "_owner", "_files", "_answer")} or None
        answer = str(q.get("answer") or (kept or {}).get("_answer") or "")
        if answer and kept is None and error is None:  # a chat answer the person keeps as one of these (nova/keep.py)
            from .. import keep
            if not rt.keep:
                raise Invalid(f"{rt.plural} are not made from a kept answer")
            seed = keep.seed(hub, chat_of(hub), me, answer, rt, seed)
        if rt.parent and under.split("/", 1)[0] in hub.concrete(rt.field(rt.parent)["target"]):
            seed = {"resourceType": rtype, **(seed or {}), **schema.put({}, rt.parent, {"reference": under})}
        for f in rt.fields:  # a link named in the address (New visit, from a patient's page): filled in
            got = q.get(f["name"]) or q.get(f["path"])
            if (f["type"] == "reference" and not f["path"].endswith(".*") and isinstance(got, str)
                    and got.split("/", 1)[0] in self.hub.concrete(f["target"]) and not (kept or {}).get(f["path"])):
                seed = schema.put({"resourceType": rtype, **(seed or {})}, f["path"], {"reference": got})
        if seed and rt.owner and rt.parent:  # a page made under a page starts owned by it (and the other way round)
            seed = hub.owner_follows_parent(rt, None, seed)
        err = f'<div class="flash error" role="alert">{self.refusal_html(error, doing="create")}</div>' if error else ""
        crumbs = [("/records", "Records"), (f"/records/{rtype}", rt.plural), (None, "Create")]
        skip, own, cancel, back = (), "", f"/records/{e(rtype)}", '<a class="btn subtle back" href="/start" data-modal>← Back</a>'
        if rt.part_of:  # a part is added to its owner: which one, first
            of = self._owner_field(rt)
            typed = q.get(of["name"]) or q.get(of["path"]) or (kept or {}).get("_owner") or ""
            owner, problem = None, None
            if typed:
                try:
                    owner = self._resolve_ref(of, typed)
                    self.hub.read_record(me, owner)
                except (Invalid, Denied, HubError) as exc:
                    owner, problem = None, exc
            if owner is None:
                return self._owner_pick(req, rt, of, problem)
            o = self.hub.records.read(*owner.split("/", 1))
            seed = schema.put({"resourceType": rtype, **(seed or {})}, of["path"], {"reference": owner})
            skip = (of["name"],)
            href = self.record_href(owner)
            own = (f'<input type="hidden" name="{e(of["path"])}" value="{e(owner)}">'
                   f'<p class="part-of">Part of <a href="{e(href)}">{e(self.hub.short_title(o))}</a></p>')
            cancel, back = e(href), ""
            crumbs = [(href, self.hub.short_title(o)), (f"{href}#part-{rtype}", rt.plural), (None, "Add")]
        seed = self._reversal_seed(me, rt, q, seed, kept)
        seed = self._seed_from_links(me, rt, seed, kept)
        seed = self._seed_defaults(me, rt, seed, kept, q)
        start = f' It starts as <b>{e(lc["initial"])}</b>.' if lc and lc.get("initial") else ""
        inputs = self._inputs(rt, seed, me, "create", skip=skip)
        files = self._new_files_html(rt, me, kept)
        enc = ' enctype="multipart/form-data"' if files else ""
        verb = "Add" if rt.part_of else "Create"
        kept_from_chat = f'<input type="hidden" name="_answer" value="{e(answer)}">' if answer else ""
        body = (f'<div data-modal-body>{err}<form method="post" action="/records/{e(rtype)}"{enc} class="card stack" '
                f'id="new">{own}{kept_from_chat}<p class="muted">{e(rt.summary)}{start}</p>'
                f'{self._req_note(inputs + files)}{inputs}{files}'
                f'<div class="filters"><button class="primary">{verb}</button>'
                f'<a class="btn secondary" href="{cancel}" data-modal-close>Cancel</a>{back}</div></form></div>')
        return self.layout(req, f"{verb} {a_an(self._lower(rt.label))}", body, crumbs=crumbs)

    def _reversal_seed(self, me, rt, q, seed: dict | None, kept: dict | None) -> dict | None:
        """"Reverse it": the new record's form holds what the record it reverses says (as the member may read it),
        to change as the pack's practice is (amounts the other way, say): the core copies, never negates. Not its
        state, number or what only a workflow writes; nor a unique key's fields that are not required, since a copy
        of the whole key would be refused as the record it reverses (a key for a record from elsewhere, say)."""
        rv = rt.reverses
        got = q.get(rv["field"]) if rv else None
        if not rv or kept or not isinstance(got, str) or not got.startswith(rt.id + "/"):
            return seed
        try:
            src = self.hub.read_record(me, got)
        except (Invalid, Denied, HubError):
            return seed
        copy = {k: v for k, v in src.items() if k not in ("id", "meta")}
        for f in rt.fields:
            if schema.written_by(rt, f) != "anyone" or (rt.lifecycle and f["path"] == rt.lifecycle["path"]) \
                    or f["type"] == "attachment":
                copy = schema.put(copy, f["path"], None)
        for key in rt.unique:
            fs = [rt.field(n) for n in key]
            if all(f and schema.first(copy, f["path"]) not in (None, "") for f in fs):
                for f in fs:
                    if not f.get("required"):
                        copy = schema.put(copy, f["path"], None)
        return {**{k: v for k, v in copy.items() if v is not None}, **(seed or {}), "resourceType": rt.id}

    def _seed_defaults(self, me, rt, seed: dict | None, kept: dict | None, q: dict) -> dict | None:
        """What a field says its new record's form starts with (``default``): "today", the practice's today, in a date
        field; "me", whoever is making the record when a person, in a member field; true or false in a yes-or-no field. Not on a form shown again after a
        refusal (what was typed, or left empty, stays), not over a value the address or a link already gave, and not
        for a field the member may not write."""
        if kept is not None:
            return seed
        for f in rt.fields:
            want = f.get("form_default")
            path = f["path"]
            if (want is None or not SIMPLE.fullmatch(path) or schema.first(seed or {}, path) not in (None, "")
                    or q.get(f["name"]) or not visibility.may_field(self.hub, me, f, write=True)):
                continue
            if want == "today":
                val = self.hub.engine.now().date().isoformat()
                if f["type"] == "datetime":
                    val = self.hub.engine.now().isoformat(timespec="minutes")
            elif want == "me" and me.get("kind") == "person":
                val = me["id"]
            elif isinstance(want, bool) and f["type"] == "boolean":
                val = want
            else:
                continue
            seed = schema.put({"resourceType": rt.id, **(seed or {})}, path, val)
        return seed

    def _seed_from_links(self, me, rt, seed: dict | None, kept: dict | None) -> dict | None:
        """What a new record's links already say, filled in: a link left empty (the note's patient) takes what a record
        it already links to (its visit) holds in the field of the same name, when that is a record the field takes.
        Only what the member may read; nothing typed is replaced."""
        # its author (a link with rel = "author" to the practice's members): whoever is writing it, when a person
        members = self.hub.member_types()
        for f in rt.fields:
            if (f["type"] != "reference" or f.get("rel") != "author" or me.get("kind") != "person"
                    or (kept or {}).get(f["path"])):
                continue
            kinds = [t for t in self.hub.concrete(f["target"]) if t in members]
            path = f["path"].removesuffix(".*")
            if not kinds or (seed and schema.first(seed, path)) or not SIMPLE.fullmatch(path):
                continue
            mine = {"reference": f"{kinds[0]}/{me['id']}"}
            seed = schema.put({"resourceType": rt.id, **(seed or {})}, path,
                              [mine] if f["path"].endswith(".*") else mine)
        if not seed:
            return seed
        refs = [f for f in rt.fields if f["type"] == "reference" and not f["path"].endswith(".*")]
        linked = [schema.ref_of(schema.first(seed, f["path"])) or "" for f in refs]  # held plainly or as {reference}
        for f in refs:
            if schema.first(seed, f["path"]) or (kept or {}).get(f["path"]):
                continue
            for ref in linked:
                if "/" not in ref:
                    continue
                try:
                    other = self.hub.read_record(me, ref)
                except HubError:
                    continue
                got = schema.ref_of(schema.first(other, f["path"]))
                if isinstance(got, str) and got.split("/", 1)[0] in self.hub.concrete(f["target"]):
                    seed = schema.put(seed, f["path"], {"reference": got})
                    break
        return seed

    def _kind_pick(self, req, rt, kinds: list[str]) -> str:
        """Creating a record of a type with kinds under it: which kind first, each opening its own form in the same
        dialog (what the address named, a parent or a link, goes with it). An abstract type's records are each one
        of its kinds."""
        hub, q = self.hub, req["query"]

        def li(t):
            k = hub.record_type(t)
            qs = urllib.parse.urlencode({**{a: b for a, b in q.items() if isinstance(b, str)}, "kind": t})
            return (f'<li><a href="/records/{e(t)}/new?{e(qs)}" data-modal><b>{e(k.label)}</b>'
                    f'<span class="muted">{e(k.summary)}</span></a></li>')
        verb = "Add" if rt.part_of else "Create"
        body = (f'<div data-modal-body><p class="muted">Which kind of {e(self._lower(rt.label))}?</p>'
                + (f'<ul class="pick" id="kinds">{"".join(li(t) for t in kinds)}</ul>' if kinds else
                   f"<p class='muted'>There is no kind of {e(self._lower(rt.label))} you may add.</p>")
                + f'<div class="filters"><a class="btn secondary" href="/records/{e(rt.id)}" data-modal-close>Cancel'
                  f'</a></div></div>')
        return self.layout(req, f"{verb} {a_an(self._lower(rt.label))}", body,
                           crumbs=[("/records", "Records"), (f"/records/{rt.id}", rt.plural), (None, verb)])

    def _owner_pick(self, req, rt, of, problem=None) -> str:
        """Adding a part with no owner named: which one, found as a reference picker finds it, then the form."""
        me, ol = req["me"], self._owner_label(rt)
        ctl = self._input({**of, "label": f"Which {ol}?", "help": "", "required": True}, None, me)
        err = f'<div class="flash error" role="alert"><p>{e(str(problem))}</p></div>' if problem else ""
        body = (f'<div data-modal-body>{err}<form method="get" action="/records/{e(rt.id)}/new" class="card stack" '
                f'id="owner-pick"><p class="muted">Each {e(self._lower(rt.label))} is part of {e(a_an(ol))}. '
                f'Choose the {e(ol)} first; the form opens next.</p>{ctl}<div class="filters">'
                f'<button class="primary">Next</button><a class="btn secondary" href="/records/{e(rt.id)}" '
                f'data-modal-close>Cancel</a><a class="btn subtle back" href="/start" data-modal>← Back</a></div>'
                f'</form></div>')
        return self.layout(req, f"Add {a_an(self._lower(rt.label))}", body,
                           crumbs=[("/records", "Records"), (f"/records/{rt.id}", rt.plural), (None, "Add")])

    def _create_pick(self, me) -> str:
        """What the member may add, the practice's shortcuts first; each opens its create screen in the dialog."""
        hub = self.hub
        short = self.shortcuts(me)
        rest = [(t, rt) for t, rt in sorted(hub.record_types().items(), key=lambda kv: (kv[1].order, kv[0]))
                if t not in short and t not in hub.member_types() and not rt.abstract and not self.is_subject_type(t)
                and not rt.part_of and self._may_create(me, t)]

        def li(t, rt):
            return (f'<li><a href="/records/{e(t)}/new" data-modal><b>{e(rt.label)}</b>'
                    f'<span class="muted">{e(rt.summary)}</span></a></li>')
        read = {t: hub.record_type(t) for t in short}  # each read once
        short = [t for t in short if read[t] is not None and self._may_create(me, t) and not read[t].part_of]
        return ((f'<ul class="pick">{"".join(li(t, read[t]) for t in short)}</ul>' if short else "")
                + (f'<details{" open" if not short else ""}><summary>Everything else</summary><ul class="pick">'
                   f'{"".join(li(t, rt) for t, rt in rest)}</ul></details>' if rest else ""))

    def page_create(self, req):
        """Create: the same choice as Start work (a record type, then its create screen in the same dialog)."""
        return self.page_start(req)

    def _may_write(self, me, rtype) -> bool:
        try:
            return bool(self.hub.may_write(me, rtype))
        except (Denied, Invalid):
            return False

    def _may_create(self, me, rtype) -> bool:
        """Whether a page offers this member New (Create, Add) for the type: ``Hub.may_create``."""
        try:
            return bool(self.hub.may_create(me, rtype))
        except (Denied, Invalid):
            return False

    def shortcuts(self, me) -> list[str]:
        """The record types the practice works in most, as the pack and the modules installed name them
        (``shortcuts`` in pack.toml or module.toml): the Practice section's links. Only those the member may read."""
        out = []
        for t in self._shortcut_entries():
            rt = None if t.startswith("start:") else self.hub.record_type(t)  # read once: it may change between reads
            if rt is not None and not rt.part_of and self._may_read(me, t):
                out.append(t)
        return out

    def quick_starts(self, me) -> list:
        """Workflows the pack or a module puts on the top bar (``shortcuts = ["start:<workflow>"]``), that this
        member may start: each a button that opens its start form."""
        out = []
        for t in self._shortcut_entries():
            if t.startswith("start:"):
                try:
                    wf = self.hub.workflow(t[6:])[0]
                except HubError:
                    continue
                if self.hub.can(me, "starter", f"workflow:{wf.id}"):
                    out.append(wf)
        return out

    def _shortcut_entries(self) -> list[str]:
        out: list[str] = []
        local = (self.hub.db.get_setting("practice_local", {}) or {}).get("shortcuts")
        for p in (self.hub.pack.all_parts() if self.hub.pack else []):
            # the practice's own shortcuts as its policy owners last set them, else as its pack says; modules add theirs
            own = local if (local is not None and p is self.hub.pack) else p.practice.get("shortcuts", [])
            for t in own or []:
                if isinstance(t, str) and t not in out:
                    out.append(t)
        return out

    def _typed(self, rt, form: dict, *, op: str | None = None, before: dict | None = None,
               only: list[str] | None = None) -> dict:
        """What a refused form had typed, in the record's shape (names, phones, addresses, lists), to fill the form
        again: each field read as the save reads it, those that do not read as their type left out."""
        got = self._from_form(rt, form, partial=True, before=before, op=op, only=only, lenient=True)
        return {**(before or {"resourceType": rt.id}), **got}

    def post_record_create(self, req, rtype):
        from .. import keep
        from ..chat import chat_of
        me = req["me"]
        rt = self.hub.record_type(rtype)
        if not rt:
            raise Invalid(f"there is no record type {rtype}")
        sent = (req.get("headers") or {}).get("content-type", "").lower().startswith("multipart/form-data")
        f = multipart(req) if sent else self.form(req)
        of = self._owner_field(rt)
        try:
            data = self._from_form(rt, f, partial=False, op="create")
            if of and of["path"] not in data and f.get(of["path"]):  # the owner, set before the form (not on its screen)
                data[of["path"]] = self._coerce(of, f[of["path"]])
            for fld in self._new_files(rt, me):  # each file kept first, then named in the record at its field
                key = fld["path"].removesuffix(".*")
                got = f.get(key)
                if isinstance(got, tuple) and got[2]:
                    att = self.hub.add_file(me, rtype, got[2], got[0], got[1])
                    data[key] = [att] if fld["path"].endswith(".*") else att
            answer = f.get("_answer") if isinstance(f.get("_answer"), str) else ""

            def made():  # the record and the note that it was made from a kept answer: both or neither
                rec = self.hub.create_record(me, rtype, data)
                if answer:
                    keep.kept(self.hub, chat_of(self.hub), me, answer, f"{rtype}/{rec['id']}", rtype)
                return rec
            rec = self.hub.db.atomic(made)
        except Invalid as exc:
            from .server import Rendered
            kept = self._typed(rt, f, op="create")
            if isinstance(f.get("_answer"), str) and f["_answer"]:
                kept["_answer"] = f["_answer"]
            if isinstance(f.get("_parent"), str) and f["_parent"]:
                kept["_parent"] = f["_parent"]
            if of and isinstance(f.get(of["path"]), str):
                kept["_owner"] = f[of["path"]]
            if any(isinstance(v, tuple) and v[2] for v in f.values()):
                kept["_files"] = True
            raise Rendered(409 if isinstance(exc, Conflict) else 422,
                           self.page_record_new({**req, "query": {}}, rtype, kept=kept, error=exc)) from None
        owner = self.hub.owner_of(rec)
        if owner:  # added to its owner: back to the owner, at the section it was added to
            raise self._redirect(f"{self.record_href(owner)}#part-{rtype}")
        raise self._redirect(f"/records/{rtype}/{rec['id']}")

    UNDOING = ("cancelled", "obsolete", "discontinued", "entered-in-error", "withdrawn", "revoked", "retired",
               "voided", "stopped")
    SETTLED = ("released", "published", "stocked", "posted", "approved", "active", "final", "completed", "finished",
               "closed", "done", "effective", "resolved", "signed", "available")
    UNDONE = ("obsolete", "cancelled", "rejected", "entered-in-error", "discontinued", "withdrawn", "revoked", "voided",
              "retired", "stopped", "failed", "scrapped")
    UNDERWAY = ("in-progress", "investigating", "verification", "reviewing", "pending", "draft-review", "inspection")
    HELD = ("quarantined", "on-hold", "held", "blocked", "suspended", "expired", "overdue")  # wants someone's eye

    def _undoing(self, t) -> bool:
        """A move that undoes or ends a record (cancel, make obsolete, discontinue, entered in error)."""
        words = t["label"].lower()
        return t["to"] in self.UNDOING or words.startswith(("cancel", "discontinue", "make obsolete", "withdraw",
                                                            "revoke", "retire", "void", "mark entered in error"))

    # a tone the type's lifecycle declares for a state, as the page draws it
    TONE_CLASS = {"waiting": "default", "active": "inprogress", "attention": "moved", "done": "success",
                  "ended": "removed"}

    def _state_tone(self, st, rt=None) -> str:
        """How a state reads at a glance: the tone its type's lifecycle declares for it (``tones``); a type that
        declares none for it falls back to common, generic state words, and a state it does not know is grey."""
        declared = ((getattr(rt, "lifecycle", None) or {}).get("tones") or {}).get(str(st))
        if declared:
            return self.TONE_CLASS[declared]
        s = str(st).lower()
        return ("success" if s in self.SETTLED else
                "removed" if s in self.UNDONE else
                "moved" if s in self.HELD else
                "inprogress" if "review" in s or s in self.UNDERWAY else
                "default")

    def _flag_field(self, rt) -> dict | None:
        """A type with no lifecycle whose ``flag`` is one choice (a lot's status): the field that says its state."""
        if rt is None or rt.lifecycle or not rt.flag:
            return None
        f = next((f for f in rt.fields if f["path"] == rt.flag), None)
        return f if f and f["type"] == "choice" and not f.get("list") else None

    def _flag_loz(self, rt, rec) -> str:
        """That choice as a lozenge beside the record's title, as a lifecycle's state is shown: in the choice's words
        and its tone (a held lot reads Quarantined, in the attention tone)."""
        f = self._flag_field(rt)
        v = schema.first(rec, f["path"]) if f and rec else None
        if v in (None, ""):
            return ""
        return f'<span class="loz {self._choice_tone(f, v, rt)}">{e(self._choice_label(f, v))}</span>'

    def _choice_tone(self, f, v, rt=None) -> str:
        """How a choice reads at a glance: the tone its field gives it (``tones``: a test passed is done, one failed
        wants someone's eye), else as a state of that word reads (a lot available is done; a word the hub does not
        know is quiet, never an alarm)."""
        declared = ((f or {}).get("tones") or {}).get(str(v))
        return self.TONE_CLASS[declared] if declared else self._state_tone(v, rt)

    def _state_loz(self, st, rt=None) -> str:
        """A status lozenge, in words (the lifecycle's label for it), in its state's tone."""
        if st is None:
            return ""
        tone = self._state_tone(st, rt)
        words = rt.state_label(st) if rt is not None else schema.state_words(st)
        return f'<span class="loz {tone}">{e(words)}</span>'

    @staticmethod
    def _group_words(rt, w, k) -> str:
        """A board column grouped by something other than a lifecycle, in words: a choice by its label where its field
        gives one, a code (in-progress) as words, and anything written (a title, AB-12 Roof repair; a name) just
        as it is."""
        f = next((x for x in (rt.fields if rt is not None else []) if w["group_by"] in (x["path"], x["name"])), None)
        if f is not None and f["type"] == "choice" and str(k) in (f.get("labels") or {}):
            return schema.choice_words(f, k)
        return schema.state_words(k) if re.fullmatch(r"[a-z0-9][a-z0-9_-]*", str(k)) else str(k)

    @staticmethod
    def _state_words(rt, st) -> str:
        """A lifecycle state in words, as a column or a Move to… choice says it: the lifecycle's label for it where
        the type gives one, else its code with dashes and underscores as spaces, capitalised (in-progress: In progress)."""
        if st is None:
            return ""
        if rt is not None and hasattr(rt, "state_label"):
            return rt.state_label(st)
        return schema.state_words(st)

    # ------------------------------------------------------------------------------------------ parts and links
    def _status_of(self, rt, r) -> str:
        """A record's state in a list: its lifecycle state, else active or inactive when its type says which."""
        if rt.lifecycle:
            return self._state_loz(schema.first(r, rt.lifecycle["path"]), rt)
        if rt.active:
            return self._state_loz("active" if schema.is_active(rt, r) else "inactive")
        return ""

    def _flag_of(self, rt, r) -> str:
        """A record's flag in a list (its type's ``flag`` path), in its words. A choice its field gives a tone reads in
        it, as beside the record's title; a result's words read as a result's (critical, high: the alarm; normal,
        low: quiet); any other choice reads as its record's page reads it (a lot available is done, a word the hub
        does not know is quiet), so a good value is never drawn as an alarm; anything else written there is something
        to look at. Not one whose path is the lifecycle's: the Status column says it already."""
        if not rt.flag or (rt.lifecycle and rt.flag == rt.lifecycle["path"]):
            return ""
        v = schema.first(r, rt.flag)
        if isinstance(v, dict):
            v = v.get("text") or (v.get("coding") or [{}])[0].get("display")
        if v in (None, ""):
            return ""
        f = rt.field(rt.flag)
        choice = f is not None and f["type"] == "choice"
        words = self._choice_label(f, v) if choice else str(v)
        if not (choice and str(v) in (f.get("tones") or {})):
            tone = schema.flag_tone(rt, v, None if choice else "abnormal")
            if tone:
                return f'<span class="flag flag-{tone}">{e(words)}</span>'
        return f'<span class="loz {self._choice_tone(f, v)}">{e(words)}</span>'

    def _day(self, v) -> str:
        """A record's date in a row: a day as it is; a time as the practice reads it (one the hub kept as an
        instant, in its zone)."""
        v = str(v or "")
        return clock.shown(v, self.hub.engine.zone()) if re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d.*", v) else v[:10]

    def _owner_field(self, rt) -> dict | None:
        return rt.field(rt.part_of["field"]) if rt.part_of else None

    def _owner_label(self, rt) -> str:
        """What owns a part, in words: "patient", "visit", "patient or group"."""
        names = []
        for t in self.hub.concrete(rt.part_of["target"]):
            ot = self.hub.record_type(t)
            names.append(self._lower(ot.label if ot else t))
        return " or ".join(names)

    def _part_rows(self, rt, recs, *, peek: bool = True) -> str:
        """Records in a compact table: title (it opens it; a peek reads it here), date, status, flag."""
        lower = self._lower(rt.label)
        def row(r):
            ref = f"{rt.id}/{r['id']}"
            if (visibility.withheld(r) or {}).get("whole"):  # a stub: what it is, never what it says
                return (f'<tr class="withheld"><td class="t"><a href="{e(self.record_href(ref))}">{e(self.hub.title(r))}'
                        f'</a></td><td class="muted nowrap"></td><td colspan=2><span class="loz moved">Withheld'
                        f'</span></td></tr>')
            look = (f'<details class="peek"><summary><span class="visually-hidden">Read this {e(lower)} here'
                    f'</span></summary>{self.record_words_html(r)}</details>' if peek else "")
            name = self.hub.title(r, seen=True)
            return (f'<tr><td class="t">{self.key_tag_of(r, name, seen=True)}<a href="{e(self.record_href(ref))}">{keep_dates(name)}</a>{look}</td>'
                    f'<td class="muted nowrap">{e(self._day(schema.record_date(rt, r)) if rt.date else "")}</td>'
                    f'<td>{self._status_of(rt, r)}</td><td>{self._flag_of(rt, r)}</td></tr>')
        return ('<div class="tablewrap"><table class="parts"><tr><th>' + e(rt.label) + '</th><th>Date</th>'
                '<th>Status</th><th><span class="visually-hidden">Flag</span></th></tr>'
                + "".join(row(r) for r in recs) + "</table></div>")

    def back_sections(self, me, ref: str) -> tuple[str, set[str]]:
        """The records that name this one in a reference field that says how the link reads from here (its ``back``:
        "Planned from here"), one section for each such heading. Each record with its key, its title and its state,
        and, where records sit under it in its tree, how many of them are done (a state that reads as done; one that
        reads as ended, closed without being done, is not counted at all). A record whose tree parent is listed too
        is counted under it, not listed again. Only what the member may read and reach (``Hub.linked``). Returns the
        html and every record shown or counted there."""
        hub, groups = self.hub, {}
        for x in hub.linked(me, ref):
            t = x["ref"].split("/", 1)[0]
            link = hub.record_type(t).link(x["rel"]) if hub.record_type(t) else None
            if link and link.get("back") and x["ref"] != ref:
                refs = groups.setdefault(link["back"], [])
                if x["ref"] not in refs:
                    refs.append(x["ref"])
        out, listed = [], set()
        for n, (words, refs) in enumerate(groups.items()):
            rows, seen = [], {r: rec for r in refs for rec in [self._seen(me, r)] if rec}
            listed |= set(seen)
            for r, rec in seen.items():
                rt = hub.record_type(r.split("/", 1)[0])
                up = schema.ref_of(schema.first(rec, rt.field(rt.parent)["path"])) if rt.parent else None
                if up in seen:
                    continue  # counted under the record it sits under
                st = schema.first(rec, rt.lifecycle["path"]) if rt.lifecycle else None
                kids = [(k, hub.record_type(k["resourceType"])) for k in hub.children(me, r)]
                tones = [self._state_tone(schema.first(k, krt.lifecycle["path"]), krt) for k, krt in kids
                         if krt is not None and krt.lifecycle]
                counted = [x for x in tones if x != "removed"]
                done = sum(x == "success" for x in counted)
                progress = (f' <span class="back-progress"><progress max="{len(counted)}" value="{done}" '
                            f'aria-hidden="true"></progress> {done} of {len(counted)} done</span>' if counted else "")
                rows.append(f'<li>{self._family_link(r, rec)} {self._state_loz(st, rt) if st else ""}{progress}</li>')
            if rows:
                out.append(f'<section class="children back-links" aria-labelledby="back-{n}-h"><h2 id="back-{n}-h">'
                           f'{e(words)} <span class="count">{len(rows)}</span></h2><ul class="plain">'
                           + "".join(rows) + "</ul></section>")
        return "".join(out), listed

    def owner_sections(self, me, ref: str) -> tuple[str, list[tuple[str, str, int]], int]:
        """A record's parts, one section per part type (by ``order``): heading and count, newest first, and an Add
        button that opens the create dialog with the owner set. Then the records that link to it, grouped by type,
        each with its own New. Returns (html, rail entries (anchor, words, count), records hidden from this member)."""
        hub = self.hub
        rtype = ref.split("/", 1)[0]
        q = urllib.parse.quote(ref)
        parts, hidden = hub.parts(me, ref)
        out, rail = [], []
        for t, recs in parts.items():
            rt = hub.record_type(t)
            recs = sorted(recs, key=lambda r: schema.record_date(rt, r), reverse=True)  # by when, latest first
            f = self._owner_field(rt)
            add = (f'<a class="btn secondary" href="/records/{e(t)}/new?{e(f["name"])}={e(q)}" data-modal>'
                   f'Add {e(self._lower(rt.label))}</a>' if self._may_create(me, t) else "")
            none = "" if recs else f'<span class="muted none">None recorded</span>'
            out.append(f'<section class="chart-section{"" if recs else " empty-part"}" id="part-{e(t)}" '
                       f'aria-labelledby="part-{e(t)}-h"><header>'
                       f'<h2 id="part-{e(t)}-h">{e(rt.plural)} <span class="count-badge">{len(recs)}</span></h2>'
                       f'{none}{add}</header>{self._part_rows(rt, recs[:50]) if recs else ""}'
                       # a patient's lab results run to hundreds: the 50 most recent, and every one on a list of its own
                       + (f'<p class="muted body">The 50 most recent of {len(recs)}. <a href="/records/{e(t)}?linked='
                          f'{e(urllib.parse.quote(ref, safe=""))}">Show all {len(recs)}</a></p>' if len(recs) > 50 else "")
                       + '</section>')
            rail.append((f"part-{t}", rt.plural, len(recs)))
        groups: dict[str, dict] = {}
        tree = hub.tree_types(rtype)  # the types of its tree: their parent links are its tree's, shown above and below
        tree_rel = lambda r: r.field(r.parent)["rel"] or r.parent
        for x in hub.linked(me, ref):
            t, _, rid = x["ref"].partition("/")
            rt = hub.record_type(t)
            if (not rt or rt.part_of or t in hub.member_types() or rt.abstract
                    or (t == rtype and rt.parent and len(tree) == 1)  # a tree of one type: all its links are its tree's
                    or (rt.parent and t in tree and x["rel"] == tree_rel(rt))
                    or (rt.link(x["rel"]) or {}).get("back")):
                continue  # parts are under their own owner; a tree's children are under it already; a link that
                # reads back from here is in its own section (``back_sections``)
            g = groups.setdefault(t, {"rels": set(), "recs": {}})
            g["rels"].add(x["rel"])
            if rid not in g["recs"]:
                r = self._seen(me, f"{t}/{rid}")
                if r:
                    g["recs"][rid] = r
                    if not (visibility.withheld(r) or {}).get("whole"):
                        hub.note_view(me, x["ref"], how=f"linked to {ref}")
        links, own = [], []
        subject = self.is_subject_type(rtype)
        for t in sorted(groups, key=lambda t: (hub.record_type(t).order, t)):
            rt, g = hub.record_type(t), groups[t]
            # on a subject's chart, what is about them (their results, their prescriptions: linked by the field that
            # names them as its subject) is a section of the chart, like a part; anything else is "Linked here"
            about = subject and any(f["type"] == "reference" and not f["path"].endswith(".*")
                                    and f.get("rel") in g["rels"] and rtype in hub.concrete(f["target"])
                                    for f in rt.fields)
            recs = sorted(g["recs"].values(), key=lambda r: schema.record_date(rt, r), reverse=True)
            # the field a new one names this record in: a single reference, of a rel seen, that may point here
            # (not a list, nor what only a workflow fills in: a list of records a workflow wrote is no field to start one by)
            via = [f for f in rt.fields if f["type"] == "reference" and f["rel"] in g["rels"]
                   and rtype in hub.concrete(f["target"])]
            fld = next((f for f in via if not f["path"].endswith(".*") and not f.get("list")
                        and schema.written_by(rt, f) == "anyone"), None)
            how = (f' <span class="muted via">{e(self._lower(via[0]["label"]))}</span>'
                   if len(via) == 1 and not about else "")  # why it is linked, in the field's own words
            new = (f'<a class="btn subtle" href="/records/{e(t)}/new?{e(fld["name"])}={e(q)}" data-modal>'
                   f'New {e(self._lower(rt.label))}</a>' if fld and self._may_create(me, t) else "")
            hn = "h2" if about else "h3"
            (own if about else links).append(
                         f'<section class="chart-section" id="link-{e(t)}" aria-labelledby="link-{e(t)}-h"><header>'
                         f'<{hn} id="link-{e(t)}-h">{e(rt.plural)} <span class="count-badge">{len(recs)}</span>{how}</{hn}>'
                         f'{new}</header>{self._part_rows(rt, recs[:50])}'
                         + (f'<p class="muted body">The 50 most recent of {len(recs)}. <a href="/records/{e(t)}?linked='
                            f'{e(urllib.parse.quote(ref, safe=""))}">Show all {len(recs)}</a></p>' if len(recs) > 50 else "")
                         + '</section>')
            rail.append((f"link-{t}", rt.plural, len(recs), about))  # about them: listed with the chart's own
        out += own
        if links:
            out.append('<h2 class="links-head" id="links">Linked here</h2>' + "".join(links))
        hidden += sum(1 for x in hub.db.links.find({"to_ref": ref}, fields=["from_ref"])
                      if hub.record_type(x["from_ref"].split("/")[0])
                      and not self._may_read(me, x["from_ref"].split("/")[0]))
        return "".join(out), rail, hidden

    def owner_rail(self, title: str, rail: list[tuple[str, str, int]], extra: list | tuple = (), label: str = "record") -> str:
        """The owner page's second column: its part sections, then its link groups, with counts (anchors)."""
        if not rail:
            return ""
        a = lambda anchor, words, n: (f'<li><a href="#{e(anchor)}">{e(words)}'
                                      + (f'<span class="count">{n}</span>' if n is not None else "") + '</a></li>')
        mine = lambda x: x[0].startswith("part-") or (len(x) > 3 and x[3])
        own = [x for x in rail if mine(x)]
        linked = [x for x in rail if x[0].startswith("link-") and not mine(x)]
        return (f'<nav class="subnav owner-rail" aria-label="Sections of {e(title)}">'
                + (f'<div class="sec">On this {e(self._lower(label))}</div><ul>{"".join(a(*x[:3]) for x in own)}</ul>' if own else "")
                + (f'<div class="sec">Linked here</div><ul>{"".join(a(*x[:3]) for x in linked)}</ul>' if linked else "")
                + (f'<div class="sec">Work</div><ul>{"".join(a(*x) for x in extra)}</ul>' if extra else "")
                + "</nav>")

    def part_rail(self, me, oref: str, rtype: str, rail: list, label: str) -> str:
        """A part's second column: its owner's sections (the patient's chart: Allergies, Visits, Lab results...), each a
        link back to it, with this part's own kind marked; then this part's own sections, if it has some."""
        hub = self.hub
        if not self._may_read(me, oref.split("/", 1)[0]):
            return ""
        owner = self._seen(me, oref)
        if not owner:
            return ""
        href = self.record_href(oref)
        parts, _ = hub.parts(me, oref)
        otitle = hub.short_title(owner)
        a = lambda link, words, n, on=False: (f'<li><a href="{e(link)}"' + (' aria-current="page"' if on else "")
                                              + f'>{e(words)}<span class="count">{n}</span></a></li>')
        mine = [x for x in rail if x[0].startswith("part-") or (len(x) > 3 and x[3])]
        return (f'<nav class="subnav owner-rail" aria-label="Sections of {e(otitle)}">'
                f'<div class="sec">{e(otitle)}</div><ul>'
                + "".join(a(f"{href}#part-{t}", hub.record_type(t).plural, len(recs), t == rtype)
                          for t, recs in parts.items()) + "</ul>"
                + (f'<div class="sec">On this {e(self._lower(label))}</div><ul>'
                   + "".join(a(f"#{x[0]}", x[1], x[2]) for x in mine) + "</ul>" if mine else "")
                + "</nav>")

    def alerts(self, me, ref: str) -> str:
        """Active records of ``alert`` types that are parts of (or link to) this record: one banner."""
        hub = self.hub
        rtype = ref.split("/", 1)[0]
        found = []
        for rt in hub.part_types(rtype):
            if not rt.alert or not self._may_read(me, rt.id):
                continue
            f = self._owner_field(rt)
            for x in hub.db.links.find({"to_ref": ref, "rel": f["rel"], "from_ref": {"$regex": f"^{re.escape(rt.id)}/"}}):
                r = self._seen(me, x["from_ref"])
                if r and schema.is_active(rt, r):
                    found.append((rt, r))
        if not found:
            return ""
        by: dict = {}
        for rt, r in found:
            by.setdefault(rt.id, (rt, []))[1].append(r)
        return '<div class="alert-banner" role="note">' + "; ".join(
            f'{e(rt.plural)}: ' + ", ".join(f'<a href="{e(self.record_href(f"{rt.id}/{r["id"]}"))}">{e(self.hub.title(r))}</a>'
                                           for r in recs) for rt, recs in by.values()) + "</div>"

    @staticmethod
    def left_waiting_states(rt) -> set:
        """States a record is left in when the work on it stopped short (its lifecycle's ``abandoned`` targets) and
        that only a signature moves on (a result the patient was not told of): nobody's work holds it, so it is urgent."""
        lc = rt.lifecycle or {}
        left = set((lc.get("abandoned") or {}).values())
        signed = {st for s in (rt.signatures or []) for st in (s.get("states") or [])}
        return left & signed

    def urgent_records(self, me, ref: str) -> list[tuple]:
        """Records linking to this one (its parts, its results) in a state that stopped work left waiting on a
        signature: (type, record, state words) for each one this member may read."""
        hub = self.hub
        out, seen = [], set()
        for rt in hub.record_types().values():
            lc = rt.lifecycle or {}
            states = self.left_waiting_states(rt)
            if rt.abstract or not states or not lc.get("field") or not self._may_read(me, rt.id):
                continue
            for x in hub.db.links.find({"to_ref": ref, "from_ref": {"$regex": f"^{re.escape(rt.id)}/"}}):
                if x["from_ref"] in seen:
                    continue
                seen.add(x["from_ref"])
                r = self._seen(me, x["from_ref"])
                if r and r.get(lc["field"]) in states:
                    out.append((rt, r, rt.state_label(r.get(lc["field"]))))
        return out

    def subject_banner(self, me, ref: str, *, heading: bool = False) -> str:
        """The subject's banner: their name (a link to their page), headline facts, and alerts."""
        hub = self.hub
        p = self._seen(me, ref)
        if not p:
            return ""
        facts = "".join(f'<div><dt>{e(self.fact_label(k))}</dt><dd>{self._fact_html(v)}</dd></div>'
                        for k, v in hub.facts(p).items() if v not in (None, ""))
        name = (f'<h1 class="name">{e(hub.short_title(p))}</h1>' if heading else
                f'<p class="name"><a href="{e(self.record_href(ref))}">{e(hub.short_title(p))}</a></p>')
        return (f'<div class="subject-banner">{name}<dl class="facts">{facts}</dl></div>' + self.alerts(me, ref)
                + self.withheld_banner(me, ref))

    def record_banner(self, me, rec: dict) -> str:
        """An owner that is not a subject (a visit), as the banner over its parts: its name (a link), status and
        date, and the subject it links to, with that subject's alerts."""
        hub = self.hub
        rt = hub.record_type(rec["resourceType"])
        ref = f"{rt.id}/{rec['id']}"
        facts = [(rt.label, self._status_of(rt, rec))]
        when = schema.record_date(rt, rec) if rt.date else ""
        if when:
            facts.append(("Date", e(self._day(when))))
        subs = self._subjects_of(rt, rec)
        facts += [(lbl, f'<a href="{e(self.record_href(s))}">{e(hub.short_title(self._seen(me, s) or {}) or s)}</a>')
                  for lbl, s in subs]
        dl = "".join(f'<div><dt>{e(k)}</dt><dd>{v}</dd></div>' for k, v in facts if v)
        return (f'<div class="subject-banner"><p class="name"><a href="{e(self.record_href(ref))}">'
                f'{e(hub.short_title(rec))}</a></p><dl class="facts">{dl}</dl></div>'
                + "".join(self.alerts(me, s) for _, s in subs[:1]))

    def _subjects_of(self, rt, rec) -> list[tuple[str, str]]:
        """The subjects a record links to by its own single reference fields: (field label, ref). The one it is
        about (``rel = "subject"``) comes first."""
        out = []
        for f in sorted(rt.fields, key=lambda f: f.get("rel") != "subject"):
            if (f["type"] != "reference" or f["path"].endswith(".*")
                    or not any(self.is_subject_type(t) for t in self.hub.concrete(f["target"]))):
                continue
            r = schema.ref_of(schema.first(rec, f["path"]))
            if r and self.is_subject_type(r.split("/", 1)[0]) and r not in [x for _, x in out]:
                out.append((f["label"], r))
        return out

    def owner_crumbs(self, me, rt, rec) -> list | None:
        """A part's breadcrumb: its owner (and the owner's own owner, for a part of a part), then the section."""
        owner = self.hub.owner_of(rec)
        if not owner or not self._may_read(me, owner.split("/", 1)[0]):
            return None
        o = self._seen(me, owner)
        if not o:
            return None
        ort = self.hub.record_type(owner.split("/", 1)[0])
        up = (self.owner_crumbs(me, ort, o) or []) if ort and ort.part_of else []
        up = up[:-1] if up else []
        href = self.record_href(owner)
        return [*up, (href, self.hub.labelled(o, short=True)), (f"{href}#part-{rt.id}", rt.plural), (None, self.hub.short_title(rec))]

    def owner_banner(self, me, owner: str) -> str:
        t = owner.split("/", 1)[0]
        if self.is_subject_type(t):
            return self.subject_banner(me, owner)
        o = self._seen(me, owner)
        return self.record_banner(me, o) if o and self._may_read(me, t) else ""

    # ------------------------------------------------------------------------------------------ restrictions
    def withheld_banner(self, me, subject: str) -> str:
        """Above every page of a file a restriction limits: that something is withheld at the subject's request
        (and the emergency form, for a role that may override), that an emergency access is in force (and that
        it is reviewed), or that the reader is one the restriction still allows."""
        info = self.hub.withheld(me, subject)
        if not info:
            return ""
        word = (self.subject_cfg(subject) or {"label": "subject"})["label"].lower()
        over = info.get("override")
        if over:
            until = clock.shown(over["until"], self.hub.engine.zone())[11:16]  # practice time, as the hub shows times
            return (f'<div class="flash warning restriction" role="status" id="override-banner">'
                    f'<h2>Emergency access: you are seeing information this {e(word)} asked to have withheld</h2>'
                    f'<p>Until {e(until)}. Your reason: “{e(over["reason"])}”. This access is on the track, and '
                    f'the privacy officer reviews it. Use only what the emergency needs.</p></div>')
        if info["allowed"]:
            return (f'<div class="flash info restriction" role="status"><p>This {e(word)} limited who sees part of their '
                    f'file. Their directive still allows you; everyone else sees '
                    f'“{e(info["note"].lower())}”.</p></div>')
        return (f'<div class="flash warning restriction" role="status" id="withheld-banner"><h2>{e(info["note"])}</h2>'
                f'<p>Part of this file is not shown to you: the {e(word)} limited who sees it. What is withheld is '
                f'listed as <span class="loz moved">Withheld</span>, and nothing of it is given to an agent.'
                f'</p>{self.override_form(me, subject, info)}</div>')

    def override_form(self, me, ref: str, info: dict, *, open_: bool = False) -> str:
        """Break the glass: a role that may override opens what is withheld, giving a reason the privacy officer
        reviews. Anyone else is told who to ask."""
        if not info.get("may_override"):
            return "<p class='muted'>If you need it, ask the privacy officer.</p>"
        t, _, rid = ref.partition("/")
        mins = int(self.hub.restrictions.window.total_seconds() // 60)
        idp = f"override-{next(_IDS)}"  # the banner and the panel may both be on one page: each its own ids
        return (f'<details class="break-glass"{" open" if open_ else ""}><summary>Open it in an emergency…</summary>'
                f'<form method="post" action="/records/{e(t)}/{e(rid)}/override" class="stack break-glass-form">'
                f'<label for="{idp}-reason">Why you need it now <span class="req" aria-hidden="true">*</span>'
                f'</label><textarea id="{idp}-reason" name="reason" required minlength="8" rows="3" '
                f'aria-describedby="{idp}-help"></textarea>'
                f'<p class="muted" id="{idp}-help">You will see the whole file for {mins} minutes. Your name, the '
                f'time and this reason go on the track, and the privacy officer is asked to review it.</p>'
                f'<div class="filters"><button class="danger">Open the withheld information</button></div>'
                f'</form></details>')

    def withheld_panel(self, me, rec: dict, ref: str) -> str:
        """A record a restriction withholds from the member, in place of its fields."""
        gone = visibility.withheld(rec) or {}
        subject = gone.get("subject") or self.hub.restrictions.subject_of(rec) or ref
        info = self.hub.withheld(me, subject) or {"note": gone.get("note", "")}
        if gone.get("whole"):
            return (f'<section class="card withheld-panel" aria-labelledby="withheld-h"><h3 id="withheld-h">'
                    f'{e(gone["note"])}</h3><p>What this record says is not shown to you. Its existence is shown so '
                    f'the file is never mistaken for complete.</p>{self.override_form(me, subject, info, open_=True)}'
                    f'</section>')
        return (f'<div class="flash info" role="status"><p>{e(gone["note"])}: '
                f'{e(", ".join(gone.get("fields") or []))}.</p></div>')

    def post_repin(self, req, rtype, rid):
        """"Use version M": a pinned reference moved on to the version of its record now (``hub.repin``)."""
        form = self.form(req)
        ref = f"{rtype}/{rid}"
        self.hub.repin(req["me"], ref, str(form.get("field") or ""), str(form.get("target") or "") or None)
        raise self._redirect(self.record_href(ref))

    def page_kind(self, req, rtype, rid, error: Exception | None = None, chosen: str = "", typed: dict | None = None):
        """The Change kind dialog: the other kinds of the record's family, and the required fields each adds that the
        record has no value for (``Hub.kinds_for_change``)."""
        me, hub = req["me"], self.hub
        ref = f"{rtype}/{rid}"
        rec = hub.read_record(me, ref)
        kinds = hub.kinds_for_change(me, ref)
        url = f"/records/{e(rtype)}/{e(rid)}"
        err = f'<div class="flash error" role="alert">{self.refusal_html(error, doing="change the kind")}</div>' if error else ""
        if not kinds:
            body = f'<div data-modal-body><p>{e(hub.short_title(rec))} has no other kind to change to.</p></div>'
            return self.layout(req, "Change kind", body, crumbs=[("/records", "Records"), (url, hub.short_title(rec)),
                                                                  (None, "Change kind")])
        opts = "".join(f'<option value="{e(k["id"])}"{" selected" if k["id"] == chosen else ""}>{e(k["label"])}'
                       + (f' (needs {e(", ".join(k["needs"]))})' if k["needs"] else "") + "</option>" for k in kinds)
        seen, inputs = set(), ""
        for k in kinds:
            kt = hub.record_type(k["id"])
            for path in k["needs"]:
                f = kt.field(path)
                if f and path not in seen:
                    seen.add(path)
                    inputs += (f'<label>{e(f["label"])}<input name="{e(path)}" value="{e((typed or {}).get(path, ""))}">'
                               f'</label>')
        ver = e(str((rec.get("meta") or {}).get("versionId", "")))
        body = (f'<div data-modal-body>{err}<p>{e(hub.short_title(rec))} keeps its key, number and links. Fields the new '
                f'kind has no place for are kept on the record\'s history.</p>'
                f'<form method="post" action="{url}/kind" class="card stack"><input type="hidden" name="_version" '
                f'value="{ver}"><label>Change to<select name="to">{opts}</select></label>{inputs}'
                f'<label>Why (optional)<input name="comment"></label><div class="filters">'
                f'<button class="primary">Change kind</button>'
                f'<a class="btn secondary" href="{url}" data-modal-close>Cancel</a></div></form></div>')
        return self.layout(req, "Change kind", body, crumbs=[("/records", "Records"), (f"/records/{rtype}", hub.record_type(rtype).plural),
                                                             (url, hub.short_title(rec)), (None, "Change kind")])

    def post_kind(self, req, rtype, rid):
        from .server import Rendered
        me, hub = req["me"], self.hub
        f = self.form(req)
        to = f.get("to") or ""
        try:
            new = hub.record_type(to)
            if not new:
                raise Invalid(f"there is no record type {to}")
            rec = hub.read_record(me, f"{rtype}/{rid}")
            if f.get("_version") and f["_version"] != str((rec.get("meta") or {}).get("versionId", "")):
                raise Conflict("this record changed while you were looking at it: open it again, then change its kind")
            data = {}
            for fld in new.fields:
                if fld["path"] in f and "." not in fld["path"]:
                    got = self._coerce(fld, f[fld["path"]])
                    if got is not None:
                        data[fld["path"]] = got
            made = hub.change_kind(me, f"{rtype}/{rid}", to, data, comment=f.get("comment") or None)
        except (Invalid, Denied, Conflict) as exc:
            raise Rendered(422, self.page_kind(req, rtype, rid, error=exc, chosen=to, typed=f)) from None
        raise self._redirect(f"/records/{made['resourceType']}/{made['id']}")

    def post_follow(self, req, rtype, rid, verb):
        """Follow a record, or stop: a person who may read it is told when someone else moves, comments on or changes it
        (``nova/following.py``). Back to the record."""
        me, ref = req["me"], f"{rtype}/{rid}"
        (self.hub.following.follow if verb == "follow" else self.hub.following.unfollow)(me, ref)
        raise self._redirect(self.safe_back(self.form(req).get("_back")) or self.record_href(ref))

    def follow_button(self, me, ref: str) -> str:
        """The record page's Follow or Unfollow: a plain form (people only; agents never follow)."""
        if me.get("kind") != "person":
            return ""
        on = self.hub.following.is_following(me, ref)
        return (f'<form method="post" action="/records/{e(ref)}/{"unfollow" if on else "follow"}" class="inline">'
                f'<button class="btn secondary" aria-pressed="{"true" if on else "false"}">'
                f'{"Unfollow" if on else "Follow"}</button></form>')

    def _followers_html(self, ref: str, rec: dict) -> str:
        """Who follows the record, by name (the people told when it moves, is commented on or changes): the ones its
        type names (a reporter, an assignee) and the ones who asked."""
        folk = self.hub.following.followers(ref, rec)
        names = "".join(f'<li><a href="/team/{e(m["id"])}">{e(m["name"])}</a></li>' for m in folk)
        return ("<h2>Followers</h2>" + (f'<ul class="plain followers">{names}</ul>' if names
                                         else '<p class="muted">No one follows it yet.</p>'))

    def post_override(self, req, rtype, rid):
        """Break the glass (``hub.break_glass``), then back to the record, now open, under the banner."""
        reason = str(self.form(req).get("reason") or "")
        got = self.hub.break_glass(req["me"], f"{rtype}/{rid}", reason)
        raise self._redirect(self.record_href(f"{rtype}/{rid}") if not self.is_subject_type(rtype)
                             else self.record_href(got["subject"]))

    # ------------------------------------------------------------------------------------------ one record
    def page_record_activity(self, req, rtype, rid):
        """The work section's block alone (``RecordWork._activity_html``), for the page's script to fetch while
        something its latest move set going is still open: read as the page is (the same check, and a view on the
        track as opening it is, once per visit), with an ETag of its content and 304 when it has not changed. A
        record with no such block answers an empty ``#activity``, which stops the script."""
        import hashlib
        from .server import Rendered
        me, hub = req["me"], self.hub
        ref = f"{rtype}/{rid}"
        rt = hub.record_type(rtype)
        if not rt or rtype in hub.member_types():
            raise Invalid(f"there is no record type {rtype}")
        hub.read_record(me, ref)  # refuses as the page does
        url = e(self.record_href(ref)) if rt.part_of else f"/records/{e(rtype)}/{e(rid)}"
        body = self._activity_html(me, ref, url) or '<div id="activity"></div>'
        tag = '"' + hashlib.sha256(body.encode()).hexdigest()[:32] + '"'
        asked = (req["headers"].get("if-none-match") or "").strip()
        if asked and tag in [t.strip().removeprefix("W/") for t in asked.split(",")]:
            raise Rendered(304, "", headers={"ETag": tag})  # a 304 names the version it confirms
        return ({"Content-Type": "text/html; charset=utf-8", "ETag": tag}, body.encode())  # the script sends it back

    def page_record(self, req, rtype, rid, kept: dict | None = None, error: Exception | None = None):
        me, hub = req["me"], self.hub
        if rtype in hub.member_types():
            from .server import Redirect
            raise Redirect(f"/team/{urllib.parse.quote(rid)}")
        ref = f"{rtype}/{rid}"
        rt = hub.record_type(rtype)
        if not rt:
            raise Invalid(f"there is no record type {rtype}")
        if len(hub.family(rtype)) > 1 and hub.records.read(rtype, rid) is None:  # named by a type above its own
            got = hub.resolve_ref(ref)
            if got and got != ref:
                raise self._redirect(self.record_href(got))
        rec = keep.framed_for(hub, me, hub.read_record(me, ref))  # an agent reads a kept-outside page's text framed
        rt = hub.type_for(rt, rec)  # the moves of the workflow this record follows
        lc = rt.lifecycle
        st = schema.first(rec, lc["path"]) if lc else None
        may_write = hub.may_write(me, rtype)
        gone_whole = bool((visibility.withheld(rec) or {}).get("whole"))
        of_views = {f"view-{v.id}": v for v in hub.record_views(me, rtype)} if not gone_whole else {}
        lead = next((t for t, v in of_views.items() if v.lead), None)  # a view that leads: the page opens on it
        tab = req["query"].get("tab") or ("details" if req["query"].get("edit") or not lead else lead)

        # main column: the fields, then the tabs
        unseen = visibility.hidden_fields(hub, me, rt)  # a field of a class they may not read: no row at all
        prose = [f for f in rt.fields if f["type"] == "markdown" and f.get("show", True) is not False
                 and f not in unseen]
        empty: list = []  # read, a field with nothing in it is not a row: they are named once, below

        def row(f):
            if f in prose or f in unseen or (not req["query"].get("edit") and not schema.shows(rt, f, rec)):
                return ""
            if not self._has_value(f, rec) and not req["query"].get("edit"):
                if f.get("empty"):  # left empty on purpose: what that means, as the form said it
                    return f"<tr><th>{e(f['label'])}</th><td class='muted'>{e(f['empty'])}</td></tr>"
                if schema.filled_in_by_hand(rt, f):  # a workflow's, a move's: not yet, rather than not filled in
                    empty.append(f["label"])
                return ""
            return self._kv_row(f, rec)
        view = rt.screen("view")
        if view is not None:  # the type's view screen: its tabs as headed groups, its fields in its order
            fields = "".join((f"<tr><th colspan=2 scope=colgroup class='group'>{e(t['label'])}</th></tr>"
                              if t["label"] and len(view) > 1 else "") + "".join(row(rt.field(n)) for n in t["fields"])
                             for t in view)
        else:
            fields = "".join(row(f) for f in rt.fields if f.get("show", True) is not False and not f.get("advanced")
                             and not (lc and f["path"] == lc["path"])
                             and not (f is self._flag_field(rt) and self._has_value(f, rec))  # beside the title
                             and not (f["type"] == "list" and any(g["path"] == f["path"] + ".*" for g in rt.fields)))
        # all values: a raw field another field already shows in words (its parts) is left out, as is an empty one
        # (a list is not covered: a field on its first entry leaves the others unshown)
        covered = lambda f: (not any(isinstance(v, list) for v in schema.get(rec, f["path"]))
                             and any(g is not f and g["path"].startswith(f["path"] + ".") for g in rt.fields))
        adv_rows = "".join(self._kv_row(f, rec, re.sub(r'\s*\(as JSON\)$', '', f['label']))
                           for f in rt.fields if f.get("advanced") and f.get("show", True) is not False
                           and f not in unseen and not covered(f) and self._has_value(f, rec))
        if self.is_subject_type(rtype) and hub.is_policy_owner(me):
            fields += (f"<tr><th>Privacy</th><td><a href='/access?subject={e(urllib.parse.quote(ref))}'>Who opened or "
                       f"changed this file</a></td></tr>")
        if empty:
            fields += (f"<tr><th>Not filled in</th><td class='muted'>{e(', '.join(dict.fromkeys(empty)))}</td></tr>")
        gone = visibility.withheld(rec)
        if gone and gone.get("whole"):
            fields, prose, adv_rows = "", [], ""
        main = [(self.withheld_panel(me, rec, ref) if gone else "") + f"<table class='kv'>{fields}</table>"
                + self._prose_html(prose, rec)
                + (f"<details class='advanced'><summary>All values</summary><table class='kv'>{adv_rows}</table>"
                   f"</details>" if adv_rows else "")]
        views_tabs = [(t, v.title) for t, v in of_views.items()]
        tabs = [*(x for x in views_tabs if x[0] == lead), ("details", "Details"), *(x for x in views_tabs if x[0] != lead),
                ("signatures", "Signatures"), ("links", "Linked"), ("history", "History"), ("work", "Work")]
        main.insert(0, '<nav class="tabs" aria-label="Sections">' + "".join(
            f'<a href="?tab={e(t)}"{" aria-current=page" if t == tab else ""}>{e(lbl)}</a>' for t, lbl in tabs)
            + "</nav>")
        main.insert(1, '<h2 class="visually-hidden">' + e(dict(tabs)[tab] if tab in dict(tabs) else "Details") + "</h2>")
        if tab in of_views:  # a view's tab is the view: the record's details are the tab of their own
            main[2] = ""
        locked = bool(lc and st in lc.get("locked", []))
        # a part's actions are addressed under its owner, like its page
        url = e(self.record_href(ref)) if rt.part_of else f"/records/{e(rtype)}/{e(rid)}"
        ver = e(str((rec.get("meta") or {}).get("versionId", "")))
        editable = may_write and not locked and bool(self._editable(rt)) and not (gone and gone.get("whole"))
        # one place for a record: it is read, and an Edit button turns it into its form where it stood (?edit=1)
        editing = tab == "details" and editable and bool(req["query"].get("edit"))
        typed = (kept or {}).get("_typed") if editing else None  # a refused edit: what was typed, not what is saved
        shown = typed or rec
        refused = (f'<div class="flash error" role="alert">{self.refusal_html(error, doing="save")}</div>'
                   if editing and error else "")
        is_page = rt.layout == "page"
        backs, listed = "", set()  # the records that name it by a link that reads back (``back_sections``)
        edit_btn = (self.follow_button(me, ref) + f'<a class="btn secondary" href="{url}/export" data-modal>Export</a>'
                    if not editing else "") + (
            f'<a class="btn primary" href="{url}?edit=1#edit" accesskey="e" aria-keyshortcuts="Alt+E">Edit</a>'
            if editable and not editing else "")
        if editable and not editing and not rt.abstract and hub.kinds_for_change(me, ref):
            edit_btn = f'<a class="btn secondary" href="{url}/kind" data-modal>Change kind</a>' + edit_btn
        if editable and not editing and rt.is_a("Booking") and schema.is_active(rt, rec):  # another time, member
            edit_btn = (f'<a class="btn secondary" href="{url}/reschedule" data-modal>Move</a>' + edit_btn)
        rail: list = []
        page_note = ""  # a page's note that it is not edited: under its status, where it is read first
        if tab == "details" and rt.graphs and not (gone and gone.get("whole")):
            main.append(self._graph_panels(me, rt, rec, ref))
        if tab == "details":
            used = hub.in_use_version(me, ref) if not is_page else None  # a page says so in its banner
            if used:
                d = used["data"]
                body = "".join(self._kv_row(f, d)
                               for f in rt.fields if f.get("show", True) is not False
                               and not (lc and f["path"] == lc["path"]) and schema.first(d, schema.locate(d, f["path"], f.get("with"))) not in (None, ""))
                main.append(f'<section class="card in-use"><h3>In use: the {e(lc["in_use"])} version</h3>'
                            f'<p class="muted">This {e(schema.mid_sentence(rt.label))} is being revised ({e(rt.state_label(st).lower())}). Until the '
                            f'revision is {e(lc["in_use"])}, work from this version (saved {self._at(used["at"])}).'
                            f'</p><table class="kv">{body}</table></section>')
            if locked and schema.sealed(rt, st):
                reverse = (f' <a class="btn secondary" href="/records/{e(rtype)}/new?{e(rt.reverses["field"])}='
                           f'{e(urllib.parse.quote(ref, safe=""))}" data-modal>Reverse it</a>'
                           if rt.reverses and rt.is_final(st) and self._may_create(me, rtype) else "")
                note = (f'<div class="flash info"><p>{e(a_an(rt.label)[0].upper() + a_an(rt.label)[1:])} that is '
                        f'<b>{e(rt.state_label(st))}</b> is '
                        + ("final: nothing changes it." + (" A record that reverses it corrects it." if rt.reverses
                                                           else "")
                           if rt.is_final(st) else "closing a period: a signed move reopens it.")
                        + f'{reverse}</p></div>')
                if is_page:
                    page_note = note
                else:
                    main.append(note)
            elif locked:  # what really changes it: a move that reopens it, not one that only moves it on
                how = schema.reopened_words(rt, st)
                note = (f'<div class="flash info"><p>{e(a_an(rt.label)[0].upper() + a_an(rt.label)[1:])} that is '
                        f'<b>{e(rt.state_label(st))}</b> is not edited. {e(how)}</p></div>')
                if is_page:
                    page_note = note
                else:
                    main.append(note)
            elif editing and not is_page:
                inputs = self._inputs(rt, shown, me, "edit", skip=(rt.part_of["field"],) if rt.part_of else ())
                main[2] = (f'{refused}<form method="post" action="{url}/edit" class="card stack editing" id="edit">'
                           f'<input type="hidden" name="_version" value="{ver}">{self._req_note(inputs)}{inputs}'
                           f'<div class="filters"><button class="primary">Save</button>'
                           f'<a class="btn secondary" href="{url}">Cancel</a></div></form>')
            elif not may_write and not is_page:
                main.append("<p class='muted'>You may read this record but not change it.</p>")
            files = [f for f in rt.fields if f["type"] == "attachment" and SIMPLE.fullmatch(f["path"])
                     and f.get("show", True) is not False]
            if may_write and not locked and files and not editing:
                pick = ("".join(f'<option value="{e(f["name"])}">{e(f["label"])}</option>' for f in files))
                main.append(f'<form method="post" action="/records/{e(rtype)}/{e(rid)}/attach" '
                            f'enctype="multipart/form-data" class="card stack">'
                            f'<input type="hidden" name="_version" value="{ver}">'
                            + (f'<label>Attach as <select name="field">{pick}</select></label>' if len(files) > 1 else
                               f'<input type="hidden" name="field" value="{e(files[0]["name"])}">')
                            + f'<label>File (up to {self.hub.MAX_FILE // (1024 * 1024)} MB) '
                              f'<input type="file" name="file" required></label>'
                              f'<button>Attach</button></form>')
                if hasattr(self, "office_new_html"):  # a blank office document, when Collabora is set up
                    main.append(self.office_new_html(rt, rec, files))
            if hasattr(self, "office_comments_html") and not editing:  # threads on each document, Collabora or not
                main.append(self.office_comments_html(me, rt, rec))
            if rt.parent and not editing:
                kids = hub.children(me, ref)
                first = list(rt.doc.get("adds") or [])  # the kinds its type puts first, in its order; the rest by label
                open_to_add = not schema.sealed(rt, st) and (  # a sealed record (final, or closing a period) is offered no new work under it
                    not rt.doc.get("adds_when") or schema.expr.holds(  # nor a closed one
                        rt.doc["adds_when"], schema.check_context(rt, rec, hub.engine.now().date().isoformat())))
                kinds = sorted((t for t in hub.tree_types(rtype) if open_to_add
                                and not hub.record_type(t).abstract and self._may_create(me, t)
                                and any(rt.is_a(x) for x in hub.record_type(t).field(hub.record_type(t).parent)["target"])),
                               key=lambda t: (first.index(t) if t in first else len(first), hub.record_type(t).label))
                add = ('<div class="filters child-add">' + "".join(  # each kind of the tree that may sit under this one
                    f'<a class="btn secondary" href="/records/{e(t)}/new?parent={e(urllib.parse.quote(ref))}" data-modal>'
                    f'Add {e(a_an(self._lower(hub.record_type(t).label)))} under this one</a>' for t in kinds)
                       + "</div>") if kinds else ""
                main.append(f"<section class='children'><h2>Under this {e(self._lower(rt.label))}</h2>{add}" + (
                    "<ul class='plain'>" + "".join(
                        f'<li>{self.key_tag_of(k, hub.title(k))}<a href="{e(self.record_href(f"{k["resourceType"]}/{k["id"]}"))}">{e(hub.title(k))}</a>'
                        f'{self._kind_badge(rtype, k)}</li>'
                        for k in kids) + "</ul>" if kids else "<p class='muted'>Nothing yet.</p>") + "</section>")
            if not editing:  # what is part of it, then what links to it
                main.append(self.hand_links_html(me, rt, ref, url, may_write and not locked))
                sections, rail, hidden = self.owner_sections(me, ref) if not is_page else ("", [], 0)
                backs, listed = self.back_sections(me, ref)  # a page has them above its text, beside its work
                main.append("" if is_page else backs)
                main.append(self.started_from(me, ref, rt, skip=listed))  # what was made from it (a visit's referrals, orders)
                main.append(sections)
                if hidden:
                    main.append('<p class="muted">Some records are kept from your role and are not shown.</p>')
                if not is_page:  # a page's comments are with its text (``live_parts``)
                    main.append(self.comments_section(me, rt, rec, ref))
        elif tab in of_views:
            main.append(self.view_of_html(req, me, of_views[tab], ref, keep={"tab": tab}))
        elif tab == "signatures":
            main.append(self._signatures_panel(me, rt, rec, ref, st, None if typed else kept, error))
        elif tab == "links":
            main.append(self._links_panel(me, rt, rec, ref))
        elif tab == "history":
            main.append(self._history_panel(me, rt, ref))
        else:
            runs = hub.engine.runs(mentions=ref, member=me)

            def work_name(r):
                name = e(self.hub.run_title(req["me"], r))
                if r.get("record") == ref:  # its own work: its steps are in History, where it is now at the top
                    return name
                return f'<a href="{e(self.run_href(r))}">{name}</a>'
            main.append(("<div class='tablewrap'><table><tr><th>Work</th><th>Status</th><th>Started</th></tr>" + "".join(
                f'<tr><td>{work_name(r)}</td><td>{self._loz(self.RUN_STATUS, r["status"])}</td>'
                f'<td class="muted">{self._at(r["created_at"])}</td></tr>' for r in runs)
                + "</table></div>") if runs else "<p class='muted'>No work about this record.</p>")
            starts = self.start_buttons(me, rtype, ref, walks=False)  # the work walking it is beside its moves
            if starts:
                main.append(f"<div class='starts' role='group' aria-label='Start work'>{starts}</div>")

        moves = [t for t in lc.get("transition", []) if schema.leaves(lc, t, st) and t["to"] != st] \
            if lc else []
        # where its workflow moves it from here: not where it goes only if that work is cancelled (``abandoned``),
        # and not where the workflow begins (``entry``): a workflow starting on it again is no way on from here
        # one move per state it reaches: two edges to one state (a review passed, a review waived) name it once
        auto = list({t["to"]: t for t in moves if t["by"] == "workflow" and not t.get("abandon")
                     and not t.get("entry")}.values())
        status, work = self.record_work(req, ref, rt, rec, st, url, editing=editing)
        moves_html = ""
        sigs = hub.signatures(me, ref)
        cur = [s for s in sigs if s["current"]]
        title = hub.short_title(rec, seen=True)
        owner = hub.owner_of(rec)
        part_crumbs = self.owner_crumbs(me, rt, rec)
        banner = ""
        if owner:  # a part sits under its owner: the owner's banner (a patient's, with their alerts) above it
            banner = self.owner_banner(me, owner)
        elif not self.is_subject_type(rtype):  # a record about a subject (a visit): the subject, as its first fact
            subs = self._subjects_of(rt, rec)
            if subs and self._may_read(me, subs[0][1].split("/", 1)[0]):
                banner = self.subject_banner(me, subs[0][1])
        nav = self.navigator(me, rtype, ref)
        if not nav and owner and not editing:  # a part is read inside its owner: the owner's sections beside it
            nav = self.part_rail(me, owner, rtype, rail if tab == "details" else [], rt.label)
        if not nav and tab == "details" and not editing and len(rail) >= 3:  # a few sections need no column
            nav = self.owner_rail(title, rail, label=rt.label)
        if is_page:
            lp = self.live_parts(req, rt, rec, ref, st, tab, may_write, locked) if not editing else {}
            if lc and not editing:  # its lifecycle, drawn, beside its moves
                moves_html = f'<a class="btn subtle" href="{url}/workflow" data-modal>View workflow</a>' + moves_html
            panel = self.work_panel(me, ref, own=False) if not editing and tab == "details" else ""
            work = (work if not editing else "") + (f'<div class="wp-inline">{panel}</div>' if panel else "") + backs
            body = refused + self._page_body(req, rt, shown if editing else lp.get("rec", rec), main, prose, st, tab,
                                             editing, url, ver, moves_html, lp.get("edit") or edit_btn, auto, sigs,
                                             cur, may_write, live=lp, work=work, note=page_note)
            above = [(self.record_href(f"{a['resourceType']}/{a['id']}"), hub.labelled(a, short=True)) for a in hub.ancestors(me, ref)]
            return self.layout(req, hub.short_title(rec), body, heading=not editing,
                               crumbs=part_crumbs or [("/records", "Records"), (f"/records/{rtype}", rt.plural), *above,
                                                      (None, hub.short_title(rec))], subnav=nav, above=banner,
                               status=status if not editing else "")

        # side column: state, moves a person may make, signatures at a glance
        # side column: the lifecycle (state, moves a person may make, the diagram), the open work about it, then
        # signatures at a glance
        side = [self.work_panel(me, ref, own=False, block=True)]  # every child of the aside is a side-block section
        if lc:  # its lifecycle, drawn; what only its workflow moves it to
            side.insert(0, f'<section class="side-block"><p class="wp-lifecycle"><a href="{url}/workflow" data-modal>View workflow</a>'
                        + (f'<br><span class="muted small">Its workflow moves it to '
                           f'{e(", ".join(rt.state_label(t["to"]) for t in auto))}.</span>' if auto else "")
                        + "</p></section>")
        side[1 if lc else 0:1 if lc else 0] = self._side_panels(me, ref, rt, rec)  # a module's, near the top
        side.append('<section class="side-block">' + self._followers_html(ref, rec) + "</section>")
        side.append(f'<section class="side-block"><h2>Signatures</h2><p>{len(cur)} on this version'
                    + (f", {len(sigs) - len(cur)} on earlier ones" if len(sigs) > len(cur) else "") + "</p></section>")
        side.append(f'<section class="side-block"><h2>Record</h2><p class="muted">{e(rt.label)}, kept with {e(self._class_in_a_sentence(rt.data_class))}<br>version '
                    f'{e(str(rec.get("meta", {}).get("versionId", "")))} · {self._at(rec.get("meta", {}).get("lastUpdated", ""))}</p></section>')
        from .. import markup
        heads = [h for f in prose for v in schema.get(rec, f["path"]) if isinstance(v, str)
                 for h in markup.headings(v)]
        if len(heads) >= 3 and tab == "details":
            side.insert(0, "<section class='side-block'><h2>On this page</h2><ul class='plain toc'>" + "".join(
                f'<li class="l{lvl}"><a href="#{e(anchor)}">{e(words)}</a></li>' for lvl, words, anchor in heads)
                + "</ul></section>")
        body = ((work if not editing else "")
                + f'<div class="issue{" wide" if tab in of_views else ""}"><div>{"".join(main)}</div><aside class="issue-side">{"".join(side)}'
                f'</aside></div>')
        above = [(self.record_href(f"{a['resourceType']}/{a['id']}"), hub.labelled(a, short=True)) for a in hub.ancestors(me, ref)]
        return self.layout(req, title, body, crumbs=part_crumbs or [("/records", "Records"), (f"/records/{rtype}", rt.plural),
                                                                    *above, (None, title)], subnav=nav,
                           actions=edit_btn, above=banner, status=status if not editing else "")

    @staticmethod
    def _outward(link) -> str:
        """A link to a page outside Nova a module's panel gives (``{"href", "text"}``), opened in a new tab; only an
        http or https address with a host is drawn, as a link and never as a bare string."""
        href = str((link or {}).get("href") or "") if isinstance(link, dict) else ""
        parts = urllib.parse.urlsplit(href)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
            return ""
        return (f'<a class="sp-out" href="{e(href)}" target="_blank" rel="noopener noreferrer">'
                f'{e(str(link.get("text") or href))}<span aria-hidden="true"> ↗</span>'
                f'<span class="visually-hidden"> (opens in a new tab)</span></a>')

    def _tags(self, tags) -> str:
        return "".join(f'<span class="loz {self.TONE_CLASS.get(str(t.get("tone") or ""), "default")}">'
                       f'{e(str(t.get("text") or ""))}</span> ' for t in tags or [] if isinstance(t, dict) and t.get("text"))

    def _side_panels(self, me, ref: str, rt, rec) -> list[str]:
        """The side panels the practice's modules give a record's page (``PANELS``, nova/pack.py), each a side-block
        section, for a record whose type is the panel's ``of`` or under it. ``show(hub, member, ref, record)`` reads as
        the member may and returns None (no panel) or what it says, all of it plain text that is escaped here::

            {"title", "tags": [{"text", "tone"}], "lines": [text], "link": {"href", "text"}, "links": [{"href", "text"}],
             "page": "<module>.<name>",
             "rows": [{"ref", "text", "tags", "detail", "link"}], "copy": [{"label", "text"}], "note": text | [text]}

        ``page`` names a page of the module's own (``PAGES``): a link to it is drawn for a person who may use it;
        ``tags`` are lozenges (``tone`` as a state's: waiting, active, attention, done, ended); a row's ``ref`` makes
        its text a link to that record's page; ``link`` (and each of ``links``) is a page outside Nova, opened in a new tab; ``copy`` is a
        button that puts its text on the clipboard, with the text shown beside it. A panel whose code fails is left
        out, and the page still opens."""
        out = []
        for pid, spec in sorted((getattr(self.hub.pack, "panels", None) or {}).items()):
            if not rt.is_a(spec["of"]):
                continue
            try:
                got = spec["show"](self.hub, me, ref, rec)
            except Exception:  # noqa: BLE001 - a module's panel never stops the page opening
                log.exception("the side panel %s failed on %s", pid, ref)
                continue
            if not isinstance(got, dict) or not got.get("title"):
                continue
            html_ = [f'<h2>{e(str(got["title"]))}</h2>']
            if got.get("tags"):
                html_.append(f'<p class="sp-tags">{self._tags(got["tags"])}</p>')
            if got.get("link"):
                html_.append(f'<p>{self._outward(got["link"])}</p>')
            html_ += [f'<p>{out_}</p>' for out_ in (self._outward(x) for x in got.get("links") or []) if out_]
            html_ += [f'<p class="sp-line">{e(str(t))}</p>' for t in got.get("lines") or [] if t]
            if got.get("page"):   # a page of a module's own (PAGES) the person may use, named by its id
                html_ += [f'<p><a href="{e(l["href"])}">{e(l["text"])}</a></p>'
                          for l in self.pack_page_links(me, page=str(got["page"]))]
            rows = []
            for r in got.get("rows") or []:
                if not isinstance(r, dict):
                    continue
                text = e(str(r.get("text") or ""))
                if r.get("ref") and "/" in str(r["ref"]):
                    text = f'<a href="{e(self.record_href(str(r["ref"])))}">{text}</a>'
                detail = f'<br><span class="muted small">{e(str(r["detail"]))}</span>' if r.get("detail") else ""
                link = self._outward(r.get("link")) if r.get("link") else ""
                rows.append(f'<li>{text} {self._tags(r.get("tags"))}{detail}'
                            + (f'<br><span class="small">{link}</span>' if link else "") + "</li>")
            if rows:
                html_.append(f'<ul class="plain sp-rows">{"".join(rows)}</ul>')
            for c in got.get("copy") or []:
                if isinstance(c, dict) and c.get("text"):
                    html_.append(f'<p class="sp-copy"><button type="button" class="btn" data-copy="{e(str(c["text"]))}">'
                                 f'{e(str(c.get("label") or "Copy"))}</button> <code>{e(str(c["text"]))}</code></p>')
            notes = got.get("note") if isinstance(got.get("note"), list) else [got.get("note")]
            html_ += [f'<p class="muted small sp-note">{e(str(n))}</p>' for n in notes if n]
            out.append(f'<section class="side-block side-panel">{"".join(html_)}</section>')
        return out

    def _page_body(self, req, rt, rec, main, prose, st, tab, editing, url, ver, moves_html, edit_btn, auto, sigs, cur,
                   may_write, live=None, work: str = "", note: str = "") -> str:
        """A type with ``layout = "page"``: its formatted text is the page. Above it, one bar holds what it is (status,
        its other fields, version, signatures) and what can be done (the sections, moves, Edit). Edit turns the page
        itself into its editor, where it stood, with Save and Cancel in the bar."""
        from .. import markup
        me = req["me"]
        lc = rt.lifecycle
        meta = [self._state_loz(st, rt)] if lc and editing else []
        if editing:
            meta.insert(0, '<span class="lozenge editing-flag">Editing</span>')
        else:
            for f in rt.fields:
                if (f in prose or not schema.shows(rt, f, rec) or f.get("advanced") or (lc and f["path"] == lc["path"])
                        or f["path"] == rt.parent or (f["type"] == "list"
                                                     and any(g["path"] == f["path"] + ".*" for g in rt.fields))):
                    continue
                if not [v for v in schema.get(rec, schema.locate(rec, f["path"], f.get("with"))) if v not in (None, "")]:
                    continue
                meta.append(f'<span class="meta-item"><span class="k">{e(f["label"])}</span> '
                            f'{self._value_html(f, rec)}</span>')
            m = rec.get("meta") or {}
            meta.append(f'<span class="meta-item">version {e(str(m.get("versionId", "")))} · '
                        f'{self._at(m.get("lastUpdated", ""))}</span>')
            meta.append(f'<a class="meta-item" href="?tab=signatures">{len(cur)} signature{"s" if len(cur) != 1 else ""}'
                        + (f' ({len(sigs) - len(cur)} on earlier versions)' if len(sigs) > len(cur) else "") + "</a>")
            if auto:
                meta.append(f'<span class="meta-item">a workflow moves it to {e(", ".join(rt.state_label(t["to"]) for t in auto))}</span>')
            if not may_write:
                meta.append('<span class="meta-item">read only</span>')
        if editing:
            controls = (f'<span class="grow"></span><a class="btn secondary" href="{url}">Cancel</a>'
                        f'<button class="primary">Save</button>')
        else:
            heads = [h for f in prose for v in schema.get(rec, f["path"]) if isinstance(v, str)
                     for h in markup.headings(v)] if tab == "details" else []
            toc = ('<details class="menu-pop"><summary class="btn secondary">On this page</summary>'
                   '<ul class="plain toc">' + "".join(f'<li class="l{lvl}"><a href="#{e(a)}">{e(w)}</a></li>'
                                                      for lvl, w, a in heads) + "</ul></details>") if len(heads) >= 3 else ""
            controls = f'{main[0]}<span class="grow"></span>{toc}{moves_html}{edit_btn}'
        bar = (f'<div class="page-bar"><div class="page-meta">{"".join(meta)}</div>'
               f'<div class="page-controls">{controls}</div></div>')
        if not editing:
            rest = main[1:]
            live = live or {}
            if tab == "details":  # its text is the page; the other fields are in the bar
                rest[1] = f'<article class="page-body"{live.get("article", "")}>' + self._prose_html(prose, rec) + "</article>"
                if live.get("side"):  # its comments beside it
                    rest[1] = f'<div class="page-with-side">{rest[1]}{live["side"]}</div>'
            else:  # the other tabs (history, work, linked) are read in place of the text, not under it
                rest[1] = ""
            return bar + note + live.get("banner", "") + work + "".join(rest) + live.get("after", "")
        fields = self._editable(rt)
        title_f = next((f for f in fields if f["name"] == "title"), None)
        texts = [f for f in fields if f["type"] == "markdown"]
        others = [f for f in fields if f is not title_f and f not in texts]
        need = any(f.get("required") and not schema.first(rec, f["path"]) for f in others)
        return (f'<form method="post" action="{url}/edit" class="page-edit" id="edit">'
                f'<input type="hidden" name="_version" value="{ver}">{bar}{"".join(main[3:4])}'
                + (f'<div class="page-title-field">{self._input(title_f, rec, me)}</div>' if title_f else "")
                + (f'<details class="page-details"{" open" if need else ""}><summary>Page details</summary>'
                   f'<div class="page-details-grid">{"".join(self._input(f, rec, me) for f in others)}</div></details>'
                   if others else "")
                + f'<div class="page-text">{"".join(self._input(f, rec, me) for f in texts)}</div></form>')

    def _sits_under(self, rt, parent: dict) -> bool:
        """Whether a record of the type ``rt`` may sit under ``parent`` (a record): its parent field points at the
        parent's type or a type above it (in a tree of several kinds, one kind need not take every other)."""
        prt = self.hub.record_type(parent.get("resourceType") or "")
        f = rt.field(rt.parent) if rt is not None and rt.parent else None
        return bool(f and prt is not None and any(prt.is_a(x) for x in f["target"]))

    def navigator(self, me, rtype: str, ref: str | None = None) -> str:
        """A tree type's second navigation column: its spaces, then the open space's pages as a tree."""
        nav = self.hub.navigator(me, rtype, ref)
        if not nav:
            return ""
        hub, label = self.hub, nav["label"]
        rtype = nav["type"]
        link = lambda r: f"{r['resourceType']}/{r['id']}"

        def a(r, cls=""):
            here = ' aria-current="page"' if link(r) == ref else ""
            key = "" if cls == "top" else self.key_tag_of(r, hub.title(r))  # a space is named, not keyed: its key is no help in a list of spaces
            badge = "" if cls == "top" and nav.get("spaces") else self._kind_badge(rtype, r)
            return (f'<a class="{cls}" href="{e(self.record_href(link(r)))}"{here}{self._tree_tip(r)}>{key}'
                    f'{e(hub.title(r))}{badge}</a>')
        tops = "".join(f'<li>{a(r, "top")}</li>' for r in nav["tops"]) or '<li class="muted">None yet</li>'
        top = next((r for r in nav["tops"] if link(r) == nav["top"]), None)
        rows = nav["tree"]

        def branch(i: int, depth: int) -> tuple[str, int]:  # the rows from i at this depth, nested: (html, next i)
            out = []
            while i < len(rows) and rows[i][0] == depth:
                r = rows[i][1]
                i += 1
                if i < len(rows) and rows[i][0] > depth:
                    inner, i = branch(i, depth + 1)
                    opened = " open" if link(r) in nav["open"] else ""
                    # the page itself is shown folded or not: only what is under it folds away, behind its toggle
                    out.append(f'<li class="branch">{a(r, "branch")}<details{opened}><summary><span class="visually-hidden">'
                               f'Show or hide the pages under {e(hub.title(r))}</span></summary><ul>{inner}</ul>'
                               f'</details></li>')
                else:
                    out.append(f"<li>{a(r, 'leaf')}</li>")
            return "".join(out), i
        pages = ""
        if top is not None:
            inner, _ = branch(0, 0)
            ask = lambda t: ("owned_by" if nav.get("spaces") and hub.record_type(t).owner else "parent")  # a space owns, a page holds
            add = (f'<a class="btn subtle add" href="/records/{e(rtype)}/new?{ask(rtype)}={e(urllib.parse.quote(nav["top"]))}" data-modal>'
                   f'+ Add under {e(hub.title(top))}</a>' if self._may_create(me, rtype) else "")
            add += "".join(f'<a class="btn subtle add" href="/records/{e(t)}/new?{ask(t)}={e(urllib.parse.quote(nav["top"]))}"'
                           f' data-modal>+ New {e(hub.record_type(t).label)}</a>'
                           for t in hub.tree_types(rtype)[1:] if self._may_create(me, t)
                           and (self._owned_in(hub.record_type(t), top) if nav.get("spaces") else self._sits_under(hub.record_type(t), top)))
            pages = (f'<div class="sec">{e(hub.title(top))}</div>{add}'
                     + (f'<ul class="pagetree">{inner}</ul>' if inner else '<p class="muted">No pages under it yet.</p>'))
        return (f'<nav class="subnav" aria-label="{e(label)} and pages"><details class="spaces" '
                f'{"" if top is not None else "open"}><summary class="sec">{e(label)}</summary><ul class="tops">{tops}'
                f'</ul></details>{pages}</nav>')

    def _owned_in(self, rt, owner: dict) -> bool:
        """Whether a record of the type ``rt`` may be owned by ``owner`` (a record): its type is, or is under, one the
        type's owner names."""
        ort = self.hub.record_type(owner.get("resourceType") or "")
        return bool(rt is not None and rt.owner and ort is not None and any(ort.is_a(x) for x in rt.owner["target"]))

    def _kind_badge(self, rtype: str, r: dict) -> str:
        """In a tree of several types, a record of another type than the tree's carries its type's name."""
        t = r.get("resourceType")
        if not t or t == rtype:
            return ""
        other = self.hub.record_type(t)
        return f' <span class="kind-badge">{e(other.label if other else t)}</span>' if other else ""

    def _tree_tip(self, r: dict) -> str:
        """The tooltip of a row in a tree of pages: its full title (a narrow column cuts it short) and, for a kind with
        a lifecycle, where it stands, in that kind's own words ("SBIR topics: November 2026 (Closed)"). It says what
        the reader may see in the row already: the status only when the record gave it to them."""
        rt = self.hub.record_type(r.get("resourceType") or "")
        title = self.hub.title(r)
        lc = getattr(rt, "lifecycle", None)
        st = schema.first(r, lc["path"]) if lc else None
        return f' title="{e(title + (f" ({rt.state_label(st)})" if st else ""))}"'

    def _signed_outcome(self, s: dict) -> str:
        """The way a signed decision went, in words: on a workflow written as states and edges, its edge's label
        ("Report and close"), never its id; else the outcome made readable."""
        run = self.hub.db.runs.get(s.get("run")) if s.get("run") else None
        try:
            wf = self.hub.workflow(run["workflow_id"], run["version"])[0] if run else None
        except Exception:  # noqa: BLE001 - a workflow since removed: the outcome as it was recorded
            wf = None
        step = next((x for x in (wf.steps if wf else []) if x.id == s.get("step")), None)
        return self.outcome_word(step, s["outcome"]) if step else self.human(s["outcome"])

    def _signatures_panel(self, me, rt, rec, ref, st, kept: dict | None = None, error: Exception | None = None) -> str:
        kept = kept or {}
        hub = self.hub
        sigs = hub.signatures(me, ref)

        def row(s):
            # the decision signed, in its own words as the work says it ("decided <b>Approve</b>"), never a tag
            decided = (f' · decided <b>{e(self._signed_outcome(s))}</b> '
                       f'<a href="{e(self.run_href(s["run"]))}">in the work</a>' if s.get("outcome") else "")
            # what the signature covers, tied to what was signed: this version, or the one signed and what changed
            # after it ("Signed version 3, before Lines changed")
            covers = e(hub.signed_covers(me, ref, s))
            if not s["valid"]:
                covers += ' <span class="loz removed">does not verify</span>'
            return (f'<tr><td>{self.who(s["by"])}</td><td>“{e(s["meaning"] or "")}”{decided}</td>'
                    f'<td>v{e(str(s["version"]))}</td><td>{covers}</td>'
                    f'<td class="muted">{self._at(s["at"])}</td><td>{e(s["comment"])}</td>'
                    f'<td><a href="/track/{s["seq"]}">#{s["seq"]}</a></td></tr>')
        rows = "".join(row(s) for s in sigs)
        out = [("<div class='tablewrap'><table><tr><th>Who</th><th>Meaning</th><th>Version</th><th>Covers</th><th>When</th>"
                "<th>Comment</th><th>Track</th></tr>" + rows + "</table></div>") if sigs else
               "<p class='muted'>No one has signed this record.</p>"]
        if me["kind"] != "person":
            out.append("<p class='muted'>Only people sign records.</p>")
            return "".join(out)
        open_work = [r for r, _ in self.open_runs(me, ref) if not r.get("resting")]  # its own, not what read it
        if open_work:
            out.append('<div class="flash warning"><p><b>There is open work on this record.</b> A review, decision or '
                       'approval is made in that work, not by signing here: a signature on the record does not '
                       'complete it.</p><ul class="plain">' + "".join(
                           f'<li><a href="{e(self.run_href(r))}">{e(self.hub.run_title(me, r))}</a></li>' for r in open_work) + "</ul></div>")
        if rt.signatures:
            open_ = [g for g in rt.signatures if (not g["states"] or st in g["states"])
                     and (not g["roles"] or set(g["roles"]) & set(me["roles"]))]
            kept_off = [(g, hub.not_by_refusal(g.get("not_by"), me, ref)) for g in open_]  # who may not sign it
            kept_off = [(g, why) for g, why in kept_off if why]
            open_ = [g for g in open_ if g not in [k for k, _ in kept_off]]
            off = "".join(f"<p class='muted'>You do not sign it “{e(g['meaning'])}”: {e(why)}.</p>"
                          for g, why in kept_off)
            if not open_:
                need = "; ".join(f'“{g["meaning"]}”' + (f' by {" or ".join(g["roles"])}' if g["roles"] else "")
                                 + (f' while {" or ".join(g["states"])}' if g["states"] else "") for g in rt.signatures)
                out.append(off or f"<p class='muted'>You cannot sign it now. It is signed: {e(need)}.</p>")
                return "".join(out)
            out.append(off)
            choice = "".join(
                f'<label class="radio"><input type="radio" class="opt-input" name="meaning" value="{e(g["meaning"])}" required'
                f'{" checked" if len(open_) == 1 or kept.get("meaning") == g["meaning"] else ""}> “{e(g["meaning"])}”'
                + (f' <small>moves it to {e(g["moves_to"])}</small>' if g.get("moves_to") else "")
                + "</label>" for g in open_)
            meaning = f'<fieldset class="choices options"><legend>What your signature means</legend>{choice}</fieldset>'
        else:
            meaning = ('<p class="muted">This kind of record has no set signatures. You may sign it with a meaning '
                       'of your own; it is recorded and bound to this version, and it starts no work.</p>'
                       '<label>What your signature means *<input name="meaning" required value="'
                       + e(str(kept.get("meaning", ""))) + '"></label>')
        err = (f'<div class="error" role="alert">{self.refusal_html(error, "Not signed: ")}<p>What you typed is kept '
               f'below.</p></div>' if error is not None else "")
        out.append(f'<h2>Sign this version</h2>{err}<form method="post" action="/records/{e(rt.id)}/{e(rec["id"])}/sign" '
                   f'class="card stack"><input type="hidden" name="seen" value="{hub._record_digest(rec)}">{meaning}<label>Comment<textarea name="comment" rows="2">{e(str(kept.get("comment", "")))}</textarea></label>'
                   f'<p class="sign">Signing is your electronic signature. It covers this version of the record; if the '
                   f'record changes, the signature stays but no longer covers it.</p>{self._sign_prompt(me)}'
                   f'<button class="primary">Sign</button></form>')
        return "".join(out)

    def hand_links_html(self, me, rt, ref: str, url: str, may: bool) -> str:
        """The links a person makes by hand on this record (its type's ``[[link]]``): each, with what it links to,
        a Link button while there is room for another, and Unlink on each."""
        if not rt.links:
            return ""
        have = self.hub.hand_links(me, ref)
        rows = []
        for x in rt.links:
            now = have.get(x["rel"], [])
            add = (f' <a class="btn secondary small" href="{url}/link?rel={e(urllib.parse.quote(x["rel"]))}" '
                   f'data-modal>Link {e(a_an(self._link_noun(x)))}</a>'
                   if may and (x["many"] or not now) else "")
            items = "".join(
                f'<li>{self.record_link(to)}'
                + (f'<form method="post" action="{url}/unlink" class="inline">'
                   f'<input type="hidden" name="rel" value="{e(x["rel"])}"><input type="hidden" name="to" value="{e(to)}">'
                   f'<button class="subtle small" aria-label="Unlink this from {e(x["label"].lower())}">'
                   f'Unlink</button></form>' if may else "") + "</li>" for to in now)
            rows.append(f'<div class="hand-link"><h3>{e(x["label"])}{add}</h3>'
                        + (f'<ul class="plain">{items}</ul>' if items else '<p class="muted small">None linked yet.</p>')
                        + (f'<p class="muted small">{e(x["help"])}</p>' if x.get("help") and may and not now else "")
                        + "</div>")
        return f'<section class="hand-links" id="links"><h2>Links</h2>{"".join(rows)}</section>'

    def _link_noun(self, x) -> str:
        """What a link links to, as a noun: its one type's label, or "record" for several."""
        kinds = self.hub.concrete(x["to"])
        rt = self.hub.record_type(kinds[0]) if len(kinds) == 1 else None
        return self._lower(rt.label) if rt else "record"

    def _link_choices(self, me, rt, ref: str, x) -> list[tuple[str, str]]:
        """What a link may point at, for its picker: records of its types the member may read; for a part, those of
        the same owner (a referral's results are its patient's)."""
        hub = self.hub
        owner = hub.owner_of(hub.records.read(*ref.split("/", 1)) or {})
        taken = set(hub.hand_links(me, ref).get(x["rel"], []))
        out = []
        for t in hub.concrete(x["to"]):
            ort = hub.record_type(t)
            if not ort or not self._may_read(me, t):
                continue
            if owner:
                refs = [r["from_ref"] for r in hub.db.links.find(
                    {"to_ref": owner, "from_ref": {"$regex": f"^{re.escape(t)}/"}}, fields=["from_ref"])]
                recs = hub.within_reach(me, [r for r in (hub.records.read(*r.split("/", 1))
                                                         for r in dict.fromkeys(refs)) if r])
            else:
                recs = hub.records.search(t, limit=PICK, **hub._reach_arg(me, [t]))
            for r in recs:
                key = f"{t}/{r['id']}"
                if key != ref and key not in taken:
                    out.append((key, f"{ort.label}: {hub.labelled(r)}"))
        return out[:PICK * 2]

    def page_link(self, req, rtype, rid, kept: dict | None = None, error: Exception | None = None):
        """Link this record to another, by one of the links its type allows."""
        me, hub = req["me"], self.hub
        ref = f"{rtype}/{rid}"
        rt = hub.record_type(rtype)
        if not rt:
            raise Invalid(f"there is no record type {rtype}")
        rec = hub.read_record(me, ref)
        k = kept or {}
        rel = str(k.get("rel") or req["query"].get("rel") or "")
        x = next((x for x in rt.links if x["rel"] == rel), None)
        if x is None:
            raise Invalid(f"{a_an(schema.mid_sentence(rt.label))} has no link {rel!r} made by hand")
        url = e(self.record_href(ref)) if rt.part_of else f"/records/{e(rtype)}/{e(rid)}"
        err = ""
        if error is not None:
            err = f'<div class="flash error" role="alert">{self.refusal_html(error)}</div>'
        choices = self._link_choices(me, rt, ref, x)
        cur = str(k.get("to") or "")
        if choices:
            opts = "".join(f'<option value="{e(v)}"{" selected" if v == cur else ""}>{e(lbl)}</option>'
                           for v, lbl in choices)
            pick = (f'<label>{e(x["label"])} <select name="to" required><option value=""></option>{opts}</select>'
                    + (f'<small class="muted">{e(x["help"])}</small>' if x.get("help") else "") + "</label>")
        else:
            pick = (f'<p class="muted">There is nothing to link yet: no {e(self._link_noun(x))} '
                    f'{"of the same " + e(hub.subject_word(hub.subject_of(rec))) if hub.owner_of(rec) else ""} you may read.</p>'
                    f'<label>Or its address (Type/id) <input name="to" value="{e(cur)}" required '
                    f'pattern="[A-Za-z]\\w*/[\\w.-]+"></label>')
        noun = self._link_noun(x)
        body = (f'<div data-modal-body>{err}<form method="post" action="{url}/link" class="card stack" id="link">'
                f'<p class="muted">{e(hub.short_title(rec))}</p>'
                f'<input type="hidden" name="rel" value="{e(rel)}">{pick}'
                f'<div class="filters"><button class="primary">Link</button>'
                f'<a class="btn secondary" href="{url}" data-modal-close>Cancel</a></div></form></div>')
        return self.layout(req, f"Link {a_an(noun)}", body,
                           crumbs=[(self.record_href(ref), hub.short_title(rec)), (None, f"Link {a_an(noun)}")])

    def post_link(self, req, rtype, rid, verb):
        from .server import Rendered
        me = req["me"]
        f = {k: (v[0] if isinstance(v, list) else v) for k, v in self.form(req).items()}
        ref = f"{rtype}/{rid}"
        rel, to = str(f.get("rel") or ""), str(f.get("to") or "").strip()
        try:
            (self.hub.link if verb == "link" else self.hub.unlink)(me, ref, rel, to)
        except (Denied, Invalid) as exc:
            if verb == "unlink":
                raise
            raise Rendered(403 if isinstance(exc, Denied) else 422,
                           self.page_link({**req, "query": {}}, rtype, rid, kept=f, error=exc)) from None
        raise self._redirect(self.record_href(ref) + "#links")

    def _links_panel(self, me, rt, rec, ref) -> str:
        out = []
        # each named the way the reader knows it: the field that holds it ("Referred by"), never its key or rel
        outgoing = [(f.get("label") or self.human(f["name"]), r) for f in rt.references
                    for v in schema.get(rec, f["path"]) for item in (v if isinstance(v, list) else [v])
                    for r in [schema.ref_of(item)] if r]
        outgoing += [(self.human(rel), to) for rel, to in self.hub.mention_links(rt, rec)]
        if outgoing:
            out.append("<h2>This record points at</h2><ul class='plain'>" + "".join(
                f"<li><span class='muted'>{e(rel)}</span> {self.record_link(to)}</li>" for rel, to in outgoing) + "</ul>")
        incoming = self.hub.linked(me, ref)
        if incoming:
            out.append("<h2>Records that point here</h2><ul class='plain'>" + "".join(
                f"<li>{self.record_link(x['ref'])} <span class='muted'>{e(self.human(x['rel']).lower())}</span></li>"
                for x in incoming) + "</ul>")
        return "".join(out) or "<p class='muted'>Nothing links to or from this record.</p>"

    def _history_panel(self, me, rt, ref) -> str:
        """Its history nested by stage (``JourneyPages._journey_html`` over ``Hub.record_journey``): where it has
        been, the work done in each stage and by whom, and each move with what it ran; what the member may not read
        is one quiet line. Each version, in detail, is folded below."""
        versions = keep.framed_history(self.hub, me, ref, self.hub.record_history(me, ref))  # an agent: framed
        url = e(self.record_href(ref)) if rt.part_of else f"/records/{e(ref)}"
        out = self._journey_html(me, rt, ref, url)
        out += (f'<details class="tl-versions"><summary>Each version, in detail</summary>'
                f'{self._history_in_words(me, rt, ref, versions)}</details>')
        if self.hub.is_policy_owner(me):  # the privacy officer answers "who looked at my chart?"
            seen = self.hub.views_of(me, ref)
            vrows = "".join(f'<tr><td>{self.who(v["actor"])}</td><td>{self._how((v.get("data") or {}).get("how"), me)}</td>'
                            f'<td class="muted">{self._at(v["at"])}</td></tr>' for v in seen)
            out += ("<h3>Who viewed it</h3>" + (f"<div class='tablewrap'><table><tr><th scope='col'>Who</th>"
                    f"<th scope='col'>How</th><th scope='col'>When</th></tr>{vrows}</table></div>" if vrows
                    else "<p class='muted'>No one has viewed it.</p>"))
        return out

    def page_move(self, req, rtype, rid):
        """A transition screen: what a move asks for (its fields, a comment, a signature) before the record moves."""
        me, hub = req["me"], self.hub
        rt = hub.record_type(rtype)
        if not rt or not rt.lifecycle:
            raise Invalid(f"a {rtype} has no lifecycle")
        rec = keep.framed_for(hub, me, hub.read_record(me, f"{rtype}/{rid}"))
        return self._move_page(req, rt, rec, req["query"].get("to", ""),
                               back=self.safe_back(req["query"].get("_back")))

    def _move_page(self, req, rt, rec, to: str, *, form: dict | None = None, problem="", back: str = ""):
        """The screen of the move to ``to`` (``Hub.transition_screen``): the fields it asks for with what they hold
        now (what was typed, after a refusal), the required ones marked, a comment, and for a signed move the meaning
        signed with a confirmation. A move the member may not make says why, and has no form."""
        me, hub = req["me"], self.hub
        ref = f"{rt.id}/{rec['id']}"
        rt = hub.type_for(rt, rec)  # the moves of the workflow this record follows
        url = f"/records/{e(rt.id)}/{e(rec['id'])}"
        screen = hub.transition_screen(me, ref)
        m = next((x for x in screen["may"] if x["to"] == to), None)
        part = self.owner_crumbs(me, rt, rec)  # a part (a visit) sits under its owner (the patient)
        crumbs = ([*part[:-1], (self.record_href(ref), hub.short_title(rec))] if part else
                  [("/records", "Records"), (f"/records/{rt.id}", rt.plural), (self.record_href(ref), hub.short_title(rec))])
        here = self._state_loz(screen["state"], rt)
        if m is None:
            no = next((x for x in screen["may_not"] if x["to"] == to), None)
            if no is None:
                raise Invalid(f"{a_an(schema.mid_sentence(rt.label))} does not move to {rt.state_label(to).lower()} from "
                              f"{rt.state_label(screen['state']).lower()}")
            # refused: it reads "Can't release 3.0" (the move's one word and the record), then why, said once; a move
            # of several words ("Send for review") keeps the record to the line below
            said = str(problem) == no["why"]
            lead = no["label"][:1].lower() + no["label"][1:]
            heading = f"Can't {lead}" + (f" {hub.short_title(rec)}" if " " not in no["label"].strip() else "")
            why = no["why"][:1].upper() + no["why"][1:]
            body = (f'<div data-modal-body>' + (f'<div class="flash error" role="alert">{self.refusal_html(problem)}'
                                                 f'</div>' if problem and not said else "")
                    + f'<div class="flash error" role="alert"><p>{e(why)}{"" if why[-1:] in ".!?" else "."}</p></div>'
                    f'<p>{e(hub.short_title(rec))} is {here}.</p>'
                    f'<div class="filters"><a class="btn secondary" '
                    f'href="{e(back or url)}" data-modal-close>Back</a></div></div>')
            return self.layout(req, heading, body, crumbs=crumbs + [(None, heading)])
        t = rt.transition(screen["state"], to)
        names = [a["name"] for a in m["asks"]]
        shown = rec
        if form is not None:  # after a refusal: what the member typed, not what is saved
            shown = self._typed(rt, form, before=rec, only=names)
        else:  # a date the move starts at today (``today``), while the record holds none: the mover may change it
            for n in (t or {}).get("today", []):
                if schema.first(rec, rt.field(n)["path"]) in (None, ""):
                    shown = schema.place(shown, rt.field(n), hub.engine.now().date().isoformat())
        editable = {f["name"] for f in self._editable(rt, moves=True)}
        inputs = "".join(self._input({**rt.field(a["name"]), "required": a["required"]}, shown, me)
                         for a in m["asks"] if a["name"] in editable)  # in the transition's order
        asked = {a["label"] for a in m["asks"]}
        unasked = [lbl for lbl in m["requires"] if lbl not in asked]
        need = (f'<p class="muted">It needs {e(", ".join(unasked))} filled in first.</p>' if unasked else "")
        typed = (form or {}).get("_comment", "")
        typed = typed if isinstance(typed, str) else ""
        comment = ""
        if m["comment"] or m["sign"]:
            comment = (f'<label>Comment<textarea name="_comment" rows="3">{e(typed)}</textarea>'
                       f'<small>Kept with the move in the record\'s history.</small></label>')
        sign = ""
        if m["sign"]:
            raw = hub.records.read(rt.id, rec["id"]) or rec
            ticked = " checked" if (form or {}).get("_sign_ok") else ""
            sign = (f'<div class="sign-move"><p class="sign">Moving it is your electronic signature: '
                    f'<b>“{e(m["sign"])}”</b>, over this {e(schema.mid_sentence(rt.label))} as it is now. If it changes before you '
                    f'move it, you are asked to read it again.</p>'
                    f'<label class="check"><input type="checkbox" name="_sign_ok" value="1" required{ticked}> '
                    f'I have read it, and I sign it “{e(m["sign"])}”</label>{self._sign_prompt(me)}'
                    f'<input type="hidden" name="_seen" value="{e(hub._record_digest(raw))}"></div>')
        err = f'<div class="flash error" role="alert">{self.refusal_html(problem)}</div>' if problem else ""
        ver = e(str((rec.get("meta") or {}).get("versionId", "")))
        said = self.move_confirm(rt, t, rec) if t else ""  # what follows the move, as the type says it
        does = (f'<p class="muted">This is the step “{e(m["does"])}”.</p>' if m.get("does") else "")
        body = (f'<div data-modal-body>{err}<p>{e(hub.short_title(rec))}: from {here} to '
                f'{self._state_loz(to, rt)}.</p>{does}'
                + (f'<p class="move-follows">{e(said)}</p>' if said else "") +
                f'<form method="post" action="{url}/move" class="card stack">'
                f'<input type="hidden" name="to" value="{e(to)}"><input type="hidden" name="_version" '
                f'value="{ver}"><input type="hidden" name="_screen" value="1">'
                + (f'<input type="hidden" name="_back" value="{e(back)}">' if back else "")
                + f'{self._req_note(inputs)}{need}{inputs}{self._assign_selects(m.get("assign") or [], form or {})}{comment}{sign}<div class="filters">'
                f'<button class="primary">{e(m["label"])}</button>'
                f'<a class="btn secondary" href="{e(back or url)}" data-modal-close>Cancel</a></div>'
                f'</form></div>')
        return self.layout(req, m["label"], body, crumbs=crumbs + [(None, m["label"])])

    def post_record(self, req, rtype, rid, verb):
        me, hub = req["me"], self.hub
        ref = f"{rtype}/{rid}"
        rt = hub.record_type(rtype)
        if not rt:
            raise Invalid(f"there is no record type {rtype}")
        f = self.form(req)
        if verb == "edit":
            before = hub.read_record(me, ref)
            try:
                changes = self._from_form(rt, f, partial=True, before=before, op="edit")
                if changes:
                    hub.update_record(me, ref, changes, expected_version=f.get("_version") or None)
            except Invalid as exc:  # the form again, saying why, with everything typed kept
                from .server import Rendered
                typed = self._typed(rt, f, op="edit", before=before)
                page = self.page_record({**req, "query": {"edit": "1"}}, rtype, rid, kept={"_typed": typed},
                                        error=exc)
                raise Rendered(422, page) from None
            raise self._redirect(f"/records/{rtype}/{rid}")
        if verb == "move":
            return self._post_move(req, rt, ref, f)
        try:
            self._confirm_signer(req, f)
            hub.sign_record(me, ref, f.get("meaning", ""), f.get("comment", ""), seen=f.get("seen") or "-")
        except (Denied, Invalid) as exc:  # the signatures tab again, saying why, with the meaning and comment kept
            from .server import Rendered
            kept = {k: v for k, v in f.items() if k in ("meaning", "comment")}
            page = self.page_record({**req, "query": {"tab": "signatures"}}, rtype, rid, kept=kept, error=exc)
            raise Rendered(403 if isinstance(exc, Denied) else 422, page) from None
        raise self._redirect(f"/records/{rtype}/{rid}?tab=signatures")

    def _post_move(self, req, rt, ref: str, f: dict):
        """A move from the record's page, its transition screen or a board (``Hub.move_record``): the values its
        screen asked for by field name, its comment and, for a signed move, the mover's signature over what they read.
        Refused, it says why where it was asked: on its screen with what was typed kept, on the board, or at the top of
        the record's page."""
        from .server import Rendered
        me, hub = req["me"], self.hub
        rtype, _, rid = ref.partition("/")
        if not rt.lifecycle:
            raise Invalid(f"{a_an(schema.mid_sentence(rt.label))} has no lifecycle")
        rec = hub.read_record(me, ref)
        rt = hub.type_for(rt, rec)  # the moves of the workflow this record follows
        st, to = schema.first(rec, rt.lifecycle["path"]), f.get("to", "")
        t = rt.transition(st, to)
        asked = t["asks"] if t else []
        needed = hub.move_assignments(ref, to, me) if t else []  # who does the work it sets going: chosen on its screen
        screened = bool(t and (asked or t["comment"] or t.get("sign") or t["requires"] or needed))
        back = self.safe_back(f.get("_back"))  # from a board: back to it
        if f.get("_ask") and t and t["by"] == "workflow":  # a board's Move to… for an edge: the dialog of its step
            edge = self._edge_moves(rt, hub.records.read(rtype, rid) or rec, me, back).get(to)
            if edge:
                raise self._redirect(edge["href"])
        if f.get("_ask") and screened and t["by"] != "workflow":
            # a board's Move to…: a move that asks for something shows its screen first
            q = urllib.parse.urlencode({"to": to, **({"_back": back} if back else {})})
            raise self._redirect(f"/records/{rtype}/{rid}/move?{q}")
        try:
            if t:  # a move this member may not make is refused for that, before anything asked of them
                no = next((x for x in hub.transition_screen(me, ref)["may_not"] if x["to"] == to), None)
                if no:
                    raise Denied(no["why"])
            values = {}
            if asked:
                changes = self._from_form(rt, f, partial=True, before=rec, only=asked)
                merged = {**rec, **changes}
                for n in asked:
                    fd = rt.field(n)
                    if fd and fd["path"].split(".")[0] in changes:
                        values[n] = schema.first(merged, fd["path"])
            signature = None
            if t and t.get("sign"):
                if not f.get("_sign_ok"):
                    raise Invalid(f"tick that you have read it and sign it {t['sign']!r}")
                self._confirm_signer(req, f)
                signature = {"meaning": t["sign"], "comment": str(f.get("_comment") or ""),
                             "seen": f.get("_seen") or None}
            assign = {k[len("assign:"):]: (v[-1] if isinstance(v, list) else v) for k, v in f.items()
                      if k.startswith("assign:")}
            hub.move_record(me, ref, to, values, signature,
                            comment=(f.get("_comment") or None) if t and t["comment"] else None,
                            expected_version=f.get("_version") or None, assign=assign, assign_required=True)
        except (Denied, Invalid) as exc:
            code = 409 if isinstance(exc, Conflict) else 403 if isinstance(exc, Denied) else 422
            if f.get("_screen") or screened:  # the move's screen again, saying why, typed kept
                raise Rendered(code, self._move_page(req, rt, rec, to, form=f, problem=exc, back=back)) from None
            if back:  # from a board: why, in the dialog, the card back where it was
                raise self.refused_move(req, hub.title(rec), exc, back) from None
            page = self.page_record({**req, "query": {}, "_work": {"error": exc}}, rtype, rid)
            raise Rendered(code, page) from None
        raise self._redirect(back or f"{self.record_href(ref)}")

    def post_place(self, req, rtype, rid):
        """A row dragged to a place in a manual order (``Hub.place_record``): beside the records it was dropped
        between (``after``, ``before``), in the section it was dropped in (``sections`` and ``section``). Refused,
        it says why in the dialog over the page it was dragged on (``_back``), or at the top of the record's page."""
        from .server import Rendered
        me, hub = req["me"], self.hub
        ref = f"{rtype}/{rid}"
        if not hub.record_type(rtype):
            raise Invalid(f"there is no record type {rtype}")
        f = self.form(req)
        back = self.safe_back(f.get("_back"))
        try:
            hub.place_record(me, ref, after=f.get("after") or None, before=f.get("before") or None,
                             rank=f.get("rank") or None, sections=f.get("sections") if "sections" in f else None,
                             section=f.get("section") or "", expected_version=f.get("_version") or None,
                             list_of=(f.get("view"), int(f.get("widget") or 0), f.get("of") or "")
                             if f.get("view") else None)
        except (Denied, Invalid) as exc:
            code = 409 if isinstance(exc, Conflict) else 403 if isinstance(exc, Denied) else 422
            if back:  # from a list or board: why, in the dialog, the row back where it was
                body = (f'<div data-modal-body><div class="flash error" role="alert">'
                        f'{self.refusal_html(exc, "It was not placed: ")}</div><p><a class="btn secondary" '
                        f'href="{e(back)}" data-modal-close>Back</a></p></div>')
                raise Rendered(code, self.layout(req, "Not placed", body)) from None
            raise Rendered(code, self.page_record({**req, "query": {}, "_work": {"error": exc}}, rtype, rid)) from None
        raise self._redirect(back or self.record_href(ref))

    def post_attach(self, req, rtype, rid):
        """A file from the record page: kept in the hub, then put in the record's attachment field (a list field
        gets one more)."""
        me, hub = req["me"], self.hub
        ref = f"{rtype}/{rid}"
        rt = hub.record_type(rtype)
        if not rt:
            raise Invalid(f"there is no record type {rtype}")
        form = multipart(req)
        f = rt.field(str(form.get("field") or "")) if form.get("field") else None
        if not f or f["type"] != "attachment" or not SIMPLE.fullmatch(f["path"]):
            raise Invalid("pick the field to attach the file to")
        if not isinstance(form.get("file"), tuple) or not form["file"][2]:
            raise Invalid("choose a file to attach")
        name, ctype, data = form["file"]
        att = hub.add_file(me, rtype, data, name, ctype)
        before = hub.read_record(me, ref)
        path = f["path"].removesuffix(".*")
        now = before.get(path)
        value = ([*now, att] if isinstance(now, list) else [att]) if f["path"].endswith(".*") else att
        hub.update_record(me, ref, {path: value}, expected_version=form.get("_version") or None)
        raise self._redirect(f"/records/{rtype}/{rid}")

    def get_file(self, req, rtype, rid, blob):
        data, meta = self.hub.read_file(req["me"], f"{rtype}/{rid}", blob)
        return file_response(data, meta)

    def api_add_file(self, req, rtype):
        """The file is the request body; its name in ``X-Filename`` (URL-encoded) and its type in Content-Type.
        Returns the attachment to put in a record's attachment field."""
        h = req.get("headers") or {}
        return self.hub.add_file(req["me"], rtype, req["body"] or b"",
                                 urllib.parse.unquote(h.get("x-filename", "")), h.get("content-type", ""))

    # ------------------------------------------------------------------------------------------ API
    def api_signatures(self, req, rtype, rid):
        """The signatures, and ``seen``: what a new signature on the record as it is now would cover."""
        ref = f"{rtype}/{rid}"
        return {"signatures": self.hub.signatures(req["me"], ref), "seen": self.hub.record_digest(req["me"], ref)}

    def api_sign(self, req, rtype, rid):
        d = self.body_json(req)
        self._confirm_signer(req, d)
        return self.hub.sign_record(req["me"], f"{rtype}/{rid}", d.get("meaning", ""), d.get("comment", ""),
                                    seen=d.get("seen") or "-")

    def api_history(self, req, rtype, rid):
        from .. import keep  # an agent is given the versions' kept text framed, as the record's own is
        return keep.framed_history(self.hub, req["me"], f"{rtype}/{rid}", self.hub.record_history(req["me"], f"{rtype}/{rid}"))

    # ------------------------------------------------------------------------------------------ views
    def page_view(self, req, vid):
        """A view or dashboard the practice defined: each widget computed for the member looking at it."""
        from ..hub import NotFound
        me, hub = req["me"], self.hub
        v = hub.view(vid)
        if v is None:
            raise NotFound(f"there is no view {vid}")
        why = hub.view_refusal(me, v)  # its roles keep it from others by its address too, not only in the sidebar
        if why:
            raise Denied(why)
        out = [f"<p class='muted'>{e(v.summary)}</p>"] if v.summary else []
        if v.of:  # a view of one record: which one, and over what days
            out.append(self.view_of_html(req, me, v, req["query"].get("of") or None))
        else:
            out.append(self.view_widgets(req, me, v))
        owner = me["kind"] == "person" and hub.is_policy_owner(me)
        tree = next((w.get("type") for w in v.widgets if w.get("kind") == "tree"), None) if hasattr(v, "widgets") else None
        return self.layout(req, v.title, "".join(out), subnav=self.navigator(me, tree) if tree else "",
                           actions=f'<a class="btn" href="/define/views/{e(vid)}">Change this view</a>' if owner and not v.generated else "")

    def view_of_html(self, req, me, v, ref: str | None, *, keep: dict | None = None) -> str:
        """A view of one record over a period: on the record's page (``keep``: what its address keeps, the tab),
        its period to choose; on its own page, the record too (one of those the member reads)."""
        from .. import views as viewmod
        q = req["query"]
        vt = self.hub.record_type(v.of)
        label = vt.label if vt else v.of
        ctx, problem = None, ""
        try:
            ctx = viewmod.context(self.hub, me, v, ref, q.get("from") or None, q.get("through") or None)
        except (ValueError, Denied) as exc:
            problem = str(exc)
        fields = [f'<input type="hidden" name="{e(k)}" value="{e(x)}">' for k, x in (keep or {}).items()]
        if keep is None and self.hub.may_read(me, v.of):
            recs = self.hub.search_records(me, v.of, limit=200)
            opts = "".join(f'<option value="{e(r["resourceType"])}/{e(r["id"])}"'
                           + (" selected" if ctx and ctx.get("ref") == f"{r['resourceType']}/{r['id']}" else "")
                           + f">{e(self.hub.short_title(r))}</option>" for r in recs)
            fields.append(f'<label>{e(label)} <select name="of" required><option value="">Choose…</option>{opts}'
                          f'</select></label>')
        elif keep is None:
            return f"<p class='muted'>This view is of one {e(label.lower())}, and you may not read them.</p>"
        per = (ctx or {}).get("period") or {}
        if v.period:
            day = {k: per.get(k) or q.get(k, "") for k in ("from", "through")}
            fields.append(f'<label>From <input type="date" name="from" value="{e(day["from"])}"></label>'
                          f'<label>Through <input type="date" name="through" value="{e(day["through"])}"></label>')
        form = (f'<form method="get" class="filters view-of" aria-label="What the view is of">{"".join(fields)}'
                f'<button class="secondary">Show</button></form>') if v.period or keep is None else ""
        flash = f'<div class="flash error" role="alert"><p>{e(problem)}</p></div>' if problem else ""
        if ctx is None or not ctx.get("of"):
            return form + flash + (f"<p class='muted'>Choose {e(a_an(label.lower()))} to see it.</p>" if not problem
                                   else "")
        return form + flash + self.view_widgets(req, me, v, ctx=ctx)

    def view_widgets(self, req, me, v, *, live: bool = True, ctx: dict | None = None) -> str:
        """A view's widgets, computed for this member: on its grid when it has one (a widget without a place goes
        below, in order), else one after another. ``live=False`` (the editor's preview): nothing in it moves records.
        ``ctx``: a view of one record over a period (``views.context``)."""
        from .. import views as viewmod
        computed = viewmod.compute(self.hub, me, v, ctx, viewmod.quick_chosen(req["query"], v) if live else None)
        if not any(w.get("grid") for w in computed):
            return "".join(self.view_widget(req, me, w, v.title, live=live) for w in computed)
        cells, spots = [], viewmod.placed(computed)
        # a widget's rows only place it: the grid has a row between each two edges (a widget's top or bottom), none
        # that nothing starts or ends at, so a view that asks for more rows than its widgets fill leaves no gap
        edges = {n: i for i, n in enumerate(sorted({g["y"] for g in spots} | {g["y"] + g["h"] for g in spots}))}
        for w, g in sorted(zip(computed, spots), key=lambda p: (p[1]["y"], p[1]["x"])):
            top, bottom = edges[g["y"]], edges[g["y"] + g["h"]]
            cells.append(f'<div class="dash-cell k-{e(w["kind"])}" style="grid-column:{g["x"] + 1}/span {g["w"]};'
                         f'grid-row:{top + 1}/span {bottom - top}">{self.view_widget(req, me, w, v.title, live=live)}</div>')
        return f'<div class="dash-grid">{"".join(cells)}</div>'

    def view_widget(self, req, me, w, fallback: str = "", *, live: bool = True) -> str:
        """One computed widget (``views.compute``) as HTML."""
        from .. import views as viewmod
        hub = self.hub
        head = f"<h2>{e(w['title'] or fallback)} <span class='badge'>{e(str(w.get('measured') or w['total']))}</span></h2>"
        if w["note"]:
            return f"<div class='section'>{head}<p class='muted'>Not shown: {e(w['note'])}.</p></div>"
        if w["kind"] == "links":
            items = "".join(f'<li><a href="{e(x["href"])}"' + (' rel="noopener noreferrer" target="_blank"'
                                                               if x["href"].startswith("https://") else "")
                            + f'>{e(x["label"])}</a></li>' for x in w["links"])
            return f"<div class='section'><h2>{e(w['title'] or fallback)}</h2><ul class='dash-links'>{items}</ul></div>"
        if w["kind"] == "tree":
            cols = self._tree_columns(w)
            items = "".join(
                f'<li style="--depth:{d}">{self._key_tag(w, r)}<a href="{e(self._view_href(w, r))}"'
                f'{self._tree_tip(r) if w.get("every_kind") else ""}>{keep_dates(hub.title(r))}</a>'
                f'{self._kind_badge(w["type"], r) if w.get("every_kind") else ""}'
                + (' <span class="tree-cs">' + "".join(
                    f'<span class="tree-c{"" if cell else " none"}"><span class="vh">{e(c["label"])}: </span>{cell}</span> '
                    for c, cell in ((c, self._tree_cell(w, r, c)) for c in cols)) + "</span>" if cols else "")
                + "</li>" for d, r in w["tree"])
            heads = ("<li class='tree-head' aria-hidden='true'><span>Name</span>"  # the columns, said once above them
                     + "".join(f"<span class='tree-c'>{e(c['label'])}</span>" for c in cols) + "</li>") if cols else ""
            said = f"<p class='muted dash-aside'>{e(w['aside'][0].upper() + w['aside'][1:])}.</p>" if w.get("aside") else ""
            return f"<div class='section'>{head}{self._view_add(me, w)}" + (
                f"<ul class='tree{' cols' if cols else ''}'>{heads}{items}</ul>" if items else self._view_empty(w)) \
                + said + "</div>"
        if w["kind"] == "timeline":
            from .timeline import draw
            return (f"<div class='section'>{head}" + draw(
                w["bars"], hub.engine.now().date(), title=w["title"] or fallback, href=self.record_href,
                grouped=bool(w.get("group_by")), undated=w["undated"], cut=w["cut"], limit=w["limit"]) + "</div>")
        aside = f"<p class='muted dash-aside'>{e(w['aside'][0].upper() + w['aside'][1:])}.</p>" if w.get("aside") else ""
        if w["kind"] == "count":
            stat = w["stat"] if w.get("computed") else w["total"]
            return f"<div class='section card'><h2>{e(w['title'])}</h2><p class='stat'>{e(str(stat))}</p>{aside}</div>"
        if w["kind"] == "line":
            from .charts import line_chart
            return f"<div class='section'>{head}{line_chart(w['line'] or {}, w['title'] or fallback)}{aside}</div>"
        if w["kind"] == "history":
            from .charts import history_chart
            return f"<div class='section'>{head}{history_chart(w.get('history') or {}, w['title'] or fallback)}{aside}</div>"
        if w["kind"] == "chart":
            texts = w.get("texts") or {}
            size = {k: abs(float(decimals.number(n) or 0)) for k, n in w["counts"].items()}
            top = max(size.values(), default=0) or 1
            srt = hub.record_type(w["type"]) if w["source"] == "records" and w.get("type") and w.get("groups") else None
            lifecycle = bool(srt and srt.lifecycle and w["group_by"] in (srt.lifecycle["path"],
                                                                         srt.lifecycle.get("field")))
            named = (lambda k: self._state_words(srt, k)) if lifecycle else (  # a state or a choice in its words
                (lambda k: self._group_words(srt, w, k)) if srt is not None else str)
            counts = w["counts"]
            lrt = srt or (hub.record_type(w["type"]) if w["source"] == "records" and w.get("type") else None)
            if lrt and lrt.lifecycle and w["group_by"] in (lrt.lifecycle["path"], lrt.lifecycle.get("field")):
                # its states in the lifecycle's order, whether counted (by code) or worked out (in words)
                rank = {x: i for i, s in enumerate(lrt.states()) for x in (s, lrt.state_label(s))}
                counts = dict(sorted(counts.items(), key=lambda kv: rank.get(kv[0], len(rank))))
            else:
                lrt = None
            if w.get("stack"):
                return (f"<div class='section'>{head}"
                        + self._stack_bar(w, lrt, counts, named, w["title"] or fallback)
                        + aside + "</div>")
            bars = "".join(f"<tr><th scope='row'>{e(named(k))}</th><td><div class='bar-row'><span class='bar-track'>"
                           f"<span class='bar' style='width:{max(4, int(100 * size[k] / top)) if size[k] else 0}%'>"
                           f"</span></span><span class='bar-n'>{e(str(texts.get(k, n)))}</span></div></td></tr>"
                           for k, n in counts.items())
            return (f"<div class='section'>{head}" + (f"<table class='chart'><tbody>{bars}</tbody></table>" if bars
                                                      else self._view_empty(w)) + aside + "</div>")
        if w["kind"] == "board" and w.get("lanes_of"):  # lanes: one board for each value of a field, none last
            return self._view_lanes(req, me, w, fallback, live=live)
        if w["kind"] == "board":
            groups, counts = w["groups"], w["counts"]
            moving = self._board_moves(me, w) if live else None
            srt = hub.record_type(w["type"]) if w["source"] == "records" and w.get("type") else None
            groups, counts = self._board_order(groups, counts, moving, w.get("reach"))
            back = self.here(req)
            lifecycle = bool(srt and srt.lifecycle and w["group_by"] in (srt.lifecycle["path"],
                                                                         srt.lifecycle.get("field")))
            named = (lambda k: self._state_words(srt, k)) if lifecycle else (lambda k: self._group_words(srt, w, k))
            placing = bool(live and w.get("rank") and srt and self._may_write(me, srt.id))  # in manual order
            cols = "".join(self._board_column(c, named, w, moving, back, me, placing)
                           for c in viewmod.board_columns(w.get("board_columns") or [], groups, counts,
                                                          w.get("reach")))
            ranked = (" data-ranked='" + e(json.dumps({"kind": "board", "rank": w["rank"]})) + "'") if placing else ""
            return (f"<div class='section'>{head}{self._view_add(me, w)}{self._quick_chips(req, w)}"
                    f"<div class='board'{ranked}>{cols or self._view_empty(w)}</div></div>")
        from ..views import shown_columns
        cols = shown_columns(w)  # its own, else what names each row (work: the step, its record, who holds it)
        if w["kind"] == "list" and w.get("rank"):
            return self._ranked_list(me, w, head, cols, live)
        if w["kind"] == "list":
            items = "".join(
                f'<li>{self._view_cell(w, r, cols[0], True, tag=True)}'
                + "".join(f' <span class="muted">{keep_dates(self._cell_words(x))}</span>' for x in
                          (w["value"](r, c["path"]) for c in cols[1:]) if x not in (None, ""))
                + "</li>" for r in w["rows"])
            return f"<div class='section'>{head}{self._view_add(me, w)}" + (
                f"<ul class='dash-list'>{items}</ul>" if items else self._view_empty(w)) + "</div>"
        keyed = w["source"] == "records" and any(hub.key_shown(r) for r in w["rows"])  # a Key column, as a list has
        heads = ("<th scope='col'>Key</th>" if keyed else "") + "".join(
            f"<th scope='col'>{e(c['label'])}</th>" for c in cols)
        body = "".join("<tr>" + (f'<td class="key">{e(hub.key_shown(r))}</td>' if keyed else "") + "".join(
            f"<td>{self._view_cell(w, r, c, i == 0)}</td>" for i, c in enumerate(cols)) + "</tr>"
            for r in w["rows"])
        return f"<div class='section'>{head}{self._view_add(me, w)}" + (
            f"<div class='tablewrap'><table><thead><tr>{heads}</tr></thead><tbody>{body}</tbody></table></div>"
            if w["rows"] else self._view_empty(w)) + "</div>"

    @staticmethod
    def _view_empty(w) -> str:
        """What a widget with nothing to show says: its own words (``empty``), else "Nothing yet."."""
        return f"<p class='muted dash-empty'>{e(w.get('empty') or 'Nothing yet.')}</p>"

    def _view_add(self, me, w) -> str:
        """A widget's ``add``: a link to the create screen of that type with its ``via`` field naming the record the
        view is of (the person makes it, as any create); only for a member who may create one."""
        if not (w.get("add") and w.get("add_of") and self._may_create(me, w["add"])):
            return ""
        at = self.hub.record_type(w["add"])
        q = urllib.parse.urlencode({w["via"]: w["add_of"]})
        return (f'<div class="filters child-add"><a class="btn secondary" href="/records/{e(w["add"])}/new?{e(q)}" '
                f'data-modal>Add {e(a_an(self._lower(at.label)))}</a></div>')

    def _tree_columns(self, w) -> list[dict]:
        """A tree's columns as it shows them beside each row's name: each the widget names but the one that only says
        the name again."""
        def says_name(c):
            filled = [(r, x) for _, r in w["tree"] if (x := w["value"](r, c["path"])) not in (None, "")]
            return bool(filled) and all(self._cell_words(x) == self.hub.title(r) for r, x in filled)
        return [c for c in w["columns"] if not says_name(c)]

    def _tree_cell(self, w, r, c) -> str:
        """One of a tree row's columns: a state as its lozenge, anything else in words."""
        rt = self.hub.record_type(r.get("resourceType") or "") or self.hub.record_type(w["type"] or "")
        lc = getattr(rt, "lifecycle", None) if w["source"] == "records" else None
        if lc and c["path"] in (lc["path"], lc.get("field")):
            return self._state_loz(schema.first(r, lc["path"]), rt)
        x = w["value"](r, c["path"])
        return keep_dates(self._cell_words(x)) if x not in (None, "") else ""

    def _stack_bar(self, w, srt, counts: dict, named, title: str) -> str:
        """A stacked bar chart (``stack``): one bar split into its groups, each as wide as its share, then each group's
        words and number. Its own parts (``[[widget.column]]``) each hold some states, in its order (the groups none
        names after them, as Other); a lifecycle's part takes its first state's tone."""
        from decimal import Decimal

        def num(ks):
            got = sum((Decimal(decimals.number(counts[k]) or 0) for k in ks), Decimal(0))
            return got, (str((w.get("texts") or {}).get(ks[0], counts[ks[0]])) if len(ks) == 1 else
                         decimals.words(got))
        spec, parts, used = w.get("board_columns") or [], [], set()
        for c in spec:
            ks = [k for k in counts if any(k in (s, srt.state_label(s) if srt else s) for s in c["states"])]
            used.update(ks)
            n, text = num(ks) if ks else (Decimal(0), "0")
            parts.append({"label": c["label"] or " / ".join(srt.state_label(s) if srt else named(s) for s in c["states"]),
                          "n": n, "text": text,
                          "tone": self._state_tone(c["states"][0], srt) if srt else ""})
        rest = [k for k in counts if k not in used]
        if spec and rest:
            n, text = num(rest)
            parts.append({"label": "Other", "n": n, "text": text, "tone": "default"})
        elif not spec:
            code = {srt.state_label(s): s for s in srt.states()} if srt else {}  # a worked-out chart's are in words
            parts = [{"label": named(k), "n": num([k])[0], "text": num([k])[1],
                      "tone": self._state_tone(code.get(k, k), srt) if srt else ""} for k in counts]
        top = sum((abs(p["n"]) for p in parts), Decimal(0))
        if not top:
            return self._view_empty(w)
        for i, p in enumerate(parts):
            p["cls"] = p["tone"] or f"vl-s{i % 8 + 1}"
        shown = [p for p in parts if p["n"]] or parts  # a part with none is left out, unless every part has none
        said = ", ".join(f"{p['label']} {p['text']}" for p in shown)
        bar = "".join(f"<span class='stack-part {p['cls']}' style='width:{float(100 * abs(p['n']) / top):.2f}%' "
                      f"title='{e(p['label'])}: {e(p['text'])}'></span>" for p in parts if p["n"])
        keys = "".join(f"<li><span class='stack-key {p['cls']}'></span>{e(p['label'])} <b>{e(p['text'])}</b></li>"
                       for p in shown)
        return (f"<div class='stackbar' role='img' aria-label='{e(title)}: {e(said)}'>{bar}</div>"
                f"<ul class='stack-legend'>{keys}</ul>")

    def _board_order(self, groups: dict, counts: dict, moving, reach=None) -> tuple[dict, dict]:
        """A board of a lifecycle has a column for each state its cards can be in, in the lifecycle's order."""
        if not moving:
            return groups, counts
        from .. import views as viewmod
        order = reach if reach is not None else viewmod.card_states(
            self.hub, moving, [r for rows in groups.values() for r in rows])
        groups = {k: groups.get(k, []) for k in order + [k for k in groups if k not in order]}
        return groups, {k: counts.get(k, 0) for k in groups}

    def _board_column(self, c, named, w, moving, back, me, placing: bool = False) -> str:
        """One column of a board (``views.board_columns``): its name, its count (with a limit: "4 of 3", and said to be
        over it, never held to it: a card is still dragged in), its cards. A column holding several states is dropped
        on as its first state the card may move to (``data-states``); "Other" is no place to drop. In manual order
        (``placing``) the column is a place cards are dropped in, and its cards are in that order, whatever states
        they are in."""
        label = c["label"] or " / ".join(named(k) for k in c["states"])
        wip, over = c["wip"], bool(c["wip"]) and c["n"] > c["wip"]
        attrs = "" if c["other"] else f' data-col="{e(c["states"][0])}"'
        if len(c["states"]) > 1 and not c["other"]:
            attrs += f' data-states="{e(json.dumps(c["states"]))}"'
        if wip:
            attrs += f' data-wip="{wip}"'
        n = (f'<span class="n{" over" if over else ""}" data-n="{c["n"]}">{c["n"]} of {wip}</span>'
             f'<span class="over-note"{"" if over else " hidden"}>Over the limit</span>' if wip
             else f'<span class="n">{c["n"]}</span>')
        rows = c["rows"]
        if placing:
            attrs += " data-slot"
            if len(c["states"]) > 1:  # one order over the states it holds (a rank is no one state's)
                path = self.hub.record_type(w["type"]).field(w["rank"])["path"]
                rows = sorted(rows, key=lambda r: (not (v := schema.first(r, path)), v or ""))
        return (f'<section class="col{" over" if over else ""}"{attrs} aria-label="{e(label)}"><header>'
                f'<span class="col-name">{e(label)}</span>{n}</header>'
                + "".join(self._placeable(self._view_tile(w, r, moving, back, me), w, r) if placing
                          else self._view_tile(w, r, moving, back, me) for r in rows) + "</section>")

    def _view_lanes(self, req, me, w, fallback: str, *, live: bool) -> str:
        """A board with lanes (``views._lanes``): the widget's own head, then each lane as the board it would be
        alone, headed by its value. A card moves within the board it is on. The columns the widget names are in every
        lane; a column's limit counts it across all the lanes and is said once, in a head above the lanes, not in
        each."""
        from .. import views as viewmod
        srt = self.hub.record_type(w["type"]) if w["source"] == "records" and w.get("type") else None
        spec = w.get("board_columns") or []
        plain = [{**c, "wip": None} for c in spec]  # the limit is the head's: a lane shows only how many it holds
        out = []
        for k, cols in w["lanes_of"].items():
            words = (w.get("lane_names") or {}).get(k) or self._group_words(srt, {**w, "group_by": w["lanes"]}, k)
            one = {**w, "lanes_of": None, "groups": cols, "counts": {c: len(v) for c, v in cols.items()},
                   "title": words, "total": w["lane_counts"][k], "board_columns": plain, "quick": []}
            html = self.view_widget(req, me, one, fallback, live=live).replace("<h2>", "<h3 class='lane-name'>", 1)
            out.append(f"<section class='lane' aria-label='{e(words)}'>{html.replace('</h2>', '</h3>', 1)}</section>")
        top = ""
        if any(isinstance(c.get("wip"), int) and not isinstance(c["wip"], bool) and c["wip"] > 0 for c in spec):
            moving = self._board_moves(me, w) if live else None
            groups, counts = self._board_order(w["groups"], w["counts"], moving, w.get("reach"))
            lifecycle = bool(srt and srt.lifecycle and w["group_by"] in (srt.lifecycle["path"],
                                                                         srt.lifecycle.get("field")))
            named = (lambda k: self._state_words(srt, k)) if lifecycle else (lambda k: self._group_words(srt, w, k))
            heads = "".join(self._board_column({**c, "rows": []}, named, w, None, "", me)
                            for c in viewmod.board_columns(spec, groups, counts, w.get("reach")))
            top = f"<div class='board lane-head' aria-label='Column limits, over all rows'>{heads}</div>"
        head = f"<h2>{e(w['title'] or fallback)} <span class='badge'>{w['total']}</span></h2>"
        return (f"<div class='section'>{head}{self._quick_chips(req, w)}<div class='lanes'>{top}{''.join(out)}</div>"
                f"</div>")

    @staticmethod
    def _placeable(html_: str, w, r) -> str:
        """A row or card of a widget in manual order that its reader may place: dragged to a place (``assets.py``,
        ``ranked``), by the record it is and the version the page drew."""
        ref = f"{r.get('resourceType') or w['type']}/{r['id']}"  # the record's own type: a list of a family holds kinds
        ver = str((r.get("meta") or {}).get("versionId", ""))
        return re.sub(r"^<(a|div|li) ", lambda m: f'<{m.group(1)} data-place="{e(ref)}" data-version="{e(ver)}" '
                                                  f'draggable="true" ', html_, count=1)

    def _ranked_list(self, me, w, head: str, cols: list, live: bool) -> str:
        """A list in manual order (``order = "rank"``), as it is split into sections when it says (``sections``): a
        section for each record the field may point at, then one for the rows that point at none. Whoever may edit
        the type drags a row to a place, and to another section, which sets the field with its place."""
        rt = self.hub.record_type(w["type"])
        may = bool(live and rt and self._may_write(me, rt.id))

        def row(r) -> str:
            li = (f'<li class="rank-row">{self._view_cell(w, r, cols[0], True, tag=True)}'
                  + "".join(f' <span class="muted">{keep_dates(self._cell_words(x))}</span>' for x in
                            (w["value"](r, c["path"]) for c in cols[1:]) if x not in (None, ""))
                  + "</li>")
            return self._placeable(li, w, r) if may else li
        split = w.get("split")
        if split is None:
            items = "".join(row(r) for r in w["rows"])
            body = (f'<section class="rank-sec" data-slot><ul class="dash-list rank-items" data-items>{items}</ul>'
                    f'</section>' if (items or may) else "<p class='muted'>Nothing yet.</p>")
        else:
            def sec(ref, title: str, rows: list, offered: bool = True) -> str:
                label = f'<a href="{e(self.record_href(ref))}">{e(title)}</a>' if ref else e(title)
                slot = " data-slot" if offered else ""  # a section the list does not offer takes no drop
                return (f'<section class="rank-sec"{slot} data-section="{e(ref or "")}" aria-label="{e(title)}">'
                        f'<h3 class="rank-h">{label} <span class="badge">{len(rows)}</span></h3>'
                        f'<ul class="dash-list rank-items" data-items>{"".join(row(r) for r in rows)}</ul></section>')
            body = "".join(sec(x["ref"], x["title"], x["rows"], x.get("offered", True)) for x in split["sections"]) \
                + sec(None, split["label"], split["unsectioned"])
        cfg = {"kind": "list", "rank": w["rank"], **({"sections": split["field"]} if split else {}),
               **({"offers": w["offers"]} if split and w.get("offers") else {})}
        hint = ("<p class='muted small'>Drag a row to a place"
                + (" or into another section" if split else "") + ", or press Alt with the up or down arrow on one."
                "</p>") if may else ""
        return (f"<div class='section'>{head}{hint}<div class='ranked' data-ranked='{e(json.dumps(cfg))}'>{body}"
                f"</div></div>")

    def _quick_chips(self, req, w) -> str:
        """A board's quick filters: a toggle chip each, the ones on kept in the address (``quick<n>=0,2``), so a
        chip is a link, shared and kept by the page's address. Chips switched on combine with AND."""
        if not w.get("quick"):
            return ""
        key, on, q = f"quick{w['place']}", w.get("quick_on") or [], dict(req["query"])
        chips = []
        for i, c in enumerate(w["quick"]):
            now = sorted((set(on) ^ {i}))
            q2 = {k: v for k, v in q.items() if k != key}
            if now:
                q2[key] = ",".join(str(x) for x in now)
            href = req.get("shown", req["path"]) + (f"?{urllib.parse.urlencode(q2)}" if q2 else "")
            chips.append(f'<a class="chip{" on" if i in on else ""}" href="{e(href)}" '
                         f'aria-pressed="{"true" if i in on else "false"}" role="button">{e(c["label"])}</a>')
        return f'<div class="filters quick" role="group" aria-label="Quick filters">{"".join(chips)}</div>'

    def _view_href(self, w, r) -> str:
        if w["source"] == "records":
            return self.record_href(f"{r.get('resourceType') or w['type']}/{r['id']}")
        if w["source"] == "signatures":  # a sign-off opens the record it is on
            return self.record_href(r["record"])
        return f"/items/{r['id']}" if w["source"] == "items" else self.run_href(r)

    def _cell_words(self, v) -> str:
        """A view's value as a person reads it: Yes or No, a number as written (200, 12.30), a time the hub kept in
        the practice's zone (the track keeps instants in UTC)."""
        if v is None:
            return ""
        if isinstance(v, bool):
            return "Yes" if v else "No"
        if isinstance(v, decimals.Decimal):
            return decimals.words(v)
        if isinstance(v, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d.*", v):
            return clock.shown(v, self.hub.engine.zone())
        return str(v)

    def _key_tag(self, w, r) -> str:
        """A record's key, muted, to go before its name on a card, a list row or a tree row (WEB-3): none for a row
        that is no record, or a record with no key."""
        key = self.hub.key_shown(r) if w["source"] == "records" else ""
        return f'<span class="key">{e(key)}</span> ' if key else ""

    def _markdown_cell(self, w, path: str, val) -> str | None:
        """A value of a formatted-text (markdown) field in a view's table, as its reader sees it (a link is a link, not its
        marks); None for any other column. Raw marks such as ``[words](https://…)`` never show in a cell."""
        if not isinstance(val, str) or w.get("source") != "records" or not w.get("type"):
            return None
        rt = self.hub.record_type(w["type"])
        f = next((x for x in rt.fields if x["path"] == path), None) if rt else None
        if not f or f["type"] != "markdown":
            return None
        from .. import markup
        return markup.inline(val)

    def _view_cell(self, w, r, c, first, tag: bool = False) -> str:
        """A row's value in a view's table or list, as HTML: a date in it is kept whole ("2026-11-" / "30" never).
        ``tag``: the first cell of a list row, which is led by its record's key (a table has a Key column)."""
        val = w["value"](r, c["path"])
        text = self._markdown_cell(w, c["path"], val) if not first else None
        text = keep_dates(self._cell_words(val)) if text is None else text
        return (self._key_tag(w, r) if tag and first else "") + (
            f'<a href="{e(self._view_href(w, r))}">{text or e(r.get("id", ""))}</a>'
            + (self._kind_badge(w["type"], r) if w.get("every_kind") else "") if first else text)

    def _board_moves(self, me, w):
        """The record type whose lifecycle a board widget shows (grouped by its state), when the member may move
        its records; else None."""
        if w["kind"] != "board" or w["source"] != "records":
            return None
        rt = self.hub.record_type(w["type"])
        lc = rt.lifecycle if rt else None
        if not lc or w["group_by"] not in (lc["path"], lc.get("field")) or not self._may_write(me, rt.id):
            return None
        return rt

    def _record_moves(self, rt, rec, me, back: str = "") -> dict:
        """Where a record's card may go: the moves its page offers this member now (``Hub.move_options``: the
        record page's reasons; not those only a workflow makes, which its step's form makes); one that asks for
        fields or a comment opens its transition screen. The record's own type moves it (a board of an abstract
        type holds records of the types under it). The edges its workflow's open step may take come after
        (``_edge_moves``)."""
        rt = self.hub.record_type(rec.get("resourceType") or "") or rt
        raw = self.hub.records.read(rt.id, rec["id"]) or rec
        out = {}
        for o in self.hub.move_options(me, self.hub.type_for(rt, raw), f"{rt.id}/{rec['id']}", raw):
            t = o["t"]
            if o["why"] or t["by"] == "workflow" or t["to"] in out:
                continue
            asks = bool(t["asks"] or t["comment"])
            out[t["to"]] = {"how": "screen" if asks else "post",
                            "label": (t["label"] if t.get("label") and not t["label"].startswith("Move to ")
                                      else self._state_words(rt, t["to"])) + ("…" if asks else ""),
                            **({"href": f"/records/{rt.id}/{rec['id']}/move?"
                                        + urllib.parse.urlencode({"to": t["to"]})} if asks else {})}
        for to, m in self._edge_moves(rt, raw, me, back).items():
            out.setdefault(to, m)
        return out

    def _edge_moves(self, rt, raw: dict, me, back: str = "") -> dict:
        """Where a record moved by its workflow's edges may go from here, by the dialog its record page opens for each:
        the open step's outcome the member may give, one per state it leads to (``to``: ``{"how": "screen", "label",
        "href"}``). A board's drag to such a column opens that dialog (its required person picker among them); the
        step is done, and the record moves, when it is submitted."""
        hub, ref = self.hub, f"{rt.id}/{raw['id']}"
        rt = hub.type_for(rt, raw)
        lc = rt.lifecycle
        opened = hub.open_step(rt, ref) if lc else None
        if not opened:
            return {}
        run, _, step, item = opened
        cur = schema.first(raw, lc["path"])
        if step.at_state != cur or not hub.engine.eligibility(me, item)[0]:
            return {}
        # a step with outcomes ends by one of them, each an edge; a step with none ends by its one way on
        edges = set(hub.engine.open_outcomes(run, step)) if step.outcomes else {step.on_edge}
        verb = "decide" if step.kind == "gate" else "answer"
        iid = item.get("id") or item.get("_id")
        out = {}
        for t in lc["transition"]:
            if (t["by"] != "workflow" or t.get("edge") not in edges or t["to"] == cur or t["to"] in out
                    or t.get("abandon") or t.get("entry") or not schema.leaves(lc, t, cur)):
                continue
            q = urllib.parse.urlencode({**({"outcome": t["edge"]} if step.outcomes else {}),
                                        **({"_back": back} if back else {})})
            out[t["to"]] = {"how": "screen", "label": f"{t['label']}…", "href": f"/items/{iid}/{verb}" + (f"?{q}" if q else "")}
        return out

    def _view_tile(self, w, r, moving=None, back: str = "", me=None) -> str:
        from ..views import shown_columns
        cols = shown_columns(w)
        first = w["value"](r, cols[0]["path"])

        def said(c, x):  # a bare number on a card says what it counts by its column: "Revision 5", never "5"
            words = self._cell_words(x)
            number = isinstance(x, (int, float, decimals.Decimal)) and not isinstance(x, bool)
            return f"{c['label']} {words}" if number and c.get("label") else words
        rest = " · ".join(said(c, x) for c, x in ((c, w["value"](r, c["path"])) for c in cols[1:]) if x not in (None, ""))
        inner = (f'<div class="t">{self._key_tag(w, r)}{keep_dates(self._cell_words(first) or r.get("id", ""))}</div>'
                 + (f'<div class="about">{keep_dates(rest)}</div>' if rest else ""))
        if not moving:
            return self.board_card(inner, self._view_href(w, r), "", "", "", {}, "", {})
        ver = str((r.get("meta") or {}).get("versionId", ""))
        own = r.get("resourceType") or moving.id  # a board of an abstract type holds records of the types under it
        return self.board_card(inner, self._view_href(w, r), "", f"{own}/{r['id']}", str(first or r["id"]),
                               self._record_moves(moving, r, me, back), f"/records/{own}/{r['id']}/move",
                               {"_version": ver, "_back": back, "_ask": "1"})

    # ------------------------------------------------------------------------------------------ modules
    def page_modules(self, req):
        me, hub = req["me"], self.hub
        installed = hub.installed_modules()
        may = me["kind"] == "person" and hub.is_policy_owner(me)
        reasons = self.module_reasons()  # why each installed one is here: the pack, its overlay, another module
        rows = []
        for d in sorted(packmod.MODULES_DIR.glob("*/module.toml")):
            try:  # read what it says it is; its code is not run to list it
                m = packmod.load_module(d.parent.name, run_code=False)
            except Exception as exc:  # noqa: BLE001 - a broken module on disk is shown, not fatal
                rows.append(f"<tr><td>{e(d.parent.name)}</td><td colspan=4 class='error'>{e(str(exc))}</td></tr>")
                continue
            st = hub.module_status(m.id)
            missing = [r for r in m.requires if hub.module_status(r)["state"] != "running"]
            if st["state"] == "not_running":
                act = (f'<span class="loz removed">installed, not running</span><br><span class="muted">'
                       f'{e(st["why"])}: {e(st["next"])}.</span>'
                       + (f' <a href="/modules/{e(m.id)}">Review</a>' if may else ""))
            elif st["state"] == "running":
                changed = m.digest != hub._module_digest(m.id)
                act = ('<span class="loz success">installed, running</span>'
                       + (f' <a href="/modules/{e(m.id)}">{"Upgrade to version " + e(m.version) if changed else "Manage"}'
                          f'</a>' if may else ""))
            elif not may:
                act = '<span class="muted">a policy owner installs it</span>'
            elif missing:
                why = [f"{r} is installed but not running" if r in installed else f"install {r} first"
                       for r in missing]
                act = f'<span class="muted">{e("; ".join(why))}</span>'
            else:
                act = f'<a class="btn" href="/modules/{e(m.id)}">Review and install</a>'
            if m.id in reasons:
                act += f'<br><span class="muted module-why">{e(reasons[m.id][1][0].upper() + reasons[m.id][1][1:])}</span>'
            adds = sorted(m.type_sources) + [f"+ {did}" for (_, did) in m.extensions]
            rows.append(f'<tr><td><b>{e(m.practice.get("name", m.id))}</b><br><span class="muted">{e(m.id)} '
                        f'v{e(str(m.version))}</span></td><td>{e(m.practice.get("summary", ""))}</td>'
                        f'<td>{e(", ".join(adds))}</td><td>{e(", ".join(packmod.needs_words(m)) or "—")}</td><td>{act}</td></tr>')
        warn = (f'<div class="card error" role="alert"><b>The practice pack</b>: {e(hub.pack_problem)}</div>'
                if hub.pack_problem and may else "")
        warn += "".join(f'<div class="card" role="status"><b>The practice pack</b>: {e(w)}</div>'
                        for w in getattr(hub, "pack_warnings", []) if may)
        body = (warn + "<p class='muted'>A module adds roles, record types, workflows and views, and may add fields to "
                "types another module owns (shown with +). Modules build on each other: one module's records can point "
                "at another's, and its workflow can send them there for review.</p>"
                "<div class='tablewrap'><table><thead><tr><th scope='col'>Module</th><th scope='col'>What it adds</th>"
                "<th scope='col'>Types</th><th scope='col'>Builds on</th><th scope='col'><span class='visually-hidden'>"
                "Status</span></th></tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>")
        return self.layout(req, "Modules", body)

    @staticmethod
    def _module_changes_html(plan: dict) -> str:
        """The module's own note of what this version changed (``changes`` in its module.toml), in its words."""
        note = (plan or {}).get("changes") or ""
        if not note:
            return ""
        paras = "".join(f"<p>{e(p.strip())}</p>" for p in note.split("\n\n") if p.strip())
        return f"<div class='card module-changes'><h3>What changed in version {e(plan['version'])}</h3>{paras}</div>"

    def page_module(self, req, mid):
        from ..hub import Denied, NotFound
        me, hub = req["me"], self.hub
        if not (me["kind"] == "person" and hub.is_policy_owner(me)):
            raise Denied("a policy owner manages modules")
        st = hub.module_status(mid)
        installed = st["installed"]
        try:
            plan = hub.module_plan(mid)
        except FileNotFoundError:
            raise NotFound(f"there is no module {mid} in the modules directory") from None
        except ValueError as exc:
            plan = None
            hub.module_problems.setdefault(mid, str(exc))
        out = []
        if st["state"] == "not_running":
            out.append(f'<div class="flash error" role="alert"><p><b>Installed, not running.</b> {e(st["why"])}: '
                       f'{e(st["next"])}.</p></div>')
        if plan is None:
            return self.layout(req, f"Module {mid}", "".join(out), crumbs=[("/modules", "Modules")])
        rows = [("unread", "Its code sends an agent's words unread, or reads words strangers wrote"),
                ("clashes", "Refused: these belong to someone else, so the module cannot change them"),
                ("new", "Arrive active"), ("changed", "Proposed, for another policy owner to approve"),
                ("kept", "Proposed: the practice had changed these itself, so compare before approving"),
                ("pending", "Already proposed, waiting for approval"),
                ("removed", "Retired: this version no longer has them"),
                ("roles", "New roles"), ("data_classes", "New data classes"),
                ("grants_added", "Access it gives"), ("grants_removed", "Access it takes back")]
        reviewers = [r for r in plan["reviewed_by"]]
        review = ("Reviewed by " + ", ".join(self.who(r) for r in reviewers) + "." if reviewers else
                  "Not reviewed yet: a policy owner reviews the module (its code and definitions) before another one "
                  "puts it into force.")
        what = "Install" if not installed else "Upgrade"
        heading = (f"Install version {e(plan['version'])}" if not installed else
                   f"Upgrade to version {e(plan['version'])}" if plan["needs_review"] else
                   f"Version {e(plan['version'])} is running" if st["running"] else
                   f"Version {e(plan['version'])} is installed, not running")
        out.append(f"<div class='section'><h2>{heading}</h2>")
        if installed and not plan["needs_review"]:
            out.append("<p class='muted'>" + ("The practice runs this module as it is on disk: there is nothing to "
                       "upgrade." if st["running"] else "Its files are the ones put into force, but this server is not "
                       "running its code.") + "</p>")
        else:
            out.append(self._module_changes_html(plan))
            out.append(f"<p>Its code (pack.py) is <b>{'changed' if plan['code_changed'] else 'unchanged'}</b>. "
                       f"{review}</p>")
            for key, label in rows:
                if plan[key]:
                    items = "".join(f"<li>{e(' '.join(x) if isinstance(x, list) else x)}</li>" for x in plan[key])
                    out.append(f"<h3>{e(label)}</h3><ul>{items}</ul>")
            buttons = ""
            if me["id"] not in reviewers:
                buttons += (f'<form method="post" action="/modules/{e(mid)}/review-code" class="inline"><button '
                            f'class="secondary" data-confirm="Sign that you reviewed {e(mid)} {e(plan["version"])}, '
                            f'its code and definitions?">I have reviewed it</button></form>')
            if [r for r in reviewers if r != me["id"]] and not plan["clashes"]:
                action = "/modules" if not installed else f"/modules/{e(mid)}/upgrade"
                buttons += (f'<form method="post" action="{action}" class="inline"><input type="hidden" name="name" '
                            f'value="{e(mid)}"><button class="primary" data-confirm="{what} {e(mid)}? You sign it '
                            f'in.">{what}</button></form>')
            elif reviewers == [me["id"]]:
                buttons += "<p class='muted'>You reviewed it: another policy owner puts it into force.</p>"
            out.append(f"<div class='filters'>{buttons}</div>")
        out.append("</div>")
        if installed:
            out.append(f'<div class="section"><h2>Remove</h2><p class="muted">Its workflows, views and types are '
                       f'retired, and what it added to other definitions is taken out. Records stay, with their '
                       f'history and signatures. Access it gave is taken back.</p><form method="post" '
                       f'action="/modules/{e(mid)}/remove"><label>Why *<input name="reason" required></label>'
                       f'<button class="danger" data-confirm="Remove {e(mid)}?">Remove the module</button></form></div>')
        return self.layout(req, f"Module {mid}", "".join(out), crumbs=[("/modules", "Modules")])

    def post_module(self, req):
        self.hub.install_module(req["me"], self.form(req).get("name", ""))
        raise self._redirect("/modules")

    def post_module_verb(self, req, mid, verb):
        if verb == "review-code":
            self.hub.approve_module_code(req["me"], mid)
            raise self._redirect(f"/modules/{mid}" if mid in self.hub.installed_modules() else "/modules")
        if verb == "upgrade":
            self.hub.upgrade_module(req["me"], mid)
            raise self._redirect("/modules")
        self.hub.uninstall_module(req["me"], mid, self.form(req).get("reason", ""))
        raise self._redirect("/modules")
