"""The medical-device pack: a small device maker's quality system (ISO 13485, 21 CFR 820 as the QMSR keeps it, 803,
and Canada's Medical Devices Regulations), on the dms, qms, inventory and plm modules.

What the company relies on is stated here. A complaint is read by an agent, but whether it is reportable is a person's
decision, signed; each report decided on is opened with its regulator's deadline counted from the day the complaint
was received, drafted by the agent, reviewed and filed by people, and one filed late says why. A lot is released by
quality, never by an agent, and only with every acceptance test passed; a released lot's record is final. A design
phase is reviewed by someone not directly responsible for it; its inputs are requirements, each approved by someone
other than its author, and its verification waits for each to be verified by someone other than who ran it. A risk
file's residual risk is accepted by management, not by whoever wrote it, and a design goes to production only once it
is."""

from contextlib import contextmanager
from datetime import date, datetime, timedelta

import pytest

from conftest import quiet, snapshot_hub
from practicehub.agents.runner import run_all_local
from practicehub.hub import Denied, Invalid
from practicehub.models import ModelError, ModelGateway

PACK = "medical-device"
DECIDED = "Reportability decided"
FILED = "Filed with the regulator"


@pytest.fixture
def company(monkeypatch):
    """Fundy Medical Instruments, as its demo leaves it: a released spirometer, a device in design, two lots built,
    and two complaints (one decided reportable, its reports drafted; one waiting for the decision)."""
    monkeypatch.setenv("PRACTICEHUB_SECRET", "test-secret")
    return snapshot_hub("medical_device", PACK, lambda h: h.install(PACK, demo=True))


@contextmanager
def _refused(text, kind=Invalid):
    """Refused, with ``text`` in what is said."""
    with pytest.raises(kind) as exc:
        yield
    said = " ".join(getattr(exc.value, "problems", None) or []) + " " + str(exc.value)
    assert text in said, said


def _agents(hub):
    run_all_local(hub, ModelGateway(hub, scripted=True), log=quiet)


def _today(hub) -> date:
    return hub.engine.now().date()


def _ref(rtype, rec) -> str:
    return f"{rtype}/{rec['id']}"


def _one(hub, rtype, **match):
    rows = [r for r in hub.records.search(rtype) if all(r.get(k) == v for k, v in match.items())]
    assert len(rows) == 1, (rtype, match, len(rows))
    return _ref(rtype, rows[0])


def _item(hub, ref, step):
    """The open item at ``step`` on the record's running work."""
    for run in hub.db.runs.find({"record": ref, "status": "running"}):
        row = hub.db.items.find_one({"run_id": run["id"], "step_id": step, "status": {"$in": ["open", "claimed"]},
                                     "kind": {"$ne": "notice"}})
        if row:
            return row
    raise AssertionError(f"no open {step} on {ref}")


def _complaint(hub, received: date, **over):
    """A complaint about the released spirometer: its mouthpiece broke and a patient was hurt."""
    data = {"summary": "Mouthpiece broke during a test; patient's gum cut", "device": _one(hub, "Device",
                                                                                         model_number="SL-100"),
            "received": received.isoformat(), "source": "clinician", "patient_involved": True,
            "description": "The mouthpiece broke as the patient blew out. Their gum was cut and needed stitches."}
    return _ref("Complaint", hub.create_record(hub.member("ines"), "Complaint", {**data, **over}))


def _decided(hub, ref, us="fda-30", ca="hc-10"):
    hub.move_record(hub.member("omar"), ref, "investigation", {
        "us_report": us, "ca_report": ca,
        "reportability_reason": "A malfunction that contributed to an injury needing medical intervention."},
        signature=DECIDED, assign={"md-complaint/investigate": "ines"})


# ------------------------------------------------------------------------------------------------- the company
def test_the_company_runs_on_the_modules_it_builds_on_with_its_own_demo_and_its_track_verifies(company):
    hub = company
    assert {"dms", "qms", "inventory", "plm"} <= set(hub.pack.requires) <= set(hub.installed_modules())
    titles = [d["title"] for d in hub.records.search("Document")]
    assert "SpiroLite SL-100: device specification" in titles
    assert "Handling a critical lab result" not in titles  # the dms demo, a clinic's, is not run beside it
    assert hub.pack_problem is None and hub.track.verify()["ok"]


def test_the_demo_s_device_talks_over_a_wireless_link_and_no_record_names_a_trademark(company):
    """The Mini's design inputs (DI-301), its specification (SPEC-301) and its requirement say "wireless link": the
    demo's text names no standard by its trademark, so a page showing any of them can be filmed or shared."""
    hub = company
    june = hub.member("june")
    for number in ("DI-301", "SPEC-301"):
        body = hub.read_record(june, _one(hub, "Document", number=number))["body"]
        assert "wireless link to the clinic's tablet." in body.lower(), body
    link = hub.read_record(june, _one(hub, "Requirement", title="Sends each test to the clinic's tablet"))
    assert "over the wireless link within 10 s" in link["statement"]
    assert not [r["_id"] for r in hub.db.records.find() if "bluetooth" in str(r.get("data")).lower()]


def test_each_role_reads_only_the_records_it_is_granted(company):
    hub = company
    cut = _one(hub, "Complaint", summary="Mouthpiece cracked during a test; patient's lip cut")
    with pytest.raises(Denied):  # production builds devices; complaints name patients
        hub.read_record(hub.member("ken"), cut)
    assert hub.read_record(hub.member("ines"), cut)["status"] == "investigation"
    with pytest.raises(Denied):  # the complaint agent reads complaints; it writes nothing but its answers
        hub.create_record(hub.member("complaint-agent"), "Complaint", {
            "summary": "x", "device": _one(hub, "Device", model_number="SL-100"), "received": "2026-11-01",
            "description": "x"})


def test_a_device_s_facts_are_named_as_its_type_writes_them_and_the_sidebar_lists_the_records_worked_each_day(
        company):
    """A device's banner names its facts by their labels (UDI device identifier, FDA class), not as a key raised
    (Udi device identifier); the sidebar's Practice section lists complaints, design projects, production records
    and adverse event reports before the modules' records."""
    from practicehub.web.server import App
    hub = company
    app, omar = App(hub, dev=False), hub.member("omar")
    banner = app.subject_banner(omar, _one(hub, "Device", model_number="SL-100"))
    for label in ("Model number", "UDI device identifier", "FDA class", "Health Canada class"):
        assert f"<dt>{label}</dt>" in banner, banner
    assert "Udi device identifier" not in banner and "Fda class" not in banner
    assert app.shortcuts(omar)[:4] == ["Complaint", "DesignProject", "DeviceHistoryRecord", "AdverseEventReport"]


# ------------------------------------------------------------------------------------------------- complaints
def test_a_complaint_is_read_by_the_agent_and_its_reportability_is_a_persons_signed_decision(company):
    hub = company
    received = _today(hub) - timedelta(days=3)
    ref = _complaint(hub, received)
    _agents(hub)
    c = hub.read_record(hub.member("omar"), ref)
    assert c["status"] == "reportability"
    assert (c["injury"], c["malfunction"], c["may_be_reportable"]) == ("serious", True, True)
    assert c["triage_note"].endswith("It may be reportable: a person decides.")
    decide = _item(hub, ref, "decide")
    assert not hub.engine.eligibility(hub.member("complaint-agent"), decide)[0]
    values = {"us_report": "fda-30", "ca_report": "hc-10", "reportability_reason": "Serious injury."}
    with pytest.raises((Invalid, Denied)):  # decided only with a signature
        hub.move_record(hub.member("omar"), ref, "investigation", values)
    with pytest.raises((Invalid, Denied)):  # and only by regulatory affairs
        hub.move_record(hub.member("ines"), ref, "investigation", values, signature=DECIDED)
    _decided(hub, ref)
    c = hub.read_record(hub.member("omar"), ref)
    assert c["status"] == "investigation" and c["reportability_by"] == "omar"
    assert hub.engine.item(_item(hub, ref, "investigate")["id"])["assignee"] == "ines"  # whom the decider chose
    fda, hc = (hub.read_record(hub.member("omar"), c[k]) for k in ("fda_report", "hc_report"))
    assert sorted(c["reports"]) == sorted([c["fda_report"], c["hc_report"]])
    assert (fda["regulator"], fda["kind"], fda["due"]) == ("fda", "fda-30", (received + timedelta(days=30)).isoformat())
    assert (hc["regulator"], hc["kind"], hc["due"]) == ("health-canada", "hc-10",
                                                        (received + timedelta(days=10)).isoformat())
    assert hub.title(fda) == f"FDA 30-day report, due {fda['due']}"
    # investigated: who and when are stamped (21 CFR 820.35(a)), with what the complainant was told; it then waits
    # for its reports
    hub.engine.complete(hub.member("ines"), _item(hub, ref, "investigate")["id"], {
        "investigation": "The returned mouthpiece's wall was 0.9 mm at the crack: under the 1.2 mm drawn.",
        "root_cause": "Mould wear on cavity 3.", "capa_needed": True,
        "reply": "Called the clinic the next day: told them we are investigating and sent replacements."})
    c = hub.read_record(hub.member("omar"), ref)
    assert (c["status"], c["investigated_by"], c["investigated_on"]) == ("reporting", "ines", _today(hub).isoformat())
    assert c["reply"].startswith("Called the clinic")


