"""ASSURANCE (accounting 1.20): the engagement file of a compilation, a review or an audit.

A signed assurance engagement opens its file (EngagementFile, :func:`start_assurance`); code puts the planning papers
on it (:func:`act_plan`: for a compilation, the understanding memo the assurance agent drafts). Once the year's trial
balance is final the file takes it (:func:`take_year`, pinned) with the statements made from it, and code makes the
papers the work needs: the lead sheets (each account this year and last, the change flagged over a threshold) and, for
a compilation, the checklist for reading the compiled statements (CSRS 4200). Each paper is prepared and reviewed on
its own page by someone who did not prepare it (:func:`act_paper_open`), a reviewer's question is a review note
(:func:`act_note_open`), and management acknowledges the statements by approving them (:func:`act_fs_acknowledged`).
Then code drafts the report from its standard's wording (:func:`act_report_draft`), the engagement partner signs it,
and it goes to the client with the statements (:func:`act_issue`); the file is archived within sixty days
(:func:`act_archive`) and is final from then on.

Every figure here is code's. The assurance agent words a memo and never writes a figure: its words carry no digits
(the guard). Agents never conclude and never sign.

Run as a module of the pack's code (the hub hashes it with pack.py): it sees ``pack`` and ``lib``.
"""
import re
from datetime import date, timedelta
from decimal import Decimal

ZERO = Decimal(0)
ASSURANCE = ("compilation", "review", "audit")
KIND_WORDS = {"compilation": "Compilation", "review": "Review", "audit": "Audit"}
FIRM_PLACE = "Halifax, Nova Scotia"
ARCHIVE_DAYS = 60  # the file is assembled within sixty days of the report (CAS 230, CSQM 1)
# a lead sheet's account is flagged to look at when it changed by this share of last year, and by at least this much
LEAD_SHARE = Decimal("0.10")
LEAD_FLOOR = Decimal("1000")
MEMO_LIMIT = 4000
DIGIT = re.compile(r"\d")
# a standard or a form named by its number (CSRS 4200, CAS 700, the T2) is not a figure: the digit check leaves it out
NAMED = re.compile(r"\b(?:(?:CSRS|CSRE|CSAE|CAS|CSQM)\s+\d{1,4}|T[1-9]\d{0,3})\b")
TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9]*\b[^>]*>")
OPEN_FILE = ("planning", "fieldwork", "completion")
# what each statement group's accounts are, on the lead sheets of a review or an audit (a compilation has one)
GROUP_AREA = {
    "cash": "cash", "clearing": "cash", "receivables": "receivables", "prepaid": "receivables",
    "inventory": "inventory", "capital-assets": "capital-assets", "other-assets": "capital-assets",
    "credit-cards": "payables", "payables": "payables", "sales-tax": "payables", "suspense": "payables",
    "other-liabilities": "payables", "loans": "debt", "shareholder-loan": "debt", "share-capital": "equity",
    "retained-earnings": "equity", "owner-capital": "equity", "drawings": "equity", "revenue": "revenue",
    "other-revenue": "revenue", "cost-of-sales": "expenses", "operating": "expenses", "home-office": "expenses",
    "amortization": "expenses", "income-tax": "expenses"}
AREA_WORDS = {"cash": "Cash", "receivables": "Receivables and prepaid expenses", "inventory": "Inventory",
              "capital-assets": "Capital assets", "payables": "Payables and accrued liabilities", "debt": "Debt",
              "equity": "Equity", "revenue": "Revenue", "expenses": "Expenses"}
# the planning papers each kind of engagement starts with: (ref, name, area, kind, how it is prepared, what it is for)
PLANNING = {
    "compilation": [
        ("A-1", "Understanding of the engagement", "planning", "memo", "agent",
         "The understanding a compilation needs (CSRS 4200): what the entity does, the basis of accounting its "
         "statements use and what they are for, and that the firm compiles them from management's information and "
         "gives no assurance on them."),
    ],
}
# reading the compiled statements (CSRS 4200): the practitioner considers whether they are false or misleading
COMPILATION_CHECKLIST = [
    "The statements were compiled from the final trial balance on this file, and agree to it.",
    "The basis of accounting is described in a note, and is the one agreed in the engagement letter.",
    "The statements are consistent with what we know of the entity and its business.",
    "Nothing came to our attention that suggests the statements are false or misleading, or omit information that "
    "would make them so.",
    "Any matter we brought to management's attention was corrected, or the statements say what it is.",
    "Each page of the statements says \"Unaudited – see Compilation Engagement Report\".",
    "Management acknowledged its responsibility for the statements by approving them.",
]


