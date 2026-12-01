"""Accounting office 1.19: what the firm reports from a client's books.

At a client's year end their trial balance is kept (year-end): code drafts the year's amortization from the fixed-asset
register, each entry for a manager's approval; the bookkeeper sends the year for review once its entries are posted
(and, for books kept here, its last month closed); a manager or partner who did not prepare it makes it final, signed.
From it: the financial statements (ASPE: balance sheet, income statement, retained earnings, cash flows; the notes'
words drafted by the agent, every figure code's), signed by a partner and approved by the client on the portal; and,
for a corporation the firm does the T2 for, the tax figures (GIFI Schedules 100 and 125, Schedules 1 and 8) for keying
into certified software. Each month closed brings its management report (when the engagement says so) and, at the end
of each filing period, the GST/HST return's lines. Every amount here is worked out by hand from the entries below."""

from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from conftest import quiet
from test_accounting_office import IMPORTER, _accept, _engagement, _sign
from test_accounting_office import firm  # noqa: F401 - firm is a fixture: the accounting firm's hub
from test_document_intake import _read, _send
from test_ledger import APPROVE, CLOSE, RECONCILED, RUN, _acct, _month_csv, _no, _one
from nova import views as viewmod
from nova.agents.runner import run_all_local

D = Decimal
FINAL = "I reviewed the year's trial balance and make it final"
FS_SIGN = "I reviewed these financial statements and they are ready for the client"
T2_SIGN = "I reviewed these tax figures and they are ready to key in"
GST_SIGN = "I reviewed this GST/HST return and it is ready to file"


@pytest.fixture(autouse=True)
def _pinned_clock(firm):
    """The practice's clock stands on a fixed day in November 2026, so the months and years these tests name do not
    move with the calendar."""
    firm.engine.now = lambda: datetime(2026, 11, 20, 9, 0)


def _reports(firm):
    return firm.pack.module.lib.reports


def _client(firm, name, *, services, kept="here", fye="12-31", **eng):
    """A corporation the firm keeps books for: its bookkeeping engagement (``eng``: what else it says) accepted, sent
    and signed on the portal."""
    year = firm.engine.now().year
    c = firm.create_record(firm.member("sophie"), "Business", {
        "name": name, "email": "office@client.example", "business_type": "ccpc", "fiscal_year_end": fye,
        "services": services, "partner_in_charge": "anne"})
    cref = f"Business/{c['id']}"
    e = firm.create_record(firm.member("sophie"), "Engagement", {
        "client": cref, "client_name": name, "service": "bookkeeping", "year": year, "fee": 3600,
        "status": "acceptance", "books_kept": kept, **eng})
    _accept(firm, f"Engagement/{e['id']}")
    _sign(firm, cref, _engagement(firm, cref, year))
    run_all_local(firm, log=quiet)
    return cref


def _post(firm, cref, day, lines, words="By hand"):
    """An entry the bookkeeper makes by hand, dated ``day``, checked and posted: ``lines`` are ``(account number,
    debit, credit)``."""
    rows = [{"account": _acct(firm, cref, n), **({"debit": D(dr)} if dr else {}), **({"credit": D(cr)} if cr else {})}
            for n, dr, cr in lines]
    ref = "JournalEntry/" + firm.create_record(firm.member("colleen"), "JournalEntry", {
        "client": cref, "date": day.isoformat(), "kind": "entry", "source": "hand", "status": "draft",
        "description": words, "lines": rows})["id"]
    run_all_local(firm, log=quiet)
    assert _read(firm, ref)["status"] == "posted"
    return ref


def _line(fs, statement, label):
    """A kept statement line's amounts (this year's, last year's), by its statement and words."""
    got = [ln for ln in fs["statement_lines"] if ln["statement"] == statement and ln["label"] == label]
    assert len(got) == 1, (statement, label, [ln["label"] for ln in fs["statement_lines"]
                                              if ln["statement"] == statement])
    return got[0]["current"], got[0]["prior"]


def _subjects(firm, cref):
    return [c["subject"] for c in firm.records.search("Communication", subject=cref, limit=None)]