def test_a_report_is_drafted_by_the_agent_reviewed_and_filed_by_people_and_one_filed_late_says_why(company):
    hub = company
    omar = hub.member("omar")
    ref = _complaint(hub, _today(hub) - timedelta(days=15))  # Health Canada's ten days are already past
    _agents(hub)
    _decided(hub, ref)
    _agents(hub)  # the agent drafts both reports
    hc = hub.read_record(omar, ref)["hc_report"]
    report = hub.read_record(omar, hc)
    assert report["status"] == "review" and report["narrative"] and report["missing"]
    check = _item(hub, hc, "check-draft")
    assert not hub.engine.eligibility(hub.member("complaint-agent"), check)[0]  # an agent never approves a report
    hub.engine.decide(omar, check["id"], "approve", "Accurate as far as is known.")
    assert hub.read_record(omar, hc)["status"] == "filing"
    filed = {"submitted_on": _today(hub).isoformat(), "regulator_reference": "HC-ACK-0001"}
    with pytest.raises((Invalid, Denied)):  # recorded only with a signature
        hub.move_record(omar, hc, "submitted", filed)
    with _refused("a report filed after its due date says why"):
        hub.move_record(omar, hc, "submitted", filed, signature=FILED)
    with _refused("the date it was filed is not in the future"):
        hub.move_record(omar, hc, "submitted", {**filed, "submitted_on": (_today(hub) + timedelta(days=1)).isoformat(),
                                                "late_because": "x"}, signature=FILED)
    hub.move_record(omar, hc, "submitted", {**filed, "late_because": "The complaint reached us late from the clinic."},
                    signature=FILED)
    report = hub.read_record(omar, hc)
    assert report["status"] == "submitted" and report["submitted_by"] == "omar"
    with pytest.raises(Invalid):  # a filed report is final
        hub.update_record(omar, hc, {"regulator_reference": "HC-ACK-0002"})


def test_a_report_kept_to_its_regulators_deadline(company):
    hub = company
    cut = _one(hub, "Complaint", summary="Mouthpiece cracked during a test; patient's lip cut")
    c = hub.read_record(hub.member("omar"), cut)
    base = {"complaint": cut, "device": c["device"], "aware_on": c["received"]}
    late = (date.fromisoformat(c["received"]) + timedelta(days=11)).isoformat()
    with _refused("a 10-day report is due no more than 10 days after the company became aware"):
        hub.create_record(hub.member("omar"), "AdverseEventReport",
                          {**base, "regulator": "health-canada", "kind": "hc-10", "due": late})
    with _refused("an FDA report is made to the FDA"):
        hub.create_record(hub.member("omar"), "AdverseEventReport",
                          {**base, "regulator": "health-canada", "kind": "fda-30", "due": c["received"]})


def _at_closing(hub) -> str:
    """A complaint decided not reportable and investigated by Ines (a corrective action is needed): at Closing."""
    omar, ines = hub.member("omar"), hub.member("ines")
    ref = _complaint(hub, _today(hub) - timedelta(days=2), summary="Mouthpiece cracked; no one hurt",
                     patient_involved=False, description="The mouthpiece cracked on unpacking. No one was hurt.")
    _agents(hub)
    hub.move_record(omar, ref, "investigation", {
        "us_report": "none", "ca_report": "none",
        "reportability_reason": "Cracked before use, on unpacking: it could not have contributed to an injury, and "
                                "the label's inspection before use would find it again."},
        signature=DECIDED, assign={"md-complaint/investigate": "ines"})
    hub.engine.complete(ines, _item(hub, ref, "investigate")["id"], {
        "investigation": "Wall 0.9 mm at the crack.", "root_cause": "Mould wear on cavity 3.", "capa_needed": True,
        "reply": "Told the clinic and sent a replacement."})
    return ref


def test_a_complaint_closed_with_a_corrective_action_opens_one_raised_from_it(company):
    import html
    import re
    hub = company
    omar, ines = hub.member("omar"), hub.member("ines")
    ref = _at_closing(hub)
    close = _item(hub, ref, "close-review")
    assert not hub.engine.eligibility(ines, close)[0]  # its investigator does not close it
    hub.engine.decide(omar, close["id"], "close-with-capa", "Cavity 3 is not yet being corrected.")
    c = hub.read_record(omar, ref)
    capa = hub.read_record(omar, c["capa"])
    assert c["status"] == "closed" and capa["source"] == ref and capa["kind"] == "corrective"
    assert capa["title"] == "From complaint: Mouthpiece cracked; no one hurt" and "cavity 3" in capa["problem"]
    # its map names the move it made, as History does: not "Close", the first of the two moves into Closed
    page = _page(hub, "omar", f"/records/{ref}/workflow")
    tags = [html.unescape(t) for t in re.findall(r'<g class="lc-tag route">.*?<text class="lc-name"[^>]*>([^<]+)<',
                                                 page)]
    assert tags[-1] == "Close, with a correctiv… ⚙2", tags
    assert tags[-2] == "Investigated ⚙2"  # the type's own move in its edge's words runs that edge's automations


def _page(hub, who, path):
    """A page of the hub as ``who`` sees it."""
    from practicehub.web.server import App
    app, req = App(hub, dev=False), {"me": hub.member(who), "query": {}, "path": path}
    if path.startswith("/workflows/"):
        return app.page_workflow(req, path.split("/")[2])
    if path.endswith("/new"):
        return app.page_record_new(req, path.split("/")[2])
    if path.endswith("/workflow"):
        return app.page_record_workflow(req, *path.split("/")[2:4])
    return {"/settings/practice": app.page_practice, "/modules": app.page_modules, "/settings": app.page_admin}[path](req)


def test_a_complaint_is_made_with_what_was_reported_and_its_reportability_only_by_the_signed_decision(company):
    hub = company
    new = _page(hub, "ines", "/records/Complaint/new")
    assert 'name="summary"' in new and 'name="description"' in new
    for later in ("us_report", "ca_report", "reportability_reason", "report"):  # decided later, or the workflow's
        assert f'name="{later}"' not in new, later
    with _refused("Report to the FDA is given by the move that asks for it (Decide reportability)"):
        _complaint(hub, _today(hub), us_report="none")
    cut = _one(hub, "Complaint", summary="Mouthpiece cracked during a test; patient's lip cut")
    with _refused("Why is given by the move that asks for it (Decide reportability)"):
        hub.update_record(hub.member("omar"), cut, {"reportability_reason": "Not serious after all."})
    rt = hub.record_type("Complaint")
    assert [t["label"] for t in rt.lifecycle["transition"] if t["from"] == ["closing"] and t["to"] == "closed"] \
        == ["Close", "Close, with a corrective action"]  # each edge its own move, in its own words
    table = _page(hub, "omar", f"/records/{cut}/workflow")
    table = table[table.index("Every move, in words"):]
    assert "<td>Close</td>" in table and "<td>Close, with a corrective action</td>" in table


def test_work_is_marked_for_an_agent_only_where_an_agent_here_could_take_it(company):
    """The intake agent reads a complaint: its workflow marks that work for an agent. A CAPA's investigation lets an
    agent do it, but no agent here holds its role with the skill, so nothing of it is marked."""
    import json
    import re
    hub = company
    boot = lambda page: json.loads(re.search(r'<script type="application/json" id="wf-boot">(.*?)</script>', page,
                                             re.S).group(1))
    complaint = _page(hub, "omar", "/workflows/md-complaint")
    assert boot(complaint)["agent_work"] == ["read"]
    assert "an agent may do it" in complaint and "an assistant may do it" not in complaint
    capa = _page(hub, "omar", "/workflows/qms-capa")
    assert boot(capa)["agent_work"] == [] and "an agent may do it" not in capa
    wf = next(r["workflow"] for r in hub.workflows() if r["workflow"].id == "qms-capa")
    assert [s.id for s in wf.steps if s.agents_may and s.kind == "task"]  # its steps let one; none here could


# --------------------------------------------------------------------------------------------- the quality system
def test_an_internal_audit_is_reported_by_its_lead_and_its_nonconformity_opens_a_capa_raised_from_it(company):
    """The demo's audit of complaint handling: led by Paul, in Ines's area; its minor nonconformity opened a CAPA, its
    observation none, and next year's audit is planned. The CAPA names the procedure it affects, SOP-110, revised
    through it and approved again: it waits for someone who did not investigate it to say whether the action worked.
    The management review being prepared counts it."""
    hub = company
    audit = _one(hub, "Audit", title="Complaint handling", status="closed")
    rec = hub.read_record(hub.member("omar"), audit)
    assert (rec["lead_auditor"], rec["auditee"]) == ("paul", "ines")
    (capa,) = [c for c in hub.records.search("CAPA", limit=None) if c.get("source") == audit]
    assert capa["kind"] == "corrective" and capa["status"] == "verification" and capa["owner"] == "ines"
    assert capa["documents"] == [_one(hub, "Document", number="SOP-110")] and "SOP-110" in capa["plan"]
    verify = _item(hub, _ref("CAPA", capa), "verify")
    assert not hub.engine.eligibility(hub.member("ines"), verify)[0]   # she investigated it
    assert hub.engine.eligibility(hub.member("omar"), verify) == (True, "")
    (nxt,) = [a for a in hub.records.search("Audit", limit=None) if a.get("previous") == audit]
    assert nxt["status"] == "planned" and nxt["scope"] == rec["scope"]
    review = _one(hub, "ManagementReview", status="preparing")
    figures = {f["measure"]: f["count"] for f in hub.read_record(hub.member("ruth"), review)["figures"]}
    assert figures["internal audits closed in the period"] == 1
    assert figures["minor nonconformities found by the audits closed in the period"] == 1
    assert figures["corrective actions opened in the period from an internal audit"] == 1
    assert {"internal-auditor"} <= set(hub.member("paul")["roles"]) and "top-management" in hub.member("ruth")["roles"]


