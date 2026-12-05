"""REPORTS (accounting 1.19): what a client's books say, worked out in code.

From the posted entries: the trial balance as of a day (:func:`trial_balance`), each account's balance, the revenue and
expenses of the fiscal year to that day, the years before carried into retained earnings (or the owner's capital);
at the year's end a TrialBalance record keeps it, with the year before beside it, and the work that relies on it pins
it. From a kept trial balance: the financial statements (:func:`statements`, ASPE, or a special-purpose basis): the
classified balance sheet, the income statement, retained earnings and cash flows by the indirect method; the
corporation's tax figures (the GIFI's Schedules 100 and 125, T2 Schedule 1 and Schedule 8 from the fixed-asset
register); a GST/HST return's lines for a filing period; and a month's management report, against the month before,
the year before and the budget.

Every number here is code's. An agent words what a person reads beside them (a note's sentences, a month's
commentary) and never writes a figure: its words carry no digits (the guards).

Run as a module of the pack's code (the hub hashes it with pack.py): it sees ``pack`` and ``lib``.
"""
import csv
import io
import re
from datetime import date, timedelta
from decimal import Decimal

ZERO = Decimal(0)
BALANCE_KINDS = ("asset", "liability", "equity")
INCOME_KINDS = ("revenue", "expense")
# where each statement group is shown: (statement, section)
CURRENT_ASSETS = ("cash", "receivables", "inventory", "prepaid", "clearing")
CURRENT_LIABILITIES = ("credit-cards", "payables", "sales-tax", "suspense", "other-liabilities")
LONG_TERM_LIABILITIES = ("loans", "shareholder-loan")
WORKING_CAPITAL = (*CURRENT_ASSETS[1:], *CURRENT_LIABILITIES)
INVESTING = ("capital-assets", "other-assets")
FINANCING = ("loans", "shareholder-loan", "share-capital", "retained-earnings", "owner-capital", "drawings")
EQUITY_GROUPS = ("share-capital", "retained-earnings", "owner-capital", "drawings")
GROUP_WORDS = {
    "cash": "Cash", "receivables": "Accounts receivable", "inventory": "Inventory", "prepaid": "Prepaid expenses",
    "clearing": "Amounts in transit", "capital-assets": "Capital assets", "other-assets": "Other assets",
    "credit-cards": "Credit cards", "payables": "Accounts payable and accrued liabilities", "sales-tax": "GST/HST",
    "suspense": "Amounts to be placed", "other-liabilities": "Other liabilities", "loans": "Loans",
    "shareholder-loan": "Due to shareholder", "share-capital": "Share capital", "retained-earnings":
    "Retained earnings", "owner-capital": "Owner's capital", "drawings": "Owner's drawings", "revenue": "Revenue",
    "other-revenue": "Other revenue", "cost-of-sales": "Cost of sales", "operating": "Operating expenses",
    "home-office": "Business use of home", "amortization": "Amortization", "income-tax": "Income taxes"}
BUDGET_SHARE = Decimal("0.10")  # a line over (or under) its budget to date by this share (and by the ledger's SWING)
BASIS_WORDS = {
    "aspe": "These financial statements are prepared in accordance with Canadian accounting standards for private "
            "enterprises.",
    "income-tax": "These financial statements are prepared on the basis the client uses for its income tax return: "
                  "a special-purpose basis, not Canadian accounting standards for private enterprises.",
    "cash": "These financial statements are prepared on the cash basis: revenue when it is received and expenses "
            "when they are paid. It is a special-purpose basis, not Canadian accounting standards for private "
            "enterprises.",
    "other": "These financial statements are prepared on the special-purpose basis described in the engagement "
             "letter, not Canadian accounting standards for private enterprises."}


def _aref(a) -> str:
    return f"Account/{a['id']}"


def _num(a) -> tuple:
    return lib.ledger._num(a)


def _signed(kind) -> int:
    """+1 where an account's balance is its debits less credits (an asset, an expense), -1 otherwise."""
    return 1 if kind in ("asset", "expense") else -1


def _row_value(r) -> Decimal:
    """A trial balance row's debits less credits."""
    return pack._dec(r.get("debit"), ZERO) - pack._dec(r.get("credit"), ZERO)


def _prior_value(r) -> Decimal:
    return pack._dec(r.get("prior_debit"), ZERO) - pack._dec(r.get("prior_credit"), ZERO)


def _sides(v: Decimal) -> dict:
    v = pack._cents(v)
    return {"debit": v if v > 0 else None, "credit": -v if v < 0 else None}


def _months(a: date, b: date) -> int:
    """The months from ``a``'s to ``b``'s, both counted."""
    return (b.year - a.year) * 12 + b.month - a.month + 1


def _long_day(d) -> str:
    d = pack._as_day(d)
    return f"{d:%B} {d.day}, {d.year}" if d else "—"


def _lower_first(s: str) -> str:
    """Words to follow others: their first letter small, unless they start with an acronym (GST/HST)."""
    return s if s[:2].isupper() else s[:1].lower() + s[1:]


def _plural(n, one, many) -> str:
    return f"{n} {one if n == 1 else many}"


def _no_digits(s) -> str:
    """Words for an agent, its digits taken out (a name like "Meals 50%"): it is shown no figure."""
    return re.sub(r"\s{2,}", " ", re.sub(r"[\d%$.,]+(?=\s|$)|\d", "", str(s or ""))).strip()


def _client_name(hub, client_ref) -> str:
    return (pack._read(hub, client_ref) or {}).get("name") or "the client"


# ------------------------------------------------------------------------------------------------- the fiscal year
def fiscal_year(hub, client_ref, day: date) -> tuple[date, date]:
    """The first and last days of the client's fiscal year that ``day`` falls in: a business's year ends on its
    ``fiscal_year_end`` (MM-DD); anyone else's is the calendar year."""
    start = lib.importing.fiscal_start(hub, client_ref, day)
    # a year is 365 or 366 days: 366 days on is always in the next one
    return start, lib.importing.fiscal_start(hub, client_ref, start + timedelta(days=366)) - timedelta(days=1)


def year_end_of(hub, client_ref, day: date) -> date:
    return fiscal_year(hub, client_ref, day)[1]


# --------------------------------------------------------------------------------------------- the trial balance
def trial_balance(hub, client_ref, through: date, accounts=None, entries=None) -> dict:
    """The client's trial balance at the end of ``through``, from their posted entries: each account with a balance
    (``rows``: its reference, number, name, kind, group, GIFI code, debit or credit); an asset, liability or equity
    account at its balance; a revenue or expense account at its movement over the fiscal year to that day. The
    revenue and expenses of the years before are carried into the retained-earnings account (for someone not a
    corporation, the owner's capital: ``carried``). ``net_income`` is the year's revenue less its expenses;
    ``waiting``, the entries dated by then that are not posted yet; ``unknown``, what an account not in the chart
    holds (nothing, in books that are right)."""
    accounts = accounts if accounts is not None else lib.ledger.accounts_of(hub, client_ref)
    entries = entries if entries is not None else pack._client_records(hub, client_ref, "JournalEntry")
    start, end = fiscal_year(hub, client_ref, through)
    every = lib.ledger.movements(entries, None, through)
    before = lib.ledger.movements(entries, None, start - timedelta(days=1))
    by_ref = {_aref(a): a for a in accounts}
    income = {r for r, a in by_ref.items() if a.get("kind") in INCOME_KINDS}
    carried = sum((v for r, v in before.items() if r in income), ZERO)
    target = lib.importing._earnings_account(accounts)
    rows, unknown = [], ZERO
    for ref in every:
        if ref not in by_ref:
            unknown += every[ref]
    for a in sorted(accounts, key=_num):
        ref = _aref(a)
        v = every.get(ref, ZERO) - (before.get(ref, ZERO) if ref in income else ZERO)
        if target and ref == _aref(target):
            v += carried
        if not pack._cents(v):
            continue
        rows.append({"account": ref, "number": str(a.get("number") or ""), "name": a.get("name"),
                     "kind": a.get("kind"), "group": a.get("group"), "gifi": a.get("gifi"), **_sides(v)})
    debits = sum((pack._dec(r["debit"], ZERO) for r in rows), ZERO)
    credits = sum((pack._dec(r["credit"], ZERO) for r in rows), ZERO)
    net = -sum((_row_value(r) for r in rows if r["kind"] in INCOME_KINDS), ZERO)
    waiting = [f"JournalEntry/{e['id']}" for e in entries
               if e.get("status") in lib.ledger.UNPOSTED and pack._as_day(e.get("date"))
               and pack._as_day(e["date"]) <= through]
    return {"through": through, "from": start, "year_end": end, "rows": rows, "debits": pack._cents(debits),
            "credits": pack._cents(credits), "net_income": pack._cents(net), "carried": pack._cents(-carried),
            "carried_to": _aref(target) if target and carried else None, "waiting": waiting,
            "unknown": pack._cents(unknown)}


def with_prior(rows: list[dict], prior_rows: list[dict]) -> list[dict]:
    """This year's rows with last year's beside them (``prior_debit``, ``prior_credit``): an account in either year,
    in the chart's order."""
    mine = {r["account"]: {**r, "prior_debit": None, "prior_credit": None} for r in rows}
    for p in prior_rows:
        got = mine.setdefault(p["account"], {k: p.get(k) for k in ("account", "number", "name", "kind", "group",
                                                                   "gifi")} | {"debit": None, "credit": None})
        got["prior_debit"], got["prior_credit"] = p.get("debit"), p.get("credit")
    return sorted(mine.values(), key=lambda r: lib.ledger._num({"number": r.get("number")}))


def _shifted(entries, frm: date) -> list[dict]:
    """The entries, each opening entry dated the year's first day (``frm``) moved to the day before it: the balances
    a client's books here start from are the year before's closing ones, so the year before shows them."""
    out = []
    for e in entries:
        if e.get("kind") == "opening" and pack._as_day(e.get("date")) == frm:
            e = {**e, "date": (frm - timedelta(days=1)).isoformat()}
        out.append(e)
    return out


def _earnings_groups(corporation: bool) -> tuple:
    """The groups the statement of retained earnings (or of the owner's equity) follows."""
    return ("retained-earnings",) if corporation else ("owner-capital", "drawings")