# ------------------------------------------------------------------------------------- a year end, and from it
def _print_shop(firm):
    """A print shop's two years, kept in their own software (no month is closed here), the entries keyed in:

    * 2024: $100 of shares; $20,000 of sales, $12,000 of rent, both paid: net income $8,000, $8,100 in the bank;
    * 2025: $30,000 of sales on account with $4,500 of HST, $30,000 of it collected; a $12,000 press, paid for by the
      shareholder (owed to them); $4,000 of paper on account with $600 of HST, paid; a $400 client dinner and
      $6,000 of rent, paid. Before amortization: net income $19,600, $27,100 in the bank."""
    cref = _client(firm, "Lighthouse Print Shop Ltd.", services=["bookkeeping", "t2"], kept="quickbooks-online")
    led = firm.pack.module.lib.ledger
    assert led.copy_chart(firm, IMPORTER, cref, RUN)  # their chart, mapped to the hub's
    firm.create_record(firm.member("colleen"), "Account", {
        "client": cref, "number": "1010", "name": "Bank", "kind": "asset", "group": "cash", "gifi": 1001,
        "status": "active"})
    for day, lines in [
            (date(2024, 1, 2), [("1010", "100", None), ("3000", None, "100")]),
            (date(2024, 6, 30), [("1010", "20000", None), ("4000", None, "20000")]),
            (date(2024, 6, 30), [("5200", "12000", None), ("1010", None, "12000")]),
            (date(2025, 3, 31), [("1060", "34500", None), ("4000", None, "30000"), ("2200", None, "4500")]),
            (date(2025, 4, 30), [("1010", "30000", None), ("1060", None, "30000")]),
            (date(2025, 3, 15), [("1740", "12000", None), ("2300", None, "12000")]),
            (date(2025, 5, 31), [("5000", "4000", None), ("2200", "600", None), ("2100", None, "4600")]),
            (date(2025, 6, 30), [("2100", "4600", None), ("1010", None, "4600")]),
            (date(2025, 7, 15), [("5110", "400", None), ("1010", None, "400")]),
            (date(2025, 9, 30), [("5200", "6000", None), ("1010", None, "6000")])]:
        _post(firm, cref, day, lines)
    firm.create_record(firm.member("colleen"), "FixedAsset", {
        "client": cref, "name": "Offset press", "asset_account": _acct(firm, cref, "1740"),
        "acquired_on": "2025-03-15", "cost": D("12000"), "cca_class": "8", "method": "straight-line",
        "life_years": D("10")})
    return cref


