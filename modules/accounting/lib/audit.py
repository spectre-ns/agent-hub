"""AUDIT (accounting 1.25): an audit under the Canadian Auditing Standards, on the engagement file of lib/assurance.py.

Planning (CAS 300, 315, 320, 240). Materiality is code's: overall from the benchmark and share the manager chooses,
then performance materiality and what is clearly trivial as shares of it (:func:`levels`). Risks of material
misstatement are records (AuditRisk) by area and assertion; code puts the two the standard presumes on every file
(improper revenue recognition, management override of controls: :func:`presumed_risks`) and a person answers each by
the response planned and procedures drawn from the firm's library, a library of records a partner or manager approves,
signed (AuditProcedure; :data:`PROCEDURES`, :func:`seed_procedures`). The audit plan paper lists each risk against its
procedures (:func:`plan_rows`).

Fieldwork (CAS 530, 505, 240, 520). Code sizes a sample from performance materiality and the risk's assurance factor,
and selects it, by monetary unit or at random, from a seed it records (:func:`select`: a hash of the seed, so the same
seed and population give the same sample on any machine). It sends the requests to confirm bank and loan balances
(BalanceConfirmation: written by code, released only by a signed approval, sent through the outbox to the party's own
address). It picks out the journal entries to test by its criteria (:func:`je_flags`: posted after the year end, round
amounts, unusual accounts, weekends, unusual posters). Analytical procedures are the review's (lib/assurance.py).

Completion (CAS 450, 560, 570, 580, 260, 265, 700, 705, 706, CSQM 2). Each item tested that differs is a
misstatement, and a sample's projection another (:func:`project`); the total not corrected is weighed against
materiality in code (:func:`misstatement_totals`, :func:`evaluate`), and an opinion cannot be unmodified when it
reaches it. Code writes to those charged with governance, and drafts the auditor's report from its templates
(:func:`audit_report`, :func:`report_standard`). Where the firm's policy says (``[practice.accounting.assurance]
quality_review``), the engagement quality review is signed, by a reviewer off the team, before the report is dated.

Every figure and every selection here is code's. A model words a memo (assurance-memo, with no figure in it) and a
question; it never works out materiality, selects a sample, totals a misstatement or concludes. A person signs.

Run as a module of the pack's code (the hub hashes it with pack.py): it sees ``pack`` and ``lib``.
"""
import hashlib
import re
import secrets
from datetime import date, timedelta
from decimal import ROUND_CEILING, Decimal

ZERO = Decimal(0)
PERFORMANCE_DEFAULT = Decimal(75)   # performance materiality, a share of materiality (CAS 320.11): usually 50 to 75
TRIVIAL_DEFAULT = Decimal(5)        # clearly trivial, a share of materiality (CAS 450.A2): usually 3 to 5
# a sample's assurance factor, by the risk it answers: the reliability factor for zero misstatements expected, at 95%,
# 90% and 80% confidence (the interval is performance materiality over it)
RELIABILITY = {"high": Decimal("3.0"), "moderate": Decimal("2.3"), "low": Decimal("1.6")}
RATING = {"low": 0, "moderate": 1, "high": 2}
OPEN_RISK = ("identified",)
# journal entries (CAS 240.33): an entry is picked out for each criterion it meets
ROUND_MULTIPLE = Decimal(1000)
ROUND_FLOOR = Decimal(1000)
POSTER_SHARE = Decimal("0.05")      # someone who posted fewer than a twentieth of the year's entries is unusual
SELDOM_USED = 1                     # an account used in one entry or fewer in the year
UNUSUAL_GROUPS = ("suspense", "clearing", "shareholder-loan", "retained-earnings", "share-capital", "owner-capital",
                  "drawings")
OPENINGS = ("opening",)
SUMMARY_LIMIT = 300

FRAUD_RISKS = {
    "revenue": {"area": "revenue", "assertions": ["occurrence", "accuracy", "cut-off"], "inherent": "high",
                "description": "Improper revenue recognition: revenue is recorded that was not earned, or in the "
                               "wrong year (a presumed fraud risk, CAS 240.26)."},
    "override": {"area": "statements", "assertions": ["occurrence", "completeness", "presentation"],
                 "inherent": "high",
                 "description": "Management override of controls: journal entries and estimates are used to alter "
                                "the statements (a presumed fraud risk, CAS 240.31)."}}

# the firm's library, as the pack seeds it: (code, name, area, assertions, how, sample method, what the preparer does)
PROCEDURES = [
    ("REV-1", "Revenue: vouch sales to invoices and cash receipts", "revenue", ["occurrence", "accuracy"], "sample",
     "mus", "Agree each item selected to the customer's invoice and the cash received (or the shipping or service "
     "record), and re-compute the amount. Say what you looked at, and whether it agrees."),
    ("REV-2", "Revenue: cut-off at the year end", "revenue", ["cut-off", "completeness"], "sample", "random",
     "For each item selected, agree its date to the delivery or service record, and decide whether it belongs to "
     "this year or the next."),
    ("CASH-1", "Cash: confirm each bank balance, and reconcile it", "cash", ["existence", "completeness"],
     "confirmation", None, "Confirm each bank balance with the bank, directly (the confirmations on the file), and "
     "agree each to the client's reconciliation at the year end."),
    ("RECV-1", "Receivables: confirm the largest balances with customers", "receivables", ["existence", "valuation"],
     "other", None, "Add a confirmation to the file for each of the largest customer balances (CAS 505), and "
     "perform alternative procedures on any that is not replied to: subsequent receipts and the invoices."),
    ("RECV-2", "Receivables: subsequent receipts and the allowance", "receivables", ["valuation"], "other", None,
     "Agree the balances at the year end to the cash received after it, and assess the allowance for doubtful "
     "accounts against what is still owing."),
    ("INV-1", "Inventory: attend the count and test the costing", "inventory", ["existence", "valuation"], "sample",
     "mus", "Attend the count, and agree the cost of each item selected to a supplier's invoice, testing that it is "
     "stated at the lower of cost and net realizable value."),
    ("CAP-1", "Capital assets: vouch the additions, and test the amortization", "capital-assets",
     ["existence", "valuation", "rights"], "sample", "mus", "Agree each addition selected to its invoice, and "
     "confirm the entity owns the asset; recompute the amortization."),
    ("PAY-1", "Payables: search for unrecorded liabilities", "payables", ["completeness", "cut-off"], "sample",
     "random", "For each item selected, agree it to the supplier's invoice and the date of delivery, and decide "
     "whether it is recorded in the right year. Read the payments made after the year end."),
    ("DEBT-1", "Debt: confirm each loan, and test the covenants", "debt", ["existence", "presentation"],
     "confirmation", None, "Confirm each loan with the lender, directly (the confirmations on the file), and test "
     "the covenants the lender requires and the disclosure in the statements."),
    ("EXP-1", "Expenses: vouch to supporting invoices", "expenses", ["occurrence", "accuracy"], "sample", "mus",
     "Agree each item selected to the supplier's invoice and the evidence of delivery or service, and re-compute "
     "the amount; check the account it is coded to."),
    ("EQ-1", "Equity: agree the changes to the minute book and the share records", "equity", ["rights"], "other",
     None, "Read the minutes and the share register: agree each dividend, share issue and shareholder loan "
     "movement to the approval for it."),
    ("JE-1", "Journal entries: test those code picks out (CAS 240.33)", "statements",
     ["occurrence", "completeness", "presentation"], "journal-entries", None,
     "Test each journal entry code picked out by its criteria (posted after the year end, round amounts, unusual "
     "accounts, weekends, unusual posters): agree it to its support, and ask who approved it and why it was made."),
    ("MGT-1", "Estimates and unusual transactions: review for management bias", "statements",
     ["valuation", "presentation"], "other", None, "Review each significant estimate for bias (CAS 540) and each "
     "significant unusual transaction for its business purpose (CAS 240.33), and conclude on both."),
]
# the engagement quality review's checklist (CSQM 2): what the reviewer evaluates
QUALITY_ITEMS = [
    "The significant risks, and the engagement team's responses to them, were appropriate, including the presumed "
    "fraud risks.",
    "Materiality, performance materiality and what is clearly trivial were set appropriately.",
    "The engagement team's evaluation of its independence, and of the firm's, was appropriate.",
    "The misstatements found, and those left uncorrected, were evaluated appropriately against materiality.",
    "The significant judgements, and the consultation on difficult or contentious matters, were appropriate.",
    "The engagement team's conclusion on going concern, and on subsequent events, was appropriate.",
    "The financial statements and the proposed auditor's report were reviewed, and the report is appropriate in the "
    "circumstances.",
    "The significant judgements and the conclusions reached were discussed with the engagement partner, and the "
    "review is documented on the file.",
]
SUBSEQUENT_ITEMS = [
    "We read the minutes of meetings of shareholders, directors and committees held after the year end.",
    "We inquired of management about events after the year end, and about how they have been identified.",
    "We read the latest interim financial information and the cash and credit position since the year end.",
    "We inquired about claims, litigation and commitments since the year end, and read the lawyer's reply.",
    "No event after the year end, up to the date of the report, needs the statements to be adjusted.",
    "No event after the year end, up to the date of the report, needs to be disclosed in the statements.",
    "We asked management again for any facts that became known to it after the report's date, before issuing it.",
]
GOING_CONCERN_ITEMS = [
    "We evaluated management's assessment of the entity's ability to continue as a going concern, for at least twelve "
    "months from the year end.",
    "We considered the financial, operating and other conditions that may cast doubt: losses, working capital, "
    "defaults, loss of key customers, and the lender's covenants.",
    "We evaluated management's plans for future actions, and whether they are feasible.",
    "We asked management for any events or conditions beyond the period it assessed.",
    "Where an uncertainty exists, the statements disclose it, and its note is on the file.",
]
AUDIT_INQUIRIES = [
    "Fraud: management has told us how it assesses the risk of fraud, and knows of no fraud or suspected fraud, and of "
    "no allegation of one, affecting the entity (CAS 240).",
    "Going concern: management knows of no event or condition that casts doubt on the entity's ability to continue "
    "in business for the coming year (CAS 570).",
    "Related parties: management named every related party, and every transaction with one is recorded and disclosed "
    "(CAS 550).",
    "Laws and regulations: management knows of no breach that would affect the statements, taxes and remittances "
    "included (CAS 250).",
    "Litigation and claims: management knows of no claim or lawsuit, actual or threatened, beyond those disclosed.",
    "Subsequent events: nothing happened after the year end that needs adjusting or disclosing in the statements "
    "(CAS 560).",
    "Accounting estimates: management told us of each significant estimate, how it was made, and what it depends on "
    "(CAS 540).",
    "Significant or unusual transactions: management told us of each, and how it is accounted for.",
    "Internal control: management told us how it designs, implements and maintains controls over financial "
    "reporting, and of any deficiency it knows of (CAS 315).",
]
EQR_STANDARD = "CSQM 2"
AREA_NAMES = {"cash": "Cash", "receivables": "Receivables and prepaid expenses", "inventory": "Inventory",
              "capital-assets": "Capital assets", "payables": "Payables and accrued liabilities", "debt": "Debt",
              "equity": "Equity", "revenue": "Revenue", "expenses": "Expenses",
              "statements": "The statements as a whole"}


