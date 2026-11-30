"""Accounting office 1.18: books kept in the client's own software come in as files, and the firm's entries go out.

A client whose bookkeeping engagement says their books are kept in QuickBooks Online, Xero or Sage 50 has no chart
copied and no month closed here. Their files come in instead (books-import): their chart of accounts, a trial
balance as of a day, or their journal, exported as CSV. Code reads each file: which program and report it is, each of
their accounts matched to the client's chart, and the entries it makes. The bookkeeping agent says where each new
account goes (its group, and a corporation's GIFI code in its kind's range); a bookkeeper confirms the whole map,
signed, and then all of it is written or none of it: the accounts are made, and the entries imported as that
bookkeeper and posted. The same file again writes nothing new. The firm's own entries go back out as a file their
software imports (books-export)."""

from contextlib import contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from conftest import quiet
from test_accounting_office import IMPORTER, _accept, _engagement, _sign
from test_accounting_office import firm  # noqa: F401 - firm is a fixture: the accounting firm's hub
from test_document_intake import _read
from practicehub.agents.runner import run_all_local
from practicehub.hub import Denied, Invalid

D = Decimal
CONFIRM = "I checked where each of their accounts goes, and import this file into the client's books"
APPROVE = "I approve this entry"


@contextmanager
def _no(text):
    with pytest.raises((Invalid, Denied)) as exc:
        yield
    said = [str(exc.value), *getattr(exc.value, "problems", [])]
    assert any(text in s for s in said), said


def _imp(firm):
    return firm.pack.module.lib.importing


def _client(firm, name="Chen Design Inc.", business_type="ccpc", kept="quickbooks-online", fye="06-30"):
    """A business whose books the firm keeps an eye on, kept in their own software: its bookkeeping engagement
    accepted and signed on the portal."""
    year = firm.engine.now().year
    c = firm.create_record(firm.member("sophie"), "Business", {
        "name": name, "email": "books@chen.example", "business_type": business_type, "fiscal_year_end": fye,
        "services": ["bookkeeping"], "partner_in_charge": "anne"})
    cref = f"Business/{c['id']}"
    eng = firm.create_record(firm.member("sophie"), "Engagement", {
        "client": cref, "client_name": name, "service": "bookkeeping", "year": year, "fee": 2400,
        "status": "acceptance", "books_kept": kept})
    _accept(firm, f"Engagement/{eng['id']}")
    _sign(firm, cref, _engagement(firm, cref, year))
    run_all_local(firm, log=quiet)
    return cref


def _import(firm, cref, text, name="export.csv", **more):
    """A bookkeeper brings in a file from the client's software, and the hub reads it."""
    colleen = firm.member("colleen")
    f = firm.add_file(colleen, "BooksImport", text.encode(), name, "text/csv")
    ref = "BooksImport/" + firm.create_record(colleen, "BooksImport", {
        "client": cref, "file": f, "status": "received", **more})["id"]
    run_all_local(firm, log=quiet)
    return ref


def _confirm(firm, ref, who="colleen"):
    firm.move_record(firm.member(who), ref, "importing", signature=CONFIRM)
    run_all_local(firm, log=quiet)
    return _read(firm, ref)


def _accounts(firm, cref):
    return {a["number"]: a for a in firm.records.search("Account", subject=cref, limit=None)}


def _entries(firm, cref):
    return sorted(firm.records.search("JournalEntry", subject=cref, limit=None), key=lambda e: str(e.get("number")))


def _lines(firm, cref, entry):
    """An entry's lines as ``{account number: debits less credits}``."""
    by_ref = {f"Account/{a['id']}": a["number"] for a in _accounts(firm, cref).values()}
    out = {}
    for ln in entry["lines"]:
        n = by_ref[ln["account"]["reference"] if isinstance(ln["account"], dict) else ln["account"]]
        out[n] = out.get(n, D(0)) + D(ln.get("debit") or 0) - D(ln.get("credit") or 0)
    return out


def _file_text(firm, att):
    return firm.db.get_file(att["blob"])[0].decode()