def year_figures(hub, client_ref, as_of: date, frm: date | None = None) -> dict:
    """What a TrialBalance kept for the year to ``as_of`` holds: the year's rows with the year before's beside them,
    the totals, the net income of each year, what the years before carried into retained earnings, the equity the
    year before started at (``prior_opening_equity``, None when the books do not go back that far), and what stops it
    being taken (``problems``): the books kept here and not closed through the day; entries dated by then not posted;
    debits not equal to credits; an amount on an account not in the chart."""
    frm = frm or fiscal_year(hub, client_ref, as_of)[0]
    accounts = lib.ledger.accounts_of(hub, client_ref)
    entries = _shifted(pack._client_records(hub, client_ref, "JournalEntry"), frm)
    cur = trial_balance(hub, client_ref, as_of, accounts, entries)
    prior = trial_balance(hub, client_ref, frm - timedelta(days=1), accounts, entries)
    older_day = lib.importing.fiscal_start(hub, client_ref, frm - timedelta(days=1)) - timedelta(days=1)
    older = trial_balance(hub, client_ref, older_day, accounts, entries)
    groups = _earnings_groups(lib.importing.corporation(hub, client_ref))
    prior_opening = None
    if older["rows"]:
        prior_opening = pack._cents(-sum((_row_value(r) for r in older["rows"] if r.get("group") in groups), ZERO)
                                    + older["net_income"])
    problems = []
    if lib.ledger.kept_in(hub, client_ref) == "here" and not lib.ledger._closed(hub, client_ref, as_of.isoformat()):
        problems.append(f"The books are not closed through {as_of.isoformat()}: close the year's last month first.")
    if cur["waiting"]:
        problems.append(f"{_plural(len(cur['waiting']), 'entry', 'entries')} dated by {as_of.isoformat()} "
                        f"{'is' if len(cur['waiting']) == 1 else 'are'} not posted yet: approve and post, or "
                        f"withdraw, first.")
    if cur["debits"] != cur["credits"]:
        problems.append(f"Debits ({pack._money(cur['debits'])}) do not equal credits ({pack._money(cur['credits'])}).")
    if cur["unknown"]:
        problems.append(f"{pack._money(cur['unknown'])} is on an account not in the client's chart.")
    return {"rows": with_prior(cur["rows"], prior["rows"]), "debits": cur["debits"], "credits": cur["credits"],
            "net_income": cur["net_income"], "prior_net_income": prior["net_income"], "carried": cur["carried"],
            "prior_opening_equity": prior_opening, "entries_waiting": len(cur["waiting"]),
            "problems": "\n".join(problems) or None}


# ------------------------------------------------------------------------------------------ the fixed-asset register
def _amortized(fa, entries, frm: date) -> Decimal:
    """The amortization the books took on an asset before ``frm``, by the year-end entries code drafted for it."""
    tag = f"amort-{fa['id']}-"
    got = ZERO
    for e in entries:
        day = pack._as_day(e.get("date"))
        if e.get("status") == "posted" and str(e.get("their_ref") or "").startswith(tag) and day and day < frm:
            got += sum((pack._dec(ln.get("credit"), ZERO) for ln in e.get("lines") or []), ZERO)
    return got


def amortization(fa: dict, frm: date, through: date, entries) -> Decimal:
    """An asset's amortization for the books from ``frm`` through ``through``, to the cent: by the month, counted
    from the month it was bought (or ``frm``) to ``through`` (or the month before it was sold), both counted;
    straight-line, its cost less its residual value over its life; declining, its cost less what was taken before at
    its rate a year; none, nothing. Never more than its cost less its residual value and what was taken before
    (``opening_accumulated``, and the year-end entries code drafted for it before ``frm``)."""
    cost = pack._dec(fa.get("cost"), ZERO)
    residual = pack._dec(fa.get("residual"), ZERO)
    acquired = pack._as_day(fa.get("acquired_on"))
    method = fa.get("method") or "straight-line"
    if not acquired or cost <= 0 or method == "none":
        return ZERO
    start = max(frm, acquired.replace(day=1))
    end = through
    disposed = pack._as_day(fa.get("disposed_on"))
    if disposed:
        end = min(end, disposed.replace(day=1) - timedelta(days=1))
    if end < start:
        return ZERO
    months = _months(start, end)
    before = pack._dec(fa.get("opening_accumulated"), ZERO) + _amortized(fa, entries, frm)
    if method == "straight-line":
        life = pack._dec(fa.get("life_years"))
        if not life or life <= 0:
            return ZERO
        amount = (cost - residual) / (life * 12) * months
    else:
        rate = pack._dec(fa.get("rate"))
        if not rate or rate <= 0:
            return ZERO
        amount = (cost - before) * rate / 100 * months / 12
    return pack._cents(max(ZERO, min(amount, cost - residual - before)))


def _amort_accounts(fa, accounts) -> tuple:
    """The accounts an asset's amortization goes on: its own, else the chart's first amortization expense, and the
    account numbered after the asset's whose name says it is the accumulated amortization."""
    by_ref = {_aref(a): a for a in accounts}
    live = sorted((a for a in accounts if a.get("status") != "closed"), key=_num)
    exp = by_ref.get(pack._ref(fa.get("expense_account"))) or next(
        (a for a in live if a.get("group") == "amortization"), None)
    acc = by_ref.get(pack._ref(fa.get("accumulated_account")))
    asset = by_ref.get(pack._ref(fa.get("asset_account")))
    if acc is None and asset is not None and str(asset.get("number") or "").isdigit():
        nxt = str(int(asset["number"]) + 1)
        acc = next((a for a in live if str(a.get("number")) == nxt
                    and str(a.get("name") or "").lower().startswith("accumulated")), None)
    return exp, acc


# ------------------------------------------------------------------------------------- the year-end trial balance
def act_year_adjust(engine, run, step, params, actor):
    """accounting.reports-year-adjust: the year's adjusting entries code proposes, each drafted for a manager's approval (its
    own workflow, journal-entry): each fixed asset's amortization for the year, Dr its expense, Cr its accumulated
    amortization; one drafted already (its key, ``their_ref``, says so) is not drafted again. Then the year's figures
    on the trial balance (:func:`year_figures`). Accruals are entered by hand."""
    hub, ref = engine.hub, run["record"]
    tb = pack._read(hub, ref) or {}
    client = pack._ref(tb.get("client"))
    through = pack._as_day(tb.get("as_of"))
    frm = pack._as_day(tb.get("year_from")) or fiscal_year(hub, client, through)[0]
    accounts = lib.ledger.accounts_of(hub, client)
    entries = pack._client_records(hub, client, "JournalEntry")
    by_tag = {e.get("their_ref"): e for e in entries if e.get("their_ref")}
    made, notes = [], []
    for fa in sorted(pack._client_records(hub, client, "FixedAsset"),
                     key=lambda f: (str(f.get("acquired_on") or ""), f["id"])):
        name = fa.get("name") or hub.key_of(f"FixedAsset/{fa['id']}") or "an asset"
        tag = f"amort-{fa['id']}-{through.isoformat()}"
        have = by_tag.get(tag)
        if have:
            notes.append(f"{name}: the year's amortization entry was withdrawn; enter one by hand if it is needed"
                         if have.get("status") == "withdrawn" else
                         f"{name}: amortization entry {have.get('number') or 'drafted'} ({have.get('status')})")
            continue
        amount = amortization(fa, frm, through, entries)
        if not amount:
            continue
        if lib.ledger._closed(hub, client, through.isoformat()):
            notes.append(f"{name}: {pack._money(amount)} of amortization is due, but {through.isoformat()} is "
                         f"closed: reopen the month to enter it")
            continue
        exp, acc = _amort_accounts(fa, accounts)
        if not exp or not acc:
            notes.append(f"{name}: {pack._money(amount)} of amortization is due, but there is no "
                         f"{'amortization expense' if not exp else 'accumulated amortization'} account for it: "
                         f"name one on the asset")
            continue
        memo = f"Amortization of {name}"[:200]
        rec = hub.create_record(actor, "JournalEntry", {
            "client": client, "date": through.isoformat(), "kind": "adjusting", "source": "code",
            "status": "draft", "their_ref": tag, "description": f"{memo}, year to {through.isoformat()}",
            "lines": [{"account": _aref(exp), "debit": amount, "memo": memo},
                      {"account": _aref(acc), "credit": amount, "memo": memo}]}, run_id=run["id"])
        made.append(f"JournalEntry/{rec['id']}")
        notes.append(f"{name}: {pack._money(amount)} of amortization drafted, for a manager's approval")
    if made:
        lib.ledger.refresh_closes(hub, actor, run, client, through.isoformat())
    values = {**year_figures(hub, client, through, frm), "adjustments": "\n".join(notes) or None}
    lib.ledger._write(hub, actor, ref, run, pack._read(hub, ref), values)
    return {"entries": made,
            "summary": (f"{_plural(len(made), 'adjusting entry', 'adjusting entries')} drafted for approval"
                        if made else "No adjusting entry to draft") + "; the year's figures worked out."}


def act_year_take(engine, run, step, params, actor):
    """accounting.reports-year-take: the year's figures worked out again as the bookkeeper sends it for review; ``ready`` when
    nothing stops it (else it goes back to them, saying what)."""
    hub, ref = engine.hub, run["record"]
    tb = pack._read(hub, ref) or {}
    client = pack._ref(tb.get("client"))
    values = year_figures(hub, client, pack._as_day(tb.get("as_of")), pack._as_day(tb.get("year_from")))
    lib.ledger._write(hub, actor, ref, run, tb, values)
    if values["problems"]:
        return {"ready": False, "summary": "Not ready for review: " + values["problems"].replace("\n", " ")}
    return {"ready": True, "summary": f"Ready for review: debits and credits {pack._money(values['debits'])}, "
                                      f"net income {pack._money(values['net_income'])}."}


def _client_services(hub, client_ref) -> list:
    return list((pack._read(hub, client_ref) or {}).get("services") or [])


def act_year_final(engine, run, step, params, actor):
    """accounting.reports-year-final: the year's trial balance is final, and what is made from it is started, each pinning it:
    the financial statements; for a corporation the firm does the T2 for, its tax figures. One made from it already
    is not made again."""
    hub, ref = engine.hub, run["record"]
    tb = pack._read(hub, ref) or {}
    client = pack._ref(tb.get("client"))
    made = []
    common = {"client": client, "trial_balance": ref, "year_end": tb.get("as_of"), "year_from": tb.get("year_from")}
    assured = lib.assurance.file_for(hub, client, tb.get("as_of"), open_only=True)
    if not any(pack._ref(f.get("trial_balance")) == ref for f in pack._client_records(hub, client,
                                                                                         "FinancialStatements")):
        fs = hub.create_record(actor, "FinancialStatements", {
            **common, "basis": (assured or {}).get("basis") or "aspe", "status": "figures",
            **({"books_by": tb["prepared_by"]} if tb.get("prepared_by") else {})}, run_id=run["id"])
        made.append(f"FinancialStatements/{fs['id']}")
    if lib.importing.corporation(hub, client) and "t2" in _client_services(hub, client) and not any(
            pack._ref(f.get("trial_balance")) == ref for f in pack._client_records(hub, client, "T2Figures")):
        t2 = hub.create_record(actor, "T2Figures", {**common, "year": pack._as_day(tb.get("as_of")).year,
                                                    "status": "figuring"}, run_id=run["id"])
        made.append(f"T2Figures/{t2['id']}")
    if assured:  # the year's compilation, review or audit takes it, with the statements made from it
        made += lib.assurance.take_year(hub, actor, run, f"EngagementFile/{assured['id']}").get("made") or []
    return {"made": made, "summary": "Final: " + (", ".join(hub.key_of(m) or m for m in made) + " started from it."
                                                  if made else "nothing new to start from it.")}