# ----------------------------------------------------------------------------------------------------- helpers
def _today(engine) -> date:
    return lib.ledger._today(engine)


def _file_ref(rec) -> str:
    return f"EngagementFile/{rec['id']}"


def _papers(hub, file_ref) -> list[dict]:
    return [w for w in pack._client_records(hub, pack._ref((pack._read(hub, file_ref) or {}).get("client")),
                                            "WorkingPaper") if pack._ref(w.get("file")) == file_ref]


def file_for(hub, client_ref, year_end, *, open_only: bool = False) -> dict | None:
    """The client's engagement file for the year ending ``year_end`` (the latest made, when there is more than one);
    with ``open_only``, only one still being worked (planning, the work or completion)."""
    if not client_ref or hub.record_type("EngagementFile") is None:
        return None
    day = str(year_end or "")[:10]
    got = [f for f in pack._client_records(hub, client_ref, "EngagementFile")
           if str(f.get("year_end") or "")[:10] == day and (not open_only or f.get("status") in OPEN_FILE)]
    return max(got, key=lambda f: str(f.get("created_at") or f.get("id"))) if got else None


def footer_for(kind) -> str:
    """What every page of statements under an assurance engagement says of them."""
    return {"compilation": "Unaudited – see Compilation Engagement Report",
            "review": "Unaudited – see Practitioner's Review Engagement Report",
            "audit": "See the independent auditor's report"}.get(kind or "", "")


def _natural(r, prior: bool = False) -> Decimal:
    """A trial balance row as it is shown: an asset or expense at its debits less credits, anything else at its
    credits less debits."""
    v = lib.reports._prior_value(r) if prior else lib.reports._row_value(r)
    return v if r.get("kind") in ("asset", "expense") else -v


def lead_rows(rows: list[dict]) -> list[dict]:
    """A lead sheet's figures: each account, this year and last and the change, flagged when it changed by at least
    LEAD_SHARE of last year and by LEAD_FLOOR (or is new, or gone, by that much)."""
    out = []
    for r in rows:
        cur, pri = pack._cents(_natural(r)), pack._cents(_natural(r, prior=True))
        change = pack._cents(cur - pri)
        flag = None
        if abs(change) >= LEAD_FLOOR:
            if pri == 0:
                flag = "New this year"
            elif cur == 0:
                flag = "Nothing this year"
            elif abs(change) >= abs(pri) * LEAD_SHARE:
                share = (change / abs(pri) * 100).quantize(Decimal(1))
                flag = f"{'Up' if change > 0 else 'Down'} {abs(share)}%"
        out.append({"account": f"{r.get('number') or ''} {r.get('name') or ''}".strip(), "current": cur,
                    "prior": pri, "change": change, "flag": flag})
    return out


def people(f: dict) -> tuple[str | None, str | None]:
    """Who prepares a paper code puts on the file, and who reviews it: one of the team who is not the engagement
    partner prepares it (the partner, on a team of one) and the partner reviews it (on a team of one, nobody is named:
    someone is, before it goes for review)."""
    partner = f.get("engagement_partner")
    others = [m for m in (f.get("team") or []) if m != partner]
    preparer = others[0] if others else partner
    return preparer, (partner if preparer != partner else None)


def _paper(hub, actor, run, f: dict, ref: str, values: dict) -> str | None:
    """A paper on the file, made unless one with its ref is there already. Its reference, or None."""
    fref = _file_ref(f)
    if any(w.get("ref") == ref for w in _papers(hub, fref)):
        return None
    preparer, reviewer = people(f)
    rec = hub.create_record(actor, "WorkingPaper", {
        "file": fref, "client": pack._ref(f.get("client")), "ref": ref, "status": "preparing",
        "preparer": preparer, "reviewer": reviewer, **values}, run_id=run["id"])
    return f"WorkingPaper/{rec['id']}"


