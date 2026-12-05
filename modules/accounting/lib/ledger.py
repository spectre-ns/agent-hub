"""THE BOOKS (accounting 1.17): a client's books kept in the hub, in code.

A client's chart of accounts is copied from one of the firm's standard charts (StandardChart records, seeded from
STANDARD_CHARTS) when their bookkeeping engagement opens. Each statement of theirs, once its lines are placed, is
drafted as entries in their books: one for each calendar month it covers, the bank account or card against each
line's account (the account standing for the line's category), a line no one placed on suspense. A bank account or
card is added to the chart the first time one of its statements comes, by its last four digits, with its opening
balance (an opening entry, approved by a manager). The month's entries from statements are posted at its close
(month-end), and each bank account and card is reconciled to its statement here: what is in the books and not on the
statement yet, and what is on the statement and not in the books yet. Entries a person makes, or an agent proposes,
are checked here (journal-entry).

What the T1 needs of the books (a sole proprietor's or a landlord's) is read from the posted entries
(:func:`placed_from_ledger`): each category's total, from the accounts standing for it.

Run as a module of the pack's code (the hub hashes it with pack.py): it sees ``pack`` (pack.py's module, for its
helpers, reached when a function runs) and ``lib``.
"""
import re
from datetime import date, timedelta
from decimal import Decimal

ZERO = Decimal(0)
OPENING = "3900"  # the account an opening balance is put against
FIRST_BANK, FIRST_CARD = 1010, 2110  # where a bank account's and a card's numbers start (each the next one free)
UNPOSTED = ("draft", "approval", "returned")
MATCH_DAYS = (-3, 60)  # a statement line is an entry's made by hand when dated from 3 days before it to 60 after
SWING, SWING_SHARE = Decimal(500), Decimal("0.5")  # an account well up or down on last month: by both


def _row(number, name, kind, group, gifi=None, category=None):
    return {"number": number, "name": name, "kind": kind, "group": group, "gifi": gifi, "category": category}


_ASSETS = [
    _row("1060", "Accounts receivable", "asset", "receivables", 1060),
    _row("1120", "Inventory", "asset", "inventory", 1120),
    _row("1300", "Prepaid expenses", "asset", "prepaid", 1484),
    _row("1480", "Transfers between accounts", "asset", "clearing", 1480, "transfer"),
    _row("1740", "Equipment", "asset", "capital-assets", 1740, "capital-8"),
    _row("1741", "Accumulated amortization, equipment", "asset", "capital-assets", 1741),
    _row("1742", "Vehicles", "asset", "capital-assets", 1742, "capital-10"),
    _row("1743", "Accumulated amortization, vehicles", "asset", "capital-assets", 1743),
    _row("1745", "Passenger vehicle", "asset", "capital-assets", 1742, "capital-10.1"),
    _row("1774", "Computer equipment and software", "asset", "capital-assets", 1774, "capital-50"),
    _row("1775", "Accumulated amortization, computers", "asset", "capital-assets", 1775),
    _row("1780", "Small tools", "asset", "capital-assets", 1740, "capital-12"),
]
_EXPENSES = [
    _row("5000", "Purchases and supplies", "expense", "cost-of-sales", 8320, "supplies"),
    _row("5100", "Advertising and promotion", "expense", "operating", 8520, "advertising"),
    _row("5110", "Meals and entertainment", "expense", "operating", 8523, "meals"),
    _row("5120", "Bad debts", "expense", "operating", 8590, "bad-debts"),
    _row("5130", "Insurance", "expense", "operating", 8690, "insurance"),
    _row("5140", "Interest", "expense", "operating", 8710, "interest"),
    _row("5150", "Bank charges", "expense", "operating", 8715, "bank-charges"),
    _row("5160", "Business taxes, licences and memberships", "expense", "operating", 8760, "business-taxes"),
    _row("5170", "Office expenses", "expense", "operating", 8810, "office"),
    _row("5180", "Professional fees", "expense", "operating", 8860, "professional"),
    _row("5190", "Management and administration fees", "expense", "operating", 8871, "management"),
    _row("5200", "Rent", "expense", "operating", 8910, "rent"),
    _row("5210", "Repairs and maintenance", "expense", "operating", 8960, "repairs"),
    _row("5220", "Salaries and wages", "expense", "operating", 9060, "salaries"),
    _row("5230", "Travel", "expense", "operating", 9200, "travel"),
    _row("5240", "Telephone and utilities", "expense", "operating", 9220, "utilities"),
    _row("5250", "Fuel (not for vehicles)", "expense", "operating", 9224, "fuel"),
    _row("5260", "Delivery and freight", "expense", "operating", 9275, "delivery"),
    _row("5270", "Motor vehicle expenses", "expense", "operating", 9281, "vehicle"),
    _row("5280", "Other expenses", "expense", "operating", 9270, "other"),
]


def _no_gifi(rows):
    return [{**r, "gifi": None} for r in rows]


