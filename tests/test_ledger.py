"""Accounting office 1.17: a client's books are kept here.

A client the firm keeps books for has a chart of accounts, copied from the firm's standard chart for them when their
bookkeeping engagement is signed. Each statement of theirs, once its lines are placed, is drafted as an entry in their
books for each month it covers; the month is closed one by one (month-end): its statements gathered, its entries
posted, each bank account and card reconciled to its statement, and the month reviewed and closed, signed, by a
manager or partner who did not prepare it. An entry a person makes is checked and posted; an adjusting one, or one an
agent proposed, waits for a manager's signed approval. Posted is final: a wrong entry is reversed. A closed month is
written only after a signed reopen. A T1 of a client whose books are kept here reads its posted entries."""

from contextlib import contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from conftest import quiet
from test_accounting_office import IMPORTER, _accept, _engagement, _sign
from test_accounting_office import firm  # noqa: F401 - firm is a fixture: the accounting firm's hub
from test_document_intake import _read, _send
from practicehub import views as viewmod
from practicehub.agents.runner import run_all_local
from practicehub.hub import Denied, Invalid

D = Decimal
APPROVE = "I approve this entry"
RECONCILED = "I reconciled this account to its statement"
CLOSE = "I reviewed this month's books and close them"
REOPEN = "I reopen this month's books"
RUN = {"id": None}


@contextmanager
def _no(text):
    """Refused (Invalid or Denied), with ``text`` in what it says."""
    with pytest.raises((Invalid, Denied)) as exc:
        yield
    said = [str(exc.value), *getattr(exc.value, "problems", [])]
    assert any(text in s for s in said), said


def _ledger(firm):
    return firm.pack.module.lib.ledger


def _bakery(firm, name="Harbourview Bakery Ltd.", business_type="ccpc"):
    """A corporation the firm keeps books for: its bookkeeping engagement accepted, sent, and signed on the portal,
    which copies its chart of accounts."""
    year = firm.engine.now().year
    c = firm.create_record(firm.member("sophie"), "Business", {
        "name": name, "email": "books@bakery.example", "business_type": business_type,
        "services": ["bookkeeping"], "partner_in_charge": "anne"})
    cref = f"Business/{c['id']}"
    eng = firm.create_record(firm.member("sophie"), "Engagement", {
        "client": cref, "client_name": name, "service": "bookkeeping", "year": year, "fee": 2400,
        "status": "acceptance"})
    _accept(firm, f"Engagement/{eng['id']}")
    _sign(firm, cref, _engagement(firm, cref, year))
    run_all_local(firm, log=quiet)
    return cref


def _accounts(firm, cref):
    return {a["number"]: a for a in firm.records.search("Account", subject=cref, limit=None)}


def _acct(firm, cref, number):
    return f"Account/{_accounts(firm, cref)[number]['id']}"


def _entries(firm, cref):
    return firm.records.search("JournalEntry", subject=cref, limit=None)


def _entry(firm, who, cref, lines, day=None, **more):
    """An entry made by ``who`` (a member's id) in the client's books, dated ``day`` (today): ``lines`` are
    ``(account number, debit, credit)``."""
    rows = [{"account": _acct(firm, cref, n), **({"debit": D(dr)} if dr else {}), **({"credit": D(cr)} if cr else {})}
            for n, dr, cr in lines]
    data = {"client": cref, "date": (day or firm.engine.now().date()).isoformat(), "kind": "entry",
            "source": "hand", "status": "draft", "description": "By hand", "lines": rows, **more}
    return "JournalEntry/" + firm.create_record(firm.member(who), "JournalEntry", data)["id"]


def _last_month(firm):
    through = firm.engine.now().date().replace(day=1) - timedelta(days=1)
    return through.replace(day=1), through


def _this_month(firm):
    """This month's first and last days, and the next month's first at 09:05 (when month-open fires)."""
    frm = firm.engine.now().date().replace(day=1)
    nxt = (frm + timedelta(days=32)).replace(day=1)
    return frm, nxt - timedelta(days=1), datetime(nxt.year, nxt.month, 1, 9, 5)


