"""A bank's PDF of a statement, read in code (the accounting-office pack's parse_pdf_statement): from the words printed
on its pages, set out in their columns, or from those its scanned pages were read as on the premises (a table of
markdown or HTML, or lines of words). Its lines are kept only when they take its opening balance to its closing one,
to the cent, through every balance it prints. A line's money in or out is its column, its mark (CR, a minus, brackets)
or, when it has neither, the one way its balances add up. A line's date without a year has the year the statement's
period gives it.

One that does not add up, or whose lines cannot be told apart, is not read: it is an unread statement of the account
and period it gives, the client is asked for the bank's export of it, and the return's schedules wait for that. The
export, when it comes, sets the unread one aside: its lines are the export's."""

from decimal import Decimal

from conftest import quiet
from test_accounting_office import _signed_up, _the_return
from test_accounting_office import firm  # noqa: F401 - firm is a fixture: the accounting firm's hub
from test_document_intake import _read, _send
from test_t1_books import OFX, _questions
from practicehub import filetext
from practicehub import pack as packmod
from practicehub.agents.runner import run_all_local

mod = packmod.load("accounting-office").module
D = Decimal


def _layout(*pages) -> bytes:
    """A PDF of pages of words each at its place (x, y, in points on a letter page), as a bank sets out its columns."""
    objs: list[bytes | None] = [None, None, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for items in pages:
        ops = []
        for x, y, t in items:
            t = t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops.append(f"BT /F1 8 Tf {x} {y} Td ({t}) Tj ET")
        content = "\n".join(ops).encode("cp1252")
        objs.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >>"
                    b" /Contents %d 0 R >>" % (len(objs)))
        kids.append(len(objs))
    objs[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objs[1] = b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % k for k in kids) + b"] /Count %d >>" % len(kids)
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    at = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, at)


def _right(x_end, y, t):
    """Words set to end at ``x_end``, as a bank sets its amounts (Helvetica 8's widths)."""
    w = sum(0.278 if c in ",. " else 0.333 if c in "-()" else 0.556 if c.isdigit() or c == "$" else 0.6 for c in t) * 8
    return (round(x_end - w, 1), y, t)


def _read_pdf(*pages, name="statement.pdf"):
    return mod.parse_pdf_statement(filetext.pdf_layout_pages(_layout(*pages)), name)


def _lines(got):
    return [(ln["date"], ln["amount"], ln["balance"], ln["description"]) for ln in got["lines"]]


RBC = [(40, 760, "Royal Bank of Canada"), (40, 748, "Your chequing account statement"),
       (40, 742, "Account number: 01234-5678901"),
       (40, 736, "Statement period: December 15, 2024 to January 14, 2025"),
       (40, 712, "Opening balance on December 15, 2024"), _right(560, 712, "$1,200.00"),
       (40, 690, "Date"), (90, 690, "Description"), _right(420, 690, "Withdrawals ($)"),
       _right(490, 690, "Deposits ($)"), _right(560, 690, "Balance ($)"),
       (40, 670, "18 Dec"), (90, 670, "Interac e-Transfer from J"), _right(490, 670, "500.00"),
       (90, 660, "e-Transfer fee"), _right(420, 660, "1.50"), _right(560, 660, "1,698.50"),
       (40, 640, "3 Jan"), (90, 640, "Staples #123"), _right(420, 640, "45.20"),
       (90, 630, "Stripe payout"), _right(490, 630, "2,150.00"), _right(560, 630, "3,803.30"),
       (40, 610, "Closing balance on January 14, 2025"), _right(560, 610, "$3,803.30")]
TD = [(40, 760, "TD Canada Trust"), (40, 748, "Business Chequing Account"), (40, 740, "Account No. 1234-5012345"),
      (40, 730, "Statement From - To DEC 31/24 - JAN 31/25"),
      (40, 700, "DESCRIPTION"), _right(330, 700, "WITHDRAWALS"), _right(410, 700, "DEPOSITS"), (430, 700, "DATE"),
      _right(560, 700, "BALANCE"),
      (40, 690, "BALANCE FORWARD"), (430, 690, "DEC31"), _right(560, 690, "1,000.00"),
      (40, 680, "STRIPE PAYOUT"), _right(410, 680, "1,250.00"), (430, 680, "JAN02"), _right(560, 680, "2,250.00"),
      (40, 670, "STAPLES #123"), _right(330, 670, "45.20"), (430, 670, "JAN03"),
      (40, 660, "BELL CANADA"), _right(330, 660, "112.87"), (430, 660, "JAN03"), _right(560, 660, "2,091.93"),
      (40, 650, "MONTHLY PLAN FEE"), _right(330, 650, "6.95"), (430, 650, "JAN31"), _right(560, 650, "2,084.98"),
      (40, 630, "Closing Balance"), _right(560, 630, "2,084.98")]