QBO_CHART = """Chen Design Inc.
Account List

Full name,Type,Detail type,Description,Total balance
RBC Chequing,Bank,Chequing,,"14,250.00"
Accounts Receivable (A/R),Accounts receivable (A/R),Accounts Receivable (A/R),,"8,200.00"
Computer Equipment,Fixed Assets,Machinery & Equipment,,"6,400.00"
Visa,Credit Card,Credit Card,,0.00
Accounts Payable (A/P),Accounts payable (A/P),Accounts Payable (A/P),,"2,150.00"
GST/HST Payable,Other Current Liabilities,GST/HST Payable,,"1,480.00"
Common Shares,Equity,Share capital,,100.00
Retained Earnings,Equity,Retained Earnings,,
Sales,Income,Service/Fee Income,,
Rent Expense,Expenses,Rent or Lease of Buildings,,
Office Expenses:Software,Expenses,Office/General Administrative Expenses,,
Wages,Expenses,Payroll Expenses,,
"""

QBO_JOURNAL = """Chen Design Inc.
Journal
"July 1-31, 2025"

Date,Transaction Type,Num,Name,Memo/Description,Account,Debit,Credit
07/03/2025,Invoice,1041,Maple Leaf Studios,Brand refresh,Accounts Receivable (A/R),"$3,390.00",
,,,,Brand refresh,Sales,,"$3,000.00"
,,,,HST,GST/HST Payable,,$390.00
,,,,,,"$3,390.00","$3,390.00"
07/15/2025,Expense,,Figma,Design seats,Office Expenses:Software,$60.00,
,,,,,Visa,,$60.00
,,,,,,$60.00,$60.00
07/31/2025,Payroll Check,,Jordan Lee,July wages,Wages,"$4,200.00",
,,,,,RBC Chequing,,"$4,200.00"
,,,,,,"$4,200.00","$4,200.00"
TOTAL,,,,,,"$7,650.00","$7,650.00"
"""


# ------------------------------------------------------------------------------------------- books kept elsewhere
def test_books_kept_in_their_own_software_copy_no_chart_and_close_no_month_here(firm):
    cref = _client(firm)
    assert _imp(firm).corporation(firm, cref)
    assert firm.pack.module.lib.ledger.kept_in(firm, cref) == "quickbooks-online"
    assert _accounts(firm, cref) == {}
    frm = firm.engine.now().date().replace(day=1)
    nxt = (frm + timedelta(days=32)).replace(day=1)
    firm.engine.tick(now=datetime(nxt.year, nxt.month, 1, 9, 5))
    run_all_local(firm, log=quiet)
    assert firm.records.search("PeriodClose", subject=cref, limit=None) == []


# -------------------------------------------------------------------------------------------------- QuickBooks
def test_a_quickbooks_chart_is_mapped_by_the_agent_confirmed_signed_and_its_accounts_made(firm):
    cref = _client(firm)
    ref = _import(firm, cref, QBO_CHART, "Chen Design Inc_Account List.csv")
    rec = _read(firm, ref)
    assert (rec["status"], rec["software"], rec["report"]) == ("confirming", "quickbooks-online", "chart")
    assert rec["mapped_by"] == "bookkeeping-agent"
    rows = {r["their"]: r for r in rec["map"]}
    assert len(rows) == 12 and all(r["how"] == "new" for r in rows.values())
    want = {"RBC Chequing": ("asset", "cash", 1002), "Accounts Receivable (A/R)": ("asset", "receivables", 1060),
            "Computer Equipment": ("asset", "capital-assets", 1774), "Visa": ("liability", "credit-cards", 2707),
            "Accounts Payable (A/P)": ("liability", "payables", 2620),
            "GST/HST Payable": ("liability", "sales-tax", 2680), "Common Shares": ("equity", "share-capital", 3500),
            "Retained Earnings": ("equity", "retained-earnings", 3600), "Sales": ("revenue", "revenue", 8000),
            "Rent Expense": ("expense", "operating", 8910), "Office Expenses:Software": ("expense", "operating", 9150),
            "Wages": ("expense", "operating", 9060)}
    assert {k: (r["kind"], r["group"], r.get("gifi")) for k, r in rows.items()} == want
    # numbered for their kind, in tens: their software gave none
    assert [r["number"] for r in rec["map"]] == ["1010", "1020", "1030", "2010", "2020", "2030", "3010", "3020",
                                                 "4010", "5010", "5020", "5030"]
    assert rows["Office Expenses:Software"]["name"] == "Software"
    # only a bookkeeper, manager or partner confirms it, signed; the office admin does not read the books at all
    with _no("may not read BooksImport records"):
        firm.move_record(firm.member("sophie"), ref, "importing", signature=CONFIRM)
    rec = _confirm(firm, ref)
    assert (rec["status"], rec["accounts_made"], rec["confirmed_by"]) == ("imported", 12, "colleen")
    accts = _accounts(firm, cref)
    assert set(accts) == {r["number"] for r in rec["map"]}
    sw = accts["5020"]
    assert (sw["name"], sw["known_as"], sw["kind"], sw["group"], sw["gifi"]) == (
        "Software", ["Office Expenses:Software"], "expense", "operating", 9150)
    # the same chart again: every account is in the chart, so it goes straight to be confirmed, and makes nothing
    again = _import(firm, cref, QBO_CHART)
    rec = _read(firm, again)
    assert rec["status"] == "confirming" and all(r["how"] == "known" for r in rec["map"])
    assert rec.get("mapped_by") is None
    rec = _confirm(firm, again)
    assert (rec["status"], rec.get("accounts_made")) == ("imported", 0)
    assert len(_accounts(firm, cref)) == 12


