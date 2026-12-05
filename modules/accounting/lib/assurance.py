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

A review (CSRE 2400, 1.23) plans its materiality (:func:`act_materiality`: code works it out from the benchmark and
share the manager chooses), and once the year is taken code makes its analytical procedures (each account and ratio
this year and last, flagged against materiality: :func:`analytic_rows`, :func:`ratio_rows`) and its checklist of
inquiries of management. The assurance agent words a question for each flag; code adds the figures and asks the client
on the portal (:func:`act_inquiries_send`); a flag the answer does not explain gets a paper of further procedures
(:func:`act_further`). Management signs a representation letter code writes (:func:`act_representations`), and the
report says the conclusion the engagement partner chose: unmodified, qualified, adverse or a disclaimer
(:func:`review_report`).

An audit (CAS, 1.25: lib/audit.py) is a review's file with more on it: performance materiality and what is clearly
trivial, the risks and the audit plan that answers them from the firm's library of procedures, samples code selects
from a seed it records, balances confirmed with outside parties, the journal entries code picks out, misstatements
totalled against materiality, the checklists for subsequent events and going concern, a letter to those charged with
governance, the engagement quality review where the firm's policy says, and the auditor's report in CAS 700, 705 or
706's words.

Every figure here is code's. The assurance agent words a memo or a question and never writes a figure: its words
carry no digits (the guard). Agents never conclude and never sign.

Run as a module of the pack's code (the hub hashes it with pack.py): it sees ``pack`` and ``lib``.
"""
import re
from datetime import date, timedelta
from decimal import Decimal

ZERO = Decimal(0)
ASSURANCE = ("compilation", "review", "audit")
KIND_WORDS = {"compilation": "Compilation", "review": "Review", "audit": "Audit"}


def firm_lines(hub=None) -> str:
    """The firm under what it signs: its name, and where it is when the practice says (``[practice.accounting] place``)."""
    place = pack.firm_place(hub)
    return f"{pack.firm(hub)}, Chartered Professional Accountants" + (f"  \n{place}" if place else "")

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
    "review": [
        ("A-1", "Understanding of the engagement", "planning", "memo", "agent",
         "The understanding a review needs (CSRE 2400): what the entity does, its accounting system and records, the "
         "basis of accounting its statements use and what they are for, the areas where a material misstatement is "
         "likely, and the procedures that address them (inquiry and analytical procedures: limited assurance, not an "
         "audit)."),
    ],
}
PLANNING["audit"] = [
    ("A-1", "Understanding of the entity and its environment", "planning", "memo", "agent",
     "The understanding an audit needs (CAS 315): what the entity does, its accounting system and records, the basis "
     "of accounting its statements use and what they are for, the areas where a material misstatement is likely "
     "(including the presumed fraud risks, CAS 240), and the audit approach: a risk-based audit for an opinion of "
     "reasonable assurance, with samples, confirmations, journal entry testing and written representations."),
    ("A-2", "Understanding of internal control", "planning", "memo", "agent",
     "The memo on controls (CAS 315): the entity's control environment, how it assesses risk, its information system "
     "and the controls over financial reporting, its monitoring of them, and the deficiencies the firm expects to "
     "find or has been told of; and so how far the audit relies on controls, and how far on substantive work."),
]
# a review's analytical procedures: an account is flagged when it changed by a tenth or more of last year and by half of
# materiality or more; a ratio when it moved by a fifth. The earnings carried from the years before are left out (their
# change is last year's income, on the statements already).
ANALYTIC_SHARE = Decimal("0.10")
RATIO_SHARE = Decimal("0.20")
EARNINGS_GROUPS = ("retained-earnings", "owner-capital")
BENCHMARK_WORDS = {"revenue": "revenue", "expenses": "total expenses", "total-assets": "total assets",
                   "pre-tax-income": "income before income taxes", "equity": "equity"}
QUESTION_LIMIT = 400
# the inquiries of management a review makes beyond the analytical procedures (CSRE 2400)
REVIEW_INQUIRIES = [
    "Going concern: management knows of no event or condition that casts doubt on the entity's ability to continue "
    "in business for the coming year.",
    "Related parties: management named every related party, and every transaction with one is recorded and "
    "disclosed.",
    "Subsequent events: nothing happened after the year end that needs adjusting or disclosing in the statements.",
    "Commitments and contracts: every significant commitment, contract, guarantee and contingency is disclosed.",
    "Fraud: management knows of no fraud or suspected fraud, and of no allegation of one, affecting the entity.",
    "Litigation and claims: management knows of no claim or lawsuit, actual or threatened, beyond those disclosed.",
    "Laws and regulations: management knows of no breach that would affect the statements (taxes and remittances "
    "included).",
    "Accounting policies: the basis of accounting and the policies applied are the same as last year, or the change "
    "is disclosed.",
    "Significant or unusual transactions: management told us of each, and how it is accounted for.",
]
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


def lead_rows(rows: list[dict], floor: Decimal = LEAD_FLOOR, share: Decimal = LEAD_SHARE) -> list[dict]:
    """A lead sheet's figures: each account, this year and last and the change, flagged when it changed by at least
    ``share`` of last year and by ``floor`` (or is new, or gone, by that much)."""
    out = []
    for r in rows:
        cur, pri = pack._cents(_natural(r)), pack._cents(_natural(r, prior=True))
        change = pack._cents(cur - pri)
        flag = None
        if abs(change) >= floor:
            if pri == 0:
                flag = "New this year"
            elif cur == 0:
                flag = "Nothing this year"
            elif abs(change) >= abs(pri) * share:
                pct = (change / abs(pri) * 100).quantize(Decimal(1))
                flag = f"{'Up' if change > 0 else 'Down'} {abs(pct)}%"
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


# ------------------------------------------------------------------------------------------ a review's figures
def _total(rows, test, prior: bool = False) -> Decimal:
    return sum((_natural(r, prior) for r in rows if test(r)), ZERO)


def _year_sums(rows, prior: bool = False) -> dict:
    """The year's sums a review reads, each as it is shown (revenue and liabilities positive)."""
    def group(*gs):
        return _total(rows, lambda r: r.get("group") in gs, prior)
    revenue = _total(rows, lambda r: r.get("kind") == "revenue", prior)
    expenses = _total(rows, lambda r: r.get("kind") == "expense", prior)
    return {"revenue": revenue, "expenses": expenses, "income": revenue - expenses,
            "income-tax": group("income-tax"), "cost-of-sales": group("cost-of-sales"),
            "assets": _total(rows, lambda r: r.get("kind") == "asset", prior),
            "liabilities": _total(rows, lambda r: r.get("kind") == "liability", prior),
            "current-assets": group(*lib.reports.CURRENT_ASSETS),
            "current-liabilities": group(*lib.reports.CURRENT_LIABILITIES),
            "receivables": group("receivables"), "payables": group("payables"), "inventory": group("inventory")}


