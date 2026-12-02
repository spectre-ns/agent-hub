"""Accounting office 1.20: assurance engagements, and a compilation (CSRS 4200) from acceptance to the archived file.

A compilation, review or audit names its engagement partner, its team and the basis of accounting; a partner asks the
team for their independence (each declares their own, signed) and accepts it once they have. Signed by the client,
it opens its engagement file: the understanding memo (drafted by the assurance agent, with no figure in it), then,
once the year's trial balance is final, the lead sheet code works out and the checklist for reading the statements.
Each paper is reviewed by someone who did not prepare it; a reviewer's question is a review note, answered and
cleared. The client's approval of the statements is management's acknowledgement; code drafts the report in CSRS
4200's words, the engagement partner signs it, and it goes to the client. The file is archived within sixty days and
is final from then on.

1.23, a review (CSRE 2400): the manager plans materiality (a benchmark and its share; code works out the amount, from
the books as they stand and again from the final trial balance). Code's analytical procedures flag each account and
ratio that moved more than expected; the agent words a question for each (no figure in it), code adds the figures and
asks the client on the portal, and a flag the answer does not explain gets a paper of further procedures. Management
signs the representation letter on the portal, and the report is drafted in the words of the conclusion chosen."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from conftest import quiet
from test_accounting_office import ACCEPT, _sign
from test_accounting_office import firm  # noqa: F401 - firm is a fixture: the accounting firm's hub
from test_document_intake import _read
from test_ledger import APPROVE, _no, _one
from test_reports import FINAL, FS_SIGN, _print_shop, _subjects
from nova.agents.runner import run_all_local

D = Decimal
DECLARE = "I declare that I am independent of this client"
REVIEWED = "I reviewed this working paper"
REPORT_SIGN = "I sign this report for the firm"


def _reviewed(firm, ref, conclusion="Agreed to the trial balance; nothing unexplained."):
    """A paper sent for review by whoever prepares it and signed reviewed by whoever reviews it."""
    wp = _read(firm, ref)
    firm.move_record(firm.member(wp["preparer"]), ref, "review", {"conclusion": conclusion})
    run_all_local(firm, log=quiet)
    firm.move_record(firm.member(wp["reviewer"]), ref, "reviewed", signature=REVIEWED)
    run_all_local(firm, log=quiet)


def _assurance(firm):
    return firm.pack.module.lib.assurance


def _assured(firm, cref, service, *, team=("anne", "priya"), **more):
    """An assurance engagement for the client's 2025 year, waiting for a partner's acceptance."""
    ref = "Engagement/" + firm.create_record(firm.member("sophie"), "Engagement", {
        "client": cref, "client_name": "Lighthouse Print Shop Ltd.", "service": service, "year": 2025,
        "status": "acceptance", "engagement_partner": "anne", "team": list(team), "basis": "aspe",
        "intended_use": "the bank that lends to the business", **more})["id"]
    run_all_local(firm, log=quiet)
    return ref


def _declarations(firm, cref, eref):
    return {d["member"]: (f"Independence/{d['id']}", d) for d in firm.records.search("Independence", subject=cref,
                                                                                      limit=None)
            if firm.pack.module._ref(d["engagement"]) == eref}


def _declare(firm, cref, eref, who):
    ref, _ = _declarations(firm, cref, eref)[who]
    firm.move_record(firm.member(who), ref, "declared", signature=DECLARE)
    run_all_local(firm, log=quiet)


def _paper(firm, fref, ref):
    got = [w for w in firm.records.search("WorkingPaper", limit=None)
           if firm.pack.module._ref(w["file"]) == fref and w["ref"] == ref]
    assert len(got) == 1, got
    return f"WorkingPaper/{got[0]['id']}", got[0]


def _year_final(firm, cref):
    """The print shop's 2025 trial balance, adjusted (the press's amortization approved) and made final."""
    colleen, rob = firm.member("colleen"), firm.member("rob")
    tb_ref = "TrialBalance/" + firm.create_record(colleen, "TrialBalance", {
        "client": cref, "as_of": "2025-12-31", "year_from": "2025-01-01", "status": "adjusting"})["id"]
    run_all_local(firm, log=quiet)
    aref, _ = _one(firm, "JournalEntry", cref, kind="adjusting")
    firm.move_record(rob, aref, "posted", signature=APPROVE)
    run_all_local(firm, log=quiet)
    firm.move_record(colleen, tb_ref, "taking")
    run_all_local(firm, log=quiet)
    firm.move_record(rob, tb_ref, "final", signature=FINAL)
    run_all_local(firm, log=quiet)
    return tb_ref


# ----------------------------------------------------------------------------------------------- accepting one
def test_an_assurance_engagement_is_accepted_only_once_its_team_has_declared_their_independence(firm):
    anne, priya, sophie = firm.member("anne"), firm.member("priya"), firm.member("sophie")
    cref = _print_shop(firm)
    # its team: the engagement partner is on it, and a quality reviewer is not
    with _no("the engagement partner is one of the team"):
        _assured(firm, cref, "review", team=("priya",))
    with _no("the engagement quality reviewer is not one of the team"):
        _assured(firm, cref, "review", quality_reviewer="priya")
    eref = _assured(firm, cref, "review")
    # a review is not accepted as a T1 is: its team is asked for their independence first
    with _no("asks its team to declare their independence first"):
        firm.move_record(anne, eref, "drafting", {"acceptance_note": "Known client."}, signature=ACCEPT)
    firm.move_record(anne, eref, "independence")
    run_all_local(firm, log=quiet)
    assert _read(firm, eref)["status"] == "independence"
    got = _declarations(firm, cref, eref)
    assert sorted(got) == ["anne", "priya"] and {d["status"] for _, d in got.values()} == {"asked"}
    # each declares their own: nobody declares for another
    with _no("Priya Das, CPA holds"):
        firm.move_record(anne, got["priya"][0], "declared", signature=DECLARE)
    with _no("each of the team declares their independence of the client first"):
        firm.move_record(anne, eref, "drafting", {"acceptance_note": "Known client."}, signature=ACCEPT)
    _declare(firm, cref, eref, "anne")
    # someone who is not independent keeps a review from being accepted
    firm.move_record(priya, got["priya"][0], "not-independent", {"threats": "I kept their books last year."})
    with _no("a review or an audit is not accepted while anyone on it is not independent"):
        firm.move_record(anne, eref, "drafting", {"acceptance_note": "Known client."}, signature=ACCEPT)
    # the team changed: the one who joins is asked, and nobody is asked twice
    firm.move_record(anne, eref, "acceptance")
    run_all_local(firm, log=quiet)
    eng = _read(firm, eref)
    assert eng["status"] == "acceptance"
    firm.update_record(sophie, eref, {**eng, "team": ["anne", "ethan"]})
    firm.move_record(anne, eref, "independence")
    run_all_local(firm, log=quiet)
    got = _declarations(firm, cref, eref)
    assert {m: d["status"] for m, (_, d) in got.items()} == {"anne": "declared", "priya": "not-independent",
                                                            "ethan": "asked"}
    _declare(firm, cref, eref, "ethan")
    firm.move_record(anne, eref, "drafting", {"acceptance_note": "Team independent; the bank wants it."},
                     signature=ACCEPT)
    run_all_local(firm, log=quiet)
    eng = _read(firm, eref)
    assert (eng["status"], eng["accepted_by"]) == ("proposed", "anne")
    # the letter says what a review gives, and that management acknowledges its statements
    assert "limited assurance" in eng["letter"] and "approving the final statements" in eng["letter"]
    # only a compilation, review or audit asks for independence
    t1 = "Engagement/" + firm.create_record(sophie, "Engagement", {
        "client": cref, "client_name": "Lighthouse Print Shop Ltd.", "service": "t2", "year": 2025,
        "status": "acceptance"})["id"]
    with _no("only a compilation, review or audit asks its team"):
        firm.move_record(anne, t1, "independence")


# ------------------------------------------------------------------------------------------- a compilation
def test_a_compilation_runs_from_its_engagement_to_the_archived_file(firm):
    asr = _assurance(firm)
    anne, priya, rob = firm.member("anne"), firm.member("priya"), firm.member("rob")
    cref = _print_shop(firm)
    eref = _assured(firm, cref, "compilation", basis="income-tax")
    firm.move_record(anne, eref, "independence")
    run_all_local(firm, log=quiet)
    _declare(firm, cref, eref, "anne")
    # a compilation may go ahead when someone is not independent: its report says so
    got = _declarations(firm, cref, eref)
    firm.move_record(priya, got["priya"][0], "not-independent", {"threats": "I prepared their T2 last year."})
    firm.move_record(anne, eref, "drafting", {"acceptance_note": "Compilation only; the report says so."},
                     signature=ACCEPT)
    run_all_local(firm, log=quiet)
    eng = _read(firm, eref)
    assert eng["status"] == "proposed" and "we give no assurance on the statements" in eng["letter"]
    assert "income tax" in eng["letter"]
    _sign(firm, cref, eref)
    run_all_local(firm, log=quiet)
    eng = _read(firm, eref)
    fref, f = _one(firm, "EngagementFile", cref)
    assert (eng["status"], firm.pack.module._ref(eng["work"])) == ("active", fref)
    assert (f["status"], f["kind"], f["year_from"], f["year_end"], f["basis"], f["engagement_partner"],
            f["team"]) == ("planning", "compilation", "2025-01-01", "2025-12-31", "income-tax", "anne",
                           ["anne", "priya"])

    # planning: the understanding memo, drafted by the assurance agent (standing in), with no figure in it
    a1, memo = _paper(firm, fref, "A-1")
    assert (memo["status"], memo["prepare"], memo["drafted_by"]) == ("preparing", "agent", "assurance-agent")
    # the paper names who prepares it (one of the team, not the partner) and who reviews it (the partner)
    assert (memo["preparer"], memo["reviewer"]) == ("priya", "anne")
    with _no("whoever prepares a paper does not review it"):
        firm.update_record(rob, a1, {**memo, "reviewer": "priya"})
    assert "we give no assurance" in memo["body"] and not any(ch.isdigit() for ch in memo["body"])
    assert "income tax return" in memo["body"]  # the basis's words
    with _no("each planning paper is reviewed first"):
        firm.move_record(rob, fref, "fieldwork")
    # only who the paper names prepares it, and reviews it
    with _no("Priya Das, CPA holds"):
        firm.move_record(rob, a1, "review", {"conclusion": "Understood."})
    firm.move_record(priya, a1, "review", {"conclusion": "Understood: a compilation for the bank."})
    run_all_local(firm, log=quiet)
    with _no("whoever prepared it does not also do this"):
        firm.move_record(priya, a1, "reviewed", signature=REVIEWED)
    firm.move_record(anne, a1, "reviewed", signature=REVIEWED)
    run_all_local(firm, log=quiet)
    assert _read(firm, a1)["reviewed_by"] == "anne"
    firm.move_record(rob, fref, "fieldwork")
    run_all_local(firm, log=quiet)
    assert _read(firm, fref)["status"] == "fieldwork"

    # the year made final: the statements are compiled from it, on the income tax basis the letter agreed, and the
    # file takes them, with the lead sheet code works out and the checklist for reading them
    tb_ref = _year_final(firm, cref)
    fs_ref, fs = _one(firm, "FinancialStatements", cref)
    assert fs["basis"] == "income-tax"
    f = _read(firm, fref)
    assert (firm.pack.module._ref(f["trial_balance"]), firm.pack.module._ref(f["statements"])) == (tb_ref, fs_ref)
    assert asr.footer_for(asr.file_for(firm, cref, "2025-12-31")["kind"]) == \
        "Unaudited – see Compilation Engagement Report"
    b1, lead = _paper(firm, fref, "B-1")
    assert (lead["kind"], lead["prepare"], lead["status"]) == ("lead-sheet", "code", "preparing")
    figures = {r["account"]: (r["current"], r["prior"], r["change"], r.get("flag")) for r in lead["figures"]}
    assert figures["1010 Bank"] == (D("27100.00"), D("8100.00"), D("19000.00"), "Up 235%")
    assert figures["4000 Sales"][1:] == (D("20000.00"), D("10000.00"), "Up 50%")
    assert figures["5200 Rent"][1:] == (D("12000.00"), D("-6000.00"), "Down 50%")
    assert figures["1060 Accounts receivable"][3] == "New this year"
    assert figures["3000 Common shares"] == (D("100.00"), D("100.00"), D("0.00"), None)
    c1, checklist = _paper(firm, fref, "C-1")
    assert checklist["kind"] == "checklist" and len(checklist["checklist"]) == len(asr.COMPILATION_CHECKLIST)
    # the same year taken again makes nothing twice
    assert asr.take_year(firm, firm.member("rob"), {"id": "test"}, fref)["made"] == []

    # the checklist: each item answered, a no saying why
    with _no("each checklist item is answered first"):
        firm.move_record(priya, c1, "review", {"conclusion": "Read."})
    rows = [{**r, "answer": "yes"} for r in checklist["checklist"]]
    rows[4] = {**rows[4], "answer": "no"}
    firm.update_record(priya, c1, {**_read(firm, c1), "checklist": rows})
    with _no("a checklist item answered no says why"):
        firm.move_record(priya, c1, "review", {"conclusion": "Read."})
    rows[4] = {**rows[4], "comment": "The shareholder loan was classified as current; management moved it."}
    firm.update_record(priya, c1, {**_read(firm, c1), "checklist": rows})
    firm.move_record(priya, c1, "review", {"conclusion": "Nothing false or misleading."})
    run_all_local(firm, log=quiet)
    firm.move_record(anne, c1, "reviewed", signature=REVIEWED)

    # the lead sheet: the reviewer's question is a review note, answered and cleared before the paper is reviewed
    firm.move_record(priya, b1, "review", {"conclusion": "Each flag explained."})
    run_all_local(firm, log=quiet)
    nref = "ReviewNote/" + firm.create_record(anne, "ReviewNote", {
        "paper": b1, "note": "Why did sales go up by half?", "answer_by": "priya", "status": "open"})["id"]
    run_all_local(firm, log=quiet)
    note = _read(firm, nref)
    assert (note["raised_by"], firm.pack.module._ref(note["file"])) == ("anne", fref)
    with _no("every review note on the paper is cleared first"):
        firm.move_record(anne, b1, "reviewed", signature=REVIEWED)
    firm.move_record(priya, nref, "answered", {"answer": "A new contract with the school board."})
    run_all_local(firm, log=quiet)
    with _no("Anne Saulnier, CPA holds"):
        firm.move_record(rob, nref, "cleared")
    firm.move_record(anne, nref, "cleared")
    firm.move_record(anne, b1, "reviewed", signature=REVIEWED)
    run_all_local(firm, log=quiet)
    firm.move_record(priya, fref, "completion")
    run_all_local(firm, log=quiet)

    # completion: management acknowledges the statements by approving them on the portal
    with _no("management acknowledges the final statements first"):
        firm.move_record(rob, fref, "report")
    firm.move_record(anne, fs_ref, "with-client", signature=FS_SIGN)
    run_all_local(firm, log=quiet)
    _sign(firm, cref, fs_ref)
    run_all_local(firm, log=quiet)
    f = _read(firm, fref)
    assert (f["acknowledged_on"], f["acknowledged_how"]) == (_read(firm, fs_ref)["client_signed_on"], "portal")
    firm.move_record(rob, fref, "report")
    run_all_local(firm, log=quiet)
    f = _read(firm, fref)
    assert f["status"] == "report"
    for words in ("Compilation Engagement Report", "To management of Lighthouse Print Shop Ltd.",
                  "as at December 31, 2025", "retained earnings", "Canadian Standard on Related Services (CSRS) 4200",
                  "we do not express an audit opinion or a review conclusion",
                  "Readers are cautioned that the financial information may not be appropriate for their purposes.",
                  "we are not independent of Lighthouse Print Shop Ltd."):
        assert words in f["report"], words

    # the engagement partner signs it: it goes to the client with the statements, and the engagement closes
    with _no("partner"):
        firm.move_record(priya, fref, "issued", signature=REPORT_SIGN)
    firm.move_record(anne, fref, "issued", signature=REPORT_SIGN)
    run_all_local(firm, log=quiet)
    f = _read(firm, fref)
    issued = date.fromisoformat(f["issued_on"])
    assert (f["status"], f["issued_by"], f["archive_by"]) == ("issued", "anne",
                                                              (issued + timedelta(days=60)).isoformat())
    assert f["report_pdf"]
    assert "Our compilation engagement report: the year ended December 31, 2025" in _subjects(firm, cref)
    assert _read(firm, eref)["status"] == "closed"
    nxt = next(e for e in firm.records.search("Engagement", subject=cref, limit=None)
               if e["service"] == "compilation" and e["year"] == 2026)
    assert (nxt["engagement_partner"], nxt["team"], nxt["basis"]) == ("anne", ["anne", "priya"], "income-tax")

    # archived: final, each paper marked; a paper added after is an addendum
    firm.move_record(rob, fref, "archived")
    run_all_local(firm, log=quiet)
    f = _read(firm, fref)
    assert f["status"] == "archived" and f["archived_by"] == "rob"
    assert {_read(firm, r)["archived_on"] for r in (a1, b1, c1)} == {f["archived_on"]}
    with _no("is final"):
        firm.update_record(rob, fref, {**f, "note": "Changed"})
    with _no("its file is archived"):
        firm.move_record(rob, a1, "preparing", {"note": "One more thing."})
    late = "WorkingPaper/" + firm.create_record(rob, "WorkingPaper", {
        "file": fref, "client": cref, "ref": "D-1", "name": "Subsequent event", "area": "completion",
        "preparer": "rob", "reviewer": "anne",
        "kind": "memo", "status": "preparing", "body": "A note found after the file was archived."})["id"]
    run_all_local(firm, log=quiet)
    assert _read(firm, late)["addendum_on"] == f["archived_on"]


# ------------------------------------------------------------------------------------------------ code's parts
def test_lead_sheet_flags_and_the_memo_guard(firm):
    asr = _assurance(firm)
    rows = asr.lead_rows([
        {"number": "1010", "name": "Bank", "kind": "asset", "debit": D("1500"), "prior_debit": D("1000")},
        {"number": "2100", "name": "Payables", "kind": "liability", "credit": D("5000"), "prior_credit": D("4800")},
        {"number": "4000", "name": "Sales", "kind": "revenue", "prior_credit": D("2500")},
        {"number": "5000", "name": "Supplies", "kind": "expense", "debit": D("999")}])
    # under a thousand dollars of change is never flagged; a share under a tenth is not either
    assert [(r["account"], r["current"], r["change"], r["flag"]) for r in rows] == [
        ("1010 Bank", D("1500.00"), D("500.00"), None), ("2100 Payables", D("5000.00"), D("200.00"), None),
        ("4000 Sales", D("0.00"), D("-2500.00"), "Nothing this year"), ("5000 Supplies", D("999.00"), D("999.00"),
                                                                        None)]
    ctxview = {"context": {}}
    assert any('after "Sales rose"' in p for p in asr.guard_assurance_memo({"body": "Sales rose 12% this year."},
                                                                         ctxview))
    # what qwen3.5:4b first wrote: the year's dates are refused, the standard's number is not, and HTML is refused
    dated = "The statements cover January 1, 2025, to December 31, 2025, under CSRS 4200."
    assert [p for p in asr.guard_assurance_memo({"body": dated}, ctxview) if 'figure in it, after "The statements '
             'cover January"' in p]
    assert any("in it, at its start" in p for p in asr.guard_assurance_memo({"body": "$5 of sales."}, ctxview))
    assert asr.guard_assurance_memo({"body": "### The engagement\nA compilation under CSRS 4200, for the T2."},
                                    ctxview) == []
    assert any("HTML" in p for p in asr.guard_assurance_memo({"body": "<b>Title:</b> The engagement"}, ctxview))
    assert any("empty" in p for p in asr.guard_assurance_memo({"body": " "}, ctxview))
    out = asr.standin_assurance_memo({"context": {"open": {"for_memo": {
        "engagement": "compilation", "corporation": True, "basis_words": "On the cash basis."}}}})
    assert asr.guard_assurance_memo(out, ctxview) == [] and "The company" in out["body"]
    assert asr.standin_assurance_memo({"context": {}})["escalate"]
    text = asr.compilation_report("Bob's Diner", False, "2025-06-30", False)
    assert "statements of income, owner's equity and cash flows" in text and "not independent" not in text


def test_accounting_1_20_adds_the_assurance_agent_and_proposes_its_memo_skill(firm):
    mod = firm.pack.module
    anne = firm.member("anne")
    assert "1.20-assurance-agent" in mod.UPGRADES
    assert mod.upgrade_assurance_agent(firm, anne) == {"agents_added": 0}  # here already
    # a 1.19 hub has no assurance agent: the upgrade adds it, sponsored by the senior, with no skill in force until a
    # policy owner approves the one proposed
    firm.authz.delete(firm.authz.read(subject="member:assurance-agent") + firm.authz.read(obj="member:assurance-agent"))
    firm.db.members.delete({"_id": "assurance-agent"})
    firm.db.agent_profile_versions.delete({"agent_id": "assurance-agent"})
    assert mod.upgrade_assurance_agent(firm, anne) == {"agents_added": 1, "profiles_proposed": 1}
    agent = firm.member("assurance-agent")
    assert (agent["kind"], agent["sponsor"], agent["roles"], agent["profile"]["skills"]) == (
        "agent", "priya", ["assurance-assistant"], [])
    assert firm.agent_profile_proposal("assurance-agent")["profile"]["skills"] == ["assurance-memo"]
    assert mod.upgrade_assurance_agent(firm, anne) == {"agents_added": 0}


# -------------------------------------------------------------------------------------------------- a review
def test_a_review_plans_materiality_asks_management_about_each_flag_and_reports_its_conclusion(firm):
    from nova.portal import Portal
    asr = _assurance(firm)
    anne, priya, rob = firm.member("anne"), firm.member("priya"), firm.member("rob")
    cref = _print_shop(firm)
    eref = _assured(firm, cref, "review")
    firm.move_record(anne, eref, "independence")
    run_all_local(firm, log=quiet)
    _declare(firm, cref, eref, "anne")
    _declare(firm, cref, eref, "priya")
    firm.move_record(anne, eref, "drafting", {"acceptance_note": "A review for the bank; the team is independent."},
                     signature=ACCEPT)
    run_all_local(firm, log=quiet)
    _sign(firm, cref, eref)
    run_all_local(firm, log=quiet)
    fref, f = _one(firm, "EngagementFile", cref)
    assert (f["kind"], f["status"]) == ("review", "planning")

    # planning: the agent's memo says what a review is (no figure in it, the standard named by its number)
    a1, memo = _paper(firm, fref, "A-1")
    assert "CSRE 2400" in memo["body"] and "It is not an audit." in memo["body"]
    assert "### Where a material misstatement is likely" in memo["body"]
    assert asr._figure_at(memo["body"]) is None
    _reviewed(firm, a1, "Understood: a review for the bank.")
    # materiality is planned before the work: a benchmark, and a share of it no more than a tenth
    with _no("materiality is planned first"):
        firm.move_record(rob, fref, "fieldwork")
    with _no("above 0% and at most 10%"):
        firm.update_record(rob, fref, {**_read(firm, fref), "materiality_benchmark": "pre-tax-income",
                                       "materiality_percent": D("12")})
    firm.update_record(rob, fref, {**_read(firm, fref), "materiality_benchmark": "pre-tax-income",
                                   "materiality_percent": D("5")})
    firm.move_record(rob, fref, "fieldwork")
    run_all_local(firm, log=quiet)
    # from the books as they stand (before the press's amortization): 5% of $19,600
    f = _read(firm, fref)
    assert (f["status"], f["materiality_base"], f["materiality"]) == ("fieldwork", D("19600.00"), D("980.00"))

    # the year made final: materiality again from it (5% of $18,600), the lead sheets by area, the analytical
    # procedures and the inquiries of management
    _year_final(firm, cref)
    f = _read(firm, fref)
    assert (f["materiality_base"], f["materiality"]) == (D("18600.00"), D("930.00"))
    papers = {w["ref"]: w for w in firm.records.search("WorkingPaper", subject=cref, limit=None)}
    assert sorted(papers) == ["A-1", "B-1", "B-2", "B-3", "B-4", "B-5", "B-6", "B-7", "B-8", "C-1", "C-2"]
    assert papers["B-1"]["name"] == "Lead sheet: cash" and papers["B-7"]["name"] == "Lead sheet: revenue"
    c1, analytic = _paper(firm, fref, "C-1")
    figures = {r["account"]: (r["current"], r["prior"], r["flag"]) for r in analytic["figures"]}
    # flagged at a tenth of last year and half of materiality ($465): meals ($400, new) are not
    assert figures["1010 Bank"] == (D("27100.00"), D("8100.00"), "Up 235%")
    assert figures["5200 Rent"] == (D("6000.00"), D("12000.00"), "Down 50%")
    assert figures["5900 Amortization"][2] == "New this year"
    assert figures["5110 Meals and entertainment"] == (D("400.00"), D("0.00"), None)
    assert not any("Retained earnings" in a for a in figures)
    ratios = {r["ratio"]: (r["current"], r["prior"], r["flag"]) for r in analytic["ratios"]}
    assert ratios == {"Gross margin (%)": (D("86.67"), D("100.00"), None),
                      "Net margin (%)": (D("62.00"), D("40.00"), "Up 55%"),
                      "Current ratio (times)": (D("8.10"), None, None),
                      "Days receivable": (D("54.75"), D("0.00"), None), "Days payable": (D("0.00"), None, None)}
    # the agent (standing in) worded a question for each flag; code added the figures and asked the client
    flagged = [a for a, (_, _, flag) in figures.items() if flag] + ["Net margin (%)"]
    assert [q["about"] for q in analytic["inquiries"]] == flagged and len(flagged) == 11
    assert (analytic["status"], analytic["drafted_by"]) == ("preparing", "assurance-agent")
    assert not any(asr._figure_at(q["question"]) for q in analytic["inquiries"])
    sent = next(c for c in firm.records.search("Communication", subject=cref, limit=None)
                if c["subject"] == "Questions from our review: the year ended December 31, 2025")
    assert "1. 1010 Bank: $27,100.00 this year, $8,100.00 last year (up 235%)." in sent["body"]
    assert "11. Net margin (%): 62.00 this year, 40.00 last year (up 55%)." in sent["body"]
    assert "Accounts receivable is new this year. What explains the change" in sent["body"]
    assert sent["drafted_by"] == "assurance-agent"

    # the preparer records each answer, and whether it explains the flag: sales' answer does not
    with _no("each inquiry has management's answer first"):
        firm.move_record(priya, c1, "review", {"conclusion": "Explained."})
    rows = [{**q, "answer": "As the business grew.", "explained": "yes"} for q in analytic["inquiries"]]
    sales = flagged.index("4000 Sales")
    rows[sales] = {**rows[sales], "answer": "More customers.", "explained": "no"}
    firm.update_record(priya, c1, {**_read(firm, c1), "inquiries": rows})
    firm.move_record(priya, c1, "review", {"conclusion": "Each flag explained but sales: see the further work."})
    run_all_local(firm, log=quiet)
    further_ref, further = _paper(firm, fref, f"C-1.{sales + 1}")
    assert (further["name"], further["area"], further["kind"], further["preparer"], further["reviewer"]) == (
        "Further procedures: 4000 Sales", "revenue", "procedure", "priya", "anne")
    assert "Answered: More customers." in further["instructions"]
    firm.move_record(anne, c1, "reviewed", signature=REVIEWED)
    run_all_local(firm, log=quiet)
    # the same paper sent for review again makes no second paper of further procedures
    assert asr.act_further(firm.engine, {"id": "test", "record": c1}, None, {}, rob)["made"] == []

    # the inquiries of management, a checklist; the rest of the papers reviewed
    c2, inquiries = _paper(firm, fref, "C-2")
    assert len(inquiries["checklist"]) == len(asr.REVIEW_INQUIRIES)
    firm.update_record(priya, c2, {**inquiries, "checklist": [{**r, "answer": "yes"} for r in inquiries["checklist"]]})
    _reviewed(firm, c2, "Management answered each; confirmed in the representation letter.")
    firm.update_record(priya, further_ref, {**_read(firm, further_ref), "body": "Vouched the ten largest invoices "
                                            "to their contracts: most are the new school board contract."})
    _reviewed(firm, further_ref, "Sales are explained by the new contract.")
    for ref in ("B-1", "B-2", "B-3", "B-4", "B-5", "B-6", "B-7", "B-8"):
        _reviewed(firm, _paper(firm, fref, ref)[0])
    portal = Portal(firm)
    assert portal.about_choices(cref, portal.kind("sign-representations")) == []
    firm.move_record(priya, fref, "completion")
    run_all_local(firm, log=quiet)

    # the work done: code writes management's representation letter and sends it to the client to sign
    lref, letter = _one(firm, "RepresentationLetter", cref)
    assert (letter["status"], letter["kind"], letter["year_end"], firm.pack.module._ref(letter["file"])) == (
        "with-client", "review", "2025-12-31", fref)
    assert letter["sent_on"] and letter["letter_pdf"]
    for words in (f"To {firm.pack.module.FIRM}, Chartered Professional Accountants",
                  "your review of the financial statements of Lighthouse Print Shop Ltd. for the year ended "
                  "December 31, 2025",
                  "expressing a conclusion on whether anything has come to your attention",
                  "Canadian accounting standards for private enterprises",
                  "including those about the 11 matters your analytical procedures raised",
                  "Related party relationships and transactions"):
        assert words in letter["body"], words
    assert "Please sign: management's representations for our review" in _subjects(firm, cref)
    assert [c["ref"] for c in portal.about_choices(cref, portal.kind("sign-representations"))] == [lref]
    # the report waits for management's acknowledgement, its representations and the conclusion
    with _no("management's written representations are on file first"):
        firm.move_record(rob, fref, "report")
    firm.move_record(anne, _one(firm, "FinancialStatements", cref)[0], "with-client", signature=FS_SIGN)
    run_all_local(firm, log=quiet)
    _sign(firm, cref, _one(firm, "FinancialStatements", cref)[0])
    _sign(firm, cref, lref)
    run_all_local(firm, log=quiet)
    letter = _read(firm, lref)
    assert (letter["status"], letter["client_signed_how"]) == ("signed", "portal")
    f = _read(firm, fref)
    assert (f["represented_on"], f["represented_how"]) == (letter["client_signed_on"], "portal")
    assert portal.about_choices(cref, portal.kind("sign-representations")) == []
    with _no("the conclusion the work supports is chosen on the file first"):
        firm.move_record(rob, fref, "report")
    with _no("a modified conclusion says what the matter is"):
        firm.update_record(rob, fref, {**f, "conclusion": "qualified"})
    firm.update_record(rob, fref, {**f, "conclusion": "unmodified"})
    firm.move_record(rob, fref, "report")
    run_all_local(firm, log=quiet)
    report = _read(firm, fref)["report"]
    for words in ("## Independent Practitioner's Review Engagement Report", "To the shareholders of Lighthouse Print "
                  "Shop Ltd.", "We have reviewed the accompanying financial statements of Lighthouse Print Shop Ltd.",
                  "Canadian generally accepted standards for review engagements",
                  "Accordingly, we do not express an audit opinion on these financial statements.",
                  "### Conclusion", "Based on our review, nothing has come to our attention that causes us to believe "
                  "that the financial statements do not present fairly, in all material respects, the financial "
                  "position of Lighthouse Print Shop Ltd. as at December 31, 2025",
                  "in accordance with Canadian accounting standards for private enterprises."):
        assert words in report, words
    assert "### Basis for" not in report and "Emphasis of Matter" not in report
    firm.move_record(anne, fref, "issued", signature=REPORT_SIGN)
    run_all_local(firm, log=quiet)
    assert _read(firm, fref)["status"] == "issued" and _read(firm, eref)["status"] == "closed"
    assert "Our review engagement report: the year ended December 31, 2025" in _subjects(firm, cref)
    assert asr.footer_for("review") == "Unaudited – see Practitioner's Review Engagement Report"


# ------------------------------------------------------------------------------------- a review's parts in code
def _review_rows():
    """Two years of a small distributor's trial balance: income before taxes $38,500 this year ($21,000 last)."""
    def row(number, name, kind, group, cur, pri):
        side = "debit" if kind in ("asset", "expense") else "credit"
        return {"number": number, "name": name, "kind": kind, "group": group, side: D(cur), f"prior_{side}": D(pri)}
    return [row("1010", "Bank", "asset", "cash", "50000", "40000"),
            row("1060", "Receivables", "asset", "receivables", "20000", "10000"),
            row("2100", "Payables", "liability", "payables", "9000", "9000"),
            row("3100", "Retained earnings", "equity", "retained-earnings", "30000", "20000"),
            row("4000", "Sales", "revenue", "revenue", "200000", "160000"),
            row("5000", "Cost of sales", "expense", "cost-of-sales", "120000", "100000"),
            row("5300", "Telephone", "expense", "operating", "1500", "1000"),
            row("5400", "Wages", "expense", "operating", "40000", "38000"),
            row("5900", "Income taxes", "expense", "income-tax", "6000", "3000")]