def test_the_management_review_counts_the_complaints_received_and_the_reports_filed_in_its_period(company):
    """Complaint handling and reporting to the regulators are inputs to a management review (ISO 13485 5.6.2): the
    pack has qms count them ([[practice.qms.review_figures]]) beside the audits and CAPAs. The complaints received in
    the period, by the state each is in now; the adverse event reports filed in it, by regulator. The cut lip's two
    reports are drafted, not filed: none is counted as filed until a person records the filing."""
    hub = company
    ruth, omar = hub.member("ruth"), hub.member("omar")
    review = _one(hub, "ManagementReview", status="preparing")
    rec = hub.read_record(ruth, review)
    period = (rec["period_from"], rec["period_through"])
    received = [c for c in hub.records.search("Complaint", limit=None) if period[0] <= c["received"] <= period[1]]
    rows = rec["figures"]
    figures = {f["measure"]: f["count"] for f in rows}
    assert figures["complaints received in the period"] == len(received)
    states = {}
    for c in received:
        states[c["status"]] = states.get(c["status"], 0) + 1
    # the cut lip, being investigated, and the high reading, waiting for its decision (both, unless the half-year
    # began in the four days since the cut lip was received)
    assert states == {"investigation": 1, "reportability": 1} or (
        _today(hub) - date.fromisoformat(period[0])).days < 4
    complaint = hub.record_type("Complaint")
    for st, n in states.items():  # each state in its words, as the complaint's page shows it ("Investigation")
        assert figures[f"complaints received in the period, now: {complaint.state_label(st)}"] == n
    assert figures.get("complaints received in the period, now: Investigation") == states.get("investigation")
    assert not [m for m in figures if m.startswith("complaints received in the period, now ")]  # never its code
    assert figures["adverse event reports filed in the period"] == 0
    assert {f["topic"] for f in rows if f["measure"].startswith("complaints")} == {"complaints"}
    assert {f["topic"] for f in rows if f["measure"].startswith("adverse")} == {"regulatory-reporting"}
    assert figures["internal audits closed in the period"] == 1  # qms's own figures are still counted first
    # Health Canada's report is approved and filed today: counted again, it is a report filed in the period
    cut = _one(hub, "Complaint", summary="Mouthpiece cracked during a test; patient's lip cut")
    hc = hub.read_record(omar, cut)["hc_report"]
    hub.engine.decide(omar, _item(hub, hc, "check-draft")["id"], "approve", "Accurate as far as is known.")
    hub.move_record(omar, hc, "submitted", {"submitted_on": _today(hub).isoformat(),
                                            "regulator_reference": "HC-ACK-0007"}, signature=FILED)
    (run,) = hub.db.runs.find({"record": review, "status": "running"})
    hub.pack.actions["qms.review-figures"](hub.engine, run, None, {}, hub.engine.automation_actor(run))
    figures = {f["measure"]: f["count"] for f in hub.read_record(ruth, review)["figures"]}
    assert figures["adverse event reports filed in the period"] == 1
    assert figures["adverse event reports filed in the period, regulator: Health Canada"] == 1
    assert "adverse event reports filed in the period, regulator: FDA" not in figures  # still being drafted


def test_a_procedure_revised_after_the_audit_is_read_by_whoever_it_names_each_signing_for_themselves(company):
    """SOP-110's revision 4, opened by the audit's CAPA, written by Ines and approved by Omar, asked both to read it
    (ISO 13485 6.2): Omar signed it as read, Ines has still to. Production read its procedures when they were
    imported."""
    hub = company
    sop = _one(hub, "Document", number="SOP-110")
    doc = hub.read_record(hub.member("omar"), sop)
    assert (doc["status"], doc["revision"], doc["owner"]) == ("approved", 4, "ines")
    rows = [t for t in hub.records.search("TrainingRecord", limit=None) if t.get("document") == sop]
    got = {t["trainee"]: t for t in rows}
    assert sorted(got) == ["ines", "omar"] and {t["revision"] for t in rows} == {4}
    assert got["omar"]["status"] == "completed" and got["omar"]["completed_by"] == "omar"
    assert got["ines"]["status"] == "assigned" and got["ines"]["due_on"] == (_today(hub) + timedelta(days=30)).isoformat()
    trn = _ref("TrainingRecord", got["ines"])
    with pytest.raises((Denied, Invalid)):  # her reading is her own: nobody signs it for her
        hub.move_record(hub.member("omar"), trn, "completed", signature="I have read and understood this document")
    hub.move_record(hub.member("ines"), trn, "completed", signature="I have read and understood this document")
    assert hub.read_record(hub.member("ines"), trn)["completed_by"] == "ines"
    procedures = {_one(hub, "Document", number=n) for n in ("WI-210", "TP-220")}  # Ken read them already
    assert not [t for t in hub.records.search("TrainingRecord", limit=None) if t["document"] in procedures]


def test_each_demo_document_is_owned_by_a_document_author_and_its_revision_goes_to_them_by_name(company):
    """dms gives a document's revision to its owner when they may write it, else to every document author. Each of
    the demo's documents is owned by a document author, so revising one sends the work to its owner by name, not
    "Waiting for Document author": June owns the SL-100's design and production documents and the Mini's design
    inputs, Ines the quality procedures. Paul, who leads the internal audits, owns none, and revises none of them
    for himself."""
    from practicehub.web.server import App
    hub = company
    docs = {d["number"]: d for d in hub.records.search("Document", limit=None)}
    assert {n: d["owner"] for n, d in docs.items()} == {
        "SPEC-201": "june", "WI-210": "june", "TP-220": "june", "LBL-230": "june", "SOP-110": "ines",
        "DI-301": "june", "SPEC-301": "june", "SOP-120": "ines", "QN-031": "ines"}
    assert all("document-author" in hub.roles_of(d["owner"]) for d in docs.values())
    app, paul = App(hub, dev=False), hub.member("paul")
    for number in ("SPEC-201", "WI-210", "TP-220", "LBL-230", "SOP-110", "DI-301"):
        ref = _ref("Document", docs[number])
        hub.move_record(paul, ref, "draft")   # Revise
        work = _item(hub, ref, "revise")
        assert (work["assignee"], work.get("claimed_by")) == (docs[number]["owner"], None), number
        name = hub.member(docs[number]["owner"])["name"]
        assert app.holder_text(work) == f"{name} (given to them, not yet taken)", number
        assert not hub.engine.eligibility(paul, work)[0], number


def test_the_demo_s_dated_records_bring_document_control_s_morning_work_round(company):
    """What came over from the old system keeps its dates: SOP-120 has been in force a year and a day, its review due
    yesterday; QN-031 came into force 31 days ago for Production to read, and Ken's reading of it was due yesterday.
    Every imported document is due for review a year after it came into force, as dms sets it. The first morning sends
    SOP-120's review to Ines, its owner, and finds Ken's reading overdue: she is told and he is reminded. They are
    made last, so no key the demo gives moves."""
    from datetime import datetime
    from practicehub.expr import shift_date
    hub, ines = company, company.member("ines")
    today = _today(hub)
    yesterday = (today - timedelta(days=1)).isoformat()
    sop_ref, notice_ref = _one(hub, "Document", number="SOP-120"), _one(hub, "Document", number="QN-031")
    sop, notice = hub.read_record(ines, sop_ref), hub.read_record(ines, notice_ref)
    assert (sop["meta"]["key"], notice["meta"]["key"]) == ("DOC-8", "DOC-9")
    assert (sop["status"], sop["revision"], sop["owner"], sop["review_by"]) == ("approved", 2, "ines", yesterday)
    assert sop["effective"] == shift_date(yesterday, "-", 1, "y")   # a year and a day ago
    assert (notice["status"], notice["owner"], notice["trainees"]) == ("approved", "ines", ["production"])
    assert notice["effective"] == (today - timedelta(days=31)).isoformat()
    for number in ("SPEC-201", "WI-210", "TP-220", "LBL-230", "DI-301", "QN-031"):  # imported: a year after in force
        doc = hub.read_record(ines, _one(hub, "Document", number=number))
        assert doc["review_by"] == shift_date(doc["effective"], "+", 1, "y") > today.isoformat(), number
    readings = [t for t in hub.records.search("TrainingRecord", limit=None) if t["trainee"] == "ken"]
    assert [(t["meta"]["key"], t["document"], t["revision"], t["status"], t["due_on"], t["asked_as"])
            for t in readings] == [("TRN-3", notice_ref, 1, "assigned", yesterday, "Production")]
    assert len(hub.records.search("TrainingRecord", limit=None)) == 3

    morning = today + timedelta(days=1)
    hub.engine.tick(datetime(morning.year, morning.month, morning.day, 7, 30))
    reviews = list(hub.db.runs.find({"workflow_id": "dms-periodic-review"}))
    assert [r["record"] for r in reviews] == [sop_ref]   # only the one past its date
    assert hub.engine.item(_item(hub, sop_ref, "review")["id"])["assignee"] == "ines"
    assert hub.read_record(ines, _ref("TrainingRecord", readings[0]))["status"] == "overdue"
    told = [n["title"] for n in hub.db.items.find({"kind": "notice", "assignee": "ines"})]
    assert [t for t in told if t.startswith("Training overdue: Ken Boudreau has not read QN-031")], told
    reminded = [n["title"] for n in hub.db.items.find({"kind": "notice", "assignee": "ken"})]
    assert [t for t in reminded if t.startswith("Overdue: read QN-031 Quality notice: heat, smoke or a burn")], reminded
    assert len(hub.records.search("TrainingRecord", limit=None)) == 3   # the morning's sweep asked nobody else
    assert hub.track.verify()["ok"]