def _csv(rows, opening):
    """A TD-style export (no headings: date, words, money out, money in, balance), from ``(day, words, amount)``."""
    bal, out = D(opening), []
    for day, words, amt in rows:
        amt = D(amt)
        bal += amt
        out.append(f"{day:%m/%d/%Y},{words},{f'{-amt:.2f}' if amt < 0 else ''},{f'{amt:.2f}' if amt > 0 else ''},"
                   f"{bal:.2f}")
    return ("\n".join(out) + "\n").encode()


def _month_csv(frm, through):
    """The bakery's month at its bank: $1,200.00 at the start, $1,832.65 at the end."""
    return _csv([(frm, "STRIPE PAYOUT", "2150.00"), (frm + timedelta(days=4), "SYSCO FOOD SERVICES", "-612.40"),
                 (frm + timedelta(days=14), "WAGEPOINT PAYROLL RUN", "-900.00"),
                 (through, "SERVICE CHARGE", "-4.95")], "1200.00")


def _one(firm, type_, cref, **match):
    got = [r for r in firm.records.search(type_, subject=cref, limit=None)
           if all(r.get(k) == v for k, v in match.items())]
    assert len(got) == 1, got
    return f"{type_}/{got[0]['id']}", got[0]


# ---------------------------------------------------------------------------------------------------------- the chart
def test_a_signed_bookkeeping_engagement_copies_the_client_s_chart_from_the_firm_s_standard_one(firm):
    led = _ledger(firm)
    # the 1.17 upgrade makes the firm's standard charts, for it to review; made again, none is made twice
    got = firm.pack.module.upgrade_books_in_the_hub(firm, IMPORTER)
    assert len(got["charts_made"]) == 3
    assert {c["form"] for c in firm.records.search("StandardChart", limit=None)} == {"ccpc", "sole-proprietor",
                                                                                     "landlord"}
    assert firm.pack.module.upgrade_books_in_the_hub(firm, IMPORTER) == {"charts_made": []}
    cref = _bakery(firm)
    accts = _accounts(firm, cref)
    ccpc = next(c for c in led.STANDARD_CHARTS if c["form"] == "ccpc")
    assert set(accts) == {r["number"] for r in ccpc["accounts"]}
    assert (accts["2300"]["name"], accts["2300"]["category"], accts["2300"]["gifi"]) == ("Due to shareholder",
                                                                                         "personal", 2780)
    assert all(a["status"] == "active" for a in accts.values())
    # copied again, nothing is added twice; the same number twice in one client's chart is refused
    assert led.copy_chart(firm, IMPORTER, cref, RUN) == []
    with _no("another account already has"):
        firm.create_record(firm.member("colleen"), "Account", {"client": cref, "number": "4000", "name": "Sales 2",
                                                               "kind": "revenue", "group": "revenue",
                                                               "status": "active"})
    # a sole proprietor's books have drawings for what is personal; a landlord's, rent received
    assert led.forms_of(firm, cref) == ["ccpc"]
    sole = _bakery(firm, "Ferry Street Crafts", "sole-proprietor")
    assert _accounts(firm, sole)["3100"]["category"] == "personal"