# ------------------------------------------------------------------------------------------------- the library
def seed_procedures(hub, actor) -> list[str]:
    """The pack's procedures not in the firm's library yet (by code), made as drafts by ``actor``: the references made.
    A partner or manager approves each, signed, before an audit plan may link it; one the firm has is left as it has
    it."""
    have = {p.get("code") for p in hub.records.search("AuditProcedure", limit=None)}
    made = []
    for code, name, area, assertions, how, method, what in PROCEDURES:
        if code in have:
            continue
        data = {"code": code, "name": name, "area": area, "assertions": assertions, "kind": how,
                "instructions": what, "status": "draft",
                **({"sample_method": method} if method else {})}
        made.append(f"AuditProcedure/{hub.create_record(actor, 'AuditProcedure', data)['id']}")
    return made


def procedure(hub, ref) -> dict | None:
    return pack._read(hub, ref)


# --------------------------------------------------------------------------------------------- the firm's policy
def quality_review_kinds(hub) -> tuple:
    """The kinds of engagement the firm's policy gives an engagement quality review (``[practice.accounting.assurance]
    quality_review``; every audit, where it says nothing)."""
    said = (pack.settings(hub).get("assurance") or {}).get("quality_review")
    return tuple(said) if isinstance(said, (list, tuple)) else ("audit",)


def quality_review_required(hub, kind) -> bool:
    return kind in quality_review_kinds(hub)


def reviewer_problems(hub, kind, reviewer, team) -> list[str]:
    """What is wrong with the quality reviewer a file or an engagement names, for a kind of engagement the firm's
    policy gives a review: none named, or one on the team."""
    if not quality_review_required(hub, kind):
        return []
    if not reviewer:
        return [f"the firm's policy gives {'an' if kind == 'audit' else 'a'} {kind} an engagement quality review "
                f"({EQR_STANDARD}): name its quality reviewer, a partner who is not on the engagement team"]
    if reviewer in (team or []):
        return [f"the engagement quality reviewer is on the engagement team: it names a reviewer off the team "
                f"({EQR_STANDARD})"]
    return []


# --------------------------------------------------------------------------------------------------- materiality
def levels(materiality, performance_percent=None, trivial_percent=None) -> dict:
    """Performance materiality and what is clearly trivial, as shares of materiality (CAS 320.11, 450.A2): ``{
    performance_percent, performance_materiality, trivial_percent, trivial}``, the shares as chosen (75 and 5 where
    none is), each amount to the cent."""
    mat = pack._dec(materiality, None)
    pp = pack._dec(performance_percent, PERFORMANCE_DEFAULT)
    tp = pack._dec(trivial_percent, TRIVIAL_DEFAULT)
    if mat is None:
        return {"performance_percent": pp, "performance_materiality": None, "trivial_percent": tp, "trivial": None}
    return {"performance_percent": pp, "performance_materiality": pack._cents(mat * pp / 100),
            "trivial_percent": tp, "trivial": pack._cents(mat * tp / 100)}


# ------------------------------------------------------------------------------------------------------ sampling
def _draw(seed, i: int, n: int) -> int:
    """The ``i``-th number drawn from ``seed``, from 0 up to ``n`` less one: a hash of the two, so the same seed gives
    the same draws on any machine and any version of Python."""
    h = hashlib.sha256(f"{int(seed)}:{i}".encode()).digest()
    return int.from_bytes(h[:8], "big") % max(1, n)


def _cents(v) -> int:
    return int((pack._dec(v, ZERO) * 100).to_integral_value())


def new_seed() -> int:
    """A seed for a sample, drawn from the system's source of randomness: recorded with the sample so it is redone."""
    return secrets.randbelow(2 ** 31)


def assurance_factor(level) -> Decimal:
    return RELIABILITY.get(level or "moderate", RELIABILITY["moderate"])


def sample_interval(performance, factor) -> Decimal | None:
    """The sampling interval: performance materiality over the assurance factor (CAS 530.A11), to the cent; None with
    no performance materiality to size it from."""
    perf = pack._dec(performance, None)
    if not perf or perf <= 0 or not factor:
        return None
    return max(pack._cents(perf / factor), Decimal("0.01"))


def _split(items, interval) -> tuple[list, list]:
    """The items at least as large as the interval (each tested in full) and the rest."""
    iv = _cents(interval)
    return ([i for i in items if _cents(i["amount"]) >= iv], [i for i in items if _cents(i["amount"]) < iv])


def select(items: list[dict], method: str, interval, seed) -> dict:
    """The sample from ``items`` (each ``{item, account, amount, ...}``, in the order they are given), by ``method``
    ("mus": monetary-unit sampling, a systematic selection at the interval from a start drawn from the seed; "random":
    as many items as the interval sizes, drawn from the seed). An item as large as the interval is always selected.
    ``{"rows", "population", "count", "top", "size"}``: ``rows`` are the items selected, each with its ``why``, in the
    order given. The same items, method, interval and seed give the same rows."""
    interval = pack._dec(interval, None)
    pop = sum((pack._dec(i["amount"], ZERO) for i in items), ZERO)
    out = {"rows": [], "population": pack._cents(pop), "count": len(items), "top": 0, "size": 0}
    if not items or not interval:
        return out
    top, rest = _split(items, interval)
    chosen: dict[int, str] = {id(i): "Larger than the interval: tested in full" for i in top}
    iv = _cents(interval)
    if method == "random":
        size = int((sum((pack._dec(i["amount"], ZERO) for i in rest), ZERO) / interval).to_integral_value(
            ROUND_CEILING)) if rest else 0
        idx = list(range(len(rest)))
        for k in range(min(size, len(idx))):
            j = k + _draw(seed, k, len(idx) - k)
            idx[k], idx[j] = idx[j], idx[k]
        for k in sorted(idx[:min(size, len(idx))]):
            chosen[id(rest[k])] = "Drawn at random"
    else:
        pos, cum = _draw(seed, 0, iv), 0
        for i in rest:
            hi = cum + _cents(i["amount"])
            if pos < hi:
                chosen[id(i)] = "Selected at the interval"
                pos += iv
            cum = hi
    out["rows"] = [{**i, "why": chosen[id(i)]} for i in items if id(i) in chosen]
    out["top"], out["size"] = len(top), len(out["rows"])
    return out


def _table_rows(sel: dict) -> list[dict]:
    return [{"item": r["item"], "account": r.get("account"), "amount": pack._cents(r["amount"]), "why": r["why"],
             "result": None, "difference": None, "comment": None} for r in sel["rows"]]


def project(rows: list[dict], method: str, interval, population) -> dict:
    """What a sample's tested items say of the whole population (CAS 530.14), beyond the misstatements found in them:
    ``{"over": ..., "under": ..., "found_over": ..., "found_under": ...}``, each to the cent. ``rows``: the items
    tested, each with its ``amount`` and (where it differs) its ``difference``, positive when overstated. By monetary
    unit, an item below the interval projects its tainting (its misstatement over its amount) times the interval; by
    random selection, the sample's misstatement over its amount is applied to the population left after the items
    tested in full. An item at least as large as the interval is a misstatement of just that size."""
    interval = pack._dec(interval, None)
    out = {"over": ZERO, "under": ZERO, "found_over": ZERO, "found_under": ZERO}
    if not interval:
        return out
    iv = _cents(interval)
    small = [r for r in rows if _cents(r.get("amount")) < iv]
    for r in rows:
        d = pack._dec(r.get("difference"), ZERO) if r.get("result") == "differs" else ZERO
        out["found_over" if d > 0 else "found_under"] += abs(d)
    if method == "random":
        tested = sum((pack._dec(r.get("amount"), ZERO) for r in small), ZERO)
        top = sum((pack._dec(r.get("amount"), ZERO) for r in rows if _cents(r.get("amount")) >= iv), ZERO)
        rest_pop = pack._dec(population, ZERO) - top
        for side, sign in (("over", 1), ("under", -1)):
            found = sum((abs(pack._dec(r.get("difference"), ZERO)) for r in small
                         if r.get("result") == "differs" and pack._dec(r.get("difference"), ZERO) * sign > 0), ZERO)
            if tested and rest_pop > 0 and found:
                out[side] = max(ZERO, pack._cents(found / tested * rest_pop) - pack._cents(found))
    else:
        for r in small:
            d = pack._dec(r.get("difference"), ZERO) if r.get("result") == "differs" else ZERO
            amount = pack._dec(r.get("amount"), ZERO)
            if d and amount:
                extra = pack._cents(abs(d) / amount * interval) - pack._cents(abs(d))
                out["over" if d > 0 else "under"] += max(ZERO, extra)
    return {k: pack._cents(v) for k, v in out.items()}


