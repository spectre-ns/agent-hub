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