# ------------------------------------------------------------------------------------------------------- entries
def test_an_entry_balances_each_line_is_on_one_side_and_one_made_by_hand_is_checked_and_posted(firm):
    cref = _bakery(firm)
    with _no("its debits equal its credits"):
        _entry(firm, "colleen", cref, [("1060", "500.00", None), ("4000", None, "450.00")])
    with _no("each line is a debit or a credit, not both"):
        _entry(firm, "colleen", cref, [("1060", "500.00", "500.00"), ("4000", "500.00", "500.00")])
    with _no("each line has an amount, on one side"):
        _entry(firm, "colleen", cref, [("1060", "500.00", None), ("4000", None, "500.00"), ("5000", None, None)])
    ref = _entry(firm, "colleen", cref, [("1060", "500.00", None), ("4000", None, "500.00")],
                 description="Invoice 1001: Ferry Street Café")
    run_all_local(firm, log=quiet)
    e = _read(firm, ref)
    year = firm.engine.now().year
    assert (e["status"], e["number"]) == ("posted", f"JE-{year}-0001") and e["posted_on"]
    # posted is final: nothing changes it
    with _no("is final"):
        firm.update_record(firm.member("colleen"), ref, {**e, "description": "Changed"})
    # the next client's entries count from one: the series is the client's
    other = _bakery(firm, "Bluenose Marine Supply Ltd.")
    ref2 = _entry(firm, "colleen", other, [("1060", "75.00", None), ("4000", None, "75.00")])
    run_all_local(firm, log=quiet)
    assert _read(firm, ref2)["number"] == f"JE-{year}-0001"
    # an account that is not the client's own sends it back to be changed
    bad = firm.create_record(firm.member("colleen"), "JournalEntry", {
        "client": cref, "date": firm.engine.now().date().isoformat(), "kind": "entry", "source": "hand",
        "status": "draft", "lines": [{"account": _acct(firm, cref, "1060"), "debit": D("10.00")},
                                     {"account": _acct(firm, other, "4000"), "credit": D("10.00")}]})
    run_all_local(firm, log=quiet)
    got = _read(firm, f"JournalEntry/{bad['id']}")
    assert got["status"] == "returned" and not got.get("number")


def test_an_adjusting_entry_waits_for_a_manager_who_did_not_write_it_and_a_wrong_one_is_reversed(firm):
    cref = _bakery(firm)
    rob, anne = firm.member("rob"), firm.member("anne")
    ref = _entry(firm, "rob", cref, [("1300", "1200.00", None), ("5000", None, "1200.00")], kind="adjusting",
                 description="Insurance paid ahead")
    run_all_local(firm, log=quiet)
    assert _read(firm, ref)["status"] == "approval"
    with _no("does not also approve it"):
        firm.move_record(rob, ref, "posted", signature=APPROVE)  # rob wrote it
    with _no("needs the manager (reviewer) or partner (CPA) role"):
        firm.move_record(firm.member("colleen"), ref, "posted", signature=APPROVE)  # a bookkeeper approves nothing
    # the firm's one manager wrote it: three days on, it is a partner's to take and approve
    with _no("is for the manager (reviewer) role"):
        firm.move_record(anne, ref, "posted", signature=APPROVE)
    firm.engine.tick(now=firm.engine.now() + timedelta(days=4))
    firm.engine.claim(anne, firm.open_step(firm.record_type("JournalEntry"), ref)[3]["id"])
    firm.move_record(anne, ref, "posted", signature=APPROVE)
    run_all_local(firm, log=quiet)
    e = _read(firm, ref)
    assert (e["status"], e["approved_by"]) == ("posted", "anne") and e["number"]
    # it was wrong: "Reverse it" copies it; the check puts each line on the other side, and a manager approves it
    rev = "JournalEntry/" + firm.create_record(firm.member("colleen"), "JournalEntry", {
        "client": cref, "date": e["date"], "kind": "entry", "source": "hand", "status": "draft",
        "description": f"Reverses {e['number']}", "reversal_of": ref, "lines": e["lines"]})["id"]
    run_all_local(firm, log=quiet)
    r = _read(firm, rev)
    assert (r["status"], r["kind"]) == ("approval", "reversing")
    assert [(x.get("debit"), x.get("credit")) for x in r["lines"]] == [(None, D("1200.00")), (D("1200.00"), None)]
    firm.move_record(rob, rev, "posted", signature=APPROVE)
    run_all_local(firm, log=quiet)
    assert _read(firm, rev)["status"] == "posted"
    moved = _ledger(firm).movements(_entries(firm, cref), None, date(9999, 12, 31))
    assert all(v == 0 for v in moved.values())
    with _no("is reversed already"):
        firm.create_record(firm.member("colleen"), "JournalEntry", {
            "client": cref, "date": e["date"], "kind": "reversing", "source": "hand", "status": "draft",
            "reversal_of": ref, "lines": r["lines"]})
    # one an agent proposed waits for approval too, however plain. Its drafter is written as a workflow writes it
    # (statement-categorise, receipt-intake): a person may not name an agent as having drafted what they wrote
    with _no("Drafted by is for a person"):
        _entry(firm, "colleen", cref, [("5150", "4.95", None), ("1060", None, "4.95")], source="agent",
               drafted_by="tax-agent")
    hub_writes = {"id": "hub", "kind": "automation", "name": "Practice Hub"}
    ag = "JournalEntry/" + firm.create_record(hub_writes, "JournalEntry", {
        "client": cref, "date": firm.engine.now().date().isoformat(), "kind": "entry", "source": "agent",
        "status": "draft", "description": "Bank fee", "drafted_by": "tax-agent",
        "lines": [{"account": _acct(firm, cref, "5150"), "debit": D("4.95")},
                  {"account": _acct(firm, cref, "1060"), "credit": D("4.95")}]})["id"]
    run_all_local(firm, log=quiet)
    assert _read(firm, ag)["status"] == "approval"