def open_year(hub, actor, run, client_ref, through: date) -> str | None:
    """At a fiscal year's end (month-open, for the month just ended): the year's trial balance, to be adjusted and
    taken, when the client has a chart and none is kept for that day yet. Its reference, or None."""
    if hub.record_type("TrialBalance") is None:
        return None
    if not client_ref or through != year_end_of(hub, client_ref, through) \
            or not lib.ledger.accounts_of(hub, client_ref):
        return None
    if any(str(t.get("as_of"))[:10] == through.isoformat()
           for t in pack._client_records(hub, client_ref, "TrialBalance")):
        return None
    rec = hub.create_record(actor, "TrialBalance", {
        "client": client_ref, "as_of": through.isoformat(),
        "year_from": fiscal_year(hub, client_ref, through)[0].isoformat(), "status": "adjusting"}, run_id=run["id"])
    return f"TrialBalance/{rec['id']}"


def refresh_years(hub, actor, run, client_ref, day) -> list[str]:
    """An entry posted (or one dated by then): each of the client's trial balances still being adjusted, through
    that day or after, worked out again. The references done again."""
    day = pack._as_day(day)
    out = []
    for tb in pack._client_records(hub, client_ref, "TrialBalance"):
        as_of = pack._as_day(tb.get("as_of"))
        if tb.get("status") != "adjusting" or not as_of or (day and day > as_of):
            continue
        ref = f"TrialBalance/{tb['id']}"
        lib.ledger._write(hub, actor, ref, run, tb,
                          year_figures(hub, client_ref, as_of, pack._as_day(tb.get("year_from"))))
        out.append(ref)
    return out


# -------------------------------------------------------------------------------------- the financial statements
def _lines(rows, groups) -> list[dict]:
    """One line for each account of ``groups`` (in the chart's order), this year and last, shown on its own side."""
    out = []
    for r in rows:
        if r.get("group") in groups:
            sign = _signed(r.get("kind"))
            out.append({"label": r.get("name") or r.get("number"), "account": r.get("account"),
                        "current": pack._cents(sign * _row_value(r)), "prior": pack._cents(sign * _prior_value(r))})
    return out


def _by_group(rows, groups) -> list[dict]:
    """One line for each of ``groups`` that has a balance either year: each the sum of its accounts, on its side."""
    out = []
    for g in groups:
        mine = [r for r in rows if r.get("group") == g]
        cur = sum((_signed(r.get("kind")) * _row_value(r) for r in mine), ZERO)
        pri = sum((_signed(r.get("kind")) * _prior_value(r) for r in mine), ZERO)
        if cur or pri:
            out.append({"label": GROUP_WORDS.get(g, g), "group": g, "current": pack._cents(cur),
                        "prior": pack._cents(pri)})
    return out


def _total(label, lines) -> dict:
    return {"label": label, "current": pack._cents(sum((ln["current"] for ln in lines), ZERO)),
            "prior": pack._cents(sum((ln["prior"] for ln in lines), ZERO)), "total": True}


def _net_income(rows, prior=False) -> Decimal:
    v = _prior_value if prior else _row_value
    return pack._cents(-sum((v(r) for r in rows if r.get("kind") in INCOME_KINDS), ZERO))


def statements(rows: list[dict], corporation: bool = True, prior_opening_equity=None) -> dict:
    """The financial statements from a kept trial balance's rows (this year's, and last year's beside them):

    * ``income``: revenue, cost of sales and gross profit, the operating expenses account by account, other revenue,
      income before income taxes, income taxes and net income;
    * ``balance``: current assets by group, capital assets (net), other assets; current liabilities by group, long-
      term ones; equity (share capital and retained earnings, or the owner's), with the year's net income; totals;
    * ``equity``: retained earnings (or the owner's equity) at the start of the year, the year's net income, what
      else moved it (dividends; an owner's capital in and drawings out), and at the end; each year;
    * ``cash``: cash flows by the indirect method: net income, amortization added back, the change in each part of
      working capital; capital assets bought (net of disposals); loans, shares and dividends; the change in cash,
      and cash at the start and end of the year. A capital asset bought on credit (a shareholder paid for it) shows
      as bought, and as financed: neither is cash, and the two come to nothing;
    * ``checks``: total assets equal total liabilities and equity, each year; the cash flows come to the change in
      cash; the income statement's sections come to the net income.

    ``prior_opening_equity`` is the equity last year started at (a kept trial balance's), None when the books do not
    go back that far: last year's opening is then taken as its closing, before its income."""
    ni, ni_prior = _net_income(rows), _net_income(rows, prior=True)
    revenue = _lines(rows, ("revenue",))
    cos = _lines(rows, ("cost-of-sales",))
    operating = _lines(rows, ("operating", "home-office", "amortization"))
    other = _lines(rows, ("other-revenue",))
    taxes = _lines(rows, ("income-tax",))
    total_revenue = _total("Total revenue", revenue)
    total_cos = _total("Total cost of sales", cos)
    gross = {"label": "Gross profit", "current": total_revenue["current"] - total_cos["current"],
             "prior": total_revenue["prior"] - total_cos["prior"], "total": True}
    exp_total = _total("Total operating expenses", operating)
    other_total = _total("Total other revenue", other)
    before_tax = {"label": "Income before income taxes",
                  "current": gross["current"] - exp_total["current"] + other_total["current"],
                  "prior": gross["prior"] - exp_total["prior"] + other_total["prior"], "total": True}
    tax_total = _total("Total income taxes", taxes)
    net_line = {"label": "Net income", "current": ni, "prior": ni_prior, "total": True}
    income = {"revenue": revenue, "total_revenue": total_revenue, "cost_of_sales": cos, "total_cost_of_sales":
              total_cos, "gross_profit": gross, "operating": operating, "total_operating": exp_total,
              "other_revenue": other, "before_tax": before_tax, "income_taxes": taxes, "net_income": net_line}
    # the balance sheet: the earnings line at each year's end takes that year's net income
    current_assets = _by_group(rows, CURRENT_ASSETS)
    capital = _lines(rows, ("capital-assets",))
    other_assets = _by_group(rows, ("other-assets",))
    total_current_assets = _total("Total current assets", current_assets)
    net_capital = _total("Capital assets, net", capital)
    assets = _total("Total assets", [*current_assets, *capital, *other_assets])
    current_liab = _by_group(rows, CURRENT_LIABILITIES)
    long_liab = _by_group(rows, LONG_TERM_LIABILITIES)
    liabilities = _total("Total liabilities", [*current_liab, *long_liab])
    equity_lines = _by_group(rows, EQUITY_GROUPS)
    earnings = "retained-earnings" if corporation else "owner-capital"
    line = next((ln for ln in equity_lines if ln["group"] == earnings), None)
    if line is None:
        line = {"label": GROUP_WORDS[earnings], "group": earnings, "current": ZERO, "prior": ZERO}
        equity_lines.append(line)
    line["current"] = pack._cents(line["current"] + ni)
    line["prior"] = pack._cents(line["prior"] + ni_prior)
    equity = _total("Total equity" if corporation else "Owner's equity", equity_lines)
    both = {"label": "Total liabilities and equity", "current": liabilities["current"] + equity["current"],
            "prior": liabilities["prior"] + equity["prior"], "total": True}
    balance = {"current_assets": current_assets, "total_current_assets": total_current_assets,
               "capital_assets": capital, "net_capital_assets": net_capital, "other_assets": other_assets,
               "total_assets": assets, "current_liabilities": current_liab,
               "total_current_liabilities": _total("Total current liabilities", current_liab),
               "long_term_liabilities": long_liab, "total_liabilities": liabilities, "equity": equity_lines,
               "total_equity": equity, "total_liabilities_and_equity": both}
    # retained earnings (or the owner's equity) through each year
    eq_rows = [r for r in rows if r.get("group") in _earnings_groups(corporation)]
    end_before = -sum((_row_value(r) for r in eq_rows), ZERO)          # this year's: last year's income carried in
    prior_end_before = -sum((_prior_value(r) for r in eq_rows), ZERO)  # last year's: before its own income
    opening = prior_end_before + ni_prior
    prior_opening = pack._dec(prior_opening_equity) if prior_opening_equity is not None else prior_end_before
    title = "Retained earnings" if corporation else "Owner's equity"
    moved_words = "Dividends and other changes" if corporation else "Capital put in, less drawings"
    equity_stmt = {"title": title, "lines": [
        {"label": f"{title}, beginning of year", "current": pack._cents(opening), "prior": pack._cents(prior_opening)},
        {"label": "Net income", "current": ni, "prior": ni_prior},
        {"label": moved_words, "current": pack._cents(end_before - opening),
         "prior": pack._cents(prior_end_before - prior_opening)},
        {"label": f"{title}, end of year", "current": pack._cents(end_before + ni), "prior": pack._cents(opening),
         "total": True}]}

    # cash flows: each account's change over the year, debits less credits
    def change(r):
        return _row_value(r) - _prior_value(r)

    amort = pack._cents(sum((_row_value(r) for r in rows if r.get("group") == "amortization"), ZERO))
    ops = [{"label": "Net income", "current": ni}]
    if amort:
        ops.append({"label": "Amortization", "current": amort})
    for g in WORKING_CAPITAL:
        c = -sum((change(r) for r in rows if r.get("group") == g), ZERO)
        if c:
            ops.append({"label": f"Change in {_lower_first(GROUP_WORDS[g])}",
                        "current": pack._cents(c)})
    inv = []
    cap_change = -sum((change(r) for r in rows if r.get("group") == "capital-assets"), ZERO) - amort
    if cap_change:
        inv.append({"label": "Capital assets bought, net of disposals", "current": pack._cents(cap_change)})
    oa = -sum((change(r) for r in rows if r.get("group") == "other-assets"), ZERO)
    if oa:
        inv.append({"label": "Change in other assets", "current": pack._cents(oa)})
    fin = []
    for g in FINANCING:
        c = -sum((change(r) for r in rows if r.get("group") == g), ZERO)
        if g == earnings:
            c -= ni_prior  # last year's income came in with this year's rows: it is no cash flow
        if c:
            label = {"retained-earnings": "Dividends and other changes in retained earnings",
                     "owner-capital": "Owner's capital put in", "drawings": "Owner's drawings",
                     "share-capital": "Shares issued (redeemed)"}.get(
                g, f"Change in {_lower_first(GROUP_WORDS[g])}")
            fin.append({"label": label, "current": pack._cents(c)})
    cash_rows = [r for r in rows if r.get("group") == "cash"]
    cash_end = pack._cents(sum((_row_value(r) for r in cash_rows), ZERO))
    cash_start = pack._cents(sum((_prior_value(r) for r in cash_rows), ZERO))
    flows = pack._cents(sum((x["current"] for x in (*ops, *inv, *fin)), ZERO))
    cash = {"operating": ops, "operating_total": pack._cents(sum((x["current"] for x in ops), ZERO)),
            "investing": inv, "investing_total": pack._cents(sum((x["current"] for x in inv), ZERO)),
            "financing": fin, "financing_total": pack._cents(sum((x["current"] for x in fin), ZERO)),
            "change": flows, "start": cash_start, "end": cash_end}
    had_prior = any(_prior_value(r) for r in rows)
    checks = {"balances": assets["current"] == both["current"],
              "balanced_prior": assets["prior"] == both["prior"] or not had_prior,
              "cash_agrees": flows == cash_end - cash_start,
              "income_agrees": before_tax["current"] - tax_total["current"] == ni
              and (before_tax["prior"] - tax_total["prior"] == ni_prior or not had_prior)}
    return {"income": income, "balance": balance, "equity": equity_stmt, "cash": cash, "checks": checks,
            "corporation": corporation}