STANDARD_CHARTS = [
    {"form": "ccpc", "name": "A corporation (CCPC)", "accounts": [
        *_ASSETS,
        _row("2100", "Accounts payable and accrued liabilities", "liability", "payables", 2620),
        _row("2200", "GST/HST", "liability", "sales-tax", 2680, "gst-hst"),
        _row("2300", "Due to shareholder", "liability", "shareholder-loan", 2780, "personal"),
        _row("2400", "Loans", "liability", "loans", 2700),
        _row("2900", "Suspense (to be placed)", "liability", "suspense", 2960, "ask"),
        _row("3000", "Common shares", "equity", "share-capital", 3500),
        _row("3100", "Retained earnings", "equity", "retained-earnings", 3600),
        _row(OPENING, "Opening balance equity", "equity", "retained-earnings", 3600),
        _row("4000", "Sales", "revenue", "revenue", 8000, "sales"),
        _row("4100", "Other revenue", "revenue", "other-revenue", 8230, "other-income"),
        *_EXPENSES,
        _row("5900", "Amortization", "expense", "amortization", 8670),
        _row("5950", "Income taxes", "expense", "income-tax", 9990),
    ], "note": "Each account with its GIFI code, for the corporation's T2 (Schedules 100 and 125)."},
    {"form": "sole-proprietor", "name": "A sole proprietor (T2125)", "accounts": [
        *_no_gifi(_ASSETS),
        _row("2100", "Accounts payable and accrued liabilities", "liability", "payables"),
        _row("2200", "GST/HST", "liability", "sales-tax", None, "gst-hst"),
        _row("2400", "Loans", "liability", "loans"),
        _row("2900", "Suspense (to be placed)", "liability", "suspense", None, "ask"),
        _row("3000", "Owner's capital", "equity", "owner-capital"),
        _row("3100", "Owner's drawings", "equity", "drawings", None, "personal"),
        _row(OPENING, "Opening balance equity", "equity", "owner-capital"),
        _row("4000", "Sales", "revenue", "revenue", None, "sales"),
        _row("4100", "Other revenue", "revenue", "other-revenue", None, "other-income"),
        *_no_gifi(_EXPENSES),
        _row("5300", "Business use of home: heat", "expense", "home-office", None, "home-heat"),
        _row("5310", "Business use of home: utilities", "expense", "home-office", None, "home-utilities"),
        _row("5320", "Business use of home: insurance", "expense", "home-office", None, "home-insurance"),
        _row("5330", "Business use of home: maintenance", "expense", "home-office", None, "home-maintenance"),
        _row("5340", "Business use of home: mortgage interest", "expense", "home-office", None,
             "home-mortgage-interest"),
        _row("5350", "Business use of home: property taxes", "expense", "home-office", None, "home-property-tax"),
    ], "note": "The lines of the statement of business activities (T2125), with the business use of the home."},
    {"form": "landlord", "name": "A landlord (T776)", "accounts": [
        _row("1480", "Transfers between accounts", "asset", "clearing", None, "transfer"),
        _row("1610", "Rental building", "asset", "capital-assets", None, "rental-capital-1"),
        _row("1611", "Accumulated amortization, building", "asset", "capital-assets"),
        _row("1750", "Rental appliances and furniture", "asset", "capital-assets", None, "rental-capital-8"),
        _row("2200", "GST/HST", "liability", "sales-tax", None, "gst-hst"),
        _row("2900", "Suspense (to be placed)", "liability", "suspense", None, "ask"),
        _row("3000", "Owner's capital", "equity", "owner-capital"),
        _row("3100", "Owner's drawings", "equity", "drawings", None, "personal"),
        _row(OPENING, "Opening balance equity", "equity", "owner-capital"),
        _row("4500", "Rent received", "revenue", "revenue", None, "rent-received"),
        _row("6000", "Rental: advertising", "expense", "operating", None, "rental-advertising"),
        _row("6010", "Rental: insurance", "expense", "operating", None, "rental-insurance"),
        _row("6020", "Rental: mortgage interest", "expense", "operating", None, "rental-interest"),
        _row("6030", "Rental: office", "expense", "operating", None, "rental-office"),
        _row("6040", "Rental: legal and accounting", "expense", "operating", None, "rental-professional"),
        _row("6050", "Rental: management", "expense", "operating", None, "rental-management"),
        _row("6060", "Rental: repairs and maintenance", "expense", "operating", None, "rental-repairs"),
        _row("6070", "Rental: property taxes", "expense", "operating", None, "rental-property-tax"),
        _row("6080", "Rental: utilities", "expense", "operating", None, "rental-utilities"),
        _row("6090", "Rental: salaries and wages", "expense", "operating", None, "rental-salaries"),
        _row("6100", "Rental: other expenses", "expense", "operating", None, "rental-other"),
    ], "note": "The lines of the statement of real estate rentals (T776)."},
]


def _plain_row(r: dict) -> dict:
    return {k: v for k, v in r.items() if v is not None}


def seed_charts(hub, actor) -> list[str]:
    """The STANDARD_CHARTS not on file yet (by what each is for), made as StandardChart records by ``actor``: the
    references made. A chart the firm already has is left as the firm has it."""
    have = {c.get("form") for c in hub.records.search("StandardChart", limit=None)}
    made = []
    for chart in STANDARD_CHARTS:
        if chart["form"] not in have:
            data = {**chart, "accounts": [_plain_row(r) for r in chart["accounts"]]}
            made.append(f"StandardChart/{hub.create_record(actor, 'StandardChart', data)['id']}")
    return made


def _today(engine) -> date:
    """The practice's today: the tick's own while a tick runs (month-open fires on the first, for the month before
    it), else the clock's."""
    return engine.instant().astimezone(engine.zone()).date()


# ---------------------------------------------------------------------------------------------------- the chart
def accounts_of(hub, client_ref) -> list[dict]:
    return pack._client_records(hub, client_ref, "Account")


def kept_in(hub, client_ref) -> str:
    """Where the client's books are kept, as their latest bookkeeping engagement says (``books_kept``): ``here``
    unless it names the client's own software (their files come in then: BooksImport)."""
    engs = [e for e in pack._client_records(hub, client_ref, "Engagement")
            if e.get("service") == "bookkeeping" and e.get("status") not in ("declined", "not-accepted")]
    engs.sort(key=lambda e: (e.get("year") or 0, str((e.get("meta") or {}).get("lastUpdated") or "")))
    return (engs[-1].get("books_kept") if engs else None) or "here"


def keeps_books(hub, client_ref, accounts=None) -> bool:
    """Whether the firm keeps the client's books here: their chart of accounts is here, and their bookkeeping
    engagement does not say the books are kept in their own software (whose files are imported, for reports)."""
    if not client_ref:
        return False
    have = accounts if accounts is not None else accounts_of(hub, client_ref)
    return bool(have) and kept_in(hub, client_ref) == "here"


def forms_of(hub, client_ref, year=None) -> list[str]:
    """The standard charts a client's own is copied from: a corporation's; a sole proprietor's for one who is
    self-employed (or keeps books with neither schedule); a landlord's for one with a rental (both, for both)."""
    client = pack._read(hub, client_ref) or {}
    if pack._kind(client, hub.is_a) == "Business":
        return ["sole-proprietor"] if client.get("business_type") == "sole-proprietor" else ["ccpc"]
    schedules, _ = pack._schedules(hub, client_ref, year)
    forms = [f for s, f in (("business", "sole-proprietor"), ("rental", "landlord")) if s in schedules]
    return forms or ["sole-proprietor"]


def copy_chart(hub, actor, client_ref, run, forms=None) -> list[str]:
    """The client's chart of accounts, copied from the firm's standard charts for them (:func:`forms_of`): each
    account not in their chart yet, by its number, made theirs (for a second chart, nor one whose category they have
    an account for). A chart the firm has not on file is copied as the pack ships it. The references made."""
    forms = forms or forms_of(hub, client_ref)
    on_file = {c.get("form"): c for c in hub.records.search("StandardChart", limit=None)}
    shipped = {c["form"]: c for c in STANDARD_CHARTS}
    have = accounts_of(hub, client_ref)
    numbers = {str(a.get("number")) for a in have}
    categories = {a.get("category") for a in have if a.get("category")}
    made = []
    for form in forms:
        chart = on_file.get(form) or shipped.get(form) or {}
        for row in chart.get("accounts") or []:
            num, cat = str(row.get("number") or ""), row.get("category")
            if not num or num in numbers or (cat and cat in categories):
                continue
            data = {"client": client_ref, "status": "active",
                    **_plain_row({k: row.get(k) for k in ("number", "name", "kind", "group", "gifi", "category")})}
            made.append(f"Account/{hub.create_record(actor, 'Account', data, run_id=run['id'])['id']}")
            numbers.add(num)
            if cat:
                categories.add(cat)
    return made


def start_bookkeeping(engine, run, eng, actor):
    """A signed bookkeeping engagement copies the client's chart of accounts (their months are then closed one by
    one: month-open), unless the books are kept in the client's own software: their chart comes in from it then
    (BooksImport). It opens no one piece of work."""
    if (eng.get("books_kept") or "here") == "here":
        copy_chart(engine.hub, actor, pack._ref(eng.get("client")), run)
    return None


