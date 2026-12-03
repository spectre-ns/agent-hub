"""The accounting-office pack: a T1 walked from the engagement to the notice of assessment, the agents doing what
can be automated (the organizer, reading slips, drafting, the client's letter), people reviewing and signing, the
client approving on the portal, and filing refused to an agent.

Two rules a firm relies on are stated here. Filing is a recorded fact: the hub transmits nothing and makes up no
confirmation number; a partner records the one the tax software gave, signed. And what was reviewed is what the
client authorises and what is filed: a reviewed return is locked, and changing it (a person reopening it, a slip
that comes late) means the review and the client's authorisation again."""

import json
from contextlib import contextmanager
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

import pytest

from conftest import quiet, snapshot_hub
from nova.agents.runner import run_all_local
from nova.hub import Denied, Invalid

PACK = "accounting-office"
REVIEW = "I reviewed this return and it is ready for the client"
FILE = "I authorise filing this return with the CRA"
ACCEPT = "I accept this engagement for the firm"
IMPORTER = {"id": "import:test", "kind": "automation", "name": "Import", "status": "active"}


@contextmanager
def _refused(text):
    """Refused (Invalid), with ``text`` among the reasons given."""
    with pytest.raises(Invalid) as exc:
        yield
    assert any(text in p for p in exc.value.problems), exc.value.problems


def _install_with_rates(hub):
    """The pack installed, and the rates a firm enters (the pack's seed: 2024 and 2025, and Nova Scotia's HST)."""
    hub.install(PACK)
    hub.pack.module.seed_rates(hub, IMPORTER)


@pytest.fixture
def firm(monkeypatch):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    return snapshot_hub("accounting_office", PACK, _install_with_rates)


def _client(firm):
    """A client with last year's return assessed, and this year's engagement accepted and sent to them."""
    sophie = firm.member("sophie")
    c = firm.create_record(sophie, "Individual", {"name": "Sarah MacNeil",
                                              "email": "sarah@example.ca", "birth_date": "1980-02-03",
                                              "services": ["t1"], "partner_in_charge": "anne"})
    cref = f"Individual/{c['id']}"
    firm.create_record(IMPORTER, "TaxSlip", {"client": cref, "year": 2024, "status": "extracted", "slip_type": "T4",
                                             "issuer": "Harbour Logistics Ltd.", "amount": 62000.0,
                                             "tax_deducted": 11800.0})
    firm.create_record(IMPORTER, "T1Return", {"client": cref, "client_name": "Sarah MacNeil", "year": 2024,
                                              "status": "assessed", "total_income": 62000.0, "taxable_income": 62000.0,
                                              "net_refund": 900.0, "assessed_refund": 900.0, "noa_date": "2025-05-20",
                                              "filed_on": "2025-04-10"})
    eng = firm.create_record(sophie, "Engagement", {"client": cref, "client_name": "Sarah MacNeil", "service": "t1",
                                                    "year": 2025, "fee": 350, "status": "acceptance"})
    _accept(firm, f"Engagement/{eng['id']}")
    return cref


def _accept(firm, eref):
    """Anne (partner) accepts the engagement for the firm, signed; the agent writes and sends the letter."""
    firm.move_record(firm.member("anne"), eref, "drafting", {"acceptance_note": "No conflicts; work we do."},
                     signature=ACCEPT)
    run_all_local(firm, log=quiet)


def _engagement(firm, cref, year=2025):
    eng = next(e for e in firm.records.search("Engagement", subject=cref, limit=None) if e["year"] == year)
    return f"Engagement/{eng['id']}"


def _sign(firm, cref, ref, answer="approve"):
    """The client answers on the portal about ``ref``, the one record of theirs they read and chose."""
    return firm.engine.start(firm.member("client-portal"), "client-sign", record=cref,
                             inputs={"about": ref, "answer": answer})


def _run_on(firm, ref, wid):
    """The latest run of ``wid`` on ``ref`` (a run has no started_at: sorting on it picked either of two)."""
    return firm.db.runs.find_one({"workflow_id": wid, "record": ref}, sort=[("created_at", -1), ("root_event", -1)])


def _by(firm, ref, wid, step):
    return (_run_on(firm, ref, wid)["steps"][step] or {}).get("by")


def test_a_t1_walks_from_organizer_to_assessed_agents_doing_the_routine_and_people_signing(firm):
    portal, rob, anne = firm.member("client-portal"), firm.member("rob"), firm.member("anne")
    cref = _client(firm)
    # the client signs the engagement on the portal: the year's return opens, and an agent sends the organizer
    _sign(firm, cref, _engagement(firm, cref))
    run_all_local(firm, log=quiet)
    ret = next(r for r in firm.records.search("T1Return", subject=cref, limit=None) if r["year"] == 2025)
    ref = f"T1Return/{ret['id']}"
    assert ret["status"] == "gathering" and ret["expected_slips"] == ["T4 · Harbour Logistics Ltd."]
    assert _by(firm, ref, "t1-return", "organizer") == "documents-agent"
    # the T4 arrives on the portal: the documents agent reads it; the tax agent drafts the return
    firm.create_record(portal, "TaxSlip", {"client": cref, "status": "received", "source": "portal",
                                           "text": "T4 Statement of Remuneration Paid\nYear: 2025\n"
                                                   "Employer: Harbour Logistics Ltd.\nEmployee: Sarah MacNeil\n"
                                                   "Box 14: 64,500.00\n"
                                                   "Box 22: 12,400.00"})
    run_all_local(firm, log=quiet)
    slip = next(s for s in firm.records.search("TaxSlip", subject=cref, limit=None) if s.get("year") == 2025)
    assert (slip["status"], slip["slip_type"], slip["amount"]) == ("extracted", "T4", 64500.0)
    assert _by(firm, f"TaxSlip/{slip['id']}", "slip-intake", "extract") == "documents-agent"
    # a refund change over the risk line: the draft is held for the agent's sponsor, who approves it
    hold = firm.db.items.find_one({"kind": "hold", "status": "open", "assignee": "priya"})
    assert hold is not None
    firm.engine.decide(firm.member("priya"), hold["id"], "approve", "Checked the T4 against last year.")
    run_all_local(firm, log=quiet)
    run = _run_on(firm, ref, "t1-return")
    assert run["steps"]["draft-flagged"]["by"] == "tax-agent"
    ret = firm.records.read("T1Return", ret["id"])
    assert ret["status"] == "in-review" and ret["total_income"] == 64500.0
    # only a person signs the review, and not on the item: the move on the return's page
    with pytest.raises(Denied, match="only a person signs"):
        firm.move_record(firm.member("tax-agent"), ref, "client-approval", {"review_notes": "x"}, signature=REVIEW)
    review = firm.db.items.find_one({"run_id": run["id"], "step_id": "review", "status": {"$in": ["open", "claimed"]}})
    with pytest.raises(Invalid, match="signed"):
        firm.engine.complete(rob, review["id"], {"review_notes": "ok"})
    firm.move_record(rob, ref, "client-approval", {"review_notes": "Checked the T4."}, signature=REVIEW)
    run_all_local(firm, log=quiet)
    assert _by(firm, ref, "t1-return", "client-letter") == "tax-agent"
    signed = firm.db.events.find_one({"action": "record.signed", "subject": ref}, sort=[("seq", -1)])
    assert signed["actor"] == "rob" and signed["data"]["signed"]["meaning"] == REVIEW
    # the client approves the T183 on the portal
    _sign(firm, cref, ref)
    run_all_local(firm, log=quiet)
    ret = firm.records.read("T1Return", ret["id"])
    assert ret["status"] == "client-signed" and ret["t183_how"] == "portal"
    # an agent never files; the partner files from the firm's tax software and records it here, signed: the hub
    # transmits nothing, so the confirmation number on the return is the one the partner recorded
    filed = {"efile_confirmation": "CRA-7K2M9Q41", "filed_on": "2026-04-21"}
    with pytest.raises(Denied, match="only a person signs"):
        firm.move_record(firm.member("tax-agent"), ref, "filing", filed, signature=FILE)
    with pytest.raises(Denied):
        firm.move_record(rob, ref, "filing", filed, signature=FILE)  # a manager is not a partner
    firm.move_record(anne, ref, "filing", filed, signature=FILE)
    run_all_local(firm, log=quiet)
    ret = firm.records.read("T1Return", ret["id"])
    assert ret["status"] == "filed"
    assert (ret["efile_confirmation"], ret["filed_on"]) == ("CRA-7K2M9Q41", "2026-04-21")
    assert _run_on(firm, ref, "t1-return")["ctx"]["filing-check"]["signed_by"] == "anne"
    (inv,) = firm.records.search("Invoice", subject=cref, limit=None)
    # numbered by the hub as it was sent: the first of its year's series, found by that number
    year = inv["issued_on"][:4]
    assert inv["number"] == f"TW-{year}-0001" == firm.find_key(anne, inv["number"].lower())["number"]
    # the fee as one line, and HST at the rate in force the day it was issued (Nova Scotia's 14% since April 2025)
    assert [(ln["description"], ln["amount"]) for ln in inv["lines"]] == [(inv["description"], Decimal("350"))]
    assert (inv["hst_rate"], inv["hst"], inv["total"]) == (Decimal("0.14"), Decimal("49"), Decimal("399"))
    # the notice of assessment agrees: assessed as filed, and the engagement closes
    firm.create_record(portal, "TaxSlip", {"client": cref, "status": "received", "source": "portal",
                                           "text": f"Notice of Assessment\nTax year: 2025\nIssued by: Canada Revenue "
                                                   f"Agency\nTaxpayer: Sarah MacNeil\nDate: 2026-05-20\n"
                                                   f"Refund: {ret['net_refund']:.2f}\n"
                                                   f"Box 26000: {ret['taxable_income']:.2f}"})
    run_all_local(firm, log=quiet)
    ret = firm.records.read("T1Return", ret["id"])
    assert ret["status"] == "assessed" and ret["assessment_notes"] == "Assessed as filed." and not ret.get("attention")
    eng = next(e for e in firm.records.search("Engagement", subject=cref, limit=None) if e["year"] == 2025)
    assert eng["status"] == "closed"
    # no agent signed anything
    for ev in firm.db.events.find({"action": "record.signed"}):
        assert firm.member(ev["actor"])["kind"] == "person"


def test_the_filing_check_refuses_a_return_no_partner_signed_for_filing(firm):
    mod = firm.pack.module
    cref = _signed_up(firm)
    ret = next(r for r in firm.records.search("T1Return", subject=cref, limit=None) if r["year"] == 2025)
    run = _run_on(firm, f"T1Return/{ret['id']}", "t1-return")
    with pytest.raises(Exception, match="partner"):
        mod.act_t1_filing_recorded(firm.engine, run, None, {}, firm.engine.automation_actor(run))


T4 = ("T4 Statement of Remuneration Paid\nYear: 2025\nEmployer: Harbour Logistics Ltd.\nEmployee: Sarah MacNeil\n"
      "Box 14: 64,500.00\nBox 22: 12,400.00")
LATE_T5 = ("T5 Statement of Investment Income\nYear: 2025\nPayer: Scotiabank\nRecipient: Sarah MacNeil\n"
           "Box 13: 8,000.00")
FILED = {"efile_confirmation": "CRA-7K2M9Q41", "filed_on": "2026-04-21"}


def _the_return(firm, cref):
    return next(r for r in firm.records.search("T1Return", subject=cref, limit=None) if r["year"] == 2025)


def _draft(firm, cref):
    """The agents draft what is on file; the sponsor lets a draft over the risk line through. To in-review."""
    run_all_local(firm, log=quiet)
    for hold in firm.db.items.find({"kind": "hold", "status": "open", "assignee": "priya"}):
        firm.engine.decide(firm.member("priya"), hold["id"], "approve", "Read the flags.")
    run_all_local(firm, log=quiet)
    ret = _the_return(firm, cref)
    assert ret["status"] == "in-review", ret["status"]
    return ret


def _signed_up(firm):
    """The client, with this year's engagement signed on the portal: the year's return is open, gathering."""
    cref = _client(firm)
    _sign(firm, cref, _engagement(firm, cref))
    run_all_local(firm, log=quiet)
    return cref


def _in_review(firm):
    cref = _signed_up(firm)
    firm.create_record(firm.member("client-portal"), "TaxSlip", {"client": cref, "status": "received",
                                                                 "source": "portal", "text": T4})
    return cref, f"T1Return/{_draft(firm, cref)['id']}"


def _authorise(firm, cref, year=2025):
    """The client authorises their return for ``year`` (T183) on the portal."""
    ret = next(r for r in firm.records.search("T1Return", subject=cref, limit=None) if r["year"] == year)
    _sign(firm, cref, f"T1Return/{ret['id']}")
    run_all_local(firm, log=quiet)


def _review_and_authorise(firm, cref, ref):
    """Rob signs the review; the client authorises on the portal. To client-signed."""
    firm.move_record(firm.member("rob"), ref, "client-approval", {"review_notes": "Checked."}, signature=REVIEW)
    run_all_local(firm, log=quiet)
    assert _the_return(firm, cref)["status"] == "with-client"
    _authorise(firm, cref)
    ret = _the_return(firm, cref)
    assert ret["status"] == "client-signed" and ret["t183_signed_on"]
    return ret


def test_filing_is_recorded_with_the_confirmation_the_partner_gives_never_one_the_hub_makes_up(firm):
    """The hub has no EFILE connector. The signed filing move asks for the CRA's confirmation number and the date
    filed, and without them the return is not marked filed and the client is not invoiced."""
    anne = firm.member("anne")
    cref, ref = _in_review(firm)
    _review_and_authorise(firm, cref, ref)
    screen = next(m for m in firm.transition_screen(anne, ref)["may"] if m["to"] == "filing")
    asked = {a["name"]: a["required"] for a in screen["asks"]}
    assert screen["sign"] == FILE and asked["efile_confirmation"] and asked["filed_on"], screen
    for values in ({}, {"efile_confirmation": "CRA-7K2M9Q41"}, {"filed_on": "2026-04-21"},
                   {"efile_confirmation": "  ", "filed_on": "2026-04-21"}):  # a blank number is no number
        with pytest.raises(Invalid, match="fill in"):
            firm.move_record(anne, ref, "filing", values, signature=FILE)
        run_all_local(firm, log=quiet)
        ret = _the_return(firm, cref)
        assert ret["status"] == "client-signed" and not ret.get("efile_confirmation") and not ret.get("filed_on")
        assert not firm.records.search("Invoice", subject=cref, limit=None)
    with pytest.raises(Invalid, match="signed"):  # and never without the partner's signature
        firm.move_record(anne, ref, "filing", FILED)
    firm.move_record(anne, ref, "filing", FILED, signature=FILE)
    run_all_local(firm, log=quiet)
    ret = _the_return(firm, cref)
    assert (ret["status"], ret["efile_confirmation"], ret["filed_on"]) == ("filed", "CRA-7K2M9Q41", "2026-04-21")
    assert len(firm.records.search("Invoice", subject=cref, limit=None)) == 1
    # nothing in the pack transmits or invents a confirmation, and nothing tells staff that it does
    mod = firm.pack.module
    assert not hasattr(mod, "efile_stub") and "efile.transmit" not in mod.ACTIONS
    rt = firm.record_type("T1Return")
    told = " ".join(str(t.get("confirm") or "") + " " + t["label"] for t in rt.lifecycle["transition"])
    assert "sends nothing to the CRA" in told and "is transmitted to the CRA" not in told


def test_a_reviewed_return_is_locked_what_was_reviewed_is_what_is_authorised_and_filed(firm):
    """Once the review is signed nobody edits the return's figures: not before the client authorises it, not after,
    and not once it is filed."""
    ethan, rob, anne = firm.member("ethan"), firm.member("rob"), firm.member("anne")
    cref, ref = _in_review(firm)

    def edit(who, **values):
        return firm.update_record(who, ref, {**firm.records.read(*ref.split("/")), **values})

    with pytest.raises(Invalid, match="is not edited"):  # a review does not change the figures: it sends them back
        edit(rob, net_refund=9999.0)
    firm.move_record(rob, ref, "client-approval", {"review_notes": "Checked."}, signature=REVIEW)
    reviewed = firm.records.read(*ref.split("/"))
    for who in (ethan, rob, anne):
        with pytest.raises(Invalid, match="is not edited"):
            edit(who, net_refund=9999.0, total_income=1.0)
    run_all_local(firm, log=quiet)
    assert _the_return(firm, cref)["status"] == "with-client"
    with pytest.raises(Invalid, match="is not edited"):
        edit(ethan, net_refund=9999.0)
    _authorise(firm, cref)
    assert _the_return(firm, cref)["status"] == "client-signed"
    for who in (ethan, rob, anne):
        with pytest.raises(Invalid, match="is not edited"):
            edit(who, net_refund=9999.0, total_income=1.0)
    with pytest.raises(Invalid, match="is not edited"):  # nor is the client's authorisation written by hand
        edit(ethan, t183_signed_on="2026-01-01")
    firm.move_record(anne, ref, "filing", FILED, signature=FILE)
    run_all_local(firm, log=quiet)
    ret = _the_return(firm, cref)
    assert ret["status"] == "filed"
    for k in ("total_income", "taxable_income", "tax_deducted", "net_refund"):
        assert ret[k] == reviewed[k], k  # what was filed is what was reviewed
    with pytest.raises(Invalid, match="is not edited"):
        edit(anne, net_refund=9999.0, efile_confirmation="OTHER")


def test_a_slip_that_comes_after_the_review_reopens_the_return_it_is_never_filed_with_the_slip_unread(firm):
    """A late slip is not a flag on a return someone can still file: the return goes back to be compared and drafted
    again with the slip in it, the client's T183 is cleared, and filing waits for the review and the client again."""
    portal, rob, anne = firm.member("client-portal"), firm.member("rob"), firm.member("anne")
    cref, ref = _in_review(firm)
    signed = _review_and_authorise(firm, cref, ref)
    firm.create_record(portal, "TaxSlip", {"client": cref, "status": "received", "source": "portal", "text": LATE_T5})
    run_all_local(firm, log=quiet)
    ret = _the_return(firm, cref)
    assert ret["status"] not in ("client-signed", "filing", "filed"), ret["status"]
    assert not ret.get("t183_signed_on") and not ret.get("t183_how")
    assert "T5 · Scotiabank" in ret["note"]
    with pytest.raises((Invalid, Denied)):  # the partner cannot record a filing of the return as it was
        firm.move_record(anne, ref, "filing", FILED, signature=FILE)
    # the next pass drafts it with the slip in it; the earlier review does not stand in for this one
    ret = _draft(firm, cref)
    assert ret["total_income"] == signed["total_income"] + Decimal("8000")
    assert "T5" in (ret.get("flags") or "")
    with pytest.raises((Invalid, Denied)):
        firm.move_record(anne, ref, "filing", FILED, signature=FILE)
    firm.move_record(rob, ref, "client-approval", {"review_notes": "T5 added."}, signature=REVIEW)
    run_all_local(firm, log=quiet)
    assert _the_return(firm, cref)["status"] == "with-client"  # waiting for the client again
    with pytest.raises((Invalid, Denied)):
        firm.move_record(anne, ref, "filing", FILED, signature=FILE)
    _authorise(firm, cref)
    firm.move_record(anne, ref, "filing", FILED, signature=FILE)
    run_all_local(firm, log=quiet)
    ret = _the_return(firm, cref)
    assert ret["status"] == "filed" and ret["total_income"] == signed["total_income"] + Decimal("8000")
    assert len(firm.records.search("Invoice", subject=cref, limit=None)) == 1


