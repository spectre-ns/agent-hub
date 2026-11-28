"""Accounting office 1.15: a client's bank statements, their answers about their year, and what is still needed.

A bank's own export (CSV, OFX/QFX) sent on the portal is read here, in code, line by line, into a Statement; one whose
lines do not hold together is not one. A client who is self-employed or has a rental has each line placed by the
bookkeeping agent on a line of their T2125 or T776, on "personal", or on "ask the client", checked in code; a client
with neither keeps it, read. The client answers the questions about their year on the portal (t1-questions), and
their return lists, on their portal page, what it still needs from them."""

import tomllib
from decimal import Decimal
from pathlib import Path

from conftest import quiet
from test_accounting_office import IMPORTER, T4, _run_on, _signed_up, _the_return
from test_accounting_office import firm  # noqa: F401 - firm is a fixture: the accounting firm's hub
from test_document_intake import _read, _send
from practicehub.agents.runner import run_all_local
from practicehub.portal import Portal

PACK_DIR = Path(__file__).resolve().parent.parent / "packs" / "accounting-office"
# a TD-style export: no headings; date, words, money out, money in, balance; newest last
TD = (b"01/02/2025,STRIPE PAYOUT,,2150.00,3350.00\n"
      b"01/03/2025,SOBEYS #1182,182.40,,3167.60\n"
      b"01/10/2025,STAPLES 0123,45.20,,3122.40\n"
      b"01/15/2025,ACME HOLDINGS,300.00,,2822.40\n"
      b"01/31/2025,SERVICE CHARGE,4.95,,2817.45\n")
OFX = (b"OFXHEADER:100\nDATA:OFXSGML\n\n<OFX><SIGNONMSGSRSV1><SONRS><FI><ORG>Scotiabank</ORG></FI></SONRS>"
       b"</SIGNONMSGSRSV1><CREDITCARDMSGSRSV1><CCSTMTTRNRS><CCSTMTRS><CCACCTFROM><ACCTID>4537123412341234"
       b"</CCACCTFROM><BANKTRANLIST><DTSTART>20250101<DTEND>20250131<STMTTRN><TRNTYPE>DEBIT"
       b"<DTPOSTED>20250105120000[-4:AST]<TRNAMT>-45.20<FITID>1<NAME>STAPLES 123<MEMO>OFFICE</STMTTRN><STMTTRN>"
       b"<TRNTYPE>CREDIT<DTPOSTED>20250120<TRNAMT>500.00<FITID>2<NAME>PAYMENT THANK YOU</STMTTRN></BANKTRANLIST>"
       b"<LEDGERBAL><BALAMT>-320.10<DTASOF>20250131</LEDGERBAL></CCSTMTRS></CCSTMTTRNRS></CREDITCARDMSGSRSV1></OFX>")
ANSWERS = {"marital_status": "single", "province": "NS", "moved": "no", "resident": "yes", "self_employed": "no",
           "rental": "no", "foreign_property": "no", "foreign_income": "no", "sold_property": "no"}


def _questions(firm, cref, ref, **answers):
    return firm.engine.start(firm.member("client-portal"), "t1-questions", record=cref,
                             inputs={"about": ref, **ANSWERS, **answers})


def test_a_bank_s_export_is_read_line_by_line_and_one_that_does_not_add_up_is_not_a_statement(firm):
    mod = firm.pack.module
    got = mod.parse_statement(TD, "td.csv")
    assert got["problems"] == []
    assert [(ln["date"], ln["description"], ln["amount"]) for ln in got["lines"]][:2] == [
        ("2025-01-02", "STRIPE PAYOUT", Decimal("2150.00")), ("2025-01-03", "SOBEYS #1182", Decimal("-182.40"))]
    assert (got["opening_balance"], got["closing_balance"], got["year"]) == (Decimal("1200.00"), Decimal("2817.45"),
                                                                             2025)
    card = mod.parse_statement(OFX, "scotia.qfx")
    assert card["problems"] == [] and card["account"] == "…1234" and card["account_kind"] == "card"
    assert [ln["amount"] for ln in card["lines"]] == [Decimal("-45.20"), Decimal("500.00")]
    bad = mod.parse_statement(b"Date,Description,Amount,Balance\n2025-01-02,A,100.00,1100.00\n"
                              b"2025-01-03,B,-50.00,1040.00\n", "x.csv")
    assert bad["problems"]  # 1100 - 50 is not 1040: the lines do not hold together