CARD = [(40, 760, "CIBC Aventura Visa Card"), (40, 748, "Card number 4500 XXXX XXXX 1234"),
        (40, 736, "Statement period: Dec 20, 2024 - Jan 19, 2025"),
        (40, 712, "Previous balance"), _right(300, 712, "$1,234.56"),
        (40, 702, "Payments & credits"), _right(300, 702, "-$525.00"),
        (40, 692, "Purchases & charges"), _right(300, 692, "$270.44"),
        (40, 682, "New balance"), _right(300, 682, "$980.00"),
        (340, 712, "Credit limit"), _right(560, 712, "$5,000.00"),
        (340, 702, "Minimum payment"), _right(560, 702, "$10.00"),
        (40, 660, "Trans date"), (100, 660, "Post date"), (160, 660, "Description"), _right(560, 660, "Amount ($)"),
        (40, 645, "Dec 23"), (100, 645, "Dec 24"), (160, 645, "TIM HORTONS #123 HALIFAX NS"), _right(560, 645, "4.56"),
        (40, 635, "Jan 5"), (100, 635, "Jan 6"), (160, 635, "PAYMENT - THANK YOU"), _right(560, 635, "500.00 CR"),
        (40, 625, "Jan 10"), (100, 625, "Jan 11"), (160, 625, "AMAZON.CA"), _right(560, 625, "265.88"),
        (160, 615, "USD 190.00 @ 1.399368"),
        (40, 605, "Jan 15"), (100, 605, "Jan 16"), (160, 605, "AMAZON.CA REFUND"), _right(560, 605, "-25.00"),
        (40, 585, "Total for 4500 XXXX XXXX 1234"), _right(560, 585, "$255.44")]
# What glm-ocr read of a scan of a CIBC statement, on the premises: each line's words, then its amounts below them,
# with no column to say which way its money went.
CIBC_SCAN = ("CIBC\nAccount 00123-4567890\nBusiness operating account\nStatement period Jan 1, 2025 to Jan 31, 2025\n\n"
             "Opening balance\n$2,000.00\n\nDate Description Withdrawals ($) Deposits ($) Balance ($)\n"
             "Jan 02 STRIPE PAYOUT\n1,250.00 3,250.00\nJan 03 STAPLES #123\n45.20 3,204.80\nJan 06 BELL CANADA\n"
             "112.87 3,091.93\nJan 09 E-TRANSFER FEE\n1.50 3,090.43\nJan 15 INTERAC E-TRANSFER J LEE\n"
             "500.00 3,590.43\nJan 20 CANADA POST\n18.36 3,572.07\nJan 28 MONTHLY FEE\n6.95 3,565.12\n\n"
             "Closing balance\n$3,565.12")
# What it read of a scan of an RBC statement whose date is printed once a day: two lines' words, then their amounts,
# run together.
RBC_SCAN = ("ROYAL BANK OF CANADA\nAccount number: 06702-5012345\nBusiness chequing statement\n"
            "From December 15, 2024 to January 14, 2025\n\nOpening balance on December 15, 2024\n$1,200.00\n\n"
            "Date Description Withdrawals ($) Deposits ($) Balance ($)\n18 Dec Interac e-Transfer from J Lee\n"
            "e-Transfer fee\n1.50 500.00 1,698.50\n03 Jan Staples #123\nStripe payout\n45.20\n2,150.00 3,803.30\n"
            "10 Jan Bell Canada\n112.87\n3,690.43\n\nClosing balance on January 14, 2025\n$3,690.43")
BMO = ("BMO Business Account\nAccount number 0000-1234-567\nStatement period: Feb 1, 2025 to Feb 28, 2025\n"
       "Opening balance $100.00\n\n")
BMO_MD = (BMO + "| Date | Description | Withdrawals | Deposits | Balance |\n|---|---|---|---|---|\n"
          "| Feb 3 | Client payment | | 50.00 | 150.00 |\n| Feb 9 | Office Depot | 20.00 | | 130.00 |\n\n"
          "Closing balance $130.00")