@pytest.mark.parametrize("at", ["in-review", "with-client"])
def test_a_slip_that_comes_late_reopens_the_return_wherever_it_waits_before_filing(firm, at):
    portal, rob = firm.member("client-portal"), firm.member("rob")
    cref, ref = _in_review(firm)
    if at == "with-client":
        firm.move_record(rob, ref, "client-approval", {"review_notes": "Checked."}, signature=REVIEW)
        run_all_local(firm, log=quiet)
    before = _the_return(firm, cref)
    assert before["status"] == at
    firm.create_record(portal, "TaxSlip", {"client": cref, "status": "received", "source": "portal", "text": LATE_T5})
    ret = _draft(firm, cref)  # back through comparing and the draft, to a review that has not been signed
    assert ret["total_income"] == before["total_income"] + Decimal("8000") and not ret.get("t183_signed_on")
    runs = [r["id"] for r in firm.db.runs.find({"workflow_id": "t1-return", "record": ref, "status": "running"})]
    assert len(runs) == 1  # one pass walks it now: the one the slip started
    assert firm.db.items.find_one({"run_id": runs[0], "step_id": "review", "status": {"$in": ["open", "claimed"]}})


def test_a_slip_that_comes_after_filing_is_flagged_for_a_person(firm):
    cref, ref = _in_review(firm)
    _review_and_authorise(firm, cref, ref)
    firm.move_record(firm.member("anne"), ref, "filing", FILED, signature=FILE)
    run_all_local(firm, log=quiet)
    firm.create_record(firm.member("client-portal"), "TaxSlip", {"client": cref, "status": "received",
                                                                 "source": "portal", "text": LATE_T5})
    run_all_local(firm, log=quiet)
    ret = _the_return(firm, cref)
    assert ret["status"] == "filed" and "after the return was filed" in ret["attention"]
    assert ret["efile_confirmation"] == "CRA-7K2M9Q41"


@pytest.mark.parametrize("at", ["with-client", "client-signed"])
def test_reopening_a_reviewed_return_for_changes_takes_the_review_and_the_client_s_authorisation_again(firm, at):
    """The way back for a person: "Reopen for changes", by whoever holds the return's work where it waits (the
    partner once the client has authorised it). The T183 is cleared, and the return is not filed until it has been
    reviewed, and authorised by the client, again."""
    portal, rob, anne, ethan = (firm.member(m) for m in ("client-portal", "rob", "anne", "ethan"))
    cref, ref = _in_review(firm)
    if at == "client-signed":
        _review_and_authorise(firm, cref, ref)
        who = anne
        with pytest.raises(Denied):  # the partner holds the work there: it is theirs to reopen
            firm.move_record(ethan, ref, "comparing", comment="A typo.")
    else:
        firm.move_record(rob, ref, "client-approval", {"review_notes": "Checked."}, signature=REVIEW)
        run_all_local(firm, log=quiet)
        who = rob
    assert _the_return(firm, cref)["status"] == at
    screen = firm.transition_screen(who, ref)
    assert "Reopen for changes" in [m["label"] for m in screen["may"]], screen
    firm.move_record(who, ref, "comparing", comment="The client's address changed: the province of residence too.")
    ret = _draft(firm, cref)
    assert not ret.get("t183_signed_on") and not ret.get("t183_how")
    with pytest.raises((Invalid, Denied)):
        firm.move_record(anne, ref, "filing", FILED, signature=FILE)
    _review_and_authorise(firm, cref, ref)
    firm.move_record(anne, ref, "filing", FILED, signature=FILE)
    run_all_local(firm, log=quiet)
    assert _the_return(firm, cref)["status"] == "filed"
    # two reviews and two authorisations are on the record: the second of each is the one the filing rests on
    signed = [e["data"]["signed"]["meaning"] for e in firm.db.events.find({"action": "record.signed", "subject": ref},
                                                                           sort=[("seq", 1)])]
    assert signed[-2:] == [REVIEW, FILE] and signed.count(REVIEW) == 2


def test_a_locked_return_still_takes_the_client_s_authorisation_recorded_from_paper(firm):
    """A locked return takes what its own moves ask for: a T183 signed on paper is recorded on the return's page
    (an unsigned move that writes the two fields it asks for), and nothing else of the return changes with it."""
    rob, ethan = firm.member("rob"), firm.member("ethan")
    cref, ref = _in_review(firm)
    firm.move_record(rob, ref, "client-approval", {"review_notes": "Checked."}, signature=REVIEW)
    run_all_local(firm, log=quiet)
    before = _the_return(firm, cref)
    assert before["status"] == "with-client"
    firm.move_record(ethan, ref, "client-signed", {"t183_signed_on": "2026-04-18", "t183_how": "paper"})
    run_all_local(firm, log=quiet)
    ret = _the_return(firm, cref)
    assert (ret["status"], ret["t183_signed_on"], ret["t183_how"]) == ("client-signed", "2026-04-18", "paper")
    assert ret["net_refund"] == before["net_refund"] and ret["total_income"] == before["total_income"]


def test_a_return_that_was_assessed_is_not_started_again_and_its_page_does_not_offer_it(firm):
    """Starting a return's workflow puts it back at the organizer, whatever state it was in. For last year's return,
    filed and assessed, that would open its figures to changes and walk it to a second filing: it is refused, for
    whoever asks, and the button is not on its page. A return still being gathered keeps its button."""
    from nova.web.server import App
    ethan, anne = firm.member("ethan"), firm.member("anne")
    cref = _client(firm)
    last = next(r for r in firm.records.search("T1Return", subject=cref, limit=None) if r["year"] == 2024)
    ref = f"T1Return/{last['id']}"
    for who in (ethan, anne):
        with pytest.raises(Invalid, match="assessed is not started again"):
            firm.engine.start(who, "t1-return", record=ref)
    assert firm.records.read("T1Return", last["id"]) == last
    assert not firm.db.runs.find_one({"record": ref})
    app = App(firm, dev=False)
    assert "/start/t1-return" not in app.start_buttons(ethan, "T1Return", ref)
    # nor does its page say its workflow moves it anywhere: where a workflow begins is no way on from here
    page = str(app.page_record({"me": ethan, "query": {}, "path": "/records/" + ref}, *ref.split("/", 1)))
    assert "is not edited. It is kept as it is." in page and "moves it to" not in page
    assert "/start/t1-return" not in page
    # a return not locked yet (its run cancelled while the slips were coming in) can still be started
    _sign(firm, cref, _engagement(firm, cref))
    run_all_local(firm, log=quiet)
    now = f"T1Return/{_the_return(firm, cref)['id']}"
    firm.engine.cancel(anne, _run_on(firm, now, "t1-return")["id"], "Opened by mistake")
    assert _the_return(firm, cref)["status"] == "gathering"
    assert "/start/t1-return" in app.start_buttons(ethan, "T1Return", now)


def _first_year_client(firm):
    """A client with nothing on file from last year, their engagement signed: this year's return is open."""
    sophie = firm.member("sophie")
    c = firm.create_record(sophie, "Individual", {"name": "Daniel Boudreau",
                                              "email": "daniel@example.ca", "birth_date": "1991-06-12",
                                              "services": ["t1"], "partner_in_charge": "anne"})
    cref = f"Individual/{c['id']}"
    eng = firm.create_record(sophie, "Engagement", {"client": cref, "client_name": "Daniel Boudreau", "service": "t1",
                                                    "year": 2025, "fee": 350, "status": "acceptance"})
    _accept(firm, f"Engagement/{eng['id']}")
    _sign(firm, cref, f"Engagement/{eng['id']}")
    return cref


def test_a_first_year_client_s_organizer_expects_no_slips_and_the_return_waits_for_the_first_one(firm):
    cref = _first_year_client(firm)
    run_all_local(firm, log=quiet)
    ret = _the_return(firm, cref)
    ref = f"T1Return/{ret['id']}"
    # the agent wrote the organizer though nothing came last year: it asks for everything, and expects no slip by name
    assert _by(firm, ref, "t1-return", "organizer") == "documents-agent"
    assert ret["status"] == "gathering" and not ret.get("expected_slips") and not ret.get("slips_complete")
    sent = firm.db.outbox.find_one({"run_id": _run_on(firm, ref, "t1-return")["id"]})
    assert "every slip and receipt" in sent["body"]
    # the first income slip is what it was waiting for
    firm.create_record(firm.member("client-portal"), "TaxSlip", {"client": cref, "status": "received",
                                                                 "source": "portal",
                                                                 "text": T4.replace("Sarah MacNeil",
                                                                                    "Daniel Boudreau")})
    run_all_local(firm, log=quiet)
    assert _the_return(firm, cref)["status"] in ("preparing", "in-review")


def test_what_the_documents_agent_hands_to_people_is_work_the_office_administrator_may_take(firm):
    """The organizer, the chasing and the T183 go to the office administrator when no agent does them. They sit on
    the return, a tax record, so the administrator reads tax records (and changes nothing on one)."""
    sophie, agent = firm.member("sophie"), firm.member("documents-agent")
    cref = _first_year_client(firm)
    ref = f"T1Return/{_the_return(firm, cref)['id']}"
    item = firm.db.items.find_one({"run_id": _run_on(firm, ref, "t1-return")["id"], "step_id": "organizer"})
    firm.engine.claim(agent, item["id"])
    firm.engine.release(agent, item["id"], "the client's file has two addresses", escalate=True)
    item = firm.db.items.get(item["id"])
    assert item["role"] == "admin" and item["persons_only"]
    assert firm.engine.eligibility(sophie, item) == (True, "")
    assert firm.may_read(sophie, "T1Return") and not firm.may_write(sophie, "T1Return")
    # and the agent's sponsor reaches what the agent does
    assert firm.can(sophie, "reader", "data_class:tax") and agent["sponsor"] == "sophie"


def test_the_demo_has_every_t1_state_and_work_in_each_person_s_inbox(monkeypatch):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    hub = snapshot_hub("accounting_office_demo", PACK, lambda h: h.install(PACK, demo=True))
    states = {r["status"] for r in hub.records.search("T1Return", limit=None) if r["year"] == hub.engine.now().year - 1}
    # Kevin's slips are still missing after the reminder; Mei has the summary; Fatima's assessment differs
    assert {"slips-missing", "preparing", "in-review", "with-client", "client-signed", "filed",
            "assessment-differs"} <= states, states
    open_items = list(hub.db.items.find({"status": {"$in": ["open", "claimed"]}}))
    for who in ("anne", "rob", "priya", "ethan", "sophie"):
        assert any(i.get("assignee") == who or i.get("role") in hub.member(who)["roles"] and not i.get("assignee")
                   for i in open_items), who
    # the agents did the routine work; none of them signed anything
    done_by = {s.get("by") for r in hub.db.runs.find({}) for s in r["steps"].values()}
    assert {"documents-agent", "tax-agent"} <= done_by
    assert not hub.db.items.find_one({"status": {"$in": ["open", "claimed"]},
                                      "assignee": {"$in": ["documents-agent", "tax-agent", "bookkeeping-agent"]}})
    for ev in hub.db.events.find({"action": "record.signed"}):
        assert hub.member(ev["actor"])["kind"] == "person"
    # a return the demo shows as filed carries a confirmation marked as demo data: the hub made none of its own
    filed = [r for r in hub.records.search("T1Return", limit=None) if r.get("efile_confirmation")]
    assert filed and all(r["efile_confirmation"].startswith("DEMO-") and r.get("filed_on") for r in filed)
    # Harbourview Bakery's books, kept here: each month of last year reconciled to nothing and closed, signed by Rob
    year = hub.engine.now().year - 1
    bakery = next(f"Business/{b['id']}" for b in hub.records.search("Business", limit=None)
                  if b["name"] == "Harbourview Bakery Ltd.")
    closes = sorted(hub.records.search("PeriodClose", subject=bakery, limit=None), key=lambda c: c["through"])
    assert [c["status"] for c in closes] == ["closed"] * 12
    assert closes[0]["through"] == f"{year}-01-31"
    recs = hub.records.search("BankReconciliation", subject=bakery, limit=None)
    assert len(recs) == 12 and {(r["status"], str(r["difference"])) for r in recs} == {("reconciled", "0.00")}
    # the statements' twelve, the opening balance, December's oven and its amortization: all posted
    entries = hub.records.search("JournalEntry", subject=bakery, limit=None)
    assert len(entries) == 15 and {e["status"] for e in entries} == {"posted"}
    # the year reported on: its first three quarters' GST/HST returns filed, the last for Rob to sign; the trial
    # balance final; the statements for Anne to sign, the T2's figures for Rob to check
    returns = sorted(hub.records.search("SalesTaxReturn", subject=bakery, limit=None), key=lambda r: r["through"])
    assert [(r["through"][5:], r["status"]) for r in returns] == [
        ("03-31", "filed"), ("06-30", "filed"), ("09-30", "filed"), ("12-31", "review")]
    assert all(r["confirmation"].startswith("DEMO-") for r in returns[:3])
    (tb,) = hub.records.search("TrialBalance", subject=bakery, limit=None)
    assert (tb["as_of"], tb["status"], tb["approved_by"]) == (f"{year}-12-31", "final", "rob")
    (fs,) = hub.records.search("FinancialStatements", subject=bakery, limit=None)
    (t2,) = hub.records.search("T2Figures", subject=bakery, limit=None)
    assert (fs["status"], t2["status"], t2["year"]) == ("review", "review", year)
    assert fs["notes"] and fs["statements_pdf"] and t2["export_csv"] and not t2.get("problems")
    assert [r["class"] for r in t2["schedule_8"]] == ["8"]
    for ref, role in [(f"FinancialStatements/{fs['id']}", "partner"), (f"T2Figures/{t2['id']}", "manager"),
                      (f"SalesTaxReturn/{returns[-1]['id']}", "manager")]:
        runs = {r["id"] for r in hub.db.runs.find({"record": ref})}
        assert any(i["run_id"] in runs and i["step_id"] == "review" and i.get("role") == role
                   for i in open_items), ref
    # the bakery's year compiled for its bank: the team declared, the letter signed, the memo reviewed; the file took
    # the final year and its statements, and its lead sheet and checklist wait for Priya
    (eng,) = [e for e in hub.records.search("Engagement", subject=bakery, limit=None) if e["service"] == "compilation"]
    assert (eng["status"], eng["year"]) == ("active", year)
    assert {(d["member"], d["status"]) for d in hub.records.search("Independence", subject=bakery, limit=None)} == {
        ("anne", "declared"), ("priya", "declared")}
    (efile,) = hub.records.search("EngagementFile", subject=bakery, limit=None)
    assert (efile["status"], efile["kind"], efile["year_end"]) == ("fieldwork", "compilation", f"{year}-12-31")
    assert (hub.pack.module._ref(efile["trial_balance"]), hub.pack.module._ref(efile["statements"])) == (
        f"TrialBalance/{tb['id']}", f"FinancialStatements/{fs['id']}")
    papers = sorted(hub.records.search("WorkingPaper", subject=bakery, limit=None), key=lambda w: w["ref"])
    assert [(w["ref"], w["status"], w["preparer"]) for w in papers] == [
        ("A-1", "reviewed", "priya"), ("B-1", "preparing", "priya"), ("C-1", "preparing", "priya")]
    for w in papers[1:]:
        runs = {r["id"] for r in hub.db.runs.find({"record": f"WorkingPaper/{w['id']}"})}
        assert any(i["run_id"] in runs and i["step_id"] == "prepare" and i["assignee"] == "priya"
                   for i in open_items), w["ref"]
    # Chen Design's books, kept in QuickBooks Online: its chart and two year-ends' trial balances imported, signed
    # by Colleen; July's journal mapped, for her to confirm. Nothing of theirs is closed here.
    chen = next(f"Business/{b['id']}" for b in hub.records.search("Business", limit=None)
                if b["name"] == "Chen Design Inc.")
    imports = sorted(hub.records.search("BooksImport", subject=chen, limit=None), key=lambda r: r["meta"]["key"])
    assert [(r["report"], r["status"]) for r in imports] == [
        ("chart", "imported"), ("trial-balance", "imported"), ("trial-balance", "imported"), ("journal", "confirming")]
    assert len(hub.records.search("Account", subject=chen, limit=None)) == 15
    tbs = hub.records.search("JournalEntry", subject=chen, limit=None)
    assert sorted(e["date"][5:] for e in tbs) == ["06-30", "06-30"] and {e["status"] for e in tbs} == {"posted"}
    assert hub.records.search("PeriodClose", subject=chen, limit=None) == []
    july = {r["id"] for r in hub.db.runs.find({"record": f"BooksImport/{imports[-1]['id']}"})}
    assert any(i["run_id"] in july and i["step_id"] == "confirm" for i in open_items)
    # Chen's year reviewed for its bank: materiality planned at 5% of income before taxes, the year final; the
    # analytical procedures flagged six things, and the client was asked about each on the portal
    (cfile,) = hub.records.search("EngagementFile", subject=chen, limit=None)
    assert (cfile["status"], cfile["kind"], cfile["materiality_base"], cfile["materiality"]) == (
        "fieldwork", "review", Decimal("41880.00"), Decimal("2094.00"))
    (analytic,) = [w for w in hub.records.search("WorkingPaper", subject=chen, limit=None) if w["ref"] == "C-1"]
    assert (analytic["status"], len(analytic["inquiries"])) == ("preparing", 6)
    assert {a["about"] for a in analytic["inquiries"]} >= {"Net margin (%)", "Current ratio (times)"}
    assert any(c["subject"] == f"Questions from our review: the year ended June 30, {year + 1}"
               for c in hub.records.search("Communication", subject=chen, limit=None))


def test_a_return_is_keyed_once_and_all_its_work_and_a_reopen_show_that_key(firm):
    """A return is T1-n from the day it is made, counted among T1 returns only (an engagement is ENG-n), as a Jira
    issue is in its project. Every piece of its work shows that key, and so does the next pass when a late slip reopens
    it: staff quote one key for the return, whatever is being done to it."""
    cref, ref = _in_review(firm)
    key = firm.key_of(ref)
    returns = sorted(r["meta"]["key"] for r in firm.records.search("T1Return", limit=None))
    assert key.startswith("T1-") and returns == sorted(f"T1-{n}" for n in range(1, len(returns) + 1))
    assert all(e["meta"]["key"].startswith("ENG-") for e in firm.records.search("Engagement", limit=None))
    first = [i["_id"] for r in firm.db.runs.find({"record": ref}) for i in firm.db.items.find({"run_id": r["id"]})]
    firm.create_record(firm.member("client-portal"), "TaxSlip", {"client": cref, "status": "received",
                                                                 "source": "portal", "text": LATE_T5})
    _draft(firm, cref)  # the late slip reopens it: a new pass
    runs = list(firm.db.runs.find({"workflow_id": "t1-return", "record": ref}))
    work = [i["_id"] for r in runs for i in firm.db.items.find({"run_id": r["id"]})]
    assert len(runs) > 1 and set(work) > set(first)
    assert {firm.item_key(i) for i in work} == {key} == {firm.key_of(ref)}
    assert firm.read_record(firm.member("anne"), ref)["meta"]["key"] == key


def test_document_control_installs_beside_the_pack_and_keeps_a_client_s_documents_apart(firm):
    """A client's slips are client documents, so the document control module (whose class is the firm's controlled
    documents) installs beside the pack: everyone who works here reads the firm's procedures, and a client's slips
    stay with those who work on them."""
    anne, rob, marc = firm.member("anne"), firm.member("rob"), firm.member("marc")
    firm.approve_module_code(rob, "dms")
    firm.install_module(anne, "dms")
    assert {"client-documents", "documents"} <= {d["id"] for d in firm.pack.all_data_classes()}
    assert firm.class_of("TaxSlip") == "client-documents" and firm.class_of("Document") == "documents"
    assert firm.may_read(marc, "Document") and not firm.may_read(marc, "TaxSlip")
    assert firm.may_read(firm.member("ethan"), "TaxSlip")