def test_a_year_is_adjusted_made_final_and_its_statements_and_tax_figures_are_worked_out_from_it(firm):
    rep = _reports(firm)
    colleen, rob, anne = firm.member("colleen"), firm.member("rob"), firm.member("anne")
    cref = _print_shop(firm)
    # the bookkeeper opens the year's trial balance: code drafts the press's amortization (ten months of a ten-year
    # life: $1,000), for a manager's approval, and the year waits for it
    tb_ref = "TrialBalance/" + firm.create_record(colleen, "TrialBalance", {
        "client": cref, "as_of": "2025-12-31", "year_from": "2025-01-01", "status": "adjusting"})["id"]
    run_all_local(firm, log=quiet)
    tb = _read(firm, tb_ref)
    aref, amort = _one(firm, "JournalEntry", cref, kind="adjusting")
    assert (amort["status"], amort["date"], amort["source"]) == ("approval", "2025-12-31", "code")
    accts = {f"Account/{a['id']}": a["number"] for a in firm.records.search("Account", subject=cref, limit=None)}
    assert [(accts[firm.pack.module._ref(ln["account"])], ln.get("debit"), ln.get("credit"))
            for ln in amort["lines"]] == [("5900", D("1000.00"), None), ("1741", None, D("1000.00"))]
    assert "Offset press: $1,000.00 of amortization drafted" in tb["adjustments"]
    assert tb["entries_waiting"] == 1 and "not posted yet" in tb["problems"]
    # sent for review now, it comes back, saying why
    firm.move_record(colleen, tb_ref, "taking")
    run_all_local(firm, log=quiet)
    assert _read(firm, tb_ref)["status"] == "adjusting"
    # approved: the year is worked out again
    firm.move_record(rob, aref, "posted", signature=APPROVE)
    run_all_local(firm, log=quiet)
    tb = _read(firm, tb_ref)
    assert (tb.get("problems"), tb["entries_waiting"]) == (None, 0)
    assert (tb["debits"], tb["credits"], tb["net_income"], tb["prior_net_income"], tb["carried"]) == (
        D("55000.00"), D("55000.00"), D("18600.00"), D("8000.00"), D("8000.00"))
    rows = {r["number"]: (r["debit"], r["credit"], r["prior_debit"], r["prior_credit"]) for r in tb["rows"]}
    assert rows == {
        "1010": (D("27100.00"), None, D("8100.00"), None), "1060": (D("4500.00"), None, None, None),
        "1740": (D("12000.00"), None, None, None), "1741": (None, D("1000.00"), None, None),
        "2200": (None, D("3900.00"), None, None), "2300": (None, D("12000.00"), None, None),
        "3000": (None, D("100.00"), None, D("100.00")), "3100": (None, D("8000.00"), None, None),
        "4000": (None, D("30000.00"), None, D("20000.00")), "5000": (D("4000.00"), None, None, None),
        "5110": (D("400.00"), None, None, None), "5200": (D("6000.00"), None, D("12000.00"), None),
        "5900": (D("1000.00"), None, None, None)}
    # sent, checked, and made final by a manager who did not prepare it
    firm.move_record(colleen, tb_ref, "taking")
    run_all_local(firm, log=quiet)
    tb = _read(firm, tb_ref)
    assert (tb["status"], tb["prepared_by"]) == ("review", "colleen")
    firm.move_record(rob, tb_ref, "final", signature=FINAL)
    run_all_local(firm, log=quiet)
    tb = _read(firm, tb_ref)
    assert (tb["status"], tb["approved_by"]) == ("final", "rob")
    with _no("is final"):
        firm.update_record(colleen, tb_ref, {**tb, "note": "Changed"})

    # the financial statements, from the final trial balance they pin
    fs_ref, fs = _one(firm, "FinancialStatements", cref)
    assert (fs["status"], fs["basis"], fs["books_by"], fs.get("problems")) == ("review", "aspe", "colleen", None)
    assert firm.pack.module._ref(fs["trial_balance"]) == tb_ref
    assert (fs["net_income"], fs["total_assets"], fs["total_liabilities"], fs["total_equity"]) == (
        D("18600.00"), D("42600.00"), D("15900.00"), D("26700.00"))
    assert _line(fs, "income", "Total revenue") == (D("30000.00"), D("20000.00"))
    assert _line(fs, "income", "Gross profit") == (D("26000.00"), D("20000.00"))
    assert _line(fs, "income", "Total operating expenses") == (D("7400.00"), D("12000.00"))
    assert _line(fs, "income", "Net income") == (D("18600.00"), D("8000.00"))
    assert _line(fs, "balance", "Total current assets") == (D("31600.00"), D("8100.00"))
    assert _line(fs, "balance", "Capital assets, net") == (D("11000.00"), D("0.00"))
    assert _line(fs, "balance", "Total assets") == (D("42600.00"), D("8100.00"))
    assert _line(fs, "balance", "Retained earnings") == (D("26600.00"), D("8000.00"))
    assert _line(fs, "balance", "Total liabilities and equity") == (D("42600.00"), D("8100.00"))
    assert [(ln["label"], ln["current"], ln["prior"]) for ln in fs["statement_lines"]
            if ln["statement"] == "equity"] == [
        ("Retained earnings, beginning of year", D("8000.00"), D("0.00")),
        ("Net income", D("18600.00"), D("8000.00")),
        ("Dividends and other changes", D("0.00"), D("0.00")),
        ("Retained earnings, end of year", D("26600.00"), D("8000.00"))]
    assert [(ln["section"], ln["label"], ln["current"]) for ln in fs["statement_lines"]
            if ln["statement"] == "cash"] == [
        ("Operating activities", "Net income", D("18600.00")),
        ("Operating activities", "Amortization", D("1000.00")),
        ("Operating activities", "Change in accounts receivable", D("-4500.00")),
        ("Operating activities", "Change in GST/HST", D("3900.00")),
        ("Operating activities", "Cash from operating activities", D("19000.00")),
        ("Investing activities", "Capital assets bought, net of disposals", D("-12000.00")),
        ("Investing activities", "Cash from investing activities", D("-12000.00")),
        ("Financing activities", "Change in due to shareholder", D("12000.00")),
        ("Financing activities", "Cash from financing activities", D("12000.00")),
        ("Cash", "Change in cash", D("19000.00")), ("Cash", "Cash, beginning of year", D("8100.00")),
        ("Cash", "Cash, end of year", D("27100.00"))]
    # the notes' words are the agent's (standing in here); their figures, and the PDF, code's
    assert "Canadian-controlled private corporation" in fs["notes"] and fs["statements_pdf"]
    assert "12,000" in fs["notes"]  # the capital assets note: the press at cost
    # a partner signs them and they go to the client, who approves them on the portal
    firm.move_record(anne, fs_ref, "with-client", signature=FS_SIGN)
    run_all_local(firm, log=quiet)
    assert _read(firm, fs_ref)["status"] == "with-client"
    assert "Your financial statements for the year ended December 31, 2025" in _subjects(firm, cref)
    _sign(firm, cref, fs_ref)
    run_all_local(firm, log=quiet)
    fs = _read(firm, fs_ref)
    assert (fs["status"], fs["client_signed_how"]) == ("approved", "portal")

    # the T2's figures, for keying into certified software
    t2_ref, t2 = _one(firm, "T2Figures", cref)
    assert (t2["status"], t2["year"], t2.get("problems")) == ("review", 2025, None)
    assert {r["code"]: r["amount"] for r in t2["gifi_100"]} == {
        1001: D("27100.00"), 1060: D("4500.00"), 1740: D("12000.00"), 1741: D("-1000.00"), 2680: D("3900.00"),
        2780: D("12000.00"), 3500: D("100.00"), 3600: D("26600.00"), 1599: D("31600.00"), 2008: D("12000.00"),
        2009: D("-1000.00"), 2599: D("42600.00"), 3139: D("15900.00"), 3450: D("0.00"), 3499: D("15900.00"),
        3620: D("26700.00"), 3640: D("42600.00"), 3660: D("8000.00"), 3680: D("18600.00"), 3700: D("0.00"),
        3849: D("26600.00")}
    assert {r["code"]: r["amount"] for r in t2["gifi_125"]} == {
        8000: D("30000.00"), 8320: D("4000.00"), 8523: D("400.00"), 8670: D("1000.00"), 8910: D("6000.00"),
        8089: D("30000.00"), 8299: D("30000.00"), 8518: D("4000.00"), 8519: D("26000.00"), 9367: D("7400.00"),
        9368: D("11400.00"), 9369: D("18600.00"), 9970: D("18600.00"), 9999: D("18600.00")}
    assert [(r["line"], r["amount"]) for r in t2["schedule_1"]] == [
        ("A", D("18600.00")), ("104", D("1000.00")), ("121", D("200.00")), ("500", D("1200.00")),
        ("403", D("3600.00")), ("510", D("3600.00")), ("C", D("16200.00"))]
    # class 8, bought in the year: 30% under the accelerated investment incentive
    assert [(r["class"], r["opening"], r["additions"], r["base"], r["cca"], r["closing"])
            for r in t2["schedule_8"]] == [("8", D("0.00"), D("12000.00"), D("12000.00"), D("3600.00"),
                                            D("8400.00"))]
    assert (t2["net_income"], t2["net_income_for_tax"], t2["cca_total"]) == (D("18600.00"), D("16200.00"),
                                                                             D("3600.00"))
    assert t2["export_csv"] and t2["export_pdf"]
    firm.move_record(rob, t2_ref, "ready", signature=T2_SIGN)
    assert _read(firm, t2_ref)["approved_by"] == "rob"

    # the year's GST/HST, from the entries' GST/HST account
    gst = rep.sales_tax_lines(firm, cref, date(2025, 1, 1), date(2025, 12, 31))
    assert [(ln["line"], ln["amount"]) for ln in gst["lines"]] == [
        ("101", D("30000.00")), ("103", D("4500.00")), ("105", D("4500.00")), ("106", D("600.00")),
        ("108", D("600.00")), ("109", D("3900.00"))]
    assert (gst["flags"], gst.get("problems")) == ([], [])