# -------------------------------------------------------------------------------------------- opening the file
def start_assurance(engine, run, eng, actor):
    """A signed compilation, review or audit opens its engagement file, for the client's fiscal year ending in the
    engagement's year: its team, partner, quality reviewer, basis and intended use as the engagement says."""
    hub = engine.hub
    eref = f"Engagement/{eng['id']}"
    have = [f for f in pack._client_records(hub, pack._ref(eng.get("client")), "EngagementFile")
            if pack._ref(f.get("engagement")) == eref]
    if have:
        return _file_ref(have[0])
    client = pack._ref(eng.get("client"))
    frm, through = lib.reports.fiscal_year(hub, client, date(int(eng["year"]), 1, 1))
    rec = hub.create_record(actor, "EngagementFile", {
        "client": client, "engagement": eref, "client_name": eng.get("client_name") or "", "kind": eng["service"],
        "status": "planning", "year_from": frm.isoformat(), "year_end": through.isoformat(),
        "basis": eng.get("basis") or "aspe", "intended_use": eng.get("intended_use"),
        "engagement_partner": eng.get("engagement_partner"), "team": eng.get("team"),
        "quality_reviewer": eng.get("quality_reviewer")}, run_id=run["id"])
    return _file_ref(rec)


def act_independence(engine, run, step, params, actor):
    """assurance.independence: each of the engagement's team, and its quality reviewer, is asked to declare their
    independence of the client (an Independence for each, unless they have one on it already)."""
    hub, ref = engine.hub, run["record"]
    eng = pack._read(hub, ref) or {}
    client = pack._ref(eng.get("client"))
    who = list(dict.fromkeys([*(eng.get("team") or []), *([eng["quality_reviewer"]] if eng.get("quality_reviewer")
                                                          else [])]))
    have = {d.get("member") for d in pack._client_records(hub, client, "Independence")
            if pack._ref(d.get("engagement")) == ref and d.get("status") != "withdrawn"}
    made = []
    for m in who:
        if m in have or not hub.db.members.get(m):
            continue
        rec = hub.create_record(actor, "Independence", {
            "engagement": ref, "client": client, "client_name": eng.get("client_name") or "", "member": m,
            "status": "asked"}, run_id=run["id"])
        made.append(f"Independence/{rec['id']}")
    return {"asked": made, "summary": (f"Asked {len(made)} of the team to declare their independence."
                                       if made else "Each of the team was asked already.")}


def act_plan(engine, run, step, params, actor):
    """assurance.plan: the file's planning papers, by its kind; and, once the year's trial balance is final, the
    year taken onto the file (:func:`take_year`)."""
    hub, ref = engine.hub, run["record"]
    f = pack._read(hub, ref) or {}
    made = []
    for pref, name, area, kind, how, what in PLANNING.get(f.get("kind"), []):
        got = _paper(hub, actor, run, f, pref, {"name": name, "area": area, "kind": kind, "prepare": how,
                                                "instructions": what})
        if got:
            made.append(got)
    taken = take_year(hub, actor, run, ref)
    made += taken.get("made") or []
    return {"made": made, "summary": (", ".join(hub.key_of(m) or m for m in made) + " put on the file."
                                      if made else "The file's papers are on it already.")}


def act_again(engine, run, step, params, actor):
    """assurance.again: the record was sent back; its work is done again from where it is."""
    return {"summary": "Back to the work."}


