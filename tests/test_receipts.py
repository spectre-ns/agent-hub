"""Accounting office 1.16: a store's or a supplier's receipt is a record of its own (Receipt, receipt-intake).

A receipt a client sends is read by the documents agent (the shop, the day, the total and its GST/HST, how it was
paid, what was bought), then matched, in code, to a line of the client's bank or card statements: a line that paid out
its total to the cent, from the day before it was bought to a week after, on the same card when both say which. One a
statement's line is counts there, under that line's category, never twice. One no statement has is placed on the
return by the bookkeeping agent, from what was read of it alone (never its words or its card), checked in code: never
as money in, and only on the client's own schedules. A return counts a receipt placed, and waits for one not read or
placed yet. A photo the slip reader finds is a store's receipt becomes a Receipt; a text PDF of one is sorted as one."""

import tomllib
from decimal import Decimal
from pathlib import Path

from conftest import quiet
from test_accounting_office import _signed_up, _the_return
from test_accounting_office import firm  # noqa: F401 - firm is a fixture: the accounting firm's hub
from test_document_intake import _pdf, _read, _send
from test_t1_books import TD, _questions
from practicehub.agents.runner import run_all_local

PACK_DIR = Path(__file__).resolve().parent.parent / "packs" / "accounting-office"
D = Decimal
STAPLES = ("Staples #123\nHalifax NS\n2025-01-03 14:22\nPrinter paper\nInk cartridge\nSubtotal 40.00\nHST 15% 6.00\n"
           "Total 46.00\nVISA ****1234\nApproved")


def _line(n, day, amount):
    return {"n": n, "date": day, "description": f"LINE {n}", "amount": D(amount)}


def _st(sid, lines, account="…1234", status="categorised", year=2025):
    return {"resourceType": "Statement", "id": sid, "status": status, "year": year, "account": account,
            "lines": lines}


def _rc(rid, day, total, status="categorised", **more):
    return {"resourceType": "Receipt", "id": rid, "status": status, "date": day, "total": D(total), **more}


def _self_employed(firm):
    cref = _signed_up(firm)
    _questions(firm, cref, f"T1Return/{_the_return(firm, cref)['id']}", self_employed="yes")
    run_all_local(firm, log=quiet)
    return cref


def _receipts(firm, cref):
    return firm.records.search("Receipt", subject=cref, limit=None)


def test_a_receipt_s_categories_are_the_statement_s(firm):
    mod = firm.pack.module
    skill = tomllib.loads((PACK_DIR / "skills" / "receipt-categorise.toml").read_text())
    assert tuple(next(o for o in skill["output"] if o["name"] == "category")["choices"]) == mod.CATEGORIES
    rtype = tomllib.loads((PACK_DIR / "types" / "Receipt.toml").read_text())
    field = next(f for f in rtype["field"] if f["name"] == "category")
    assert tuple(field["choices"]) == mod.CATEGORIES and set(field["labels"]) == set(mod.CATEGORIES)


def test_a_receipt_is_the_line_that_paid_its_total_within_a_week_on_its_card_each_line_once(firm):
    mod = firm.pack.module
    st = _st("s1", [_line(1, "2025-01-03", "-45.20"), _line(2, "2025-01-10", "-45.20"), _line(3, "2025-01-12", "45.20"),
                    _line(4, "2025-02-20", "-12.00")])
    receipts = [_rc("a", "2025-01-02", "45.20", card="1234"),  # the next day
                _rc("b", "2025-01-09", "45.20"),  # the next day: line 2
                _rc("f", "2025-01-11", "45.20"),  # line 2 is the day before, but b has it; line 3 is money in
                _rc("c", "2025-01-03", "45.20", paid_by="cash"),  # cash is no line
                _rc("d", "2025-01-03", "45.20", card="9999"),  # another card
                _rc("e", "2024-12-20", "45.20"),  # too long before
                _rc("g", "2025-02-12", "12.00"),  # eight days before: not this line
                _rc("h", "2025-02-20", "12.00", status="rejected")]
    assert mod.receipt_matches(receipts, [st]) == {"a": ("s1", 1), "b": ("s1", 2)}
    assert mod.receipt_matches([_rc("g", "2025-02-13", "12.00")], [st]) == {"g": ("s1", 4)}  # a week after