def test_a_year_s_figures_and_tax_figures_say_what_stops_them(firm):
    rep = _reports(firm)
    cref = _print_shop(firm)
    # an entry not posted, and an amount on an account with no GIFI code
    draft = firm.create_record(firm.member("colleen"), "JournalEntry", {
        "client": cref, "date": "2025-12-31", "kind": "adjusting", "source": "hand", "status": "draft",
        "description": "Accrued audit fee", "lines": [{"account": _acct(firm, cref, "5180"), "debit": D("900")},
                                                      {"account": _acct(firm, cref, "2100"), "credit": D("900")}]})
    run_all_local(firm, log=quiet)
    got = rep.year_figures(firm, cref, date(2025, 12, 31))
    assert "1 entry dated by 2025-12-31 is not posted yet" in got["problems"]
    firm.move_record(firm.member("rob"), f"JournalEntry/{draft['id']}", "posted", signature=APPROVE)
    run_all_local(firm, log=quiet)
    assert rep.year_figures(firm, cref, date(2025, 12, 31))["problems"] is None
    rows = rep.year_figures(firm, cref, date(2025, 12, 31))["rows"]
    g = rep.gifi([{**r, "gifi": None} if r["number"] == "5180" else r for r in rows])
    assert g["missing"] == ["5180 Professional fees (no GIFI code)"]
    # a class with assets from before the year and no opening UCC; a year with no CCA rate on file
    s8 = rep.schedule_8(firm, cref, date(2026, 1, 1), date(2026, 12, 31), 2026, {}, None)
    assert any("no undepreciated capital cost at its start" in p for p in s8["problems"])
    s8 = rep.schedule_8(firm, cref, date(2026, 1, 1), date(2026, 12, 31), 2026, {"8": D("8400")}, None)
    assert s8["problems"] == ["Class 8: no CCA rate on file for 2026: add the year's federal TaxRate."]
    # last year's figures, ready, give this year's opening
    prior = {"schedule_8": [{"class": "8", "closing": D("8400.00")}]}
    s8 = rep.schedule_8(firm, cref, date(2025, 1, 1), date(2025, 12, 31), 2025, {}, prior)
    assert s8["rows"][0]["opening"] == D("8400.00") and s8["rows"][0]["cca"] == D("5280.00")