# --------------------------------------------------------------------------------------------- the books' entries
def year_entries(hub, client_ref, frm: date, through: date) -> list[dict]:
    """The client's posted entries dated in the year, the balances brought in (an opening entry, or a trial balance
    imported) left out: what the year's activity is made of. In date order."""
    out = []
    for e in pack._client_records(hub, client_ref, "JournalEntry"):
        d = pack._as_day(e.get("date"))
        if e.get("status") != "posted" or d is None or d < frm or d > through:
            continue
        if e.get("kind") in OPENINGS or str(e.get("their_ref") or "").startswith("tb-"):
            continue
        out.append(e)
    return sorted(out, key=lambda e: (str(e.get("date")), str(e.get("number") or ""), str(e.get("id"))))


def posters_of(hub, entries) -> dict[str, str]:
    """Who made each entry (by its id): its preparer, else whoever wrote its first version."""
    got = {e["id"]: e.get("prepared_by") for e in entries if e.get("prepared_by")}
    missing = [e["id"] for e in entries if e["id"] not in got]
    if missing:
        for row in hub.db.record_versions.find({"type": "JournalEntry", "id": {"$in": missing}, "version": 1}):
            got[row["id"]] = row.get("actor")
    return {k: str(v) for k, v in got.items() if v}


def _account_name(a) -> str:
    return f"{a.get('number') or ''} {a.get('name') or ''}".strip()


def gl_items(entries, accounts, area) -> list[dict]:
    """The lines of ``entries`` on the accounts of one area of the statements, each an item to sample: its entry, its
    date and words, its account and its amount (a line is on one side only)."""
    mine = {f"Account/{a['id']}": a for a in accounts
            if lib.assurance.GROUP_AREA.get(a.get("group") or "") == area}
    out = []
    for e in entries:
        for n, ln in enumerate(e.get("lines") or [], 1):
            a = mine.get(pack._ref(ln.get("account")))
            amount = abs(pack._dec(ln.get("debit"), ZERO) - pack._dec(ln.get("credit"), ZERO))
            if a is None or not amount:
                continue
            what = str(ln.get("memo") or e.get("description") or "")[:70]
            out.append({"item": f"{e.get('number') or 'JE'} {str(e.get('date'))[:10]} {what}".strip()[:200],
                        "account": _account_name(a), "amount": pack._cents(amount), "entry": f"JournalEntry/{e['id']}",
                        "line": n})
    return out


def je_flags(entries, accounts, posters: dict, year_end: date, *, round_floor=ROUND_FLOOR) -> list[dict]:
    """The journal entries to test (CAS 240.33), each with every criterion it meets: ``[{entry, item, account, amount,
    why: [...]}]``, in the order given; an entry that meets none is not picked out.

    - posted after the year end: an entry made by a person here (not one imported) whose posting day is after it;
    - a round amount: its total a multiple of a thousand dollars, of at least ``round_floor``;
    - unusual accounts: a line on a suspense, clearing, equity, drawings or shareholder-loan account, or on an account
      used in one entry or fewer in the year;
    - a weekend: dated on a Saturday or a Sunday;
    - an unusual poster: made by someone who made fewer than a twentieth of the year's entries (there being more than
      one who did)."""
    by_ref = {f"Account/{a['id']}": a for a in accounts}
    use: dict[str, int] = {}
    for e in entries:
        for ref in {pack._ref(ln.get("account")) for ln in e.get("lines") or []}:
            use[ref] = use.get(ref, 0) + 1
    made: dict[str, int] = {}
    for e in entries:
        who = posters.get(e["id"])
        if who:
            made[who] = made.get(who, 0) + 1
    total = len(entries)
    rare = {w for w, n in made.items() if Decimal(n) < POSTER_SHARE * total} if len(made) > 1 else set()
    out = []
    for e in entries:
        why = []
        d = pack._as_day(e.get("date"))
        posted = pack._as_day(e.get("posted_on"))
        if e.get("source") != "import" and posted and posted > year_end:
            why.append("Posted after the year end")
        amount = sum((pack._dec(ln.get("debit"), ZERO) for ln in e.get("lines") or []), ZERO)
        if amount >= round_floor and amount % ROUND_MULTIPLE == 0:
            why.append("Round amount")
        refs = [pack._ref(ln.get("account")) for ln in e.get("lines") or []]
        unusual = [by_ref[r] for r in refs if r in by_ref and (by_ref[r].get("group") in UNUSUAL_GROUPS
                                                               or use.get(r, 0) <= SELDOM_USED)]
        if unusual:
            why.append("Unusual account: " + _account_name(unusual[0]))
        if d and d.weekday() >= 5:
            why.append("Weekend")
        if posters.get(e["id"]) in rare:
            why.append("Unusual poster: " + str(posters[e["id"]]))
        if why:
            first = max(e.get("lines") or [{}], key=lambda ln: pack._dec(ln.get("debit"), ZERO) +
                        pack._dec(ln.get("credit"), ZERO))
            acct = by_ref.get(pack._ref(first.get("account")))
            out.append({"entry": f"JournalEntry/{e['id']}", "amount": pack._cents(amount), "why": why,
                        "account": _account_name(acct) if acct else None,
                        "item": f"{e.get('number') or 'JE'} {str(e.get('date'))[:10]} "
                                f"{str(e.get('description') or '')[:70]}".strip()[:200]})
    return out


# --------------------------------------------------------------------------------------------- misstatements
def misstatement_totals(misstatements, trivial=None) -> dict:
    """What the file's misstatements add up to (CAS 450), exactly, gross (an overstatement and an understatement are
    never netted: the conservative total): ``corrected``, ``not_corrected`` (those open, and those management leaves),
    ``uncorrected`` (those it leaves), ``open``, by effect (``over``, ``under``) and by kind of the not corrected
    (``factual``, ``judgemental``, ``projected``). One below ``trivial`` is not gathered (CAS 450.5): it counts for
    none, and is counted in ``trivial``."""
    floor = pack._dec(trivial, ZERO)
    out = {k: ZERO for k in ("corrected", "not_corrected", "uncorrected", "open", "over", "under", "factual",
                             "judgemental", "projected")}
    out["trivial"] = 0
    for m in misstatements:
        amount = abs(pack._dec(m.get("amount"), ZERO))
        status = m.get("status")
        if status == "withdrawn":
            continue
        if amount < floor:
            out["trivial"] += 1
            continue
        if status == "corrected":
            out["corrected"] += amount
        elif status in ("open", "uncorrected"):
            out["not_corrected"] += amount
            out["open" if status == "open" else "uncorrected"] += amount
            out["over" if m.get("effect") == "overstated" else "under"] += amount
            out[m.get("kind") if m.get("kind") in ("factual", "judgemental", "projected") else "factual"] += amount
    return {k: (pack._cents(v) if k != "trivial" else v) for k, v in out.items()}


def evaluate(not_corrected, materiality, performance=None) -> str:
    """The misstatements not corrected, weighed against materiality (CAS 450.11): ``"material"`` when they reach it (the
    opinion cannot be unmodified), ``"close"`` when they reach performance materiality, else ``"clear"``."""
    total, mat = pack._dec(not_corrected, ZERO), pack._dec(materiality, None)
    if mat is not None and mat > 0 and total >= mat:
        return "material"
    perf = pack._dec(performance, None)
    return "close" if perf is not None and perf > 0 and total >= perf else "clear"


def misstatements_of(hub, file_ref) -> list[dict]:
    f = pack._read(hub, file_ref) or {}
    return [m for m in pack._client_records(hub, pack._ref(f.get("client")), "Misstatement")
            if pack._ref(m.get("file")) == file_ref]


def risks_of(hub, file_ref) -> list[dict]:
    f = pack._read(hub, file_ref) or {}
    return [r for r in pack._client_records(hub, pack._ref(f.get("client")), "AuditRisk")
            if pack._ref(r.get("file")) == file_ref]


def confirmations_of(hub, file_ref) -> list[dict]:
    f = pack._read(hub, file_ref) or {}
    return [c for c in pack._client_records(hub, pack._ref(f.get("client")), "BalanceConfirmation")
            if pack._ref(c.get("file")) == file_ref]


# --------------------------------------------------------------------------------------------- the report
def report_standard(f: dict) -> str:
    """Which of the auditing standards' report forms the file's opinion and matters call for: ``CAS 705`` for a
    modified opinion (qualified, adverse or a disclaimer), ``CAS 706`` for an unmodified one that carries an
    emphasis-of-matter or other-matter paragraph, a material uncertainty about going concern or a special-purpose basis
    (a paragraph on the basis of accounting), and ``CAS 700`` for any other."""
    if (f.get("conclusion") or "unmodified") != "unmodified":
        return "CAS 705"
    if (f.get("emphasis_of_matter") or f.get("other_matter") or f.get("going_concern") == "uncertainty"
            or (f.get("basis") or "aspe") != "aspe"):
        return "CAS 706"
    return "CAS 700"