def test_materiality_the_analytical_procedures_and_the_ratios_are_worked_out_in_code(firm):
    asr = _assurance(firm)
    rows = _review_rows()
    # revenue $200,000; expenses $167,500 (taxes $6,000 among them): income $32,500, $38,500 before taxes
    assert asr.materiality_of(rows, "pre-tax-income", D("5")) == (D("38500.00"), D("1925.00"))
    assert asr.materiality_of(rows, "revenue", "1") == (D("200000.00"), D("2000.00"))
    assert asr.materiality_of(rows, "total-assets", D("2")) == (D("70000.00"), D("1400.00"))
    assert asr.materiality_of(rows, "expenses", D("1")) == (D("167500.00"), D("1675.00"))
    assert asr.materiality_of(rows, "equity", D("2")) == (D("61000.00"), D("1220.00"))
    assert asr.materiality_of(rows, "pre-tax-income", None) == (D("38500.00"), None)
    assert asr.materiality_of(rows, None, D("5")) == (None, None)
    # a loss: materiality is a share of its size
    loss = [{"kind": "revenue", "credit": D("1000")}, {"kind": "expense", "debit": D("3000")}]
    assert asr.materiality_of(loss, "pre-tax-income", D("5")) == (D("-2000.00"), D("100.00"))
    # flagged at a tenth of last year and half of materiality ($962.50): telephone moved by half but by $500, wages
    # by $2,000 but a twentieth; retained earnings are left out
    got = {r["account"]: r["flag"] for r in asr.analytic_rows(rows, D("1925.00"))}
    assert got == {"1010 Bank": "Up 25%", "1060 Receivables": "Up 100%", "2100 Payables": None, "4000 Sales": "Up 25%",
                   "5000 Cost of sales": "Up 20%", "5300 Telephone": None, "5400 Wages": None,
                   "5900 Income taxes": "Up 100%"}
    # the ratios, flagged at a fifth: no inventory, so no days in it
    assert {r["ratio"]: (r["current"], r["prior"], r["flag"]) for r in asr.ratio_rows(rows)} == {
        "Gross margin (%)": (D("40.00"), D("37.50"), None), "Net margin (%)": (D("16.25"), D("11.25"), "Up 44%"),
        "Current ratio (times)": (D("7.78"), D("5.56"), "Up 40%"), "Days receivable": (D("36.50"), D("22.81"),
                                                                                         "Up 60%"),
        "Days payable": (D("27.38"), D("32.85"), None)}
    # what the agent is asked about: each flag by name and how it moved, numbered, never a figure
    asked = asr.to_ask({"figures": asr.analytic_rows(rows, D("1925.00")), "ratios": asr.ratio_rows(rows)})
    assert [(a["n"], a["about"], a["moved"]) for a in asked] == [
        (1, "Bank", "went up"), (2, "Receivables", "went up"), (3, "Sales", "went up"), (4, "Cost of sales", "went up"),
        (5, "Income taxes", "went up"), (6, "Net margin (%)", "went up"), (7, "Current ratio (times)", "went up"),
        (8, "Days receivable", "went up")]