# ------------------------------------------------------------------------------- a month closed, and its reports
def test_a_closed_month_brings_its_management_report_and_the_quarter_s_gst_hst_return(firm):
    rep = _reports(firm)
    colleen, rob = firm.member("colleen"), firm.member("rob")
    # a bakery whose year ends with November, with monthly reports and quarterly GST/HST
    cref = _client(firm, "Harbourview Bakery Ltd.", services=["bookkeeping", "gst-hst"], fye="11-30",
                   management_reports=True, filing_frequency="quarterly")
    frm = firm.engine.now().date().replace(day=1)
    through = (frm + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    first = datetime(through.year, through.month, through.day, 9, 5) + timedelta(days=1)
    assert (frm, through) == (date(2026, 11, 1), date(2026, 11, 30))
    # September's catering invoice with its HST, October's flour on account; the year's sales budget
    _post(firm, cref, date(2026, 9, 15), [("1060", "1150", None), ("4000", None, "1000"), ("2200", None, "150")])
    _post(firm, cref, date(2026, 10, 15), [("5000", "200", None), ("2200", "30", None), ("2100", None, "230")])
    firm.create_record(rob, "Budget", {"client": cref, "year_end": "2026-11-30",
                                       "lines": [{"account": _acct(firm, cref, "4000"), "annual": D("24000")}]})
    # November's statement, then the month's close (the year's trial balance opens with it: November ends the year)
    _send(firm, cref, _month_csv(frm, through), "td.csv", "text/csv")
    run_all_local(firm, log=quiet)
    firm.engine.tick(now=first)
    run_all_local(firm, log=quiet)
    cl, _ = _one(firm, "PeriodClose", cref)
    tb_ref, tb = _one(firm, "TrialBalance", cref)
    assert (tb["as_of"], tb["year_from"], tb["status"]) == ("2026-11-30", "2025-12-01", "adjusting")
    # the year is not taken before its last month is closed
    firm.move_record(colleen, tb_ref, "taking")
    run_all_local(firm, log=quiet)
    tb = _read(firm, tb_ref)
    assert tb["status"] == "adjusting" and "The books are not closed through 2026-11-30" in tb["problems"]
    assert not firm.records.search("ManagementReport", subject=cref, limit=None)
    oref, _ = _one(firm, "JournalEntry", cref, kind="opening")
    firm.move_record(rob, oref, "posted", signature=APPROVE)
    run_all_local(firm, log=quiet)
    rec_ref, _ = _one(firm, "BankReconciliation", cref)
    firm.move_record(colleen, rec_ref, "reconciled", signature=RECONCILED)
    firm.move_record(colleen, cl, "review")
    run_all_local(firm, log=quiet)
    firm.move_record(rob, cl, "closed", signature=CLOSE)
    run_all_local(firm, log=quiet)

    # the month's report: its figures code's, its commentary the agent's (standing in here), with no figure in it
    mref, mr = _one(firm, "ManagementReport", cref)
    assert (mr["status"], mr["period_from"], mr["through"]) == ("review", "2026-11-01", "2026-11-30")
    assert (mr["revenue"], mr["expenses"], mr["net_income"], mr["ytd_net_income"], mr["cash"]) == (
        D("2150.00"), D("1517.35"), D("632.65"), D("1432.65"), D("1832.65"))
    lines = {ln["name"]: (ln["this_month"], ln["last_month"], ln["ytd"], ln["budget_ytd"]) for ln in mr["lines"]}
    assert lines["Sales"] == (D("2150.00"), D("0.00"), D("3150.00"), D("24000.00"))
    assert lines["Purchases and supplies"] == (D("612.40"), D("200.00"), D("812.40"), None)
    assert mr["flags"].splitlines() == [
        "Sales: $2,150.00 this month, up $2,150.00 on last month",
        "Sales: $3,150.00 for the year so far, under its budget to date by $20,850.00",
        "Salaries and wages: $900.00 this month, up $900.00 on last month"]
    assert mr["commentary"] == ("The month made a profit, more than last month. Sales was higher than last month. "
                                "Sales is under its budget for the year so far. Salaries and wages was higher than "
                                "last month.")
    assert mr["commentary_by"] == "bookkeeping-agent" and mr["report_pdf"]
    firm.move_record(rob, mref, "sent")
    run_all_local(firm, log=quiet)
    assert _read(firm, mref)["status"] == "sent"
    assert "Your management report for November 2026" in _subjects(firm, cref)

    # the quarter's GST/HST return: September to November, the opening balance not in it
    gref, gst = _one(firm, "SalesTaxReturn", cref)
    assert (gst["status"], gst["period_from"], gst["through"], gst["frequency"]) == (
        "review", "2026-09-01", "2026-11-30", "quarterly")
    assert [(ln["line"], ln["amount"]) for ln in gst["lines"]] == [
        ("101", D("3150.00")), ("103", D("150.00")), ("105", D("150.00")), ("106", D("30.00")),
        ("108", D("30.00")), ("109", D("120.00"))]
    assert (gst["net_tax"], gst.get("problems")) == (D("120.00"), None)
    firm.move_record(rob, gref, "ready", signature=GST_SIGN)
    with _no("CRA confirmation number"):
        firm.move_record(colleen, gref, "filed", {"filed_on": "2026-12-10"})
    firm.move_record(colleen, gref, "filed", {"confirmation": "CONF-48213", "filed_on": "2026-12-10"})
    assert _read(firm, gref)["filed_by"] == "colleen"

    # closed, the year is taken: its figures from December 2025 to November 2026
    firm.move_record(colleen, tb_ref, "taking")
    run_all_local(firm, log=quiet)
    tb = _read(firm, tb_ref)
    assert (tb["status"], tb.get("problems"), tb["net_income"]) == ("review", None, D("1432.65"))
    assert tb["debits"] == tb["credits"]
    # the client's reports, over the quarter: what moved, by group (credits less debits; the opening balance not)
    v = firm.view("client-reports")
    ctx = viewmod.context(firm, rob, v, cref, "2026-09-01", "2026-11-30")
    moved, by_month, cash, mrs, gsts, tbs, fss, t2s = viewmod.compute(firm, rob, v, ctx)
    assert moved["counts"] == {
        "Cash and bank": D("-632.65"), "Accounts receivable": D("-1150.00"), "GST/HST": D("120.00"),
        "Accounts payable and accrued liabilities": D("230.00"), "Revenue": D("3150.00"),
        "Cost of sales": D("-812.40"), "Operating expenses": D("-904.95")}
    assert mrs["total"] == gsts["total"] == tbs["total"] == 1 and fss["total"] == t2s["total"] == 0
    # nothing new falls due when the month is looked at again
    assert rep.month_figures(firm, cref, frm, through)["net_income"] == D("632.65")


def test_a_month_s_figures_with_no_budget_say_so(firm):
    rep = _reports(firm)
    cref = _client(firm, "Ferry Street Café Ltd.", services=["bookkeeping"], fye="12-31")
    _post(firm, cref, date(2026, 11, 3), [("1060", "800", None), ("4000", None, "800")])
    got = rep.month_figures(firm, cref, date(2026, 11, 1), date(2026, 11, 30))
    assert got["for_commentary"] == ["The month made a profit", "Sales was higher than last month",
                                     "There is no budget for the year"]
    assert got["flags"] == ["Sales: $800.00 this month, up $800.00 on last month"]


# ------------------------------------------------------------------------------------------- the agents' words
def test_the_agent_s_words_carry_no_figure_and_its_standins_draft_only_words(firm):
    rep = _reports(firm)
    ok = rep.standin_statement_notes({"context": {"figure": {"for_notes": {"corporation": True}}}})
    assert rep.guard_statement_notes(ok, None) == []
    assert any("has a digit in it" in p for p in rep.guard_statement_notes(
        {"nature": "Incorporated in 2019, the company bakes bread.", "revenue": ok["revenue"]}, None))
    assert any("keep it to 600" in p for p in rep.guard_statement_notes({"nature": "a" * 601, "revenue": "b"}, None))
    shop = {"context": {"figure": {"for_notes": {"client": "Lighthouse Print Shop Ltd."}}}}
    assert rep.guard_statement_notes(ok, shop) == []
    assert rep.guard_statement_notes({"nature": "Lighthouse Print Shop is a printer.", "revenue": ok["revenue"]},
                                     shop) == ['nature names the client: say "the company" (or "the business") instead']
    assert any("SIN or business number" in p for p in rep.guard_management_commentary(
        {"commentary": "Remit under 123456789 RT0001."}, None))
    assert rep.standin_statement_notes({"context": {}})["escalate"]
    assert rep.standin_management_commentary({"context": {}})["escalate"]
    words = rep.standin_management_commentary({"context": {"figure": {"for_commentary": []}}})["commentary"]
    assert words == "The month was in line with last month and the budget." and not rep.guard_management_commentary(
        {"commentary": words}, None)


def test_accounting_1_19_proposes_the_report_words_to_a_bookkeeping_agent_without_them(firm):
    mod = firm.pack.module
    assert "1.19-bookkeeping-agent-reports" in mod.UPGRADES
    row = firm.db.members.get("bookkeeping-agent")
    assert {"statement-notes", "management-commentary"} <= set(row["profile"]["skills"])
    firm.db.members.set("bookkeeping-agent", {"profile": {**row["profile"], "skills": ["statement-categorise"]}})
    assert mod.upgrade_bookkeeping_agent_reports(firm, firm.member("anne")) == {"profiles_proposed": 1}
    waiting = firm.agent_profile_proposal("bookkeeping-agent")["profile"]
    assert waiting["skills"] == ["statement-categorise", "statement-notes", "management-commentary"]
    assert mod.upgrade_bookkeeping_agent_reports(firm, firm.member("anne")) == {"profiles_proposed": 0}