# ------------------------------------------------------------------------------------------------ reconciliation
def test_a_bank_account_reconciles_to_its_statement_at_a_difference_of_nothing(firm):
    led = _ledger(firm)
    bank = {"id": "b", "bank": "bank", "kind": "asset", "status": "active", "number": "1010"}
    st = {"id": "s", "status": "categorised", "account_kind": "bank", "period_from": "2025-01-01",
          "period_to": "2025-01-31", "opening_balance": D("1000.00"),
          "lines": [{"n": 1, "date": "2025-01-03", "amount": D("-200.00"), "balance": D("800.00"),
                     "description": "CHEQUE 12"},
                    {"n": 2, "date": "2025-01-20", "amount": D("500.00"), "balance": D("1300.00"),
                     "description": "DEPOSIT"},
                    {"n": 3, "date": "2025-01-31", "amount": D("-12.00"), "balance": D("1288.00"),
                     "description": "SERVICE CHARGE"}]}

    def je(i, day, lines, **more):
        return {"id": f"e{i}", "date": day, "status": "posted", "kind": "entry", "source": "hand",
                "lines": [{"account": f"Account/{a}", **({"debit": D(dr)} if dr else {}),
                           **({"credit": D(cr)} if cr else {}), **x} for a, dr, cr, x in lines], **more}
    entries = [je(1, "2025-01-01", [("b", "1000.00", None, {}), ("eq", None, "1000.00", {})], kind="opening",
                  source="code"),
               je(2, "2025-01-31", [("b", "500.00", None, {"source_line": 2}), ("sales", None, "500.00",
                                                                                {"source_line": 2})],
                  source="statement", statement="Statement/s"),
               je(3, "2025-01-02", [("b", None, "200.00", {"memo": "Cheque 12"}), ("rent", "200.00", None, {})]),
               je(4, "2025-01-28", [("b", None, "75.00", {"memo": "Cheque 13"}), ("rent", "75.00", None, {})])]
    got = led.reconcile(bank, [st], entries, date(2025, 1, 31))
    # cheque 12 is the statement's first line; cheque 13 is not cashed yet; the service charge is not in the books
    assert (got["statement_balance"], got["ledger_balance"]) == (D("1288.00"), D("1225.00"))
    assert [(o["amount"], o["description"]) for o in got["outstanding"]] == [(D("-75.00"), "Cheque 13")]
    assert [(u["amount"], u["line"]) for u in got["unrecorded"]] == [(D("-12.00"), 3)]
    assert got["difference"] == 0
    # without the opening balance in the books it does not agree
    assert led.reconcile(bank, [st], entries[1:], date(2025, 1, 31))["difference"] == D("1000.00")
    # a card's balance is what is owed on it
    card = {**bank, "id": "c", "bank": "card", "kind": "liability"}
    cst = {**st, "id": "cs", "account_kind": "card", "opening_balance": D("300.00"),
           "lines": [{"n": 1, "date": "2025-01-05", "amount": D("-45.20"), "description": "STAPLES"}]}
    owed = led.reconcile(card, [cst], [je(5, "2025-01-31", [("c", None, "45.20", {"source_line": 1}),
                                                             ("office", "45.20", None, {"source_line": 1})],
                                          source="statement", statement="Statement/cs"),
                                       je(6, "2025-01-01", [("c", None, "300.00", {}), ("eq", "300.00", None, {})],
                                          kind="opening", source="code")], date(2025, 1, 31))
    assert (owed["statement_balance"], owed["ledger_balance"], owed["difference"]) == (D("345.20"), D("345.20"), 0)