def _num(a) -> tuple:
    n = str(a.get("number") or "")
    return (int(n), n) if n.isdigit() else (10 ** 9, n)


def by_category(accounts) -> dict:
    """Each category's account: the lowest-numbered one in use that stands for it."""
    out = {}
    for a in sorted(accounts, key=_num):
        if a.get("status") == "active" and a.get("category") and a["category"] not in out:
            out[a["category"]] = a
    return out


def _aref(a) -> str:
    return f"Account/{a['id']}"


def _of(ref) -> str:
    """A reference's id (``Account/x`` is x)."""
    return pack._ref(ref).split("/", 1)[-1]


def bank_accounts(accounts) -> list[dict]:
    return sorted((a for a in accounts if a.get("bank") and a.get("status") == "active"), key=_num)


def _statement_kind(st) -> str:
    return "card" if st.get("account_kind") == "card" else "bank"


def account_for_statement(accounts, st) -> dict | None:
    """The bank account or card a statement is of: the one of its kind with its last four digits; for a statement
    with no number read, the only one of its kind at its bank."""
    kind, last4 = _statement_kind(st), pack._last4(st.get("account"))
    mine = [a for a in sorted(accounts, key=lambda a: (a.get("status") != "active", _num(a))) if a.get("bank") == kind]
    if last4:
        return next((a for a in mine if a.get("last4") == last4), None)
    there = [a for a in mine if str(a.get("institution") or "").lower() == str(st.get("institution") or "").lower()]
    return there[0] if len(there) == 1 else None


def _opening_account(accounts):
    return next((a for a in accounts if str(a.get("number")) == OPENING),
                next((a for a in sorted(accounts, key=_num) if a.get("kind") == "equity"), None))


def ensure_bank_account(hub, actor, run, client_ref, st, accounts) -> dict:
    """The statement's bank account or card in the client's chart (:func:`account_for_statement`), added when it is
    not: the next number free (bank accounts from 1010, cards from 2110), with its opening balance put against
    opening balance equity in an opening entry, dated the statement's first day, which a manager approves
    (journal-entry). A statement with no account number read is the account ending 0000."""
    got = account_for_statement(accounts, st)
    if got:
        return got
    kind, last4 = _statement_kind(st), pack._last4(st.get("account")) or "0000"
    used = {str(a.get("number")) for a in accounts}
    n = FIRST_BANK if kind == "bank" else FIRST_CARD
    while str(n) in used:
        n += 1
    bank = str(st.get("institution") or "").strip()
    name = f"{bank + ' ' if bank else ''}{'account' if kind == 'bank' else 'card'} ending {last4}"
    data = {"client": client_ref, "number": str(n), "name": name, "status": "active", "bank": kind, "last4": last4,
            "kind": "asset" if kind == "bank" else "liability", "group": "cash" if kind == "bank" else "credit-cards",
            **({"institution": bank} if bank else {})}
    if any(a.get("gifi") for a in accounts):
        data["gifi"] = 1000 if kind == "bank" else 2707
    acct = hub.create_record(actor, "Account", data, run_id=run["id"])
    accounts.append(acct)
    opening = pack._dec(st.get("opening_balance"))
    equity = _opening_account(accounts)
    day = str(st.get("period_from") or "")[:10]
    if opening and equity and day and not _closed(hub, client_ref, day):
        side = "debit" if (opening > 0) == (kind == "bank") else "credit"
        other = "credit" if side == "debit" else "debit"
        amt = pack._cents(abs(opening))
        hub.create_record(actor, "JournalEntry", {
            "client": client_ref, "date": day, "kind": "opening", "source": "code", "status": "draft",
            "description": f"Opening balance of {name}",
            "lines": [{"account": _aref(acct), side: amt, "memo": "Its balance on its first statement"},
                      {"account": _aref(equity), other: amt, "memo": f"Opening balance of {name}"}]},
            run_id=run["id"])
    return acct


def _closed(hub, client_ref, day: str) -> bool:
    last = hub.closed_through(hub.record_type("JournalEntry"), {"client": client_ref})
    return bool(last) and str(day)[:10] <= last


# ------------------------------------------------------------------------------------------ entries from statements
def _month_end(d: date) -> date:
    nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return nxt - timedelta(days=1)


def _month_words(d: date) -> str:
    return d.strftime("%B %Y")


def _own_entries(entries, st_ref) -> list[dict]:
    """A statement's own entries: drafted from it (not one reversing them)."""
    return [e for e in entries if pack._ref(e.get("statement")) == st_ref and e.get("source") == "statement"
            and not e.get("reversal_of")]


def _reversed(entries) -> set:
    return {pack._ref(e.get("reversal_of")) for e in entries if e.get("reversal_of") and e.get("status") != "withdrawn"}


def _hand_lines(entries, account_ref, states=("posted",)) -> list[tuple]:
    """The lines on an account of entries not drafted from a statement (made by hand, proposed, worked out),
    neither opening balances nor reversed or reversing: ``(day, money in, entry ref, row)``, oldest first."""
    gone = _reversed(entries)
    out = []
    for e in entries:
        ref = f"JournalEntry/{e['id']}"
        if e.get("source") == "statement" or e.get("kind") in ("opening", "reversing") or e.get("reversal_of") \
                or ref in gone or e.get("status") not in states:
            continue
        day = pack._as_day(e.get("date"))
        for i, ln in enumerate(e.get("lines") or []):
            if pack._ref(ln.get("account")) == account_ref and day:
                amt = pack._dec(ln.get("debit"), ZERO) - pack._dec(ln.get("credit"), ZERO)
                out.append((day, amt, ref, i))
    return sorted(out, key=lambda x: (x[0], x[2], x[3]))


def match_hand_lines(statement_lines, hand) -> dict:
    """Which statement lines an entry made by hand is (a cheque written, cashed later): ``{(statement id, n): (entry
    ref, row)}``. A line is an entry line's when it is the same money in or out, dated from 3 days before the entry to
    60 after (MATCH_DAYS); each one once, the nearest first."""
    out, used = {}, set()
    for day, amt, eref, row in hand:
        near = sorted((abs((d - day).days), sid, n) for d, a, sid, n in statement_lines
                      if a == amt and MATCH_DAYS[0] <= (d - day).days <= MATCH_DAYS[1] and (sid, n) not in out)
        if near and (eref, row) not in used:
            _, sid, n = near[0]
            out[(sid, n)] = (eref, row)
            used.add((eref, row))
    return out


def _statement_lines(statements) -> list[tuple]:
    """Each line of the statements: ``(day, money in, statement id, n)``."""
    out = []
    for st in statements:
        for ln in st.get("lines") or []:
            day, amt = pack._as_day(ln.get("date")), pack._dec(ln.get("amount"))
            if day and amt and ln.get("n") is not None:
                out.append((day, amt, st["id"], int(ln["n"])))
    return out