OPINION_HEADINGS = {"qualified": "Qualified Opinion", "qualified-scope": "Qualified Opinion",
                    "adverse": "Adverse Opinion", "disclaimer": "Disclaimer of Opinion"}
AUDITOR_DUTIES = [
    "Identify and assess the risks of material misstatement of the financial statements, whether due to fraud or "
    "error, design and perform audit procedures responsive to those risks, and obtain audit evidence that is "
    "sufficient and appropriate to provide a basis for our opinion. The risk of not detecting a material "
    "misstatement resulting from fraud is higher than for one resulting from error, as fraud may involve collusion, "
    "forgery, intentional omissions, misrepresentations, or the override of internal control.",
    "Obtain an understanding of internal control relevant to the audit in order to design audit procedures that are "
    "appropriate in the circumstances, but not for the purpose of expressing an opinion on the effectiveness of the "
    "entity's internal control.",
    "Evaluate the appropriateness of accounting policies used and the reasonableness of accounting estimates and "
    "related disclosures made by management.",
    "Conclude on the appropriateness of management's use of the going concern basis of accounting and, based on the "
    "audit evidence obtained, whether a material uncertainty exists related to events or conditions that may cast "
    "significant doubt on the entity's ability to continue as a going concern. If we conclude that a material "
    "uncertainty exists, we are required to draw attention in our auditor's report to the related disclosures in the "
    "financial statements or, if such disclosures are inadequate, to modify our opinion. Our conclusions are based on "
    "the audit evidence obtained up to the date of our auditor's report. However, future events or conditions may "
    "cause the entity to cease to continue as a going concern.",
    "Evaluate the overall presentation, structure and content of the financial statements, including the "
    "disclosures, and whether the financial statements represent the underlying transactions and events in a "
    "manner that achieves fair presentation."]


def audit_report(f: dict, name: str, corp: bool, not_independent: bool = False, hub=None) -> str:
    """The Independent Auditor's Report (CAS 700, 705 and 706), from its templates, for the opinion chosen on the file:
    unmodified, qualified (a material misstatement, or evidence not obtained), adverse or a disclaimer, with its basis
    paragraph in the file's words; a material uncertainty about going concern (CAS 570), an emphasis of matter and an
    other matter (CAS 706), and a special-purpose basis's paragraph where they apply. The partner signs it, and the
    report is dated when it is."""
    form = f.get("conclusion") or "unmodified"
    frame = lib.assurance.framework_words(f.get("basis"))
    special = (f.get("basis") or "aspe") != "aspe"
    year = lib.reports._long_day(f.get("year_end"))
    equity = "retained earnings" if corp else "owner's equity"
    entity = "the Company" if corp else "the business"
    what = (f"the financial statements of {name}, which comprise the balance sheet as at {year}, and the statements "
            f"of income, {equity} and cash flows for the year then ended, and notes to the financial statements, "
            f"including a summary of significant accounting policies (collectively referred to as the \"financial "
            f"statements\")")
    fair = ("present fairly, in all material respects, the financial position of " + name + f" as at {year}, and its "
            f"financial performance and its cash flows for the year then ended in accordance with {frame}") \
        if not special else f"are prepared, in all material respects, in accordance with {frame}"
    unfair = fair.replace("present fairly", "do not present fairly").replace("are prepared", "are not prepared")
    heading = OPINION_HEADINGS.get(form, "Opinion")
    adjective = {"qualified": "qualified ", "qualified-scope": "qualified ", "adverse": "adverse "}.get(form, "")
    out = ["## Independent Auditor's Report", lib.assurance._addressee(name, corp),
           "### Report on the Audit of the Financial Statements", f"### {heading}"]
    if form == "disclaimer":
        out.append(f"We were engaged to audit {what}. We do not express an opinion on the accompanying financial "
                   f"statements. Because of the significance of the matter described in the Basis for Disclaimer of "
                   f"Opinion section of our report, we have not been able to obtain sufficient appropriate audit "
                   f"evidence to provide a basis for an audit opinion on these financial statements.")
    else:
        out.append(f"We have audited {what}.")
        if form == "qualified" or form == "qualified-scope":
            effects = "the possible effects" if form == "qualified-scope" else "the effects"
            out.append(f"In our opinion, except for {effects} of the matter described in the Basis for Qualified Opinion section of our report, the "
                       f"accompanying financial statements {fair}.")
        elif form == "adverse":
            out.append(f"In our opinion, because of the significance of the matter discussed in the Basis for Adverse "
                       f"Opinion section of our report, the accompanying financial statements {unfair}.")
        else:
            out.append(f"In our opinion, the accompanying financial statements {fair}.")
    basis = {"qualified": "Basis for Qualified Opinion", "qualified-scope": "Basis for Qualified Opinion",
             "adverse": "Basis for Adverse Opinion", "disclaimer": "Basis for Disclaimer of Opinion"}.get(
        form, "Basis for Opinion")
    out.append(f"### {basis}")
    if form != "unmodified":
        out.append(str(f.get("modification_basis") or "").strip() or "—")
    if form != "disclaimer":
        out.append("We conducted our audit in accordance with Canadian generally accepted auditing standards. Our "
                   "responsibilities under those standards are further described in the Auditor's Responsibilities "
                   "for the Audit of the Financial Statements section of our report. We are independent of "
                   f"{entity} in accordance with the ethical requirements that are relevant to our audit of the "
                   "financial statements in Canada, and we have fulfilled our other ethical responsibilities in "
                   "accordance with these requirements. We believe that the audit evidence we have obtained is "
                   f"sufficient and appropriate to provide a basis for our {adjective}opinion.")
    if f.get("going_concern") == "uncertainty":
        out += ["### Material Uncertainty Related to Going Concern",
                f"We draw attention to {str(f.get('going_concern_note') or '').strip().rstrip('.')}. As stated in the "
                f"note, these events or conditions indicate that a material uncertainty exists that may cast "
                f"significant doubt on {entity}'s ability to continue as a going concern. Our opinion is not "
                f"modified in respect of this matter."]
    if special:
        use = str(f.get("intended_use") or "").strip().rstrip(".")
        out += ["### Emphasis of Matter – Basis of Accounting",
                f"We draw attention to the note to the financial statements that describes the basis of accounting. "
                f"The financial statements are prepared "
                f"{'for ' + use[0].lower() + use[1:] if use else 'for a special purpose'}. As a result, the "
                f"financial statements may not be suitable for another purpose. Our opinion is not modified in "
                f"respect of this matter."]
    if f.get("emphasis_of_matter"):
        out += ["### Emphasis of Matter", str(f["emphasis_of_matter"]).strip(),
                "Our opinion is not modified in respect of this matter."]
    if f.get("other_matter"):
        out += ["### Other Matter", str(f["other_matter"]).strip()]
    out += ["### Responsibilities of Management and Those Charged with Governance for the Financial Statements",
            f"Management is responsible for the preparation and fair presentation of the financial statements in "
            f"accordance with {frame}, and for such internal control as management determines is necessary to "
            f"enable the preparation of financial statements that are free from material misstatement, whether due "
            f"to fraud or error.",
            f"In preparing the financial statements, management is responsible for assessing {entity}'s ability to "
            f"continue as a going concern, disclosing, as applicable, matters related to going concern and using the "
            f"going concern basis of accounting unless management either intends to liquidate {entity} or to cease "
            f"operations, or has no realistic alternative but to do so.",
            f"Those charged with governance are responsible for overseeing {entity}'s financial reporting process."]
    if form == "disclaimer":
        out += ["### Auditor's Responsibilities for the Audit of the Financial Statements",
                "Our responsibility is to conduct an audit of the financial statements in accordance with Canadian "
                "generally accepted auditing standards and to issue an auditor's report. However, because of the "
                "matter described in the Basis for Disclaimer of Opinion section of our report, we were not able to "
                "obtain sufficient appropriate audit evidence to provide a basis for an audit opinion on these "
                "financial statements. We are independent of the entity in accordance with the ethical "
                "requirements that are relevant to our audit of the financial statements in Canada, and we have "
                "fulfilled our other ethical responsibilities in accordance with these requirements."]
    else:
        out += ["### Auditor's Responsibilities for the Audit of the Financial Statements",
                "Our objectives are to obtain reasonable assurance about whether the financial statements as a whole "
                "are free from material misstatement, whether due to fraud or error, and to issue an auditor's "
                "report that includes our opinion. Reasonable assurance is a high level of assurance, but is not a "
                "guarantee that an audit conducted in accordance with Canadian generally accepted auditing "
                "standards will always detect a material misstatement when it exists. Misstatements can arise from "
                "fraud or error and are considered material if, individually or in the aggregate, they could "
                "reasonably be expected to influence the economic decisions of users taken on the basis of the "
                "financial statements.",
                "As part of an audit in accordance with Canadian generally accepted auditing standards, we exercise "
                "professional judgment and maintain professional skepticism throughout the audit. We also:",
                "\n".join(f"- {d}" for d in AUDITOR_DUTIES),
                "We communicate with those charged with governance regarding, among other matters, the planned scope "
                "and timing of the audit and significant audit findings, including any significant deficiencies in "
                "internal control that we identify during our audit."]
    out.append(lib.assurance.firm_lines(hub))
    return "\n\n".join(out)