def test_a_quickbooks_journal_posts_an_entry_for_each_transaction_and_again_writes_nothing_new(firm):
    cref = _client(firm)
    _confirm(firm, _import(firm, cref, QBO_CHART))
    ref = _import(firm, cref, QBO_JOURNAL, "Journal.csv")
    rec = _read(firm, ref)
    # 07/03/2025 reads either way; 07/15/2025 only month first: so all are
    assert (rec["status"], rec["report"], rec["entries"], rec["debits"]) == ("confirming", "journal", 3,
                                                                             D("7650.00"))
    assert (rec["period_from"], rec["period_through"]) == ("2025-07-03", "2025-07-31")
    rec = _confirm(firm, ref)
    assert (rec["status"], rec["entries"], rec.get("accounts_made")) == ("imported", 3, 0)
    got = _entries(firm, cref)
    assert [(e["number"], e["date"], e["status"], e["kind"], e["source"]) for e in got] == [
        ("JE-2025-0001", "2025-07-03", "posted", "imported", "import"),
        ("JE-2025-0002", "2025-07-15", "posted", "imported", "import"),
        ("JE-2025-0003", "2025-07-31", "posted", "imported", "import")]
    assert all(e["their_ref"].startswith("gl-") and e["books_import"] == ref for e in got)
    assert got[0]["description"] == "Invoice 1041 · Maple Leaf Studios · Brand refresh"
    assert _lines(firm, cref, got[0]) == {"1020": D("3390.00"), "4010": D("-3000.00"), "2030": D("-390.00")}
    assert _lines(firm, cref, got[2]) == {"5030": D("4200.00"), "1010": D("-4200.00")}
    # imported as the bookkeeper who confirmed it, each naming the import and its row
    made = [firm.db.events.find_one({"action": "record.created", "subject": f"JournalEntry/{e['id']}"}) for e in got]
    assert {ev["actor"] for ev in made} == {"colleen"} and all(ev["data"].get("import") for ev in made)
    # the same journal again: each transaction is in already
    again = _import(firm, cref, QBO_JOURNAL)
    rec = _confirm(firm, again)
    assert (rec["status"], rec["skipped"], rec.get("entries")) == ("imported", 3, 0)
    assert len(_entries(firm, cref)) == 3


def test_an_imported_entry_is_final_and_a_wrong_one_is_reversed(firm):
    cref = _client(firm)
    _confirm(firm, _import(firm, cref, QBO_CHART))
    _confirm(firm, _import(firm, cref, QBO_JOURNAL))
    e = _entries(firm, cref)[1]
    eref = f"JournalEntry/{e['id']}"
    with _no(""):
        firm.update_record(firm.member("colleen"), eref, {"description": "Changed"})
    rev = "JournalEntry/" + firm.create_record(firm.member("colleen"), "JournalEntry", {
        "client": cref, "date": e["date"], "kind": "entry", "source": "hand", "status": "draft",
        "description": f"Reverses {e['number']}", "reversal_of": eref, "lines": e["lines"]})["id"]
    run_all_local(firm, log=quiet)
    r = _read(firm, rev)
    assert (r["status"], r["kind"], r.get("their_ref")) == ("approval", "reversing", None)
    firm.move_record(firm.member("rob"), rev, "posted", signature=APPROVE)
    run_all_local(firm, log=quiet)
    assert _read(firm, rev)["status"] == "posted"
    moved = firm.pack.module.lib.ledger.movements([e, _read(firm, rev)], None, date(9999, 12, 31))
    assert all(v == 0 for v in moved.values())