# ----------------------------------------------------------------------------------------------- the agent's rules
def _ctx(**complaint):
    return {"run": {"record": "Complaint/c1"},
            "context": {"record:complaints": [{"resourceType": "Complaint", "id": "c1", **complaint}]}}


def test_triage_reads_harm_as_the_complaint_tells_it_and_decides_nothing(company):
    mod = company.pack.module
    guard, standin = mod.GUARDS["complaint-triage"], mod.STANDINS["complaint-triage"]
    cut = _ctx(summary="Lip cut", description="The mouthpiece cracked; two stitches.")
    assert guard({"injury": "none", "may_be_reportable": False}, cut) == [
        "the complaint says someone was hurt: harm is not none"]
    assert guard({"injury": "serious", "may_be_reportable": False}, cut) == [
        "a serious injury or a death may be reportable: set may_be_reportable to true, and a person decides whether "
        "it is"]
    assert guard({"injury": "serious", "may_be_reportable": True, "reason": "This is reportable."}, cut) == [
        "write \"may be reportable\" or \"may not be reportable\", not \"This is reportable\": whether it is "
        "reportable is a person's decision, made after this step"]
    assert guard({"injury": "minor", "may_be_reportable": True, "reason": "No report is needed."}, cut)
    assert guard({"injury": "serious", "may_be_reportable": True}, cut) == []
    # a malfunction that hurt someone, even a little, could hurt someone worse if it happened again
    assert guard({"injury": "minor", "malfunction": True, "may_be_reportable": False}, cut) == [
        "a malfunction that hurt someone, even slightly, may be reportable: set may_be_reportable to true, and a "
        "person decides whether it is"]
    assert guard({"injury": "minor", "malfunction": True, "may_be_reportable": True}, cut) == []
    # a device that came to pieces malfunctioned, unless the complaint says it did not
    split = _ctx(summary="Mouthpiece split", description="The mouthpiece split in two during the test. No one was hurt.")
    assert guard({"injury": "none", "malfunction": False, "may_be_reportable": True}, split) == [
        "the complaint says the device \"split\": it malfunctioned (it did not perform as intended)"]
    assert standin(split)["answer"]["malfunction"] is True
    whole = _ctx(summary="Mouthpiece hard to fit", description="It fits tightly; nothing cracked or broke.")
    assert guard({"injury": "none", "malfunction": False, "may_be_reportable": False}, whole) == []
    died = _ctx(summary="Patient died", description="The patient died the next day.")
    assert "the complaint says someone died: harm is death" in guard({"injury": "serious",
                                                                    "may_be_reportable": True}, died)
    # harm said not to have happened is not harm; a reading off by some percent is a malfunction
    reads = _ctx(summary="FEV1 reads about 5 % higher than another spirometer",
                 description="No patient was harmed; they are checking it.")
    assert guard({"injury": "none", "may_be_reportable": False}, reads) == []
    answer = standin(reads)["answer"]
    assert (answer["injury"], answer["malfunction"], answer["category"]) == ("none", True, "malfunction")
    answer = standin(cut)["answer"]
    assert (answer["injury"], answer["malfunction"], answer["may_be_reportable"]) == ("serious", True, True)


def test_triage_says_only_whether_it_may_be_reportable_in_any_words(company):
    """The decision is a person's, either way and in whatever words: an agent's triage that says the complaint is
    reportable, is not, must or need not be reported, or that something makes it reportable, is refused with the
    words it used, so its second answer knows what to change. Saying it may (or may not) be reportable, that a person
    decides whether it is, and plain description of who reported what, pass."""
    guard = company.pack.module.GUARDS["complaint-triage"]
    burn = _ctx(summary="SpiroLite handle overheated on its charger; therapist's fingers burned",
                description="Left on its charger overnight. The therapist's fingers blistered; first aid.")
    fine = {"category": "malfunction", "injury": "minor", "malfunction": True, "may_be_reportable": True}
    decided = {
        "This is reportable.": "This is reportable",
        "The overheating caused a minor burn, which makes it reportable.": "makes it reportable",
        "Any harm makes the event reportable.": "Any harm makes the event reportable",
        "It must be reported to the FDA.": "It must be reported",
        "It is not reportable.": "It is not reportable",
        "It does not need reporting.": "It does not need reporting",
        "It doesn't need to be reported.": "It doesn't need to be reported",
        "We should report it.": "We should report",
        "No report is needed.": "No report is needed",
        "This requires reporting.": "This requires reporting",
        "It is a reportable event.": "It is a reportable",
        "The burn does not meet the criteria for reportability.":
            "The burn does not meet the criteria for reportability",
        "It may be minor, but it is reportable.": "it is reportable",
        # a rule said as if it were the decision is quoted with its clause, so a second answer can find it
        "It may be reportable: it overheated and burned her, so a malfunction that hurt anyone is reportable.":
            "a malfunction that hurt anyone is reportable",
    }
    for reason, words in decided.items():
        assert guard({**fine, "reason": reason}, burn) == [
            f"write \"may be reportable\" or \"may not be reportable\", not \"{words}\": whether it is reportable is "
            f"a person's decision, made after this step"], reason
    assert guard({**fine, "summary": "The handle overheated; this must be reported.", "reason": "It may be."}, burn)
    for reason in ("It may be reportable: the handle overheated and blistered the therapist's fingers. A person in "
                   "regulatory affairs decides.",
                   "It may not be reportable: no one was hurt. A person in regulatory affairs decides.",
                   "It may have to be reported to a regulator; a person decides whether it is reportable.",
                   "It could be reportable if it happened again.",
                   "The therapist reported the burn to the clinic, where she had first aid."):
        assert guard({**fine, "reason": reason}, burn) == [], reason


def test_a_draft_report_never_says_it_was_filed(company):
    guard = company.pack.module.GUARDS["mdr-draft"]
    assert guard({"narrative": "The report was submitted to the FDA."}, {}) == [
        "a draft never says it was filed, sent or signed: a person files it and records that"]
    assert guard({"narrative": "We have filed it."}, {})
    assert guard({"narrative": "A serious injury was reported to the company by a clinician."}, {}) == []


def test_the_agents_triage_is_refused_when_it_reads_harm_away(company):
    hub = company
    ref = _complaint(hub, _today(hub))
    read = _item(hub, ref, "read")
    with _refused("the complaint says someone was hurt: harm is not none"):
        hub.engine.complete(hub.member("complaint-agent"), read["id"], {
            "category": "other", "injury": "none", "malfunction": False, "may_be_reportable": False,
            "summary": "Mouthpiece broke", "reason": "Nothing to see."})


def test_the_demos_agent_answers_with_the_hubs_model_and_one_that_fails_leaves_the_work_with_a_person(
        company, monkeypatch):
    """The demo's agent works as `practicehub agents run` does, through the hub's own gateway, unless the hub's default
    model is the stand-in; a model that fails leaves the triage with a person and the demo goes on."""
    hub, asked = company, []

    class Failing(ModelGateway):
        def answer(self, agent, ctx, *args, **kwargs):
            asked.append(ctx["step"]["id"])
            raise ModelError("the model is not running")

    monkeypatch.setattr(hub, "models", Failing(hub))
    work = hub.pack.module._agents_work
    answered = _complaint(hub, _today(hub))
    work(hub)  # the default is the stand-in (the tests): the pack's stand-ins answer, not the hub's model
    assert asked == [] and hub.read_record(hub.member("omar"), answered)["status"] == "reportability"
    monkeypatch.setenv("PRACTICEHUB_DEFAULT_MODEL", "ollama/qwen3.5:4b")
    failed = _complaint(hub, _today(hub))
    work(hub)
    assert asked == ["read"]
    read = _item(hub, failed, "read")
    assert (read["persons_only"], read["note"]) == (1, "model failed: the model is not running")
    assert hub.read_record(hub.member("omar"), failed)["status"] == "triage"


# ------------------------------------------------------------------------------------------------- production
def _lot(hub, lot, passed=True):
    docs = [_one(hub, "Document", number=n) for n in ("SPEC-201", "WI-210", "TP-220", "LBL-230")]
    return _ref("DeviceHistoryRecord", hub.create_record(hub.member("ken"), "DeviceHistoryRecord", {
        "device": _one(hub, "Device", model_number="SL-100"), "lot": lot, "built_on": _today(hub).isoformat(),
        "quantity": 10, "builder": "ken", "documents": docs, "udi": f"(01)00876500010019(10){lot}",
        "deviations": "None.",
        "acceptance": [{"test": "Volume accuracy, 1/3/7 L", "specification": "within 3 % or 50 mL",
                        "result": "10 of 10 within" if passed else "2 of 10 read high", "passed": passed}]}))


def test_a_lot_with_a_failed_acceptance_test_is_not_submitted_and_a_released_lot_is_final(company):
    hub = company
    ken = hub.member("ken")
    bad = _lot(hub, "SL-2611-003", passed=False)
    with _refused("a lot with a failed acceptance test is not submitted for release"):
        hub.engine.complete(ken, _item(hub, bad, "complete")["id"], {"summary": "Built; two units read high."})
    good = _lot(hub, "SL-2611-004")
    assert hub.read_record(ken, good)["number"].startswith("DHR-")
    hub.engine.complete(ken, _item(hub, good, "complete")["id"], {"summary": "Built and tested."})
    check = _item(hub, good, "release-check")
    assert not hub.engine.eligibility(hub.member("complaint-agent"), check)[0]
    assert not hub.engine.eligibility(ken, check)[0]  # not its builder
    hub.engine.decide(hub.member("ines"), check["id"], "release", "Complete; every unit passed.")
    assert hub.read_record(ken, good)["status"] == "released"
    with pytest.raises(Invalid):
        hub.update_record(hub.member("ruth"), good, {"deviations": "Changed after release"})