def test_the_questions_for_management_carry_no_figure_and_one_for_each_flag(firm):
    asr = _assurance(firm)
    ctxview = {"context": {"open": {"for_asking": {"to_ask": [{"n": 1, "about": "Bank", "moved": "went up"},
                                                              {"n": 2, "about": "Equipment",
                                                               "moved": "is new this year"}]}}}}

    def guard(*questions):
        return asr.guard_assurance_inquiries({"questions": list(questions), "summary": "Two questions."}, ctxview)
    assert guard("1: What explains the increase in cash at the year end?", "2. Why was equipment bought?") == []
    assert any("question 1 is written 2 times" in p for p in guard("1: Why?", "1: Why again?", "2: And?"))
    assert any("there is no flag 3 (they are 1, 2)" in p for p in guard("1: Why?", "2: And?", "3: More?"))
    assert any("no question for 2" in p for p in guard("1: Why?"))
    assert any('question 1 has a figure in it, after "did cash rise by"' in p
               for p in guard("1: Why did cash rise by $19,000?", "2: And?"))
    assert any("question 2 has a figure in it" in p for p in guard("1: Why?", "2: What was bought in 2025?"))
    assert any("question 1 has an HTML tag" in p for p in guard("1: <b>Why</b>?", "2: And?"))
    assert any("question 2 is 404 characters" in p for p in guard("1: Why?", "2: " + "a" * 404))
    out = asr.standin_assurance_inquiries(ctxview)
    assert out["questions"] == [
        "1: Bank went up compared with last year. What explains the change: what happened in the business, or how it "
        "was recorded?",
        "2: Equipment is new this year. What explains the change: what happened in the business, or how it was "
        "recorded?"]
    assert asr.guard_assurance_inquiries(out, ctxview) == []
    assert asr.standin_assurance_inquiries({"context": {"open": {"for_asking": {"to_ask": []}}}})["escalate"]