def test_the_categories_are_the_statement_s_choices_each_with_its_words(firm):
    mod = firm.pack.module
    raw = tomllib.loads((PACK_DIR / "types" / "Statement.toml").read_text())
    col = next(c for f in raw["field"] if f["name"] == "lines" for c in f["column"] if c["name"] == "category")
    assert tuple(col["choices"]) == mod.CATEGORIES
    assert set(col["labels"]) == set(mod.CATEGORIES)
    for cat, line in mod.T2125_LINES.items():
        assert cat in mod.SCHEDULE_CATEGORIES["business"] and line.isdigit()


def test_a_client_s_answers_are_on_their_return_and_their_page_says_what_is_still_needed(firm):
    """Signed up: the T4 the organizer expects and the questions are still needed. The client answers that they are
    self-employed: the return has a business schedule and the later deadline, and needs their business's
    statements. The T4 and a statement come; the bookkeeping agent places its lines, asks about one, and the page
    says so. Answered once: the questions are not offered again."""
    cref = _signed_up(firm)
    ret = _the_return(firm, cref)
    ref = f"T1Return/{ret['id']}"
    portal = Portal(firm, dev=True)
    assert ret["still_needed"] == ["Your T4 slip from Harbour Logistics Ltd. (employment income)",
                                   "Answers to the questions about your year"]
    (needed,) = portal.checklists(cref)
    assert needed["items"] == ret["still_needed"] and needed["label"] == "Still needed for your return"
    kind = portal.kind("tax-questions")
    assert [c["ref"] for c in portal.about_choices(cref, kind)] == [ref]
    out = portal.book(cref, "tax-questions", None, {**ANSWERS, "self_employed": "yes", "home_office": "yes",
                                                     "office_area": "150", "home_area": "1,500",
                                                     "vehicle_business_km": "4000", "vehicle_total_km": "16000",
                                                     "rrsp_limit": "$12,000.00"}, about=ref)
    assert not out.get("failed")
    run_all_local(firm, log=quiet)
    ret = _the_return(firm, cref)
    assert ret["questions_answered_on"] and ret["self_employed"] is True and ret["due_date"].endswith("-06-15")
    assert (ret["marital_status"], ret["province_dec31"], ret["moved_province"], ret["resident_all_year"]) == (
        "single", "NS", False, True)
    assert (ret["office_area"], ret["home_area"], ret["vehicle_business_km"], ret["rrsp_limit"]) == (
        Decimal("150"), Decimal("1500"), 4000, Decimal("12000"))
    assert ret["still_needed"] == ["Your T4 slip from Harbour Logistics Ltd. (employment income)",
                                   "Your business's bank and credit card statements for 2025 (download them from "
                                   "your bank's website as CSV or OFX files)"]
    assert portal.about_choices(cref, kind) == []  # answered: not asked again
    # the T4 and the statement come
    firm.create_record(firm.member("client-portal"), "TaxSlip", {"client": cref, "status": "received",
                                                                 "source": "portal", "text": T4})
    doc = _send(firm, cref, TD, "td 2025-01.csv", "text/csv")
    run_all_local(firm, log=quiet)
    (sref,) = _read(firm, doc)["statements"]
    st = _read(firm, sref)
    assert st["status"] == "categorised"
    assert _run_on(firm, sref, "statement-categorise")["steps"]["categorise"]["by"] == "bookkeeping-agent"
    assert [ln["category"] for ln in st["lines"]] == ["sales", "personal", "office", "ask", "bank-charges"]
    assert "ACME HOLDINGS" in st["questions"] and "$300.00" in st["questions"]
    asked = [c for c in firm.records.search("Communication", subject=cref, limit=None)
             if c.get("about") == sref]
    assert len(asked) == 1 and asked[0]["channel"] == "portal" and "ACME HOLDINGS" in asked[0]["body"]
    ret = _the_return(firm, cref)
    assert ret["status"] in ("gathering", "comparing", "preparing", "in-review"), ret["status"]