def test_a_client_has_one_return_a_year_and_one_engagement_for_a_service_a_year(firm):
    """A second T1 return for a client's year, or a second engagement for the same service and year, is refused,
    however the client is written: the firm works on one, and a reopened return is the same return walked again."""
    sophie = firm.member("sophie")
    cref = _client(firm)
    with _refused("another t1 return already has"):
        firm.create_record(IMPORTER, "T1Return", {"client": {"reference": cref, "display": "S. MacNeil"},
                                                  "client_name": "Sarah MacNeil", "year": 2024, "status": "assessed",
                                                  "total_income": 62000.0, "taxable_income": 62000.0,
                                                  "net_refund": 900.0, "assessed_refund": 900.0,
                                                  "noa_date": "2025-05-20", "filed_on": "2025-04-10"})
    with _refused("another engagement already has"):
        firm.create_record(sophie, "Engagement", {"client": cref, "client_name": "Sarah MacNeil", "service": "t1",
                                                  "year": 2025, "fee": 350, "status": "acceptance"})
    firm.create_record(sophie, "Engagement", {"client": cref, "client_name": "Sarah MacNeil", "service": "bookkeeping",
                                              "year": 2025, "status": "acceptance"})
    assert len(firm.records.search("T1Return", subject=cref, limit=None)) == 1  # the refused one was not made


# ------------------------------------------------------------------ slips counted, and who did what (accounting 1.7)
def _open(firm, ref, *steps):
    """The open work of the return's current pass at one of ``steps`` (not a notice about it, nor a hold)."""
    run = _run_on(firm, ref, "t1-return")
    return firm.db.items.find_one({"run_id": run["id"], "step_id": {"$in": list(steps)},
                                   "kind": {"$nin": ["notice", "hold"]}, "status": {"$in": ["open", "claimed"]}})


def _the_slip(firm, cref):
    slip = next(s for s in firm.records.search("TaxSlip", subject=cref, limit=None) if s.get("year") == 2025)
    return f"TaxSlip/{slip['id']}"


def _partner_and_manager(firm):
    """Morgan holds both roles: one person who could review a return and file it, and must not do both."""
    firm.add_member(firm.member("anne"), {"id": "morgan", "kind": "person", "name": "Morgan Reid",
                                          "roles": ["manager", "partner"]})
    if not {"manager", "partner"} <= set(firm.member("morgan")["roles"]):  # roles that approve wait for a second owner
        firm.approve_roles(firm.member("rob"), "morgan")
    return firm.member("morgan")


def _today(firm):
    return firm.engine.now().date().isoformat()


def test_a_read_slip_is_not_edited_and_one_read_wrong_is_read_again(firm):
    """A slip that was read is what the return counts: nobody edits it. One read wrong is read again (back to
    received, read once more), and the return drafted from it is compared and drafted again, the slip its review
    point."""
    priya = firm.member("priya")
    cref, ref = _in_review(firm)
    sref = _the_slip(firm, cref)
    with pytest.raises(Invalid, match="is not edited"):
        firm.update_record(priya, sref, {**firm.records.read(*sref.split("/")), "amount": 1.0})
    firm.move_record(priya, sref, "received")
    ret = _draft(firm, cref)
    assert firm.records.read(*sref.split("/"))["status"] == "extracted"
    assert "T4 · Harbour Logistics Ltd." in ret["review_points"]
    assert ret["draft_summary"].startswith("Review points answered first")


def test_a_return_keeps_the_slips_it_counted_and_a_slip_read_again_holds_its_signatures(firm):
    """The return lists the slips it was compared and drafted from, each pinned as it was then, and a signature on it
    covers them: a counted slip read again leaves the review not current, and the partner signs no filing until the
    return has been compared again with the slip as it reads now."""
    rob, anne, priya = (firm.member(m) for m in ("rob", "anne", "priya"))
    cref, ref = _in_review(firm)
    sref = _the_slip(firm, cref)
    (pin,) = _the_return(firm, cref)["slips"]
    assert (pin["reference"], pin["version"]) == (sref, firm.record_version(sref)) and pin["sha256"]

    def review_current():
        return [s["current"] for s in firm.signatures(anne, ref) if s["meaning"] == REVIEW]

    firm.move_record(rob, ref, "client-approval", {"review_notes": "Checked."}, signature=REVIEW)
    assert review_current() == [True]
    firm.move_record(priya, sref, "received")  # read again: what the review covered is not what the return counts
    assert review_current() == [False]
    _draft(firm, cref)  # compared again: the pin is moved on to the slip as it reads now
    (pin,) = _the_return(firm, cref)["slips"]
    assert pin["version"] == firm.record_version(sref)
    assert not firm.pins_behind(firm.record_type("T1Return"), _the_return(firm, cref))
    _review_and_authorise(firm, cref, ref)
    firm.move_record(priya, sref, "received")
    with pytest.raises(Invalid, match="update the pin, then sign"):
        firm.move_record(anne, ref, "filing", FILED, signature=FILE)
    assert _the_return(firm, cref)["status"] == "client-signed"


def test_a_review_approves_the_figures_as_drafted_and_each_move_says_who_made_it(firm):
    """The reviewer approves the draft or sends it back: the approval asks for the reviewer's notes, not the figures.
    The draft, the review and the filing each stamp who made them (and the review, when), and nobody writes those by
    hand."""
    rob, anne, ethan = firm.member("rob"), firm.member("anne"), firm.member("ethan")
    cref = _signed_up(firm)
    ref = f"T1Return/{_the_return(firm, cref)['id']}"
    with pytest.raises(Invalid, match=r"Prepared by is set by the move that stamps it \(Ready for review\)"):
        firm.update_record(ethan, ref, {**firm.records.read(*ref.split("/")), "prepared_by": "ethan"})
    firm.create_record(firm.member("client-portal"), "TaxSlip", {"client": cref, "status": "received",
                                                                 "source": "portal", "text": T4})
    ret = _draft(firm, cref)
    assert ret["prepared_by"] == "tax-agent" and not ret.get("reviewed_by")
    with pytest.raises(Invalid, match="asks for Reviewer's notes, not Refund"):
        firm.move_record(rob, ref, "client-approval", {"review_notes": "Fixed it.", "net_refund": 1.0},
                         signature=REVIEW)
    firm.move_record(rob, ref, "client-approval", {"review_notes": "Checked."}, signature=REVIEW)
    ret = _the_return(firm, cref)
    assert (ret["reviewed_by"], ret["reviewed_on"]) == ("rob", _today(firm))
    run_all_local(firm, log=quiet)
    _authorise(firm, cref)
    firm.move_record(anne, ref, "filing", FILED, signature=FILE)
    run_all_local(firm, log=quiet)
    ret = _the_return(firm, cref)
    assert (ret["status"], ret["prepared_by"], ret["reviewed_by"], ret["filed_by"]) == \
        ("filed", "tax-agent", "rob", "anne")


def test_a_return_sent_back_with_review_points_is_drafted_again_answering_them_first(firm):
    """Not ready: the reviewer sends it back with review points (required), and it is compared and drafted again,
    the next draft answering them first, then comes back for review."""
    rob = firm.member("rob")
    cref, ref = _in_review(firm)
    screen = next(m for m in firm.transition_screen(rob, ref)["may"] if m["to"] == "comparing")
    assert screen["label"] == "Back with review points" and not screen.get("sign")
    with pytest.raises(Invalid, match="fill in"):
        firm.move_record(rob, ref, "comparing", {})
    firm.move_record(rob, ref, "comparing", {"review_points": "Box 22 does not agree with the pay stub."})
    ret = _draft(firm, cref)
    assert ret["review_points"] == "Box 22 does not agree with the pay stub."
    assert ret["draft_summary"].startswith("Review points answered first") and ret["prepared_by"] == "tax-agent"
    assert _open(firm, ref, "review")  # back for review, in the next pass
    assert not [s for s in firm.signatures(rob, ref) if s["meaning"] == REVIEW]


def test_whoever_reviewed_a_return_does_not_file_it(firm):
    """A member who is manager and partner may review a return or file it, not both: the partner who files did not
    draft, review or change it."""
    morgan, anne = _partner_and_manager(firm), firm.member("anne")
    cref, ref = _in_review(firm)
    firm.db.items.set(_open(firm, ref, "review")["id"], {"assignee": "morgan"})
    firm.move_record(morgan, ref, "client-approval", {"review_notes": "Checked."}, signature=REVIEW)
    run_all_local(firm, log=quiet)
    _authorise(firm, cref)
    assert _the_return(firm, cref)["status"] == "client-signed"
    iid = _open(firm, ref, "file")["id"]
    firm.db.items.set(iid, {"assignee": "morgan"})
    assert firm.engine.eligibility(morgan, firm.engine.item(iid)) == \
        (False, "whoever did 'Review the return' does not also do this")
    with pytest.raises(Denied, match="whoever did 'Review the return'"):
        firm.move_record(morgan, ref, "filing", FILED, signature=FILE)
    firm.db.items.set(iid, {"assignee": "anne"})
    firm.move_record(anne, ref, "filing", FILED, signature=FILE)
    assert _the_return(firm, cref)["filed_by"] == "anne"


def test_whoever_drafted_a_return_does_not_review_it(firm):
    """With the tax agent switched off, a person drafts the return; that person does not also review it."""
    morgan, anne = _partner_and_manager(firm), firm.member("anne")
    firm.set_status(anne, "tax-agent", "disabled", "drafting by hand this week")
    cref = _signed_up(firm)
    firm.create_record(firm.member("client-portal"), "TaxSlip", {"client": cref, "status": "received",
                                                                 "source": "portal", "text": T4})
    run_all_local(firm, log=quiet)
    ref = f"T1Return/{_the_return(firm, cref)['id']}"
    assert _the_return(firm, cref)["status"] == "preparing"
    draft = _open(firm, ref, "draft", "draft-flagged")
    firm.db.items.set(draft["id"], {"assignee": "morgan"})
    reasons = _run_on(firm, ref, "t1-return")["ctx"]["compare"]["reasons"]
    firm.engine.claim(morgan, draft["id"])
    firm.engine.complete(morgan, draft["id"], {"total_income": 64500.0, "taxable_income": 64500.0,
                                               "tax_deducted": 12400.0, "net_refund": 100.0,
                                               "flags": "; ".join(reasons) or "Nothing changed.",
                                               "draft_summary": "Drafted from the T4.", "summary": "Drafted."})
    ret = _the_return(firm, cref)
    assert (ret["status"], ret["prepared_by"]) == ("in-review", "morgan")
    iid = _open(firm, ref, "review")["id"]
    firm.db.items.set(iid, {"assignee": "morgan"})
    assert firm.engine.eligibility(morgan, firm.engine.item(iid))[1].startswith("whoever did 'Draft the return")
    with pytest.raises(Denied, match="whoever did 'Draft the return"):
        firm.move_record(morgan, ref, "client-approval", {"review_notes": "Checked."}, signature=REVIEW)


def test_whoever_let_the_agent_s_flagged_draft_through_does_not_review_it(firm):
    """The tax agent's draft over the risk line is held for its sponsor: approving it, they answer for the draft as
    if they had drafted it. Made a manager too, they still do not review that return; another manager does."""
    firm.set_roles(firm.member("anne"), "priya", ["senior", "manager"])
    if "manager" not in firm.member("priya")["roles"]:  # a role that approves waits for a second policy owner
        firm.approve_roles(firm.member("rob"), "priya")
    priya = firm.member("priya")
    assert "manager" in priya["roles"]
    cref, ref = _in_review(firm)  # priya approved the held draft
    run = _run_on(firm, ref, "t1-return")
    assert run["steps"]["draft-flagged"]["by"] == "tax-agent"
    assert firm.db.items.count({"run_id": run["id"], "kind": "hold", "step_id": "draft-flagged",
                                "claimed_by": "priya", "output.decided": "approve"}) == 1
    iid = _open(firm, ref, "review")["id"]
    firm.db.items.set(iid, {"assignee": "priya"})
    assert firm.engine.eligibility(priya, firm.engine.item(iid))[1] == (
        "whoever did 'Draft the return (over the risk line)' does not also do this")
    with pytest.raises(Denied, match="whoever did 'Draft the return"):
        firm.move_record(priya, ref, "client-approval", {"review_notes": "Checked."}, signature=REVIEW)
    firm.db.items.set(iid, {"assignee": None})
    firm.move_record(firm.member("rob"), ref, "client-approval", {"review_notes": "Checked."}, signature=REVIEW)
    run_all_local(firm, log=quiet)
    assert _the_return(firm, cref)["status"] == "with-client"


def test_the_reviewer_sees_each_line_and_signs_the_export_the_partner_keys_in(firm):
    """The return keeps each line the hub worked out (its amount, how, and the slip it came from), shown on its page,
    and an export of them (a CSV and a PDF) for the partner to key into the firm's tax software. The export is made
    with the lines, before the review: the review signature covers it, and stays current."""
    import csv
    import io

    from nova import filetext
    from nova.web.server import App
    rob = firm.member("rob")
    cref, ref = _in_review(firm)
    ret = firm.records.read(*ref.split("/", 1))
    row = next(r for r in ret["lines"] if r["line"] == "10100")
    assert (row["amount"], row["rule"]) == (Decimal("64500.00"), "T4 box 14")
    assert row["source"] == _the_slip(firm, cref)
    assert {r["line"]: r["amount"] for r in ret["lines"] if r["schedule"] == "T1"}["42000"] == Decimal("6511.74")
    assert ret["total_payable"] == Decimal("12842.82") and not ret.get("not_worked_out")
    data, meta = firm.read_file(rob, ref, ret["export_csv"]["blob"])
    assert meta["contentType"] == "text/csv" and ret["export_csv"]["name"] == "T1-2025-Sarah-MacNeil.csv"
    rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    t4 = next(r for r in rows if r["Line"] == "10100")
    assert (t4["Form"], t4["Amount"], t4["How"]) == ("T1", "64500.00", "T4 box 14")
    assert t4["From"].startswith("T4") and "Harbour Logistics" in t4["From"]
    assert next(r for r in rows if r["Line"] == "48500")["Amount"] == "442.82"
    pdf, meta = firm.read_file(rob, ref, ret["export_pdf"]["blob"])
    text = "\n".join(filetext.pdf_pages(pdf))
    assert meta["contentType"] == "application/pdf" and "T1 2025 · Sarah MacNeil" in text
    assert "Nova sends nothing to the CRA" in " ".join(text.split())
    assert "42000  Net federal tax" in text and "$6,511.74" in text
    assert "after-credits Nova Scotia tax after credits" in text  # a named line widens its column
    app = App(firm, dev=False)
    app._local.me = rob  # who reads, as the server sets it per request
    page = str(app.page_record({"me": rob, "query": {}, "path": "/records/" + ref}, *ref.split("/", 1)))
    assert "Net federal tax" in page and "T4 box 14" in page
    assert f'<a href="{app.record_href(row["source"])}">T4 2025 · Harbour Logistics Ltd.</a>' in page
    assert "T1-2025-Sarah-MacNeil.pdf" in page
    firm.move_record(rob, ref, "client-approval", {"review_notes": "Checked each line."}, signature=REVIEW)
    run_all_local(firm, log=quiet)
    (sig,) = [s for s in firm.signatures(rob, ref) if s["meaning"] == REVIEW]
    assert sig["current"] and sig["valid"]
    assert firm.records.read(*ref.split("/", 1))["export_pdf"] == ret["export_pdf"]


def test_an_agent_drafts_the_figures_worked_out_from_the_slips_read_and_never_counts_one_not_read(firm):
    """An agent's draft copies the comparison's estimate, from the slips read so far. A model that adds up a
    document still waiting to be read, from its text, is refused (found running qwen3 on the demo), and so is an
    agent's draft when nothing was estimated. A person drafts from the firm's tax software and may differ."""
    anne, agent, portal = firm.member("anne"), firm.member("tax-agent"), firm.member("client-portal")
    firm.set_status(anne, "tax-agent", "disabled", "held while the slips are read")
    cref = _signed_up(firm)
    firm.create_record(portal, "TaxSlip", {"client": cref, "status": "received", "source": "portal", "text": T4})
    firm.create_record(portal, "TaxSlip", {"client": cref, "status": "received", "source": "portal",
                                           "text": "Photo of a pay slip, cut off: Atlantic Ferries Ltd., "
                                                   "48,250.00 earned, 7,120.00 withheld"})
    run_all_local(firm, log=quiet)  # the T4 is read; the photo goes to a person, unread
    ref = f"T1Return/{_the_return(firm, cref)['id']}"
    assert sorted(s["status"] for s in firm.records.search("TaxSlip", subject=cref, limit=None)
                  if s.get("year") != 2024) == ["extracted", "received"]
    assert _the_return(firm, cref)["status"] == "preparing"
    firm.set_status(anne, "tax-agent", "active")
    draft = _open(firm, ref, "draft", "draft-flagged")
    cmp = _run_on(firm, ref, "t1-return")["ctx"]["compare"]
    est = {k: Decimal(str(cmp["estimate"][k])) for k in ("total_income", "taxable_income", "tax_deducted",
                                                          "net_refund")}
    assert est["total_income"] == Decimal("64500.00")  # the T4 read, and not the photo
    words = {"flags": "\n".join(cmp["reasons"]) + "\nA pay slip from Atlantic Ferries is not read yet.",
             "draft_summary": "Drafted from the T4 read.", "summary": "Drafted."}
    firm.engine.claim(agent, draft["id"])
    with _refused("total_income is $112,750.00; the slips read so far give $64,500.00 (compare.estimate)"):
        firm.engine.complete(agent, draft["id"], {**est, "total_income": est["total_income"] + Decimal("48250"),
                                                  "taxable_income": est["taxable_income"] + Decimal("48250"),
                                                  **words})
    firm.engine.complete(agent, draft["id"], {**est, **words})  # the estimate's figures, copied: taken (held)
    assert firm.engine.item(draft["id"])["status"] != "open"
    # nothing estimated (no rates for the year): an agent does not draft; a person may, with their own figures
    guard = firm.pack.guards["t1-draft"]
    view = {"context": {"compare": {"reasons": [], "estimate": None}}}
    answer = {**est, "net_refund": Decimal("100.00"), "flags": "", "draft_summary": "x", "summary": "x"}
    assert guard(answer, {**view, "by": {"id": "tax-agent", "kind": "agent"}}) == \
        ["nothing was estimated (no rates on file for the year): escalate; a person drafts it"]
    assert guard(answer, {**view, "by": {"id": "morgan", "kind": "person"}}) == []
    assert guard({**answer, "flags": "\n".join(cmp["reasons"])},
                 {"context": {"compare": cmp}, "by": {"id": "morgan", "kind": "person"}}) == []