def _same_lines(a, b) -> bool:
    key = lambda ln: (pack._ref(ln.get("account")), pack._cents(ln.get("debit")), pack._cents(ln.get("credit")),  # noqa
                      ln.get("source_line"))
    return sorted(map(key, a or [])) == sorted(map(key, b or []))


def _receipts_on(hub, client_ref, st) -> dict:
    """The receipts that are the statement's lines: ``{n: Receipt ref}``."""
    receipts = pack._client_records(hub, client_ref, "Receipt")
    if not receipts:
        return {}
    on = pack.receipt_matches(receipts, pack._client_records(hub, client_ref, "Statement"))
    return {n: f"Receipt/{rid}" for rid, (sid, n) in on.items() if sid == st["id"]}


def draft_from_statement(hub, actor, run, st_ref, drafted_by=None) -> dict | None:
    """A statement's lines, placed, drafted as entries in the client's books: one for each calendar month it covers,
    dated the month's last day (or the statement's), each line twice: the bank account or card (:func:`ensure_bank_
    account`) and the account standing for its category (one no account stands for, and ``ask``, on suspense), the
    receipt that is the line beside it. A line that is an entry made by hand (:func:`match_hand_lines`) is in the
    books already. A draft is drafted again in place; a posted entry is never changed (one that would differ is said:
    a person reverses it); a closed month is not written. None for a client whose books are not kept here."""
    st = pack._read(hub, st_ref)
    client = pack._ref((st or {}).get("client"))
    accounts = accounts_of(hub, client) if client else []
    if not st or not keeps_books(hub, client, accounts):
        return None
    bank = ensure_bank_account(hub, actor, run, client, st, accounts)
    cats = by_category(accounts)
    suspense = cats.get("ask")
    entries = pack._client_records(hub, client, "JournalEntry")
    hand = _hand_lines(entries, _aref(bank), states=(*UNPOSTED, "posted"))
    matched = match_hand_lines(_statement_lines([st]), hand)
    receipts = _receipts_on(hub, client, st)
    to = pack._as_day(st.get("period_to"))
    months: dict = {}
    for ln in st.get("lines") or []:
        day, amt = pack._as_day(ln.get("date")), pack._dec(ln.get("amount"))
        if day and amt and ln.get("n") is not None and (st["id"], int(ln["n"])) not in matched:
            months.setdefault((day.year, day.month), []).append((ln, amt))
    own = _own_entries(entries, st_ref)
    gone = {pack._ref(e.get("reversal_of")) for e in entries if e.get("reversal_of") and e.get("status") == "posted"}
    out = {"drafted": [], "redrafted": [], "posted": [], "differs": [], "closed": [], "bank": _aref(bank),
           "in_books": len(matched)}
    for (y, m), lines in sorted(months.items()):
        end = _month_end(date(y, m, 1))
        day = min(end, to) if to and to >= date(y, m, 1) else end
        rows = []
        for ln, amt in lines:
            acct = cats.get(ln.get("category")) if ln.get("category") != "ask" else None
            acct = acct or suspense
            if not acct:
                continue
            memo = str(ln.get("description") or "")[:120]
            money = pack._cents(abs(amt))
            bank_side, other = ("debit", "credit") if amt > 0 else ("credit", "debit")
            n = int(ln["n"])
            rows.append({"account": _aref(bank), bank_side: money, "memo": memo, "source_line": n})
            rows.append({"account": _aref(acct), other: money, "memo": memo, "source_line": n,
                         **({"receipt": receipts[n]} if n in receipts else {})})
        if not rows:
            continue
        had = [e for e in own if pack._as_day(e.get("date")) and (pack._as_day(e["date"]).year,
                                                                pack._as_day(e["date"]).month) == (y, m)
               and e.get("status") != "withdrawn" and f"JournalEntry/{e['id']}" not in gone]
        if _closed(hub, client, day.isoformat()):
            if not any(e.get("status") == "posted" and _same_lines(e.get("lines"), rows) for e in had):
                out["closed"].append(_month_words(day))
            continue
        posted = next((e for e in had if e.get("status") == "posted"), None)
        if posted:
            (out["posted"] if _same_lines(posted.get("lines"), rows) else out["differs"]).append(
                f"JournalEntry/{posted['id']}")
            continue
        what = " ".join(b for b in (str(st.get("institution") or ""), "card" if bank.get("bank") == "card" else
                                    "account", f"ending {bank.get('last4')}") if b)
        data = {"client": client, "date": day.isoformat(), "kind": "entry", "source": "statement",
                "status": "draft", "statement": st_ref, "description": f"{what}: {_month_words(day)}",
                "lines": rows, **({"drafted_by": drafted_by} if drafted_by else {})}
        draft = next((e for e in had if e.get("status") == "draft"), None)
        if draft:
            ref = f"JournalEntry/{draft['id']}"
            keep = {k: v for k, v in draft.items() if k in ("id", "meta", "resourceType", "number")}
            hub.update_record(actor, ref, {**keep, **data, "statement": draft.get("statement") or st_ref},
                              run_id=run["id"])
            if hub.pins_behind(hub.record_type("JournalEntry"), pack._read(hub, ref)):
                hub.repin(actor, ref, "statement", run_id=run["id"])
            out["redrafted"].append(ref)
        else:
            made = hub.create_record(actor, "JournalEntry", data, run_id=run["id"])
            out["drafted"].append(f"JournalEntry/{made['id']}")
    return out


def _paid_personally(accounts):
    return by_category(accounts).get("personal")


def draft_from_receipt(hub, actor, run, rc_ref, drafted_by=None) -> str | None:
    """A receipt placed on an account and paid with none of the client's statements' accounts (in cash, or from a
    personal card) drafted as an entry: its account against what the client paid personally (their drawings, or
    what is due to the shareholder), which a manager approves (journal-entry). None when the client's books are not
    kept here, the receipt is a statement's line, or it is personal or asked about."""
    rc = pack._read(hub, rc_ref) or {}
    client = pack._ref(rc.get("client"))
    accounts = accounts_of(hub, client) if client else []
    cat, total, day = rc.get("category"), pack._dec(rc.get("total")), str(rc.get("date") or "")[:10]
    acct, personal = by_category(accounts).get(cat), _paid_personally(accounts)
    if not keeps_books(hub, client, accounts) or cat in (None, "ask", "personal") or not total or not day \
            or not acct or not personal \
            or rc.get("statement") or _closed(hub, client, day):
        return None
    entries = pack._client_records(hub, client, "JournalEntry")
    if any(ln.get("receipt") and pack._ref(ln["receipt"]) == rc_ref for e in entries if e.get("status") != "withdrawn"
           for ln in e.get("lines") or []):
        return None
    vendor = str(rc.get("vendor") or "").strip() or "a receipt"
    money = pack._cents(abs(total))
    rec = hub.create_record(actor, "JournalEntry", {
        "client": client, "date": day, "kind": "entry", "source": "code", "status": "draft",
        "description": f"Paid personally: {vendor}"[:200], **({"drafted_by": drafted_by} if drafted_by else {}),
        "lines": [{"account": _aref(acct), "debit": money, "memo": vendor[:120], "receipt": rc_ref},
                  {"account": _aref(personal), "credit": money, "memo": "Paid personally"}]}, run_id=run["id"])
    return f"JournalEntry/{rec['id']}"