def test_questions_answered_while_gathering_list_the_lines_asked_about(firm):
    """While the return is still gathering (the T4 not in yet), a statement with a line asked about is on the
    client's list until a bookkeeper places it."""
    cref = _signed_up(firm)
    ref = f"T1Return/{_the_return(firm, cref)['id']}"
    _questions(firm, cref, ref, self_employed="yes")
    run_all_local(firm, log=quiet)
    _send(firm, cref, TD, "td.csv", "text/csv")
    run_all_local(firm, log=quiet)
    ret = _the_return(firm, cref)
    assert ret["status"] == "gathering"
    assert ret["still_needed"][0].startswith("Your T4 slip")
    assert ret["still_needed"][1].startswith("Answers about 1 line of your") and "statement" in ret["still_needed"][1]


def test_answers_go_to_the_office_for_a_return_no_longer_gathering_and_never_to_another_client_s(firm):
    """Answers for a return of theirs that is no longer gathering (last year's, assessed) are not written: the office
    looks at them. A return of another client's is refused when the questions are started, whoever sends it."""
    import pytest
    from practicehub.hub import Invalid
    cref = _signed_up(firm)
    old = next(r for r in firm.records.search("T1Return", subject=cref, limit=None) if r["year"] == 2024)
    run = _questions(firm, cref, f"T1Return/{old['id']}", marital_status="married")
    run_all_local(firm, log=quiet)
    assert not firm.records.read("T1Return", old["id"]).get("marital_status")
    item = firm.db.items.find_one({"run_id": run["id"], "step_id": "office", "status": {"$in": ["open", "claimed"]}})
    assert item is not None
    assert "not gathering any more" in firm.db.runs.find_one({"id": run["id"]})["ctx"]["write"]["summary"]
    other = firm.create_record(firm.member("sophie"), "Individual", {"name": "Someone Else", "email": "x@example.ca",
                                                                      "birth_date": "1970-01-01", "services": ["t1"]})
    theirs = firm.create_record(IMPORTER, "T1Return", {"client": f"Individual/{other['id']}", "year": 2025,
                                                        "client_name": "Someone Else", "status": "gathering"})
    with pytest.raises(Invalid):
        _questions(firm, cref, f"T1Return/{theirs['id']}")
    assert not firm.records.read("T1Return", theirs["id"]).get("marital_status")


def test_a_statement_of_a_client_with_no_business_or_rental_is_kept_read(firm):
    cref = _signed_up(firm)
    doc = _send(firm, cref, OFX, "scotia.qfx", "application/x-ofx")
    run_all_local(firm, log=quiet)
    (sref,) = _read(firm, doc)["statements"]
    st = _read(firm, sref)
    assert st["status"] == "kept" and len(st["lines"]) == 2 and not any(ln.get("category") for ln in st["lines"])


def test_accounting_1_15_proposes_categorising_to_a_bookkeeping_agent_without_it(firm):
    mod = firm.pack.module
    row = firm.db.members.get("bookkeeping-agent")
    firm.db.members.set("bookkeeping-agent", {"profile": {**row["profile"], "skills": []}})
    assert mod.upgrade_bookkeeping_agent_categorises(firm, firm.member("anne")) == {"profiles_proposed": 1}
    waiting = firm.agent_profile_proposal("bookkeeping-agent")["profile"]
    assert "statement-categorise" in waiting["skills"]
    assert mod.upgrade_bookkeeping_agent_categorises(firm, firm.member("anne")) == {"profiles_proposed": 0}