BMO_HTML = (BMO + "<table><tr><td>Date</td><td>Description</td><td>Withdrawals</td><td>Deposits</td><td>Balance</td>"
            "</tr><tr><td>Feb 3</td><td>Client payment</td><td></td><td>50.00</td><td>150.00</td></tr><tr>"
            "<td>Feb 9</td><td>Office Depot</td><td>20.00</td><td></td><td>130.00</td></tr></table>\n"
            "Closing balance $130.00")


def test_a_statement_printed_with_its_date_once_a_day_is_read_by_its_columns_across_the_year_end():
    """RBC prints a day's date on its first line only, and a balance on its last: each line has the day above it,
    its money in or out by its column, and the year its period gives its month."""
    got = _read_pdf(RBC, name="rbc.pdf")
    assert got["problems"] == []
    assert (got["institution"], got["account"], got["account_kind"], got["period_from"], got["period_to"]) == (
        "RBC", "…8901", "bank", "2024-12-15", "2025-01-14")
    assert (got["opening_balance"], got["closing_balance"]) == (D("1200.00"), D("3803.30"))
    assert _lines(got) == [("2024-12-18", D("500.00"), D("1700.00"), "Interac e-Transfer from J"),
                           ("2024-12-18", D("-1.50"), D("1698.50"), "e-Transfer fee"),
                           ("2025-01-03", D("-45.20"), D("1653.30"), "Staples #123"),
                           ("2025-01-03", D("2150.00"), D("3803.30"), "Stripe payout")]
    assert got["checked"].splitlines() == [
        "Read from its printed words, in code: its 4 lines take the balance from $1,200.00 to $3,803.30, through each "
        "of the 2 balances it prints, to the cent.",
        "Its lines' dates give no year: each has the year its period gives it."]


def test_a_card_s_charges_credits_and_a_foreign_amount_are_read_and_its_limit_is_not_its_balance():
    """A card statement: a charge is money out (negative), a payment marked CR and a refund marked with a minus are
    money in; the line below a charge giving its US dollars is more of its words; the credit limit printed beside the
    previous balance is not it."""
    got = _read_pdf(CARD, name="visa.pdf")
    assert got["problems"] == [] and (got["institution"], got["account"], got["account_kind"]) == (
        "CIBC", "…1234", "card")
    assert (got["opening_balance"], got["closing_balance"], got["year"]) == (D("1234.56"), D("980.00"), 2025)
    assert _lines(got) == [("2024-12-23", D("-4.56"), D("1239.12"), "TIM HORTONS #123 HALIFAX NS"),
                           ("2025-01-05", D("500.00"), D("739.12"), "PAYMENT - THANK YOU"),
                           ("2025-01-10", D("-265.88"), D("1005.00"), "AMAZON.CA USD 190.00 @ 1.399368"),
                           ("2025-01-15", D("25.00"), D("980.00"), "AMAZON.CA REFUND")]
    assert "from $1,234.56 to $980.00 (what is owed on the card)" in got["checked"]


def test_a_date_in_the_middle_column_a_balance_brought_forward_and_a_newest_first_statement():
    got = _read_pdf(TD, name="td.pdf")
    assert got["problems"] == [] and (got["institution"], got["period_from"], got["period_to"]) == (
        "TD", "2024-12-31", "2025-01-31")
    assert (got["opening_balance"], got["closing_balance"]) == (D("1000.00"), D("2084.98"))
    assert _lines(got) == [("2025-01-02", D("1250.00"), D("2250.00"), "STRIPE PAYOUT"),
                           ("2025-01-03", D("-45.20"), D("2204.80"), "STAPLES #123"),
                           ("2025-01-03", D("-112.87"), D("2091.93"), "BELL CANADA"),
                           ("2025-01-31", D("-6.95"), D("2084.98"), "MONTHLY PLAN FEE")]
    newest = [(40, 760, "Scotiabank"), (40, 748, "Statement period 2025-03-01 to 2025-03-31"),
              (40, 736, "Opening balance"), _right(560, 736, "500.00"),
              (40, 720, "Date"), (120, 720, "Transactions"), _right(400, 720, "Amount"), _right(560, 720, "Balance"),
              (40, 710, "2025-03-28"), (120, 710, "SERVICE CHARGE"), _right(400, 710, "-4.00"),
              _right(560, 710, "596.00"),
              (40, 700, "2025-03-15"), (120, 700, "DEPOSIT CLIENT A"), _right(400, 700, "300.00"),
              _right(560, 700, "600.00"),
              (40, 690, "2025-03-02"), (120, 690, "RENT"), _right(400, 690, "-200.00"), _right(560, 690, "300.00"),
              (40, 670, "Closing balance"), _right(560, 670, "596.00")]
    got = _read_pdf(newest, name="scotia.pdf")
    assert got["problems"] == [] and got["institution"] == "Scotiabank"
    assert _lines(got) == [("2025-03-02", D("-200.00"), D("300.00"), "RENT"),
                           ("2025-03-15", D("300.00"), D("600.00"), "DEPOSIT CLIENT A"),
                           ("2025-03-28", D("-4.00"), D("596.00"), "SERVICE CHARGE")]