# ------------------------------------------------------------------------------------------------------ month-end
def test_a_month_is_drafted_from_its_statement_posted_reconciled_and_closed_by_a_manager_who_did_not_prepare_it(
        firm):
    led = _ledger(firm)
    colleen, rob, anne = firm.member("colleen"), firm.member("rob"), firm.member("anne")
    cref = _bakery(firm)
    frm, through, first = _this_month(firm)
    _send(firm, cref, _month_csv(frm, through), "td.csv", "text/csv")
    run_all_local(firm, log=quiet)
    sref, st = _one(firm, "Statement", cref)
    assert st["status"] == "categorised"
    assert [ln["category"] for ln in st["lines"]] == ["sales", "supplies", "salaries", "bank-charges"]
    # the bank account is added to the chart, its opening balance in an entry for a manager to approve; the month's
    # lines are a draft entry, the bank against each line's account
    bank = next(a for a in _accounts(firm, cref).values() if a.get("bank") == "bank")
    assert (bank["number"], bank["last4"], bank["kind"]) == ("1010", "0000", "asset")
    oref, opening = _one(firm, "JournalEntry", cref, kind="opening")
    assert (opening["status"], opening["date"]) == ("approval", frm.isoformat())
    eref, drafted = _one(firm, "JournalEntry", cref, source="statement")
    assert (drafted["status"], drafted["date"], drafted["statement"]["reference"] if isinstance(
        drafted["statement"], dict) else drafted["statement"]) [:2] == ("draft", through.isoformat())
    accts = {f"Account/{a['id']}": n for n, a in _accounts(firm, cref).items()}
    rows = [(accts[firm.pack.module._ref(r["account"])], r.get("debit"), r.get("credit")) for r in drafted["lines"]]
    assert rows == [("1010", D("2150.00"), None), ("4000", None, D("2150.00")),
                    ("1010", None, D("612.40")), ("5000", D("612.40"), None),
                    ("1010", None, D("900.00")), ("5220", D("900.00"), None),
                    ("1010", None, D("4.95")), ("5150", D("4.95"), None)]
    # the first of the next month: the month's close is opened for each client the firm keeps books for, and walked
    firm.engine.tick(now=first)
    run_all_local(firm, log=quiet)
    cl, close = _one(firm, "PeriodClose", cref)
    assert (close["period_from"], close["through"]) == (frm.isoformat(), through.isoformat())
    assert (close["status"], close["statements_in"]) == ("reconciling", True)
    assert _read(firm, eref)["status"] == "posted" and _read(firm, eref)["number"]
    rec_ref, rec = _one(firm, "BankReconciliation", cref)
    # the opening balance is not in the books yet: it does not agree, and the month waits for it
    assert (rec["statement_balance"], rec["ledger_balance"], rec["difference"]) == (D("1832.65"), D("632.65"),
                                                                                    D("1200.00"))
    assert close["entries_waiting"] == 1
    with _no("reconciles only at a difference of nothing"):
        firm.move_record(colleen, rec_ref, "reconciled", signature=RECONCILED)
    firm.move_record(rob, oref, "posted", signature=APPROVE)
    run_all_local(firm, log=quiet)
    rec = _read(firm, rec_ref)
    assert (rec["ledger_balance"], rec["difference"], rec["unrecorded"] or []) == (D("1832.65"), 0, [])
    assert _read(firm, cl)["entries_waiting"] == 0
    with _no("each bank account and card is reconciled"):
        firm.move_record(colleen, cl, "review")
    firm.move_record(colleen, rec_ref, "reconciled", signature=RECONCILED)
    firm.move_record(colleen, cl, "review")
    run_all_local(firm, log=quiet)
    assert _read(firm, cl)["prepared_by"] == "colleen"
    # an entry made by hand while the month is in review is checked and posted, and the month does not wait for it
    hand = _entry(firm, "colleen", cref, [("1300", "100.00", None), ("5000", None, "100.00")], day=through)
    run_all_local(firm, log=quiet)
    assert _read(firm, hand)["status"] == "posted" and _read(firm, cl)["entries_waiting"] == 0
    firm.move_record(rob, cl, "closed", signature=CLOSE)
    run_all_local(firm, log=quiet)
    close = _read(firm, cl)
    assert (close["status"], close["approved_by"]) == ("closed", "rob")
    # closed: nothing dated in the month is written
    with _no("closed period"):
        _entry(firm, "colleen", cref, [("1300", "100.00", None), ("5000", None, "100.00")], day=through)
    # reopened, signed, with why: corrected, posted and reconciled again, and closed by one who did not prepare it
    with _no("fill in Why it was reopened"):
        firm.move_record(anne, cl, "reopened", signature=REOPEN)
    firm.move_record(anne, cl, "reopened", {"reopen_reason": "Sysco was partly packaging paid ahead"},
                     signature=REOPEN)
    run_all_local(firm, log=quiet)
    assert _read(firm, cl)["status"] == "reopened"
    adj = _entry(firm, "colleen", cref, [("1300", "100.00", None), ("5000", None, "100.00")], day=through,
                 kind="reclassifying", description="Packaging paid ahead")
    run_all_local(firm, log=quiet)
    firm.move_record(rob, adj, "posted", signature=APPROVE)
    firm.move_record(colleen, cl, "posting")
    run_all_local(firm, log=quiet)
    assert _read(firm, cl)["status"] == "reconciling" and _read(firm, rec_ref)["status"] == "reconciled"
    # the bookkeeper is away: overdue, the manager takes the reconciling and prepares the month this time, so a
    # partner closes it (once the review is overdue to them in turn)
    pc = firm.record_type("PeriodClose")
    firm.engine.tick(now=firm.engine.now() + timedelta(days=6))
    firm.engine.claim(rob, firm.open_step(pc, cl)[3]["id"])
    firm.move_record(rob, cl, "review")
    run_all_local(firm, log=quiet)
    assert _read(firm, cl)["prepared_by"] == "rob"
    with _no("does not also do this"):
        firm.move_record(rob, cl, "closed", signature=CLOSE)
    firm.engine.tick(now=firm.engine.now() + timedelta(days=12))
    firm.engine.claim(anne, firm.open_step(pc, cl)[3]["id"])
    firm.move_record(anne, cl, "closed", signature=CLOSE)
    run_all_local(firm, log=quiet)
    assert _read(firm, cl)["status"] == "closed"
    # the books' view of the client, over the month: each account at its end and what moved in it
    v = firm.view("client-books")
    ctx = viewmod.context(firm, rob, v, cref, frm.isoformat(), through.isoformat())
    at_end, moved, waiting, *_ = viewmod.compute(firm, rob, v, ctx)
    assert moved["counts"] == {"1010 TD account ending 0000": D("1832.65"), "1300 Prepaid expenses": D("200.00"),
                               "3900 Opening balance equity": D("-1200.00"), "4000 Sales": D("-2150.00"),
                               "5000 Purchases and supplies": D("412.40"), "5150 Bank charges": D("4.95"),
                               "5220 Salaries and wages": D("900.00")}
    assert at_end["counts"] == moved["counts"]  # the books began this month
    assert waiting["total"] == 0
    assert led.balance_at(_read(firm, sref), through) == D("1832.65")