def test_a_journal_whose_dates_read_either_way_is_not_imported_until_the_import_says_which(firm):
    cref = _client(firm)
    _confirm(firm, _import(firm, cref, QBO_CHART))
    text = QBO_JOURNAL.replace("07/15/2025", "07/12/2025").replace("07/31/2025", "07/10/2025")
    ref = _import(firm, cref, text)
    rec = _read(firm, ref)
    assert rec["status"] == "refused" and "read either way" in rec["problems"]
    firm.update_record(firm.member("colleen"), ref, {"date_order": "day-first"})
    firm.move_record(firm.member("colleen"), ref, "received")
    run_all_local(firm, log=quiet)
    rec = _read(firm, ref)
    assert (rec["status"], rec["period_from"], rec["period_through"]) == ("confirming", "2025-03-07", "2025-12-07")


def test_a_general_ledger_report_and_a_file_of_no_report_are_refused_saying_what_to_export(firm):
    cref = _client(firm)
    gl = ("Chen Design Inc.\nGeneral Ledger\n\nDate,Transaction Type,Num,Name,Memo/Description,Split,Amount,Balance\n"
          "07/03/2025,Invoice,1041,Maple Leaf Studios,,Sales,3390.00,3390.00\n")
    rec = _read(firm, _import(firm, cref, gl))
    assert rec["status"] == "refused" and "export the Journal report instead" in rec["problems"]
    rec = _read(firm, _import(firm, cref, "Hello,World\n1,2\n"))
    assert rec["status"] == "refused" and "names none of the columns" in rec["problems"]


# ------------------------------------------------------------------------------------------------------- Xero
def _xero_tb(as_at, rows):
    out = ["Trial Balance", "Tidewater Studio Ltd.", f"As at {as_at}", "",
           "Account,Account Type,Debit,Credit,YTD Debit,YTD Credit"]
    dr = cr = D(0)
    for name, typ, value in rows:
        v = D(value)
        dr, cr = dr + max(v, D(0)), cr + max(-v, D(0))
        cells = [f"{v:.2f}" if v > 0 else "", f"{-v:.2f}" if v < 0 else ""]
        out.append(f"{name},{typ},,," + ",".join(cells))
    out.append(f"Total,,,,{dr:.2f},{cr:.2f}")
    return "\n".join(out) + "\n"


TB_JUNE = [("Business Bank Account (090)", "Bank", "14250.00"),
           ("Accounts Receivable (610)", "Current Asset", "8200.00"),
           ("Computer Equipment (720)", "Fixed Asset", "6400.00"),
           ("Accounts Payable (800)", "Current Liability", "-2150.00"),
           ("GST/HST (820)", "Current Liability", "-1480.00"), ("Common Shares (960)", "Equity", "-100.00"),
           ("Retained Earnings (970)", "Equity", "-12000.00"), ("Sales (200)", "Revenue", "-96400.00"),
           ("Rent (469)", "Overhead", "18000.00"), ("Software subscriptions (485)", "Overhead", "4880.00"),
           ("Wages and Salaries (477)", "Overhead", "60400.00")]
TB_JULY = [("Business Bank Account (090)", "Bank", "14800.00"),
           ("Accounts Receivable (610)", "Current Asset", "9400.00"),
           ("Computer Equipment (720)", "Fixed Asset", "6400.00"),
           ("Accounts Payable (800)", "Current Liability", "-1900.00"),
           ("GST/HST (820)", "Current Liability", "-1890.00"), ("Common Shares (960)", "Equity", "-100.00"),
           ("Retained Earnings (970)", "Equity", "-25120.00"), ("Sales (200)", "Revenue", "-8600.00"),
           ("Rent (469)", "Overhead", "1500.00"), ("Software subscriptions (485)", "Overhead", "410.00"),
           ("Wages and Salaries (477)", "Overhead", "5100.00")]