# ---------------------------------------------------------------------------------------------- taking the year
def take_year(hub, actor, run, file_ref) -> dict:
    """The year's final trial balance (pinned) and the statements made from it, on the file; and the papers that
    are made from them: the lead sheets, worked out in code (one for a compilation; one an area for a review or an
    audit), and for a compilation the checklist for reading the statements. Nothing before the trial balance is
    final; nothing made twice."""
    f = pack._read(hub, file_ref) or {}
    client = pack._ref(f.get("client"))
    day = str(f.get("year_end") or "")[:10]
    tbs = [t for t in pack._client_records(hub, client, "TrialBalance")
           if t.get("status") == "final" and str(t.get("as_of") or "")[:10] == day]
    if not tbs or f.get("status") not in OPEN_FILE:
        return {"made": []}
    tb = tbs[-1]
    tref = f"TrialBalance/{tb['id']}"
    fss = [s for s in pack._client_records(hub, client, "FinancialStatements")
           if pack._ref(s.get("trial_balance")) == tref and s.get("status") != "withdrawn"]
    values = {"trial_balance": tref}
    if fss:
        values["statements"] = f"FinancialStatements/{fss[-1]['id']}"
    if pack._ref(f.get("trial_balance")) != tref or (fss and pack._ref(f.get("statements")) != values["statements"]):
        lib.ledger._write(hub, actor, file_ref, run, f, values)
        f = pack._read(hub, file_ref) or f
    made = []
    rows = tb.get("rows") or []
    what = ("Worked out in code from the year's final trial balance: each account this year and last, and the "
            "change, flagged where it changed by a tenth or more of last year and by a thousand dollars or more. "
            "Look into each flag and say what explains it.")
    if f.get("kind") == "compilation":
        got = _paper(hub, actor, run, f, "B-1", {
            "name": "Trial balance and lead sheet", "area": "lead-sheets", "kind": "lead-sheet", "prepare": "code",
            "instructions": what, "trial_balance": tref, "figures": lead_rows(rows)})
        made += [got] if got else []
        got = _paper(hub, actor, run, f, "C-1", {
            "name": "Reading the compiled statements", "area": "statements", "kind": "checklist",
            "prepare": "person", "trial_balance": tref,
            "instructions": "Read the compiled statements and answer each item (CSRS 4200): a no says why.",
            "checklist": [{"item": i, "answer": None, "comment": None} for i in COMPILATION_CHECKLIST]})
        made += [got] if got else []
    else:
        n = 0
        for area, words in AREA_WORDS.items():
            mine = [r for r in rows if GROUP_AREA.get(r.get("group") or "") == area]
            if not mine:
                continue
            n += 1
            got = _paper(hub, actor, run, f, f"B-{n}", {
                "name": f"Lead sheet: {words.lower()}", "area": area, "kind": "lead-sheet", "prepare": "code",
                "instructions": what, "trial_balance": tref, "figures": lead_rows(mine)})
            made += [got] if got else []
    return {"made": made}


def on_year_final(hub, actor, run, client_ref, year_end) -> dict | None:
    """A year's trial balance made final: the client's open engagement file for that year, if any, takes it (once
    the statements are made from it). The file, or None."""
    f = file_for(hub, client_ref, year_end, open_only=True)
    if not f:
        return None
    take_year(hub, actor, run, _file_ref(f))
    return f


# ----------------------------------------------------------------------------------------------- the papers
def for_memo(hub, wp: dict, f: dict) -> dict:
    """What the assurance agent needs to word a memo: the kind of engagement, the basis of accounting, whether the
    entity is a corporation, what the file says of its business (its name: the firm's services for it are named apart,
    so they are not taken for what it does), and what the paper is for (no figure)."""
    client = pack._ref(f.get("client"))
    services = (pack._read(hub, client) or {}).get("services") or []
    return {"engagement": f.get("kind"), "basis": f.get("basis") or "aspe",
            "basis_words": lib.reports.BASIS_WORDS.get(f.get("basis") or "aspe", lib.reports.BASIS_WORDS["other"]),
            "intended_use": f.get("intended_use"), "corporation": lib.importing.corporation(hub, client),
            "entity": f.get("client_name"),
            "what_the_entity_does": "The file says only its name: what it does is to be found out from management.",
            "what_the_firm_does_for_it": [pack.SERVICE_WORDS.get(x, x).replace("your ", "its ") for x in services],
            "paper": wp.get("name"), "what_it_is_for": wp.get("instructions")}


def act_paper_open(engine, run, step, params, actor):
    """assurance.paper_open: a paper opened (or reopened): how it is prepared (a person, unless code or the agent
    was said), the file's trial balance pinned on it, and the day it was added when its file is archived already
    (an addendum). ``draft``: the agent drafts it (it is the agent's, and has no words yet)."""
    hub, ref = engine.hub, run["record"]
    wp = pack._read(hub, ref) or {}
    f = pack._read(hub, wp.get("file")) or {}
    values = {}
    if not wp.get("prepare"):
        values["prepare"] = "person"
    if f.get("status") == "archived" and not wp.get("addendum_on"):
        values["addendum_on"] = _today(engine).isoformat()
    if f.get("trial_balance") and not wp.get("trial_balance"):
        values["trial_balance"] = pack._ref(f["trial_balance"])
    if values:
        lib.ledger._write(hub, actor, ref, run, wp, values)
    prepare = values.get("prepare") or wp.get("prepare")
    draft = prepare == "agent" and not wp.get("body")
    return {"draft": draft, "prepare": prepare, "for_memo": for_memo(hub, wp, f) if draft else None,
            "summary": "The assurance agent drafts it." if draft else
            ("An addendum to the archived file." if values.get("addendum_on") else "Open to prepare.")}