def test_a_receipt_on_a_statement_s_line_counts_there_once_and_one_not_placed_yet_waits(firm):
    mod = firm.pack.module
    st = _st("s1", [{**_line(1, "2025-01-03", "-46.00"), "category": "office"}])
    books = [st, _rc("on-line", "2025-01-03", "46.00", category="supplies"),
             _rc("alone", "2025-03-01", "30.00", category="supplies"),
             _rc("reading", "2025-04-01", "10.00", status="categorising"),
             _rc("unread", None, "0", status="received", received_on="2026-02-10"),
             _rc("later", None, "0", status="received", received_on="2028-02-10"),
             _rc("rejected", "2025-05-01", "99.00", status="rejected", category="office"),
             _rc("kept", "2025-05-01", "98.00", status="kept"),
             _rc("other-year", "2024-05-01", "97.00", category="office")]
    totals, _, asked, waiting = mod._placed(books, 2025)
    assert totals["office"] == [D("-46.00"), ["Statement/s1"]]
    assert totals["supplies"] == [D("-30.00"), ["Receipt/alone"]]
    assert sorted(w["id"] for w in waiting) == ["reading", "unread"] and asked == 0
    _, _, _, waiting = mod._placed(books, 2026)
    assert [w["id"] for w in waiting] == ["unread"]  # one not read yet: the year it came, or the year before


def test_a_receipt_is_never_a_slip_on_the_return(firm):
    mod = firm.pack.module
    slip = {"resourceType": "TaxSlip", "year": 2025, "status": "extracted", "slip_type": "receipt", "amount": D(46)}
    assert mod._year_slips([slip], 2025) == []


def test_a_text_pdf_of_a_receipt_is_read_and_placed_on_the_return_and_the_return_counts_it(firm):
    """Sorted as a receipt in code, read by the documents agent, matched to no statement, placed by the bookkeeping
    agent from what was read of it alone: the return counts its total, under that category, once."""
    mod = firm.pack.module
    cref = _self_employed(firm)
    seen, real = [], firm.models.answer

    def answer(agent, ctx, *args, **kwargs):
        if ctx["step"]["id"] == "categorise" and ctx["step"]["skill"] == "receipt-categorise":
            seen.append(ctx["context"])
        return real(agent, ctx, *args, **kwargs)

    firm.models.answer = answer
    doc = _send(firm, cref, _pdf(STAPLES), "staples.pdf")
    run_all_local(firm, log=quiet)
    sorted_doc = _read(firm, doc)
    (rref,) = sorted_doc["receipts"]
    assert sorted_doc["status"] == "sorted" and not sorted_doc.get("slips")
    rc = _read(firm, rref)
    assert (rc["status"], rc["vendor"], rc["date"], rc["total"], rc["sales_tax"], rc["paid_by"], rc["card"]) == (
        "categorised", "Staples #123", "2025-01-03", D("46.00"), D("6.00"), "card", "1234")
    assert rc["category"] == "office" and rc["year"] == 2025 and not rc.get("statement")
    assert "Printer paper" in rc["items"]
    (ctx,) = seen  # the bookkeeping agent sees what was read of it, field by field: not its words, not its card
    assert ctx["check.vendor"] == "Staples #123" and ctx["check.schedules"] == ["business"]
    assert not any(k.startswith("record:") for k in ctx) and "1234" not in str(ctx)
    totals, _, _, waiting = mod._placed(mod._books(firm, cref), 2025)
    assert totals["office"] == [D("-46.00"), [rref]] and waiting == []
    assert firm.pack.module.summarize(rc) == "$46.00 · office"