def test_a_review_report_is_worded_for_its_conclusion_and_its_basis(firm):
    asr = _assurance(firm)
    f = {"year_end": "2025-12-31", "basis": "aspe", "modification_basis": "Inventory of $40,000 is stated at its "
         "selling price, not the lower of cost and net realizable value."}

    def report(conclusion, **more):
        return asr.review_report({**f, "conclusion": conclusion, **more}, "Bluewater Supply Ltd.", True)
    qualified = report("qualified")
    assert "### Basis for Qualified Conclusion\n\nInventory of $40,000" in qualified
    assert "### Qualified Conclusion" in qualified and "except for the effects of the matter" in qualified
    assert "except for the possible effects of the matter" in report("qualified-scope")
    adverse = report("adverse")
    assert "### Adverse Conclusion" in adverse and ("due to the significance of the matter described in the Basis for "
                                                    "Adverse Conclusion paragraph, the financial statements do not "
                                                    "present fairly") in adverse
    disclaimer = report("disclaimer")
    assert disclaimer.count("We were engaged to review the accompanying financial statements") == 1
    assert "Accordingly, we do not express a conclusion on these financial statements." in disclaimer
    assert "we do not express an audit opinion" not in disclaimer and "We have reviewed" not in disclaimer
    # a special-purpose basis: the conclusion is on its preparation, and an emphasis of matter says what it is for
    special = report("unmodified", basis="income-tax", intended_use="The bank that lends to the business.")
    assert ("financial statements are not prepared, in all material respects, in accordance with the basis of "
            "accounting described in Note 1 to the financial statements.") in special
    assert "### Emphasis of Matter – Basis of Accounting" in special
    assert "The financial statements are prepared for the bank that lends to the business." in special
    # a business with an owner: its owner is addressed, and its equity is the owner's
    owned = asr.review_report({**f, "conclusion": "unmodified"}, "Bob's Diner", False)
    assert "To the owner of Bob's Diner" in owned and "statements of income, owner's equity and cash flows" in owned


def test_accounting_1_21_proposes_the_assurance_agent_s_questions_skill(firm):
    mod = firm.pack.module
    anne = firm.member("anne")
    assert "1.23-assurance-agent-asks" in mod.UPGRADES
    assert mod.upgrade_assurance_agent_asks(firm, anne) == {"profiles_proposed": 0}  # it has it already
    # a 1.20 hub: the agent words memos only; the upgrade proposes the new skill beside it, for a policy owner
    row = firm.db.members.get("assurance-agent")
    firm.db.members.set("assurance-agent", {"profile": {**row["profile"], "skills": ["assurance-memo"]}})
    assert mod.upgrade_assurance_agent_asks(firm, anne) == {"profiles_proposed": 1}
    assert firm.member("assurance-agent")["profile"]["skills"] == ["assurance-memo"]
    assert firm.agent_profile_proposal("assurance-agent")["profile"]["skills"] == ["assurance-memo",
                                                                                   "assurance-inquiries"]
    assert mod.upgrade_assurance_agent_asks(firm, anne) == {"profiles_proposed": 0}


# ================================================================================================ an audit (1.25)
RELEASE = "I approve sending this confirmation"
APPROVE_PROC = "I reviewed this audit procedure and approve it for the library"
EQR_SIGN = "I completed the engagement quality review"