def test_quality_rejects_a_failed_lot_its_builder_is_still_working_on_signed_and_its_work_ends(company):
    """The failed test's refusal says to rework the lot or have quality reject it: quality can, from In production,
    with the same signature as a rejection at release review; never its builder, an agent or production."""
    hub = company
    ken, ines, paul = hub.member("ken"), hub.member("ines"), hub.member("paul")
    bad = _lot(hub, "SL-2611-005", passed=False)
    rejected_as = "I reviewed this lot's production record: the lot is rejected"
    why = "Two of ten read high; the lot cannot be reworked."
    work = _item(hub, bad, "complete")
    with _refused("or have quality reject it"):
        hub.engine.complete(ken, work["id"], {"summary": "Built; two units read high."})
    screen = hub.transition_screen(ines, bad)
    move = next(m for m in screen["may"] if m["to"] == "rejected")
    assert move["label"] == "Reject the lot" and move["sign"] == rejected_as
    kept_off = {m["label"]: m["why"] for m in hub.transition_screen(ken, bad)["may_not"]}
    assert "needs the quality manager role" in kept_off["Reject the lot"]
    for who in (ken, paul, hub.member("complaint-agent")):
        with _refused("", Denied):
            hub.move_record(who, bad, "rejected", {"rejected_because": why}, rejected_as)
    with _refused("Why it was rejected"):
        hub.move_record(ines, bad, "rejected", {}, rejected_as)
    hub.move_record(ines, bad, "rejected", {"rejected_because": why}, rejected_as)
    lot = hub.read_record(ken, bad)
    assert (lot["status"], lot["rejected_because"]) == ("rejected", why)
    signed = hub.signatures(ines, bad)
    assert [(s["by"], s["meaning"], s["current"]) for s in signed] == [("ines", rejected_as, True)]
    assert hub.db.items.get(work["id"])["status"] == "cancelled"  # its builder's work ended with it
    assert hub.db.runs.get(work["run_id"])["status"] == "cancelled"
    assert hub.db.events.find_one({"action": "run.stopped", "run_id": work["run_id"]})
    with pytest.raises(Invalid):
        hub.update_record(ken, bad, {"deviations": "Changed after it was rejected"})


def test_a_lot_names_each_document_it_was_built_to_by_the_revision_it_keeps(company):
    """A production record pins the master record's documents: each is named by its revision ("revision 4"), as
    the document numbers it, never by the hub's count of the document's writes."""
    hub = company
    ken = hub.member("ken")
    lot = hub.read_record(ken, _lot(hub, "SL-2611-005"))
    for pin in lot["documents"]:
        doc = hub.read_record(ken, pin["reference"])
        assert hub.version_words(ken, pin["reference"], pin["version"]) == ("revision", str(doc["revision"]))
    spec = next(p for p in lot["documents"] if hub.read_record(ken, p["reference"])["number"] == "SPEC-201")
    assert hub.version_words(ken, spec["reference"], spec["version"]) == ("revision", "4")


# ----------------------------------------------------------------------------------------- purchasing and stock
def test_mouthpieces_come_in_only_on_an_inspected_receipt_and_someone_other_than_their_receiver_releases_them(
        company):
    from practicehub import pdf
    from test_rules import _move
    hub = company
    ken, ines = hub.member("ken"), hub.member("ines")
    policy = hub.read_record(ines, _one(hub, "InventoryPolicy", status="in-force"))
    assert policy["level"] == "regulated"
    mouthpiece = _one(hub, "Part", code="SL-120")
    plain = _move(hub, ken, "receive", 10, part=mouthpiece, location=_one(hub, "Location", name="Stores"),
                  lot_number="BM-2499")
    assert plain["status"] == "rejected" and "only on a goods receipt" in plain["reject_reason"]
    assert hub.read_record(ken, _one(hub, "Supplier", name="Bay Moulding Ltd"))["status"] == "approved"
    assert hub.read_record(ken, _one(hub, "Supplier", name="Cobequid Sensors"))["status"] == "proposed"
    assert hub.read_record(ken, _one(hub, "GoodsReceipt", lot_number="BM-2410"))["status"] == "released"

    waiting = _one(hub, "GoodsReceipt", lot_number="BM-2411")
    gr = hub.read_record(ken, waiting)
    assert gr["status"] == "inspection" and \
        "Certificate of conformance (required): not yet recorded" in gr["test_summary"]
    assert hub.read_record(ken, gr["lot"])["status"] == "inspection"
    release = _item(hub, waiting, "release")
    assert not hub.engine.eligibility(ken, release)[0]   # whoever received it does not release it
    assert not hub.engine.eligibility(hub.member("complaint-agent"), release)[0]
    hub.engine.claim(ines, release["id"])
    with pytest.raises(Invalid):   # its certificate has not come
        hub.engine.decide(ines, release["id"], "release")
    cert = hub.add_file(ken, "TestResult", pdf.render("Bay Moulding Ltd: certificate of conformance",
                                                      "Lot BM-2411, 200 pieces: walls 1.24 to 1.30 mm."),
                        "BM-2411 certificate.pdf", "application/pdf")
    hub.create_record(ken, "TestResult", {"lot": gr["lot"], "observed": "pass", "evidence": cert,
                                          "template": _one(hub, "TestTemplate", name="Certificate of conformance")})
    hub.engine.decide(ines, release["id"], "release", "Identity, quantity and condition checked; both tests passed.")
    gr = hub.read_record(ken, waiting)
    assert gr["status"] == "released" and hub.read_record(ken, gr["lot"])["status"] == "available"
    assert [s["meaning"] for s in hub.signatures(ines, waiting)] == [
        "I release this lot for use: its identity, quantity and condition were checked and every required test passed"]


def test_the_policy_signed_shows_every_control_its_level_turns_on_and_each_part_in_use_was_approved_under_it(company):
    """Ines chose only the level (regulated): what she signed says every control it turns on, not a page of switches
    left empty. The parts came over from the old system in use; under that policy a part is approved before it is used,
    so each was sent for approval and approved by someone who did not write it (ISO 13485 7.4, 7.5.8)."""
    hub = company
    ines = hub.member("ines")
    policy = hub.read_record(ines, _one(hub, "InventoryPolicy", status="in-force"))
    assert (policy["level"], policy["signoff"], policy["part_approval"], policy["po_required"],
            policy["approved_suppliers_only"], policy["inspection"], policy["nc_required"], policy["exact_genealogy"],
            policy["fefo"], policy["default_tracking"]) == \
        ("regulated", "second", True, True, True, True, True, True, "enforce", "lot")
    assert (float(policy["count_tolerance_pct"]), float(policy["over_receipt_pct"])) == (0, 0)
    for code in ("SL-100", "SL-110", "SL-120", "SL-130"):
        part = _one(hub, "Part", code=code)
        rec = hub.read_record(ines, part)
        assert (rec["status"], rec["revision"]) == ("active", 1), code
        signed = hub.signatures(ines, part)
        assert [(s["by"], s["meaning"]) for s in signed] == [
            ("ines", "I approve this part for use: what it is, how it is tracked and its shelf life are right")], code


def test_a_measured_value_is_recorded_only_with_equipment_in_service_and_calibrated_through_the_day_it_was_tested(
        company):
    """ISO 13485 7.6: the mouthpieces' wall thickness names the caliper it was measured with, a record (its Linked tab
    lists what it measured). A result measured with equipment whose calibration was due before the day it was tested,
    or with equipment out of service, waits in entered with why; so does a measured value naming no equipment record,
    under the regulated policy."""
    hub = company
    ken = hub.member("ken")
    caliper = _one(hub, "Equipment", asset_tag="FMI-EQ-003")
    walls = [r for r in hub.records.search("TestResult") if r.get("test_name") == "Wall thickness"]
    assert walls and {(r["status"], r["instrument"]) for r in walls} == {("recorded", caliper)}
    assert {"rel": "measured-with", "ref": _ref("TestResult", walls[0])} in hub.linked(ken, caliper)
    lot = hub.read_record(ken, _one(hub, "GoodsReceipt", lot_number="BM-2411"))["lot"]
    wall = _one(hub, "TestTemplate", name="Wall thickness")
    today = _today(hub)

    def measured(day=today, **more):
        rec = hub.create_record(ken, "TestResult", {"lot": lot, "template": wall, "value": "1.26",
                                                    "tested_on": day.isoformat(), **more})
        return hub.read_record(ken, _ref("TestResult", rec))

    bare = measured(equipment="FMI-EQ-003")   # an identifier alone: its calibration cannot be checked
    assert bare["status"] == "entered" and \
        "say which equipment Wall thickness was measured with" in bare["return_reason"]
    due = (today - timedelta(days=3)).isoformat()
    lapsed = _ref("Equipment", hub.create_record(ken, "Equipment", {
        "name": "Bench caliper", "asset_tag": "FMI-EQ-004", "kind": "digital caliper", "calibration_due": due}))
    late = measured(instrument=lapsed)
    assert late["status"] == "entered" and late["return_reason"] == (
        f"Bench caliper (FMI-EQ-004) was due for calibration on {due}, before it was tested on {today.isoformat()}: "
        "what it measured cannot be trusted; measure it again with equipment in calibration")
    before = measured(today - timedelta(days=5), instrument=lapsed)   # it was still in calibration that day
    assert (before["status"], before["result"]) == ("recorded", "pass")
    hub.move_record(ken, caliper, "out-of-service", {"out_of_service_because": "Dropped at receiving; jaws misaligned."})
    off = measured(instrument=caliper)
    assert off["status"] == "entered" and \
        "Digital caliper (FMI-EQ-003) is out of service: a result is measured only with equipment in service" in \
        off["return_reason"]
    not_equipment = measured(instrument=_one(hub, "Supplier", name="Bay Moulding Ltd"))
    assert not_equipment["status"] == "entered" and \
        "is not equipment kept with a calibration due date" in not_equipment["return_reason"]