CHECK_WORDS = {"balances": "Total assets do not equal total liabilities and equity this year.",
               "balanced_prior": "Total assets do not equal total liabilities and equity last year.",
               "cash_agrees": "The cash flows do not come to the change in cash.",
               "income_agrees": "An income or expense account is in no section of the income statement: give it "
                                "a group."}


def statement_lines(st: dict) -> list[dict]:
    """The statements as the rows a FinancialStatements keeps: each its statement, section, label, this year's
    amount and last year's (none for cash flows), and whether it is a total."""
    out = []

    def add(statement, section, ln, prior=True):
        out.append({"statement": statement, "section": section, "label": str(ln["label"])[:120],
                    "current": ln.get("current"), "prior": ln.get("prior") if prior else None,
                    "total": bool(ln.get("total"))})

    inc, bal, cf = st["income"], st["balance"], st["cash"]
    for ln in inc["revenue"]:
        add("income", "Revenue", ln)
    add("income", "Revenue", inc["total_revenue"])
    if inc["cost_of_sales"]:
        for ln in inc["cost_of_sales"]:
            add("income", "Cost of sales", ln)
        add("income", "Cost of sales", inc["total_cost_of_sales"])
        add("income", "Cost of sales", inc["gross_profit"])
    for ln in inc["operating"]:
        add("income", "Expenses", ln)
    add("income", "Expenses", inc["total_operating"])
    for ln in inc["other_revenue"]:
        add("income", "Other revenue", ln)
    add("income", "Net income", inc["before_tax"])
    for ln in inc["income_taxes"]:
        add("income", "Net income", ln)
    add("income", "Net income", inc["net_income"])
    for ln in bal["current_assets"]:
        add("balance", "Current assets", ln)
    add("balance", "Current assets", bal["total_current_assets"])
    if bal["capital_assets"]:
        for ln in bal["capital_assets"]:
            add("balance", "Capital assets", ln)
        add("balance", "Capital assets", bal["net_capital_assets"])
    for ln in bal["other_assets"]:
        add("balance", "Other assets", ln)
    add("balance", "Assets", bal["total_assets"])
    for ln in bal["current_liabilities"]:
        add("balance", "Current liabilities", ln)
    add("balance", "Current liabilities", bal["total_current_liabilities"])
    for ln in bal["long_term_liabilities"]:
        add("balance", "Long-term liabilities", ln)
    add("balance", "Liabilities", bal["total_liabilities"])
    for ln in bal["equity"]:
        add("balance", "Equity", ln)
    add("balance", "Equity", bal["total_equity"])
    add("balance", "Equity", bal["total_liabilities_and_equity"])
    for ln in st["equity"]["lines"]:
        add("equity", st["equity"]["title"], ln)
    for key, section in (("operating", "Operating activities"), ("investing", "Investing activities"),
                         ("financing", "Financing activities")):
        for ln in cf[key]:
            add("cash", section, ln, prior=False)
        add("cash", section, {"label": f"Cash from {section.lower()}", "current": cf[f"{key}_total"],
                              "total": True}, prior=False)
    add("cash", "Cash", {"label": "Change in cash", "current": cf["change"], "total": True}, prior=False)
    add("cash", "Cash", {"label": "Cash, beginning of year", "current": cf["start"]}, prior=False)
    add("cash", "Cash", {"label": "Cash, end of year", "current": cf["end"], "total": True}, prior=False)
    return out


STATEMENT_TITLES = {"balance": "Balance sheet", "income": "Statement of income",
                    "equity": "Statement of {title}", "cash": "Statement of cash flows"}


def _code(rows) -> str:
    return "```\n" + "\n".join(rows) + "\n```"


def _amount(v) -> str:
    """An amount on a statement: whole dollars and cents, a negative one in brackets, none as a dash."""
    if v is None:
        return ""
    v = pack._cents(v)
    return f"({abs(v):,.2f})" if v < 0 else f"{v:,.2f}"


def statements_text(lines: list[dict], year_end, corporation: bool, prior_shown: bool = True) -> list[str]:
    """The statements as formatted text (for :mod:`nova.pdf`): each a heading and its rows in columns."""
    out = []
    head = f"{_long_day(year_end)}"
    for statement in ("balance", "income", "equity", "cash"):
        mine = [ln for ln in lines if ln.get("statement") == statement]
        if not mine:
            continue
        title = STATEMENT_TITLES[statement].format(
            title="retained earnings" if corporation else "owner's equity")
        when = f"as at {head}" if statement == "balance" else f"for the year ended {head}"
        cols = f"{'':<50}{'This year':>16}" + (f"{'Last year':>16}" if prior_shown and statement != "cash" else "")
        rows, section = [cols], None
        for ln in mine:
            if ln.get("section") != section:
                section = ln.get("section")
                if statement != "equity":
                    rows += ["", str(section).upper()]
            label = ("  " if not ln.get("total") else "") + str(ln.get("label") or "")
            row = f"{label[:50]:<50}{_amount(ln.get('current')):>16}"
            if prior_shown and statement != "cash":
                row += f"{_amount(ln.get('prior')):>16}"
            rows.append(row)
        out += [f"## {title}, {when}", _code(rows)]
    return out


def _capital_note(hub, client, rows) -> list[str]:
    assets = [r for r in rows if r.get("group") == "capital-assets"]
    if not assets:
        return []
    fas = pack._client_records(hub, client, "FixedAsset")
    policy = []
    for fa in sorted(fas, key=lambda f: str(f.get("name") or "")):
        how = {"straight-line": f"straight-line over {pack._plain(fa.get('life_years'))} years"
               if fa.get("life_years") else "straight-line",
               "declining": f"declining balance at {pack._plain(fa.get('rate'))}% a year",
               "none": "not amortized"}.get(fa.get("method") or "straight-line", "")
        policy.append(f"- {fa.get('name')}: {how}")
    rows_text = [f"{'':<50}{'This year':>16}{'Last year':>16}"]
    for r in assets:
        rows_text.append(f"{str(r.get('name') or '')[:50]:<50}{_amount(_row_value(r)):>16}"
                         f"{_amount(_prior_value(r)):>16}")
    net = sum((_row_value(r) for r in assets), ZERO)
    net_prior = sum((_prior_value(r) for r in assets), ZERO)
    rows_text.append(f"{'Net':<50}{_amount(net):>16}{_amount(net_prior):>16}")
    return ["### Capital assets",
            "Capital assets are recorded at cost, less accumulated amortization. They are amortized as follows:"
            if policy else "Capital assets are recorded at cost, less accumulated amortization.",
            *(["\n".join(policy)] if policy else []), _code(rows_text)]


def notes_text(hub, fs: dict, rows: list[dict], corporation: bool, nature: str, revenue: str) -> str:
    """The notes to the statements, from their templates: the nature of operations and the revenue policy in the
    words drafted (no figure in them), the rest in code's; every amount in them code's."""
    client = pack._ref(fs.get("client"))
    out = ["### Nature of operations", nature.strip() or "—",
           "### Significant accounting policies", BASIS_WORDS.get(fs.get("basis") or "aspe", BASIS_WORDS["other"]),
           f"Revenue recognition: {revenue.strip() or '—'}"]
    out += _capital_note(hub, client, rows)
    loan = [r for r in rows if r.get("group") == "shareholder-loan"]
    if loan:
        cur = -sum((_row_value(r) for r in loan), ZERO)
        pri = -sum((_prior_value(r) for r in loan), ZERO)
        out += ["### Due to shareholder",
                f"The amount due to the shareholder, {pack._money(cur)} (last year {pack._money(pri)}), is "
                f"unsecured, bears no interest and has no fixed terms of repayment."]
    shares = [r for r in rows if r.get("group") == "share-capital"]
    if corporation and shares:
        cur = -sum((_row_value(r) for r in shares), ZERO)
        out += ["### Share capital", f"Issued: {pack._money(cur)}."]
    return "\n\n".join(out)


def _fs_figures(hub, fs) -> tuple[dict, dict, bool]:
    tb = pack._read(hub, fs.get("trial_balance")) or {}
    corp = lib.importing.corporation(hub, pack._ref(fs.get("client")))
    return tb, statements(tb.get("rows") or [], corp, tb.get("prior_opening_equity")), corp


def act_fs_figures(engine, run, step, params, actor):
    """accounting.reports-fs-figures: the statements worked out from the trial balance they pin (:func:`statements`), and what
    is wrong with them (``problems``: one that does not balance is not sent). The client's approval and what was sent
    before are cleared: what they approve is what is made now."""
    hub, ref = engine.hub, run["record"]
    fs = pack._read(hub, ref) or {}
    tb, st, corp = _fs_figures(hub, fs)
    problems = [w for k, w in CHECK_WORDS.items() if not st["checks"][k]]
    if tb.get("status") != "final":
        problems.insert(0, "Its trial balance is not final.")
    bal = st["balance"]
    values = {"statement_lines": statement_lines(st), "net_income": st["income"]["net_income"]["current"],
              "total_assets": bal["total_assets"]["current"], "total_liabilities": bal["total_liabilities"]["current"],
              "total_equity": bal["total_equity"]["current"], "problems": "\n".join(problems) or None,
              "client_signed_on": None, "client_signed_how": None, "signed_by_name": None, "sent_on": None,
              "statements_pdf": None}
    lib.ledger._write(hub, actor, ref, run, fs, values)
    revenue = [_no_digits(ln["label"]) for ln in st["income"]["revenue"] + st["income"]["other_revenue"]]
    return {"ok": not problems, "for_notes": {
        "corporation": corp, "basis": fs.get("basis") or "aspe", "revenue_accounts": [r for r in revenue if r],
        "capital_assets": bool(bal["capital_assets"]), "client": _no_digits(_client_name(hub, fs.get("client")))},
        "summary": f"Worked out from {hub.key_of(pack._ref(fs.get('trial_balance'))) or 'its trial balance'}: "
                   f"net income {pack._money(values['net_income'])}, total assets "
                   f"{pack._money(values['total_assets'])}" + (f"; {len(problems)} problem(s)" if problems else "")
                   + "."}