def _audit_file(firm, **more):
    """The print shop's 2025 audit: engagement partner Anne, with Priya on the team, Nicole (a partner off the team) its
    quality reviewer; each declared their independence, Anne accepted it and the client signed. Its file, in planning."""
    anne = firm.member("anne")
    cref = _print_shop(firm)
    eref = _assured(firm, cref, "audit", **({"quality_reviewer": "nicole"} | more))
    firm.move_record(anne, eref, "independence")
    run_all_local(firm, log=quiet)
    for who in ("anne", "priya", "nicole"):
        _declare(firm, cref, eref, who)
    firm.move_record(anne, eref, "drafting", {"acceptance_note": "An audit for the bank; the team is independent."},
                     signature=ACCEPT)
    run_all_local(firm, log=quiet)
    _sign(firm, cref, eref)
    run_all_local(firm, log=quiet)
    fref, _ = _one(firm, "EngagementFile", cref)
    return cref, eref, fref


def _risks(firm, fref):
    return {r.get("presumed") or r["description"][:12]: (f"AuditRisk/{r['id']}", r)
            for r in firm.records.search("AuditRisk", limit=None) if firm.pack.module._ref(r["file"]) == fref}


def _procedure(firm, code):
    got = [p for p in firm.records.search("AuditProcedure", limit=None) if p["code"] == code]
    assert len(got) == 1, (code, got)
    return f"AuditProcedure/{got[0]['id']}", got[0]


def test_an_audit_is_accepted_with_a_quality_reviewer_off_its_team_who_declares_their_independence(firm):
    anne, priya, sophie = firm.member("anne"), firm.member("priya"), firm.member("sophie")
    cref = _print_shop(firm)
    # the firm's policy gives every audit a quality review: its engagement names a reviewer, and not from the team
    assert firm.pack.module.lib.audit.quality_review_kinds(firm) == ("audit",)
    eref = _assured(firm, cref, "audit")
    firm.move_record(anne, eref, "independence")
    run_all_local(firm, log=quiet)
    for who in ("anne", "priya"):
        _declare(firm, cref, eref, who)
    with _no("name its quality reviewer, a partner who is not on the engagement team"):
        firm.move_record(anne, eref, "drafting", {"acceptance_note": "Known client."}, signature=ACCEPT)
    with _no("the engagement quality reviewer is not one of the team"):
        firm.update_record(sophie, eref, {**_read(firm, eref), "quality_reviewer": "priya"})
    firm.update_record(sophie, eref, {**_read(firm, eref), "quality_reviewer": "nicole"})
    # the reviewer is asked to declare, as the team is, and the audit waits for them
    firm.move_record(anne, eref, "acceptance")
    firm.move_record(anne, eref, "independence")
    run_all_local(firm, log=quiet)
    got = _declarations(firm, cref, eref)
    assert sorted(got) == ["anne", "nicole", "priya"]
    with _no("the engagement quality reviewer declares their independence of the client first"):
        firm.move_record(anne, eref, "drafting", {"acceptance_note": "Known client."}, signature=ACCEPT)
    _declare(firm, cref, eref, "nicole")
    # a review is not given one: the firm's policy names audits
    review = _assured(firm, cref, "review")
    firm.move_record(anne, review, "independence")
    run_all_local(firm, log=quiet)
    assert sorted(_declarations(firm, cref, review)) == ["anne", "priya"]
    firm.move_record(anne, eref, "drafting", {"acceptance_note": "An audit for the bank."}, signature=ACCEPT)
    run_all_local(firm, log=quiet)
    assert _read(firm, eref)["status"] == "proposed"


def _approve(firm, code, who="rob"):
    ref, p = _procedure(firm, code)
    if p["status"] != "approved":
        firm.move_record(firm.member(who), ref, "approved", signature=APPROVE_PROC)
    return ref


def _planned(firm, cref, fref):
    """Planning done on the audit: the library's procedures approved, each risk answered, the papers reviewed and
    materiality chosen (5% of income before taxes; performance materiality and clearly trivial at their usual shares),
    and the file moved to the work. The refs of the risks."""
    rob, priya = firm.member("rob"), firm.member("priya")
    refs = {c: _approve(firm, c) for c in ("REV-1", "CASH-1", "JE-1", "MGT-1", "EXP-1")}
    risks = _risks(firm, fref)
    firm.move_record(priya, risks["revenue"][0], "responded", {
        "response": "Vouch a sample of sales to invoices and cash, and test cut-off.",
        "procedures": [refs["REV-1"]]})
    firm.move_record(priya, risks["override"][0], "responded", {
        "response": "Test the journal entries code picks out, and review estimates for bias.",
        "procedures": [refs["JE-1"], refs["MGT-1"]]})
    run_all_local(firm, log=quiet)
    cash = firm.create_record(priya, "AuditRisk", {
        "file": fref, "area": "cash", "assertions": ["existence"], "description": "The bank balance is overstated.",
        "inherent": "moderate", "status": "identified"})
    firm.move_record(priya, f"AuditRisk/{cash['id']}", "responded", {
        "response": "Confirm the balance with the bank.", "procedures": [refs["CASH-1"]]})
    run_all_local(firm, log=quiet)
    for ref in ("A-1", "A-2", "A-3"):
        _reviewed(firm, _paper(firm, fref, ref)[0])
    f = _read(firm, fref)
    firm.update_record(rob, fref, {**f, "materiality_benchmark": "pre-tax-income", "materiality_percent": D("5")})
    firm.move_record(rob, fref, "fieldwork")
    run_all_local(firm, log=quiet)
    return refs


def test_an_audit_plans_materiality_risks_and_procedures_from_the_library_before_the_work(firm):
    asr, aud = _assurance(firm), firm.pack.module.lib.audit
    anne, priya, rob, nicole = (firm.member(m) for m in ("anne", "priya", "rob", "nicole"))
    cref, eref, fref = _audit_file(firm)
    f = _read(firm, fref)
    assert (f["kind"], f["status"], f["quality_reviewer"]) == ("audit", "planning", "nicole")

    # the papers an audit's planning starts with: two memos the agent drafts (no figure in either), and the plan
    a1, memo = _paper(firm, fref, "A-1")
    a2, controls = _paper(firm, fref, "A-2")
    a3, plan = _paper(firm, fref, "A-3")
    assert "CAS 240" in memo["body"] and "reasonable assurance" in memo["body"] and "It is not a review." in memo["body"]
    assert "### The control environment" in controls["body"] and "CAS 315" in controls["body"]
    assert asr._figure_at(memo["body"]) is None and asr._figure_at(controls["body"]) is None
    assert (memo["drafted_by"], controls["drafted_by"]) == ("assurance-agent", "assurance-agent")
    assert (plan["kind"], plan["prepare"], plan["area"]) == ("plan", "code", "planning")
    # the standard presumes two fraud risks: code puts them on the file, each significant
    risks = _risks(firm, fref)
    assert sorted(risks) == ["override", "revenue"]
    assert all(r["significant"] and r["fraud"] and r["status"] == "identified" for _, r in risks.values())
    assert risks["revenue"][1]["area"] == "revenue" and risks["override"][1]["area"] == "statements"
    # the library, made as drafts: none is linked until a partner or manager approves it, signed
    _, rev = _procedure(firm, "REV-1")
    assert (rev["status"], rev["kind"], rev["sample_method"]) == ("draft", "sample", "mus")
    with _no("is not approved in the library"):
        firm.move_record(priya, risks["revenue"][0], "responded", {
            "response": "Vouch sales.", "procedures": [_procedure(firm, "REV-1")[0]]})
    # a procedure's approval is a signed one, never by whoever wrote it, and only a partner or manager gives it
    with _no("whoever wrote or changed this record does not also approve it"):
        proc = _procedure(firm, "JE-1")[0]
        firm.update_record(rob, proc, {**_read(firm, proc), "name": "Journal entries: test those picked out"})
        firm.move_record(rob, proc, "approved", signature=APPROVE_PROC)
    with _no("needs the partner (CPA) or manager (reviewer) role"):
        firm.move_record(priya, _procedure(firm, "REV-1")[0], "approved", signature=APPROVE_PROC)
    _approve(firm, "JE-1", "nicole")
    # the presumption of improper revenue recognition may be rebutted, with reasons; management override never
    with _no("only the presumed risk of improper revenue recognition is rebutted"):
        firm.move_record(priya, risks["override"][0], "rebutted", {"rebuttal": "No override risk here."})
    with _no("a significant risk is answered by procedures from the library"):
        firm.move_record(priya, risks["revenue"][0], "responded", {"response": "Test it."})

    # planning is not done until each risk is answered, the plan lists them, materiality is chosen and the quality
    # reviewer is off the team
    for ref in ("A-1", "A-2"):
        _reviewed(firm, _paper(firm, fref, ref)[0])
    with _no("each risk on the file is answered first"):
        firm.move_record(rob, fref, "fieldwork")
    refs = {c: _approve(firm, c) for c in ("REV-1", "CASH-1", "MGT-1")}
    refs["JE-1"] = _procedure(firm, "JE-1")[0]
    firm.move_record(priya, risks["revenue"][0], "responded", {
        "response": "Vouch a sample of sales to invoices and cash, and test cut-off.", "procedures": [refs["REV-1"]]})
    firm.move_record(priya, risks["override"][0], "responded", {
        "response": "Test the journal entries code picks out, and review estimates for bias.",
        "procedures": [refs["JE-1"], refs["MGT-1"]]})
    run_all_local(firm, log=quiet)
    # the plan paper lists each risk against the procedures that answer it, in code
    plan = _read(firm, a3)
    assert [(r["area"], r["procedure"]) for r in plan["plan"]] == [
        ("Revenue", "REV-1 Revenue: vouch sales to invoices and cash receipts"),
        ("The statements as a whole", "JE-1 Journal entries: test those picked out"),
        ("The statements as a whole", "MGT-1 Estimates and unusual transactions: review for management bias")]
    assert plan["plan"][0]["rating"] == "High inherent risk, significant, fraud"
    # a risk answered after the plan was reviewed leaves the plan out of date: it is reviewed again
    _reviewed(firm, a3, "The plan answers each risk.")
    cash = firm.create_record(priya, "AuditRisk", {
        "file": fref, "area": "cash", "assertions": ["existence"], "description": "The bank balance is overstated.",
        "inherent": "moderate", "status": "identified"})
    firm.move_record(priya, f"AuditRisk/{cash['id']}", "responded", {
        "response": "Confirm the balance with the bank.", "procedures": [_approve(firm, "CASH-1")]})
    run_all_local(firm, log=quiet)
    firm.update_record(rob, fref, {**_read(firm, fref), "materiality_benchmark": "pre-tax-income",
                                   "materiality_percent": D("5")})
    with _no("the audit plan paper (A-3) does not list the risks as they are now"):
        firm.move_record(rob, fref, "fieldwork")
    firm.move_record(anne, a3, "preparing", {"note": "The cash risk was added after the review."})
    run_all_local(firm, log=quiet)
    assert [r["procedure"][:6] for r in _read(firm, a3)["plan"]] == ["REV-1 ", "JE-1 J", "MGT-1 ", "CASH-1"]
    _reviewed(firm, a3, "The plan answers each risk, the bank's too.")
    # materiality, performance materiality and what is clearly trivial are code's: 5% of $19,600, then 75% and 5% of it
    firm.move_record(rob, fref, "fieldwork")
    run_all_local(firm, log=quiet)
    f = _read(firm, fref)
    assert (f["status"], f["materiality_base"], f["materiality"]) == ("fieldwork", D("19600.00"), D("980.00"))
    assert (f["performance_percent"], f["performance_materiality"]) == (D("75"), D("735.00"))
    assert (f["trivial_percent"], f["trivial"]) == (D("5"), D("49.00"))
    # planning's letter went to those charged with governance (CAS 260), naming the significant risks
    assert f["governance_planning_on"] and f["governance_planning_pdf"]
    letter = next(c for c in firm.records.search("Communication", subject=cref, limit=None)
                  if c["subject"].startswith("Our audit of the year ended December 31, 2025: its planned scope"))
    assert letter["channel"] == "portal"