# ------------------------------------------------------------------------------------------------- balances
def _signed(a) -> int:
    """+1 for an account whose balance is its debits less its credits (an asset, an expense), -1 otherwise."""
    return 1 if a.get("kind") in ("asset", "expense") else -1


def movements(entries, frm: date | None, through: date, states=("posted",)) -> dict:
    """Each account's debits less credits over the entries dated from ``frm`` (or ever) through ``through``:
    ``{account ref: amount}``."""
    out: dict = {}
    for e in entries:
        day = pack._as_day(e.get("date"))
        if e.get("status") not in states or not day or day > through or (frm and day < frm):
            continue
        for ln in e.get("lines") or []:
            ref = pack._ref(ln.get("account"))
            out[ref] = out.get(ref, ZERO) + pack._dec(ln.get("debit"), ZERO) - pack._dec(ln.get("credit"), ZERO)
    return out


def balance_at(st, through: date):
    """A statement's balance at the end of ``through``, in its own terms (a card's, what is owed on it): its last
    line's by then; else from its opening balance and its lines by then, or its closing balance and its lines after.
    None when it gives no balance at all."""
    card = st.get("account_kind") == "card"
    sign = -1 if card else 1
    lines = [ln for ln in st.get("lines") or [] if pack._as_day(ln.get("date"))]
    upto = [ln for ln in lines if pack._as_day(ln["date"]) <= through]
    after = [ln for ln in lines if pack._as_day(ln["date"]) > through]
    if upto and pack._dec(upto[-1].get("balance")) is not None:
        return pack._dec(upto[-1]["balance"])
    total = lambda rows: sum((pack._dec(ln.get("amount"), ZERO) for ln in rows), ZERO)  # noqa: E731
    if pack._dec(st.get("opening_balance")) is not None:
        return pack._dec(st["opening_balance"]) + sign * total(upto)
    if pack._dec(st.get("closing_balance")) is not None:
        return pack._dec(st["closing_balance"]) - sign * total(after)
    return None


def reconcile(account, statements, entries, through: date) -> dict:
    """A bank account or card reconciled to its statements at the end of ``through``, in the statement's own terms:
    the statement's balance (the categorised statement of it covering the day, the latest), the account's balance in
    the books (its posted entries by then), what is in the books and not on a statement yet (``outstanding``: an
    entry made by hand that no statement line is yet), what is on a statement and not in the books yet
    (``unrecorded``: a line no posted entry has), and the difference (statement balance + outstanding - unrecorded -
    balance in the books)."""
    aref = _aref(account)
    card = account.get("bank") == "card"
    sign = -1 if card else 1  # money in, in the statement's terms
    mine = sorted((st for st in statements if st.get("status") == "categorised"
                   and account_for_statement([account], st) is not None), key=lambda s: str(s.get("period_to")))
    covering = [st for st in mine if pack._as_day(st.get("period_from")) and pack._as_day(st["period_from"]) <= through
                and (not pack._as_day(st.get("period_to")) or through <= pack._as_day(st["period_to"]))]
    st = covering[-1] if covering else next((s for s in reversed(mine) if pack._as_day(s.get("period_from"))
                                             and pack._as_day(s["period_from"]) <= through), None)
    st_balance = balance_at(st, through) if st else None
    posted = [e for e in entries if e.get("status") == "posted"]
    ledger = sign * movements(posted, None, through).get(aref, ZERO)
    lines = [x for x in _statement_lines(mine) if x[0] <= through]
    hand = [h for h in _hand_lines(entries, aref) if h[0] <= through]
    matched = match_hand_lines(lines, hand)
    cleared = {v for v in matched.values()}
    in_books = set()
    for e in posted:
        sref = pack._ref(e.get("statement"))
        if e.get("source") == "statement" and sref.startswith("Statement/"):
            in_books |= {(sref.split("/", 1)[1], int(ln["source_line"])) for ln in e.get("lines") or []
                         if pack._ref(ln.get("account")) == aref and ln.get("source_line") is not None}
    outstanding = [{"date": d.isoformat(), "description": _entry_memo(entries, eref, row), "amount": sign * amt,
                    "entry": eref} for d, amt, eref, row in hand if (eref, row) not in cleared]
    by_n = {(s["id"], int(ln["n"])): ln for s in mine for ln in s.get("lines") or [] if ln.get("n") is not None}
    unrecorded = [{"date": d.isoformat(), "description": str(by_n[(sid, n)].get("description") or "")[:120],
                   "amount": sign * amt, "line": n} for d, amt, sid, n in lines
                  if (sid, n) not in in_books and (sid, n) not in matched]
    diff = None
    if st_balance is not None:
        diff = pack._cents(st_balance + sum((o["amount"] for o in outstanding), ZERO)
                           - sum((u["amount"] for u in unrecorded), ZERO) - ledger)
    return {"statement": f"Statement/{st['id']}" if st else None,
            "statement_balance": pack._cents(st_balance) if st_balance is not None else None,
            "ledger_balance": pack._cents(ledger), "outstanding": outstanding[:200], "unrecorded": unrecorded[:400],
            "difference": diff}


def _entry_memo(entries, eref, row) -> str:
    e = next((x for x in entries if f"JournalEntry/{x['id']}" == eref), {})
    lines = e.get("lines") or []
    memo = str((lines[row] if row < len(lines) else {}).get("memo") or "")
    return (memo or str(e.get("description") or ""))[:120]


# ------------------------------------------------------------------------------------------------- the month
def _close_days(close) -> tuple[date, date]:
    return pack._as_day(close.get("period_from")), pack._as_day(close.get("through"))


def coverage(hub, client_ref, frm: date, through: date) -> dict:
    """Which statements a month still needs: each bank account's and card's (in use) through the month's last day.
    ``missing``: the accounts with no categorised statement covering every day of the month (none, for a client with
    no account yet: their statements); ``waiting``: those whose statement is in and not placed yet."""
    accounts = accounts_of(hub, client_ref)
    statements = [s for s in pack._client_records(hub, client_ref, "Statement") if s.get("status") != "rejected"]
    banks = bank_accounts(accounts)
    missing, waiting = [], []
    for a in banks:
        spans = sorted((pack._as_day(s.get("period_from")), pack._as_day(s.get("period_to")), s.get("status"))
                       for s in statements if account_for_statement([a], s) is not None
                       and pack._as_day(s.get("period_from")) and pack._as_day(s.get("period_to")))
        if _covers([(f, t) for f, t, status in spans if status == "categorised"], frm, through):
            continue
        if _covers([(f, t) for f, t, status in spans if status in ("received", "categorising", "categorised")],
                   frm, through):
            waiting.append(a)
        else:
            missing.append(a)
    return {"accounts": banks, "missing": missing, "waiting": waiting,
            "complete": bool(banks) and not missing and not waiting}