def test_a_calibration_is_due_by_the_equipment_s_own_date_and_one_found_in_tolerance_is_named_in_words(company):
    """ISO 13485 7.6: equipment whose calibration falls due within two weeks is asked for each morning, and the work
    is due by the end of the equipment's own calibration date, not two weeks from the morning it was asked for (which
    would be after it). The calibration recorded is named by what was found, in words: "In tolerance"."""
    hub = company
    ken, today = hub.member("ken"), _today(hub)
    due = today + timedelta(days=9)
    gauge = _ref("Equipment", hub.create_record(ken, "Equipment", {
        "name": "Leak tester", "asset_tag": "FMI-EQ-005", "kind": "pressure decay tester", "calibration_due":
        due.isoformat()}))
    hub.engine.tick(datetime(today.year, today.month, today.day, 7, 0))   # the morning's sweep, after 06:30
    work = _item(hub, gauge, "calibrate")
    assert work["due_at"] == hub.engine.utc(datetime(due.year, due.month, due.day, 23, 59)), work["due_at"]
    hub.engine.complete(ken, work["id"], {"calibrated_on": today.isoformat(), "result": "in-tolerance",
                                          "standard": "Reference leak RL-2", "readings": "As found 0.8 sccm.",
                                          "next_due": (today + timedelta(days=365)).isoformat()})
    [cal] = [c for c in hub.records.search("Calibration") if c.get("equipment") == gauge]
    assert hub.title(cal) == f"Calibration of {today.isoformat()}: In tolerance"
    assert hub.read_record(ken, gauge)["calibration_due"] == (today + timedelta(days=365)).isoformat()


def test_the_cut_lip_complaints_mouthpiece_lot_is_held_and_its_disposition_is_signed_by_someone_who_did_not_report_it(
        company):
    hub = company
    ines, omar = hub.member("ines"), hub.member("omar")
    cut = _one(hub, "Complaint", summary="Mouthpiece cracked during a test; patient's lip cut")
    ref = _one(hub, "Nonconformance", source=cut)
    assert {"rel": "found from", "ref": ref} in hub.linked(ines, cut)   # on the complaint's Linked tab
    nc = hub.read_record(ines, ref)
    assert (nc["status"], nc["found_in"], nc["reported_by"], nc["holds_stock"]) == ("open", "complaint", "ines", True)
    lot_ref = nc["held"][0]
    lot = hub.read_record(ines, lot_ref)
    assert (lot["lot"], lot["status"], int(lot["quantity"])) == ("BM-2409", "quarantined", 120)
    held = nc["containment"]   # when and how it was held: kept as its disposition is checked (containment again)
    hold = hub.read_record(ines, nc["moves"][0])["meta"]["key"]
    assert held.startswith("SL-120 lot BM-2409: held at once on ") and f" by hold move {hold}, where it " in held

    hub.update_record(ines, ref, {
        "status": "disposition", "disposition": "return", "rma": "BM-RMA-0412",
        "investigation": "Ten pieces measured 0.92 to 1.05 mm at the wall: under the 1.1 mm minimum. BM-2410 and "
                         "BM-2411 measured within tolerance at receiving."})
    assert hub.read_record(ines, ref)["containment"] == held
    dispose = _item(hub, ref, "dispose")
    assert not hub.engine.eligibility(ines, dispose)[0]   # whoever reported it never signs its disposition
    assert not hub.engine.eligibility(hub.member("complaint-agent"), dispose)[0]
    hub.engine.claim(omar, dispose["id"])
    hub.engine.decide(omar, dispose["id"], "dispose", "Returned to Bay Moulding under its RMA.")
    nc = hub.read_record(omar, ref)
    assert (nc["status"], nc["disposed"], nc["holds_stock"], nc["held"]) == ("verification", "return", False, [])
    gone = hub.read_record(omar, lot_ref)   # returned: no longer held for it
    assert (gone["status"], int(gone["quantity"])) == ("returned", 0)
    assert [s["meaning"] for s in hub.signatures(omar, ref)] == ["I approve this disposition of the nonconforming stock"]


# ----------------------------------------------------------------------------------------------- design and risk
def _approve_the_last_input(hub):
    """The demo leaves one of the Mini's requirements a draft: June sends it for review and Omar approves it."""
    link = _one(hub, "Requirement", title="Sends each test to the clinic's tablet")
    hub.update_record(hub.member("june"), link, {"status": "in-review"})
    gate = _item(hub, link, "approve")
    assert not hub.engine.eligibility(hub.member("june"), gate)[0]   # whoever wrote it does not approve it
    hub.engine.decide(hub.member("omar"), gate["id"], "approve", "Verifiable as written.")


def _gate(hub, who, ref, step, outcome, comment=""):
    item = _item(hub, ref, step)
    hub.engine.claim(hub.member(who), item["id"])
    hub.engine.decide(hub.member(who), item["id"], outcome, comment)


def test_a_design_phase_is_reviewed_by_someone_not_directly_responsible_for_it(company):
    hub = company
    june, paul = hub.member("june"), hub.member("paul")
    project = _one(hub, "DesignProject", title="SpiroLite Mini")
    _approve_the_last_input(hub)
    hub.engine.complete(june, _item(hub, project, "define-inputs")["id"], {"summary": "DI-301: needs and requirements."})
    review = _item(hub, project, "review-inputs")
    assert not hub.engine.eligibility(june, review)[0]  # its lead, who wrote the inputs
    assert hub.engine.eligibility(paul, review) == (True, "")


def test_the_design_inputs_are_requirements_each_approved_and_the_verification_waits_for_each_to_be_verified(
        company):
    """The Mini's inputs are requirements of the project (plm), traced from the user need. They are not reviewed while
    one is a draft, and the design's verification is not submitted until each is verified: by a verification that
    passed, run by one person and reviewed by another (ISO 13485 7.3.3, 7.3.6)."""
    hub = company
    june, ines = hub.member("june"), hub.member("ines")
    project = _one(hub, "DesignProject", title="SpiroLite Mini")
    reqs = [_ref("Requirement", r) for r in hub.records.search("Requirement") if r.get("of") == project]
    need = _one(hub, "Requirement", title="Carried on a home visit")
    assert len(reqs) == 4
    assert all(hub.records.read(*r.split("/"))["parent"] == need for r in reqs if r != need)
    weighing = _one(hub, "Verification", title="Weigh five SL-200 prototypes")
    assert _item(hub, weighing, "execute")["assignee"] == "june"   # planned for the design lead to run

    with _refused("every requirement of this project is approved before its inputs are reviewed"):
        hub.engine.complete(june, _item(hub, project, "define-inputs")["id"], {"summary": "DI-301."})
    _approve_the_last_input(hub)
    hub.engine.complete(june, _item(hub, project, "define-inputs")["id"], {"summary": "DI-301 and its requirements."})
    _gate(hub, "paul", project, "review-inputs", "approve-inputs", "Complete and verifiable.")
    spec = _one(hub, "Document", number="SPEC-301")   # the SL-200's specification, June's draft
    hub.update_record(june, project, {"outputs": [spec]})
    hub.engine.complete(june, _item(hub, project, "make-outputs")["id"], {"summary": "The SL-200 specification."})
    _gate(hub, "paul", project, "review-outputs", "approve-outputs", "Meets the inputs.")

    with _refused("Verify the design is not done yet: to move a design project to verification review, fill in "
                  "Verification"):   # the field the move requires, in the move's words, before it fails
        hub.engine.complete(june, _item(hub, project, "verify")["id"], {"summary": "Weighed and calibrated."})
    hub.update_record(june, project, {"verification": "VER records under each requirement."})
    with _refused("every requirement of this project is verified before its verification is reviewed"):
        hub.engine.complete(june, _item(hub, project, "verify")["id"], {"summary": "Weighed and calibrated."})
    bench =_ref("Verification", hub.create_record(june, "Verification", {
        "title": "Bench verification of the SL-200", "requirements": [r for r in reqs], "method": "test",
        "executor": "june", "acceptance": "Each requirement's own acceptance criteria."}))
    run = _item(hub, bench, "execute")
    hub.engine.claim(june, run["id"])
    hub.engine.complete(june, run["id"], {"result": "pass", "findings": "Each within its limits; see the sheet."})
    review = _item(hub, bench, "review")
    assert not hub.engine.eligibility(june, review)[0]   # whoever ran it does not review it
    _gate(hub, "paul", bench, "review", "pass", "The readings match the sheet.")
    assert {hub.records.read(*r.split("/"))["status"] for r in reqs} == {"verified"}

    hub.engine.complete(june, _item(hub, project, "verify")["id"], {"summary": "Every requirement verified."})
    gate = _item(hub, project, "review-verification")
    assert not hub.engine.eligibility(june, gate)[0] and hub.engine.eligibility(ines, gate) == (True, "")