# ------------------------------------------------------------------------------------ those charged with governance
def governance_letter(f: dict, stage: str, name: str, risks: list[dict], totals: dict | None = None,
                      uncorrected: list[dict] | None = None, hub=None) -> str:
    """The letter to those charged with governance (CAS 260, 265), in words: at planning (the auditor's
    responsibilities, the planned scope and timing, and the significant risks) and at completion (what the audit
    found: the report to come, going concern, the misstatements and the deficiencies). Every figure is the file's."""
    year = lib.reports._long_day(f.get("year_end"))
    frame = lib.assurance.framework_words(f.get("basis"))
    head = [f"## Communication with those charged with governance", f"To those charged with governance of {name}",
            f"Our audit of the financial statements of {name} for the year ended {year}"]
    duties = (f"We are to form and express an opinion on whether the financial statements present fairly, in all "
              f"material respects, in accordance with {frame}. An audit provides reasonable assurance, not a "
              f"guarantee, that they are free from material misstatement. An audit does not relieve management or "
              f"those charged with governance of their own responsibilities, for the statements and for internal "
              f"control.")
    firm = lib.assurance.firm_lines(hub)
    if stage == "planning":
        significant = [r for r in risks if r.get("significant") and r.get("status") != "withdrawn"]
        lines = [f"- {str(r.get('description') or '').strip()}" for r in significant] or \
            ["- None beyond those the standards presume (revenue recognition and management override of controls)."]
        return "\n\n".join([
            *head, "As Canadian Auditing Standard 260 requires, we write about the planned scope and timing of our "
                   "audit, before the work in the field starts.",
            "### Our responsibilities", duties,
            "### The planned scope and timing",
            "We plan a risk-based audit: we assess where the statements could be materially misstated, whether by "
            "fraud or error, and design our procedures to answer each risk. We select samples, ask the entity's banks "
            "and lenders to confirm balances directly to us, test journal entries and the year's accounting "
            "estimates, and read the statements and the notes. We attend to what comes to our attention up to the "
            "date of our report. We will tell you of any change to this plan.",
            "### The significant risks we identified", "\n".join(lines),
            "### Independence", "The engagement team, and the firm, are independent of the entity. We will tell you "
                                "of any relationship that may reasonably be thought to bear on our independence.",
            "### What we ask of you", "Tell us what you know of fraud, suspected fraud or allegations of fraud "
                                      "affecting the entity, and of any matter you think we should consider.", firm])
    totals = totals or {}
    unc = uncorrected or []
    form = f.get("conclusion") or "unmodified"
    standard = report_standard(f)
    opinion = {"unmodified": "an unmodified opinion", "qualified": "a qualified opinion",
               "qualified-scope": "a qualified opinion", "adverse": "an adverse opinion",
               "disclaimer": "a disclaimer of opinion"}.get(form, "an unmodified opinion")
    gc = {"no-uncertainty": "We concluded that the going concern basis of accounting is appropriate, and that no "
                            "material uncertainty exists.",
          "uncertainty": "We concluded that a material uncertainty exists related to going concern, and that the "
                         "statements disclose it adequately; our report draws attention to it.",
          "uncertainty-not-disclosed": "We concluded that a material uncertainty exists related to going concern, "
                                       "and that the statements do not disclose it adequately: our opinion is "
                                       "modified.",
          "not-appropriate": "We concluded that the going concern basis of accounting is not appropriate: our "
                             "opinion is adverse."}.get(f.get("going_concern") or "", "Going concern is not concluded.")
    listed = "\n".join(f"- {str(m.get('description') or '').strip()}: {pack._money(m.get('amount'))}, "
                       f"{'overstated' if m.get('effect') == 'overstated' else 'understated'} "
                       f"({m.get('kind') or 'factual'})" for m in unc) or "- None."
    return "\n\n".join([
        *head, "As Canadian Auditing Standards 260 and 265 require, we write about what our audit found.",
        "### Our report", f"We expect to issue {opinion}, in the form of {standard}.",
        "### Going concern", gc,
        "### Misstatements",
        f"We found misstatements that management corrected, totalling {pack._money(totals.get('corrected'))}. "
        f"Those management has not corrected total {pack._money(totals.get('not_corrected'))} (gross, over- and "
        f"understatements not netted), against materiality of {pack._money(f.get('materiality'))} for the statements "
        f"as a whole:", listed,
        "### Significant deficiencies in internal control",
        str(f.get("deficiencies") or "").strip() or "We identified no significant deficiency in internal control "
                                                    "during our audit.",
        "### Written representations", "We asked management for written representations, and we have them.",
        "### Independence", "The engagement team, and the firm, are independent of the entity.", firm])


def confirmation_text(f: dict, c: dict, name: str, release: str, hub=None) -> str:
    """The request to an outside party to confirm a balance (CAS 505), on the firm's letterhead: management's
    authority, the balance the entity's records show, and where to reply (to the firm, directly)."""
    day = lib.reports._long_day(c.get("as_of"))
    what = {"bank": "the balance of the account", "loan": "the amount owing on the loan",
            "receivable": "the amount you owe the entity", "payable": "the amount the entity owes you",
            "legal": "the matters you are aware of in which you act for the entity",
            "other": "the balance"}.get(c.get("kind"), "the balance")
    where = f" ({c.get('account')})" if c.get("account") else ""
    return "\n\n".join([
        f"## {pack.firm(hub)}, Chartered Professional Accountants", *([pack.firm_place(hub)] if pack.firm_place(hub) else []),
        f"To {c.get('party')}", f"Re: {name}: request to confirm a balance as at {day}",
        f"We are auditing the financial statements of {name} for the year ended "
        f"{lib.reports._long_day(f.get('year_end'))}. As part of our audit, and with the entity's authority, please "
        f"confirm to us directly {what}{where} as at {day}.",
        f"The entity's records show: {pack._money(c.get('balance'))}." if c.get("balance") is not None else
        "Please tell us what your records show.",
        "If your records show a different amount, please tell us the amount and why it differs. Please reply "
        "directly to us, at the firm, and not through the entity. This is not a request for an audit of your own "
        "records, and no responsibility attaches to you for replying.",
        f"Released for the firm by {release}.", f"{pack.firm(hub)}, Chartered Professional Accountants"])


# ------------------------------------------------------------------------------------------------- plan papers
def _rating_words(r: dict) -> str:
    bits = [str(r.get("inherent") or "").capitalize() + " inherent risk"]
    if r.get("significant"):
        bits.append("significant")
    if r.get("fraud"):
        bits.append("fraud")
    return ", ".join(b for b in bits if b.strip())


def plan_rows(hub, file_ref) -> list[dict]:
    """The audit plan, in code: each risk on the file against the procedures from the library that answer it (one row
    each), or the reasons its presumption is rebutted, or that it is not answered yet."""
    rows = []
    risks = sorted(risks_of(hub, file_ref), key=lambda r: (not r.get("significant"), str(r.get("area")), r["id"]))
    for r in risks:
        base = {"risk": str(r.get("description") or "")[:500], "area": AREA_NAMES.get(r.get("area"), r.get("area")),
                "rating": _rating_words(r)}
        procs = [p for p in (pack._read(hub, x) for x in r.get("procedures") or []) if p]
        if r.get("status") == "rebutted":
            rows.append({**base, "procedure": "Presumption rebutted", "response": str(r.get("rebuttal") or "")[:500]})
        elif procs:
            rows += [{**base, "procedure": f"{p.get('code')} {p.get('name')}"[:300],
                      "response": str(r.get("response") or "")[:500]} for p in procs]
        else:
            rows.append({**base, "procedure": "—", "response": str(r.get("response") or "")[:500]})
    return rows


def _plain_plan(rows) -> list[tuple]:
    return [tuple(str((r or {}).get(k) or "") for k in ("risk", "area", "rating", "procedure", "response"))
            for r in rows or []]


def plan_paper(hub, file_ref) -> dict | None:
    return next((w for w in lib.assurance._papers(hub, file_ref) if w.get("ref") == "A-3"), None)


def refresh_plan(hub, actor, run, file_ref) -> str | None:
    """The audit plan paper's rows written again from the risks, while it is still being prepared (a paper sent for review
    is the reviewer's: it is reopened to change it). The paper's reference, or None."""
    wp = plan_paper(hub, file_ref)
    if wp is None or wp.get("status") not in ("preparing", None):
        return None
    rows = plan_rows(hub, file_ref)
    if _plain_plan(wp.get("plan")) != _plain_plan(rows):
        lib.ledger._write(hub, actor, f"WorkingPaper/{wp['id']}", run, wp, {"plan": rows or None})
    return f"WorkingPaper/{wp['id']}"


# --------------------------------------------------------------------------------------------- fieldwork papers
def _worst(levels_: list[str]) -> str:
    return max(levels_, key=lambda x: RATING.get(x, 1)) if levels_ else "moderate"


def procedures_planned(hub, file_ref) -> list[tuple[dict, str]]:
    """The procedures the file's answered risks link, each once, with the highest inherent risk of those that link it:
    ``[(procedure, level)]``."""
    got: dict[str, tuple[dict, list]] = {}
    for r in risks_of(hub, file_ref):
        if r.get("status") != "responded":
            continue
        for x in r.get("procedures") or []:
            p = pack._read(hub, x)
            if p and p.get("status") == "approved":
                got.setdefault(pack._ref(x), (p, []))[1].append(r.get("inherent") or "moderate")
    return [(p, _worst(lv)) for p, lv in got.values()]