def _covers(spans, frm: date, through: date) -> bool:
    day = frm
    for f, t in sorted(spans):
        if f > day:
            break
        if t >= day:
            day = t + timedelta(days=1)
        if day > through:
            return True
    return day > through


def _missing_words(cov) -> str:
    if not cov["accounts"]:
        return "Every bank account's and credit card's statement for the month"
    return "\n".join(f"{a.get('name')}" for a in cov["missing"])


def act_month_gather(engine, run, step, params, actor):
    """accounting.books-month-gather: which statements the month still needs (:func:`coverage`); the client is asked on the
    portal for those not in, unless asked in the last week (``asked_on``)."""
    hub, ref = engine.hub, run["record"]
    close = pack._read(hub, ref)
    client = pack._ref(close.get("client"))
    frm, through = _close_days(close)
    cov = coverage(hub, client, frm, through)
    today = _today(engine)
    asked = None
    missing = _missing_words(cov) if cov["missing"] or not cov["accounts"] else None
    last = pack._as_day(close.get("asked_on"))
    if missing and (not last or (today - last).days > 7):
        month = _month_words(through)
        body = (f"Hello,\n\nTo close your books for {month}, we still need these statements, each through "
                f"{through.isoformat()}:\n\n" + "\n".join(f"- {m}" for m in missing.splitlines())
                + "\n\nPlease upload each one here, as your bank exports it (a CSV or OFX file, or its PDF).\n\n"
                + pack.firm(hub))
        sent = pack._communication(engine, run, actor, client, step=step, channel="portal", about=ref,
                                   subject=f"Your statements for {month}", body=body)
        asked = sent.get("communication")
    values = {"statements_in": cov["complete"], "missing": missing}
    if asked:
        values["asked_on"] = today.isoformat()
    _write(hub, actor, ref, run, close, values)
    waiting = [a.get("name") for a in cov["waiting"]]
    summary = ("Every statement for the month is in and placed." if cov["complete"] else
               "; ".join(b for b in (f"Still to come: {', '.join(missing.splitlines())}" if missing else "",
                                     f"in and not placed yet: {', '.join(waiting)}" if waiting else "",
                                     "the client was asked on the portal" if asked else "") if b) + ".")
    return {"complete": cov["complete"], "missing": missing.splitlines() if missing else [], "waiting": waiting,
            "asked": bool(asked), **({"communication": asked} if asked else {}), "summary": summary}


def _write(hub, actor, ref, run, rec, values) -> dict:
    """Only what changes is written (a write that changes nothing is none)."""
    changed = {k: v for k, v in values.items() if rec.get(k) != v}
    return pack._set(hub, actor, ref, run, **changed) if changed else rec


def post_statement_drafts(hub, actor, run, client_ref, frm: date, through: date) -> list[str]:
    """The entries drafted from statements dated in the month, posted (by the month's own workflow): each numbered."""
    out = []
    for e in pack._client_records(hub, client_ref, "JournalEntry"):
        day = pack._as_day(e.get("date"))
        if e.get("source") == "statement" and e.get("status") == "draft" and day and frm <= day <= through:
            ref = f"JournalEntry/{e['id']}"
            pack._set(hub, actor, ref, run, status="posted")
            out.append(ref)
    return out


def _payee(description) -> str:
    return " ".join(re.sub(r"[\d#*]+", " ", str(description or "").lower()).split())


def review_month(hub, actor, run, close_ref) -> dict:
    """The month's reconciliations (one for each bank account and card, drafted or done again; one reconciled that no
    longer agrees goes back to be reconciled) and what the reviewer looks at: each account this month and last, and
    what is flagged (an account well up or down, a new payee, suspense not cleared), what is in suspense, and the
    entries dated in the month not posted yet."""
    close = pack._read(hub, close_ref)
    client = pack._ref(close.get("client"))
    frm, through = _close_days(close)
    accounts = accounts_of(hub, client)
    names = {_aref(a): a for a in accounts}
    entries = pack._client_records(hub, client, "JournalEntry")
    statements = pack._client_records(hub, client, "Statement")
    recs = {pack._ref(r.get("account")): r for r in pack._client_records(hub, client, "BankReconciliation")
            if pack._ref(r.get("close")) == close_ref}
    done = []
    for a in bank_accounts(accounts):
        got = reconcile(a, statements, entries, through)
        values = {"account_name": a.get("name"), "through": through.isoformat(), **got}
        have = recs.get(_aref(a))
        if have is None:
            made = hub.create_record(actor, "BankReconciliation", {
                "client": client, "close": close_ref, "account": _aref(a), "status": "draft",
                **{k: v for k, v in values.items() if v is not None}}, run_id=run["id"])
            done.append(f"BankReconciliation/{made['id']}")
            continue
        ref = f"BankReconciliation/{have['id']}"
        keys = ("statement_balance", "ledger_balance", "outstanding", "unrecorded", "difference")
        same = all(_same(have.get(k), values.get(k)) for k in keys) \
            and pack._ref(have.get("statement")) == pack._ref(values.get("statement"))
        if not same:
            if have.get("status") == "reconciled":
                values["status"] = "draft"
            pack._set(hub, actor, ref, run, **values)
        now = pack._read(hub, ref)
        # one to be reconciled is signed against its statement as it is now (one reconciled keeps what it was)
        if values.get("statement") and now.get("status") == "draft" \
                and hub.pins_behind(hub.record_type("BankReconciliation"), now):
            hub.repin(actor, ref, "statement", run_id=run["id"])
        done.append(ref)
    # this month against last
    before = _month_end(frm - timedelta(days=1))
    last_from = before.replace(day=1)
    now, then = movements(entries, frm, through), movements(entries, last_from, before)
    rows, flags = [], []
    for aref in sorted(set(now) | set(then), key=lambda r: _num(names.get(r) or {})):
        a = names.get(aref) or {}
        s = _signed(a)
        this, last = pack._cents(s * now.get(aref, ZERO)), pack._cents(s * then.get(aref, ZERO))
        if not this and not last:
            continue
        change = this - last
        why = None
        if a.get("kind") in ("revenue", "expense") and abs(change) >= SWING and (
                not last or abs(change) >= SWING_SHARE * abs(last)):
            why = "new this month" if not last else ("well up" if change > 0 else "well down")
            flags.append(f"{a.get('number')} {a.get('name')}: {pack._money(this)} this month, {pack._money(last)} "
                         f"last month ({why})")
        rows.append({"account": aref, "name": f"{a.get('number')} {a.get('name')}", "this_month": this,
                     "last_month": last, "change": change, **({"flag": why} if why else {})})
    seen = {_payee(ln.get("description")) for st in statements for ln in st.get("lines") or []
            if pack._as_day(ln.get("date")) and pack._as_day(ln["date"]) < frm}
    new = []
    for st in statements:
        for ln in st.get("lines") or []:
            day, p = pack._as_day(ln.get("date")), _payee(ln.get("description"))
            if seen and day and frm <= day <= through and p and p not in seen and p not in new:
                new.append(p)
    if new:
        flags.append(f"New payee{'s' if len(new) > 1 else ''}: {', '.join(new[:10])}{' …' if len(new) > 10 else ''}")
    susp = by_category(accounts).get("ask")
    in_suspense = pack._cents(-movements(entries, None, through).get(_aref(susp), ZERO)) if susp else None
    if in_suspense:
        flags.append(f"Suspense not cleared: {pack._money(in_suspense)} still to be placed")
    waiting = sum(1 for e in entries if e.get("source") != "statement" and e.get("status") in UNPOSTED
                  and pack._as_day(e.get("date")) and frm <= pack._as_day(e["date"]) <= through)
    values = {"comparison": rows[:200], "flags": "\n".join(flags) or None, "suspense": in_suspense,
              "entries_waiting": waiting}
    _write(hub, actor, close_ref, run, close, values)
    return {"reconciliations": done, "flags": flags, "suspense": in_suspense, "entries_waiting": waiting}