def _fs_pdf(hub, actor, fs, rows, corp, notes) -> dict:
    from nova import pdf
    name = _client_name(hub, fs.get("client"))
    title = f"{name} · Financial statements"
    text = [f"# {name}", f"Financial statements for the year ended {_long_day(fs.get('year_end'))}",
            *statements_text(fs.get("statement_lines") or [], fs.get("year_end"), corp,
                             prior_shown=any(_prior_value(r) for r in rows)),
            "## Notes to the financial statements", notes]
    stem = f"FS-{str(fs.get('year_end'))[:10]}-{re.sub(r'[^A-Za-z0-9]+', '-', name).strip('-')}"
    # statements under a compilation, review or audit say so on every page
    assured = lib.assurance.file_for(hub, pack._ref(fs.get("client")), fs.get("year_end"))
    footer = lib.assurance.footer_for((assured or {}).get("kind")) or "Prepared by the firm from the client's records"
    return hub.add_file(actor, "FinancialStatements", pdf.render(title, "\n\n".join(text), footer),
                        f"{stem}.pdf", "application/pdf")


def act_fs_notes(engine, run, step, params, actor):
    """accounting.reports-fs-notes: the notes, from their templates, with the words drafted for the nature of operations and
    the revenue policy (``nature``, ``revenue``; ``by``, who drafted them), and the statements as a PDF to review and
    send."""
    hub, ref = engine.hub, run["record"]
    fs = pack._read(hub, ref) or {}
    tb, st, corp = _fs_figures(hub, fs)
    nature, revenue = str(params.get("nature") or "").strip(), str(params.get("revenue") or "").strip()
    notes = notes_text(hub, fs, tb.get("rows") or [], corp, nature, revenue)
    values = {"nature": nature or None, "revenue_note": revenue or None, "notes": notes,
              "statements_pdf": _fs_pdf(hub, actor, fs, tb.get("rows") or [], corp, notes)}
    by = str(params.get("by") or "")
    if by and hub.db.members.get(by):
        values["notes_by"] = by
    lib.ledger._write(hub, actor, ref, run, fs, values)
    return {"summary": "Notes written and the statements made ready to review."}


def act_fs_send(engine, run, step, params, actor):
    """accounting.reports-fs-send: the statements the partner signed go to the client on the portal, to read and approve."""
    hub, ref = engine.hub, run["record"]
    fs = pack._read(hub, ref) or {}
    client = pack._ref(fs.get("client"))
    year = _long_day(fs.get("year_end"))
    body = (f"Your financial statements for the year ended {year} are ready. Please read them (attached), and "
            f"approve them on the portal, or tell us what you would like to ask first.")
    pdf = fs.get("statements_pdf")
    got = pack._communication(engine, run, actor, client, step=step, channel="portal", about=ref,
                              subject=f"Your financial statements for the year ended {year}", body=body,
                              files=[pdf] if pdf else None)
    lib.ledger._write(hub, actor, ref, run, fs, {"sent_on": lib.ledger._today(engine).isoformat()})
    return {**got, "summary": "Sent to the client on the portal to approve."}


# -------------------------------------------------------------------------------------------- the tax figures
GIFI_TOTALS_100 = [
    (1599, "Total current assets", lambda c: 1000 <= c <= 1598),
    (2008, "Total tangible capital assets", lambda c: 1600 <= c <= 2007 and c % 2 == 0),
    (2009, "Total accumulated amortization of tangible capital assets", lambda c: 1600 <= c <= 2007 and c % 2),
    (2599, "Total assets", lambda c: 1000 <= c <= 2598),
    (3139, "Total current liabilities", lambda c: 2600 <= c <= 3138),
    (3450, "Total long-term liabilities", lambda c: 3140 <= c <= 3449),
    (3499, "Total liabilities", lambda c: 2600 <= c <= 3498),
    (3620, "Total shareholder equity", lambda c: 3500 <= c <= 3619),
]
GIFI_TOTAL_WORDS = {
    3640: "Total liabilities and shareholder equity", 8089: "Total sales of goods and services",
    8299: "Total revenue", 8518: "Cost of sales", 8519: "Gross profit/loss", 9367: "Total operating expenses",
    9368: "Total expenses", 9369: "Net non-farming income",
    9970: "Net income/loss before taxes and extraordinary items",
    9999: "Net income/loss after taxes and extraordinary items", 3660: "Retained earnings/deficit – start",
    3680: "Net income/loss", 3700: "Dividends declared", 3849: "Retained earnings/deficit – end"}
GIFI_KIND = {"asset": (1000, 2599), "liability": (2600, 3499), "equity": (3500, 3849), "revenue": (8000, 8299),
             "expense": (8300, 9999)}


def _gifi_of(r):
    try:
        return int(r.get("gifi")) if r.get("gifi") not in (None, "") else None
    except (TypeError, ValueError):
        return None


def gifi(rows: list[dict]) -> dict:
    """The GIFI's Schedule 100 (the balance sheet) and Schedule 125 (the income statement), from a kept trial
    balance's rows: each code's amount (an asset or expense as its debits less credits, a liability, equity or
    revenue as its credits less debits; accumulated amortization so below nothing), the schedules' totals, and the
    retained earnings (3660 at the start, 3680 the net income, 3700 dividends, 3849 at the end). The retained-earnings
    accounts are not listed by their own codes: code 3600 is retained earnings at the year's end, with the year's
    income. ``missing``: an account with a balance and no code, or one out of its kind's range."""
    by_code: dict = {}
    missing = []
    for r in rows:
        v = _row_value(r)
        if not pack._cents(v) or r.get("group") == "retained-earnings":
            continue
        code = _gifi_of(r)
        lo, hi = GIFI_KIND.get(r.get("kind"), (0, 0))
        if code is None or not lo <= code <= hi:
            missing.append(f"{r.get('number')} {r.get('name')}" + (f" (code {code} is not a {r.get('kind')}'s)"
                                                                   if code is not None else " (no GIFI code)"))
            continue
        by_code[code] = by_code.get(code, ZERO) + _signed(r.get("kind")) * v
    ni = _net_income(rows)
    re_rows = [r for r in rows if r.get("group") == "retained-earnings"]
    re_end_before = -sum((_row_value(r) for r in re_rows), ZERO)
    opening = -sum((_prior_value(r) for r in re_rows), ZERO) + _net_income(rows, prior=True)
    by_code[3600] = by_code.get(3600, ZERO) + re_end_before + ni
    s100 = sorted((c, pack._cents(v)) for c, v in by_code.items() if c < 3850 and pack._cents(v))
    s125 = sorted((c, pack._cents(v)) for c, v in by_code.items() if c >= 8000 and pack._cents(v))

    def get(lo, hi):
        return pack._cents(sum((v for c, v in s125 if lo <= c <= hi), ZERO))

    t100 = {code: pack._cents(sum((v for c, v in s100 if within(c)), ZERO)) for code, _, within in GIFI_TOTALS_100}
    t100[3640] = t100[3499] + t100[3620]
    t125 = {8089: get(8000, 8088)}
    t125[8299] = t125[8089] + get(8090, 8298)
    t125[8518] = get(8300, 8517)
    t125[8519] = t125[8089] - t125[8518]
    t125[9367] = get(8520, 9366)
    t125[9368] = t125[8518] + t125[9367]
    t125[9369] = t125[8299] - t125[9368]
    t125[9970] = t125[9369]
    t125[9999] = t125[9970] - get(9975, 9995)
    retained = {3660: pack._cents(opening), 3680: ni, 3700: pack._cents(opening - re_end_before)}
    retained[3849] = retained[3660] + retained[3680] - retained[3700]
    return {"s100": s100, "s125": s125, "totals_100": t100, "totals_125": t125, "retained": retained,
            "missing": missing, "balances": t100[2599] == t100[3640]}


def schedule_1(g: dict, meals_share: Decimal, cca: Decimal, recapture=ZERO, terminal=ZERO) -> list[dict]:
    """T2 Schedule 1 (net income for tax purposes) from the year's GIFI and its Schedule 8: line A, the net income
    after taxes on the financial statements (9999); added back, current income taxes (101, from 9990), amortization
    (104, from 8670), recaptured CCA (107) and the meals and entertainment not deductible (121: 8523 by the share not
    deductible, one less ``meals_share``); taken off, the capital cost allowance (403) and a terminal loss (404);
    their totals (500, 510) and the net income for tax (C, to the T2's line 300). Each row: its line, what it is, its
    amount, and from what."""
    codes = dict(g["s125"])
    a = g["totals_125"][9999]
    meals = pack._cents(codes.get(8523, ZERO) * (1 - meals_share))
    added = [("101", "Provision for income taxes – current", codes.get(9990, ZERO), "GIFI 9990"),
             ("104", "Amortization of tangible assets", codes.get(8670, ZERO), "GIFI 8670"),
             ("107", "Recapture of capital cost allowance", recapture, "Schedule 8"),
             ("121", "Non-deductible meals and entertainment expenses", meals,
              f"GIFI 8523 {pack._money(codes.get(8523, ZERO))} x {pack._pct(1 - meals_share)}")]
    taken = [("403", "Capital cost allowance", cca, "Schedule 8"),
             ("404", "Terminal loss", terminal, "Schedule 8")]
    rows = [{"line": "A", "label": "Net income (loss) after taxes and extraordinary items, per the financial "
                                   "statements", "amount": a, "source": "GIFI 9999"}]
    rows += [{"line": ln, "label": w, "amount": pack._cents(v), "source": s} for ln, w, v, s in added if v]
    add = pack._cents(sum((pack._dec(v, ZERO) for _, _, v, _ in added), ZERO))
    rows.append({"line": "500", "label": "Total additions", "amount": add, "source": "lines 101-499"})
    rows += [{"line": ln, "label": w, "amount": pack._cents(v), "source": s} for ln, w, v, s in taken if v]
    take = pack._cents(sum((pack._dec(v, ZERO) for _, _, v, _ in taken), ZERO))
    rows.append({"line": "510", "label": "Total deductions", "amount": take, "source": "lines 401-499"})
    rows.append({"line": "C", "label": "Net income (loss) for income tax purposes", "amount": a + add - take,
                 "source": "A + 500 - 510: the T2's line 300"})
    return rows