def test_a_scan_s_words_are_read_and_its_unmarked_lines_told_by_its_balances():
    """A scan's words, as the reader on the premises gave them: lines of words with no columns, or a table. Which way
    each line's money went is the one way its balances add up; the statement says so, and that a scan's words can be
    misread."""
    got = mod.parse_pdf_statement([CIBC_SCAN], "cibc.pdf", scanned=True)
    assert got["problems"] == [] and (got["institution"], got["account"], got["year"]) == ("CIBC", "…7890", 2025)
    assert [(ln["date"], ln["amount"]) for ln in got["lines"]] == [
        ("2025-01-02", D("1250.00")), ("2025-01-03", D("-45.20")), ("2025-01-06", D("-112.87")),
        ("2025-01-09", D("-1.50")), ("2025-01-15", D("500.00")), ("2025-01-20", D("-18.36")),
        ("2025-01-28", D("-6.95"))]
    assert (got["opening_balance"], got["closing_balance"]) == (D("2000.00"), D("3565.12"))
    assert got["checked"].splitlines() == [
        "Read from the words its scanned pages were read as, on the premises, in code: its 7 lines take the balance "
        "from $2,000.00 to $3,565.12, through each of the 7 balances it prints, to the cent.",
        "Whether 7 of its lines took money in or out was told by its balances, which it does not mark: only one way "
        "adds up.",
        "Its lines' dates give no year: each has the year its period gives it.",
        "A scan's words can be misread: its lines are kept because they add up to its balances."]
    for table in (BMO_MD, BMO_HTML):
        got = mod.parse_pdf_statement([table], "bmo.pdf", scanned=True)
        assert got["problems"] == [] and got["institution"] == "BMO"
        assert _lines(got) == [("2025-02-03", D("50.00"), D("150.00"), "Client payment"),
                               ("2025-02-09", D("-20.00"), D("130.00"), "Office Depot")]


def test_one_whose_lines_do_not_add_up_or_cannot_be_told_apart_is_not_read():
    """Nothing of it is guessed: a line read a dollar out, or a scan's lines run together, and it is not read. What it
    says of itself (its bank, account and period) is kept, for the statement asked for in its place."""
    wrong = [_right(490, 630, "2,151.00") if t == "2,150.00" else (x, y, t) for x, y, t in RBC]
    got = _read_pdf(wrong, name="rbc.pdf")
    assert got["lines"] == [] and got["problems"] == [
        "its lines do not hold together with its balances: its lines of 2025-01-03 do not take the balance from "
        "$1,698.50 to $3,803.30"]
    assert (got["institution"], got["account"], got["period_from"], got["period_to"]) == (
        "RBC", "…8901", "2024-12-15", "2025-01-14")
    got = mod.parse_pdf_statement([RBC_SCAN], "rbc.pdf", scanned=True)
    assert got["lines"] == [] and got["problems"] == [
        "its line on Dec 18 (Interac e-Transfer from J Lee e-Transfer fee) has 3 amounts"]
    got = _read_pdf([(40, 760, "Scotiabank"), (40, 748, "Statement period 2025-03-01 to 2025-03-31"),
                     (40, 736, "Opening balance"), _right(560, 736, "500.00")])
    assert got["lines"] == [] and got["problems"] == ["no line of it has both a date and an amount"]