def _same(a, b) -> bool:
    if isinstance(a, list) or isinstance(b, list):
        norm = lambda rows: [{k: (str(pack._cents(v)) if k == "amount" else pack._ref(v) if k == "entry" else v)  # noqa
                              for k, v in r.items() if v is not None} for r in rows or []]
        return norm(a) == norm(b)
    if pack._dec(a) is not None or pack._dec(b) is not None:
        return pack._dec(a) is not None and pack._dec(b) is not None and pack._cents(a) == pack._cents(b)
    return a == b


def act_month_post(engine, run, step, params, actor):
    """accounting.books-month-post: the month's statements drafted again as they are placed now, the entries drafted from them
    posted, and each bank account and card reconciled (:func:`review_month`)."""
    hub, ref = engine.hub, run["record"]
    close = pack._read(hub, ref)
    client = pack._ref(close.get("client"))
    frm, through = _close_days(close)
    if not accounts_of(hub, client):
        copy_chart(hub, actor, client, run)
    for st in pack._client_records(hub, client, "Statement"):
        f, t = pack._as_day(st.get("period_from")), pack._as_day(st.get("period_to"))
        if st.get("status") == "categorised" and f and t and f <= through and t >= frm:
            draft_from_statement(hub, actor, run, f"Statement/{st['id']}")
    posted = post_statement_drafts(hub, actor, run, client, frm, through)
    got = review_month(hub, actor, run, ref)
    off = [r for r in got["reconciliations"] if pack._dec((pack._read(hub, r) or {}).get("difference")) != 0]
    bits = [f"{len(posted)} entr{'y' if len(posted) == 1 else 'ies'} from statements posted",
            f"{len(got['reconciliations'])} account(s) reconciled in code"
            + (f", {len(off)} not agreeing yet" if off else ", each agreeing"),
            f"{got['entries_waiting']} entr{'y' if got['entries_waiting'] == 1 else 'ies'} made in the month not "
            f"posted yet" if got["entries_waiting"] else "",
            f"{len(got['flags'])} thing(s) flagged" if got["flags"] else ""]
    return {"posted": posted, **got, "summary": "; ".join(b for b in bits if b) + "."}


def act_month_again(engine, run, step, params, actor):
    """accounting.books-month-again: the month walks again from where it was sent (reconciling, or reopened); back at
    reconciling, its statements' drafts are posted and its reconciliations done again."""
    hub, ref = engine.hub, run["record"]
    close = pack._read(hub, ref)
    if close.get("status") == "reconciling":
        frm, through = _close_days(close)
        posted = post_statement_drafts(hub, actor, run, pack._ref(close.get("client")), frm, through)
        got = review_month(hub, actor, run, ref)
        return {"posted": posted, **got,
                "summary": "Back to be reconciled: " + (str(close.get("note") or "").strip() or "see its page.")}
    why = str(close.get("reopen_reason") or "").strip()
    return {"summary": f"Reopened{': ' + why if why else ''}."}


def refresh_closes(hub, actor, run, client_ref, day) -> list[str]:
    """What a change to the books (an entry posted, a statement placed) changes of the client's months not closed,
    from the one it is dated in on: one gathering has its statements counted again; one being reconciled has its
    statements' drafts posted and its reconciliations done again, as has one in review (a reconciliation that no
    longer agrees is reconciled again). The references of the months done again."""
    day = pack._as_day(day)
    out = []
    for close in pack._client_records(hub, client_ref, "PeriodClose"):
        frm, through = _close_days(close)
        status = close.get("status")
        if not through or (day and through < day) or status in ("closed", "posting", "reopened"):
            continue
        ref = f"PeriodClose/{close['id']}"
        if status in ("gathering", "waiting", "chasing"):
            cov = coverage(hub, client_ref, frm, through)
            _write(hub, actor, ref, run, close, {"statements_in": cov["complete"],
                                                 "missing": (_missing_words(cov) if cov["missing"] or
                                                             not cov["accounts"] else None)})
        else:
            if status == "reconciling":
                post_statement_drafts(hub, actor, run, client_ref, frm, through)
            review_month(hub, actor, run, ref)
        out.append(ref)
    return out


def act_month_open(engine, run, step, params, actor):
    """accounting.books-month-open: last month's close for the engagement's client, made when it is not (its own workflow,
    month-end, then walks it); the client's chart copied first, when they have none."""
    hub = engine.hub
    eng = pack._read(hub, run["record"]) or {}
    client = pack._ref(eng.get("client"))
    first = _today(engine).replace(day=1)
    through = first - timedelta(days=1)
    frm = through.replace(day=1)
    if kept_in(hub, client) != "here":
        year = lib.reports.open_year(hub, actor, run, client, through)
        return {**({"year": year} if year else {}),
                "summary": "The client's books are kept in their own software: no month is closed here"
                           + ("; the year's trial balance is opened from what was imported." if year else ".")}
    if not accounts_of(hub, client):
        copy_chart(hub, actor, client, run)
    year = lib.reports.open_year(hub, actor, run, client, through)
    also = {"year": year} if year else {}
    tail = "; the year's trial balance is opened to be adjusted." if year else "."
    have = next((c for c in pack._client_records(hub, client, "PeriodClose")
                 if str(c.get("through"))[:10] == through.isoformat()), None)
    if have:
        return {"close": f"PeriodClose/{have['id']}", **also,
                "summary": f"{_month_words(through)} is open already{tail}"}
    made = hub.create_record(actor, "PeriodClose", {"client": client, "period_from": frm.isoformat(),
                                                    "through": through.isoformat(), "status": "gathering"},
                             run_id=run["id"])
    return {"close": f"PeriodClose/{made['id']}", **also,
            "summary": f"{_month_words(through)} is opened to be closed{tail}"}


# ------------------------------------------------------------------------------------------------- journal entries
def _mirror(lines) -> list[dict]:
    return [{**ln, "debit": ln.get("credit"), "credit": ln.get("debit")} for ln in lines or []]