def test_a_xero_trial_balance_brings_the_books_to_it_and_the_next_one_posts_only_the_difference(firm):
    cref = _client(firm, "Tidewater Studio Ltd.", kept="xero")
    ref = _import(firm, cref, _xero_tb("30 June 2025", TB_JUNE), "Tidewater_Studio_Ltd_-_Trial_Balance.csv")
    rec = _read(firm, ref)
    assert (rec["status"], rec["software"], rec["report"], rec["as_of"]) == ("confirming", "xero", "trial-balance",
                                                                             "2025-06-30")
    rows = {r["their_number"]: r for r in rec["map"]}
    # their numbers are kept; a current asset that is receivable, a current liability that is GST/HST, by name
    assert {n: (r["number"], r["group"], r.get("gifi")) for n, r in rows.items()} == {
        "090": ("090", "cash", 1002), "610": ("610", "receivables", 1060), "720": ("720", "capital-assets", 1774),
        "800": ("800", "payables", 2620), "820": ("820", "sales-tax", 2680), "960": ("960", "share-capital", 3500),
        "970": ("970", "retained-earnings", 3600), "200": ("200", "revenue", 8000), "469": ("469", "operating", 8910),
        "485": ("485", "operating", 9150), "477": ("477", "operating", 9060)}
    rec = _confirm(firm, ref)
    assert (rec["status"], rec["accounts_made"], rec["entries"]) == ("imported", 11, 1)
    (first,) = _entries(firm, cref)
    assert first["date"] == "2025-06-30" and first["their_ref"].startswith("tb-2025-06-30-")
    assert _lines(firm, cref, first) == {n: D(v) for (name, _, v) in TB_JUNE
                                         for n in [name.rsplit("(", 1)[1].rstrip(")")]}
    # a month on: the balance sheet accounts move by the difference, July's revenue and expenses are the year's (a
    # new year from July 1), and last year's profit (13,120.00) is in retained earnings already: nothing for it
    ref2 = _import(firm, cref, _xero_tb("31 July 2025", TB_JULY))
    assert _read(firm, ref2)["status"] == "confirming"
    rec = _confirm(firm, ref2)
    assert (rec["status"], rec["entries"]) == ("imported", 1)
    second = _entries(firm, cref)[1]
    assert _lines(firm, cref, second) == {"090": D("550.00"), "610": D("1200.00"), "800": D("250.00"),
                                          "820": D("-410.00"), "200": D("-8600.00"), "469": D("1500.00"),
                                          "485": D("410.00"), "477": D("5100.00")}
    # the same trial balance again: the books agree with it already, so there is nothing to post
    rec = _confirm(firm, _import(firm, cref, _xero_tb("31 July 2025", TB_JULY)))
    assert (rec["status"], rec["entries"]) == ("imported", 0) and len(_entries(firm, cref)) == 2
    # a transaction on or before a trial balance imported is refused: the books to that day came with it
    xero_journal = ("Journal Report\nTidewater Studio Ltd.\n\nDate,Account,Debit,Credit,Description\n"
                    "15 Jul 2025,Rent (469),1500.00,,July rent\n15 Jul 2025,Business Bank Account (090),,1500.00,"
                    "July rent\n")
    rec = _read(firm, _import(firm, cref, xero_journal))
    assert rec["status"] == "refused" and "on or before the trial balance of 2025-07-31" in rec["problems"]


def test_an_unbalanced_trial_balance_or_one_of_no_day_is_refused(firm):
    imp = _imp(firm)
    tb = _xero_tb("30 June 2025", TB_JUNE).replace("14250.00", "14200.00", 1)
    got = imp.read_books(tb.encode(), {})
    assert any("does not balance" in p for p in got["problems"]), got["problems"]
    no_day = _xero_tb("30 June 2025", TB_JUNE).replace("As at 30 June 2025", "")
    got = imp.read_books(no_day.encode(), {})
    assert any("say the day" in p for p in got["problems"])
    assert imp.read_books(no_day.encode(), {"as_of": "2025-06-30"})["problems"] == []