def test_the_trace_names_each_input_s_part_what_satisfies_it_and_how_its_verification_stands(company):
    """The trace (plm's Requirements view) of the Mini: each requirement is of its part, SL-200, the Mini's own; the
    weight is met by the part and its specification (a design output), and names the weighing planned for it. Run, it
    waits for its review; reviewed by someone who did not run it, it passed and the requirement is verified (ISO 13485
    7.3.3 to 7.3.6; 21 CFR 820.30)."""
    hub = company
    june = hub.member("june")
    part, spec = _one(hub, "Part", code="SL-200"), _one(hub, "Document", number="SPEC-301")
    assert hub.read_record(june, _one(hub, "Device", model_number="SL-200"))["part"] == part
    project = _one(hub, "DesignProject", title="SpiroLite Mini")
    assert {r.get("product") for r in hub.records.search("Requirement") if r.get("of") == project} == {part}
    weight = _one(hub, "Requirement", title="Weighs under 120 g")
    weighing = _one(hub, "Verification", title="Weigh five SL-200 prototypes")

    def trace():
        r = hub.read_record(june, weight)
        return r["satisfied_by"], r.get("verification"), r.get("verification_result"), r["status"]
    assert trace() == ([part, spec], weighing, "planned", "approved")
    run = _item(hub, weighing, "execute")
    hub.engine.claim(june, run["id"])
    hub.engine.complete(june, run["id"], {"result": "pass", "findings": "112 to 116 g, battery and mouthpiece fitted."})
    assert trace()[1:] == (weighing, "executed", "approved")
    _gate(hub, "paul", weighing, "review", "pass", "The weights match the balance's printout.")
    assert trace()[1:] == (weighing, "passed", "verified")


def test_why_a_part_or_input_is_made_obsolete_is_given_in_that_move_never_on_the_edit_form(company):
    """A reason a move asks for (why a part is made obsolete, an order closed short, a project cancelled) is given in
    that move: neither the edit form nor a plain edit writes it."""
    from practicehub import schema
    hub = company
    asked = {("Part", "obsolete_reason"): "Make obsolete", ("Requirement", "obsolete_reason"): "Make obsolete",
             ("PurchaseOrder", "close_reason"): "Close short", ("Supplier", "suspend_reason"): "Suspend",
             ("ChangeOrder", "cancel_reason"): "Cancel", ("DesignProject", "cancel_reason"): "Cancel the project"}
    for (rtype, name), move in asked.items():
        rt = hub.record_type(rtype)
        assert name not in {f["name"] for f in schema.form_fields(rt)}, rtype
        assert schema.decided_by_move(rt)[name] == [move], rtype
    part = _ref("Part", hub.records.search("Part", limit=1)[0])
    with _refused("Why it is obsolete is given by the move that asks for it (Make obsolete), not written by hand"):
        hub.update_record(hub.member("omar"), part, {"obsolete_reason": "Replaced."})


def test_a_change_to_an_approved_input_waits_for_the_change_board_and_approved_holds_it_for_its_next_revision(company):
    """The demo's change in progress (ISO 13485 7.3.9): June raised a change order to tighten the Mini's volume
    accuracy and sent it for review. Until the board approves it the requirement stands as approved, and June, who
    wrote it, does not approve it. Approved by Omar, the requirement is held in draft for its next revision and the
    design inputs are opened for revision."""
    hub = company
    june = hub.member("june")
    eco = _one(hub, "ChangeOrder", title="Tighten the Mini's volume accuracy to 2.5 %")
    accuracy = _one(hub, "Requirement", title="Volume accuracy")
    rec = hub.read_record(june, eco)
    assert (rec["status"], rec["requirements"], rec["owner"]) == ("review", [accuracy], "june")
    req = hub.read_record(june, accuracy)
    assert req["status"] == "approved" and not req.get("held_by")
    review = _item(hub, eco, "review")
    assert not hub.engine.eligibility(june, review)[0]
    assert hub.engine.eligibility(hub.member("ruth"), review) == (True, "")
    _gate(hub, "omar", eco, "review", "approve", "Agreed: the pilot clinics' standard, and no part changes.")
    req = hub.read_record(june, accuracy)
    assert (req["status"], req["held_by"]) == ("draft", eco)
    assert hub.read_record(june, _one(hub, "Document", number="DI-301"))["status"] == "draft"


def test_a_change_whose_requirement_its_author_revised_is_released_by_the_other_product_owner(company):
    """The release of a change is a second person's check of the new revision: kept from whoever reviewed the change
    and from whoever revised a requirement it names. June raises the demo's change and revises its requirement, so
    she does not release it; Paul, the company's other product owner, does. With one product owner nobody could."""
    hub = company
    june, paul, omar, ruth = (hub.member(m) for m in ("june", "paul", "omar", "ruth"))
    assert [m["id"] for m in hub.active_holders("product-owner", persons_only=True)] == ["june", "paul"]
    eco = _one(hub, "ChangeOrder", title="Tighten the Mini's volume accuracy to 2.5 %")
    accuracy, inputs = _one(hub, "Requirement", title="Volume accuracy"), _one(hub, "Document", number="DI-301")
    _gate(hub, "ruth", eco, "review", "approve", "Agreed: the pilot clinics' standard.")
    hub.update_record(june, accuracy, {"statement": "Volume within 2.5 % or 50 mL, whichever is greater, from 0.5 to "
                                                    "8 L (ATS/ERS 2019)."})
    hub.update_record(june, inputs, {"body": hub.read_record(june, inputs)["body"] + "\n- Volume accuracy 2.5 %.",
                                     "change_summary": "Volume accuracy tightened to 2.5 %."})
    hub.update_record(june, inputs, {"status": "in-review"})
    _gate(hub, "omar", inputs, "approve", "approve", "Matches the change order.")
    assert hub.read_record(june, eco)["status"] == "releasing"   # by itself, once its document was approved
    release = _item(hub, eco, "release")
    allowed, why = hub.engine.eligibility(june, release)
    assert not allowed and "whoever wrote or changed Volume accuracy" in why
    assert not hub.engine.eligibility(ruth, release)[0]   # she reviewed it, and is no product owner
    assert hub.engine.eligibility(paul, release) == (True, "")
    assert not [n for n in hub.db.items.find({"kind": "notice"}) if "Nobody may take" in str(n.get("title"))]
    _gate(hub, "paul", eco, "release", "release", "The requirement and DI-301 agree at the new revision.")
    assert hub.read_record(june, eco)["status"] == "implemented"
    req = hub.read_record(june, accuracy)
    assert (req["status"], req["revision"], req.get("held_by") or "") == ("approved", 2, "")


def test_a_risk_file_is_reviewed_only_with_its_hazards_controlled_and_its_residual_risk_accepted_by_management(
        company):
    hub = company
    june = hub.member("june")
    mini = _one(hub, "RiskFile", title="SpiroLite Mini SL-200 risk management file")
    hub.update_record(june, mini, {"benefit_risk": "Low residual risk; home testing where there was none.",
                                   "hazards": [{"hazard": "Link drops", "situation": "Results lost mid-test",
                                                "harm": "Test repeated", "severity": 2, "probability": 5}]})
    with _refused("every hazard scored 10 or more (severity times probability) has a risk control"):
        hub.move_record(june, mini, "in-review")
    hub.update_record(june, mini, {"hazards": [{"hazard": "Link drops", "situation": "Results lost mid-test",
                                                "harm": "Test repeated", "severity": 2, "probability": 5,
                                                "control": "Results kept on the device until sent", "verified": True,
                                                "residual_severity": 2, "residual_probability": 2}]})
    hub.move_record(june, mini, "in-review")
    with pytest.raises((Invalid, Denied)):  # its owner does not accept its residual risk
        hub.move_record(june, mini, "approved", signature="Residual risk accepted")
    hub.move_record(hub.member("ruth"), mini, "approved", signature="Residual risk accepted")
    assert hub.read_record(june, mini)["status"] == "approved"


def _walk_the_mini_to_its_transfer(hub) -> str:
    """The Mini's project walked from its inputs to its transfer, each phase written and reviewed, its transfer
    written on it: what June then submits for review."""
    june = hub.member("june")
    project = _one(hub, "DesignProject", title="SpiroLite Mini")
    _approve_the_last_input(hub)
    hub.engine.complete(june, _item(hub, project, "define-inputs")["id"], {"summary": "DI-301 and its requirements."})
    _gate(hub, "paul", project, "review-inputs", "approve-inputs", "Complete and verifiable.")
    hub.update_record(june, project, {"outputs": [_one(hub, "Document", number="SPEC-301")]})
    hub.engine.complete(june, _item(hub, project, "make-outputs")["id"], {"summary": "The SL-200 specification."})
    _gate(hub, "paul", project, "review-outputs", "approve-outputs", "Meets the inputs.")
    bench = _ref("Verification", hub.create_record(june, "Verification", {
        "title": "Bench verification of the SL-200", "executor": "june", "method": "test",
        "requirements": [_ref("Requirement", r) for r in hub.records.search("Requirement") if r.get("of") == project],
        "acceptance": "Each requirement's own acceptance criteria."}))
    hub.engine.complete(june, _item(hub, bench, "execute")["id"], {"result": "pass", "findings": "Each within limits."})
    _gate(hub, "paul", bench, "review", "pass", "The readings match the sheet.")
    hub.update_record(june, project, {"verification": f"Verified by {hub.key_of(bench)}."})
    hub.engine.complete(june, _item(hub, project, "verify")["id"], {"summary": "Every requirement verified."})
    _gate(hub, "ines", project, "review-verification", "approve-verification", "Each result met its criteria.")
    hub.update_record(june, project, {"validation": "Five home visits with first-build units."})
    hub.engine.complete(june, _item(hub, project, "validate")["id"], {"summary": "Validated at home visits."})
    _gate(hub, "ines", project, "review-validation", "approve-validation", "Against the intended use.")
    hub.update_record(june, project, {"transfer": "Assembly validated; first build made to the master record."})
    return project