def _unread_card():
    """A Scotiabank card statement for January 2025 whose new balance is not what its lines take it to."""
    return _layout([(40, 760, "Scotiabank Momentum Visa"), (40, 748, "Card number 4537 XXXX XXXX 1234"),
                    (40, 736, "Statement period: Jan 1, 2025 - Jan 31, 2025"),
                    (40, 712, "Previous balance"), _right(300, 712, "$820.10"),
                    (40, 702, "New balance"), _right(300, 702, "$360.10"),
                    (340, 712, "Credit limit"), _right(560, 712, "$3,000.00"),
                    (40, 660, "Trans date"), (100, 660, "Description"), _right(560, 660, "Amount ($)"),
                    (40, 645, "Jan 5"), (100, 645, "STAPLES 123"), _right(560, 645, "45.20"),
                    (40, 635, "Jan 20"), (100, 635, "PAYMENT THANK YOU"), _right(560, 635, "500.00 CR")])


def test_a_bank_s_pdf_of_a_statement_is_read_into_statements_and_placed(firm):
    """The client sends their bank's PDF of a business account's statement: it is read here, in code, and the
    bookkeeping agent places each line, as for a bank's export."""
    cref = _signed_up(firm)
    ref = f"T1Return/{_the_return(firm, cref)['id']}"
    _questions(firm, cref, ref, self_employed="yes")
    run_all_local(firm, log=quiet)
    doc = _send(firm, cref, _layout(TD), "td january.pdf")
    run_all_local(firm, log=quiet)
    got = _read(firm, doc)
    (sref,) = got["statements"]
    assert got["parts"] == f"1: statement → {firm.key_of(sref)}" and got.get("slips") == []
    st = _read(firm, sref)
    assert (st["status"], st["institution"], st["account"], st["year"], st["period_from"], st["period_to"]) == (
        "categorised", "TD", "…2345", 2025, "2024-12-31", "2025-01-31")
    assert (st["opening_balance"], st["closing_balance"]) == (D("1000.00"), D("2084.98"))
    assert [(ln["n"], ln["date"], ln["amount"]) for ln in st["lines"]] == [
        (1, "2025-01-02", D("1250.00")), (2, "2025-01-03", D("-45.20")), (3, "2025-01-03", D("-112.87")),
        (4, "2025-01-31", D("-6.95"))]
    assert all(ln.get("category") for ln in st["lines"])
    assert st["checked"].startswith("Read from its printed words, in code: its 4 lines take the balance from")
    assert not any("statements for 2025" in s for s in _the_return(firm, cref)["still_needed"])


def test_an_unread_pdf_is_asked_for_as_the_bank_exports_it_and_the_export_sets_it_aside(firm):
    cref = _signed_up(firm)
    ref = f"T1Return/{_the_return(firm, cref)['id']}"
    _questions(firm, cref, ref, self_employed="yes")
    run_all_local(firm, log=quiet)
    doc = _send(firm, cref, _unread_card(), "scotia visa jan.pdf")
    run_all_local(firm, log=quiet)
    (uref,) = _read(firm, doc)["statements"]
    unread = _read(firm, uref)
    assert (unread["status"], unread["institution"], unread["account"], unread["account_kind"], unread["year"],
            unread["period_from"], unread["period_to"], unread["lines"]) == (
        "unread", "Scotiabank", "…1234", "card", 2025, "2025-01-01", "2025-01-31", [])
    assert "do not take the balance" in unread["checked"]
    wanted = ("Your Scotiabank …1234 statement for January 1, 2025 to January 31, 2025 as your bank exports it (a CSV "
              "or OFX file from its website): the PDF could not be read here")
    assert wanted in _the_return(firm, cref)["still_needed"]
    export = _send(firm, cref, OFX, "scotia visa jan.qfx", "application/x-ofx")
    run_all_local(firm, log=quiet)
    (sref,) = _read(firm, export)["statements"]
    assert _read(firm, sref)["status"] == "categorised" and len(_read(firm, sref)["lines"]) == 2
    unread = _read(firm, uref)
    assert unread["status"] == "kept" and unread["note"] == (
        f"Its lines came from {firm.key_of(sref)}, of the same account and period, read here.")
    assert wanted not in _the_return(firm, cref)["still_needed"]


def test_an_unread_statement_holds_the_schedules_back_until_its_export_comes():
    from test_t1_calc import ANSWERED, _rates
    unread = {"resourceType": "Statement", "id": "st1", "year": 2025, "status": "unread", "lines": []}
    out = mod.t1_calculate({**ANSWERED, "marital_status": "single", "self_employed": True}, [], [unread],
                           {"birth_date": "1980-02-03"}, _rates(2025), None)
    assert any("could not be read here" in n and "bank's export of each" in n for n in out["not_worked_out"])
    assert not any("not categorised yet" in n for n in out["not_worked_out"])