def test_an_agent_reads_a_slip_s_type_and_year_from_its_text_and_never_guesses_them(firm):
    """A photo cut off above its title and year: the amount is in its text, but which slip it is and for which year
    are not, so an agent's T4 for 2026 is refused (qwen3 gave that on the demo) and it goes to a person, who sees the
    document itself. A slip that says both is taken."""
    guard = firm.pack.guards["slip-extract"]
    agent, person = {"id": "documents-agent", "kind": "agent"}, {"id": "ethan", "kind": "person"}
    photo = {"context": {"record:client-documents": [
        {"text": "Photo of a pay slip, cut off: Atlantic Ferries Ltd., 48,250.00 earned, 7,120.00 withheld"}]}}
    guess = {"slip_type": "T4", "year": 2026, "issuer": "Atlantic Ferries Ltd.", "amount": Decimal("48250.00"),
             "tax_deducted": Decimal("7120.00")}
    assert guard(guess, {**photo, "by": agent}) == [
        "the document's text does not say it is a T4; a document you cannot place is escalated to a person",
        "the year 2026 is not in the document's text; copy it as printed, or escalate"]
    assert guard(guess, {**photo, "by": person}) == []  # a person reads the document, not only its text
    t4 = {"context": {"record:client-documents": [{"text": T4}]}}
    read = {**guess, "year": 2025, "amount": Decimal("64500.00"), "tax_deducted": Decimal("12400.00")}
    assert guard(read, {**t4, "by": agent}) == []
    assert guard({**read, "slip_type": "T5"}, {**t4, "by": agent}) == [
        "the document's text does not say it is a T5; a document you cannot place is escalated to a person"]
    assert guard({**read, "year": 2024}, {**t4, "by": agent}) == [
        "the year 2024 is not in the document's text; copy it as printed, or escalate"]


def test_a_slip_s_main_and_tax_boxes_are_its_amount_and_tax_deducted_never_left_in_other_boxes(firm):
    """qwen3 read a T4's boxes 14 and 22 into "other boxes" and left the tax deducted empty: the estimate would have
    counted no tax withheld, and the draft, which copies the estimate, a refund that is wrong. Box 22 of a T4 is the
    tax deducted, for whoever reads it; the same boxes, agreeing, are let through."""
    guard = firm.pack.guards["slip-extract"]
    t4 = {"context": {"record:client-documents": [{"text": T4}]}, "by": {"id": "documents-agent", "kind": "agent"}}
    read = {"slip_type": "T4", "year": 2025, "issuer": "Harbour Logistics Ltd.", "amount": Decimal("64500.00"),
            "tax_deducted": None, "boxes": "14: 64500.00\n22: 12400.00"}
    assert guard(read, t4) == ["box 22 of a T4 is the income tax deducted: tax_deducted is empty but box 22 reads "
                               "$12,400.00; put it in tax_deducted"]
    assert guard({**read, "tax_deducted": Decimal("12400.00")}, t4) == []
    assert guard({**read, "tax_deducted": Decimal("12400.00"), "boxes": "Box 14: 64,500.00"}, t4) == []
    assert guard({**read, "tax_deducted": Decimal("12400.00"), "boxes": "14: 6450.00"}, {**t4, "by": None}) == [
        "box 14 of a T4 is its amount: amount is $64,500.00 but box 14 reads $6,450.00; put it in amount"]


def test_a_slip_s_boxes_are_the_boxes_its_type_has_each_written_as_it_holds_and_printed_on_it(firm):
    """Each slip type names its boxes (SLIP_BOXES): what each holds, and how. A reading of a closed slip (a T4, a T5)
    names no box it has not; an amount is written with its cents; a T2202's months are 0 to 12; a date is YYYY-MM-DD.
    Every amount read from a document with words of its own is printed in them. A box is named plainly: a T4A's 016 is
    box 16. A T4 over the year's maximum CPP, CPP2 or EI is the slip's: a person checks it, with its employer."""
    mod, guard = firm.pack.module, firm.pack.guards["slip-extract"]
    agent = {"id": "documents-agent", "kind": "agent"}
    view = lambda text: {"context": {"record:client-documents": [{"text": text}]}, "by": agent}  # noqa: E731
    t4 = {"slip_type": "T4", "year": 2025, "issuer": "Harbour Logistics Ltd.", "amount": Decimal("64500.00"),
          "tax_deducted": Decimal("12400.00"), "boxes": "14: 64500.00\n22: 12400.00"}
    words = T4 + "\nBox 16: 3,629.50\nBox 44: 600.00"
    assert guard({**t4, "boxes": t4["boxes"] + "\n16: 3,629.50\n44: 600.00"}, view(words)) == []
    assert guard({**t4, "boxes": t4["boxes"] + "\n16: 3,692.50"}, view(words)) == [
        "box 16 of a T4 reads 3,692.50, which is not in the document's text; copy it as printed"]
    assert guard({**t4, "boxes": t4["boxes"] + "\n99: 10.00"}, view(words + "\n99 10.00"))[0].startswith(
        "box 99 is not a box of a T4 (its boxes: 10, 14, 16, 16A, 17, 17A, 18, 20, 22, 24, 26, 28, 29, 44, 45, 46,")
    assert guard({**t4, "boxes": t4["boxes"] + "\n44: six hundred"}, view(words)) == [
        "box 44 of a T4 is an amount (union dues): write its digits as printed, with its cents, not 'six hundred'"]
    assert guard({**t4, "tax_deducted": Decimal("12300.00"), "boxes": "14: 64500.00"}, view(words)) == [
        "the income tax deducted 12300.00 is not in the document's text; copy it as printed"]
    # a T4 printed with more CPP than a year can have: the slip's, not the reading's
    over = T4 + "\nBox 16: 4,629.50"
    (got,) = guard({**t4, "boxes": t4["boxes"] + "\n16: 4,629.50"}, view(over), hub=firm)
    assert got.startswith(mod.FOR_A_PERSON + "box 16 is 4629.50, over 2025's maximum of ")
    assert got.endswith("; a person checks the slip (with its employer if it is wrong)")
    # a T4A's pension, in box 016; a T2202's months; a receipt's date
    t4a = "T4A Statement of Pension, Retirement, Annuity, and Other Income\nYear: 2025\nPayer: Nova Pension Plan\n" \
          "Box 016: 18,400.00\nBox 022: 2,760.00"
    pension = {"slip_type": "T4A", "year": 2025, "issuer": "Nova Pension Plan", "amount": Decimal("18400.00"),
               "tax_deducted": Decimal("2760.00"), "boxes": "016: 18,400.00\n022: 2,760.00"}
    assert guard(pension, view(t4a)) == []
    assert mod.slip_boxes(pension) == {"16": Decimal("18400.00"), "22": Decimal("2760.00")}
    tuition = "T2202 Tuition and Enrolment Certificate\nYear: 2025\nInstitution: Dalhousie University\n" \
              "Box 24: 6,800.00\nBox 25: 0\nBox 26: 8"
    t2202 = {"slip_type": "T2202", "year": 2025, "issuer": "Dalhousie University", "amount": Decimal("6800.00"),
             "boxes": "24: 6,800.00\n25: 0\n26: 8"}
    assert guard(t2202, view(tuition)) == []
    assert guard({**t2202, "boxes": "24: 6,800.00\n26: 14"}, view(tuition)) == [
        "box 26 of a T2202 is a number of months (months full-time), 0 to 12, not '14'"]
    assert mod.box_problems("RRSP", "date: March 1, 2026") == [
        "box date of a RRSP is a date: write it YYYY-MM-DD, not 'March 1, 2026'"]
    assert mod.box_problems("business-income", "sales: 12,000.00\nnote: cash") == []  # no boxes of its own


def test_filing_waits_for_the_client_s_authorisation_and_never_writes_it(firm):
    """The client's T183 is a precondition of the filing move, not something it asks for: the filing cannot record
    one, nor overwrite the one on the return."""
    anne = firm.member("anne")
    cref, ref = _in_review(firm)
    ret = _review_and_authorise(firm, cref, ref)
    screen = next(m for m in firm.transition_screen(anne, ref)["may"] if m["to"] == "filing")
    assert "t183_signed_on" not in {a["name"] for a in screen["asks"]}
    with pytest.raises(Invalid, match="asks for"):
        firm.move_record(anne, ref, "filing", {**FILED, "t183_signed_on": "2020-01-01"}, signature=FILE)
    firm.move_record(anne, ref, "filing", FILED, signature=FILE)
    assert _the_return(firm, cref)["t183_signed_on"] == ret["t183_signed_on"]
    rt = firm.record_type("T1Return")
    (t,) = [t for t in rt.lifecycle["transition"] if t["to"] == "filing"]
    assert [c["message"] for c in t["check"]] == ["the client's authorisation (T183) is not on the return"]


# ------------------------------------------------------------------ the client signs what they read (accounting 1.7)
def test_the_client_s_authorisation_is_recorded_on_the_return_they_chose_and_no_other(firm):
    """With two years' returns waiting for the client, the portal offers each, and the one they approve is the one
    marked: the T183 binds to the return they read, never to the latest one waiting."""
    from nova.portal import Portal
    cref, ref = _in_review(firm)
    firm.move_record(firm.member("rob"), ref, "client-approval", {"review_notes": "Checked."}, signature=REVIEW)
    run_all_local(firm, log=quiet)
    old = firm.create_record(IMPORTER, "T1Return", {"client": cref, "client_name": "Sarah MacNeil", "year": 2023,
                                                    "status": "with-client", "total_income": 60000.0,
                                                    "net_refund": 700.0})
    oref = f"T1Return/{old['id']}"
    portal = Portal(firm)
    kind = portal.kind("approve-return")
    assert sorted(c["ref"] for c in portal.about_choices(cref, kind)) == sorted([ref, oref])
    portal.book(cref, "approve-return", None, {"answer": "approve"}, oref)
    run_all_local(firm, log=quiet)
    assert firm.records.read(*oref.split("/"))["t183_signed_on"] == _today(firm)
    ret = _the_return(firm, cref)
    assert ret["status"] == "with-client" and not ret.get("t183_signed_on")
    assert [c["ref"] for c in portal.about_choices(cref, kind)] == [ref]  # signed: no longer offered
    portal.book(cref, "approve-return", None, {"answer": "approve"}, ref)
    run_all_local(firm, log=quiet)
    assert _the_return(firm, cref)["status"] == "client-signed"


def test_an_approval_of_a_record_not_the_client_s_or_not_waiting_for_them_writes_nothing(firm):
    """The workflow takes only the client's own records, and the action that records an approval writes nothing on
    one that is not theirs, not waiting for them, or signed already: the answer goes to the office."""
    mod, sophie = firm.pack.module, firm.member("sophie")
    cref, ref = _in_review(firm)
    other = firm.create_record(sophie, "Individual", {"name": "Kevin Thibodeau",
                                                  "email": "kevin@example.ca", "services": ["t1"],
                                                  "partner_in_charge": "anne"})
    kref = f"Individual/{other['id']}"
    with _refused("is about someone else"):
        _sign(firm, kref, ref)
    out = mod.act_client_sign(firm.engine, {"id": "r-1", "subject": kref, "record": kref}, None,
                              {"about": ref, "answer": "approve"}, IMPORTER)
    assert out["signed"] is False and "not theirs" in out["summary"]
    before = firm.records.read(*ref.split("/"))
    run = _sign(firm, cref, ref)  # in review: not waiting for the client yet
    run_all_local(firm, log=quiet)
    assert firm.records.read(*ref.split("/")) == before
    assert firm.db.items.find_one({"run_id": run["id"], "step_id": "office", "status": {"$in": ["open", "claimed"]}})
    _review_and_authorise(firm, cref, ref)
    signed = firm.records.read(*ref.split("/"))
    run = _sign(firm, cref, ref)  # signed already
    run_all_local(firm, log=quiet)
    assert firm.records.read(*ref.split("/")) == signed
    assert firm.db.items.find_one({"run_id": run["id"], "step_id": "office", "status": {"$in": ["open", "claimed"]}})


# ------------------------------------------------------------------ the firm accepts an engagement (accounting 1.7)
def _new_engagement(firm, *, status="acceptance"):
    """A new client and this year's T1 engagement for them, opened by the office; or ``planned``, as the engagement
    workflow makes next year's (no person opens one past acceptance)."""
    sophie = firm.member("sophie")
    c = firm.create_record(sophie, "Individual", {"name": "Noah Gallant", "email": "noah@example.ca",
                                              "services": ["t1"], "partner_in_charge": "anne"})
    cref = f"Individual/{c['id']}"
    e = firm.create_record(sophie if status == "acceptance" else IMPORTER, "Engagement",
                           {"client": cref, "client_name": "Noah Gallant", "service": "t1", "year": 2025, "fee": 350,
                            "status": status})
    run_all_local(firm, log=quiet)
    return cref, f"Engagement/{e['id']}"


def test_no_engagement_letter_goes_out_before_a_partner_accepts_it_for_the_firm(firm):
    """An engagement waits for a partner to accept it (independence, conflicts, competence), signed: until then no
    letter is written or sent and the client has nothing to sign. Accepting it says who did and when."""
    from nova.portal import Portal
    anne = firm.member("anne")
    cref, eref = _new_engagement(firm)
    eng = firm.records.read(*eref.split("/"))
    assert eng["status"] == "acceptance" and not eng.get("letter") and not eng.get("sent_on")
    run = _run_on(firm, eref, "engagement")
    assert not firm.db.outbox.find_one({"run_id": run["id"]})
    item = firm.db.items.find_one({"run_id": run["id"], "step_id": "accept", "status": {"$in": ["open", "claimed"]}})
    assert item["role"] == "partner" and item["persons_only"]
    portal = Portal(firm)
    assert portal.about_choices(cref, portal.kind("sign-engagement")) == []
    with pytest.raises(Invalid, match="fill in"):
        firm.move_record(anne, eref, "drafting", {}, signature=ACCEPT)
    firm.move_record(anne, eref, "drafting", {"acceptance_note": "New client, identity checked, no conflicts."},
                     signature=ACCEPT)
    run_all_local(firm, log=quiet)
    eng = firm.records.read(*eref.split("/"))
    assert eng["status"] == "proposed" and eng["letter"] and eng["sent_on"]
    assert (eng["accepted_by"], eng["accepted_on"]) == ("anne", _today(firm))
    assert firm.db.outbox.find_one({"run_id": run["id"]})
    assert [c["ref"] for c in portal.about_choices(cref, portal.kind("sign-engagement"))] == [eref]
    ev = firm.db.events.find_one({"action": "record.signed", "subject": eref})
    assert ev["actor"] == "anne" and ev["data"]["signed"]["meaning"] == ACCEPT


def test_an_engagement_s_work_names_its_client_once(firm):
    """An engagement's title already names its client ("Personal tax (T1) 2025 · Noah Gallant"), so its work is
    named for it alone, in the partner's list as everywhere (``Hub.run_title``): not "· Noah Gallant" said again. A
    title that does not name its client is still followed by their name."""
    anne = firm.member("anne")
    cref, eref = _new_engagement(firm)
    run = _run_on(firm, eref, "engagement")
    title = firm.run_title(anne, run)
    assert title == "Engagement Personal tax (T1) 2025 · Noah Gallant", title
    (row,) = [i for i in firm.engine.inbox(anne) if i["run_id"] == run["id"]]
    assert row["run_title"] == title and row["run_title"].count("Noah Gallant") == 1
    # one whose title does not name its client (the client renamed since; no name copied) is followed by it
    sophie = firm.member("sophie")
    firm.update_record(sophie, cref, {"name": "Noé Gallant"})
    assert firm.run_title(anne, run) == "Engagement Personal tax (T1) 2025 · Noah Gallant · Noé Gallant"
    firm.update_record(sophie, eref, {"client_name": ""})
    assert firm.run_title(anne, run) == "Engagement Personal tax (T1) 2025 · Noé Gallant"


def test_only_a_partner_accepts_an_engagement_never_a_manager_or_an_agent(firm):
    """Accepting is a partner's signature; and nobody skips it by opening an engagement already past it."""
    rob, agent, sophie = firm.member("rob"), firm.member("documents-agent"), firm.member("sophie")
    cref, eref = _new_engagement(firm)
    with pytest.raises(Invalid, match="starts as 'acceptance'"):
        firm.create_record(sophie, "Engagement", {"client": cref, "client_name": "Noah Gallant",
                                                  "service": "bookkeeping", "year": 2025, "status": "proposed"})
    with pytest.raises(Denied, match=r"needs the partner \(CPA\) role"):
        firm.move_record(rob, eref, "drafting", {"acceptance_note": "Fine."}, signature=ACCEPT)
    with pytest.raises(Denied, match="only a person signs"):
        firm.move_record(agent, eref, "drafting", {"acceptance_note": "Fine."}, signature=ACCEPT)
    assert firm.records.read(*eref.split("/"))["status"] == "acceptance"


def test_an_engagement_the_firm_does_not_accept_ends_there(firm):
    """Not accepted: the partner says why, no letter goes out, and nothing more is done on it."""
    anne = firm.member("anne")
    cref, eref = _new_engagement(firm)
    run = _run_on(firm, eref, "engagement")
    with pytest.raises(Invalid, match="fill in"):
        firm.move_record(anne, eref, "not-accepted", {})
    firm.move_record(anne, eref, "not-accepted", {"acceptance_note": "A conflict: we act for the other party."})
    run_all_local(firm, log=quiet)
    eng = firm.records.read(*eref.split("/"))
    assert eng["status"] == "not-accepted" and not eng.get("letter") and not eng.get("accepted_by")
    assert firm.engine.run(run["id"])["status"] != "running"
    assert not firm.db.runs.find_one({"record": eref, "status": "running"})
    assert not firm.db.outbox.find_one({"run_id": run["id"]})
    assert not firm.records.search("T1Return", subject=cref, limit=None)
    rt = firm.record_type("Engagement")
    # no move leaves it: only its workflow starting on it again would (the entry every state has)
    assert not [t for t in rt.lifecycle["transition"] if "not-accepted" in t["from"] and not t.get("entry")]


def test_last_month_s_close_is_opened_only_on_a_bookkeeping_engagement_under_way(firm):
    """A month is closed for a client whose books the firm keeps: their bookkeeping engagement accepted, signed and
    active. One nobody has accepted yet is not offered "Open last month's close", and it is not started on it by
    hand: no close is made for that client, nor their chart copied. Once it is under way it is offered."""
    from nova.web.server import App
    anne, sophie = firm.member("anne"), firm.member("sophie")
    c = firm.create_record(sophie, "Business", {"name": "Driftwood Café", "email": "books@driftwood.example",
                                                "business_type": "ccpc", "services": ["bookkeeping"],
                                                "partner_in_charge": "anne"})
    cref = f"Business/{c['id']}"
    e = firm.create_record(sophie, "Engagement", {"client": cref, "client_name": "Driftwood Café",
                                                  "service": "bookkeeping", "year": firm.engine.now().year,
                                                  "fee": 2400, "status": "acceptance"})
    eref = f"Engagement/{e['id']}"
    run_all_local(firm, log=quiet)
    app = App(firm, dev=False)
    assert "/start/month-open" not in app.start_buttons(anne, "Engagement", eref)
    with pytest.raises(Invalid, match="Open last month's close is not for this engagement as it is now"):
        firm.engine.start(anne, "month-open", record=eref)
    assert not firm.records.search("PeriodClose", subject=cref, limit=None)
    assert not firm.records.search("Account", subject=cref, limit=None)
    _accept(firm, eref)
    _sign(firm, cref, eref)
    run_all_local(firm, log=quiet)
    assert firm.records.read(*eref.split("/"))["status"] == "active"
    assert "/start/month-open" in app.start_buttons(anne, "Engagement", eref)


def test_next_year_s_engagement_is_accepted_again_when_its_season_comes(firm):
    """A planned engagement (next year's, made when this year's closes) waits for its season, then comes back to a
    partner to accept, every year, before its letter goes out."""
    from datetime import timedelta
    cref, eref = _new_engagement(firm, status="planned")
    eng = firm.records.read(*eref.split("/"))
    assert eng["status"] == "planned"
    firm.engine.tick(firm.engine.now() + timedelta(days=400))
    run_all_local(firm, log=quiet)
    eng = firm.records.read(*eref.split("/"))
    assert eng["status"] == "acceptance" and not eng.get("letter")
    run = _run_on(firm, eref, "engagement")
    assert firm.db.items.find_one({"run_id": run["id"], "step_id": "accept", "status": {"$in": ["open", "claimed"]}})
    assert not firm.db.outbox.find_one({"run_id": run["id"]})