def _sides(lines) -> list[tuple]:
    return sorted((pack._ref(ln.get("account")), pack._cents(ln.get("debit")), pack._cents(ln.get("credit")))
                  for ln in lines or [])


def act_entry_check(engine, run, step, params, actor):
    """accounting.books-entry-check: an entry made by hand, proposed or worked out, checked: each of its accounts is the
    client's own and in use; one reversing another mirrors it, line for line (one made as its copy, by "Reverse it",
    has each line put on the other side here). ``post``: a plain entry a person wrote, posted now; ``approval``: any
    other entry, for a manager's approval; neither: it goes back to be changed (``problems``)."""
    hub, ref = engine.hub, run["record"]
    e = pack._read(hub, ref)
    client = pack._ref(e.get("client"))
    problems, changes = [], {}
    for i, ln in enumerate(e.get("lines") or [], 1):
        a = pack._read(hub, ln.get("account"))
        if not a or pack._ref(a.get("client")) != client:
            problems.append(f"line {i}: {pack._ref(ln.get('account')) or 'its account'} is not an account of this "
                            f"client's")
        elif a.get("status") != "active":
            problems.append(f"line {i}: {a.get('number')} {a.get('name')} is closed: it takes no new entries")
    orig_ref = pack._ref(e.get("reversal_of"))
    if orig_ref:
        orig = pack._read(hub, orig_ref) or {}
        lines = e.get("lines") or []
        if _sides(lines) == _sides(orig.get("lines")) and _sides(lines) != _sides(_mirror(lines)):
            lines = _mirror(lines)
            changes["lines"] = lines
        if _sides(lines) != _sides(_mirror(orig.get("lines"))):
            problems.append(f"it does not mirror {hub.key_of(orig_ref) or orig_ref}: a reversing entry has each of "
                            f"its lines, on the other side")
        if e.get("kind") != "reversing":
            changes["kind"] = "reversing"
        if e.get("source") in ("statement", "import"):
            changes["source"] = "hand"
    elif e.get("kind") == "reversing":
        problems.append("a reversing entry says which entry it reverses")
    if changes:
        e = pack._set(hub, actor, ref, run, **changes)
    plain = e.get("kind") == "entry" and e.get("source") == "hand"
    post, approval = not problems and plain, not problems and not plain
    why = ("an adjusting, reclassifying, opening or reversing entry" if e.get("kind") != "entry" else
           "an entry an agent proposed" if e.get("source") == "agent" else "an entry worked out here")
    summary = ("Not right: " + "; ".join(problems) + "." if problems else
               "Checked: posted." if post else f"Checked: {why}, for a manager's approval.")
    return {"post": post, "approval": approval, "problems": problems, "summary": summary}


def act_entry_returned(engine, run, step, params, actor):
    """accounting.books-entry-returned: an entry sent back to be changed (its note says why)."""
    e = pack._read(engine.hub, run["record"]) or {}
    return {"summary": "Sent back to be changed" + (f": {str(e['note']).strip()}" if e.get("note") else ".")}


def act_entry_posted(engine, run, step, params, actor):
    """accounting.books-entry-posted: an entry posted, the client's months not closed from its date on see it
    (:func:`refresh_closes`), and the years being adjusted (:func:`lib.reports.refresh_years`). An edge's automations
    run before its move, so one its own check posts is still a draft here: it is posted first (the move then finds it
    there), or the month would count it as waiting and the year leave it out."""
    hub, ref = engine.hub, run["record"]
    e = pack._read(hub, ref) or {}
    if e.get("status") == "draft":
        e = pack._set(hub, actor, ref, run, status="posted")
    client = pack._ref(e.get("client"))
    done = refresh_closes(hub, actor, run, client, e.get("date"))
    years = lib.reports.refresh_years(hub, actor, run, client, e.get("date"))
    return {"months": done, "years": years,
            "summary": f"Posted{' as ' + e['number'] if e.get('number') else ''}"
                       + (f"; {len(done)} month(s) not closed see it" if done else "")
                       + (f"; {len(years)} year(s) being adjusted see it" if years else "") + "."}


# ------------------------------------------------------------------------------------------------- the T1
def placed_from_ledger(books, year):
    """What :func:`pack._placed` gives a T1, from the client's books kept here: each category's total (credits less
    debits, so money in is positive) over the year's posted entries, from the accounts standing for it, with the
    entries; the capital lines one by one; the lines in suspense (while it is not cleared); and what is not in the
    books yet (``waiting``): a statement not placed, a receipt not read or placed, an entry of the year not posted."""
    accounts = {r["id"]: r for r in books if r.get("resourceType") == "Account" and r.get("id")}
    totals, capital, waiting = {}, [], []
    in_ask = 0
    for e in books:
        if e.get("resourceType") != "JournalEntry":
            continue
        day = pack._as_day(e.get("date"))
        if not day or day.year != year:
            continue
        if e.get("status") in UNPOSTED:
            waiting.append(e)
            continue
        if e.get("status") != "posted":
            continue
        ref = f"JournalEntry/{e['id']}" if e.get("id") else None
        for ln in e.get("lines") or []:
            cat = (accounts.get(_of(ln.get("account"))) or {}).get("category")
            if not cat:
                continue
            amt = pack._dec(ln.get("credit"), ZERO) - pack._dec(ln.get("debit"), ZERO)
            got = totals.setdefault(cat, [ZERO, []])
            got[0] += amt
            if ref and ref not in got[1]:
                got[1].append(ref)
            in_ask += cat == "ask"
            if cat in pack.CAPITAL:
                capital.append((cat, amt, str(e.get("date") or ""), ref))
    asked = in_ask if totals.get("ask", [ZERO])[0] else 0
    _, _, _, not_in = pack._placed_books([r for r in books if r.get("resourceType") in ("Statement", "Receipt")],
                                         year)
    return totals, capital, asked, [*not_in, *waiting]


# ------------------------------------------------------------------------------------------------- summaries
def summary_entry(rec):
    total = sum((pack._dec(ln.get("debit"), ZERO) for ln in rec.get("lines") or []), ZERO)
    kind = rec.get("kind") if rec.get("kind") not in (None, "entry") else ""
    source = {"statement": "from a statement", "agent": "proposed by an agent", "import": "imported",
              "code": "worked out"}.get(rec.get("source"), "")
    return " · ".join(b for b in (pack._money(total), kind, source) if b) or None


def summary_reconciliation(rec):
    diff = pack._dec(rec.get("difference"))
    return " · ".join(b for b in (str(rec.get("account_name") or ""),
                                  "agrees" if diff == 0 else f"off by {pack._money(diff)}" if diff is not None
                                  else "no balance on its statement") if b) or None


def summary_close(rec):
    bits = [f"from {rec['period_from']}" if rec.get("period_from") else "",
            "every statement in" if rec.get("statements_in") else "statements to come" if rec.get("missing") else "",
            f"{pack._money(rec['suspense'])} in suspense" if pack._dec(rec.get("suspense")) else ""]
    return " · ".join(b for b in bits if b) or None