def test_a_month_still_missing_a_statement_asks_the_client_for_it(firm):
    cref = _bakery(firm)
    led = _ledger(firm)
    frm, through = _last_month(firm)
    _send(firm, cref, _month_csv(frm, through - timedelta(days=10)), "td.csv", "text/csv")
    run_all_local(firm, log=quiet)
    cl = "PeriodClose/" + firm.create_record(firm.member("colleen"), "PeriodClose", {
        "client": cref, "period_from": frm.isoformat(), "through": through.isoformat(), "status": "gathering"})["id"]
    run_all_local(firm, log=quiet)
    close = _read(firm, cl)
    assert (close["status"], close["statements_in"]) == ("waiting", False)
    assert "ending 0000" in close["missing"] and close["asked_on"]
    asked = [c for c in firm.records.search("Communication", subject=cref, limit=None)
             if "statements" in str(c.get("subject") or "").lower()]
    assert len(asked) == 1
    assert led.coverage(firm, cref, frm, through)["missing"]


# ------------------------------------------------------------------------------------------------------- receipts
def test_a_receipt_paid_personally_is_drafted_against_what_is_due_to_the_shareholder(firm):
    led = _ledger(firm)
    cref = _bakery(firm)
    day = firm.engine.now().date().isoformat()
    rc = firm.create_record(IMPORTER, "Receipt", {"client": cref, "status": "categorised", "vendor": "Staples",
                                                  "date": day, "total": D("45.20"), "category": "supplies",
                                                  "paid_by": "cash"})
    ref = led.draft_from_receipt(firm, IMPORTER, RUN, f"Receipt/{rc['id']}")
    e = _read(firm, ref)
    assert (e["kind"], e["source"], e["status"]) == ("entry", "code", "approval")  # worked out here: approved
    accts = {f"Account/{a['id']}": n for n, a in _accounts(firm, cref).items()}
    assert [(accts[firm.pack.module._ref(r["account"])], r.get("debit"), r.get("credit")) for r in e["lines"]] == [
        ("5000", D("45.20"), None), ("2300", None, D("45.20"))]
    assert led.draft_from_receipt(firm, IMPORTER, RUN, f"Receipt/{rc['id']}") is None  # once