def test_a_client_is_given_the_next_client_number_and_none_is_written_by_hand(firm):
    sophie = firm.member("sophie")
    one = firm.create_record(sophie, "Individual", {"name": "Sarah MacNeil", "email": "s@example.ca"})
    two = firm.create_record(IMPORTER, "Individual", {"name": "Noah Gallant", "email": "n@example.ca"})
    assert (one["client_number"], two["client_number"]) == ("TW-0001", "TW-0002")
    assert firm.find_key(sophie, "tw-0002")["number"] == "TW-0002"
    with pytest.raises(Invalid, match="Nova gives"):
        firm.create_record(sophie, "Individual", {"name": "Ava Pike", "client_number": "TW-0900"})
    with pytest.raises(Invalid, match="Nova gives"):
        firm.update_record(sophie, f"Individual/{one['id']}", {"client_number": "TW-0007"})
    assert firm.records.read("Individual", one["id"])["client_number"] == "TW-0001"


def test_rates_are_records_partners_and_managers_enter_and_staff_read(firm):
    staff, rob = firm.member("ethan"), firm.member("rob")
    rows = firm.records.search("TaxRate", limit=None)
    assert {(r["kind"], r["jurisdiction"], r.get("year")) for r in rows} >= {
        ("income-tax", "federal", 2025), ("income-tax", "NS", 2025), ("cpp", "federal", 2025), ("ei", "federal", 2025),
        ("income-tax", "federal", 2024), ("sales-tax", "NS", None)}
    ei = {"kind": "ei", "jurisdiction": "federal", "year": 2026, "rate": "0.0163", "max_earnings": "68900"}
    with pytest.raises(Denied):
        firm.create_record(staff, "TaxRate", ei)
    made = firm.create_record(rob, "TaxRate", ei)
    assert firm.read_record(staff, f"TaxRate/{made['id']}")["rate"] == Decimal("0.0163")
    # one of a kind, place and year; one sales tax a day
    with pytest.raises(Invalid):
        firm.create_record(rob, "TaxRate", {**ei, "rate": "0.0170"})
    with pytest.raises(Invalid):
        firm.create_record(rob, "TaxRate", {"kind": "sales-tax", "jurisdiction": "NS", "effective_from": "2025-04-01",
                                            "rate": "0.13"})
    # what each kind says
    with _refused("no tax year"):
        firm.create_record(rob, "TaxRate", {"kind": "sales-tax", "jurisdiction": "NB", "year": 2026, "rate": "0.15",
                                            "effective_from": "2026-01-01"})
    with _refused("brackets, the first from 0"):
        firm.create_record(rob, "TaxRate", {"kind": "income-tax", "jurisdiction": "NB", "year": 2026, "rate": "0.094",
                                            "basic_amount": "13664", "brackets": [{"over": "51306", "rate": "0.14"}]})
    with _refused("maximum earnings"):
        firm.create_record(rob, "TaxRate", {"kind": "cpp", "jurisdiction": "federal", "year": 2026, "rate": "0.0595"})


def test_an_invoice_charges_the_hst_in_force_on_the_day_it_is_issued_and_none_on_no_rate(firm):
    mod = firm.pack.module
    assert mod.sales_tax_rate(firm, date(2025, 3, 31)) == Decimal("0.15")
    assert mod.sales_tax_rate(firm, date(2025, 4, 1)) == Decimal("0.14")
    assert mod.sales_tax_rate(firm, date(2010, 6, 30)) is None
    # a province's new rate is a record: invoices from its day on charge it
    firm.create_record(firm.member("anne"), "TaxRate", {"kind": "sales-tax", "jurisdiction": "NS", "rate": "0.13",
                                                        "effective_from": "2027-01-01"})
    assert mod.sales_tax_rate(firm, date(2026, 12, 31)) == Decimal("0.14")
    assert mod.sales_tax_rate(firm, date(2027, 1, 1)) == Decimal("0.13")
    # no rate on file for the day: nothing is invoiced, and the step fails to a person
    cref = _client(firm)
    (ret,) = firm.records.search("T1Return", subject=cref, limit=None)  # last year's, assessed
    firm.engine.now = lambda: datetime(2009, 12, 1, 9, 0)
    with pytest.raises(ValueError, match="no HST rate"):
        mod.act_invoice(firm.engine, {"id": "r-1", "record": f"T1Return/{ret['id']}"}, None, {}, IMPORTER,
                        description="2025 T1")
    assert not firm.records.search("Invoice", subject=cref, limit=None)


def _invoice(firm, cref, **data):
    return firm.create_record(IMPORTER, "Invoice", {"client": cref, "client_name": "Sarah MacNeil",
                                                    "description": "2025 T1", "status": "draft", **data})


def test_an_invoice_s_lines_add_up_to_its_fee_its_hst_is_the_fee_at_its_rate_and_its_total_both(firm):
    cref = _client(firm)
    lines = [{"description": "T1 preparation", "amount": "300.00"}, {"description": "Rental schedule", "amount": "50"}]
    inv = _invoice(firm, cref, lines=lines, amount="350", hst_rate="0.14", hst="49.00", total="399.00")
    assert inv["amount"] == Decimal("350.00")
    with _refused("the fee is the sum of the lines"):
        _invoice(firm, cref, lines=lines, amount="400", hst_rate="0.14", hst="56.00", total="456.00")
    with _refused("HST is the fee at the HST rate"):
        _invoice(firm, cref, lines=lines, amount="350", hst_rate="0.14", hst="52.50", total="402.50")
    with _refused("the total is the fee plus HST"):
        _invoice(firm, cref, lines=lines, amount="350", hst_rate="0.14", hst="49.00", total="400.00")
    with _refused("the fee is the sum of the lines"):
        firm.update_record(IMPORTER, f"Invoice/{inv['id']}", {"lines": lines[:1]})


def test_a_return_is_estimated_with_its_own_year_s_rates_and_a_year_with_none_goes_to_a_person(firm):
    mod = firm.pack.module
    slips = [{"resourceType": "TaxSlip", "year": y, "status": "extracted", "slip_type": "T4", "amount": "64500",
              "tax_deducted": "12400"} for y in (2023, 2024, 2025)]
    e24, e25 = (mod.estimate(slips[i:i + 1], y, mod.tax_rates(firm, y)) for i, y in ((1, 2024), (2, 2025)))
    assert e24["total_income"] == e25["total_income"] == Decimal("64500")
    assert e24["net_refund"] != e25["net_refund"]  # the brackets, basic amounts and EI differ by year
    # a year's estimate never borrows another's rates
    with pytest.raises(ValueError, match="no 2025 rates"):
        mod.estimate(slips[2:], 2025, mod.tax_rates(firm, 2024))
    # 2023: nothing on file. Nothing is estimated, and the comparison puts the return over the risk line
    out = mod.compare({"year": 2023}, slips, [], mod.tax_rates(firm, 2023))
    assert out["estimate"] is None and out["over_line"]
    assert any(r.startswith("No 2023 rates on file") for r in out["reasons"])
    # the draft stand-in hands it to a person
    got = mod.standin_t1_draft({"context": {"compare": out, "record:tax": [{"resourceType": "T1Return", "year": 2023}]}})
    assert got["escalate"]


def test_an_upgrade_to_1_7_enters_the_rates_the_pack_had_in_its_code_once(monkeypatch):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    hub = snapshot_hub("accounting_office_without_rates", PACK, lambda h: h.install(PACK))
    assert not hub.records.search("TaxRate", limit=None)  # a firm installing the pack enters its own
    hub.db.set_setting("pack_upgrades_done", [])  # as a hub on 1.6 has it
    # and 1.8's, which finds no client to move, and 1.9's and 1.10's, the agent having the models for pictures the
    # pack names, and the CPP2 rates entered with the rest; 1.12's proposes the agents' models off the premises; 1.13's
    # finds the documents agent sorting already; 1.14's finds the tax agent with the senior as its sponsor
    done, clients, sees, reads, claude, sorts, senior, *later = hub.run_pack_upgrades()
    assert (done["upgrade"], clients["upgrade"], clients["clients_moved"]) == \
        ("1.7-rates-are-records", "1.8-clients-by-kind", 0)
    assert sees == {"upgrade": "1.9-documents-agent-sees", "profiles_proposed": 0}
    assert reads == {"upgrade": "1.10-documents-agent-reads", "profiles_proposed": 0, "rates_made": 0}
    assert claude == {"upgrade": "1.12-agents-work-with-claude", "profiles_proposed": 2}
    assert sorts == {"upgrade": "1.13-documents-agent-sorts", "profiles_proposed": 0}
    assert senior == {"upgrade": "1.14-senior-sponsors-tax-agent", "sponsor_moved": 0}
    assert len(hub.records.search("TaxRate", limit=None)) == len(hub.pack.module.SEED_RATES)
    assert hub.run_pack_upgrades() == [] and hub.pack.module.seed_rates(hub, IMPORTER) == []


# ------------------------------------------------------------------ a client is an individual or a business (accounting 1.8)
def _client_as_1_7(hub) -> str:
    """Client as 1.7 had it: one type records were made as, a person or a business by its kind, with both kinds'
    fields."""
    types = hub.pack.dir / "types"

    def fields(t):
        return "[[field]]" + (types / f"{t}.toml").read_text().split("[[field]]", 1)[1]
    kind = ('[[field]]\nname = "kind"\nlabel = "Person or business"\ntype = "choice"\nchoices = ["person", "business"]\n'
            'required = true\n\n')
    return (types / "Client.toml").read_text().replace("abstract = true\n", "") + kind + fields("Individual") + \
        "\n" + fields("Business")


def _in_force(firm, src):
    import tomllib
    tid = tomllib.loads(src)["id"]
    p = firm.propose("type", firm.member("anne"), src)
    firm.approve(firm.member("rob"), "type", tid, p["version"])
    return firm.record_type(tid)


def test_an_upgrade_to_1_8_moves_each_client_to_its_kind_keeping_its_key_and_number(firm):
    """A 1.7 hub's clients are each a Client, a person or a business by its kind. Once Client's 1.8 version (abstract)
    is in force, the upgrade makes each an Individual or a Business with its id, its CLI key and its client number;
    what named it names it, and the other kind's fields, and kind, go."""
    now = firm.record_type("Client").source
    assert not _in_force(firm, _client_as_1_7(firm)).abstract
    # as a hub on 1.7 has it (the later upgrades, which are not about clients, done)
    firm.db.set_setting("pack_upgrades_done", [u for u in firm.pack.upgrades if u != "1.8-clients-by-kind"])
    person = firm.create_record(IMPORTER, "Client", {"kind": "person", "name": "Sarah MacNeil", "birth_date": "1980-02-03",
                                                     "sin": "046454286", "services": ["t1"]})
    company = firm.create_record(IMPORTER, "Client", {"kind": "business", "name": "Harbourview Bakery Ltd.",
                                                      "business_type": "ccpc", "fiscal_year_end": "12-31",
                                                      "marital_status": "single", "services": ["t2"]})
    owns = firm.create_record(IMPORTER, "Relationship", {"client": f"Client/{person['id']}",
                                                         "other": f"Client/{company['id']}", "kind": "owner",
                                                         "percent": 100})
    keys = {r["id"]: (r["meta"]["key"], r["client_number"]) for r in (person, company)}
    assert firm.run_pack_upgrades() == []  # Client is not abstract yet: the upgrade waits

    assert _in_force(firm, now).abstract  # approving it runs the upgrade
    assert firm.db.records.count({"type": "Client"}) == 0
    sarah, bakery = firm.records.read("Individual", person["id"]), firm.records.read("Business", company["id"])
    assert (sarah["meta"]["key"], sarah["client_number"]) == keys[person["id"]]
    assert (bakery["meta"]["key"], bakery["client_number"]) == keys[company["id"]]
    assert "kind" not in sarah and sarah["sin"] == "046454286" and "marital_status" not in bakery
    rel = firm.records.read("Relationship", owns["id"])
    assert (rel["client"], rel["other"]) == (f"Individual/{person['id']}", f"Business/{company['id']}")
    assert firm.resolve_ref(f"Client/{person['id']}") == f"Individual/{person['id']}"
    (done,) = [e for e in firm.track.trusted({"action": "practice.upgrade_applied"})
               if e["data"]["upgrade"] == "1.8-clients-by-kind"]
    assert (done["data"]["clients_moved"], done["data"]["fields_dropped"]) == (2, 1)
    assert firm.run_pack_upgrades() == []


def test_a_t1_is_an_individual_s_and_a_business_s_engagement_opens_none(firm):
    sophie = firm.member("sophie")
    biz = firm.create_record(sophie, "Business", {"name": "Harbourview Bakery Ltd.", "business_type": "ccpc",
                                                  "fiscal_year_end": "12-31", "services": ["t2"]})
    bref = f"Business/{biz['id']}"
    with pytest.raises(Invalid):
        firm.create_record(IMPORTER, "T1Return", {"client": bref, "client_name": biz["name"], "year": 2025,
                                                  "status": "gathering"})
    with pytest.raises(ValueError, match="T1 return is an individual's"):
        firm.pack.module.start_t1(firm.engine, {"id": "r"}, {"id": "e", "client": bref, "year": 2025}, IMPORTER)
    with _refused("Client is abstract"):
        firm.create_record(sophie, "Client", {"name": "Somebody"})
    # both kinds are clients: one list, one key, one series of client numbers
    ind = firm.create_record(sophie, "Individual", {"name": "Noah Gallant", "birth_date": "1990-01-01"})
    assert {r["id"] for r in firm.search_records(sophie, "Client")} >= {biz["id"], ind["id"]}
    assert biz["meta"]["key"].split("-")[0] == ind["meta"]["key"].split("-")[0] == "CLI"
    assert int(ind["client_number"][3:]) == int(biz["client_number"][3:]) + 1


def test_an_overlay_s_own_kind_of_individual_is_filed_like_any_individual(firm):
    """A practice's own type under Individual (an overlay's Farmer) is an individual everywhere the pack asks: a T1
    is opened for one, the pack summarizes and greets one as a person, and the portal signs one in."""
    farmer = _in_force(firm, 'id = "Farmer"\nextends = "Individual"\n[[field]]\nname = "farm"\nlabel = "Farm"\n'
                              'type = "string"\n')
    assert farmer.is_a("Client") and farmer.key == "CLI"
    jean = firm.create_record(firm.member("sophie"), "Farmer", {
        "name": "Jean Arsenault", "birth_date": "1970-05-05", "self_employed": True, "farm": "Arsenault Orchards",
        "services": ["t1"], "partner_in_charge": "anne"})
    ref = f"Farmer/{jean['id']}"
    firm.create_record(IMPORTER, "T1Return", {"client": ref, "client_name": jean["name"], "year": 2024,
                                              "status": "assessed", "filed_on": "2025-04-10"})
    mod = firm.pack.module
    assert mod._first_name(jean, firm.is_a) == "Jean" and mod._kind(jean, firm.is_a) == "Individual"
    assert "self-employed" in firm.pack.summarize(jean, is_a=firm.is_a)
    assert firm.facts(jean)["age"] >= 50
    from nova.portal import Portal
    assert Portal(firm)._find(jean["client_number"], {"birth_date": "1970-05-05"}) == ref


def _numbers(firm, who, vid):
    """The view's widgets as ``who`` sees them, by title."""
    from nova import views as viewmod
    view = firm.view(vid)
    assert firm.check_view(view) == []
    return {w["title"]: w for w in viewmod.compute(firm, firm.member(who), view)}


def _hst(amount):
    return (Decimal(amount) * Decimal("0.14")).quantize(Decimal("0.01"), ROUND_HALF_UP)


def _billed(firm, cref, name, amount, issued, due=None, status="sent"):
    from datetime import timedelta
    issued_on = date.fromisoformat(_today(firm)) + timedelta(days=issued)
    hst = _hst(amount)
    return firm.create_record(IMPORTER, "Invoice", {
        "client": cref, "client_name": name, "description": "Work", "amount": amount, "hst_rate": "0.14", "hst": hst,
        "total": Decimal(amount) + hst, "issued_on": issued_on.isoformat(), "status": status,
        "due_on": (issued_on + timedelta(days=30 if due is None else due)).isoformat()})


def test_the_firm_s_receivables_are_totalled_to_the_cent_in_their_ageing_bands(firm):
    cref = _client(firm)
    # due in: 10 days; 5 and 30 days ago; 31; 75; 120 (each issued 30 days before it was due); one paid, one void
    for amount, due_ago in (("100.10", -10), ("200.20", 5), ("0.10", 30), ("300.30", 31), ("50.05", 75),
                            ("10.00", 120)):
        _billed(firm, cref, "Sarah MacNeil", amount, -30 - due_ago)
    _billed(firm, cref, "Sarah MacNeil", "999.99", -200, status="paid")
    w = _numbers(firm, "anne", "firm-receivables")
    total = lambda *a: sum(Decimal(x) + _hst(x) for x in a)  # noqa: E731
    assert w["Owed to the firm"]["number"] == total("100.10", "200.20", "0.10", "300.30", "50.05", "10.00")
    assert w["Not yet due"]["number"] == total("100.10")
    assert w["1 to 30 days past due"]["number"] == total("200.20", "0.10")
    assert w["31 to 60 days past due"]["number"] == total("300.30")
    assert w["61 to 90 days past due"]["number"] == total("50.05")
    assert w["Over 90 days past due"]["number"] == total("10.00")
    assert [r["total"] for r in w["Past due"]["rows"]] == [total(a) for a in ("10.00", "50.05", "300.30", "0.10",
                                                                             "200.20")]
    # the tax agent reads no invoices: it is told what the numbers need, not a number
    agent = _numbers(firm, "tax-agent", "firm-receivables")["Owed to the firm"]
    assert agent["note"].startswith("needs access") and agent.get("number") is None


def test_the_firm_s_billing_is_drawn_month_by_month_for_each_partner_and_its_work_by_partner(firm):
    cref = _client(firm)
    rob_client = firm.create_record(firm.member("sophie"), "Individual", {"name": "Noah Gallant",
                                                                      "email": "n@example.ca", "partner_in_charge": "rob"})
    nref = f"Individual/{rob_client['id']}"
    _billed(firm, cref, "Sarah MacNeil", "350.00", -40)
    _billed(firm, cref, "Sarah MacNeil", "0.10", -40)
    _billed(firm, nref, "Noah Gallant", "650.00", 0)
    _billed(firm, nref, "Noah Gallant", "800.00", -400)  # more than a year ago: not drawn
    w = _numbers(firm, "anne", "firm-billing")
    assert w["Billed in the last year"]["number"] == Decimal("1000.10")
    line = w["Billed each month, by partner"]["line"]
    by = {s["name"]: s["values"] for s in line["series"]}
    assert set(by) == {firm.member("anne")["name"], firm.member("rob")["name"]}
    assert sum(by[firm.member("anne")["name"]]) == Decimal("350.10")
    assert sum(by[firm.member("rob")["name"]]) == Decimal("650.00")
    # the work under way: the engagement accepted and sent is not yet under way; the open return is Anne's
    _sign(firm, cref, _engagement(firm, cref))
    run_all_local(firm, log=quiet)
    wip = _numbers(firm, "rob", "firm-wip")
    assert wip["Open returns by partner"]["counts"] == {firm.member("anne")["name"]: 1}
    assert wip["Fees under way by partner"]["counts"] == {firm.member("anne")["name"]: Decimal("350")}