def test_a_receipt_a_statement_s_line_already_is_counts_on_the_statement(firm):
    mod = firm.pack.module
    cref = _self_employed(firm)
    _send(firm, cref, TD, "td 2025-01.csv", "text/csv")  # its line 3: 01/10/2025 STAPLES 0123 -45.20, office
    run_all_local(firm, log=quiet)
    text = ("Staples #123\nHalifax NS\n2025-01-09 10:05\nPrinter paper\nSubtotal 39.30\nHST 15% 5.90\nTotal 45.20\n"
            "VISA ****1234")
    _send(firm, cref, _pdf(text), "staples.pdf")
    run_all_local(firm, log=quiet)
    (rc,) = _receipts(firm, cref)
    (st,) = firm.records.search("Statement", subject=cref, limit=None)
    assert rc["status"] == "matched" and rc["statement"] == f"Statement/{st['id']}" and rc["statement_line"] == 3
    assert not rc.get("category")
    totals, _, _, waiting = mod._placed(mod._books(firm, cref), 2025)
    assert totals["office"] == [D("-45.20"), [f"Statement/{st['id']}"]] and waiting == []


def test_a_receipt_no_one_can_place_is_asked_about_on_the_portal(firm):
    cref = _self_employed(firm)
    text = "Bob's Corner\n2025-02-11\nItem 1 22.00\nTotal 22.00\nDebit\n"
    _send(firm, cref, _pdf(text), "bobs.pdf")
    run_all_local(firm, log=quiet)
    (rc,) = _receipts(firm, cref)
    assert (rc["status"], rc["category"], rc["paid_by"]) == ("categorised", "ask", "debit")
    asked = [c for c in firm.records.search("Communication", subject=cref, limit=None)
             if c.get("about") == f"Receipt/{rc['id']}"]
    assert len(asked) == 1 and asked[0]["channel"] == "portal"
    assert "Bob's Corner" in asked[0]["body"] and "$22.00" in asked[0]["body"] and "February 11" in asked[0]["body"]
    ret = _the_return(firm, cref)
    assert "Answers about 1 receipt you sent (see your messages)" in ret["still_needed"]


def test_a_photo_the_slip_reader_reads_as_a_store_s_receipt_becomes_a_receipt_for_the_books(firm):
    """A single photo goes to the slip reader; one it reads as a store's receipt is no slip: the slip says what it
    became, counts on no return, and the receipt is read and placed."""
    cref = _self_employed(firm)
    who = firm.member("client-portal")
    slip = firm.create_record(who, "TaxSlip", {"client": cref, "status": "received", "source": "portal",
                                               "text": STAPLES})
    run_all_local(firm, log=quiet)
    slip = firm.records.read("TaxSlip", slip["id"])
    assert slip["slip_type"] == "receipt"
    (rc,) = _receipts(firm, cref)
    assert rc["slip"] == f"TaxSlip/{slip['id']}" and rc["status"] == "categorised" and rc["total"] == D("46.00")
    assert "A receipt: kept as RCPT-" in slip["note"]
    assert firm.pack.module._year_slips(firm.records.search("TaxSlip", subject=cref, limit=None), 2025) == []


def test_what_the_documents_agent_reads_of_a_receipt_is_in_its_words(firm):
    mod = firm.pack.module
    view = {"by": {"kind": "agent"}, "run": {"today": "2025-06-01"},
            "context": {"record:client-documents": [{"resourceType": "Receipt", "text": STAPLES}]}}
    good = {"vendor": "Staples #123", "date": "2025-01-03", "total": "46.00", "sales_tax": "6.00", "card": "1234",
            "summary": "Staples."}
    assert mod.guard_receipt_read(good, view) == []
    assert any("not in the receipt's text" in p for p in mod.guard_receipt_read({**good, "total": "46.40"}, view))
    assert any("last four digits only" in p for p in mod.guard_receipt_read({**good, "card": "4500001234"}, view))
    assert any("no stars" in p for p in mod.guard_receipt_read({**good, "card": "****1234"}, view))
    assert any("after today" in p for p in mod.guard_receipt_read({**good, "date": "2025-07-03"}, view))
    assert any("year 2024" in p for p in mod.guard_receipt_read({**good, "date": "2024-01-03"}, view))
    assert any("leave text empty" in p for p in mod.guard_receipt_read({**good, "text": STAPLES}, view))
    two_digit = {**view, "context": {"record:client-documents": [
        {"resourceType": "Receipt", "text": STAPLES.replace("2025-01-03", "01/03/25")}]}}
    assert mod.guard_receipt_read(good, two_digit) == []