def schedule_8(hub, client_ref, frm: date, through: date, year, opening: dict, prior: dict | None) -> dict:
    """T2 Schedule 8 (capital cost allowance), class by class, from the fixed-asset register: the undepreciated
    capital cost at the start (last year's tax figures' at the end, else the opening entered on these figures), what
    was bought in the year (A) and the lesser of proceeds and cost of what was sold (D), the base (O + A - D); a
    negative base is recaptured, a positive one with nothing left in the class is a terminal loss; else the CCA, at
    the class's rate, the year's net additions at its first-year rate (the accelerated investment incentive), never
    more than the base. ``problems``: a class with older assets and no opening; a class with no rate on file."""
    assets = pack._client_records(hub, client_ref, "FixedAsset")
    federal = pack.tax_rates(hub, year).get("federal")
    prior_close = {str(r.get("class")): pack._dec(r.get("closing"), ZERO)
                   for r in (prior or {}).get("schedule_8") or []} if prior else None
    rows, problems, flags = [], [], []
    for cls in pack.CCA_CLASSES:
        mine = [a for a in assets if str(a.get("cca_class") or "") == cls]
        if not mine and cls not in (prior_close or {}) and cls not in opening:
            continue
        older = [a for a in mine if (d := pack._as_day(a.get("acquired_on"))) and d < frm]
        if prior_close is not None and cls in prior_close:
            o = prior_close[cls]
        elif cls in opening:
            o = opening[cls]
        else:
            o = ZERO
            if older:
                problems.append(f"Class {cls}: assets from before the year and no undepreciated capital cost at its "
                                f"start: enter it on these figures (opening UCC).")
        bought = sum((pack._dec(a.get("cost"), ZERO) for a in mine
                      if (d := pack._as_day(a.get("acquired_on"))) and frm <= d <= through), ZERO)
        sold = [a for a in mine if (d := pack._as_day(a.get("disposed_on"))) and frm <= d <= through]
        d_amt = sum((min(pack._dec(a.get("proceeds"), ZERO), pack._dec(a.get("cost"), ZERO)) for a in sold), ZERO)
        net = bought - d_amt
        base = o + net
        left = [a for a in mine if (d := pack._as_day(a.get("acquired_on"))) and d <= through
                and not ((s := pack._as_day(a.get("disposed_on"))) and s <= through)]
        key = cls.replace(".", "_")
        rate, first = pack._amt(federal, f"cca_{key}"), pack._amt(federal, f"first_year_{key}")
        recapture = terminal = cca = ZERO
        if base < 0:
            recapture = -base
        elif base > 0 and not left:
            terminal = base
        elif base > 0:
            if rate is None:
                problems.append(f"Class {cls}: no CCA rate on file for {year}: add the year's federal TaxRate.")
            else:
                first = first if first is not None else rate
                cca = min(o * rate + net * first, base) if net > 0 else base * rate
        cca = pack._cents(cca)
        if cls == "10.1" and mine:
            cap = pack._amt(federal, "cap_10_1")
            flags.append("Class 10.1: each passenger vehicle is a class of its own, its cost capped"
                         + (f" at {pack._money(cap)}" if cap is not None else "") + ": check it in the tax software.")
        rows.append({"class": cls, "rate": rate, "opening": pack._cents(o), "additions": pack._cents(bought),
                     "disposals": pack._cents(d_amt), "base": pack._cents(base), "cca": cca,
                     "recapture": pack._cents(recapture), "terminal": pack._cents(terminal),
                     "closing": pack._cents(max(base, ZERO) - cca - terminal)})
    return {"rows": rows, "cca": pack._cents(sum((r["cca"] for r in rows), ZERO)),
            "recapture": pack._cents(sum((r["recapture"] for r in rows), ZERO)),
            "terminal": pack._cents(sum((r["terminal"] for r in rows), ZERO)), "problems": problems, "flags": flags}


def _gifi_label(code) -> str:
    return GIFI_TOTAL_WORDS.get(code) or next((w for c, w, _ in GIFI_TOTALS_100 if c == code), None) \
        or lib.gifi.CODES.get(code) or f"GIFI {code}"


def _gifi_tables(g: dict) -> tuple[list, list]:
    s100 = [{"code": c, "label": _gifi_label(c), "amount": v, "total": False} for c, v in g["s100"]]
    s100 += [{"code": c, "label": _gifi_label(c), "amount": v, "total": True}
             for c, v in sorted(g["totals_100"].items())]
    s100 += [{"code": c, "label": _gifi_label(c), "amount": v, "total": c == 3849}
             for c, v in g["retained"].items()]
    s125 = [{"code": c, "label": _gifi_label(c), "amount": v, "total": False} for c, v in g["s125"]]
    s125 += [{"code": c, "label": _gifi_label(c), "amount": v, "total": True}
             for c, v in sorted(g["totals_125"].items())]
    return s100, s125


def _t2_files(hub, actor, t2: dict, values: dict) -> dict:
    from nova import pdf
    name = _client_name(hub, t2.get("client"))
    buf = io.StringIO()
    out = csv.writer(buf)
    out.writerow(["schedule", "line", "what", "amount", "from"])
    for s, rows in (("GIFI 100", values["gifi_100"]), ("GIFI 125", values["gifi_125"])):
        for r in rows:
            out.writerow([s, r["code"], pack._cell(r["label"]), f"{pack._cents(r['amount'])}", ""])
    for r in values["schedule_1"]:
        out.writerow(["Schedule 1", r["line"], pack._cell(r["label"]), f"{pack._cents(r['amount'])}",
                      pack._cell(r["source"])])
    for r in values["schedule_8"] or []:
        for col in ("opening", "additions", "disposals", "cca", "recapture", "terminal", "closing"):
            out.writerow(["Schedule 8", f"Class {r['class']}", col, f"{pack._cents(r[col])}", ""])
    title = f"T2 figures {t2.get('year') or ''} · {name}"
    text = [f"# {title}", f"For the year ended {_long_day(t2.get('year_end'))}: the figures Nova worked out from "
                          f"the year's final trial balance, for keying into the firm's certified tax software. Nova "
                          f"files nothing with the CRA."]
    for head, rows in (("GIFI Schedule 100: balance sheet", values["gifi_100"]),
                       ("GIFI Schedule 125: income statement", values["gifi_125"])):
        text += [f"## {head}", _code([f"{r['code']:<7}{str(r['label'])[:52]:<53}{_amount(r['amount']):>18}"
                                      for r in rows])]
    text += ["## Schedule 1: net income for tax purposes",
             _code([f"{r['line']:<7}{str(r['label'])[:52]:<53}{_amount(r['amount']):>18}"
                    for r in values["schedule_1"]])]
    if values["schedule_8"]:
        text += ["## Schedule 8: capital cost allowance",
                 _code([f"{'Class':<7}{'Start':>13}{'Bought':>13}{'Sold':>13}{'CCA':>13}{'End':>13}"] +
                       [f"{r['class']:<7}{_amount(r['opening']):>13}{_amount(r['additions']):>13}"
                        f"{_amount(r['disposals']):>13}{_amount(r['cca']):>13}{_amount(r['closing']):>13}"
                        for r in values["schedule_8"]])]
    if values.get("flags"):
        text += ["## For the preparer", "\n".join(f"- {f}" for f in values["flags"].splitlines())]
    stem = f"T2-{t2.get('year')}-{re.sub(r'[^A-Za-z0-9]+', '-', name).strip('-')}"
    return {"export_csv": hub.add_file(actor, "T2Figures", buf.getvalue().encode("utf-8-sig"), f"{stem}.csv",
                                       "text/csv"),
            "export_pdf": hub.add_file(actor, "T2Figures", pdf.render(title, "\n\n".join(text),
                                                                      "For keying into the firm's certified tax "
                                                                      "software: not a filed return"),
                                       f"{stem}.pdf", "application/pdf")}


def act_t2_figures(engine, run, step, params, actor):
    """accounting.reports-t2-figures: a corporation's tax figures from the final trial balance they pin: the GIFI's Schedules
    100 and 125, Schedule 8 from the fixed-asset register and Schedule 1, with a CSV and a PDF of them for keying
    into the certified tax software. What is not worked out here (``flags``) is the preparer's."""
    hub, ref = engine.hub, run["record"]
    t2 = pack._read(hub, ref) or {}
    client = pack._ref(t2.get("client"))
    tb = pack._read(hub, t2.get("trial_balance")) or {}
    frm, through = pack._as_day(t2.get("year_from")), pack._as_day(t2.get("year_end"))
    year = t2.get("year") or through.year
    g = gifi(tb.get("rows") or [])
    opening = {str(r.get("class")): pack._dec(r.get("amount"), ZERO) for r in t2.get("opening_ucc") or []
               if r.get("class")}
    prior = next((p for p in pack._client_records(hub, client, "T2Figures")
                  if pack._as_day(p.get("year_end")) == frm - timedelta(days=1) and p.get("status") == "ready"), None)
    s8 = schedule_8(hub, client, frm, through, year, opening, prior)
    meals = pack._amt(pack.tax_rates(hub, year).get("federal"), "meals_share")
    s1 = schedule_1(g, meals if meals is not None else Decimal("0.5"), s8["cca"], s8["recapture"], s8["terminal"])
    problems = [*(["Its trial balance is not final."] if tb.get("status") != "final" else []),
                *([f"No GIFI code: {', '.join(g['missing'])}."] if g["missing"] else []),
                *(["Schedule 100 does not balance: total assets are not total liabilities and equity."]
                  if not g["balances"] else []), *s8["problems"]]
    flags = [*s8["flags"], "Other Schedule 1 items (charitable donations, penalties, reserves, life insurance and the "
                           "like) are entered in the tax software."]
    if meals is None:
        flags.append(f"No meals share on file for {year}: half of meals was taken as not deductible.")
    s100, s125 = _gifi_tables(g)
    values = {"gifi_100": s100, "gifi_125": s125, "schedule_1": s1, "schedule_8": s8["rows"] or None,
              "net_income": g["totals_125"][9999], "net_income_for_tax": s1[-1]["amount"], "cca_total": s8["cca"],
              "problems": "\n".join(problems) or None, "flags": "\n".join(flags)}
    values |= _t2_files(hub, actor, t2, values)
    lib.ledger._write(hub, actor, ref, run, t2, values)
    return {"ok": not problems, "summary": f"Net income {pack._money(values['net_income'])}, for tax "
                                           f"{pack._money(values['net_income_for_tax'])} (CCA "
                                           f"{pack._money(values['cca_total'])})"
                                           + (f"; {len(problems)} problem(s)" if problems else "") + "."}


# ------------------------------------------------------------------------------------------------------ GST/HST
GST_LINES = [("101", "Sales and other revenue"), ("103", "GST/HST collected or collectible"),
             ("105", "Total GST/HST and adjustments for the period"), ("106", "Input tax credits"),
             ("108", "Total ITCs and adjustments"), ("109", "Net tax")]


def _remittance(lines, by_ref) -> bool:
    """An entry that moves GST/HST to or from the bank alone (a remittance or a refund): no sale and no purchase."""
    groups = {(by_ref.get(pack._ref(ln.get("account"))) or {}).get("group") for ln in lines}
    return "sales-tax" in groups and groups <= {"sales-tax", "cash", "clearing"}