def _sample_paper(hub, actor, run, f, p, level, entries, accounts, tref) -> str | None:
    ref = f"E-{p['code']}"
    method = p.get("sample_method") or "mus"
    factor = assurance_factor(level)
    interval = sample_interval(f.get("performance_materiality"), factor)
    items = gl_items(entries, accounts, p.get("area"))
    seed = new_seed()
    sel = select(items, method, interval, seed) if interval else select([], method, interval, seed)
    how = ("monetary-unit sampling: every item as large as the interval is tested, and a systematic selection is "
           "made at the interval from the seed" if method == "mus" else
           "random selection from the seed, after every item as large as the interval")
    values = {"name": p["name"][:120], "area": p.get("area"), "kind": "sample", "prepare": "person",
              "trial_balance": tref, "sample_method": method, "population": sel["population"],
              "population_count": sel["count"], "sample_factor": factor, "sample_interval": interval,
              "sample_seed": seed, "sample": _table_rows(sel) or None,
              "instructions": (f"{p.get('instructions')}\n\nCode sized and selected the sample ({how}): the population "
                               f"is {sel['count']} items; performance materiality over the assurance factor "
                               f"({factor}, for a {level} risk) sets the interval; the seed is recorded, so the same "
                               f"sample is selected again. Test each item against its support and say whether it "
                               f"agrees; one that differs says by how much (positive when the account is overstated) "
                               f"and why: it becomes a misstatement when this paper is sent for review.")[:2000]}
    if not sel["rows"]:
        values["body"] = ("The area had no activity in the year to select from (or no performance materiality "
                          "was planned): nothing was selected. Say what was done instead.")
    return lib.assurance._paper(hub, actor, run, f, ref, values)


def _je_paper(hub, actor, run, f, entries, accounts, tref) -> str | None:
    year_end = pack._as_day(f.get("year_end"))
    flags = je_flags(entries, accounts, posters_of(hub, entries), year_end)
    rows = [{"item": x["item"], "account": x["account"], "amount": x["amount"], "why": "; ".join(x["why"]),
             "result": None, "difference": None, "comment": None} for x in flags]
    values = {"name": "Journal entries: test those picked out", "area": "journal-entries", "kind": "journal-entries",
              "prepare": "person", "trial_balance": tref, "sample_method": "criteria",
              "population": pack._cents(sum((x["amount"] for x in _amounts(entries)), ZERO)),
              "population_count": len(entries), "sample": rows or None,
              "instructions": (f"Management can override controls by journal entries (CAS 240.33). Code picked out, "
                               f"from the year's {len(entries)} entries, each that was posted after the year end, "
                               f"has a round amount, uses an unusual account, was dated on a weekend or was made by "
                               f"an unusual poster ({len(flags)} picked out, and why). Agree each to its support, "
                               f"ask who approved it and why it was made, and say whether it agrees; one that "
                               f"differs says by how much and why: it becomes a misstatement.")[:2000]}
    if not rows:
        values["body"] = ("None of the year's journal entries met a criterion (posted after the year end, a round "
                          "amount, an unusual account, a weekend, an unusual poster). Say what else was done "
                          "(CAS 240.33).")
    return lib.assurance._paper(hub, actor, run, f, "F-1", values)


def _amounts(entries) -> list[dict]:
    return [{"amount": sum((pack._dec(ln.get("debit"), ZERO) for ln in e.get("lines") or []), ZERO)}
            for e in entries]


def _confirmations(hub, actor, run, f, rows, area) -> list[str]:
    """A request to confirm each bank balance (a cash account) or each loan (a debt account) with a balance at the
    year end, made once a file: drafts for the team to name the party and their address on."""
    kind = {"cash": "bank", "debt": "loan"}.get(area)
    if kind is None:
        return []
    have = {(c.get("kind"), c.get("account")) for c in confirmations_of(hub, lib.assurance._file_ref(f))}
    made = []
    for r in rows:
        if lib.assurance.GROUP_AREA.get(r.get("group") or "") != area:
            continue
        balance = pack._cents(lib.assurance._natural(r))
        if not balance:
            continue
        account = f"{r.get('number') or ''} {r.get('name') or ''}".strip()
        if (kind, account) in have:
            continue
        rec = hub.create_record(actor, "BalanceConfirmation", {
            "file": lib.assurance._file_ref(f), "client": pack._ref(f.get("client")),
            "client_name": f.get("client_name") or "", "party": str(r.get("name") or account)[:200], "kind": kind,
            "account": account[:200], "as_of": str(f.get("year_end"))[:10], "balance": balance,
            "send_how": "email", "status": "draft"}, run_id=run["id"])
        made.append(f"BalanceConfirmation/{rec['id']}")
    return made


def audit_papers(hub, actor, run, f: dict, tref: str, rows: list[dict]) -> list[str]:
    """What an audit makes once its file takes the year: the paper of journal entries picked out (F-1), a paper for
    each procedure its answered risks link (a sample code selected, or a person's), and a request to confirm each bank
    and loan balance the plan calls for. Each once."""
    client = pack._ref(f.get("client"))
    frm = pack._as_day(f.get("year_from"))
    through = pack._as_day(f.get("year_end"))
    if not (frm and through):
        return []
    entries = year_entries(hub, client, frm, through)
    accounts = lib.ledger.accounts_of(hub, client)
    made = []
    got = _je_paper(hub, actor, run, f, entries, accounts, tref)
    made += [got] if got else []
    for p, level in procedures_planned(hub, lib.assurance._file_ref(f)):
        if p.get("kind") == "journal-entries":
            continue
        if p.get("kind") == "sample":
            got = _sample_paper(hub, actor, run, f, p, level, entries, accounts, tref)
        else:
            if p.get("kind") == "confirmation":
                made += _confirmations(hub, actor, run, f, rows, p.get("area"))
            got = lib.assurance._paper(hub, actor, run, f, f"E-{p['code']}", {
                "name": p["name"][:120], "area": p.get("area"), "kind": "procedure", "prepare": "person",
                "trial_balance": tref,
                "instructions": (p.get("instructions") or "") + (
                    "\n\nThe requests to confirm are on the file (BalanceConfirmation): send each, and record its reply, "
                    "or the alternative procedures where there is none." if p.get("kind") == "confirmation" else "")})
        made += [got] if got else []
    return made


# ---------------------------------------------------------------------------------------------------- actions
def _file_of(hub, ref):
    return pack._ref((pack._read(hub, ref) or {}).get("file"))


def act_risk_open(engine, run, step, params, actor):
    """accounting.assurance-risk-open: a risk raised: its client from its file, and the day."""
    hub, ref = engine.hub, run["record"]
    r = pack._read(hub, ref) or {}
    f = pack._read(hub, r.get("file")) or {}
    values = {"client": pack._ref(f.get("client")) or r.get("client")}
    if not r.get("identified_on"):
        values["identified_on"] = lib.assurance._today(engine).isoformat()
    lib.ledger._write(hub, actor, ref, run, r, values)
    return {"summary": "Raised on the file."}


def act_risk_planned(engine, run, step, params, actor):
    """accounting.assurance-risk-planned: a risk answered: the audit plan lists it, and, once the file has taken the year, each
    procedure it links has its paper."""
    hub, ref = engine.hub, run["record"]
    r = pack._read(hub, ref) or {}
    fref = pack._ref(r.get("file"))
    f = pack._read(hub, fref) or {}
    plan = refresh_plan(hub, actor, run, fref) if f else None
    made = []
    if f and f.get("trial_balance") and f.get("status") in lib.assurance.OPEN_FILE:
        rows = (pack._read(hub, f["trial_balance"]) or {}).get("rows") or []
        made = audit_papers(hub, actor, run, f, pack._ref(f["trial_balance"]), rows)
    return {"plan": plan, "made": made, "summary": ("Listed in the audit plan." + (
        " " + ", ".join(hub.key_of(m) or m for m in made) + " put on the file." if made else ""))}


def act_misstatement_open(engine, run, step, params, actor):
    """accounting.assurance-misstatement-open: a misstatement found: its client from its file, and the day."""
    hub, ref = engine.hub, run["record"]
    m = pack._read(hub, ref) or {}
    f = pack._read(hub, m.get("file")) or {}
    values = {}
    if f and not m.get("client"):
        values["client"] = pack._ref(f.get("client"))
    if not m.get("found_on"):
        values["found_on"] = lib.assurance._today(engine).isoformat()
    if values:
        lib.ledger._write(hub, actor, ref, run, m, values)
    return {"summary": "Found on the file."}


def _misstatement(hub, actor, run, f, wp, key, kind, amount, effect, what, account=None):
    """A misstatement for a paper's item, made once (by its key) and kept up to date while it is open; an open one
    that is no longer a misstatement is withdrawn. The reference, or None."""
    fref = lib.assurance._file_ref(f)
    have = next((m for m in misstatements_of(hub, fref) if m.get("item") == key), None)
    if amount is None or amount <= 0:
        if have and have.get("status") == "open":
            hub.move_record(actor, f"Misstatement/{have['id']}", "withdrawn",
                            {"note": f"{wp.get('ref')}: the item no longer differs."}, run_id=run["id"])
        return None
    if have:
        if have.get("status") == "open" and (pack._dec(have.get("amount")), have.get("effect")) != (amount, effect):
            lib.ledger._write(hub, actor, f"Misstatement/{have['id']}", run, have,
                              {"amount": amount, "effect": effect, "description": what[:1000]})
        return f"Misstatement/{have['id']}"
    rec = hub.create_record(actor, "Misstatement", {
        "file": fref, "client": pack._ref(f.get("client")), "paper": f"WorkingPaper/{wp['id']}", "item": key,
        "area": wp.get("area") if wp.get("area") in AREAS else None, "account": account, "kind": kind,
        "amount": amount, "effect": effect, "description": what[:1000], "status": "open"}, run_id=run["id"])
    return f"Misstatement/{rec['id']}"