def act_paper_write(engine, run, step, params, actor):
    """assurance.paper_write: the words the agent drafted (``body``; ``by``, who drafted them), on the paper, to be
    prepared and concluded by a person."""
    hub, ref = engine.hub, run["record"]
    wp = pack._read(hub, ref) or {}
    values = {"body": str(params.get("body") or "").strip() or None}
    by = str(params.get("by") or "")
    if by and hub.db.members.get(by):
        values["drafted_by"] = by
    lib.ledger._write(hub, actor, ref, run, wp, values)
    return {"summary": str(params.get("summary") or "Drafted.")[:300]}


def act_note_open(engine, run, step, params, actor):
    """assurance.note_open: a review note raised (or asked again): its file and client from its paper, and who
    raised it and when (kept when it is asked again). ``by``: who raised it, who clears it."""
    hub, ref = engine.hub, run["record"]
    rn = pack._read(hub, ref) or {}
    wp = pack._read(hub, rn.get("paper")) or {}
    values = {"file": pack._ref(wp.get("file")) or None, "client": pack._ref(wp.get("client")) or rn.get("client")}
    by = rn.get("raised_by")
    if not by:  # whoever wrote the note started its workflow
        by = run.get("started_by")
        if by and hub.db.members.get(by):
            values["raised_by"] = by
            values["raised_on"] = _today(engine).isoformat()
    lib.ledger._write(hub, actor, ref, run, rn, values)
    return {"by": by, "summary": "Raised on the paper."}


# ------------------------------------------------------------------------------------------ the statements
def act_fs_acknowledged(engine, run, step, params, actor):
    """assurance.fs_acknowledged: the client approved the statements: on the year's engagement file, that is
    management's acknowledgement of them (the day, and how)."""
    hub, ref = engine.hub, run["record"]
    fs = pack._read(hub, ref) or {}
    f = file_for(hub, pack._ref(fs.get("client")), fs.get("year_end"), open_only=True)
    if not f:
        return {"file": None, "summary": "No engagement file is open for the year."}
    day = str(fs.get("client_signed_on") or _today(engine).isoformat())[:10]
    lib.ledger._write(hub, actor, _file_ref(f), run, f, {
        "acknowledged_on": day, "acknowledged_how": fs.get("client_signed_how") or "portal"})
    key = hub.key_of(_file_ref(f)) or "the file"
    return {"file": _file_ref(f), "summary": f"Management's acknowledgement on {key}."}


# ---------------------------------------------------------------------------------------------- the report
def _compiled_what(name: str, corp: bool, year_end) -> str:
    equity = "retained earnings" if corp else "owner's equity"
    return (f"the balance sheet of {name} as at {lib.reports._long_day(year_end)}, the statements of income, "
            f"{equity} and cash flows for the year then ended")


def compilation_report(name: str, corp: bool, year_end, not_independent: bool) -> str:
    """The Compilation Engagement Report (CSRS 4200), in its standard words."""
    what = _compiled_what(name, corp, year_end)
    out = ["## Compilation Engagement Report", f"To management of {name}",
           f"On the basis of information provided by management, we have compiled {what}, and the note "
           f"describing the basis of accounting applied in the preparation of the compiled financial information "
           f"(\"financial information\").",
           "Management is responsible for the accompanying financial information, including the accuracy and "
           "completeness of the underlying information used to compile it and the selection of the basis of "
           "accounting.",
           "We performed this engagement in accordance with Canadian Standard on Related Services (CSRS) 4200, "
           "Compilation Engagements, which requires us to comply with relevant ethical requirements. Our "
           "responsibility is to assist management in the preparation of the financial information.",
           "We did not perform an audit engagement or a review engagement, nor were we required to perform "
           "procedures to verify the accuracy or completeness of the information provided by management. "
           "Accordingly, we do not express an audit opinion or a review conclusion, or provide any form of "
           "assurance on the financial information.",
           "Readers are cautioned that the financial information may not be appropriate for their purposes."]
    if not_independent:
        out.append(f"As of the date of this report, we are not independent of {name}.")
    out.append(f"{pack.FIRM}, Chartered Professional Accountants  \n{FIRM_PLACE}")
    return "\n\n".join(out)


REPORTS = {"compilation": compilation_report}