def sales_tax_lines(hub, client_ref, frm: date, through: date) -> dict:
    """A GST/HST return's lines for the period, from the posted entries dated in it (not an opening entry, nor a
    remittance): 101, revenue (credits less debits on revenue accounts); 103 and 105, what was credited to GST/HST;
    106 and 108, what was debited to it (the input tax credits); 109, the net tax (positive, owed). ``flags`` and
    ``problems`` say what to look at, and what stops it."""
    accounts = lib.ledger.accounts_of(hub, client_ref)
    by_ref = {_aref(a): a for a in accounts}
    revenue = collected = itc = ZERO
    flags, problems, waiting, from_tb = [], [], 0, False
    for e in pack._client_records(hub, client_ref, "JournalEntry"):
        day = pack._as_day(e.get("date"))
        if not day or not frm <= day <= through:
            continue
        if e.get("status") in lib.ledger.UNPOSTED:
            waiting += 1
            continue
        lines = e.get("lines") or []
        if e.get("status") != "posted" or e.get("kind") == "opening" or _remittance(lines, by_ref):
            continue
        from_tb = from_tb or str(e.get("their_ref") or "").startswith("tb-")
        for ln in lines:
            a = by_ref.get(pack._ref(ln.get("account"))) or {}
            dr, cr = pack._dec(ln.get("debit"), ZERO), pack._dec(ln.get("credit"), ZERO)
            if a.get("kind") == "revenue":
                revenue += cr - dr
            elif a.get("group") == "sales-tax":
                collected += cr
                itc += dr
    lines = {"101": revenue, "103": collected, "105": collected, "106": itc, "108": itc, "109": collected - itc}
    if from_tb:
        flags.append("Part of the period came in as a trial balance from the client's own software: its GST/HST is "
                     "the net movement, not each sale and purchase. Check it against their GST/HST report.")
    if revenue > 0 and not collected:
        flags.append("Revenue with no GST/HST collected: is the client a small supplier, or are its sales zero-rated "
                     "or exempt?")
    if lib.ledger.kept_in(hub, client_ref) == "here" and not lib.ledger._closed(hub, client_ref, through.isoformat()):
        problems.append(f"The books are not closed through {through.isoformat()}: close the period's last month "
                        f"first.")
    if waiting:
        problems.append(f"{_plural(waiting, 'entry', 'entries')} dated in the period "
                        f"{'is' if waiting == 1 else 'are'} not posted yet.")
    return {"lines": [{"line": ln, "label": w, "amount": pack._cents(lines[ln])} for ln, w in GST_LINES],
            "net_tax": pack._cents(lines["109"]), "flags": flags, "problems": problems}


def act_gst_figures(engine, run, step, params, actor):
    """accounting.reports-gst-figures: a GST/HST return's lines for its period (:func:`sales_tax_lines`), for a manager to
    review and the return to be filed in the CRA's or the firm's software."""
    hub, ref = engine.hub, run["record"]
    rec = pack._read(hub, ref) or {}
    got = sales_tax_lines(hub, pack._ref(rec.get("client")), pack._as_day(rec.get("period_from")),
                          pack._as_day(rec.get("through")))
    lib.ledger._write(hub, actor, ref, run, rec, {"lines": got["lines"], "net_tax": got["net_tax"],
                                                  "flags": "\n".join(got["flags"]) or None,
                                                  "problems": "\n".join(got["problems"]) or None})
    owed = got["net_tax"]
    return {"ok": not got["problems"],
            "summary": (f"Net tax {pack._money(owed)} {'owed' if owed >= 0 else 'to be refunded'}")
            + (f"; {len(got['problems'])} problem(s)" if got["problems"] else "") + "."}


# ------------------------------------------------------------------------------------------ management reports
def _budget_of(hub, client_ref, year_end: date) -> dict:
    for b in pack._client_records(hub, client_ref, "Budget"):
        if str(b.get("year_end"))[:10] == year_end.isoformat():
            return {pack._ref(r.get("account")): pack._dec(r.get("annual"), ZERO) for r in b.get("lines") or []}
    return {}


def month_figures(hub, client_ref, frm: date, through: date) -> dict:
    """A month's management report, from the posted entries: each revenue and expense account this month, last
    month, the same month last year, the year to date and its budget to date (the year's budget by the months gone);
    the month's revenue, expenses and net income, the year's to date, and cash at the month's end. ``flags``: an
    account well up or down on last month (by the ledger's SWING, and SWING_SHARE of last month), or off its budget
    to date (by BUDGET_SHARE of it, and SWING). ``for_commentary``: the same, in words with no figure, for an agent."""
    accounts = lib.ledger.accounts_of(hub, client_ref)
    entries = pack._client_records(hub, client_ref, "JournalEntry")
    year_from, year_end = fiscal_year(hub, client_ref, through)
    last_through = frm - timedelta(days=1)
    last_frm = last_through.replace(day=1)
    ly_frm = date(frm.year - 1, frm.month, 1)
    ly_through = lib.ledger._month_end(ly_frm)
    mv = lib.ledger.movements
    this, last, ly = mv(entries, frm, through), mv(entries, last_frm, last_through), mv(entries, ly_frm, ly_through)
    ytd, balances = mv(entries, year_from, through), mv(entries, None, through)
    budget = _budget_of(hub, client_ref, year_end)
    gone = _months(year_from, through)
    rows, flags, words = [], [], []
    for a in sorted(accounts, key=_num):
        if a.get("kind") not in INCOME_KINDS:
            continue
        ref, sign = _aref(a), _signed(a.get("kind"))
        vals = {k: pack._cents(sign * d.get(ref, ZERO)) for k, d in (("this_month", this), ("last_month", last),
                                                                     ("last_year", ly), ("ytd", ytd))}
        b = budget.get(ref)
        vals["budget_ytd"] = pack._cents(b * gone / 12) if b is not None else None
        if not any(vals.values()):
            continue
        rows.append({"account": ref, "name": a.get("name"), "kind": a.get("kind"), **vals})
        name, plain = a.get("name") or a.get("number"), _no_digits(a.get("name")) or "An account"
        change, before = vals["this_month"] - vals["last_month"], vals["last_month"]
        if abs(change) >= lib.ledger.SWING and (not before or abs(change) >= lib.ledger.SWING_SHARE * abs(before)):
            flags.append(f"{name}: {pack._money(vals['this_month'])} this month, {'up' if change > 0 else 'down'} "
                         f"{pack._money(abs(change))} on last month")
            words.append(f"{plain} was {'higher' if change > 0 else 'lower'} than last month")
        if vals["budget_ytd"] is not None:
            off = vals["ytd"] - vals["budget_ytd"]
            if abs(off) >= lib.ledger.SWING and abs(off) >= BUDGET_SHARE * abs(vals["budget_ytd"]):
                flags.append(f"{name}: {pack._money(vals['ytd'])} for the year so far, {'over' if off > 0 else 'under'}"
                             f" its budget to date by {pack._money(abs(off))}")
                words.append(f"{plain} is {'over' if off > 0 else 'under'} its budget for the year so far")

    def total(kind, key):
        return pack._cents(sum((r[key] or ZERO for r in rows if r["kind"] == kind), ZERO))

    rev, exp = total("revenue", "this_month"), total("expense", "this_month")
    ni, ni_last = rev - exp, total("revenue", "last_month") - total("expense", "last_month")
    ytd_ni = total("revenue", "ytd") - total("expense", "ytd")
    cash = pack._cents(sum((v for r, v in balances.items()
                            if next((a for a in accounts if _aref(a) == r), {}).get("group") == "cash"), ZERO))
    words.insert(0, f"The month made {'a profit' if ni > 0 else 'a loss' if ni < 0 else 'neither a profit nor a loss'}"
                    + (f", {'more' if ni > ni_last else 'less'} than last month" if ni != ni_last and ni_last else ""))
    if not budget:
        words.append("There is no budget for the year")
    return {"lines": rows, "revenue": rev, "expenses": exp, "net_income": ni, "ytd_net_income": ytd_ni, "cash": cash,
            "flags": flags, "for_commentary": words}


def act_mr_figures(engine, run, step, params, actor):
    """accounting.reports-mr-figures: the month's management report worked out (:func:`month_figures`); what the agent words
    the commentary from (``for_commentary``) has no figure in it."""
    hub, ref = engine.hub, run["record"]
    mr = pack._read(hub, ref) or {}
    got = month_figures(hub, pack._ref(mr.get("client")), pack._as_day(mr.get("period_from")),
                        pack._as_day(mr.get("through")))
    lib.ledger._write(hub, actor, ref, run, mr, {
        "lines": got["lines"] or None, "revenue": got["revenue"], "expenses": got["expenses"],
        "net_income": got["net_income"], "ytd_net_income": got["ytd_net_income"], "cash": got["cash"],
        "flags": "\n".join(got["flags"]) or None, "report_pdf": None})
    return {"for_commentary": got["for_commentary"], "flags": len(got["flags"]),
            "summary": f"Net income {pack._money(got['net_income'])} for the month; "
                       f"{_plural(len(got['flags']), 'thing', 'things')} to comment on."}


def _mr_pdf(hub, actor, mr, commentary) -> dict:
    from nova import pdf
    name = _client_name(hub, mr.get("client"))
    month = lib.ledger._month_words(pack._as_day(mr.get("through")))
    title = f"{name} · {month}"
    cols = f"{'':<34}{'Month':>13}{'Last month':>13}{'Last year':>13}{'Year to date':>14}{'Budget':>13}"
    rows = [cols]
    for kind, head in (("revenue", "REVENUE"), ("expense", "EXPENSES")):
        mine = [r for r in mr.get("lines") or [] if r.get("kind") == kind]
        if mine:
            rows += ["", head]
        for r in mine:
            rows.append(f"  {str(r.get('name') or '')[:32]:<32}{_amount(r.get('this_month')):>13}"
                        f"{_amount(r.get('last_month')):>13}{_amount(r.get('last_year')):>13}"
                        f"{_amount(r.get('ytd')):>14}{_amount(r.get('budget_ytd')):>13}")
    text = [f"# {name}", f"Management report for {month}",
            "## Summary", _code([f"{'Revenue':<34}{_amount(mr.get('revenue')):>16}",
                                  f"{'Expenses':<34}{_amount(mr.get('expenses')):>16}",
                                  f"{'Net income for the month':<34}{_amount(mr.get('net_income')):>16}",
                                  f"{'Net income, year to date':<34}{_amount(mr.get('ytd_net_income')):>16}",
                                  f"{'Cash at the month end':<34}{_amount(mr.get('cash')):>16}"]),
            "## Commentary", commentary or "—", "## Revenue and expenses", _code(rows)]
    stem = f"MR-{str(mr.get('through'))[:7]}-{re.sub(r'[^A-Za-z0-9]+', '-', name).strip('-')}"
    return hub.add_file(actor, "ManagementReport", pdf.render(title, "\n\n".join(text),
                                                              "Management report: from the client's books, "
                                                              "not audited or reviewed"),
                        f"{stem}.pdf", "application/pdf")