# ---------------------------------------------------------------------------------------------------- Sage 50
SAGE_CHART = """Account Number,Account Description,Type
1000,CURRENT ASSETS,H
1060,Chequing Bank Account,A
1200,Accounts Receivable,A
1299,Total Current Assets,T
2000,CURRENT LIABILITIES,H
2100,Accounts Payable,G
2650,GST/HST Charged on Sales,A
3560,Owner's Capital,G
3600,Current Earnings,X
4020,Service Revenue,G
5300,Repairs & Maintenance,G
5320,Fuel,G
"""

SAGE_JOURNAL = """General Journal
"From 07/01/2025 To 07/31/2025"

Date,Source #,Comment,Account Number,Account Description,Debits,Credits
07/02/2025,INV-88,Furnace service,1200,Accounts Receivable,565.00,
07/02/2025,INV-88,Furnace service,4020,Service Revenue,,500.00
07/02/2025,INV-88,Furnace service,2650,GST/HST Charged on Sales,,65.00
07/20/2025,CHQ-301,Van fuel,5320,Fuel,84.00,
07/20/2025,CHQ-301,Van fuel,1060,Chequing Bank Account,,84.00
"""


def test_a_sage_chart_skips_its_headings_and_totals_and_a_sole_proprietor_is_given_no_gifi_code(firm):
    cref = _client(firm, "Ridge Heating", business_type="sole-proprietor", kept="sage-50", fye="12-31")
    ref = _import(firm, cref, SAGE_CHART)
    rec = _read(firm, ref)
    assert (rec["status"], rec["software"], rec["report"]) == ("confirming", "sage-50", "chart")
    assert [(r["number"], r["kind"], r["group"], r.get("gifi")) for r in rec["map"]] == [
        ("1060", "asset", "cash", None), ("1200", "asset", "receivables", None),
        ("2100", "liability", "payables", None), ("2650", "liability", "sales-tax", None),
        ("3560", "equity", "owner-capital", None), ("4020", "revenue", "revenue", None),
        ("5300", "expense", "operating", None), ("5320", "expense", "operating", None)]
    _confirm(firm, ref)
    ref = _import(firm, cref, SAGE_JOURNAL)
    rec = _confirm(firm, ref)
    assert (rec["status"], rec["entries"]) == ("imported", 2)
    first, second = _entries(firm, cref)
    assert first["description"] == "INV-88 · Furnace service"
    assert _lines(firm, cref, first) == {"1200": D("565.00"), "4020": D("-500.00"), "2650": D("-65.00")}
    assert _lines(firm, cref, second) == {"5320": D("84.00"), "1060": D("-84.00")}


# -------------------------------------------------------------------------------------------- what is refused
def test_a_transaction_in_a_closed_month_is_refused_until_it_is_reopened(firm):
    cref = _client(firm)
    _confirm(firm, _import(firm, cref, QBO_CHART))
    firm.create_record(IMPORTER, "PeriodClose", {"client": cref, "period_from": "2025-07-01",
                                                 "through": "2025-07-31", "status": "closed"})
    rec = _read(firm, _import(firm, cref, QBO_JOURNAL))
    assert rec["status"] == "refused" and "in a closed month: reopen it first" in rec["problems"]
    assert _entries(firm, cref) == []


def test_an_import_with_any_row_refused_writes_nothing(firm):
    cref = _client(firm)
    other = _client(firm, "Other Co. Ltd.")
    _confirm(firm, _import(firm, other, QBO_CHART))
    theirs = next(iter(_accounts(firm, other).values()))
    ref = _import(firm, cref, QBO_CHART)
    rows = _read(firm, ref)["map"]
    rows[3] = {**rows[3], "account": f"Account/{theirs['id']}", "how": "known"}
    firm.update_record(firm.member("colleen"), ref, {"map": rows})
    rec = _confirm(firm, ref)
    assert rec["status"] == "refused" and "is not an account of this client's" in rec["problems"]
    assert _accounts(firm, cref) == {}
    # put right (the row is new again, but numbered as one the client has, made by hand meanwhile)
    firm.create_record(firm.member("colleen"), "Account", {"client": cref, "number": "1010", "name": "Petty cash",
                                                          "kind": "asset", "group": "cash", "status": "active"})
    rows[3] = {k: v for k, v in rows[3].items() if k != "account"} | {"how": "new"}
    firm.update_record(firm.member("colleen"), ref, {"map": rows})
    firm.move_record(firm.member("colleen"), ref, "received")
    run_all_local(firm, log=quiet)
    rows = _read(firm, ref)["map"]
    # read again, the map is made again: 1010 is taken, so the bank account is numbered after it
    assert rows[0]["number"] == "1020"
    assert _confirm(firm, ref)["status"] == "imported"
    assert len(_accounts(firm, cref)) == 13