AREAS = ("cash", "receivables", "inventory", "capital-assets", "payables", "debt", "equity", "revenue", "expenses",
         "statements")


def act_misstatements(engine, run, step, params, actor):
    """accounting.assurance-misstatements: a paper of items tested was sent for review: a misstatement for each that differs (not
    one below clearly trivial: CAS 450.5), and for a sample, the misstatement its projection says the population holds
    beyond them. Made once, kept up to date while open, withdrawn if the item no longer differs."""
    hub, ref = engine.hub, run["record"]
    wp = pack._read(hub, ref) or {}
    f = pack._read(hub, wp.get("file")) or {}
    if f.get("kind") != "audit" or not wp.get("sample"):
        return {"made": [], "summary": "No items tested."}
    trivial = pack._dec(f.get("trivial"), ZERO)
    rows = wp["sample"]
    made, small = [], 0
    for n, r in enumerate(rows, 1):
        d = pack._dec(r.get("difference"), ZERO) if r.get("result") == "differs" else ZERO
        amount = abs(d)
        if amount and amount < trivial:
            small += 1
            amount = None
        got = _misstatement(hub, actor, run, f, wp, f"{wp.get('ref')}#{n}", "factual", amount,
                            "overstated" if d > 0 else "understated",
                            f"{wp.get('ref')}: {r.get('item')}: {str(r.get('comment') or '').strip()}",
                            r.get("account"))
        made += [got] if got else []
    if wp.get("kind") == "sample":
        proj = project(rows, wp.get("sample_method") or "mus", wp.get("sample_interval"), wp.get("population"))
        for side, effect in (("over", "overstated"), ("under", "understated")):
            amount = proj[side] if proj[side] >= trivial else None
            got = _misstatement(hub, actor, run, f, wp, f"{wp.get('ref')}#projected-{side}", "projected", amount,
                                effect, f"{wp.get('ref')}: the population is projected to be {effect} by this much "
                                        f"beyond the items tested, from the sample (CAS 530.14)")
            made += [got] if got else []
    return {"made": made, "summary": (f"{len(made)} misstatement{'' if len(made) == 1 else 's'} recorded"
                                      + (f"; {small} below clearly trivial not gathered" if small else "") + ".")}


def act_confirmation_open(engine, run, step, params, actor):
    """accounting.assurance-confirmation-open: a request drafted: its client and the entity's name from its file."""
    hub, ref = engine.hub, run["record"]
    c = pack._read(hub, ref) or {}
    f = pack._read(hub, c.get("file")) or {}
    values = {k: v for k, v in {"client": pack._ref(f.get("client")) if not c.get("client") else None,
                                "client_name": (f.get("client_name") or None) if not c.get("client_name") else None
                                }.items() if v}
    if values:
        lib.ledger._write(hub, actor, ref, run, c, values)
    return {"summary": "Drafted."}


def _release(hub, ref, c) -> tuple[str | None, str | None]:
    """The partner or manager who signed the release of a confirmation, from the track: ``(who, None)``; or ``(None,
    why not)`` when the last signature on it is not that, or is the preparer's. The gate the request is sent behind."""
    signed = hub.db.events.find_one({"action": "record.signed", "subject": ref}, sort=[("seq", -1)])
    meaning = (((signed or {}).get("data") or {}).get("signed") or {}).get("meaning")
    who = hub.member(str(signed["actor"])) if signed and hub.db.members.get(str(signed["actor"])) else None
    if meaning != RELEASE or not who or who.get("kind") != "person" \
            or not ({"accounting-partner", "accounting-manager"} & set(who.get("roles") or [])):
        return None, "the release is not signed by a partner or manager"
    if who["id"] == c.get("prepared_by"):
        return None, "whoever prepared a confirmation does not release it"
    return who["id"], None


RELEASE = "I approve sending this confirmation"


def act_confirmation_send(engine, run, step, params, actor):
    """accounting.assurance-confirmation-send: a confirmation released (signed by a partner or manager who did not prepare it): the
    request written on the firm's letterhead, as a PDF, and, sent by email, queued on the outbox to the party's own
    address (the confirmation's, never the client's); sent on paper, the letter is made for the firm to post. Refused
    unless the release is signed: this is the gate."""
    from nova import pdf
    hub, ref = engine.hub, run["record"]
    c = pack._read(hub, ref) or {}
    if c.get("status") not in ("approval", "sent"):
        raise ValueError("a confirmation is released only from its approval")
    who, why = _release(hub, ref, c)
    if who is None:
        raise ValueError(f"the confirmation is not sent: {why}")
    f = pack._read(hub, c.get("file")) or {}
    name = c.get("client_name") or lib.reports._client_name(hub, pack._ref(f.get("client")))
    text = confirmation_text(f, c, name, (hub.db.members.get(who) or {}).get("name") or who, hub)
    stem = re.sub(r"[^A-Za-z0-9]+", "-", f"Confirmation-{c.get('party')}-{str(c.get('as_of'))[:10]}").strip("-")
    doc = hub.add_file(actor, "BalanceConfirmation", pdf.render(f"{name} · Request to confirm a balance", text),
                       f"{stem}.pdf", "application/pdf")
    values = {"letter_pdf": doc, "sent_on": lib.assurance._today(engine).isoformat(), "approved_by": who}
    lib.ledger._write(hub, actor, ref, run, c, values)
    out = {"released_by": who}
    if c.get("send_how") != "paper":
        from nova.engine import act_message_send
        sent = act_message_send(engine, run, step, {
            "channel": "email", "to": ref, "files": [doc],
            "subject": f"Request to confirm a balance: {name}, as at {lib.reports._long_day(c.get('as_of'))}",
            "body": text}, actor)
        out.update(message_id=sent.get("message_id"), address=sent.get("address"))
        out["summary"] = f"The request was queued on the outbox to {sent.get('address') or 'the party'}."
    else:
        out["summary"] = "The letter is made, for the firm to post."
    return out


def act_completion_papers(engine, run, step, params, actor):
    """accounting.assurance-completion-papers: an audit's work is done: the checklists for subsequent events (D-1, CAS 560) and
    going concern (D-2, CAS 570), each once."""
    hub, ref = engine.hub, run["record"]
    f = pack._read(hub, ref) or {}
    if f.get("kind") != "audit":
        return {"made": [], "summary": "Not an audit."}
    tref = pack._ref(f.get("trial_balance")) or None
    made = []
    for pref, name, items, what in (
            ("D-1", "Subsequent events", SUBSEQUENT_ITEMS,
             "Events between the year end and the date of the report (CAS 560): answer each item; a no says why."),
            ("D-2", "Going concern", GOING_CONCERN_ITEMS,
             "Management's assessment, and the events and conditions that may cast doubt (CAS 570): answer each "
             "item; a no says why. What the work supports is chosen on the file's page.")):
        got = lib.assurance._paper(hub, actor, run, f, pref, {
            "name": name, "area": "completion", "kind": "checklist", "prepare": "person", "trial_balance": tref,
            "instructions": what, "checklist": [{"item": i, "answer": None, "comment": None} for i in items]})
        made += [got] if got else []
    return {"made": made, "summary": (", ".join(hub.key_of(m) or m for m in made) + " put on the file."
                                      if made else "On the file already.")}


def act_governance(engine, run, step, params, actor):
    """accounting.assurance-governance: an audit's letter to those charged with governance (CAS 260, 265), at ``stage`` (planning,
    or completion), written in code from the file, made a PDF, kept on the file and sent to the client on the portal.
    Once each."""
    from nova import pdf
    hub, ref = engine.hub, run["record"]
    f = pack._read(hub, ref) or {}
    stage = str(params.get("stage") or "completion")
    if f.get("kind") != "audit":
        return {"summary": "Not an audit."}
    on_key, pdf_key = (("governance_planning_on", "governance_planning_pdf") if stage == "planning"
                       else ("governance_on", "governance_pdf"))
    if f.get(on_key):
        return {"summary": "Sent already."}
    client = pack._ref(f.get("client"))
    name = lib.reports._client_name(hub, client)
    risks = risks_of(hub, ref)
    ms = misstatements_of(hub, ref)
    totals = misstatement_totals(ms, f.get("trivial"))
    unc = [m for m in ms if m.get("status") in ("open", "uncorrected")
           and abs(pack._dec(m.get("amount"), ZERO)) >= pack._dec(f.get("trivial"), ZERO)]
    text = governance_letter(f, stage, name, risks, totals, unc, hub)
    year = lib.reports._long_day(f.get("year_end"))
    stem = f"Governance-{stage}-{str(f.get('year_end'))[:10]}-{re.sub(r'[^A-Za-z0-9]+', '-', name).strip('-')}"
    doc = hub.add_file(actor, "EngagementFile", pdf.render(f"{name} · Communication with governance", text),
                       f"{stem}.pdf", "application/pdf")
    lib.ledger._write(hub, actor, ref, run, f, {on_key: lib.assurance._today(engine).isoformat(), pdf_key: doc})
    word = "planned scope and timing" if stage == "planning" else "findings"
    got = pack._communication(
        engine, run, actor, client, step=step, channel="portal", about=ref, files=[doc],
        subject=f"Our audit of the year ended {year}: its {word}",
        body=f"Canadian Auditing Standards ask us to write to those charged with governance about the {word} of our "
             f"audit of the year ended {year}. Our letter is attached. Thank you.")
    return {**got, "summary": f"The letter on the audit's {word} sent to those charged with governance."}