def act_mr_commentary(engine, run, step, params, actor):
    """accounting.reports-mr-commentary: the commentary as drafted (``commentary``; ``by``, who drafted it) on the report, and
    the report as a PDF to review and send."""
    hub, ref = engine.hub, run["record"]
    mr = pack._read(hub, ref) or {}
    text = str(params.get("commentary") or "").strip()
    values = {"commentary": text or None, "report_pdf": _mr_pdf(hub, actor, mr, text)}
    by = str(params.get("by") or "")
    if by and hub.db.members.get(by):
        values["commentary_by"] = by
    lib.ledger._write(hub, actor, ref, run, mr, values)
    return {"summary": "Commentary written and the report made ready to review."}


def act_mr_send(engine, run, step, params, actor):
    """accounting.reports-mr-send: the reviewed report goes to the client on the portal (the report itself is sent: final, it
    is not written again)."""
    hub, ref = engine.hub, run["record"]
    mr = pack._read(hub, ref) or {}
    month = lib.ledger._month_words(pack._as_day(mr.get("through")))
    pdf = mr.get("report_pdf")
    got = pack._communication(engine, run, actor, pack._ref(mr.get("client")), step=step, channel="portal",
                              about=ref, subject=f"Your management report for {month}",
                              body=f"Your management report for {month} is attached: the month's revenue and "
                                   f"expenses against last month, last year and your budget, with our commentary.",
                              files=[pdf] if pdf else None)
    return {**got, "summary": f"{month}'s report sent to the client on the portal."}


def _engagement(hub, client_ref) -> dict:
    engs = [e for e in pack._client_records(hub, client_ref, "Engagement")
            if e.get("service") == "bookkeeping" and e.get("status") in ("signed", "active")]
    engs.sort(key=lambda e: (e.get("year") or 0, str((e.get("meta") or {}).get("lastUpdated") or "")))
    return engs[-1] if engs else {}


def act_month_closed(engine, run, step, params, actor):
    """accounting.reports-month-closed: a month closed: its management report, when the bookkeeping engagement says the client
    has them; and for a client the firm does GST/HST for, the return of the filing period it ends (the engagement's
    ``filing_frequency``: quarterly unless it says monthly or annual; quarters of the fiscal year). Neither made
    twice."""
    hub, ref = engine.hub, run["record"]
    close = pack._read(hub, ref) or {}
    client = pack._ref(close.get("client"))
    frm, through = lib.ledger._close_days(close)
    eng = _engagement(hub, client)
    made = []
    if eng.get("management_reports") and not any(
            str(m.get("through"))[:10] == through.isoformat()
            for m in pack._client_records(hub, client, "ManagementReport")):
        mr = hub.create_record(actor, "ManagementReport", {"client": client, "period_from": frm.isoformat(),
                                                           "through": through.isoformat(), "status": "figures"},
                               run_id=run["id"])
        made.append(f"ManagementReport/{mr['id']}")
    if "gst-hst" in _client_services(hub, client):
        freq = eng.get("filing_frequency") or "quarterly"
        start, end = fiscal_year(hub, client, through)
        index = _months(start, through) - 1
        quarter_from = date(through.year - (through.month <= 2), (through.month - 3) % 12 + 1, 1)
        period_from = {"monthly": frm, "annual": start}.get(freq, quarter_from)
        due = freq == "monthly" or (freq == "annual" and through == end) or (freq == "quarterly" and index % 3 == 2)
        if due and not any(str(g.get("through"))[:10] == through.isoformat()
                           for g in pack._client_records(hub, client, "SalesTaxReturn")):
            gst = hub.create_record(actor, "SalesTaxReturn", {
                "client": client, "period_from": period_from.isoformat(), "through": through.isoformat(),
                "frequency": freq, "status": "figuring"}, run_id=run["id"])
            made.append(f"SalesTaxReturn/{gst['id']}")
    return {"made": made, "summary": (", ".join(hub.key_of(m) or m for m in made) + " started."
                                      if made else "No report or return falls due with this month.")}


# ----------------------------------------------------------------------------------------- the agents' words
NOTE_LIMIT, COMMENTARY_LIMIT = 600, 1200
DIGIT = re.compile(r"\d")


def _words_problems(values, limits: dict) -> list[str]:
    out = []
    for k, limit in limits.items():
        v = str(values.get(k) or "")
        if DIGIT.search(v):
            out.append(f"{k} has a digit in it: write no amount, date, percentage or number (code puts every figure "
                       f"in)")
        if len(v) > limit:
            out.append(f"{k} is {len(v)} characters: keep it to {limit}")
    return out


LEGAL_ENDINGS = re.compile(r"[\s,]+(ltd|limited|inc|incorporated|corp|corporation|co|company|ltée|limitée)\.?$",
                           re.IGNORECASE)


def guard_statement_notes(values, ctxview, hub=None):
    """The words drafted for the statements' notes (the nature of operations, the revenue policy) carry no figure,
    are short, quote no SIN or business number, and do not name the client (the statements' heading does: a note says
    "the company" or "the business")."""
    got = (((ctxview or {}).get("context") or {}).get("figure") or {}).get("for_notes") or {}
    name = LEGAL_ENDINGS.sub("", str(got.get("client") or "").strip()).strip().lower()
    named = [f"{k} names the client: say \"the company\" (or \"the business\") instead"
             for k in ("nature", "revenue") if len(name) >= 3 and name in str(values.get(k) or "").lower()]
    return (_words_problems(values, {"nature": NOTE_LIMIT, "revenue": NOTE_LIMIT}) + named
            + pack.guard_no_identifiers({k: values.get(k) for k in ("nature", "revenue")}, ctxview))


def guard_management_commentary(values, ctxview, hub=None):
    """A month's commentary carries no figure (the report's figures are code's, beside it), is short, and quotes no
    SIN or business number."""
    return (_words_problems(values, {"commentary": COMMENTARY_LIMIT})
            + pack.guard_no_identifiers({"commentary": values.get("commentary")}, ctxview))


def standin_statement_notes(ctx):
    """Stands in for the bookkeeping agent: the notes' standard words, for a corporation or a sole proprietor."""
    got = (ctx["context"].get("figure") or {}).get("for_notes")
    if not got:
        return {"answer": {}, "escalate": True, "reason": "the statements' figures were not worked out"}
    nature = ("The company is a Canadian-controlled private corporation. It carries on business in Canada."
              if got.get("corporation") else
              "The business is carried on by its owner as a sole proprietorship. It carries on business in Canada.")
    revenue = ("Revenue is recognized when goods are delivered or services are performed, the amount is fixed or "
               "determinable, and collection is reasonably assured.")
    return {"nature": nature, "revenue": revenue, "summary": "The notes' standard words drafted."}


def standin_management_commentary(ctx):
    """Stands in for the bookkeeping agent: the month's observations, each a sentence."""
    got = ctx["context"].get("figure") or {}
    seen = got.get("for_commentary")
    if seen is None:
        return {"answer": {}, "escalate": True, "reason": "the month's figures were not worked out"}
    text = " ".join(f"{s.rstrip('.')}." for s in seen) or "The month was in line with last month and the budget."
    return {"commentary": text[:COMMENTARY_LIMIT], "summary": "The month's commentary drafted."}


# ------------------------------------------------------------------------------------------------ summaries
def summary_trial_balance(rec):
    bits = [f"to {str(rec.get('as_of'))[:10]}" if rec.get("as_of") else "",
            f"net income {pack._money(rec['net_income'])}" if rec.get("net_income") is not None else "",
            "problems to clear" if rec.get("problems") else ""]
    return " · ".join(b for b in bits if b) or None


def summary_fixed_asset(rec):
    bits = [rec.get("name") or "", pack._money(rec["cost"]) if rec.get("cost") is not None else "",
            f"class {rec['cca_class']}" if rec.get("cca_class") else "",
            f"sold {str(rec['disposed_on'])[:10]}" if rec.get("disposed_on") else ""]
    return " · ".join(b for b in bits if b) or None


def summary_statements(rec):
    bits = [f"year ended {str(rec.get('year_end'))[:10]}" if rec.get("year_end") else "",
            f"net income {pack._money(rec['net_income'])}" if rec.get("net_income") is not None else "",
            f"approved {str(rec['client_signed_on'])[:10]}" if rec.get("client_signed_on") else ""]
    return " · ".join(b for b in bits if b) or None


def summary_management_report(rec):
    bits = [lib.ledger._month_words(pack._as_day(rec["through"])) if pack._as_day(rec.get("through")) else "",
            f"net income {pack._money(rec['net_income'])}" if rec.get("net_income") is not None else ""]
    return " · ".join(b for b in bits if b) or None


def summary_budget(rec):
    lines = rec.get("lines") or []
    bits = [f"year ending {str(rec.get('year_end'))[:10]}" if rec.get("year_end") else "",
            _plural(len(lines), "line", "lines") if lines else ""]
    return " · ".join(b for b in bits if b) or None


def summary_t2_figures(rec):
    bits = [str(rec.get("year") or ""),
            f"for tax {pack._money(rec['net_income_for_tax'])}" if rec.get("net_income_for_tax") is not None else ""]
    return " · ".join(b for b in bits if b) or None


def summary_sales_tax(rec):
    bits = [f"{str(rec.get('period_from'))[:10]} to {str(rec.get('through'))[:10]}" if rec.get("through") else "",
            f"net tax {pack._money(rec['net_tax'])}" if rec.get("net_tax") is not None else "",
            f"filed {str(rec['filed_on'])[:10]}" if rec.get("filed_on") else ""]
    return " · ".join(b for b in bits if b) or None


ACTIONS = {"accounting.reports-year-adjust": act_year_adjust, "accounting.reports-year-take": act_year_take,
           "accounting.reports-year-final": act_year_final, "accounting.reports-fs-figures": act_fs_figures,
           "accounting.reports-fs-notes": act_fs_notes, "accounting.reports-fs-send": act_fs_send, "accounting.reports-mr-figures": act_mr_figures,
           "accounting.reports-mr-commentary": act_mr_commentary, "accounting.reports-mr-send": act_mr_send,
           "accounting.reports-t2-figures": act_t2_figures, "accounting.reports-gst-figures": act_gst_figures,
           "accounting.reports-month-closed": act_month_closed}
GUARDS = {"accounting-statement-notes": guard_statement_notes, "accounting-management-commentary": guard_management_commentary}
STANDINS = {"accounting-statement-notes": standin_statement_notes, "accounting-management-commentary": standin_management_commentary}
SUMMARIES = {"TrialBalance": summary_trial_balance, "FixedAsset": summary_fixed_asset,
             "FinancialStatements": summary_statements, "ManagementReport": summary_management_report,
             "Budget": summary_budget, "T2Figures": summary_t2_figures, "SalesTaxReturn": summary_sales_tax}