def _finish_papers(firm, fref, skip=()):
    """Each paper on the file not yet reviewed (but those in ``skip``, by reference) prepared as its kind asks and
    reviewed by someone who did not prepare it: the flags answered and explained, the checklists and the items tested
    agreeing, a procedure and a memo with its words."""
    papers = sorted(firm.records.search("WorkingPaper", limit=None), key=lambda w: w["ref"])
    for w in papers:
        if firm.pack.module._ref(w["file"]) != fref or w["ref"] in skip or w["status"] == "reviewed":
            continue
        ref = f"WorkingPaper/{w['id']}"
        values = {}
        if w.get("inquiries"):
            values["inquiries"] = [{**q, "answer": q.get("answer") or "As the business grew.",
                                    "explained": q.get("explained") or "yes"} for q in w["inquiries"]]
        if w["kind"] == "checklist":
            values["checklist"] = [{**r, "answer": r.get("answer") or "yes"} for r in w["checklist"]]
        if w.get("sample"):
            values["sample"] = [{**r, "result": r.get("result") or "agrees"} for r in w["sample"]]
        if not any((w.get("body"), w.get("figures"), w.get("checklist"), w.get("plan"), w.get("sample"), values)):
            values["body"] = "Done: no exceptions."
        if values:
            firm.update_record(firm.member(w["preparer"]), ref, {**_read(firm, ref), **values})
        _reviewed(firm, ref)


def test_an_audit_selects_its_samples_tests_its_journal_entries_and_confirms_its_balances_in_code(firm):
    aud = firm.pack.module.lib.audit
    anne, priya, rob, nicole = (firm.member(m) for m in ("anne", "priya", "rob", "nicole"))
    cref, eref, fref = _audit_file(firm)
    _planned(firm, cref, fref)
    _year_final(firm, cref)
    # the year final, materiality is worked out again from it: 5% of $18,600, and performance and trivial from that
    f = _read(firm, fref)
    assert (f["materiality"], f["performance_materiality"], f["trivial"]) == (D("930.00"), D("697.50"), D("46.50"))
    papers = {w["ref"]: w for w in firm.records.search("WorkingPaper", subject=cref, limit=None)}
    # the papers an audit makes with the year: those of a review, the journal entries, a paper for each procedure the
    # risks link (the sample, the confirmation, the estimates); none for the procedure that is the journal entries
    assert sorted(papers) == ["A-1", "A-2", "A-3", "B-1", "B-2", "B-3", "B-4", "B-5", "B-6", "B-7", "B-8", "C-1",
                              "C-2", "E-CASH-1", "E-MGT-1", "E-REV-1", "F-1"]
    assert len(papers["C-2"]["checklist"]) == len(aud.AUDIT_INQUIRIES)
    assert "CAS 520" in papers["C-1"]["instructions"] and papers["C-1"]["inquiries"]

    # the sample: sized in code from performance materiality over the assurance factor of the risk it answers (revenue
    # fraud is a high risk: 3.0), selected by monetary unit from a seed that is recorded, so it is selected again
    rev_ref, rev = f"WorkingPaper/{papers['E-REV-1']['id']}", papers["E-REV-1"]
    assert (rev["kind"], rev["sample_method"], rev["sample_factor"], rev["sample_interval"]) == (
        "sample", "mus", D("3.00"), D("232.50"))
    assert (rev["population"], rev["population_count"]) == (D("30000.00"), 1)
    assert [(r["item"], r["amount"], r["why"]) for r in rev["sample"]] == [
        ("JE-2025-0001 2025-03-31 By hand", D("30000.00"), "Larger than the interval: tested in full")]
    entries = aud.year_entries(firm, cref, date(2025, 1, 1), date(2025, 12, 31))
    accounts = firm.pack.module.lib.ledger.accounts_of(firm, cref)
    again = aud.select(aud.gl_items(entries, accounts, "revenue"), "mus", rev["sample_interval"], rev["sample_seed"])
    assert [(r["item"], r["amount"]) for r in again["rows"]] == [(r["item"], r["amount"]) for r in rev["sample"]]
    # the cash procedure and the estimates are a person's: a paper each, with what to do
    assert papers["E-CASH-1"]["kind"] == papers["E-MGT-1"]["kind"] == "procedure"
    assert "Confirm each bank balance" in papers["E-CASH-1"]["instructions"]

    # the journal entries code picked out, each by the criteria it meets (the entries were keyed in after the year
    # end, so each was posted after it)
    je = papers["F-1"]
    assert (je["kind"], je["sample_method"], je["population_count"]) == ("journal-entries", "criteria", 8)
    why = {r["item"].split()[0]: set(r["why"].split("; ")) for r in je["sample"]}
    assert sorted(why) == [f"JE-2025-000{n}" for n in range(1, 9)]
    assert "Weekend" in why["JE-2025-0003"] and "Weekend" in why["JE-2025-0004"]  # Saturday March 15, May 31
    assert not any("Weekend" in w for k, w in why.items() if k not in ("JE-2025-0003", "JE-2025-0004"))
    assert {k for k, w in why.items() if "Round amount" in w} == {f"JE-2025-000{n}" for n in (2, 3, 7, 8)}
    assert why["JE-2025-0005"] == {"Posted after the year end"}

    # the request to confirm the bank balance: drafted, with the books' balance, for the team to name the party on
    cref_conf, conf = _one(firm, "BalanceConfirmation", cref)
    assert (conf["kind"], conf["account"], conf["balance"], conf["as_of"], conf["status"], conf["send_how"]) == (
        "bank", "1010 Bank", D("27100.00"), "2025-12-31", "draft", "email")
    with _no("the party's own email address is named first"):
        firm.move_record(priya, cref_conf, "approval", {"send_how": "email"})
    firm.move_record(priya, cref_conf, "approval", {"send_how": "email", "email": "confirmations@firstbank.example"})
    run_all_local(firm, log=quiet)
    # the gate: nothing is sent until a partner or manager who did not prepare it signs its release
    assert [m for m in firm.db.outbox.find({}) if m["recipient"] == cref_conf] == []
    with _no("moving it to sent is signed 'I approve sending this confirmation': sign it with that meaning"):
        firm.move_record(rob, cref_conf, "sent")
    with _no("needs the partner (CPA) or manager (reviewer) role"):
        firm.move_record(priya, cref_conf, "sent", signature=RELEASE)
    with pytest.raises(ValueError, match="the release is not signed by a partner or manager"):
        aud.act_confirmation_send(firm.engine, {"id": "x", "record": cref_conf}, None, {}, rob)
    assert [m for m in firm.db.outbox.find({}) if m["recipient"] == cref_conf] == []
    firm.move_record(rob, cref_conf, "sent", signature=RELEASE)
    run_all_local(firm, log=quiet)
    conf = _read(firm, cref_conf)
    assert (conf["status"], conf["approved_by"], conf["prepared_by"]) == ("sent", "rob", "priya")
    assert conf["letter_pdf"] and conf["sent_on"]
    # sent through the outbox to the party's own address (never the client's), the request attached
    out = [m for m in firm.db.outbox.find({}) if m["recipient"] == cref_conf]
    assert len(out) == 1 and (out[0]["channel"], out[0]["address"], len(out[0]["files"])) == (
        "email", "confirmations@firstbank.example", 1)
    assert "please confirm to us directly the balance of the account (1010 Bank) as at December 31, 2025" in out[0]["body"]
    assert "The entity's records show: $27,100.00." in out[0]["body"]
    assert not [m for m in firm.db.outbox.find({}) if m["recipient"] == cref and "confirm" in m["subject"].lower()]
    # whoever prepared one does not release it, whatever their role (the code's own gate too, from the track)
    assert aud._release(firm, cref_conf, conf) == ("rob", None)
    assert aud._release(firm, cref_conf, {**conf, "prepared_by": "rob"}) == (
        None, "whoever prepared a confirmation does not release it")
    other = firm.create_record(priya, "BalanceConfirmation", {
        "file": fref, "party": "Harbour Lending Ltd.", "kind": "loan", "account": "Loan", "as_of": "2025-12-31",
        "balance": D("5000.00"), "send_how": "paper", "status": "draft"})
    paper_ref = f"BalanceConfirmation/{other['id']}"
    run_all_local(firm, log=quiet)
    firm.move_record(priya, paper_ref, "approval", {"send_how": "paper"})
    run_all_local(firm, log=quiet)
    firm.move_record(rob, paper_ref, "sent", signature=RELEASE)
    run_all_local(firm, log=quiet)
    # on paper, the letter is made for the firm to post: nothing goes to the outbox
    paper = _read(firm, paper_ref)
    assert (paper["status"], paper["approved_by"]) == ("sent", "rob") and paper["letter_pdf"]
    assert [m for m in firm.db.outbox.find({}) if m["recipient"] == paper_ref] == []
    # the replies are recorded (by email, or from the paper): a balance that differs says why
    with _no("the balance they confirmed differs from the books: say why"):
        firm.move_record(priya, cref_conf, "replied", {"confirmed_balance": D("26900.00"), "replied_on": "2026-01-20",
                                                       "reply_how": "email"})
    firm.move_record(priya, cref_conf, "replied", {"confirmed_balance": D("26900.00"), "replied_on": "2026-01-20",
                                                   "reply_how": "email", "explanation": "A cheque of $200 was "
                                                   "outstanding at the year end."})
    run_all_local(firm, log=quiet)
    replied = _read(firm, cref_conf)
    assert replied["status"] == "replied" and aud.confirmation_difference(replied) == D("-200.00")
    assert aud.summary_confirmation(replied) == "bank · $27,100.00 · differs by $200.00"
    firm.move_record(priya, paper_ref, "no-reply", {"alternative": "Read the lender's statements and the loan "
                                                                 "agreement; the balance agrees."})
    # the work is not done while a request waits for its reply
    third = firm.create_record(priya, "BalanceConfirmation", {"file": fref, "party": "The lawyer", "kind": "legal",
                                                     "as_of": "2025-12-31", "send_how": "paper", "status": "draft"})
    run_all_local(firm, log=quiet)
    _finish_papers(firm, fref)
    with _no("each confirmation is replied to first"):
        firm.move_record(priya, fref, "completion")
    firm.move_record(priya, f"BalanceConfirmation/{third['id']}", "withdrawn", {"note": "No claims: the client says so."})
    firm.move_record(priya, fref, "completion")
    assert _read(firm, fref)["status"] == "completion"