def test_the_partners_sign_offs_are_listed_and_counted(firm):
    _client(firm)  # Anne accepted the engagement, signed
    w = _numbers(firm, "anne", "firm-sign-offs")
    assert [(r["by"], r["meaning"]) for r in w["Latest sign-offs"]["rows"]] == [("anne", ACCEPT)]
    assert w["Sign-offs by person"]["counts"] == {firm.member("anne")["name"]: 1}
    assert firm.view("firm-sign-offs").roles == ["partner"]


# ------------------------------------------------------------------ a slip read from its file (accounting 1.9)
def _slip_from(firm, member, cref, data, name, ctype):
    f = firm.add_file(member, "TaxSlip", data, name, ctype)
    return "TaxSlip/" + firm.create_record(member, "TaxSlip", {"client": cref, "status": "received",
                                                                "source": "portal", "file": f})["id"]


def test_a_slip_uploaded_as_a_pdf_is_read_from_its_words_and_the_return_goes_on(firm):
    """Kevin's slip came as a PDF: whoever adds the slip attaches it, the hub reads its words (its text layer) into
    the slip, the documents agent reads the slip from them, and the return is drafted from it."""
    mod = firm.pack.module
    cref = _signed_up(firm)
    sref = _slip_from(firm, firm.member("ethan"), cref, mod.slip_pdf(T4), "t4-2025.pdf", "application/pdf")
    words = firm.records.read(*sref.split("/"))["text"]
    assert "Employer: Harbour Logistics Ltd." in words and "Box 14: 64,500.00" in words
    ret = _draft(firm, cref)
    slip = firm.records.read(*sref.split("/"))
    assert (slip["status"], slip["slip_type"], slip["year"], slip["amount"], slip["tax_deducted"]) == \
        ("extracted", "T4", 2025, 64500.0, 12400.0)
    assert _by(firm, sref, "slip-intake", "extract") == "documents-agent"
    assert ret["total_income"] == 64500.0


T4_PHOTO = ("T4 Statement of Remuneration Paid\nYear 2025\nEmployer's name HARBOUR LOGISTICS LTD.\n"
            "Employee's name MACNEIL SARAH\nSocial insurance number 046 454 286\nProvince of employment 10 NS\n"
            "Employment income 14 64,500.00\n"
            "Income tax deducted 22 12,400.00\nEmployee's CPP contributions 16 3,629.50\n"
            "EI insurable earnings 24 64,500.00\nCPP pensionable earnings 26 64,500.00\n"
            "Employee's EI premiums 18 1,057.80")
T4_FIELDS = {"year": "2025", "employer_name": "HARBOUR LOGISTICS LTD.", "social_insurance_number": "046 454 286",
             "box_10_province_of_employment": "NS", "box_14_employment_income": "64,500.00",
             "box_16_employee_cpp_contributions": "3,629.50", "box_18_employee_ei_premiums": "1,057.80",
             "box_22_income_tax_deducted": "12,400.00", "box_24_ei_insurable_earnings": "64,500.00",
             "box_26_cpp_pensionable_earnings": "64,500.00"}
T4_READ = {"slip_type": "T4", "year": 2025, "issuer": "Harbour Logistics Ltd.", "amount": 64500.00,
           "tax_deducted": 12400.00, "boxes": "10: NS\n16: 3,629.50\n18: 1,057.80\n24: 64,500.00\n26: 64,500.00",
           "summary": "T4 2025: $64,500.00."}


class Reader:
    """Stands for Ollama: GLM-OCR reading a photo (its words, then a T4's boxes), and the documents agent's model
    answering from what it read: what each is asked, and what it answers."""
    external = False

    def __init__(self, answers, words=T4_PHOTO, fields=T4_FIELDS):
        self.answers, self.words, self.fields, self.reads, self.asked = list(answers), words, fields, [], []

    def read(self, model, prompt, pictures, ctx):
        self.reads.append((model, ctx["keys"], [p["data"] for p in pictures]))
        return json.dumps(self.fields) if ctx["keys"] else self.words

    def __call__(self, model, system, prompt, schema, ctx, pictures=(), thinking=None):
        self.asked.append((model, prompt, list(pictures), schema["properties"]["answer"]["properties"]))
        return {"answer": self.answers.pop(0), "escalate": False, "reason": "read"}


def _answers_on_ollama(firm):
    """The documents agent answers with a model on Ollama, as a firm's does (a second policy owner approves it)."""
    firm.approve_agent_profile(firm.member("anne"), "documents-agent", firm.propose_agent_profile(
        firm.member("sophie"), "documents-agent", {"model": "ollama/qwen3.5:4b"})["version"])


def _sees_without_reading(firm):
    """The documents agent as a firm whose agent has no reading model has it: shown a photo by its model for
    pictures. Taking the reading model away only lets it do less, so its sponsor does it, in force at once."""
    assert firm.propose_agent_profile(firm.member("sophie"), "documents-agent",
                                      {"reading_model": ""})["status"] == "active"


def test_a_slip_photo_is_read_by_the_model_that_can_see_it_and_checked_against_the_words_it_wrote(firm):
    """A client's phone photo of their T4, at a firm whose documents agent has no reading model: the hub reads no
    words from a picture, so the agent's model for pictures is shown it. It writes the slip's words as printed and
    reads the slip from them: an answer with no words is refused, and so is an amount that is not in them. What it
    wrote is the slip's text from then on."""
    from nova.models import ModelGateway
    mod = firm.pack.module
    _sees_without_reading(firm)
    cref = _signed_up(firm)
    photo = mod.blurred_photo()
    sref = _slip_from(firm, firm.member("client-portal"), cref, photo, "IMG_0412.png", "image/png")
    assert not firm.records.read(*sref.split("/")).get("text")  # a photo has no words for the hub to read
    answers = [{**T4_READ, "text": ""}, {**T4_READ, "text": T4_PHOTO}]
    shown = []

    class Eyes:  # stands for the model that sees, on Ollama: what it is shown, and what it answers
        external = False

        def __call__(self, model, system, prompt, schema, ctx, pictures=(), thinking=None):
            shown.append((model, [p["data"] for p in pictures]))
            assert "record:client-documents" not in prompt  # the photo alone: no other slip of the client's to copy
            return {"answer": answers.pop(0), "escalate": False, "reason": "read from the photo"}

    gw = ModelGateway(firm)
    gw.backends["ollama"] = Eyes()
    run_all_local(firm, gw, log=quiet)
    assert shown == [("qwen3.5:4b", [photo])] * 2  # refused once (no words), taken the second time
    slip = firm.records.read(*sref.split("/"))
    assert (slip["status"], slip["amount"], slip["text"]) == ("extracted", 64500.0, T4_PHOTO)
    assert firm.db.events.exists({"action": "record.viewed", "actor": "documents-agent", "subject": sref,
                                  "data.how": "file"})
    # what it read is checked against what it wrote; a slip with words of its own takes none from an agent
    guard, agent = firm.pack.guards["slip-extract"], {"id": "documents-agent", "kind": "agent"}
    pic = {"context": {"record:client-documents": [{"text": ""}], "file:file": {"picture": "image/png"}}, "by": agent}
    assert guard({**T4_READ, "text": T4_PHOTO}, pic, hub=firm) == []
    assert guard({**T4_READ, "amount": Decimal("64800.00"), "text": T4_PHOTO}, pic, hub=firm)[0] == \
        "the amount 64800.00 is not in the document's text; copy it as printed"
    assert guard({**T4_READ, "text": ""}, pic, hub=firm) == [
        "the slip is a picture: write its words in text, as printed, line by line, or escalate"]
    read = {**mod.read_slip(T4), "summary": "T4 2025: $64,500.00."}
    pdf = {"context": {"record:client-documents": [{"text": T4}], "file:file": {"picture": None}}, "by": agent}
    assert guard({**read, "text": T4}, pdf, hub=firm) == ["the slip's text was read from its file; leave text empty"]
    assert guard({**read, "text": ""}, pdf, hub=firm) == []  # its arithmetic is a person's to look at, as always


def test_a_slip_no_agent_can_read_goes_to_a_person(firm):
    """A scan (a PDF with no words) and a photo the documents agent is not shown (its models for pictures taken away):
    the agent escalates each, and the slip waits for a person, who sees the document itself."""
    import io
    from pypdf import PdfWriter
    mod, portal = firm.pack.module, firm.member("client-portal")
    cref = _signed_up(firm)
    scan = io.BytesIO()
    w = PdfWriter()
    w.add_blank_page(612, 792)
    w.write(scan)
    # taking the models for pictures away only lets the agent do less: its sponsor does it, in force at once
    assert firm.propose_agent_profile(firm.member("sophie"), "documents-agent",
                                      {"vision_model": "", "reading_model": ""})["status"] == "active"
    refs = [_slip_from(firm, portal, cref, scan.getvalue(), "scan.pdf", "application/pdf"),
            _slip_from(firm, portal, cref, mod.blurred_photo(), "IMG_0412.png", "image/png")]
    run_all_local(firm, log=quiet)
    for sref in refs:
        assert firm.records.read(*sref.split("/"))["status"] == "received"
        item = firm.db.items.find_one({"run_id": _run_on(firm, sref, "slip-intake")["id"], "step_id": "extract",
                                       "status": {"$in": ["open", "claimed"]}})
        assert item is not None and item["persons_only"], sref


def test_a_photo_the_model_says_it_could_not_read_clearly_goes_to_a_person(firm):
    """gemma4, shown a blurred photo, wrote the slip's words and added a note of its own that the picture was blurry.
    What it wrote is not the document's words, and a reading it was unsure of is not one anyone can check: it is
    refused each time, the slip is not read, and it goes to a person, who sees the photo."""
    from nova.models import ModelGateway
    mod = firm.pack.module
    _sees_without_reading(firm)
    cref = _signed_up(firm)
    sref = _slip_from(firm, firm.member("client-portal"), cref, mod.blurred_photo(), "IMG_0413.png", "image/png")
    read = {**mod.read_slip(T4), "summary": "T4 2025."}
    tries = []

    class Eyes:
        external = False

        def __call__(self, model, system, prompt, schema, ctx, pictures=(), thinking=None):
            tries.append(prompt)
            return {"answer": {**read, "text": T4 + "\n[Image is blurry, but the text is legible enough.]"},
                    "escalate": False, "reason": "read from the photo"}

    gw = ModelGateway(firm)
    gw.backends["ollama"] = Eyes()
    run_all_local(firm, gw, log=quiet)
    assert len(tries) >= 2 and "a picture you cannot read clearly is escalated" in tries[-1]
    slip = firm.records.read(*sref.split("/"))
    assert slip["status"] == "received" and not slip.get("text") and slip.get("amount") is None
    item = firm.db.items.find_one({"run_id": _run_on(firm, sref, "slip-intake")["id"], "step_id": "extract",
                                   "status": {"$in": ["open", "claimed"]}})
    assert item is not None and item["persons_only"]
    for note in ("Box 14: 64,500.00 (blurred)", "Payer: Scotiabank, I think", "Box 22: 12,400.00 (partly faded)"):
        problems = mod.guard_slip_extract({**read, "text": note}, {"by": {"kind": "agent"}, "context": {}})
        assert any("nothing of your own" in p for p in problems), note


def test_a_photo_s_reading_names_its_issuer_in_its_own_field(firm):
    """gemma4 read a clear T5 photo right but left issuer out (an answer's optional field it may skip), and wrote its
    answers (issuer: Scotiabank) into the slip's words instead. A slip read without its issuer is 'T5', which a return
    expecting 'T5 · Scotiabank' does not count: the skill asks for the issuer of every document, an answer without one
    is refused, it reads the slip again, and the slip is filed with who issued it. Its answers written in the words
    are refused too."""
    from nova.models import ModelGateway
    mod = firm.pack.module
    assert next(o for o in firm.skill("slip-extract").output if o["name"] == "issuer").get("required")
    _sees_without_reading(firm)
    cref = _signed_up(firm)
    sref = _slip_from(firm, firm.member("client-portal"), cref, mod.blurred_photo(), "IMG_0414.png", "image/png")
    words = ("T5 Statement of Investment Income\nYear\n2025\nPayer\nScotiabank\nRecipient\nSarah MacNeil\n"
             "Box 13\n325.40")
    read = {"slip_type": "T5", "year": 2025, "amount": 325.40, "tax_deducted": 0, "summary": "T5 2025.", "text": words}
    tries = []

    class Eyes:
        external = False

        def __call__(self, model, system, prompt, schema, ctx, pictures=(), thinking=None):
            tries.append(prompt)
            if "Issued by is required" in prompt:
                return {"answer": {**read, "issuer": "Scotiabank"}, "escalate": False, "reason": "read"}
            return {"answer": read, "escalate": False, "reason": "read from the photo"}

    gw = ModelGateway(firm)
    gw.backends["ollama"] = Eyes()
    run_all_local(firm, gw, log=quiet)
    assert len(tries) == 2 and "Issued by is required" in tries[1]
    slip = firm.records.read(*sref.split("/"))
    assert slip["status"] == "extracted" and slip["issuer"] == "Scotiabank" and slip["text"] == words
    assert mod.slip_key(slip) == "T5 · Scotiabank"
    photo = {"by": {"kind": "agent"}, "context": {"record:client-documents": [{}], "file:file": {"picture": "image/png"}}}
    dumped = {**read, "issuer": "Scotiabank", "text": words + "\n\nslip_type: T5\nissuer: Scotiabank"}
    assert any("the name of a field" in p for p in mod.guard_slip_extract(dumped, photo))
    assert mod.guard_slip_extract({**read, "issuer": "Scotiabank"}, photo) == []


def test_a_reading_the_slip_would_refuse_is_sent_back_to_the_agent(firm):
    """gemma4 read a T5 photo with -1.00 tax deducted (a T5 has none): the slip keeps its tax deducted at 0 or more,
    which the skill does not say. The answer is refused as it is given, with why, and the agent reads it again; the
    slip is filed, never left with a step done and its move failed."""
    from nova.models import ModelGateway
    mod = firm.pack.module
    _sees_without_reading(firm)
    cref = _signed_up(firm)
    sref = _slip_from(firm, firm.member("client-portal"), cref, mod.blurred_photo(), "IMG_0415.png", "image/png")
    words = ("T5 Statement of Investment Income\nYear: 2025\nPayer: Scotiabank\nRecipient: Sarah MacNeil\n"
             "Box 13: 325.40")
    read = {"slip_type": "T5", "year": 2025, "issuer": "Scotiabank", "amount": 325.40, "text": words,
            "summary": "T5 2025."}
    tries = []

    class Eyes:
        external = False

        def __call__(self, model, system, prompt, schema, ctx, pictures=(), thinking=None):
            tries.append(prompt)
            fixed = "Tax deducted is below 0" in prompt
            return {"answer": {**read, "tax_deducted": 0 if fixed else -1}, "escalate": False, "reason": "read"}

    gw = ModelGateway(firm)
    gw.backends["ollama"] = Eyes()
    run_all_local(firm, gw, log=quiet)
    assert len(tries) == 2 and "Tax deducted is below 0" in tries[1]
    assert '"issuer": "Scotiabank"' in tries[1] and "change only what was refused" in tries[1]  # what it had right
    slip = firm.records.read(*sref.split("/"))
    assert slip["status"] == "extracted" and slip["tax_deducted"] == 0
    assert not firm.db.items.find_one({"run_id": _run_on(firm, sref, "slip-intake")["id"], "kind": "notice"})


def test_a_t4_photo_is_read_by_the_reading_model_and_filed_when_its_boxes_hold_together(firm):
    """A client's photo of their T4: the documents agent's reading model (GLM-OCR) reads it first, its words and each
    box by name, and its model answers from what was read, shown neither the photo nor any other slip of the
    client's. The words are the slip's text and its year, employer, amounts and boxes the answer, as read: the model
    is not asked them (one that copied them put box 44's amount in box 17), so what it would have written does not
    count. Its boxes hold together (each printed, CPP and EI as the 2025 rates give), so it is filed."""
    from nova.models import ModelGateway
    mod = firm.pack.module
    _answers_on_ollama(firm)
    cref = _signed_up(firm)
    photo = mod.blurred_photo()
    sref = _slip_from(firm, firm.member("client-portal"), cref, photo, "IMG_0412.png", "image/png")
    r = Reader([{**T4_READ, "text": "words of its own", "issuer": "Harbor", "boxes": "17: 3,629.50"}])
    gw = ModelGateway(firm)
    gw.backends["ollama"] = r
    run_all_local(firm, gw, log=quiet)
    keys = firm.skill("slip-extract").reading["forms"][0]["fields"]
    assert r.reads == [("glm-ocr", None, [photo]), ("glm-ocr", keys, [photo])]
    assert {"box_10_province_of_employment", "box_28_exempt_cpp_qpp", "box_29_employment_code",
            "box_50_rpp_registration_number"} <= set(keys)
    (model, prompt, shown, props), = r.asked
    assert model == "qwen3.5:4b" and shown == [] and set(props) == {"slip_type", "summary"}
    assert "read for you, here: IMG_0412.png (image/png)" in prompt
    assert '"box_14_employment_income": "64,500.00"' in prompt
    assert "record:client-documents" not in prompt
    slip = firm.records.read(*sref.split("/"))
    assert (slip["status"], slip["year"], slip["issuer"], slip["amount"], slip["tax_deducted"], slip["text"]) == \
        ("extracted", 2025, "HARBOUR LOGISTICS LTD.", 64500.0, 12400.0, T4_PHOTO)
    assert slip["boxes"] == "10: NS\n16: 3,629.50\n18: 1,057.80\n24: 64,500.00\n26: 64,500.00"


def test_a_scanned_t4_is_read_page_by_page_here_and_filed_when_its_boxes_hold_together(firm):
    """A client's T4 as a scanned PDF: its page is a picture, with no words. The runner takes the page's picture out
    of the file, here, and the reading model (GLM-OCR) reads it as it reads a photo: words, then the T4's boxes. The
    slip is filed from what was read, as for a photo; nothing of the scan goes to another model."""
    import zlib
    from nova import filetext
    from nova.models import ModelGateway
    from test_scans import scanned_pdf
    _answers_on_ollama(firm)
    cref = _signed_up(firm)
    scan = scanned_pdf([("/Width 40 /Height 30 /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode",
                         zlib.compress(bytes(range(40)) * 30))])
    sref = _slip_from(firm, firm.member("client-portal"), cref, scan, "T4-scan.pdf", "application/pdf")
    assert not firm.records.read(*sref.split("/")).get("text")  # no words the hub could read
    (page,), _ = filetext.page_pictures(scan)
    r = Reader([{**T4_READ, "text": "words of its own"}])
    gw = ModelGateway(firm)
    gw.backends["ollama"] = r
    run_all_local(firm, gw, log=quiet)
    keys = firm.skill("slip-extract").reading["forms"][0]["fields"]
    assert r.reads == [("glm-ocr", None, [page["data"]]), ("glm-ocr", keys, [page["data"]])]
    (model, prompt, shown, _), = r.asked
    assert model == "qwen3.5:4b" and shown == [] and "read for you, here: T4-scan.pdf (application/pdf)" in prompt
    slip = firm.records.read(*sref.split("/"))
    assert (slip["status"], slip["year"], slip["amount"], slip["text"]) == ("extracted", 2025, 64500.0, T4_PHOTO)