def benchmark(rows: list[dict], which: str) -> Decimal | None:
    """The year's amount of a materiality benchmark, from a trial balance's rows."""
    y = _year_sums(rows)
    got = {"revenue": y["revenue"], "expenses": y["expenses"], "total-assets": y["assets"],
           "pre-tax-income": y["income"] + y["income-tax"], "equity": y["assets"] - y["liabilities"]}.get(which)
    return pack._cents(got) if got is not None else None


def materiality_of(rows: list[dict], which, percent) -> tuple[Decimal | None, Decimal | None]:
    """The benchmark for the year and materiality, its share (``percent`` of it; a loss's size, when it is one)."""
    base = benchmark(rows, which) if which else None
    pct = pack._dec(percent, None)
    if base is None or pct is None:
        return base, None
    return base, pack._cents(abs(base) * pct / 100)


def analytic_rows(rows: list[dict], materiality) -> list[dict]:
    """A review's figures: each account this year and last, flagged when it changed by a tenth or more of last year
    and by half of materiality or more (new or gone by that much); the earnings carried from the years before are left
    out."""
    floor = pack._cents(pack._dec(materiality, ZERO) / 2)
    return lead_rows([r for r in rows if r.get("group") not in EARNINGS_GROUPS], floor=floor, share=ANALYTIC_SHARE)


def _ratio(top: Decimal, bottom: Decimal, times=1) -> Decimal | None:
    return pack._cents(top / bottom * times) if bottom else None


def ratio_rows(rows: list[dict]) -> list[dict]:
    """A review's ratios, this year and last, each flagged when it moved by a fifth or more of last year's: the
    margins, the current ratio, and the days of receivables, payables and inventory (a ratio of nothing is left
    out). Days payable are of cost of sales, or of all expenses where there is none."""
    out = []
    years = [_year_sums(rows), _year_sums(rows, prior=True)]
    sold = any(y["cost-of-sales"] for y in years)
    stock = any(y["inventory"] for y in years)

    def add(name, fn):
        cur, pri = fn(years[0]), fn(years[1])
        if cur is None and pri is None:
            return
        flag = None
        if cur is not None and pri is not None and pri and abs(cur - pri) >= abs(pri) * RATIO_SHARE:
            share = ((cur - pri) / abs(pri) * 100).quantize(Decimal(1))
            flag = f"{'Up' if cur > pri else 'Down'} {abs(share)}%"
        out.append({"ratio": name, "current": cur, "prior": pri, "flag": flag})
    if sold:
        add("Gross margin (%)", lambda y: _ratio(y["revenue"] - y["cost-of-sales"], y["revenue"], 100))
    add("Net margin (%)", lambda y: _ratio(y["income"], y["revenue"], 100))
    add("Current ratio (times)", lambda y: _ratio(y["current-assets"], y["current-liabilities"]))
    add("Days receivable", lambda y: _ratio(y["receivables"], y["revenue"], 365))
    add("Days payable", lambda y: _ratio(y["payables"], y["cost-of-sales"] if sold else y["expenses"], 365))
    if stock:
        add("Days in inventory", lambda y: _ratio(y["inventory"], y["cost-of-sales"], 365))
    return out


def _bare(name: str) -> str:
    """An account's name as the agent is given it: its number and any word with a digit in it left out."""
    return " ".join(w for w in str(name or "").split() if not DIGIT.search(w)) or "An account"


def _moved(flag: str) -> str:
    if flag.startswith("Up"):
        return "went up"
    if flag.startswith("Down"):
        return "went down"
    return "is new this year" if flag == "New this year" else "has nothing in it this year"


def to_ask(wp: dict) -> list[dict]:
    """What an analytical review asks management about: each flagged account, then each flagged ratio, numbered from
    one, with its name and how it moved (never a figure)."""
    got = [(r.get("account"), r.get("flag")) for r in wp.get("figures") or [] if r.get("flag")]
    got += [(r.get("ratio"), r.get("flag")) for r in wp.get("ratios") or [] if r.get("flag")]
    return [{"n": i, "about": _bare(name), "label": name, "moved": _moved(flag)}
            for i, (name, flag) in enumerate(got, 1)]


def _year_rows(hub, f: dict) -> list[dict]:
    """The rows the file's materiality is worked out from: its trial balance, else the year's final one, else the
    year as the books stand (before the year is final)."""
    tb = pack._read(hub, f.get("trial_balance"))
    if tb:
        return tb.get("rows") or []
    client, day = pack._ref(f.get("client")), str(f.get("year_end") or "")[:10]
    tbs = [t for t in pack._client_records(hub, client, "TrialBalance")
           if t.get("status") == "final" and str(t.get("as_of") or "")[:10] == day]
    if tbs:
        return tbs[-1].get("rows") or []
    end = pack._as_day(day)
    return lib.reports.trial_balance(hub, client, end).get("rows") or [] if end else []