def _audit_fieldwork(firm):
    """The audit with its year final, in fieldwork: the papers made, nothing prepared yet."""
    cref, eref, fref = _audit_file(firm)
    _planned(firm, cref, fref)
    _year_final(firm, cref)
    return cref, eref, fref


def test_misstatements_are_made_from_what_differs_and_projected_and_totalled_against_materiality(firm):
    aud = firm.pack.module.lib.audit
    anne, priya, rob = firm.member("anne"), firm.member("priya"), firm.member("rob")
    cref, eref, fref = _audit_fieldwork(firm)
    f = _read(firm, fref)
    assert (f["materiality"], f["performance_materiality"], f["trivial"]) == (D("930.00"), D("697.50"), D("46.50"))
    # a paper's items tested: each says whether it agrees, and one that differs says by how much, and why
    rev, w = _paper(firm, fref, "E-REV-1")
    with _no("each item tested says whether it agrees with its support first"):
        firm.move_record(priya, rev, "review", {"conclusion": "Tested."})
    row = {**w["sample"][0], "result": "agrees", "difference": D("5.00")}
    firm.update_record(priya, rev, {**_read(firm, rev), "sample": [row]})
    with _no("an item that agrees has no difference"):
        firm.move_record(priya, rev, "review", {"conclusion": "Tested."})
    row = {**row, "result": "differs", "difference": D("1200.00"), "comment": None}
    firm.update_record(priya, rev, {**_read(firm, rev), "sample": [row]})
    with _no("says by how much it is overstated"):
        firm.move_record(priya, rev, "review", {"conclusion": "Tested."})
    row["comment"] = "The invoice is for $28,800.00: sales were booked before a discount."
    firm.update_record(priya, rev, {**_read(firm, rev), "sample": [row]})
    firm.move_record(priya, rev, "review", {"conclusion": "One exception: the discount was not booked."})
    run_all_local(firm, log=quiet)
    mref, m = _one(firm, "Misstatement", cref)
    assert (m["kind"], m["amount"], m["effect"], m["area"], m["status"], m["item"]) == (
        "factual", D("1200.00"), "overstated", "revenue", "open", "E-REV-1#1")
    assert firm.pack.module._ref(m["paper"]) == rev and m["found_on"]
    # sent for review again, it makes no second misstatement
    assert len(aud.misstatements_of(firm, fref)) == 1
    firm.move_record(anne, rev, "reviewed", signature=REVIEWED)

    # a sample of small items by monetary unit (interval $1,000 of a $60,000 population): an item that differs is a
    # misstatement (not one below what is clearly trivial, $46.50), and each is projected to the population
    small = firm.pack.module.lib.assurance._paper(firm, rob, {"id": "test"}, _read(firm, fref), "E-SMALL", {
        "name": "Expenses: vouch to invoices", "area": "expenses", "kind": "sample", "prepare": "person",
        "sample_method": "mus", "population": D("60000.00"), "population_count": 150, "sample_interval": D("1000.00"),
        "sample_factor": D("2.30"), "sample_seed": 7,
        "sample": [{"item": "a", "account": "5000 Purchases", "amount": D("400.00"), "why": "Selected at the interval",
                    "result": "differs", "difference": D("40.00"), "comment": "Paid in the wrong month"},
                   {"item": "b", "account": "5000 Purchases", "amount": D("500.00"), "why": "Selected at the interval",
                    "result": "differs", "difference": D("-50.00"), "comment": "Freight not booked"},
                   {"item": "c", "account": "5000 Purchases", "amount": D("300.00"), "why": "Selected at the interval",
                    "result": "agrees", "difference": None, "comment": None}]})
    run_all_local(firm, log=quiet)
    firm.move_record(firm.member(_read(firm, small)["preparer"]), small, "review", {"conclusion": "Two exceptions."})
    run_all_local(firm, log=quiet)
    got = {x["item"]: x for x in aud.misstatements_of(firm, fref)}
    assert sorted(got) == ["E-REV-1#1", "E-SMALL#2", "E-SMALL#projected-over", "E-SMALL#projected-under"]
    assert [(got[k]["kind"], got[k]["amount"], got[k]["effect"]) for k in sorted(got)[1:]] == [
        ("factual", D("50.00"), "understated"), ("projected", D("60.00"), "overstated"),
        ("projected", D("50.00"), "understated")]  # $40 is clearly trivial: not gathered
    # the total, gross (over- and understatements are not netted), against materiality of $930
    totals = aud.misstatement_totals(aud.misstatements_of(firm, fref), f["trivial"])
    assert (totals["not_corrected"], totals["over"], totals["under"], totals["factual"], totals["projected"]) == (
        D("1360.00"), D("1260.00"), D("100.00"), D("1250.00"), D("110.00"))
    assert aud.evaluate(totals["not_corrected"], f["materiality"], f["performance_materiality"]) == "material"
    # management corrects the large one (the entry named): what is left is below performance materiality
    adjusting, _ = _one(firm, "JournalEntry", cref, kind="adjusting")
    with _no("fill in The correcting entry"):
        firm.move_record(rob, mref, "corrected")
    firm.move_record(rob, mref, "corrected", {"entry": adjusting})
    run_all_local(firm, log=quiet)
    totals = aud.misstatement_totals(aud.misstatements_of(firm, fref), f["trivial"])
    assert (totals["corrected"], totals["not_corrected"]) == (D("1200.00"), D("160.00"))
    assert aud.evaluate(totals["not_corrected"], f["materiality"], f["performance_materiality"]) == "clear"
    # the thresholds, to the cent
    assert aud.evaluate(D("929.99"), D("930.00"), D("697.50")) == "close"
    assert aud.evaluate(D("930.00"), D("930.00"), D("697.50")) == "material"
    assert aud.evaluate(D("697.49"), D("930.00"), D("697.50")) == "clear"