def test_a_t4_photo_whose_boxes_do_not_hold_together_goes_to_a_person(firm):
    """The reading model read the slip's EI premiums as box 16 and its CPP as box 18. Each amount is printed on the
    slip, but neither is what the 2025 rates give from its earnings: the answer is refused, with why, and the slip goes
    to a person at once, who reads the photo. Its boxes were read for the agent (by its reading model), so asking it
    again would only give the same boxes back. Nothing of it is filed."""
    from nova.models import ModelGateway
    mod = firm.pack.module
    _answers_on_ollama(firm)
    cref = _signed_up(firm)
    sref = _slip_from(firm, firm.member("client-portal"), cref, mod.blurred_photo(), "IMG_0416.png", "image/png")
    swapped = {**T4_FIELDS, "box_16_employee_cpp_contributions": "1,057.80", "box_18_employee_ei_premiums": "3,629.50"}
    r = Reader([T4_READ, T4_READ], fields=swapped)
    gw = ModelGateway(firm)
    gw.backends["ollama"] = r
    run_all_local(firm, gw, log=quiet)
    assert len(r.asked) == 1 and len(r.reads) == 2  # read once (its words, its fields), answered once: not again
    slip = firm.records.read(*sref.split("/"))
    assert slip["status"] == "received" and slip.get("amount") is None and not slip.get("text")
    item = firm.db.items.find_one({"run_id": _run_on(firm, sref, "slip-intake")["id"], "step_id": "extract",
                                   "status": {"$in": ["open", "claimed"]}})
    assert item["persons_only"] and "box 16 (CPP) is 1057.80, but box 26 (64500.00) gives 3629.50" in item["note"]
    assert "box 18 (EI)" in item["note"]
    assert "046" not in item["note"]  # a SIN is never repeated in why


def test_a_t4_read_from_a_photo_is_checked_against_its_words_and_its_own_arithmetic(firm):
    """What the slip guard holds a T4 an agent read from a photo to, without working any box out: each amount read is
    printed in its words with its cents, and each printed is in some box; CPP, CPP2 and EI are what the year's rates
    (the firm's TaxRate records) give from its earnings boxes, within a dollar, and none is over the year's maximum;
    its other boxes are as a T4's usually are; a SIN on it passes its check digit. A Quebec slip, or one for a year
    with no rates on file, goes to a person; so does a part year's CPP, at a firm that holds its T4s to a full year.
    Each problem goes to a person at once: the boxes were read for the agent by its reading model, so it would give
    the same back if asked again."""
    guard, mark = firm.pack.guards["slip-extract"], firm.pack.module.FOR_A_PERSON
    pic = {"context": {"record:client-documents": [{"text": ""}], "file:file": {"picture": "image/png"}},
           "by": {"id": "documents-agent", "kind": "agent"}}

    def check(words=T4_PHOTO, **v):
        got = guard({**T4_READ, "text": words, **v}, pic, hub=firm)
        assert all(p.startswith(mark) for p in got), got
        return [p.removeprefix(mark) for p in got]
    read = {"10": "NS", "16": "3,629.50", "18": "1,057.80", "24": "64,500.00", "26": "64,500.00"}
    boxes = lambda **kv: "\n".join(f"{k}: {v}" for k, v in {**read, **kv}.items() if v)  # noqa: E731
    assert check() == []
    misread = "a box was misread or read into another box: escalate, and a person reads the picture"
    assert check(boxes=boxes(**{"16": "3,269.50"})) == [  # two digits read the wrong way round
        f"box 16 is read as 3269.50, which is not an amount in the slip's words; {misread}",
        "3629.50 is printed on the slip but is in no box read; " + misread,
        f"box 16 (CPP) is 3269.50, but box 26 (64500.00) gives 3629.50 to 3837.75 at 2025's rate; {misread}"]
    assert check(boxes=boxes(**{"18": ""})) == [
        "1057.80 is printed on the slip but is in no box read; " + misread,
        f"box 18 (EI) is 0.00, but box 24 (64500.00) gives 1057.80 at 2025's rate; {misread}"]
    assert check(boxes=boxes(**{"24": ""}), words=T4_PHOTO.replace("EI insurable earnings 24 64,500.00\n", "")) == [
        "box 24 (EI insurable earnings) is empty, and a T4 always has it (0 when there is none): it was not read; "
        "escalate"]
    rpp = T4_PHOTO + "\nRPP or DPSP registration number 50 1234567"
    assert check(rpp, boxes=boxes(**{"40": "1234567"}))[0] == \
        f"box 40 reads '1234567': an amount on a T4 is printed with its cents; {misread}"
    assert check(rpp, boxes=boxes(**{"50": "1234567"})) == []  # the RPP's number is no amount
    assert check(T4_PHOTO.replace("046 454 286", "046 454 287")) == [
        "a SIN in the slip's words fails its check digit, so it was misread: escalate, and a person reads the picture"]
    assert check(boxes=boxes(**{"20": "2,500.00"}), words=T4_PHOTO + "\nRPP contributions 20 2,500.00") == [
        f"box 20 has pension plan contributions but box 52 has no pension adjustment; {misread}"]
    assert check(boxes=boxes(**{"44": "90,000.00"}), words=T4_PHOTO + "\nUnion dues 44 90,000.00") == [
        f"box 44 (90000.00) is more than box 14 (64500.00); {misread}"]
    assert check(boxes=boxes(**{"10": "QC"}))[-1].startswith("box 10 says the slip is from Quebec")
    assert check(T4_PHOTO.replace("2025", "2023"), year=2023) == [
        "the firm has no CPP, CPP2 and EI rates for 2023 to check this T4 with: escalate, and a person checks it"]
    # exempt from EI (box 28): no premiums, and none expected
    no_ei = T4_PHOTO.replace("\nEmployee's EI premiums 18 1,057.80", "")
    assert check(no_ei, boxes=boxes(**{"18": "", "28": "EI"})) == []
    assert check(boxes=boxes(**{"28": "CPP"}))[0].startswith("box 28 marks the employee exempt from CPP, but")
    assert check(no_ei, boxes=boxes(**{"18": "", "28 CPP": "No", "28 EI": "X"})) == []  # a line a plan, as read
    assert check(no_ei, boxes=boxes(**{"18": "", "28 EI": "No"}))[-1].startswith("box 18 (EI) is 0.00, but box 24")
    # a part year: less of the exemption. Within what the year allows, unless the firm's T4s are all full years
    part = {"16": "1,680.88", "18": "492.00", "24": "30,000.00", "26": "30,000.00"}
    words = "\n".join(f"Box {k} {v}" for k, v in {**part, "14": "30,000.00", "22": "4,000.00"}.items())
    words = f"T4 Statement of Remuneration Paid\nYear 2025\n{words}"
    assert check(words, amount=30000.00, tax_deducted=4000.00, boxes=boxes(**part)) == []
    practice = firm.db.get_setting("practice", {})
    firm.db.set_setting("practice", {**practice, "slips": {"t4_full_year": True}})
    assert check(words, amount=30000.00, tax_deducted=4000.00, boxes=boxes(**part)) == [
        "box 16 (CPP) is 1680.88, not a full year's on box 26 (1576.75), and the firm's T4s are full years of regular "
        f"pay; {misread}"]
    assert check() == []


def test_the_last_slip_coming_while_staff_are_to_call_takes_the_return_on(firm):
    """Kevin's slip had not come after the organizer and the reminder, so staff were to call him. It came (he
    uploaded it, or someone added it): the call is withdrawn, nobody's work, and his return goes on to be compared
    and drafted, as it would have from waiting. It was never drafted, so nothing is cleared or called reopened."""
    from datetime import timedelta
    cref = _signed_up(firm)
    now = firm.engine.now()
    for days in (22, 37):  # no slip after the organizer, then none after the reminder
        firm.engine.tick(now + timedelta(days=days))
        run_all_local(firm, log=quiet)
    ret = _the_return(firm, cref)
    ref = f"T1Return/{ret['id']}"
    first = _run_on(firm, ref, "t1-return")
    assert ret["status"] == "slips-missing" and first["steps"]["follow-up"]["state"] == "active"
    sref = _slip_from(firm, firm.member("ethan"), cref, firm.pack.module.slip_pdf(T4), "t4-2025.pdf",
                      "application/pdf")
    run_all_local(firm, log=quiet)
    assert firm.records.read(*sref.split("/"))["status"] == "extracted"
    assert firm.db.runs.get(first["id"])["steps"]["follow-up"].get("withdrawn")
    assert firm.db.events.exists({"action": "step.withdrawn", "run_id": first["id"], "data.step": "follow-up"})
    ret = _the_return(firm, cref)
    assert ret["slips_complete"] and ret["status"] not in ("slips-missing", "comparing"), ret["status"]
    run = _run_on(firm, ref, "t1-return")
    assert run["id"] != first["id"] and run["ctx"]["reopen"]["reopened"] is False
    assert run["steps"]["compare"]["state"] == "done"


def test_the_organizer_expects_only_the_client_s_slips_on_file_from_last_year(firm):
    """The organizer's list is the client's slips from last year, by type and issuer: an example in the instructions,
    or a slip from another year, is no slip this client is expected to send; a slip still missing is one expected, and
    one is missing exactly when this year's has not come (a model that took last year's for it drafted a return with
    no slips)."""
    guard = firm.pack.guards["t1-organizer"]
    view = {"context": {"record:tax": [{"resourceType": "T1Return", "year": 2025}], "record:client-documents": [
        {"resourceType": "TaxSlip", "year": 2024, "status": "extracted", "slip_type": "T5", "issuer": "Scotiabank"},
        {"resourceType": "TaxSlip", "year": 2023, "status": "extracted", "slip_type": "T4",
         "issuer": "Irving Shipbuilding"}]}}
    ok = {"expected_slips": ["T5 · Scotiabank"], "missing_slips": ["T5 · Scotiabank"], "subject": "s", "body": "b"}
    assert guard(ok, view) == []
    assert guard({**ok, "expected_slips": ["T5 · Scotiabank", "T4 · Harbour Logistics Ltd."]}, view) == [
        "T4 · Harbour Logistics Ltd. is not one of the client's slips on file for last year; list only those, as "
        "'<slip type> · <issuer>'"]
    assert guard({**ok, "expected_slips": ["T4 · Irving Shipbuilding"], "missing_slips": []}, view) == [
        "T4 · Irving Shipbuilding is not one of the client's slips on file for last year; list only those, as "
        "'<slip type> · <issuer>'"]
    assert guard({**ok, "missing_slips": ["T5 · Scotiabank", "RRSP · Tangerine"]}, view) == [
        "RRSP · Tangerine is listed as missing but not as expected; a missing slip is one expected"]
    assert guard({**ok, "missing_slips": []}, view) == [  # last year's is on file, this year's has not come
        "T5 · Scotiabank for 2025 has not come (the one on file is last year's): list it as missing"]
    came = {"context": {**view["context"], "record:client-documents": [*view["context"]["record:client-documents"], {
        "resourceType": "TaxSlip", "year": 2025, "status": "extracted", "slip_type": "T5", "issuer": "Scotiabank"}]}}
    assert guard({**ok, "missing_slips": []}, came) == []
    assert guard(ok, came) == ["T5 · Scotiabank for 2025 is on file: it is not missing"]


def test_an_upgrade_to_1_9_proposes_the_documents_agent_s_model_for_pictures_and_nothing_changes_until_approved(firm):
    """A 1.8 hub's documents agent has no model for pictures. The upgrades propose the ones the pack names, in the
    hub's name (1.10's reading model joining 1.9's proposal, which keeps what it changes): until a policy owner
    approves them, no picture goes to either model."""
    want, reads = "ollama/qwen3.5:4b", "ollama/glm-ocr"
    firm.propose_agent_profile(firm.member("sophie"), "documents-agent",
                               {"vision_model": "", "reading_model": ""})  # as 1.8 had it
    # a hub on 1.8 (the later upgrades, which move the agents off the premises and more, aside: their own tests have
    # them)
    firm.db.set_setting("pack_upgrades_done", [u for u in firm.pack.upgrades
                                               if u not in ("1.9-documents-agent-sees", "1.10-documents-agent-reads")])
    assert firm.run_pack_upgrades() == [{"upgrade": "1.9-documents-agent-sees", "profiles_proposed": 1},
                                        {"upgrade": "1.10-documents-agent-reads", "profiles_proposed": 1,
                                         "rates_made": 0}]
    waiting = firm.agent_profile_proposal("documents-agent")
    assert (waiting["profile"]["vision_model"], waiting["profile"]["reading_model"], waiting["author"]) == \
        (want, reads, "hub")
    profile = firm.member("documents-agent")["profile"]
    assert "vision_model" not in profile and "reading_model" not in profile
    assert firm.run_pack_upgrades() == []
    firm.approve_agent_profile(firm.member("anne"), "documents-agent", waiting["version"])
    profile = firm.member("documents-agent")["profile"]
    assert (profile["vision_model"], profile["reading_model"]) == (want, reads)


def test_an_upgrade_to_1_10_proposes_the_reading_model_and_enters_the_cpp2_rates_a_t4_is_checked_with(monkeypatch):
    """A 1.9 hub's documents agent is shown a photo by its model for pictures, and the firm has no CPP2 rates. 1.10
    proposes the reading model the pack names, in the hub's name, and enters the CPP2 rates the pack knows, for the
    years the firm has none: until a policy owner approves the model, a photo is still shown to the model that sees
    it. A CPP2 rate the firm entered itself is left as it is."""
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    hub = snapshot_hub("accounting_office_without_rates", PACK, lambda h: h.install(PACK))
    mod = hub.pack.module
    kinds = {r["kind"] for r in mod.SEED_RATES}
    assert "cpp2" in kinds
    mod.seed_rates(hub, IMPORTER, kinds=kinds - {"cpp2"})  # the rates a 1.9 firm has
    own = {**next(r for r in mod.SEED_RATES if r["kind"] == "cpp2" and r["year"] == 2024), "max_earnings": 73200}
    hub.create_record(IMPORTER, "TaxRate", own)  # the firm entered 2024's itself
    hub.propose_agent_profile(hub.member("sophie"), "documents-agent", {"reading_model": ""})  # as 1.9 had it
    hub.db.set_setting("pack_upgrades_done", [u for u in hub.pack.upgrades if u != "1.10-documents-agent-reads"])
    assert hub.run_pack_upgrades() == [{"upgrade": "1.10-documents-agent-reads", "profiles_proposed": 1,
                                        "rates_made": 1}]
    cpp2 = sorted((r["year"], r["max_earnings"]) for r in hub.records.search("TaxRate", limit=None)
                  if r["kind"] == "cpp2")
    assert cpp2 == [(2024, 73200), (2025, 81200)]
    assert mod.t4_rates(hub, 2025) and mod.t4_rates(hub, 2024)
    assert "reading_model" not in hub.member("documents-agent")["profile"]
    waiting = hub.agent_profile_proposal("documents-agent")
    assert (waiting["profile"]["reading_model"], waiting["author"]) == ("ollama/glm-ocr", "hub")
    assert hub.run_pack_upgrades() == []


def test_an_upgrade_to_1_12_proposes_the_agents_models_off_the_premises_and_nothing_is_sent_till_approved(
        firm, monkeypatch):
    """A 1.11 hub's agents work with models on the premises. 1.12 proposes, in the hub's name, Opus for the tax and
    bookkeeping agents, which the pack's [[models.hosted]] lists for them; a proposal waiting keeps what else it
    changes. The documents agent keeps its models here: a document is read on the premises, and the pack lists no
    model off them for it. Until a policy owner approves each, the agent keeps its model. A pack that lists none for
    an agent proposes nothing for it."""
    import dataclasses
    opus = "anthropic/claude-opus-5-5"
    firm.propose_agent_profile(firm.member("priya"), "tax-agent", {"max_risk": "medium"})
    firm.db.set_setting("pack_upgrades_done", [u for u in firm.pack.upgrades if u != "1.12-agents-work-with-claude"])
    assert firm.run_pack_upgrades() == [{"upgrade": "1.12-agents-work-with-claude", "profiles_proposed": 2}]
    tax = firm.agent_profile_proposal("tax-agent")
    assert (tax["profile"]["model"], tax["profile"]["max_risk"], tax["author"]) == (opus, "medium", "hub")
    assert firm.agent_profile_proposal("bookkeeping-agent")["profile"]["model"] == opus
    assert firm.agent_profile_proposal("documents-agent") is None
    assert firm.hosted_models("documents-agent") == {}
    for m in ("documents-agent", "tax-agent", "bookkeeping-agent"):
        assert not firm.member(m)["profile"].get("model", "").startswith("anthropic/"), "proposed, not in force"
    assert firm.member("documents-agent")["profile"]["reading_model"] == "ollama/glm-ocr"
    assert firm.run_pack_upgrades() == []
    firm.approve_agent_profile(firm.member("anne"), "tax-agent", tax["version"])
    assert firm.member("tax-agent")["profile"]["model"] == opus
    assert firm.pack.module.upgrade_agents_work_with_claude(firm, firm.member("anne")) == {"profiles_proposed": 0}
    monkeypatch.setattr(firm, "pack", dataclasses.replace(firm.pack, models={}))
    assert firm.pack.module.upgrade_agents_work_with_claude(firm, firm.member("anne")) == \
        {"profiles_proposed": 0, "not_listed": ["tax-agent", "bookkeeping-agent"]}


def test_the_firm_s_pages_say_its_data_is_kept_in_canada_and_who_works_on_some_of_it_outside(firm):
    """The firm keeps its data in Canada (``data_residency``); its pack lists a model off the premises, so its
    pages say who works on some of its values, and where (never a file), instead of saying it stays in Canada."""
    from nova.web.server import App
    anne = firm.member("anne")
    app = App(firm, dev=False)
    req = {"me": anne, "query": {}, "path": "/settings/practice"}
    page = str(app.page_practice(req))
    assert "Data stays in" not in page and "Data is kept in" in page
    assert "Worked on off the premises by" in page and "Anthropic, outside Canada: " in page
    agents = [firm.member(a)["name"] for a in firm.pack.models["hosted"][0]["agents"]]
    assert agents and all(a in page for a in agents)  # it says whose words go there, by name
    assert "A record&#x27;s values go there, never a file, which is read here." in page or \
        "A record's values go there, never a file, which is read here." in page
    assert "data is kept in Canada; some values are worked on by Anthropic, outside Canada" in app._sidebar(req, anne)


# ---------------------------------------------------------- the client sends slips on the portal (accounting 1.11)
def _upload_pack(firm):
    import copy
    import dataclasses
    return dataclasses.replace(firm.pack, portal=copy.deepcopy(firm.pack.portal))


def _slips_of(firm, cref):
    return {s["id"]: s for s in firm.records.search("TaxSlip", subject=cref, limit=None)}


def _docs_of(firm, cref):
    """The documents the client sent (accounting 1.13: each file sent on the portal is one, sorted into its slips)."""
    return {d["id"]: d for d in firm.records.search("ReceivedDocument", subject=cref, limit=None)}


def test_the_firm_s_portal_takes_documents_as_pdfs_and_photos(firm):
    from nova.portal import UPLOAD_FILE, Portal, check_config
    assert check_config(firm.pack) == []
    got = Portal(firm).public()["uploads"]
    assert [(u["id"], u["accept"], u["max_files"], u["max_bytes"]) for u in got] == [
        ("slips", ["pdf", "picture", "csv", "ofx"], 20, UPLOAD_FILE)]
    assert "T4s, T5s" in got[0]["description"] and "statements" in got[0]["description"]