def act_report_draft(engine, run, step, params, actor):
    """assurance.report_draft: the report, in its standard's words (for a compilation, CSRS 4200's; it says so when
    anyone on the team said they are not independent), for the engagement partner to read and sign."""
    hub, ref = engine.hub, run["record"]
    f = pack._read(hub, ref) or {}
    make = REPORTS.get(f.get("kind"))
    if make is None:
        return {"summary": f"No standard report is written for a {f.get('kind')} yet: the partner writes it."}
    client = pack._ref(f.get("client"))
    eng = pack._ref(f.get("engagement"))
    not_independent = any(d.get("status") == "not-independent" for d in pack._client_records(hub, client,
                                                                                             "Independence")
                          if pack._ref(d.get("engagement")) == eng)
    text = make(lib.reports._client_name(hub, client), lib.importing.corporation(hub, client), f.get("year_end"),
                not_independent)
    lib.ledger._write(hub, actor, ref, run, f, {"report": text})
    return {"summary": "The report drafted from its standard's wording."}


def _report_pdf(hub, actor, f: dict) -> dict:
    from practicehub import pdf
    client = pack._ref(f.get("client"))
    name = lib.reports._client_name(hub, client)
    fs = pack._read(hub, f.get("statements")) or {}
    corp = lib.importing.corporation(hub, client)
    rows = (pack._read(hub, f.get("trial_balance")) or {}).get("rows") or []
    text = [f"# {name}", f"Financial statements for the year ended {lib.reports._long_day(f.get('year_end'))}",
            str(f.get("report") or ""), lib.reports._long_day(f.get("issued_on")),
            *lib.reports.statements_text(fs.get("statement_lines") or [], f.get("year_end"), corp,
                                         prior_shown=any(lib.reports._prior_value(r) for r in rows)),
            "## Notes to the financial statements", str(fs.get("notes") or "—")]
    stem = f"{KIND_WORDS.get(f.get('kind'), 'Report')}-{str(f.get('year_end'))[:10]}-" \
           f"{re.sub(r'[^A-Za-z0-9]+', '-', name).strip('-')}"
    return hub.add_file(actor, "EngagementFile", pdf.render(f"{name} · Financial statements", "\n\n".join(text),
                                                            footer_for(f.get("kind"))),
                        f"{stem}.pdf", "application/pdf")


def act_issue(engine, run, step, params, actor):
    """assurance.issue: the signed report, with the statements, as a PDF; sent to the client on the portal; the
    engagement's work done; and the day by which the file is to be archived (sixty days on)."""
    hub, ref = engine.hub, run["record"]
    f = pack._read(hub, ref) or {}
    client = pack._ref(f.get("client"))
    issued = pack._as_day(f.get("issued_on")) or _today(engine)
    if not f.get("issued_on"):
        f["issued_on"] = issued.isoformat()
    doc = _report_pdf(hub, actor, f)
    lib.ledger._write(hub, actor, ref, run, pack._read(hub, ref), {
        "report_pdf": doc, "archive_by": (issued + timedelta(days=ARCHIVE_DAYS)).isoformat()})
    word = KIND_WORDS.get(f.get("kind"), "Engagement").lower()
    year = lib.reports._long_day(f.get("year_end"))
    got = pack._communication(engine, run, actor, client, step=step, channel="portal", about=ref,
                              subject=f"Our {word} engagement report: the year ended {year}",
                              body=f"Your financial statements for the year ended {year} are attached, with our "
                                   f"{word} engagement report on them. Thank you.", files=[doc])
    closed = pack.act_engagement_close(engine, run, step, {}, actor)
    return {**got, **closed, "summary": "The report and the statements sent to the client on the portal."}


def act_archive(engine, run, step, params, actor):
    """assurance.archive: the file archived: each of its papers marked archived that day (none is reopened after)."""
    hub, ref = engine.hub, run["record"]
    f = pack._read(hub, ref) or {}
    day = str(f.get("archived_on") or _today(engine).isoformat())[:10]
    n = 0
    for w in _papers(hub, ref):
        if not w.get("archived_on"):
            lib.ledger._write(hub, actor, f"WorkingPaper/{w['id']}", run, w, {"archived_on": day})
            n += 1
    return {"summary": f"Archived: {n} paper{'' if n == 1 else 's'} marked."}