def test_a_design_is_transferred_only_once_management_has_accepted_its_risk_files_residual_risk(company):
    """A design goes to production on an approved risk management file: its transfer is not submitted for review
    while the file is a draft or still in review, and the refusal says which file and where it stands. Once
    management accepts its residual risk the transfer is reviewed and the device's design marked transferred (ISO
    14971 clause 9; ISO 13485 7.1, 7.3.8)."""
    hub = company
    june = hub.member("june")
    project = _walk_the_mini_to_its_transfer(hub)
    risk = hub.read_record(june, project)["risk_file"]
    said = (f"to move a design project to transfer review: its risk management file {hub.key_of(risk)} is approved, "
            f"its residual risk accepted by management, before the transfer is reviewed")
    with _refused(f"Transfer the design to production is not done yet: {said} (now: Draft)"):
        hub.engine.complete(june, _item(hub, project, "transfer-design")["id"], {"summary": "First build made."})
    hub.update_record(june, risk, {"benefit_risk": "Low residual risk; home testing where there was none.",
                                   "hazards": [{"hazard": "Link drops", "situation": "Results lost mid-test",
                                                "harm": "Test repeated", "severity": 2, "probability": 2}]})
    hub.move_record(june, risk, "in-review")
    with _refused(f"{said} (now: In review)"):
        hub.engine.complete(june, _item(hub, project, "transfer-design")["id"], {"summary": "First build made."})
    assert hub.read_record(june, project)["status"] == "transfer"
    hub.move_record(hub.member("ruth"), risk, "approved", signature="Residual risk accepted")
    hub.engine.complete(june, _item(hub, project, "transfer-design")["id"], {"summary": "First build made."})
    _gate(hub, "ines", project, "review-transfer", "approve-transfer", "Production can make it to its master record.")
    assert hub.read_record(june, project)["status"] == "transferred"
    assert hub.read_record(june, _one(hub, "Device", model_number="SL-200"))["design_transferred"] is True


def test_a_device_is_released_for_sale_only_once_its_design_is_transferred_and_it_is_cleared(company):
    hub = company
    mini = _one(hub, "Device", model_number="SL-200")
    assert hub.read_record(hub.member("june"), mini)["part"] == _one(hub, "Part", code="SL-200")
    with pytest.raises(Invalid) as exc:
        hub.move_record(hub.member("omar"), mini, "released", signature="Released for sale")
    said = " ".join(exc.value.problems)
    for problem in ("its design is not yet transferred to production", "its device master record names no documents",
                    "a class II or III device is sold in the United States only once cleared",
                    "a class II, III or IV device is sold in Canada only under a medical device licence"):
        assert problem in said, said


def test_a_device_s_page_opens_its_own_record_where_its_design_transfer_and_its_release_are(company):
    """/devices/<id> is the device's file (its design projects and risk files); "Design transferred" and "Release for
    sale" are on the device's own record, which the file links."""
    import html
    from practicehub.web.server import App
    hub = company
    app, june = App(hub, dev=False), hub.member("june")
    for model, there in (("SL-100", "Design transferred</th><td>Yes"), ("SL-200", "Release for sale")):
        ref = _one(hub, "Device", model_number=model)
        pid = ref.split("/", 1)[1]
        page = html.unescape(app.page_subject({"me": june, "query": {}, "path": f"/devices/{pid}"}, pid))
        assert f'href="/records/{ref}">Open this device\'s record</a>' in page
        assert there in app.page_record({"me": june, "query": {}, "path": f"/records/{ref}"}, "Device", pid)


# ----------------------------------------------------------------------------------------------- an overlay on it
@pytest.fixture
def ironbound(monkeypatch):
    """Ironbound Medical Devices (packs/ironbound): the pack in New Jersey, with the company wiki and wiki-sop."""
    monkeypatch.setenv("PRACTICEHUB_SECRET", "test-secret")
    return snapshot_hub("ironbound", "ironbound", lambda h: h.install("ironbound", demo=True))


def test_a_company_on_the_pack_that_runs_the_wiki_gets_its_own_pages_not_a_clinics(ironbound):
    hub = ironbound
    assert hub.pack.id == PACK and hub.pack.practice["timezone"] == "America/New_York"
    assert hub.installed_modules()[:4] == ["dms", "qms", "inventory", "plm"]  # what the pack builds on, first
    assert {"wiki", "wiki-sop"} <= set(hub.installed_modules())
    pages = {p["title"] for p in hub.records.search("WikiPage", limit=None)}
    assert {"Company handbook", "Reporting a complaint", "Line clearance"} <= pages
    assert "Clinic handbook" not in pages and "Hand hygiene" not in pages  # the wiki's own demo is a clinic's
    # the line clearance names the procedures at the bench by their numbers: each names the page on its Linked tab
    clearance = next(p for p in hub.records.search("WikiPage", limit=None) if p["title"] == "Line clearance")
    pref, june = f"WikiPage/{clearance['id']}", hub.member("june")
    for number in ("WI-210", "TP-220"):
        assert {"rel": "mentions", "ref": pref} in hub.linked(june, _one(hub, "Document", number=number)), number
    # left unfiled, so its page offers June, a document author, to make it a controlled document
    assert not [d for d in hub.records.search("Document", limit=None) if d.get("number") == "SOP-240"]
    filing = hub.workflow("wiki-sop-file")[0]
    assert hub.can(june, "starter", "workflow:wiki-sop-file") and not hub.engine.start_over_refusal(filing, pref)
    hub.engine.start(june, "wiki-sop-file", record=pref, inputs={"number": "SOP-240"})
    doc = hub.read_record(june, _one(hub, "Document", number="SOP-240"))
    assert (doc["status"], doc["owner"]) == ("draft", "june")
    assert hub.track.verify()["ok"]


def test_the_company_s_wiki_agent_answers_a_person_who_mentions_it_on_a_page_and_reads_nothing_else(ironbound):
    """Ironbound keeps the pack's people and its complaint agent, and adds a wiki agent: it holds Wiki reader alone, so
    a page's comment box says an agent answers there (a record of the quality system says people alone), and it
    answers in the thread a person mentions it in. Sponsored by Omar; its model is the hub's default."""
    import tomllib
    from pathlib import Path
    from practicehub.live import live_of
    from practicehub.web.server import App
    hub = ironbound
    base = tomllib.loads((Path(__file__).parent.parent / "packs" / PACK / "pack.toml").read_text())["members"]
    mine = tomllib.loads((Path(__file__).parent.parent / "packs" / "ironbound" / "pack.toml").read_text())["members"]
    assert mine[:-1] == base and mine[-1]["id"] == "wiki-agent" and "model" not in mine[-1]["profile"]
    agent = hub.member("wiki-agent")
    assert (agent["kind"], agent["status"], agent["sponsor"], hub.roles_of("wiki-agent")) == (
        "agent", "active", "omar", ["wiki-reader"])
    assert hub.member("omar")["status"] == "active" and agent["profile"]["max_risk"] == "low"
    assert hub.may_read(agent, "WikiPage") and not hub.may_read(agent, "Complaint")
    assert not hub.may_read(agent, "Document")
    page = next(p for p in hub.records.search("WikiPage", limit=None) if p["title"] == "Line clearance")
    ref, ken = f"WikiPage/{page['id']}", hub.member("ken")
    app = App(hub, dev=False)
    shown = app.page_record({"me": ken, "query": {}, "path": "/records/" + ref}, *ref.split("/", 1))
    assert "an agent answers here (Wiki agent may read this page)" in shown
    sop = _one(hub, "Document", number="SOP-110")
    shown = app.page_record({"me": hub.member("omar"), "query": {}, "path": "/records/" + sop}, *sop.split("/", 1))
    assert "Write @ to mention a person: they are told in their inbox." in shown  # no agent reads documents
    c = live_of(hub).comment(ken, ref, "@wiki-agent who signs the line clearance?")
    said = []

    def mention(ctx):
        said.append(ctx["record"]["title"])
        return {"body": "A second person checks the bench and signs it, says step 4."}
    run_all_local(hub, ModelGateway(hub, standins={"mention": mention}), log=quiet)
    replies = hub.db.live_comments.get(c["id"])["replies"]
    assert said == ["Line clearance"] and [(r["by"], r["agent"]) for r in replies] == [("wiki-agent", True)]
    assert "second person" in replies[0]["body"] and hub.track.verify()["ok"]


def test_the_practice_says_it_is_an_overlay_on_its_pack_and_why_each_module_is_here(ironbound):
    from practicehub import pack as packmod
    hub = ironbound
    assert (hub.pack.base, hub.pack.named_modules) == (PACK, {"wiki": "overlay", "wiki-sop": "overlay"})
    # what its reviews count, as the pack's [practice] says: inherited, as each key the overlay does not set
    assert [c["type"] for c in hub.practice["qms"]["review_figures"]] == ["Complaint", "AdverseEventReport"]
    why =packmod.module_reasons(hub.pack, hub.installed_modules())
    assert why["plm"] == [("requires", PACK)] and why["wiki-sop"] == [("overlay", "ironbound")]
    assert ("overlay", "ironbound") in why["wiki"] and ("module", "wiki-sop") in why["wiki"]
    assert ("requires", PACK) in why["dms"] and ("module", "qms") in why["dms"]
    practice = _page(hub, "omar", "/settings/practice")
    assert "ironbound: a custom overlay on the medical-device pack" in practice
    modules = practice[practice.index('id="practice-modules"'):]
    assert "the ironbound overlay adds it" in modules and "the medical-device pack builds on it" in modules
    assert "The ironbound overlay adds it" in _page(hub, "omar", "/modules")  # by each module it added
    assert "a custom overlay on the medical-device pack" in _page(hub, "omar", "/settings")