@pytest.mark.parametrize("change,says", [
    (lambda u: u.update(type="NoSuchType"), "uploads.slips.type: there is no record type"),
    (lambda u: u.update(type="TaxRate"), "is not about a"),
    (lambda u: u.update(file="text"), "uploads.slips.file"),
    (lambda u: u.update(values={"status": "lost"}), "'lost' is not one of"),
    (lambda u: u.update(values={"client": "Individual/x"}), "the portal's to set"),
    (lambda u: u.update(values={"shoe_size": 9}), "no field 'shoe_size'"),
    (lambda u: u.update(today=["year"]), "no date field 'year'"),
    (lambda u: u.update(accept=["exe"]), "uploads.slips.accept"),
    (lambda u: u.update(accept=[]), "uploads.slips.accept"),
    (lambda u: u.update(max_files=0), "uploads.slips.max_files"),
    (lambda u: u.update(per_day=True), "uploads.slips.per_day"),
    (lambda u: u.update(colour="teal"), "uploads.slips.colour: not a setting"),
    (lambda u: u.update(label=" "), "uploads.slips.label"),
    (lambda u: u.update(notice=" "), "uploads.slips.notice"),
    (lambda u: u.update(notice="x" * 1201), "uploads.slips.notice"),
])
def test_a_bad_upload_is_refused_with_a_clear_problem(firm, change, says):
    from nova.portal import check_config
    pack = _upload_pack(firm)
    change(pack.portal["uploads"]["slips"])
    problems = check_config(pack)
    assert any(says in p for p in problems), problems


def test_an_upload_the_portal_s_member_may_not_write_or_whose_type_reads_nothing_is_refused(firm, monkeypatch):
    """What a person sends is written as the portal's member, and its type's own workflow takes it in: a type the
    member may not write, or one whose record sent would start no workflow, is refused before anyone sends a file."""
    import dataclasses
    from nova.portal import Portal, check_config
    pack = _upload_pack(firm)
    grants = {r: dict(g) for r, g in pack.grants.items()}
    grants["client-portal"]["write"] = [c for c in grants["client-portal"]["write"] if c != "client-documents"]
    assert any("may not write client-documents" in p for p in check_config(dataclasses.replace(pack, grants=grants)))
    pack.portal["uploads"]["slips"]["values"] = {"status": "sorted", "source": "portal"}
    assert check_config(pack) == []  # the pack is well formed; this hub's ReceivedDocument would not take it in
    monkeypatch.setattr(firm, "pack", pack)
    with pytest.raises(ValueError, match="starts no workflow"):
        Portal(firm)


def test_each_file_a_client_sends_is_a_document_of_theirs_sorted_into_the_slips_in_it(firm):
    """The client sends their T4 as a PDF and a photo at once: each is a document received about them, made by the
    portal's member, received from the portal today, its file as the hub read it from its bytes (not its name), and
    document-intake sorts each. The PDF's words say it is a T4, and the photo is one page: each is a slip of theirs,
    of the same file, which slip-intake takes in; the documents agent reads the PDF's."""
    from nova.portal import Portal
    mod = firm.pack.module
    cref = _signed_up(firm)
    before, slips = set(_docs_of(firm, cref)), set(_slips_of(firm, cref))
    got = Portal(firm).upload(cref, "slips", [("t4-2025.pdf", mod.slip_pdf(T4)), ("", mod.blurred_photo()),
                                              ("empty.pdf", b"")], noticed=True)
    assert got == {"upload": "slips", "count": 2, "names": ["t4-2025.pdf", "file-2.png"]}
    new = [d for i, d in _docs_of(firm, cref).items() if i not in before]
    assert sorted((d["file"]["name"], d["file"]["contentType"]) for d in new) == [
        ("file-2.png", "image/png"), ("t4-2025.pdf", "application/pdf")]
    for d in new:
        assert (d["source"], d["received_on"]) == ("portal", _today(firm))
        assert _run_on(firm, f"ReceivedDocument/{d['id']}", "document-intake") is not None
        assert firm.db.events.find_one({"action": "record.created", "subject": f"ReceivedDocument/{d['id']}"})[
            "actor"] == "client-portal"
    pdf = next(d for d in new if d["file"]["contentType"] == "application/pdf")
    assert "Employer: Harbour Logistics Ltd." in pdf["text"]
    run_all_local(firm, log=quiet)
    made = {i: s for i, s in _slips_of(firm, cref).items() if i not in slips}
    for d in new:
        d = firm.records.read("ReceivedDocument", d["id"])
        (sref,) = d["slips"]
        slip = made[sref.split("/")[1]]
        assert (d["status"], d["pages"], slip["file"], mod._ref(slip["document"]), slip["source"]) == \
            ("sorted", 1, d["file"], f"ReceivedDocument/{d['id']}", "portal")
        assert _run_on(firm, sref, "slip-intake") is not None
    (sref,) = firm.records.read("ReceivedDocument", pdf["id"])["slips"]
    assert firm.records.read(*sref.split("/"))["status"] == "extracted"


def test_a_file_that_is_not_a_document_is_refused_by_its_bytes_and_then_nothing_is_kept(firm):
    """A file is what its own first bytes say, never its name: one that is not a PDF or a photo, or is too large,
    is refused by name, and then nothing sent with it is kept; nothing at all, or too many, is refused too."""
    from nova.portal import UPLOAD_FILE, Portal
    mod = firm.pack.module
    cref = _signed_up(firm)
    p = Portal(firm)
    before = set(_docs_of(firm, cref))
    files = firm.db.file_ids()
    with pytest.raises(Invalid) as got:
        p.upload(cref, "slips", [("t4.pdf", mod.slip_pdf(T4)), ("t5.pdf", b"MZ\x90\x00 a program, named a PDF"),
                                 ("big.png", b"\x89PNG\r\n\x1a\n" + b"\0" * UPLOAD_FILE)], noticed=True)
    assert got.value.problems == ["t5.pdf: not a PDF, a photo (JPEG, PNG or WebP), a CSV file or an OFX or QFX file.",
                                  "big.png: larger than 10 MB. Send a smaller copy."]
    assert set(_docs_of(firm, cref)) == before, "one file refused: none is kept"
    assert firm.db.file_ids() == files, "nor any file's bytes"
    with pytest.raises(Invalid, match="Choose a file"):
        p.upload(cref, "slips", [("nothing.pdf", b"")])
    with pytest.raises(Invalid, match="at most 20 files"):
        p.upload(cref, "slips", [(f"t4-{i}.pdf", mod.slip_pdf(T4)) for i in range(21)], noticed=True)
    assert set(_docs_of(firm, cref)) == before


def test_a_client_reads_what_is_done_with_what_they_send_once_and_again_once_it_is_reworded(firm, monkeypatch):
    """Accounting 1.12: the figures read here from what a client sends are worked on by Anthropic's Claude,
    outside Canada (the documents are not sent), and the portal says so before they first send a slip. Until they
    tick that they read it, nothing is kept; their tick is on the track, for that wording, and they are not asked
    again; once the firm rewords it (a reviewed upgrade of its pack), they are."""
    from nova.portal import Portal
    mod = firm.pack.module
    cref = _signed_up(firm)
    p = Portal(firm)
    notice = firm.pack.portal["uploads"]["slips"]["notice"]
    assert "Anthropic's Claude, an AI service outside Canada" in notice and "partner signs it" in notice
    assert "the documents themselves are not sent" in notice
    assert "the documents you send are read here" in firm.pack.portal["privacy"]
    assert "worked on for us by Anthropic's Claude, outside Canada" in firm.pack.portal["privacy"]
    assert p.notices_due(cref) == {"slips": notice}
    before = set(_docs_of(firm, cref))
    with pytest.raises(Invalid, match="tick that you have"):
        p.upload(cref, "slips", [("t4.pdf", mod.slip_pdf(T4))])
    assert set(_docs_of(firm, cref)) == before and p.notices_due(cref) == {"slips": notice}
    p.upload(cref, "slips", [("t4.pdf", mod.slip_pdf(T4))], noticed=True)
    read = firm.db.events.find({"action": "portal.notice_read", "subject": cref})
    assert [(e["actor"], e["data"]["upload"], e["data"]["notice"]) for e in read] == [
        ("client-portal", "slips", Portal._notice_digest(notice))]
    assert p.notices_due(cref) == {}
    p.upload(cref, "slips", [("t5.pdf", mod.slip_pdf(T4))])  # read once: not asked again
    assert len(set(_docs_of(firm, cref)) - before) == 2
    other = firm.create_record(firm.member("sophie"), "Individual", {
        "name": "Ada Lane", "email": "ada@example.ca", "birth_date": "1990-02-03", "services": ["t1"],
        "partner_in_charge": "anne"})
    assert p.notices_due(f"Individual/{other['id']}") == {"slips": notice}, "each client reads it themselves"
    pack = _upload_pack(firm)
    pack.portal["uploads"]["slips"]["notice"] = notice.replace("A person at the firm", "A professional at the firm")
    monkeypatch.setattr(firm, "pack", pack)
    assert Portal(firm).notices_due(cref) == {"slips": pack.portal["uploads"]["slips"]["notice"]}
    pack.portal["uploads"]["slips"]["notice"] = "  ".join(notice.split(" "))  # spaced out, the same words
    assert Portal(firm).notices_due(cref) == {}


def _client_session(firm, cref, client="10.7.0.1"):
    from nova.portal import Portal
    p = Portal(firm, dev=True)
    rec = firm.records.read(*cref.split("/"))
    got = p.begin_sign_in(rec["client_number"], {"birth_date": rec["birth_date"]}, client=client)
    sid = p.finish_sign_in(got["challenge"], got["dev_code"], client=client)
    return sid, p.session(sid)["form"]


def _firm_api(firm, op, data):
    from nova.web.server import App
    tok = firm.issue_token(firm.member("sophie"), "client-portal", "portal process", scope="portal")
    status, _, body = App(firm, dev=True).handle("POST", f"/api/portal/{op}", {"authorization": f"Bearer {tok}"},
                                                 json.dumps(data).encode())
    return status, json.loads(body)


def test_a_client_sends_so_many_files_a_day_and_the_same_form_twice_is_one_answer(firm, monkeypatch):
    """Through the portal's API: a form sent twice (a second tap, a reload) keeps its files once and gets the same
    answer; past the upload's files a day the portal says so and keeps nothing; a file that did not arrive whole,
    or a stranger's, is refused."""
    import base64
    mod = firm.pack.module
    pack = _upload_pack(firm)
    pack.portal["uploads"]["slips"]["per_day"] = 2
    monkeypatch.setattr(firm, "pack", pack)
    cref = _signed_up(firm)
    sid, form = _client_session(firm, cref)
    pdf = base64.b64encode(mod.slip_pdf(T4)).decode()
    before = set(_docs_of(firm, cref))

    def send(submit, files=None, **extra):
        return _firm_api(firm, "upload", {"session": sid, "form": form, "upload": "slips", "submit": submit,
                                          "files": files or [{"name": "t4.pdf", "data": pdf}], "noticed": True,
                                          **extra})
    first = send("a" * 20)
    assert first[0] == 200 and send("a" * 20) == first
    assert len(set(_docs_of(firm, cref)) - before) == 1
    status, got = _firm_api(firm, "done", {"session": sid, "id": first[1]["done"]})
    assert status == 200 and got["what"] == "upload" and got["result"]["names"] == ["t4.pdf"]
    assert send("b" * 20)[0] == 200
    status, got = send("c" * 20)
    assert status == 422 and "as many files today" in got["says"]
    assert len(set(_docs_of(firm, cref)) - before) == 2
    status, got = send("d" * 20, files=[{"name": "t4.pdf", "data": "not base64!"}])
    assert status == 422 and "did not arrive whole" in got["says"]
    assert send("e" * 20, session="forged")[0] == 401
    assert send("f" * 20, form="forged")[0] == 422
    assert _firm_api(firm, "upload", {"session": sid, "form": form, "upload": "tax-returns", "submit": "g" * 20,
                                      "files": [{"name": "t4.pdf", "data": pdf}]})[0] == 404


def _firm_portal(firm):
    from nova.web.portal_app import LocalClient, PortalApp
    from nova.web.server import App
    tok = firm.issue_token(firm.member("sophie"), "client-portal", "portal process", scope="portal")
    return PortalApp(LocalClient(App(firm, dev=True), tok), dev=True)


def _multipart(fields, files):
    bound = "phtestboundary7f3a"
    out = b"".join(f'--{bound}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                   for k, v in fields.items())
    out += b"".join(f'--{bound}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\n'
                    f"Content-Type: {ctype}\r\n\r\n".encode() + data + b"\r\n" for name, ctype, data in files)
    return {"content-type": f"multipart/form-data; boundary={bound}"}, out + f"--{bound}--\r\n".encode()


def _browser_signs_in(firm, b, cref):
    import urllib.parse
    rec = firm.records.read(*cref.split("/"))
    y, m, d = rec["birth_date"].split("-")
    status, h, _ = b.go("POST", "/sign-in", {"c_birth_date_year": y, "c_birth_date_month": m, "c_birth_date_day": str(int(d)),
                                             "identifier": rec["client_number"]})
    assert status == 303, h
    code = urllib.parse.parse_qs(urllib.parse.urlsplit(h["Location"]).query)["dev"][0]
    status, h, _ = b.go("POST", "/code", {"code": code})
    assert status == 303 and h["Location"] == "/me"


def test_the_pages_walk_a_client_from_sign_in_to_their_slips_sent(firm):
    """No script anywhere: the client signs in, opens what they may send, picks two files in one input and sends
    them; a file the portal does not take is said by name and they choose again; the answer is the same page
    however often the form is sent or the page reloaded."""
    import re
    from test_portal import Browser
    mod = firm.pack.module
    cref = _signed_up(firm)
    app = _firm_portal(firm)
    b = Browser(app)
    status, _, page = b.go("GET", "/")
    assert "Send us documents" in page and "Sign in to send us your documents" in page and "<script" not in page
    _browser_signs_in(firm, b, cref)
    page = b.go("GET", "/me")[2]
    assert '<a href="/send/slips">Send us your documents</a>' in page
    assert b.go("GET", "/send/nothing-here")[0] == 404
    status, _, page = b.go("GET", "/send/slips")
    assert status == 200 and 'enctype="multipart/form-data"' in page and 'name="files"' in page
    assert " multiple " in page
    assert 'accept="application/pdf,image/jpeg,image/png,image/webp,text/csv,.csv,application/x-ofx,.ofx,.qfx"' in page
    assert "Up to 20 files at a time, each at most 10 MB" in page
    # before they first send one, what is done with it: its figures worked on off the premises, by whom; a tick
    assert 'role="note"' in page and "Anthropic&#x27;s Claude, an AI service outside Canada" in page
    assert 'type="checkbox" name="noticed" value="yes" required' in page
    form = re.search(r'name="_form" value="([^"]+)"', page).group(1)
    submit = re.search(r'name="_submit" value="([^"]+)"', page).group(1)
    before = set(_docs_of(firm, cref))
    hd, body = _multipart({"_form": form, "_submit": submit}, [("t4.pdf", "application/pdf", mod.slip_pdf(T4))])
    status, _, page = b.go("POST", "/send/slips", headers=hd, raw=body)
    assert status == 422 and "Read what happens to what you send, and tick that you have." in page
    assert set(_docs_of(firm, cref)) == before
    hd, body = _multipart({"_form": form, "_submit": submit, "noticed": "yes"},
                          [("t4.pdf", "application/pdf", mod.slip_pdf(T4)),
                           ("notes.txt", "application/pdf", b"just some words")])
    status, _, page = b.go("POST", "/send/slips", headers=hd, raw=body)
    assert status == 422 and "notes.txt: not a PDF, a photo" in page and "Nothing was sent" in page
    assert set(_docs_of(firm, cref)) == before
    hd, body = _multipart({"_form": form, "_submit": submit, "noticed": "yes"},
                          [("t4.pdf", "application/pdf", mod.slip_pdf(T4)),
                           ("receipt.jpg", "image/jpeg", mod.blurred_photo())])
    status, h, _ = b.go("POST", "/send/slips", headers=hd, raw=body)
    assert status == 303 and h["Location"].startswith("/done/")
    again = b.go("POST", "/send/slips", headers=hd, raw=body)
    assert again[0] == 303 and again[1]["Location"] == h["Location"], "the same form twice: the same answer"
    new = [s for i, s in _docs_of(firm, cref).items() if i not in before]
    assert sorted(s["file"]["contentType"] for s in new) == ["application/pdf", "image/png"], \
        "a photo is what its bytes are, whatever the browser called it"
    status, _, page = b.go("GET", h["Location"])
    assert status == 200 and "<title>Sent" in page and "the practice has what you sent" in page
    assert "<li>t4.pdf</li>" in page and "<li>receipt.jpg</li>" in page and 'href="/send/slips"' in page
    assert b.go("GET", h["Location"])[2] == page
    assert 'name="noticed"' not in b.go("GET", "/send/slips")[2], "read once: not asked again"
    hd, body = _multipart({"_form": form, "_submit": "z" * 20}, [])
    status, _, page = b.go("POST", "/send/slips", headers=hd, raw=body)
    assert status == 422 and "Choose a file to send." in page
    assert b.go("POST", "/sign-out", {"_form": form})[0] == 303
    assert b.go("GET", "/send/slips")[1]["Location"] == "/sign-in"
    assert b.go("POST", "/send/slips", headers=hd, raw=body)[1]["Location"] == "/sign-in"


def test_only_files_a_signed_in_client_sends_from_the_portal_may_be_a_large_body(firm):
    """The portal refuses a large body before it is read unless it is files a signed-in person sends, from its own
    pages, to /send/: a stranger, another site, or any other page gets a form's size."""
    import socket
    import threading
    from http.server import ThreadingHTTPServer
    from test_portal import Browser
    from nova.web.portal_app import MAX_FORM, UPLOAD_BODY
    from nova.web.server import MAX_BODY, make_handler
    cref = _signed_up(firm)
    app = _firm_portal(firm)
    b = Browser(app)
    _browser_signs_in(firm, b, cref)
    cookie = "; ".join(f"{k}={v}" for k, v in b.jar.items())
    mine = {"host": "127.0.0.1:8210", "cookie": cookie}
    assert UPLOAD_BODY * 4 // 3 + MAX_FORM <= MAX_BODY, "files in base64 fit what the hub takes"
    assert app.body_limit("POST", "/send/slips", mine) == UPLOAD_BODY
    assert app.body_limit("POST", "/send/slips?x=1", {**mine, "origin": "http://127.0.0.1:8210"}) == UPLOAD_BODY
    assert app.body_limit("POST", "/send/slips", {**mine, "origin": "https://elsewhere.example"}) == MAX_FORM
    assert app.body_limit("POST", "/send/slips", {"host": "127.0.0.1:8210"}) == MAX_FORM
    assert app.body_limit("POST", "/send/slips", {**mine, "cookie": "php_session=forged"}) == MAX_FORM
    assert app.body_limit("POST", "/book/approve-return", mine) == MAX_FORM
    assert app.body_limit("GET", "/send/slips", mine) == MAX_FORM
    assert app.handle("POST", "/sign-in", mine, b"x" * (MAX_FORM + 1))[0] == 413
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app, max_body=app.body_limit, timeout=5))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        port = httpd.server_address[1]
        with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
            s.sendall(b"POST /send/slips HTTP/1.1\r\nHost: 127.0.0.1:8210\r\nContent-Length: 999999\r\n\r\n")
            assert b" 413 " in s.recv(200), "a stranger's large body is never read"
        junk = b"x" * (MAX_FORM * 2)
        with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
            s.sendall(f"POST /send/slips HTTP/1.1\r\nHost: 127.0.0.1:8210\r\nCookie: {cookie}\r\n"
                      f"Content-Type: multipart/form-data; boundary=zz\r\nContent-Length: {len(junk)}\r\n"
                      f"Connection: close\r\n\r\n".encode() + junk)
            assert b" 422 " in s.recv(200), "the signed-in client's body is read, and the page says what is wrong"
    finally:
        httpd.shutdown()