# ---------------------------------------------------------------------------------------------- the agent's words
def _figure_at(body: str) -> str | None:
    """Where the first figure in a draft is, by the words before it (never the figure itself, so nothing the draft
    says is copied into the refusal): None when it has none (a standard or a form named by its number aside)."""
    named = [m.span() for m in NAMED.finditer(body)]
    for m in DIGIT.finditer(body):
        if not any(a <= m.start() < b for a, b in named):
            before = body[:m.start()].split()
            if before and not body[m.start() - 1].isspace():
                before = before[:-1]
            return f'after "{" ".join(before[-4:])}"' if before else "at its start"
    return None


def guard_assurance_memo(values, ctxview, hub=None):
    """A memo the assurance agent drafts carries no figure (code puts every figure on the file; a standard named by
    its number, or a form, is not one), is markdown, is not long, and quotes no SIN or business number."""
    body = str(values.get("body") or "")
    out = []
    at = _figure_at(body)
    if at is not None:
        out.append(f"body has a figure in it, {at}: write no amount, date, year, percentage or number (code puts "
                   f"every figure on the file); say \"the year\", not its dates, and leave that figure out")
    if TAG.search(body):
        out.append("body has an HTML tag in it: write markdown (### for a heading, ** for bold), not HTML")
    if len(body) > MEMO_LIMIT:
        out.append(f"body is {len(body)} characters: keep it to {MEMO_LIMIT}")
    if not body.strip():
        out.append("body is empty: write the memo")
    return out + pack.guard_no_identifiers({"body": body, "summary": values.get("summary")}, ctxview)


def standin_assurance_memo(ctx):
    """Stands in for the assurance agent: an understanding memo in the standard words, for what the file says."""
    got = (ctx["context"].get("open") or {}).get("for_memo")
    if not got:
        return {"answer": {}, "escalate": True, "reason": "what the memo is for was not worked out"}
    who = "The company" if got.get("corporation") else "The business"
    kind = got.get("engagement") or "compilation"
    body = "\n\n".join([
        "### The engagement",
        f"The firm compiles the year's financial statements of the entity from the information management provides "
        f"(a {kind} engagement). We do not audit or review that information, and we give no assurance on it.",
        "### The entity",
        f"{who} carries on business in Canada. Its books are kept so that its year's trial balance is final before "
        f"the statements are compiled from it.",
        "### The basis of accounting and what the statements are for",
        str(got.get("basis_words") or ""),
        "The statements are for the use agreed in the engagement letter. Management is responsible for them, for "
        "the information they are compiled from, and for the basis of accounting.",
        "### What we do",
        "We compile the statements from the final trial balance, read them for anything obviously false or "
        "misleading, and obtain management's acknowledgement of its responsibility before the report is signed."])
    return {"body": DIGIT.sub("", body), "summary": "The understanding memo drafted."}


# ------------------------------------------------------------------------------------------------ summaries
def summary_file(rec):
    bits = [KIND_WORDS.get(rec.get("kind"), ""), f"to {str(rec.get('year_end'))[:10]}" if rec.get("year_end") else "",
            f"issued {str(rec.get('issued_on'))[:10]}" if rec.get("issued_on") else "",
            f"archive by {str(rec.get('archive_by'))[:10]}" if rec.get("archive_by") and not rec.get("archived_on")
            else ""]
    return " · ".join(b for b in bits if b) or None


def summary_paper(rec):
    flags = sum(1 for r in rec.get("figures") or [] if r.get("flag"))
    bits = [rec.get("kind") or "", f"{flags} to look at" if flags else "",
            "addendum" if rec.get("addendum_on") else ""]
    return " · ".join(b for b in bits if b) or None


def summary_note(rec):
    return str(rec.get("answer") or "")[:120] or None


def summary_independence(rec):
    return {"declared": "Independent", "not-independent": "Not independent", "asked": "Asked",
            "withdrawn": "Withdrawn"}.get(rec.get("status") or "")


ACTIONS = {"assurance.independence": act_independence, "assurance.plan": act_plan, "assurance.again": act_again,
           "assurance.paper_open": act_paper_open, "assurance.paper_write": act_paper_write,
           "assurance.note_open": act_note_open, "assurance.fs_acknowledged": act_fs_acknowledged,
           "assurance.report_draft": act_report_draft, "assurance.issue": act_issue,
           "assurance.archive": act_archive}
GUARDS = {"assurance-memo": guard_assurance_memo}
STANDINS = {"assurance-memo": standin_assurance_memo}
SUMMARIES = {"EngagementFile": summary_file, "WorkingPaper": summary_paper, "ReviewNote": summary_note,
             "Independence": summary_independence}