def _materiality(hub, actor, run, file_ref: str) -> dict:
    """The file's materiality worked out again from its benchmark, its share and the year's figures, and written
    when it changed; for an audit, performance materiality and what is clearly trivial too (CAS 320, 450), as their
    shares of it (75 and 5 where none is chosen). The file as it is after."""
    f = pack._read(hub, file_ref) or {}
    if not (f.get("materiality_benchmark") and f.get("materiality_percent") is not None):
        return f
    base, mat = materiality_of(_year_rows(hub, f), f["materiality_benchmark"], f["materiality_percent"])
    values = {"materiality_base": base, "materiality": mat}
    if f.get("kind") == "audit":
        values.update(lib.audit.levels(mat, f.get("performance_percent"), f.get("trivial_percent")))
    if any(pack._dec(f.get(k), None) != v for k, v in values.items()):
        lib.ledger._write(hub, actor, file_ref, run, f, values)
        f = pack._read(hub, file_ref) or f
    return f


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
    """accounting.assurance-independence: each of the engagement's team, and its quality reviewer, is asked to declare their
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
    """accounting.assurance-plan: the file's planning papers, by its kind; and, once the year's trial balance is final, the
    year taken onto the file (:func:`take_year`)."""
    hub, ref = engine.hub, run["record"]
    f = pack._read(hub, ref) or {}
    made = []
    for pref, name, area, kind, how, what in PLANNING.get(f.get("kind"), []):
        got = _paper(hub, actor, run, f, pref, {"name": name, "area": area, "kind": kind, "prepare": how,
                                                "instructions": what})
        if got:
            made.append(got)
    if f.get("kind") == "audit":
        made += audit_planning(hub, actor, run, f, _today(engine).isoformat())
    taken = take_year(hub, actor, run, ref)
    made += taken.get("made") or []
    return {"made": made, "summary": (", ".join(hub.key_of(m) or m for m in made) + " put on the file."
                                      if made else "The file's papers are on it already.")}


def audit_planning(hub, actor, run, f: dict, today: str) -> list[str]:
    """What an audit's planning starts with besides its memos: the firm's library of procedures, where it has none yet
    (made as drafts, for a partner or manager to approve); the two fraud risks the standard presumes (CAS 240.26 and
    .31), each once; and the audit plan paper (A-3), which lists each risk against its procedures as they are
    answered."""
    ref = _file_ref(f)
    if not hub.records.search("AuditProcedure", limit=1):
        lib.audit.seed_procedures(hub, actor)
    have = {r.get("presumed") for r in lib.audit.risks_of(hub, ref) if r.get("presumed")}
    made = []
    for key, risk in lib.audit.FRAUD_RISKS.items():
        if key in have:
            continue
        rec = hub.create_record(actor, "AuditRisk", {
            "file": ref, "client": pack._ref(f.get("client")), "area": risk["area"],
            "assertions": risk["assertions"], "description": risk["description"], "inherent": risk["inherent"],
            "significant": True, "fraud": True, "presumed": key, "status": "identified",
            "identified_on": today}, run_id=run["id"])
        made.append(f"AuditRisk/{rec['id']}")
    got = _paper(hub, actor, run, f, "A-3", {
        "name": "Audit plan", "area": "planning", "kind": "plan", "prepare": "code",
        "plan": lib.audit.plan_rows(hub, ref) or None,
        "instructions": ("Listed in code from the risks on the file (CAS 300, 315, 330): each risk against the "
                         "procedures from the firm's library that answer it, and the reasons a presumption is "
                         "rebutted. It follows the risks as they are answered; reopen it, and have it reviewed again, "
                         "if a risk is changed after it is reviewed. Say in your conclusion whether the plan answers "
                         "the risks.")})
    return made + ([got] if got else [])


def act_again(engine, run, step, params, actor):
    """accounting.assurance-again: the record was sent back; its work is done again from where it is."""
    return {"summary": "Back to the work."}


def act_materiality(engine, run, step, params, actor):
    """accounting.assurance-materiality: planning done: a review's or an audit's materiality worked out in code, from the
    benchmark and share chosen and the year's figures (the books as they stand, until the year's trial balance is
    final); and the year taken onto the file if it is final (:func:`take_year`)."""
    hub, ref = engine.hub, run["record"]
    f = _materiality(hub, actor, run, ref)
    made = take_year(hub, actor, run, ref).get("made") or []
    f = pack._read(hub, ref) or f
    if f.get("kind") == "compilation" or f.get("materiality") is None:
        said = "A compilation plans no materiality." if f.get("kind") == "compilation" else "No materiality planned."
    else:
        said = (f"Materiality {pack._money(f['materiality'])}: {pack._plain(f.get('materiality_percent'))}% of "
                f"{BENCHMARK_WORDS.get(f.get('materiality_benchmark'), 'the benchmark')} of "
                f"{pack._money(f.get('materiality_base'))}.")
        if f.get("kind") == "audit" and f.get("performance_materiality") is not None:
            said += (f" Performance materiality {pack._money(f['performance_materiality'])} "
                     f"({pack._plain(f.get('performance_percent'))}%), clearly trivial {pack._money(f.get('trivial'))} "
                     f"({pack._plain(f.get('trivial_percent'))}%).")
    if made:
        said += " " + ", ".join(hub.key_of(m) or m for m in made) + " put on the file."
    return {"made": made, "summary": said}


# ---------------------------------------------------------------------------------------------- taking the year
def take_year(hub, actor, run, file_ref) -> dict:
    """The year's final trial balance (pinned) and the statements made from it, on the file; and the papers that
    are made from them: the lead sheets, worked out in code (one for a compilation; one an area for a review or an
    audit), and for a compilation the checklist for reading the statements; for a review with its materiality
    planned, the analytical procedures and the inquiries of management too. Nothing before the trial balance is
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
    if f.get("kind") != "compilation":
        f = _materiality(hub, actor, run, file_ref)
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
    if f.get("kind") in ("review", "audit") and f.get("materiality") is not None:
        made += review_papers(hub, actor, run, f, tref, rows)
    if f.get("kind") == "audit" and f.get("performance_materiality") is not None:
        made += lib.audit.audit_papers(hub, actor, run, f, tref, rows)
    return {"made": made}