# ------------------------------------------------------------------------------------------------------- the T1
def test_a_sole_proprietor_s_t1_from_their_books_is_the_t1_from_their_statements(firm):
    """The consultant of test_t1_calc: the same lines, as entries posted in their books, give the same return."""
    import test_t1_calc as calc
    mod = firm.pack.module
    chart = next(c for c in mod.lib.ledger.STANDARD_CHARTS if c["form"] == "sole-proprietor")
    accounts = [{"resourceType": "Account", "id": f"a{r['number']}", "status": "active", **r}
                for r in chart["accounts"]]
    accounts.append({"resourceType": "Account", "id": "a1010", "number": "1010", "kind": "asset", "bank": "bank",
                     "status": "active"})
    by_cat = {a["category"]: a["id"] for a in accounts if a.get("category")}
    entries = []
    for i, ln in enumerate(calc.SELF_EMPLOYED["lines"], 1):
        amt = ln["amount"]
        side, other = ("debit", "credit") if amt > 0 else ("credit", "debit")
        entries.append({"resourceType": "JournalEntry", "id": f"e{i}", "date": ln["date"], "status": "posted",
                        "kind": "entry", "source": "statement",
                        "lines": [{"account": "Account/a1010", side: abs(amt)},
                                  {"account": f"Account/{by_cat[ln['category']]}", other: abs(amt)}]})
    ret = {"marital_status": "single", "self_employed": True, "office_area": "150", "home_area": "1500",
           "vehicle_business_km": 6000, "vehicle_total_km": 20000, "instalments_paid": "12000",
           "opening_ucc": [{"schedule": "business", "class": "8", "ucc": D("5000")}]}
    from_statements, at = calc._calc(ret, [], [calc.SELF_EMPLOYED])
    from_books, at2 = calc._calc(ret, [], [*accounts, *entries])
    assert at2 == at and from_books["cca"] == from_statements["cca"]
    assert from_books["not_worked_out"] == []
    # an entry of the year not posted yet holds the return back
    waiting = {**entries[0], "id": "e99", "status": "approval"}
    out, _ = calc._calc(ret, [], [*accounts, *entries, waiting])
    assert any("journal entry of the year not posted yet" in n for n in out["not_worked_out"])