# ---------------------------------------------------------------------------------------------------- export
def test_the_firm_s_entries_go_out_as_a_file_their_software_imports(firm):
    cref = _client(firm)
    _confirm(firm, _import(firm, cref, QBO_CHART))
    _confirm(firm, _import(firm, cref, QBO_JOURNAL))
    accts = _accounts(firm, cref)
    # an accrual the firm makes by hand, to an account their software has, and to one made here
    acc = firm.create_record(firm.member("colleen"), "Account", {
        "client": cref, "number": "2040", "name": "Accrued liabilities", "kind": "liability", "group": "payables",
        "status": "active"})
    lines = [{"account": f"Account/{accts['5010']['id']}", "debit": D("1500.00")},
             {"account": f"Account/{acc['id']}", "credit": D("1500.00")}]
    je = "JournalEntry/" + firm.create_record(firm.member("colleen"), "JournalEntry", {
        "client": cref, "date": "2025-07-31", "kind": "entry", "source": "hand", "status": "draft",
        "description": "July rent accrued", "lines": lines})["id"]
    run_all_local(firm, log=quiet)
    assert _read(firm, je)["status"] == "posted"
    for software, header, row in (
            ("quickbooks-online", "JournalNo,JournalDate,AccountName,Debits,Credits,Description,Name",
             "JE-2025-0004,31/07/2025,Rent Expense,1500.00,,July rent accrued,"),
            ("xero", "*Narration,*Date,Description,*AccountCode,*TaxRate,*Amount",
             "JE-2025-0004 July rent accrued,31/07/2025,July rent accrued,5010,Tax Exempt,1500.00")):
        ref = "BooksExport/" + firm.create_record(firm.member("colleen"), "BooksExport", {
            "client": cref, "software": software, "period_from": "2025-07-01", "through": "2025-07-31",
            "status": "asked"})["id"]
        run_all_local(firm, log=quiet)
        rec = _read(firm, ref)
        assert (rec["status"], rec["entries"]) == ("made", 1)
        text = _file_text(firm, rec["file"]).splitlines()
        assert text[0] == header and text[1] == row, text
        assert len(text) == 3  # the imported entries are theirs already
        assert "2040 Accrued liabilities" in rec["unknown"]


# ------------------------------------------------------------------------------------------- reading, in code
def test_amounts_dates_and_their_account_names_are_read_as_their_software_writes_them(firm):
    imp = _imp(firm)
    assert [imp.amount(c) for c in ("$1,234.50", "(12.00)", "-3", "CA$7.10", "", "-")] == [
        D("1234.50"), D("-12.00"), D("-3.00"), D("7.10"), None, None]
    with pytest.raises(ValueError):
        imp.amount("1.005")
    with pytest.raises(ValueError):
        imp.amount("abc")
    assert imp.date_reads("2025-07-03") == date(2025, 7, 3)
    assert imp.date_reads("03/07/2025") == (date(2025, 7, 3), date(2025, 3, 7))
    assert imp.date_reads("31 Jan 2025") == date(2025, 1, 31) == imp.date_reads("Jan 31, 2025")
    assert imp.their_account("Sales (200)") == ("200", "Sales", "Sales")
    assert imp.their_account("1010 Chequing") == ("1010", "Chequing", "Chequing")
    assert imp.their_account("Office Expenses:Software") == ("", "Software", "Office Expenses:Software")
    assert imp.their_account("Fuel", "5320") == ("5320", "Fuel", "Fuel")