def review_papers(hub, actor, run, f: dict, tref: str, rows: list[dict]) -> list[str]:
    """A review's or an audit's analytical procedures (C-1: each account and ratio this year and last, flagged in code
    against materiality; management is asked about each flag; CSRE 2400, or CAS 520) and its inquiries of management
    (C-2, a checklist)."""
    mat = pack._dec(f.get("materiality"), ZERO)
    audit = f.get("kind") == "audit"
    standard = "CAS 520" if audit else "CSRE 2400"
    made = []
    got = _paper(hub, actor, run, f, "C-1", {
        "name": "Analytical procedures", "area": "statements", "kind": "analytic", "prepare": "code",
        "trial_balance": tref, "figures": analytic_rows(rows, mat), "ratios": ratio_rows(rows),
        "instructions": (
            f"Worked out in code from the year's final trial balance ({standard}): each account this year and last, "
            f"flagged where it changed by a tenth or more of last year and by half of materiality "
            f"({pack._money(pack._cents(mat / 2))}) or more; and the ratios, flagged where they moved by a fifth or "
            f"more. Management is asked about each flag on the portal: record each answer and whether it explains "
            f"the flag. One it does not explain gets a paper of further procedures when this one goes for review.")})
    made += [got] if got else []
    got = _paper(hub, actor, run, f, "C-2", {
        "name": "Inquiries of management", "area": "statements", "kind": "checklist", "prepare": "person",
        "trial_balance": tref,
        "instructions": (f"Ask management each ({'CAS 240, 250, 315, 540, 550, 560 and 570' if audit else 'CSRE 2400'}) "
                         f"and record what they said: yes where it holds, and a no says why, in its comment. What "
                         f"they say here is confirmed in the representation letter."),
        "checklist": [{"item": i, "answer": None, "comment": None}
                      for i in (lib.audit.AUDIT_INQUIRIES if audit else REVIEW_INQUIRIES)]})
    made += [got] if got else []
    return made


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
    entity is a corporation, what the file says of its business (its name: the firm's other work for it is named
    apart, so it is not taken for what the entity does or for part of this engagement), and what the paper is for (no
    figure)."""
    client = pack._ref(f.get("client"))
    services = (pack._read(hub, client) or {}).get("services") or []
    return {"engagement": f.get("kind"), "basis": f.get("basis") or "aspe",
            "basis_words": lib.reports.BASIS_WORDS.get(f.get("basis") or "aspe", lib.reports.BASIS_WORDS["other"]),
            "intended_use": f.get("intended_use"), "corporation": lib.importing.corporation(hub, client),
            "entity": f.get("client_name"),
            "what_the_entity_does": "The file says only its name: what it does is to be found out from management.",
            "other_work_the_firm_does_for_it": [pack.SERVICE_WORDS.get(x, x).replace("your ", "its ")
                                                for x in services if x not in ASSURANCE],
            "paper": wp.get("name"), "topic": "controls" if wp.get("ref") == "A-2" or "internal control" in str(wp.get("name") or "").lower()
            else "understanding",
            "what_it_is_for": wp.get("instructions")}


def act_paper_open(engine, run, step, params, actor):
    """accounting.assurance-paper-open: a paper opened (or reopened): how it is prepared (a person, unless code or the agent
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
    if wp.get("kind") == "plan":  # the audit plan, listed again from the risks as they are now
        rows = lib.audit.plan_rows(hub, wp.get("file"))
        if lib.audit._plain_plan(wp.get("plan")) != lib.audit._plain_plan(rows):
            values["plan"] = rows or None
    if values:
        lib.ledger._write(hub, actor, ref, run, wp, values)
    prepare = values.get("prepare") or wp.get("prepare")
    draft = prepare == "agent" and not wp.get("body")
    flags = to_ask(wp) if wp.get("kind") == "analytic" and not wp.get("inquiries") else []
    ask = bool(flags) and not draft
    if draft:
        said = "The assurance agent drafts it."
    elif ask:
        said = f"The assurance agent words a question for management about each of its {len(flags)} flags."
    else:
        said = "An addendum to the archived file." if values.get("addendum_on") else "Open to prepare."
    return {"draft": draft, "ask": ask, "prepare": prepare, "for_memo": for_memo(hub, wp, f) if draft else None,
            "for_asking": for_asking(hub, f, flags) if ask else None, "summary": said}


def for_asking(hub, f: dict, flags: list[dict]) -> dict:
    """What the assurance agent needs to word the questions for management: the entity, and each flag's number,
    what it is about and how it moved (never a figure: code adds them when the questions are sent)."""
    client = pack._ref(f.get("client"))
    return {"engagement": f.get("kind"), "entity": f.get("client_name"),
            "corporation": lib.importing.corporation(hub, client),
            "to_ask": [{"n": a["n"], "about": a["about"], "moved": a["moved"]} for a in flags]}


def _question(text) -> str | None:
    words = " ".join(str(text or "").split())
    return words[:QUESTION_LIMIT] or None


def _figures_of(wp: dict, label: str) -> str:
    """A flag's figures in words, for management: this year's, last year's and how it moved."""
    row = next((r for r in wp.get("figures") or [] if r.get("account") == label), None)
    if row is not None:
        return (f"{pack._money(row.get('current'))} this year, {pack._money(row.get('prior'))} last year "
                f"({str(row.get('flag') or '').lower()})")
    row = next((r for r in wp.get("ratios") or [] if r.get("ratio") == label), None) or {}
    def num(v):
        return "—" if v is None else f"{pack._cents(v):,}"
    flag = str(row.get("flag") or "").lower()
    return f"{num(row.get('current'))} this year, {num(row.get('prior'))} last year ({flag})"


def act_inquiries_send(engine, run, step, params, actor):
    """accounting.assurance-inquiries-send: the questions the agent worded (``questions``, one a line: its number and the
    question; ``by``, who worded them), each flag's figures added in code, asked of the client on the portal in one
    message, and recorded on the paper for the preparer to write management's answers against. A flag with no
    question worded is asked in code's own words."""
    hub, ref = engine.hub, run["record"]
    wp = pack._read(hub, ref) or {}
    f = pack._read(hub, wp.get("file")) or {}
    flags = to_ask(wp)
    if not flags or wp.get("inquiries"):
        return {"summary": "Nothing to ask." if not flags else "Asked already."}
    words, _ = pack.parse_questions(params.get("questions"))
    rows, lines = [], []
    for a in flags:
        q = _question(words.get(a["n"])) or f"What explains the change in {a['about'].lower()} from last year?"
        rows.append({"about": a["label"], "question": q, "answer": None, "explained": None})
        lines.append(f"{a['n']}. {a['label']}: {_figures_of(wp, a['label'])}.\n   {q}")
    values = {"inquiries": rows}
    by = str(params.get("by") or "")
    if by and hub.db.members.get(by):
        values["drafted_by"] = by
    lib.ledger._write(hub, actor, ref, run, wp, values)
    client = pack._ref(f.get("client"))
    year = lib.reports._long_day(f.get("year_end"))
    word = "audit" if f.get("kind") == "audit" else "review"
    body = (f"As part of our {word} of your financial statements for the year ended {year}, we compared this "
            f"year's figures with last year's. Some changed more than we expected: please tell us what explains "
            f"each (reply here on the portal).\n\n" + "\n\n".join(lines) + "\n\nThank you.")
    got = pack._communication(engine, run, actor, client, step=step, channel="portal", about=ref,
                              subject=f"Questions from our {word}: the year ended {year}", body=body,
                              drafted_by=values.get("drafted_by"))
    return {**got, "asked": len(rows), "summary": f"{len(rows)} question{'' if len(rows) == 1 else 's'} sent to "
                                                  f"the client on the portal."}


def act_further(engine, run, step, params, actor):
    """accounting.assurance-further: the paper went for review: a flag management's answer did not explain gets a paper of
    further procedures of its own (``<ref>.<n>``, in the area of its account), unless it has one."""
    hub, ref = engine.hub, run["record"]
    wp = pack._read(hub, ref) or {}
    f = pack._read(hub, wp.get("file")) or {}
    if not f:
        return {"made": [], "summary": "No file."}
    rows = (pack._read(hub, wp.get("trial_balance") or f.get("trial_balance")) or {}).get("rows") or []
    group = {f"{r.get('number') or ''} {r.get('name') or ''}".strip(): r.get("group") for r in rows}
    made = []
    for i, q in enumerate(wp.get("inquiries") or [], 1):
        if q.get("explained") != "no":
            continue
        about = str(q.get("about") or "a flag")
        what = (f"The analytical procedures ({wp.get('ref')}) flagged {about}, and management's answer did not "
                f"explain it.\n\nAsked: {str(q.get('question') or '')[:500]}\n\nAnswered: "
                f"{str(q.get('answer') or '')[:600]}\n\nDesign and perform further procedures on it, enough to "
                f"conclude whether the statements are materially misstated there ({'CAS 330' if f.get('kind') == 'audit' else 'CSRE 2400'}): for example, vouch "
                f"the largest entries to their support, or recompute the balance. Say what you did and found.")
        got = _paper(hub, actor, run, f, f"{wp.get('ref')}.{i}", {
            "name": f"Further procedures: {about}"[:120], "area": GROUP_AREA.get(group.get(about) or "", "statements"),
            "kind": "procedure", "prepare": "person", "trial_balance": pack._ref(wp.get("trial_balance")) or None,
            "instructions": what[:2000]})
        made += [got] if got else []
    return {"made": made, "summary": (", ".join(hub.key_of(m) or m for m in made) + " put on the file."
                                      if made else "Each flag is explained.")}


def act_paper_write(engine, run, step, params, actor):
    """accounting.assurance-paper-write: the words the agent drafted (``body``; ``by``, who drafted them), on the paper, to be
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
    """accounting.assurance-note-open: a review note raised (or asked again): its file and client from its paper, and who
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
    """accounting.assurance-fs-acknowledged: the client approved the statements: on the year's engagement file, that is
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


# ---------------------------------------------------------------------------------- management's representations
def framework_words(basis) -> str:
    """The financial reporting framework, as a report or a letter names it."""
    if (basis or "aspe") == "aspe":
        return "Canadian accounting standards for private enterprises"
    return "the basis of accounting described in Note 1 to the financial statements"


def representation_text(f: dict, name: str, corp: bool, asked: int, uncorrected: list[dict] | None = None,
                        hub=None) -> str:
    """Management's written representations (CSRE 2400, CAS 580), in the standard's words: what the engagement is
    for, then what management confirms."""
    year = lib.reports._long_day(f.get("year_end"))
    frame = framework_words(f.get("basis"))
    audit = f.get("kind") == "audit"
    purpose = ("expressing an opinion on whether the financial statements present fairly, in all material respects, "
               f"the financial position of {name} as at {year}, and the results of its operations and its cash flows "
               f"for the year then ended in accordance with {frame}") if audit else \
        ("expressing a conclusion on whether anything has come to your attention that causes you to believe that "
         f"the financial statements are not prepared, in all material respects, in accordance with {frame}")
    inquiries = (f"The answers we gave to your inquiries, including those about the {asked} matters your "
                 f"analytical procedures raised, are complete and accurate." if asked else
                 "The answers we gave to your inquiries are complete and accurate.")
    confirm = [
        f"We have fulfilled our responsibilities, as set out in the terms of the engagement, for the preparation of "
        f"the financial statements in accordance with {frame}.",
        "We have provided you with all relevant information and access as agreed in the terms of the engagement, "
        "and all transactions have been recorded and are reflected in the financial statements.",
        "Related party relationships and transactions have been appropriately accounted for and disclosed.",
        f"All events after the date of the financial statements for which {frame} requires adjustment or disclosure "
        f"have been adjusted or disclosed.",
        "We have no knowledge of any fraud or suspected fraud affecting the entity involving management, employees "
        "or others, where the fraud could have a material effect on the financial statements.",
        "All known actual or possible litigation and claims whose effects should be considered in preparing the "
        "financial statements have been disclosed to you, and accounted for and disclosed.",
        "We have disclosed to you all known instances of non-compliance or suspected non-compliance with laws and "
        "regulations whose effects should be considered in preparing the financial statements.",
        "We have disclosed to you all information relevant to the entity's ability to continue as a going concern, "
        "and we have no plans or intentions that may materially affect the carrying value or classification of its "
        "assets and liabilities.",
        inquiries]
    if audit:
        listed = "\n".join(f"  - {str(m.get('description') or '').strip()}: {pack._money(m.get('amount'))}, "
                           f"{'overstated' if m.get('effect') == 'overstated' else 'understated'}"
                           for m in uncorrected or []) or "  - None."
        confirm += [
            "We acknowledge our responsibility for the design, implementation and maintenance of internal control to "
            "prevent and detect fraud and error.",
            "We have disclosed to you the results of our assessment of the risk that the financial statements may be "
            "materially misstated as a result of fraud, and all information we have about fraud or suspected fraud, "
            "and about allegations of fraud, affecting the entity.",
            "We believe the effects of the uncorrected misstatements are immaterial, individually and in the "
            "aggregate, to the financial statements as a whole. A summary of the uncorrected misstatements is "
            "included here:\n" + listed]
    word = "audit" if audit else "review"
    return "\n\n".join([
        "## Representation letter", f"To {pack.firm(hub)}, Chartered Professional Accountants",
        f"This representation letter is provided in connection with your {word} of the financial statements of "
        f"{name} for the year ended {year}, for the purpose of {purpose}.",
        "We confirm that, to the best of our knowledge and belief, having made such inquiries as we considered "
        "necessary for the purpose of appropriately informing ourselves:",
        "\n".join(f"- {c}" for c in confirm),
        f"Signed for the management of {name}, on the day shown with the signature."])


def _letter_for(hub, file_ref: str) -> dict | None:
    f = pack._read(hub, file_ref) or {}
    have = [r for r in pack._client_records(hub, pack._ref(f.get("client")), "RepresentationLetter")
            if pack._ref(r.get("file")) == file_ref and r.get("status") != "withdrawn"]
    return have[-1] if have else None


def act_representations(engine, run, step, params, actor):
    """accounting.assurance-representations: the work on a review's or an audit's file is done: management's representation
    letter is made, and its workflow writes it and sends it to the client to sign (none for a compilation; none made
    twice)."""
    hub, ref = engine.hub, run["record"]
    f = pack._read(hub, ref) or {}
    if f.get("kind") not in ("review", "audit"):
        return {"letter": None, "summary": "A compilation has no representation letter."}
    have = _letter_for(hub, ref)
    if have:
        return {"letter": f"RepresentationLetter/{have['id']}", "summary": "The representation letter is out already."}
    rec = hub.create_record(actor, "RepresentationLetter", {
        "file": ref, "client": pack._ref(f.get("client")), "client_name": f.get("client_name") or "",
        "kind": f["kind"], "year_end": str(f.get("year_end"))[:10], "status": "with-client"}, run_id=run["id"])
    lref = f"RepresentationLetter/{rec['id']}"
    return {"letter": lref, "summary": f"{hub.key_of(lref) or lref} goes to the client to sign."}


def act_letter_send(engine, run, step, params, actor):
    """accounting.assurance-letter-send: the representation letter written in the standard's words (counting the matters the
    analytical procedures asked about), made a PDF, and sent to the client on the portal to sign."""
    from nova import pdf
    hub, ref = engine.hub, run["record"]
    letter = pack._read(hub, ref) or {}
    fref = pack._ref(letter.get("file"))
    f = pack._read(hub, fref) or {}
    client = pack._ref(letter.get("client"))
    name = lib.reports._client_name(hub, client)
    asked = sum(len(w.get("inquiries") or []) for w in _papers(hub, fref) if w.get("kind") == "analytic")
    trivial = pack._dec(f.get("trivial"), ZERO)
    left = [m for m in lib.audit.misstatements_of(hub, fref) if m.get("status") in ("open", "uncorrected")
            and abs(pack._dec(m.get("amount"), ZERO)) >= trivial] if f.get("kind") == "audit" else []
    text = representation_text(f, name, lib.importing.corporation(hub, client), asked, left, hub)
    year = lib.reports._long_day(letter.get("year_end"))
    stem = f"Representations-{str(letter.get('year_end'))[:10]}-{re.sub(r'[^A-Za-z0-9]+', '-', name).strip('-')}"
    doc = hub.add_file(actor, "RepresentationLetter", pdf.render(f"{name} · Representation letter", text),
                       f"{stem}.pdf", "application/pdf")
    lib.ledger._write(hub, actor, ref, run, letter, {
        "body": text, "letter_pdf": doc, "sent_on": _today(engine).isoformat(),
        **({"uncorrected": lib.audit.misstatement_totals(left)["not_corrected"]} if f.get("kind") == "audit" else {})})
    word = "audit" if letter.get("kind") == "audit" else "review"
    got = pack._communication(
        engine, run, actor, client, step=step, channel="portal", about=ref, files=[doc],
        subject=f"Please sign: management's representations for our {word}",
        body=f"Our {word} of your financial statements for the year ended {year} is nearly done. As the standard "
             f"requires, management confirms in writing what it told us: please read the letter (attached) and sign "
             f"it on the portal, or tell us what you would like to ask first.")
    return {**got, "summary": "The representation letter sent to the client on the portal to sign."}


def act_represented(engine, run, step, params, actor):
    """accounting.assurance-represented: management signed the representation letter: the day, and how, on its engagement
    file."""
    hub, ref = engine.hub, run["record"]
    letter = pack._read(hub, ref) or {}
    fref = pack._ref(letter.get("file"))
    f = pack._read(hub, fref) or {}
    if not letter.get("client_signed_on") or not f:
        return {"summary": "Not signed: nothing recorded on the file."}
    lib.ledger._write(hub, actor, fref, run, f, {"represented_on": str(letter["client_signed_on"])[:10],
                                                 "represented_how": letter.get("client_signed_how") or "portal"})
    return {"file": fref, "summary": f"Management's representations on {hub.key_of(fref) or 'the file'}."}


# ---------------------------------------------------------------------------------------------- the report
def _compiled_what(name: str, corp: bool, year_end) -> str:
    equity = "retained earnings" if corp else "owner's equity"
    return (f"the balance sheet of {name} as at {lib.reports._long_day(year_end)}, the statements of income, "
            f"{equity} and cash flows for the year then ended")


def compilation_report(name: str, corp: bool, year_end, not_independent: bool, hub=None) -> str:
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
    out.append(firm_lines(hub))
    return "\n\n".join(out)


def _addressee(name: str, corp: bool) -> str:
    return f"To the shareholders of {name}" if corp else f"To the owner of {name}"


REVIEW_HEADINGS = {"qualified": "Qualified Conclusion", "qualified-scope": "Qualified Conclusion",
                   "adverse": "Adverse Conclusion", "disclaimer": "Disclaimer of Conclusion"}


def review_report(f: dict, name: str, corp: bool, not_independent: bool = False, hub=None) -> str:
    """The Independent Practitioner's Review Engagement Report (CSRE 2400), in its standard words, for the conclusion
    chosen on the file: unmodified, qualified (a misstatement, or evidence not obtained), adverse, or a disclaimer of
    conclusion (its basis paragraph in the file's words). A special-purpose basis says so, and why."""
    form = f.get("conclusion") or "unmodified"
    special = (f.get("basis") or "aspe") != "aspe"
    frame = framework_words(f.get("basis"))
    year = lib.reports._long_day(f.get("year_end"))
    equity = "retained earnings" if corp else "owner's equity"
    what = (f"the accompanying financial statements of {name} that comprise the balance sheet as at {year}, and the "
            f"statements of income, {equity} and cash flows for the year then ended, and a summary of significant "
            f"accounting policies and other explanatory information")
    # what the statements do not do: nothing suggests it (unmodified), or it is so (adverse)
    if special:
        holds = f"are not prepared, in all material respects, in accordance with {frame}"
    else:
        holds = (f"do not present fairly, in all material respects, the financial position of {name} as at {year}, "
                 f"and the results of its operations and its cash flows for the year then ended in accordance with "
                 f"{frame}")
    standards = "Canadian generally accepted standards for review engagements"
    fair = "preparation" if special else "preparation and fair presentation"
    out = ["## Independent Practitioner's Review Engagement Report", _addressee(name, corp),
           (f"We were engaged to review {what}." if form == "disclaimer" else f"We have reviewed {what}."),
           "### Management's Responsibility for the Financial Statements",
           f"Management is responsible for the {fair} of these financial statements in accordance with {frame}, and "
           f"for such internal control as management determines is necessary to enable the preparation of financial "
           f"statements that are free from material misstatement, whether due to fraud or error.",
           "### Practitioner's Responsibility"]
    if form == "disclaimer":
        out.append(f"Our responsibility is to express a conclusion on the accompanying financial statements based on "
                   f"conducting the review in accordance with {standards}. Because of the matter described in the "
                   f"Basis for Disclaimer of Conclusion paragraph, however, we were not able to obtain sufficient "
                   f"appropriate evidence to provide a basis for a review conclusion on these financial statements.")
    else:
        out += [f"Our responsibility is to express a conclusion on the accompanying financial statements based on our "
                f"review. We conducted our review in accordance with {standards}, which require us to comply with "
                f"relevant ethical requirements.",
                f"A review of financial statements in accordance with {standards} is a limited assurance engagement. "
                f"The practitioner performs procedures, primarily consisting of making inquiries of management and "
                f"others within the entity, as appropriate, and applying analytical procedures, and evaluates the "
                f"evidence obtained.",
                "The procedures performed in a review are substantially less in extent than, and vary in nature "
                "from, those performed in an audit conducted in accordance with Canadian generally accepted "
                "auditing standards. Accordingly, we do not express an audit opinion on these financial statements."]
    if form != "unmodified":
        out += [f"### Basis for {REVIEW_HEADINGS[form]}", str(f.get("modification_basis") or "").strip() or "—"]
    out.append(f"### {REVIEW_HEADINGS.get(form, 'Conclusion')}")
    if form == "qualified":
        out.append(f"Based on our review, except for the effects of the matter described in the Basis for Qualified "
                   f"Conclusion paragraph, nothing has come to our attention that causes us to believe that the "
                   f"financial statements {holds}.")
    elif form == "qualified-scope":
        out.append(f"Based on our review, except for the possible effects of the matter described in the Basis for "
                   f"Qualified Conclusion paragraph, nothing has come to our attention that causes us to believe "
                   f"that the financial statements {holds}.")
    elif form == "adverse":
        out.append(f"Based on our review, due to the significance of the matter described in the Basis for Adverse "
                   f"Conclusion paragraph, the financial statements {holds}.")
    elif form == "disclaimer":
        out.append("Because of the significance of the matter described in the Basis for Disclaimer of Conclusion "
                   "paragraph, we have not been able to obtain sufficient appropriate evidence to provide a basis for "
                   "a review conclusion on the financial statements. Accordingly, we do not express a conclusion on "
                   "these financial statements.")
    else:
        out.append(f"Based on our review, nothing has come to our attention that causes us to believe that the "
                   f"financial statements {holds}.")
    if special:
        use = str(f.get("intended_use") or "").strip().rstrip(".")
        out += ["### Emphasis of Matter – Basis of Accounting",
                f"Without modifying our conclusion, we draw attention to Note 1 to the financial statements, which "
                f"describes the basis of accounting. The financial statements are prepared "
                f"{'for ' + use[0].lower() + use[1:] if use else 'for a special purpose'}. As a result, the financial "
                f"statements may not be suitable for another purpose."]
    out.append(firm_lines(hub))
    return "\n\n".join(out)


REPORTS = {"compilation": lambda f, name, corp, ni, hub=None: compilation_report(name, corp, f.get("year_end"), ni, hub),
           "review": review_report,
           "audit": lambda f, name, corp, ni, hub=None: lib.audit.audit_report(f, name, corp, ni, hub)}


def act_report_draft(engine, run, step, params, actor):
    """accounting.assurance-report-draft: the report, in its standard's words (for a compilation, CSRS 4200's, saying so when
    anyone on the team said they are not independent; for a review, CSRE 2400's, in the conclusion chosen on the
    file), for the engagement partner to read and sign."""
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
    text = make(f, lib.reports._client_name(hub, client), lib.importing.corporation(hub, client), not_independent, hub)
    standard = lib.audit.report_standard(f) if f.get("kind") == "audit" else None
    lib.ledger._write(hub, actor, ref, run, f, {"report": text, **({"report_standard": standard} if standard else {})})
    return {"summary": f"The report drafted from its standard's wording{' (' + standard + ')' if standard else ''}."}


def _report_pdf(hub, actor, f: dict) -> dict:
    from nova import pdf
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
    """accounting.assurance-issue: the signed report, with the statements, as a PDF; sent to the client on the portal; the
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
    """accounting.assurance-archive: the file archived: each of its papers marked archived that day (none is reopened after)."""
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
    if kind == "audit" and got.get("topic") == "controls":
        body = "\n\n".join([
            "### Internal control relevant to the audit",
            "This memo records the firm's understanding of the entity's internal control (CAS 315). It is a "
            "starting point for the team: each part is to be confirmed with management, by inquiry, observation and "
            "walkthroughs, and what is found is written on this paper.",
            "### The control environment",
            f"{who} is run by its owners and a small staff. How management sets the tone, who oversees the financial "
            f"reporting, and how far the owners are involved in the day-to-day work is to be found out; so is "
            f"whether duties are separated where the entity's size allows.",
            "### The entity's process for assessing risk",
            "Whether management has a process to identify business risks relevant to financial reporting, and how it "
            "responds to them, is to be found out from management.",
            "### The information system and the controls over financial reporting",
            "How transactions are recorded in the books, who keeps them, how journal entries are authorized and "
            "approved, how bank accounts are reconciled and how the year's statements are prepared are to be found "
            "out and walked through. Controls over revenue, purchases, payroll and cash are the first to look at.",
            "### Monitoring of controls",
            "Whether management or an outside party reviews the controls and the books, and how a deficiency is "
            "reported and mended, is to be found out.",
            "### What follows for the audit",
            "Where a control is understood and found suitable, the team may plan to test it; otherwise the audit "
            "relies on substantive procedures. Any deficiency found is written on this paper and considered for "
            "communication to those charged with governance (CAS 265). The risk that management overrides controls "
            "is always present, and is answered by testing journal entries and estimates."])
        return {"body": _no_digits(body), "summary": "The controls memo drafted."}
    if kind == "audit":
        engagement = ("The firm audits the year's financial statements of the entity (an audit engagement, under the "
                      "Canadian Auditing Standards): an opinion of reasonable assurance, from a risk-based audit. It "
                      "is not a review.")
        work = ["### Where a material misstatement is likely",
                "Revenue (recognition and cut-off, a presumed fraud risk), receivables and valuation, payables and "
                "accruals (completeness), inventory where there is any, debt and the lender's covenants, and "
                "transactions with the shareholder or other related parties. Management override of controls is "
                "always a risk (CAS 240). Each is to be confirmed with management.",
                "### What we do",
                "We plan materiality, assess the risks and plan procedures that answer each from the firm's "
                "library. We confirm bank and loan balances directly with the bank and the lender, select samples "
                "and test them against their support, test journal entries picked out by code, and read the "
                "analytical procedures. We evaluate each misstatement found, obtain management's written "
                "representations and, where the firm's policy says, have the engagement reviewed by a partner who is "
                "not on the team, before the report is signed."]
    elif kind == "review":
        engagement = ("The firm reviews the year's financial statements of the entity (a review engagement, CSRE "
                      "2400): limited assurance, from inquiry and analytical procedures. It is not an audit.")
        work = ["### The accounting system", "Management keeps the books; the year's trial balance is final before "
                "the work on the statements begins. How the records are kept, and who keeps them, is to be found "
                "out from management.",
                "### Where a material misstatement is likely",
                "Revenue and receivables (cut-off, and amounts not collected), payables and accruals (completeness), "
                "and transactions with the shareholder or other related parties. Each is to be confirmed with "
                "management.",
                "### What we do",
                "We ask management about the statements and how they are prepared, compare the year's figures and "
                "ratios with last year's and ask about what changed more than expected, do further procedures where "
                "an answer does not explain a change, and obtain management's written representations before the "
                "report is signed."]
    else:
        engagement = (f"The firm compiles the year's financial statements of the entity from the information "
                      f"management provides (a {kind} engagement). We do not audit or review that information, and "
                      f"we give no assurance on it.")
        work = ["### What we do",
                "We compile the statements from the final trial balance, read them for anything obviously false or "
                "misleading, and obtain management's acknowledgement of its responsibility before the report is "
                "signed."]
    body = "\n\n".join([
        "### The engagement", engagement,
        "### The entity",
        f"{who} carries on business in Canada. Its books are kept so that its year's trial balance is final before "
        f"the statements are made from it.",
        "### The basis of accounting and what the statements are for",
        str(got.get("basis_words") or ""),
        "The statements are for the use agreed in the engagement letter. Management is responsible for them, for "
        "the information they are made from, and for the basis of accounting.", *work])
    return {"body": _no_digits(body), "summary": "The understanding memo drafted."}


def _no_digits(text: str) -> str:
    """Words with no figure in them: a standard named by its number keeps it."""
    keep = {m.span(): m.group(0) for m in NAMED.finditer(text)}
    out, at = [], 0
    for (a, b), named in sorted(keep.items()):
        out += [DIGIT.sub("", text[at:a]), named]
        at = b
    return "".join(out) + DIGIT.sub("", text[at:])


def guard_assurance_inquiries(values, ctxview, hub=None):
    """The questions the assurance agent words for management: one for each flag it was given, by its number, and no
    other; with no figure in them (code adds each flag's figures), in plain text, short, and quoting no SIN or business
    number."""
    asking = ((ctxview.get("context") or {}).get("open") or {}).get("for_asking") or {}
    wanted = [int(a["n"]) for a in asking.get("to_ask") or [] if a.get("n") is not None]
    rows = pack._rows(values.get("questions"))
    words, out = pack.parse_questions(rows)
    seen: dict[int, int] = {}
    for raw in rows:
        m = re.match(r"^\s*#?(\d+)", raw)
        if m:
            seen[int(m[1])] = seen.get(int(m[1]), 0) + 1
    out += [f"question {n} is written {k} times: write one for each number" for n, k in sorted(seen.items()) if k > 1]
    out += [f"there is no flag {n} (they are {', '.join(str(x) for x in wanted) or 'none'}): ask only about those"
            for n in sorted(words) if n not in wanted]
    missing = [str(n) for n in wanted if not (words.get(n) or "").strip()]
    if missing:
        out.append(f"no question for {', '.join(missing)}: write one for each number ({missing[0]}: what explains "
                   f"the change?)")
    for n, q in sorted(words.items()):
        at = _figure_at(q)
        if at is not None:
            out.append(f"question {n} has a figure in it, {at}: write no amount, date, year, percentage or number "
                       f"(code adds the figures); say \"this year\" and \"last year\"")
        if TAG.search(q):
            out.append(f"question {n} has an HTML tag in it: write plain text")
        if len(q) > QUESTION_LIMIT:
            out.append(f"question {n} is {len(q)} characters: keep it to {QUESTION_LIMIT}")
    return out + pack.guard_no_identifiers({"questions": "\n".join(rows), "summary": values.get("summary")}, ctxview)


def standin_assurance_inquiries(ctx):
    """Stands in for the assurance agent: a plain question for each flag, by what it is about and how it moved."""
    got = (ctx["context"].get("open") or {}).get("for_asking")
    if not got or not got.get("to_ask"):
        return {"answer": {}, "escalate": True, "reason": "there was nothing flagged to ask about"}
    def asked(a):
        moved = str(a.get("moved") or "changed")
        since = " compared with last year" if moved.startswith("went") else ""
        return _no_digits(f"{a['about']} {moved}{since}. What explains the change: what happened in the business, "
                          f"or how it was recorded?")
    words = [asked(a) for a in got["to_ask"]]
    return {"questions": [f"{a['n']}: {w[:1].upper()}{w[1:]}" for a, w in zip(got["to_ask"], words)],
            "summary": "A question worded for each of the flags."}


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


ACTIONS = {"accounting.assurance-independence": act_independence, "accounting.assurance-plan": act_plan, "accounting.assurance-again": act_again,
           "accounting.assurance-paper-open": act_paper_open, "accounting.assurance-paper-write": act_paper_write,
           "accounting.assurance-note-open": act_note_open, "accounting.assurance-fs-acknowledged": act_fs_acknowledged,
           "accounting.assurance-report-draft": act_report_draft, "accounting.assurance-issue": act_issue,
           "accounting.assurance-archive": act_archive, "accounting.assurance-materiality": act_materiality,
           "accounting.assurance-inquiries-send": act_inquiries_send, "accounting.assurance-further": act_further,
           "accounting.assurance-representations": act_representations, "accounting.assurance-letter-send": act_letter_send,
           "accounting.assurance-represented": act_represented}
GUARDS = {"accounting-assurance-memo": guard_assurance_memo, "accounting-assurance-inquiries": guard_assurance_inquiries}
STANDINS = {"accounting-assurance-memo": standin_assurance_memo, "accounting-assurance-inquiries": standin_assurance_inquiries}
SUMMARIES = {"EngagementFile": summary_file, "WorkingPaper": summary_paper, "ReviewNote": summary_note,
             "Independence": summary_independence}
