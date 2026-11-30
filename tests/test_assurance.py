"""Accounting office 1.20: assurance engagements, and a compilation (CSRS 4200) from acceptance to the archived file.

A compilation, review or audit names its engagement partner, its team and the basis of accounting; a partner asks the
team for their independence (each declares their own, signed) and accepts it once they have. Signed by the client,
it opens its engagement file: the understanding memo (drafted by the assurance agent, with no figure in it), then,
once the year's trial balance is final, the lead sheet code works out and the checklist for reading the statements.
Each paper is reviewed by someone who did not prepare it; a reviewer's question is a review note, answered and
cleared. The client's approval of the statements is management's acknowledgement; code drafts the report in CSRS
4200's words, the engagement partner signs it, and it goes to the client. The file is archived within sixty days and
is final from then on."""

from datetime import date, timedelta
from decimal import Decimal

from conftest import quiet
from test_accounting_office import ACCEPT, _sign
from test_accounting_office import firm  # noqa: F401 - firm is a fixture: the accounting firm's hub
from test_document_intake import _read
from test_ledger import APPROVE, _no, _one
from test_reports import FINAL, FS_SIGN, _print_shop, _subjects
from practicehub.agents.runner import run_all_local

D = Decimal
DECLARE = "I declare that I am independent of this client"
REVIEWED = "I reviewed this working paper"
REPORT_SIGN = "I sign this report for the firm"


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
    with _no("whoever is on its prepared by does not also do this"):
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