def test_an_audit_is_completed_weighed_against_materiality_reviewed_by_someone_off_the_team_and_reported(firm):
    asr, aud = _assurance(firm), firm.pack.module.lib.audit
    anne, priya, rob, nicole = (firm.member(m) for m in ("anne", "priya", "rob", "nicole"))
    cref, eref, fref = _audit_fieldwork(firm)
    # one item differs by $1,200 (a misstatement), and a manager's tested journal entries all agree; the rest is clean
    rev, w = _paper(firm, fref, "E-REV-1")
    firm.update_record(priya, rev, {**w, "sample": [{**w["sample"][0], "result": "differs", "difference": D("1200.00"),
                                                     "comment": "The invoice is for $28,800.00."}]})
    firm.move_record(priya, rev, "review", {"conclusion": "One exception."})
    run_all_local(firm, log=quiet)
    firm.move_record(anne, rev, "reviewed", signature=REVIEWED)
    run_all_local(firm, log=quiet)
    mref, mis = _one(firm, "Misstatement", cref)
    _finish_papers(firm, fref)
    # the bank's confirmation is withdrawn (this test is of the opinion), and the work is done
    firm.move_record(priya, _one(firm, "BalanceConfirmation", cref)[0], "withdrawn", {"note": "Confirmed by the bank's statement."})
    firm.move_record(priya, fref, "completion")
    run_all_local(firm, log=quiet)

    # the work done: the checklists for subsequent events and going concern, and management's representation letter
    d1, events = _paper(firm, fref, "D-1")
    d2, going = _paper(firm, fref, "D-2")
    assert (events["name"], events["area"], events["kind"]) == ("Subsequent events", "completion", "checklist")
    assert len(events["checklist"]) == len(aud.SUBSEQUENT_ITEMS) and len(going["checklist"]) == len(aud.GOING_CONCERN_ITEMS)
    lref, letter = _one(firm, "RepresentationLetter", cref)
    assert (letter["kind"], letter["status"], letter["uncorrected"]) == ("audit", "with-client", D("1200.00"))
    for words in ("your audit of the financial statements of Lighthouse Print Shop Ltd. for the year ended December 31, 2025",
                  "expressing an opinion on whether the financial statements present fairly, in all material respects",
                  "design, implementation and maintenance of internal control to prevent and detect fraud and error",
                  "the effects of the uncorrected misstatements are immaterial, individually and in the aggregate",
                  "- The invoice is for $28,800.00"[:2]):
        assert words in letter["body"], words
    assert "$1,200.00, overstated" in letter["body"]
    _finish_papers(firm, fref)
    # the statements approved, the representations signed
    fs_ref = _one(firm, "FinancialStatements", cref)[0]
    firm.move_record(anne, fs_ref, "with-client", signature=FS_SIGN)
    run_all_local(firm, log=quiet)
    _sign(firm, cref, fs_ref)
    _sign(firm, cref, lref)
    run_all_local(firm, log=quiet)
    assert _read(firm, fref)["represented_on"]

    # a reviewer's note left open keeps the report from being drafted
    note = "ReviewNote/" + firm.create_record(anne, "ReviewNote", {
        "paper": _paper(firm, fref, "A-1")[0], "note": "Which of the years' loans did we ask about?",
        "answer_by": "priya", "status": "open"})["id"]
    run_all_local(firm, log=quiet)
    with _no("every review note is cleared first"):
        firm.move_record(rob, fref, "report")
    firm.move_record(priya, note, "answered", {"answer": "None: the shop has no loans."})
    run_all_local(firm, log=quiet)
    firm.move_record(anne, note, "cleared")
    # the opinion and what the work on going concern supports are chosen; each misstatement is answered
    with _no("the conclusion the work supports is chosen on the file first"):
        firm.move_record(rob, fref, "report")
    f = _read(firm, fref)
    firm.update_record(rob, fref, {**f, "conclusion": "unmodified"})
    with _no("what the work on going concern supports is chosen on the file first"):
        firm.move_record(rob, fref, "report")
    firm.update_record(rob, fref, {**_read(firm, fref), "going_concern": "no-uncertainty"})
    with _no("management has answered each misstatement first"):
        firm.move_record(rob, fref, "report")
    # management leaves the misstatements: with the $1,200 among them, the total reaches materiality and the opinion
    # cannot be unmodified, as a manager sees it from the file's own total
    firm.move_record(rob, mref, "uncorrected", {"reason": "Management says the discount is immaterial."})
    run_all_local(firm, log=quiet)
    assert (_read(firm, mref)["status"], aud.misstatement_totals(aud.misstatements_of(firm, fref),
                                                                 _read(firm, fref)["trivial"])["not_corrected"]) == (
        "uncorrected", D("1200.00"))
    with _no("the misstatements not corrected ($1,200.00) reach materiality ($930.00): the opinion is not unmodified"):
        firm.move_record(rob, fref, "report")
    # going concern: an uncertainty not disclosed cannot go with an unmodified opinion, nor can a basis not appropriate
    firm.update_record(rob, fref, {**_read(firm, fref), "conclusion": "qualified",
                                   "modification_basis": "Sales were overstated by $1,200.", "going_concern":
                                   "uncertainty-not-disclosed"})
    firm.update_record(rob, fref, {**_read(firm, fref), "going_concern": "not-appropriate"})
    with _no("the going concern basis is not appropriate: the opinion is adverse"):
        firm.move_record(rob, fref, "report")
    with _no("names the note that discloses it"):
        firm.update_record(rob, fref, {**_read(firm, fref), "going_concern": "uncertainty"})
    # management corrects it after all (the adjusting entry named): the total falls below performance materiality
    adjusting, _ = _one(firm, "JournalEntry", cref, kind="adjusting")
    firm.move_record(rob, mref, "corrected", {"entry": adjusting})
    run_all_local(firm, log=quiet)
    assert aud.misstatement_totals(aud.misstatements_of(firm, fref), _read(firm, fref)["trivial"])[
        "not_corrected"] == D("0.00")
    firm.update_record(rob, fref, {**_read(firm, fref), "conclusion": "unmodified", "modification_basis": None,
                                   "going_concern": "no-uncertainty"})
    # a misstatement found since management represented: a larger total than the letter's refuses the report
    late = "Misstatement/" + firm.create_record(rob, "Misstatement", {
        "file": fref, "kind": "judgemental", "amount": D("2000.00"), "effect": "overstated",
        "description": "The allowance for doubtful accounts is too low.", "status": "open"})["id"]
    run_all_local(firm, log=quiet)
    firm.move_record(rob, late, "uncorrected", {"reason": "Management disagrees."})
    with _no("more than management represented on ($1,200.00)"):
        firm.move_record(rob, fref, "report")
    firm.move_record(rob, late, "withdrawn", {"note": "Management corrected the allowance in the books."})
    firm.move_record(rob, fref, "report")
    run_all_local(firm, log=quiet)
    f = _read(firm, fref)
    assert f["status"] == "report" and f["report_standard"] == "CAS 700"
    # the report, from its templates: an unmodified opinion
    for words in ("## Independent Auditor's Report", "To the shareholders of Lighthouse Print Shop Ltd.",
                  "### Report on the Audit of the Financial Statements", "### Opinion",
                  "In our opinion, the accompanying financial statements present fairly, in all material respects, the "
                  "financial position of Lighthouse Print Shop Ltd. as at December 31, 2025",
                  "### Basis for Opinion", "Canadian generally accepted auditing standards",
                  "### Responsibilities of Management and Those Charged with Governance",
                  "### Auditor's Responsibilities for the Audit of the Financial Statements",
                  "reasonable assurance"):
        assert words in f["report"], words
    assert "Emphasis of Matter" not in f["report"] and "Basis for Qualified" not in f["report"]
    # the letter to those charged with governance: what the audit found (CAS 260 and 265)
    assert f["governance_on"] and f["governance_pdf"]
    subjects = _subjects(firm, cref)
    assert "Our audit of the year ended December 31, 2025: its findings" in subjects
    assert "Our audit of the year ended December 31, 2025: its planned scope and timing" in subjects
    text = aud.governance_letter(f, "completion", "Lighthouse Print Shop Ltd.", [], aud.misstatement_totals(
        aud.misstatements_of(firm, fref)), [])
    assert "We expect to issue an unmodified opinion, in the form of CAS 700." in text
    assert "corrected, totalling $1,200.00" in text and "We identified no significant deficiency" in text

    # the engagement quality review (CSQM 2), made with the report: for the reviewer the file names, a partner off the
    # team, with the team copied onto it
    qref, qr = _one(firm, "QualityReview", cref)
    assert (qr["reviewer"], qr["team"], qr["engagement_partner"], qr["status"]) == (
        "nicole", ["anne", "priya"], "anne", "reviewing")
    assert len(qr["checklist"]) == len(aud.QUALITY_ITEMS) and all(r["answer"] is None for r in qr["checklist"])
    # the report is not signed until the review is, and the reviewer is never one of the team
    with _no("the engagement quality review is completed and signed first, by the reviewer the file names"):
        firm.move_record(anne, fref, "issued", signature=REPORT_SIGN)
    with _no("is not edited"):  # the file is locked while its report waits for the partner's signature
        firm.update_record(rob, fref, {**_read(firm, fref), "team": ["anne", "priya", "nicole"]})
    with _no("the quality reviewer is not on the engagement team"):
        firm.create_record(rob, "QualityReview", {"file": fref, "client": cref, "reviewer": "priya",
                                                  "team": ["anne", "priya"], "status": "reviewing"},
                           run_id="test")
    assert aud.reviewer_problems(firm, "audit", "priya", ["anne", "priya"]) == [
        "the engagement quality reviewer is on the engagement team: it names a reviewer off the team (CSQM 2)"]
    assert "name its quality reviewer, a partner who is not on the engagement team" in aud.reviewer_problems(
        firm, "audit", None, ["anne"])[0]
    assert aud.reviewer_problems(firm, "audit", "nicole", ["anne", "priya"]) == []
    assert aud.reviewer_problems(firm, "review", None, ["anne"]) == []  # the firm's policy names audits
    # a member of the team cannot sign it, a partner though Anne is: the reviewer completes it
    rows = [{**r, "answer": "yes"} for r in qr["checklist"]]
    firm.update_record(nicole, qref, {**_read(firm, qref), "checklist": rows})
    with _no("does not also do this"):
        firm.move_record(anne, qref, "completed", {"conclusion": "The judgements were appropriate."},
                         signature=EQR_SIGN)
    with _no("needs the partner (CPA) role"):
        firm.move_record(priya, qref, "completed", {"conclusion": "The judgements were appropriate."},
                         signature=EQR_SIGN)
    firm.move_record(nicole, qref, "completed", {"conclusion": "Nothing leads me to believe the team's significant "
                                                                "judgements, or its conclusions, were not appropriate."},
                     signature=EQR_SIGN)
    run_all_local(firm, log=quiet)
    qr = _read(firm, qref)
    assert (qr["status"], qr["completed_by"]) == ("completed", "nicole")

    # the engagement partner signs the report, dated after the review: it goes to the client with the statements
    firm.move_record(anne, fref, "issued", signature=REPORT_SIGN)
    run_all_local(firm, log=quiet)
    f = _read(firm, fref)
    assert (f["status"], f["issued_by"]) == ("issued", "anne") and f["issued_on"] >= qr["completed_on"]
    assert f["report_pdf"] and "Our audit engagement report: the year ended December 31, 2025" in _subjects(firm, cref)
    assert _read(firm, eref)["status"] == "closed" and asr.footer_for("audit") == "See the independent auditor's report"

    # assembled and archived: the file is final, and a paper added after is a dated addendum
    firm.move_record(rob, fref, "archived")
    run_all_local(firm, log=quiet)
    f = _read(firm, fref)
    assert f["status"] == "archived"
    assert {w["archived_on"] for w in firm.records.search("WorkingPaper", subject=cref, limit=None)} == {f["archived_on"]}
    with _no("is final"):
        firm.update_record(rob, fref, {**f, "note": "Changed"})
    with _no("its file is archived"):
        firm.move_record(rob, _paper(firm, fref, "A-1")[0], "preparing", {"note": "One more thing."})


def test_accounting_1_25_makes_the_audit_library_as_drafts_for_a_partner_or_manager_to_approve(firm):
    mod = firm.pack.module
    anne, rob = firm.member("anne"), firm.member("rob")
    assert "1.25-audit-library" in mod.UPGRADES and mod.lib.audit.PROCEDURES
    # a 1.24 hub has no library: the upgrade makes the pack's, each a draft; made again, it makes none twice
    assert firm.records.search("AuditProcedure", limit=None) == []
    got = mod.upgrade_audit_library(firm, anne)
    assert len(got["procedures_made"]) == len(mod.lib.audit.PROCEDURES) == 13
    assert {p["status"] for p in firm.records.search("AuditProcedure", limit=None)} == {"draft"}
    assert mod.upgrade_audit_library(firm, anne) == {"procedures_made": []}
    # a procedure is approved by whoever did not write it (the upgrade's author wrote them all), signed, and only by
    # a partner or manager; approved, it is locked, and revised as a draft again
    proc, p = _procedure(firm, "REV-1")
    with _no("whoever wrote or changed this record does not also approve it"):
        firm.move_record(anne, proc, "approved", signature=APPROVE_PROC)
    firm.move_record(rob, proc, "approved", signature=APPROVE_PROC)
    assert _read(firm, proc)["approved_by"] == "rob"
    with _no("is not edited"):
        firm.update_record(rob, proc, {**_read(firm, proc), "name": "Changed"})
    firm.move_record(rob, proc, "draft", {"note": "Wording to change."})
    assert _read(firm, proc)["status"] == "draft"
    # a pack upgraded from 1.24 keeps the firm's policy default: every audit has a quality review
    assert firm.pack.module.lib.audit.quality_review_kinds(firm) == ("audit",)