def act_quality_review(engine, run, step, params, actor):
    """accounting.assurance-quality-review: the report drafted, and the firm's policy gives the engagement an engagement quality
    review (CSQM 2): its record is made for the reviewer the file names, with the team copied onto it, none of whom
    may sign it; one signed already is reopened, to be reviewed again. Refused for a reviewer on the team."""
    hub, ref = engine.hub, run["record"]
    f = pack._read(hub, ref) or {}
    if not quality_review_required(hub, f.get("kind")):
        return {"summary": "The firm's policy gives this engagement no quality review."}
    problems = reviewer_problems(hub, f.get("kind"), f.get("quality_reviewer"), f.get("team"))
    if problems:
        raise ValueError(problems[0])
    have = next((q for q in pack._client_records(hub, pack._ref(f.get("client")), "QualityReview")
                 if pack._ref(q.get("file")) == ref), None)
    if have:
        qref = f"QualityReview/{have['id']}"
        if have.get("status") == "completed":
            hub.move_record(actor, qref, "reviewing", {"note": "The file was sent back to the work: the review is "
                                                               "done again."}, run_id=run["id"])
        return {"review": qref, "summary": "The quality review is open to be done again."}
    rec = hub.create_record(actor, "QualityReview", {
        "file": ref, "client": pack._ref(f.get("client")), "client_name": f.get("client_name") or "",
        "reviewer": f["quality_reviewer"], "engagement_partner": f.get("engagement_partner"),
        "team": list(f.get("team") or []), "status": "reviewing",
        "checklist": [{"item": i, "answer": None, "comment": None} for i in QUALITY_ITEMS]}, run_id=run["id"])
    return {"review": f"QualityReview/{rec['id']}",
            "summary": f"{(hub.db.members.get(f['quality_reviewer']) or {}).get('name') or 'The reviewer'} is asked "
                       f"to review the file before the report is signed."}


# ---------------------------------------------------------------------------------------------------- checks
def check_audit_planned(record, hub) -> list[str]:
    """accounting.assurance-audit-planned, on an audit file's planning: the quality reviewer the firm's policy calls for is named
    and off the team; each procedure its risks link is approved in the library; and the audit plan paper is on the file
    and lists the risks as they are now."""
    out = reviewer_problems(hub, record.get("kind"), record.get("quality_reviewer"), record.get("team"))
    fref = f"EngagementFile/{record['id']}"
    for r in risks_of(hub, fref):
        for x in r.get("procedures") or []:
            p = pack._read(hub, x)
            if p is None or p.get("status") != "approved":
                out.append(f"a risk links {(p or {}).get('code') or 'a procedure'}, which is not approved in the "
                           f"library (a partner or manager approves it, signed)")
    wp = plan_paper(hub, fref)
    if wp is None:
        out.append("the audit plan paper (A-3) is not on the file")
    elif _plain_plan(wp.get("plan")) != _plain_plan(plan_rows(hub, fref)):
        out.append("the audit plan paper (A-3) does not list the risks as they are now: reopen it, and have it "
                   "reviewed again")
    return list(dict.fromkeys(out))


def check_audit_complete(record, hub) -> list[str]:
    """accounting.assurance-audit-complete, on an audit file's completion: the opinion fits what the work found. The misstatements
    not corrected, worked out here from the misstatements themselves, do not reach materiality unless the opinion is
    modified (CAS 450.11, 705); going concern's conclusion fits the opinion (CAS 570); and what management
    represented about uncorrected misstatements still holds."""
    fref = f"EngagementFile/{record['id']}"
    out = []
    form = record.get("conclusion") or "unmodified"
    got = misstatement_totals(misstatements_of(hub, fref), record.get("trivial"))
    if evaluate(got["not_corrected"], record.get("materiality"), record.get("performance_materiality")) == "material" \
            and form == "unmodified":
        out.append(f"the misstatements not corrected ({pack._money(got['not_corrected'])}) reach materiality "
                   f"({pack._money(record.get('materiality'))}): the opinion is not unmodified (CAS 450.11, 705)")
    gc = record.get("going_concern")
    if gc == "uncertainty-not-disclosed" and form == "unmodified":
        out.append("a material uncertainty about going concern is not adequately disclosed: the opinion is qualified "
                   "or adverse (CAS 570.23)")
    if gc == "not-appropriate" and form != "adverse":
        out.append("the going concern basis is not appropriate: the opinion is adverse (CAS 570.21)")
    letter = lib.assurance._letter_for(hub, fref)
    if letter and letter.get("status") == "signed" and letter.get("uncorrected") is not None \
            and got["not_corrected"] > pack._dec(letter.get("uncorrected"), ZERO):
        out.append(f"the misstatements not corrected ({pack._money(got['not_corrected'])}) are more than management "
                   f"represented on ({pack._money(letter['uncorrected'])}): withdraw the representation letter and "
                   f"have it signed again")
    return out


def check_quality_review(record, hub) -> list[str]:
    """accounting.assurance-quality-review, on a report's signing: where the firm's policy gives the engagement a quality review,
    its reviewer is named and off the team as it stands now. (That they signed it completed is the file's own check.)"""
    return reviewer_problems(hub, record.get("kind"), record.get("quality_reviewer"), record.get("team"))


def check_quality_reviewer_named(record, hub) -> list[str]:
    """accounting.assurance-quality-reviewer-named, on an engagement's acceptance: for a kind of engagement the firm's policy gives
    a quality review, the engagement names its reviewer, off the team."""
    return reviewer_problems(hub, record.get("service"), record.get("quality_reviewer"), record.get("team"))


def check_risk_procedures(record, hub) -> list[str]:
    """accounting.assurance-risk-procedures, on a risk's response: each procedure it links is approved in the library."""
    out = []
    for x in record.get("procedures") or []:
        p = pack._read(hub, x)
        if p is None or p.get("status") != "approved":
            out.append(f"{(p or {}).get('code') or 'a procedure'} is not approved in the library: a partner or "
                       f"manager approves it, signed, before a risk links it")
    return out


# ---------------------------------------------------------------------------------------------- summaries
def summary_risk(rec):
    bits = [{"high": "High", "moderate": "Moderate", "low": "Low"}.get(rec.get("inherent") or "", ""),
            "significant" if rec.get("significant") else "", "fraud" if rec.get("fraud") else "",
            AREA_NAMES.get(rec.get("area") or "", "")]
    return " · ".join(b for b in bits if b) or None


def summary_misstatement(rec):
    bits = [pack._money(rec.get("amount")) if rec.get("amount") is not None else "", rec.get("kind") or "",
            "overstated" if rec.get("effect") == "overstated" else "understated" if rec.get("effect") else ""]
    return " · ".join(b for b in bits if b) or None


def confirmation_difference(rec) -> Decimal | None:
    """The balance a party confirmed less the books', exactly (None until they replied)."""
    got, books = pack._dec(rec.get("confirmed_balance"), None), pack._dec(rec.get("balance"), None)
    return pack._cents(got - books) if got is not None and books is not None else None


def summary_confirmation(rec):
    diff = confirmation_difference(rec)
    bits = [rec.get("kind") or "", pack._money(rec.get("balance")) if rec.get("balance") is not None else "",
            f"differs by {pack._money(abs(diff))}" if diff else ""]
    return " · ".join(b for b in bits if b) or None


def summary_quality(rec):
    return {"reviewing": "Being reviewed", "completed": "Completed"}.get(rec.get("status") or "")


def summary_procedure(rec):
    bits = [rec.get("kind") or "", rec.get("sample_method") or "", rec.get("status") or ""]
    return " · ".join(b for b in bits if b) or None


def writes_plan_rows(record, hub, ref):
    """What sending the audit plan paper for review writes: its rows, listed again from the risks as they are now, so
    what the reviewer signs is the plan as it stands (a risk rebutted or changed since the paper was last written is
    in it). Any other paper writes nothing."""
    if record.get("kind") != "plan":
        return {}
    return {"plan": plan_rows(hub, pack._ref(record.get("file"))) or None}


ACTIONS = {"accounting.assurance-risk-open": act_risk_open, "accounting.assurance-risk-planned": act_risk_planned,
           "accounting.assurance-misstatement-open": act_misstatement_open, "accounting.assurance-misstatements": act_misstatements,
           "accounting.assurance-confirmation-open": act_confirmation_open, "accounting.assurance-confirmation-send": act_confirmation_send,
           "accounting.assurance-completion-papers": act_completion_papers, "accounting.assurance-governance": act_governance,
           "accounting.assurance-quality-review": act_quality_review}
CHECKS = {"accounting.assurance-audit-planned": check_audit_planned, "accounting.assurance-audit-complete": check_audit_complete,
          "accounting.assurance-quality-review": check_quality_review,
          "accounting.assurance-quality-reviewer-named": check_quality_reviewer_named,
          "accounting.assurance-risk-procedures": check_risk_procedures}
WRITES = {"accounting.assurance-plan-rows": writes_plan_rows}
SUMMARIES = {"AuditRisk": summary_risk, "Misstatement": summary_misstatement, "BalanceConfirmation": summary_confirmation,
             "QualityReview": summary_quality, "AuditProcedure": summary_procedure}