def test_a_receipt_is_placed_only_on_an_expense_of_the_client_s_own_schedules(firm):
    mod = firm.pack.module
    view = {"by": {"kind": "agent"}, "context": {"check.schedules": ["rental"]}}
    assert mod.guard_receipt_categorise({"category": "rental-repairs", "why": "a new tap"}, view) == []
    assert any("never rent-received" in p for p in mod.guard_receipt_categorise({"category": "rent-received"}, view))
    assert any("not on this client's return" in p for p in mod.guard_receipt_categorise({"category": "office"}, view))
    assert any("write the question" in p for p in mod.guard_receipt_categorise({"category": "ask"}, view))
    assert any("write no amounts" in p for p in mod.guard_receipt_categorise(
        {"category": "ask", "question": "What was the $22.00 for?"}, view))
    assert any("leave it empty" in p for p in mod.guard_receipt_categorise(
        {"category": "personal", "question": "What was it?"}, view))


def test_accounting_1_16_proposes_reading_and_placing_receipts_to_agents_without_them(firm):
    mod = firm.pack.module
    for agent in ("documents-agent", "bookkeeping-agent"):
        row = firm.db.members.get(agent)
        firm.db.members.set(agent, {"profile": {**row["profile"], "skills": [
            s for s in row["profile"]["skills"] if s not in ("receipt-read", "receipt-categorise")]}})
    assert mod.upgrade_agents_read_receipts(firm, firm.member("anne")) == {"profiles_proposed": 2}
    assert "receipt-read" in firm.agent_profile_proposal("documents-agent")["profile"]["skills"]
    assert "receipt-categorise" in firm.agent_profile_proposal("bookkeeping-agent")["profile"]["skills"]
    assert mod.upgrade_agents_read_receipts(firm, firm.member("anne")) == {"profiles_proposed": 0}
    assert "1.16-agents-read-receipts" in mod.UPGRADES


def test_the_stand_in_reads_a_receipt_s_words_and_leaves_a_day_it_cannot_tell(firm):
    mod = firm.pack.module
    got = mod.read_receipt("Canada Post\nPage 1 of 1\nCanada Post\nHalifax\n2025-01-19 15:41\nPriority envelope\n"
                           "Subtotal 15.97\nHST 15% 2.39\nTotal 18.36\nDebit\nApproved")
    assert (got["vendor"], got["date"], got["total"], got["sales_tax"], got["paid_by"]) == (
        "Canada Post", "2025-01-19", "18.36", "2.39", "debit")
    assert got["items"] == "Halifax\nPriority envelope"  # not the shop again, the page, the day or the totals
    assert mod.read_receipt("Depot\n03/14/2025\nTotal 87.43\nMASTERCARD ****5521")["date"] == "2025-03-14"
    assert mod.read_receipt("Depot\n14/03/2025\nTotal 87.43")["date"] == "2025-03-14"
    assert mod.read_receipt("Depot\n03/04/2025\nTotal 87.43") == {}  # March 4 or April 3: a person reads it


def test_a_store_s_receipt_read_as_some_other_document_is_sent_back_as_a_receipt(firm):
    mod = firm.pack.module
    view = {"by": {"kind": "agent"}, "context": {"record:client-documents": [{"resourceType": "TaxSlip",
                                                                              "text": STAPLES}]}}
    said = {"slip_type": "other", "issuer": "Staples", "year": 2025, "amount": "46.00", "summary": "A receipt."}
    assert any("its slip_type is receipt" in p for p in mod.guard_slip_extract(said, view))
    assert not any("slip_type is receipt" in p for p in mod.guard_slip_extract({**said, "slip_type": "receipt"}, view))