def test_an_account_s_type_gives_its_kind_and_its_detail_only_a_finer_group_of_that_kind(firm):
    imp = _imp(firm)
    assert imp.kind_of_type("Expenses · Bank Charges") == ("expense", "operating")
    assert imp.kind_of_type("Other Current Assets · Prepaid Expenses") == ("asset", "prepaid")
    assert imp.kind_of_type("CURRLIAB") == ("liability", "other-liabilities")
    assert imp.kind_of_type("G", "5320") == ("expense", None)
    got = {a["name"]: imp.propose(a["name"], a["type"], a["number"], True)
           for a in imp.read_books(firm.pack.module.DEMO_CHEN_CHART.encode(), {})["accounts"].values()}
    assert {k: (v["kind"], v["group"], v["gifi"]) for k, v in got.items() if k in (
        "Bank Charges", "Due to Shareholder", "Legal & Professional Fees")} == {
        "Bank Charges": ("expense", "operating", 8715), "Due to Shareholder": ("liability", "shareholder-loan", 2781),
        "Legal & Professional Fees": ("expense", "operating", 8861)}


def test_every_gifi_code_proposed_is_one_an_account_is_given_in_its_kind_s_range(firm):
    imp, gifi = _imp(firm), firm.pack.module.lib.gifi
    for kind, rules in imp.GIFI_BY_NAME.items():
        for _, code in rules:
            assert code is None or (code in gifi.CODES and gifi.in_range(code, kind)), (kind, code)
    for group, code in imp.GIFI_BY_GROUP.items():
        assert code in gifi.CODES and gifi.in_range(code, imp.GROUP_KIND[group]), (group, code)
    for code in (1681, 1775, 1743, 1741, 8360, 9110):  # accumulated amortization, sub-contracts
        assert code in gifi.CODES


def test_the_account_map_guard_keeps_each_account_of_its_kind_and_each_code_in_range(firm):
    imp = _imp(firm)
    read = {"corporation": True, "to_map": [
        {"n": 1, "their": "RBC Chequing", "kind": "asset", "group": "cash", "gifi": 1002},
        {"n": 2, "their": "Sales", "kind": "revenue", "group": "revenue", "gifi": 8000},
        {"n": 3, "their": "Fuel", "group": "operating", "gifi": 9224}]}
    ctx = {"context": {"read": read}, "by": {"kind": "agent", "id": "bookkeeping-agent"}}
    ok = ["1: cash 1002 (bank account)", "2: revenue 8000 (sales)", "3: operating 9224 (fuel)"]
    assert imp.guard_account_map({"accounts": ok}, ctx) == []

    def said(lines, c=ctx):
        return "\n".join(imp.guard_account_map({"accounts": lines}, c))

    assert "put it under cash" in said(["1: operating 9270 (bank)", *ok[1:]])
    assert "is not a code for an asset" in said(["1: cash 8000 (bank)", *ok[1:]])
    assert "is not a GIFI code an account is given here" in said(["1: cash 1003 (bank)", *ok[1:]])
    assert "row 3 is not mapped" in said(ok[:2])
    assert "row 4 is not a new account" in said([*ok, "4: operating - (x)"])
    assert "'shiny' is not a group" in said(["1: shiny 1002 (bank)", *ok[1:]])
    assert "write no amounts" in said([*ok[:2], "3: operating 9224 (fuel $84.00)"])
    assert "write no account or card numbers" in said([*ok[:2], "3: operating 9224 (card 45201234)"])
    sole = {"context": {"read": {**read, "corporation": False}}, "by": ctx["by"]}
    assert "the client is not a corporation" in said(ok, sole)
    assert imp.guard_account_map({"accounts": ["1: cash - (bank)", "2: revenue - (sales)", "3: operating -"]},
                                 sole) == []


def test_the_1_18_upgrade_proposes_the_account_map_skill_for_the_bookkeeping_agent(firm):
    mod = firm.pack.module
    row = firm.db.members.get("bookkeeping-agent")
    firm.db.members.set("bookkeeping-agent", {"profile": {**row["profile"], "skills": []}})
    assert mod.upgrade_bookkeeping_agent_maps_accounts(firm, firm.member("anne")) == {"profiles_proposed": 1}
    waiting = firm.agent_profile_proposal("bookkeeping-agent")["profile"]
    assert "account-map" in waiting["skills"]
