"""The quality module's internal audits and management reviews (qms 6 to 10): each walked by its own workflow and signed
by a person; an audit's nonconformities open CAPAs that say where they came from; a review counts the quality records
for its period, whichever of them the practice has, and the other records the practice names, and is held only once it
covers each input the practice names."""

import re
from datetime import date, timedelta

import pytest

from conftest import M, item_for, snapshot_onto
from test_web import call, server, token  # noqa: F401 - server is a fixture
from nova import catalog, schema
from nova.hub import Denied, Invalid, member_ref

REPORT = "I report the findings of this audit"
APPROVE = "I approve the outputs of this management review"


def refused(match):
    """Refused as invalid, ``match`` in one of the problems said."""
    class Said:
        def __enter__(self):
            self.raises = pytest.raises(Invalid)
            self.info = self.raises.__enter__()
            return self.info

        def __exit__(self, *exc):
            out = self.raises.__exit__(*exc)
            assert any(match in p for p in self.info.value.problems), self.info.value.problems
            return out
    return Said()


def install(hub, name, by="rana"):
    hub.approve_module_code(M(hub, "dr-amara" if by != "dr-amara" else "rana"), name)
    return hub.install_module(M(hub, by), name)


@pytest.fixture
def quality(hub):
    """dms and qms with their demos; dr-liam is an internal auditor and noor top management besides the owners."""
    def build(h):
        install(h, "dms")
        install(h, "qms")
        for m in h.pack.modules:
            m.module.demo(h)
        h.authz.write([("role:internal-auditor", "assignee", member_ref("dr-liam")),
                       ("role:top-management", "assignee", member_ref("noor"))])
    snapshot_onto(hub, "qms:quality", build, modules=["dms", "qms"])
    return hub


def runs(hub, wid, ref, status=None):
    q = {"workflow_id": wid, "record": ref, **({"status": status} if status else {})}
    return sorted(hub.db.runs.find(q), key=lambda r: r["created_at"])


def open_run(hub, wid, ref):
    got = runs(hub, wid, ref, "running")
    assert len(got) == 1, f"{len(got)} open {wid} runs about {ref}"
    return got[0]


def step_state(hub, run, sid):
    return hub.engine.run(run["id"])["steps"][sid]["state"]


def _doc(hub):
    return next(f"Document/{d['id']}" for d in hub.records.search("Document", limit=None) if d["status"] == "released")


FINDINGS = [{"number": 1, "clause": "4.2.4", "finding": "Two copies of SOP-014 in use", "grade": "major"},
            {"number": 2, "clause": "4.2.5", "finding": "A record signed late", "grade": "minor"},
            {"number": 3, "finding": "Training records are hard to find", "grade": "observation"},
            {"number": 4, "finding": "Index the forms", "grade": "opportunity"}]


def _audit(hub, *, lead="dr-liam", auditee="rana", by="rana", **more):
    a = hub.create_record(M(hub, by), "Audit", {"title": "Document control", "scope": "Document control",
                                                "criteria": [_doc(hub)], "planned": date.today().isoformat(),
                                                **more})
    ref = f"Audit/{a['id']}"
    hub.update_record(M(hub, by), ref, {"status": "in-progress", "lead_auditor": lead, "auditee": auditee})
    return ref


def _report(hub, ref, who="dr-liam", findings=FINDINGS):
    hub.update_record(M(hub, who), ref, {"findings": findings, "summary": "Mostly in control."})
    hub.update_record(M(hub, who), ref, {"status": "reporting"})


# ------------------------------------------------------------------------------------------------ the module
def test_the_module_is_version_10_and_its_types_fit_their_workflows(quality):
    hub = quality
    mod = next(m for m in hub.pack.modules if m.id == "qms")
    assert mod.version == "10" and not hub.module_problems
    for tid, wid, key in (("CAPA", "qms-capa", "CAPA"), ("Audit", "qms-audit", "AUD"),
                          ("ManagementReview", "qms-management-review", "MR")):
        rt = hub.record_type(tid)
        assert rt.key == key and rt.data_class == "quality" and rt.workflow["id"] == wid
        written = schema.parse((mod.dir / "types" / f"{tid}.toml").read_text())  # as written, as installing checks it
        assert catalog.lifecycle_fit(written, hub._own_workflow(rt)) == []
    assert {"internal-auditor", "top-management", "quality-manager"} <= {r["id"] for r in hub.roles()}


def test_the_demo_gives_the_policy_owners_the_quality_roles_and_plans_no_audit(quality):
    hub = quality
    for who in ("rana", "dr-amara"):  # the policy owners
        assert {"quality-manager", "internal-auditor", "top-management"} <= set(hub.roles_of(who))
    assert hub.records.search("Audit", limit=None) == []  # its work would keep the module from being taken out


# ------------------------------------------------------------------------------------------------ Audit
def test_an_audit_is_walked_to_close_and_each_nonconformity_opens_its_own_capa(quality):
    hub = quality
    rana, liam = M(hub, "rana"), M(hub, "dr-liam")
    a = hub.create_record(rana, "Audit", {"title": "Document control", "scope": "Document control",
                                          "criteria": [_doc(hub)], "lead_auditor": "dr-liam", "auditee": "rana"})
    ref = f"Audit/{a['id']}"
    assert a["meta"]["key"].startswith("AUD-")
    assert {"rel": "audits against", "ref": ref} in hub.linked(rana, _doc(hub))
    run = open_run(hub, "qms-audit", ref)
    w = hub.engine.item(item_for(hub, run, "prepare"))
    assert w["assignee"] == "dr-liam" and not w.get("due_at")  # its lead auditor's, when it is ready
    hub.update_record(liam, ref, {"status": "in-progress"})  # started on its page: that does the preparing
    assert step_state(hub, run, "prepare") == "done"
    assert hub.engine.item(item_for(hub, run, "fieldwork"))["assignee"] == "dr-liam"
    with pytest.raises(Invalid):  # the report is the audit's findings and summary
        hub.update_record(liam, ref, {"status": "reporting"})
    _report(hub, ref)
    with pytest.raises(Invalid):  # reported: locked, so what is signed is what was reported
        hub.update_record(liam, ref, {"summary": "Something else"})
    g = item_for(hub, run, "report")
    with pytest.raises(Denied):  # the auditee never signs the report
        hub.engine.claim(rana, g)
    hub.engine.claim(liam, g)
    hub.engine.decide(liam, g, "close")
    rec = hub.records.read("Audit", a["id"])
    assert rec["status"] == "closed" and hub.engine.run(run["id"])["status"] == "completed"
    assert any(s["meaning"] == REPORT and s["by"] == "dr-liam" for s in hub.signatures(rana, ref))
    # one CAPA for each major or minor nonconformity, none for the observation or the opportunity
    capas = [c for c in hub.records.search("CAPA", limit=None) if c.get("source") == ref]
    assert sorted(c["problem"] for c in capas) == [
        f"A record signed late (minor nonconformity against 4.2.5, found by internal audit {rec['meta']['key']})",
        f"Two copies of SOP-014 in use (major nonconformity against 4.2.4, found by internal audit "
        f"{rec['meta']['key']})"]
    for c in capas:
        cref = f"CAPA/{c['id']}"
        assert c["kind"] == "corrective" and c["status"] == "open" and c["opened"] and rec["meta"]["key"] in c["title"]
        assert {"rel": "raised from", "ref": cref} in hub.linked(rana, ref)  # the audit's page lists them
        child = open_run(hub, "qms-capa", cref)  # each walked by its own workflow, a follow-up of the audit's run
        assert child["ctx"]["run"]["parent"] == run["id"]
        assert child["ctx"]["run"]["origin"] == {"step": "open-capas", "edge": "close"}
        assert hub.engine.started_by(child) == {"ref": ref, "label": "Report and close"}
        assert step_state(hub, child, "investigate") == "active"


def test_the_lead_auditor_is_never_the_auditee(quality):
    hub = quality
    rana = M(hub, "rana")
    with refused("do not audit their own work"):
        hub.create_record(rana, "Audit", {"title": "T", "scope": "S", "lead_auditor": "rana", "auditee": "rana"})
    a = hub.create_record(rana, "Audit", {"title": "T", "scope": "S", "lead_auditor": "dr-liam"})
    with refused("do not audit their own work"):
        hub.update_record(rana, f"Audit/{a['id']}", {"auditee": "dr-liam"})
    with pytest.raises(Invalid):  # started only once both are named
        hub.update_record(rana, f"Audit/{a['id']}", {"status": "in-progress"})


def test_only_a_person_who_is_not_the_auditee_signs_an_audit_report(quality):
    hub = quality
    amara = M(hub, "dr-amara")
    agent = "clinical-admin-agent"
    hub.authz.write([("role:internal-auditor", "assignee", member_ref(agent))])
    # its lead auditor is no internal auditor: the work is the role's, for anyone who may take it
    ref = _audit(hub, lead="noor", auditee="rana", by="dr-amara")
    _report(hub, ref, who="dr-amara")
    run = open_run(hub, "qms-audit", ref)
    g = item_for(hub, run, "report")
    assert not hub.engine.item(g).get("assignee")
    with pytest.raises(Denied):  # the auditee, an internal auditor, never signs the report of their own work
        hub.engine.claim(M(hub, "rana"), g)
    with pytest.raises(Denied):  # agents never sign
        hub.engine.claim(M(hub, agent), g)
    hub.engine.claim(amara, g)
    hub.engine.decide(amara, g, "close")
    assert hub.records.read(*ref.split("/"))["status"] == "closed"


def test_a_report_sent_back_goes_to_fieldwork_and_the_next_pass_is_reported_again(quality):
    hub = quality
    liam = M(hub, "dr-liam")
    ref = _audit(hub)
    _report(hub, ref, findings=FINDINGS[2:])  # an observation and an opportunity only
    first = open_run(hub, "qms-audit", ref)
    g = item_for(hub, first, "report")
    hub.engine.claim(liam, g)
    hub.engine.decide(liam, g, "return", "Sample the training records too")
    rec = hub.records.read(*ref.split("/"))
    assert rec["status"] == "in-progress" and rec["returned_because"] == "Sample the training records too"
    assert hub.engine.run(first["id"])["status"] == "completed"
    second = open_run(hub, "qms-audit", ref)
    assert second["ctx"]["run"]["previous"] == first["id"] and step_state(hub, second, "fieldwork") == "active"
    _report(hub, ref, findings=FINDINGS[2:])
    g = item_for(hub, second, "report")
    hub.engine.claim(liam, g)
    hub.engine.decide(liam, g, "close")
    rec = hub.records.read(*ref.split("/"))
    assert rec["status"] == "closed" and rec["returned_because"] == ""
    assert not [c for c in hub.records.search("CAPA", limit=None) if c.get("source") == ref]  # no nonconformity


def test_the_note_on_a_decision_is_on_the_next_pass_s_first_work_and_in_history_under_the_move(quality):
    """The Note given with a decision (any module's) is not a comment: it is under the move in the record's History
    with who wrote it, and on the work the move hands to, across the pass a return starts."""
    hub = quality
    liam = M(hub, "dr-liam")
    ref = _audit(hub)
    _report(hub, ref, findings=FINDINGS[2:])
    first = open_run(hub, "qms-audit", ref)
    g = item_for(hub, first, "report")
    hub.engine.claim(liam, g)
    hub.engine.decide(liam, g, "return", "Sample the training records too")
    second = open_run(hub, "qms-audit", ref)
    work = hub.db.items.get(item_for(hub, second, "fieldwork"))
    assert work["note"] == f"Note from {liam['name']}: Sample the training records too"
    notes = [(m["label"], m["note"]["text"], m["note"]["by"]["id"]) for st in hub.record_journey(liam, ref)["stages"]
             for m in st["moves"] if m.get("note")]
    assert notes and all(t == "Sample the training records too" and who == "dr-liam" for _, t, who in notes)
    assert not hub.db.live_comments.find({"ref": ref})


def test_what_follows_a_report_or_an_approval_says_no_longer_returned_only_once_it_was_sent_back(quality, server):
    """Closing an audit, or approving a review, clears why it was sent back: its decision dialog's "What follows"
    says so, and the move does it, only on one that was sent back. One never sent back is promised nothing about
    a return."""
    hub = quality
    liam, noor, rana = M(hub, "dr-liam"), M(hub, "noor"), M(hub, "rana")
    clear = "No longer returned"

    def follows(iid, outcome, who):  # the lines under "What follows" in the decision's own dialog
        page = call(server, "GET", f"/items/{iid}/decide?outcome={outcome}", token(hub, who))[1]
        if 'class="plain then">' not in page:
            return []
        return re.findall(r"<li>([^<]*)</li>", page.split('class="plain then">', 1)[1].split("</ul>", 1)[0])

    def ask(wid, ref, sid):
        return item_for(hub, open_run(hub, wid, ref), sid)

    # an audit: reported, sent back for more fieldwork, reported again
    ref = _audit(hub)
    _report(hub, ref, findings=FINDINGS[2:])
    g = ask("qms-audit", ref, "report")
    said = follows(g, "close", "dr-liam")
    assert clear not in said and "Open a CAPA for each nonconformity found" in said and "Move to Closed" in said
    hub.engine.claim(liam, g)
    hub.engine.decide(liam, g, "return", "Sample the training records too")
    _report(hub, ref, findings=FINDINGS[2:])
    g = ask("qms-audit", ref, "report")
    assert follows(g, "close", "dr-liam")[0] == clear
    hub.engine.claim(liam, g)
    hub.engine.decide(liam, g, "close")
    assert hub.records.read(*ref.split("/"))["returned_because"] == ""  # and it is cleared
    # an audit closed at its first report: nothing about a return is promised, and nothing is written
    ref = _audit(hub)
    _report(hub, ref, findings=FINDINGS[2:])
    g = ask("qms-audit", ref, "report")
    hub.engine.claim(liam, g)
    hub.engine.decide(liam, g, "close")
    rec = hub.records.read(*ref.split("/"))
    assert rec["status"] == "closed" and not rec.get("returned_because")

    # a management review: its approval promises nothing about a return until it was sent back, prepared and held
    # again (approved at once, it is not written: tests/test_rules.py, an update that only clears changes nothing)
    def held(title):
        r = hub.create_record(rana, "ManagementReview", {
            "title": title, "period_from": "2026-01-01", "period_through": "2026-06-30",
            "inputs": [{"topic": "feedback", "summary": "Good."}],
            "outputs": [{"decision": "Hire a second auditor", "kind": "resources"}]})
        out = f"ManagementReview/{r['id']}"
        hub.update_record(rana, out, {"status": "held", "held_on": date.today().isoformat(),
                                      "attendees": ["rana", "noor"]})
        return out

    ref = held("Sent back once")
    g = ask("qms-management-review", ref, "approve")
    assert follows(g, "approve", "noor") == ["Move to Approved"]
    hub.engine.claim(noor, g)
    hub.engine.decide(noor, g, "return", "Say who the auditor reports to")
    hub.update_record(rana, ref, {"status": "held"})
    g = ask("qms-management-review", ref, "approve")
    assert follows(g, "approve", "noor") == [clear, "Move to Approved"]
    hub.engine.claim(noor, g)
    hub.engine.decide(noor, g, "approve")
    rec = hub.records.read(*ref.split("/"))
    assert rec["status"] == "approved" and rec["returned_because"] == ""


def test_cancelling_an_audit_on_its_page_stops_its_work(quality):
    hub = quality
    rana = M(hub, "rana")
    a = hub.create_record(rana, "Audit", {"title": "Purchasing", "scope": "Purchasing"})
    ref = f"Audit/{a['id']}"
    run = open_run(hub, "qms-audit", ref)
    with pytest.raises(Invalid):  # why, first
        hub.update_record(rana, ref, {"status": "cancelled"})
    hub.update_record(rana, ref, {"status": "cancelled", "cancel_reason": "Merged into the March audit"})
    assert hub.engine.run(run["id"])["status"] == "cancelled"
    with pytest.raises(Invalid, match="does not move"):  # only its workflow closes an audit
        hub.update_record(rana, f"Audit/{hub.create_record(rana, 'Audit', {'title': 'T', 'scope': 'S'})['id']}",
                          {"status": "closed"})


def test_closing_an_audit_plans_the_next_one_of_its_scope(quality):
    hub = quality
    liam = M(hub, "dr-liam")
    nxt = (date.today() + timedelta(days=365)).isoformat()
    ref = _audit(hub, next_audit=nxt)
    _report(hub, ref, findings=[])
    run = open_run(hub, "qms-audit", ref)
    g = item_for(hub, run, "report")
    hub.engine.claim(liam, g)
    hub.engine.decide(liam, g, "close")
    (n,) = [x for x in hub.records.search("Audit", limit=None) if x.get("previous") == ref]
    was = hub.records.read(*ref.split("/"))
    assert n["status"] == "planned" and n["planned"] == nxt and n["scope"] == was["scope"]
    assert n["criteria"] == was["criteria"] and n["auditee"] == "rana" and not n.get("findings")
    assert n["lead_auditor"] == "dr-liam"  # it keeps its lead, so preparing it goes to them by name
    nrun = open_run(hub, "qms-audit", f"Audit/{n['id']}")
    assert nrun["ctx"]["run"]["parent"] == run["id"]
    assert hub.engine.item(item_for(hub, nrun, "prepare"))["assignee"] == "dr-liam"
    # one audited against nothing named plans the next the same way
    a = hub.create_record(M(hub, "rana"), "Audit", {"title": "Purchasing", "scope": "Purchasing", "next_audit": nxt,
                                                    "lead_auditor": "dr-liam", "auditee": "rana"})
    ref = f"Audit/{a['id']}"
    hub.update_record(liam, ref, {"status": "in-progress"})
    _report(hub, ref, findings=[])
    g = item_for(hub, open_run(hub, "qms-audit", ref), "report")
    hub.engine.claim(liam, g)
    hub.engine.decide(liam, g, "close")
    (n,) = [x for x in hub.records.search("Audit", limit=None) if x.get("previous") == ref]
    assert n["status"] == "planned" and n["title"] == "Purchasing" and not n.get("criteria")


def test_a_capa_says_where_it_was_raised_from_only_when_it_was(quality):
    hub = quality
    rana = M(hub, "rana")
    plain = hub.create_record(rana, "CAPA", {"title": "T", "kind": "preventive", "problem": "P"})
    assert "source" not in plain or plain["source"] is None  # optional: CAPAs from before still valid
    dref = _doc(hub)
    c = hub.create_record(rana, "CAPA", {"title": "T", "kind": "corrective", "problem": "P", "source": dref})
    assert {"rel": "raised from", "ref": f"CAPA/{c['id']}"} in hub.linked(rana, dref)


# ------------------------------------------------------------------------------------------------ ManagementReview
def _closed_audit(hub):
    ref = _audit(hub)
    _report(hub, ref)
    g = item_for(hub, open_run(hub, "qms-audit", ref), "report")
    hub.engine.claim(M(hub, "dr-liam"), g)
    hub.engine.decide(M(hub, "dr-liam"), g, "close")
    return ref


def _figures(rec):
    return {f["measure"]: f["count"] for f in rec.get("figures") or []}


def test_a_management_review_counts_its_period_is_held_and_approved_by_top_management(quality):
    hub = quality
    rana, noor = M(hub, "rana"), M(hub, "noor")
    _closed_audit(hub)  # one audit closed today: a major and a minor nonconformity, two CAPAs opened
    hub.create_record(rana, "CAPA", {"title": "T", "kind": "preventive", "problem": "P", "opened": "2020-01-01"})
    today = date.today()
    r = hub.create_record(rana, "ManagementReview", {
        "title": "Management review", "period_from": (today - timedelta(days=30)).isoformat(),
        "period_through": (today + timedelta(days=1)).isoformat()})
    ref = f"ManagementReview/{r['id']}"
    assert r["meta"]["key"].startswith("MR-")
    run = open_run(hub, "qms-management-review", ref)
    figures = _figures(hub.records.read(*ref.split("/")))  # counted as it starts
    assert figures["corrective actions opened in the period"] == 2
    assert figures["corrective actions opened in the period from an internal audit"] == 2
    assert figures["corrective actions open at the end of the period"] == 2
    assert figures["preventive actions opened in the period"] == 0  # opened in 2020
    assert figures["preventive actions open at the end of the period"] == 1
    assert figures["internal audits closed in the period"] == 1
    assert figures["major nonconformities found by the audits closed in the period"] == 1
    assert figures["minor nonconformities found by the audits closed in the period"] == 1
    assert figures["observations made by the audits closed in the period"] == 1
    with pytest.raises(Denied):  # the figures are counted, never typed
        hub.update_record(rana, ref, {"figures": [{"topic": "audits", "measure": "x", "count": 0}]})
    with pytest.raises(Invalid):  # held: its inputs, outputs, date and attendees first
        hub.update_record(rana, ref, {"status": "held", "held_on": today.isoformat(), "attendees": ["rana"]})
    hub.update_record(rana, ref, {
        "inputs": [{"topic": "audits", "summary": "One audit; two nonconformities, each a CAPA."},
                   {"topic": "corrective-action", "summary": "Two open."}],
        "outputs": [{"decision": "Retrain on document control", "kind": "improvement", "owner": "rana",
                     "due": (today + timedelta(days=60)).isoformat()}]})
    hub.update_record(rana, ref, {"status": "held", "held_on": today.isoformat(), "attendees": ["rana", "noor"]})
    assert step_state(hub, run, "prepare") == "done"
    g = item_for(hub, run, "approve")
    with pytest.raises(Denied):  # top management approves, and only a person signs
        hub.engine.claim(M(hub, "dr-liam"), g)
    hub.engine.claim(noor, g)
    hub.engine.decide(noor, g, "approve")
    rec = hub.records.read(*ref.split("/"))
    assert rec["status"] == "approved" and hub.engine.run(run["id"])["status"] == "completed"
    assert any(s["meaning"] == APPROVE and s["by"] == "noor" for s in hub.signatures(rana, ref))


def test_a_review_s_attendees_are_each_ticked_and_saving_keeps_every_one(quality, server):
    """A list of members (list = true) is a choice of several: the form ticks every one it holds, and saving keeps
    every one sent, on the edit form and on a move's screen alike (it once kept the last one). Recording it as held,
    "Held on" starts at the practice's today while the review holds none (it once started empty)."""
    hub = quality
    rana = M(hub, "rana")
    r = hub.create_record(rana, "ManagementReview", {
        "title": "Review", "period_from": "2026-01-01", "period_through": "2026-06-30",
        "inputs": [{"topic": "audits", "summary": "One audit."}],
        "outputs": [{"decision": "Retrain", "kind": "improvement", "owner": "rana", "due": "2027-01-01"}]})
    url = f"/records/ManagementReview/{r['id']}"
    tok = token(hub, "rana")

    def picked(page):  # who the attendees control holds: ticked chips, or picked in a list to pick several in
        ctl = page.split('name="attendees"', 1)[1].split("</fieldset>", 1)[0].split("</select>", 1)[0]
        assert "multiple" in ctl or 'type="checkbox"' in ctl, ctl[:300]
        return re.findall(r'value="([\w-]+)" (?:checked|selected)', ctl)
    assert picked(call(server, "GET", f"{url}?edit=1", tok)[1]) == []
    code, _ = call(server, "POST", f"{url}/edit", tok,
                   form=[("attendees", ""), ("attendees", "rana"), ("attendees", "noor"), ("attendees", "dr-liam")])
    assert code == 303 and hub.records.read("ManagementReview", r["id"])["attendees"] == ["rana", "noor", "dr-liam"]
    assert sorted(picked(call(server, "GET", f"{url}?edit=1", tok)[1])) == ["dr-liam", "noor", "rana"]
    code, _ = call(server, "POST", f"{url}/edit", tok, form=[("attendees", ""), ("attendees", "noor")])
    assert code == 303 and hub.records.read("ManagementReview", r["id"])["attendees"] == ["noor"]  # unticked: gone
    screen = call(server, "GET", f"{url}/move?to=held", tok)[1]
    assert picked(screen) == ["noor"]
    held_on = re.search(r'<input type="date" name="held_on"[^>]*>', screen).group(0)
    assert f'value="{hub.engine.now().date().isoformat()}"' in held_on, held_on  # starts at the practice's today
    assert not hub.records.read("ManagementReview", r["id"]).get("held_on")      # which the screen alone shows
    who = re.findall(r'name="(assign:[^"]+)"', screen)  # the approval goes to a person, chosen here
    code, _ = call(server, "POST", f"{url}/move", tok, form=[
        ("to", "held"), ("_screen", "1"), ("held_on", "2026-07-02"), ("attendees", ""), ("attendees", "rana"),
        ("attendees", "noor"), *[(n, "noor") for n in who]])
    rec = hub.records.read("ManagementReview", r["id"])
    assert code == 303 and rec["status"] == "held" and rec["attendees"] == ["rana", "noor"]
    assert rec["held_on"] == "2026-07-02"  # the mover's to change: held another day, it says so
    r = hub.create_record(rana, "ManagementReview", {"title": "Held", "period_from": "2026-01-01",
                                                     "period_through": "2026-06-30", "held_on": "2026-06-30"})
    screen = call(server, "GET", f"/records/ManagementReview/{r['id']}/move?to=held", tok)[1]
    assert 'value="2026-06-30"' in re.search(r'<input type="date" name="held_on"[^>]*>', screen).group(0)  # its own


def test_a_capa_s_investigation_names_the_documents_it_affects_in_its_own_dialog(quality, server):
    """The investigation's dialog asks which controlled documents the action changes, offering each one in use and
    ticking those the CAPA names already: every one ticked is named on the CAPA, and each in force is opened for
    revision as the plan is agreed (it once asked for the root cause and the plan only, so a document had to be named
    by editing the CAPA first)."""
    hub = quality
    rana = M(hub, "rana")
    sop = hub.records.search("Document", limit=None)[0]
    dref = f"Document/{sop['id']}"
    draft = f"Document/{hub.create_record(rana, 'Document', {'title': 'Cover rota'})['id']}"
    assert sop["status"] == "released"
    capa = hub.create_record(rana, "CAPA", {"title": "Missed callback", "kind": "corrective", "problem": "P",
                                            "documents": [draft]})
    ref = f"CAPA/{capa['id']}"
    iid = item_for(hub, open_run(hub, "qms-capa", ref), "investigate")
    tok = token(hub, "rana")
    code, page = call(server, "GET", f"/items/{iid}/answer", tok)
    assert code == 200 and "Documents affected" in page
    ctl = page.split('name="documents"', 1)[1].split("</fieldset>", 1)[0].split("</select>", 1)[0]
    assert 'type="checkbox"' in ctl or "multiple" in ctl, ctl[:300]
    assert re.findall(r'value="(Document/[\w-]+)" (?:checked|selected)', ctl) == [draft]  # the CAPA's, ticked
    assert f'value="{dref}"' in ctl and sop["title"] in ctl  # each one in use offered, by its title
    hub.engine.claim(rana, iid)
    code, _ = call(server, "POST", f"/items/{iid}/complete", tok, form=[
        ("_dialog", "1"), ("root_cause", "No cover named"), ("plan", "Name cover in the SOP"),
        ("documents", ""), ("documents", draft), ("documents", dref)])
    assert code == 303
    rec = hub.records.read("CAPA", capa["id"])
    assert rec["status"] == "actions" and rec["documents"] == [draft, dref]  # every one ticked, not the last
    assert hub.records.read("Document", sop["id"])["status"] == "draft"  # in force: opened for revision


def test_a_management_review_sent_back_is_prepared_again(quality):
    hub = quality
    rana, noor = M(hub, "rana"), M(hub, "noor")
    today = date.today().isoformat()
    first = hub.create_record(rana, "ManagementReview", {"title": "2025", "period_from": "2025-01-01",
                                                         "period_through": "2025-12-31"})
    r = hub.create_record(rana, "ManagementReview", {
        "title": "2026", "period_from": "2026-01-01", "period_through": "2026-12-31",
        "previous": f"ManagementReview/{first['id']}",
        "inputs": [{"topic": "feedback", "summary": "Good."}],
        "outputs": [{"decision": "Hire a second auditor", "kind": "resources"}]})
    ref = f"ManagementReview/{r['id']}"
    with refused("ends on or after"):
        hub.update_record(rana, ref, {"period_through": "2025-06-30"})
    hub.update_record(rana, ref, {"status": "held", "held_on": today, "attendees": ["rana", "noor"]})
    run = open_run(hub, "qms-management-review", ref)
    g = item_for(hub, run, "approve")
    hub.engine.claim(noor, g)
    hub.engine.decide(noor, g, "return", "Say who the auditor reports to")
    rec = hub.records.read(*ref.split("/"))
    assert rec["status"] == "preparing" and rec["returned_because"] == "Say who the auditor reports to"
    again = open_run(hub, "qms-management-review", ref)
    assert again["ctx"]["run"]["previous"] == run["id"] and step_state(hub, again, "prepare") == "active"
    assert _figures(rec)[f"actions decided by the previous review ({first['meta']['key']})"] == 0


def test_review_figures_count_only_the_types_the_practice_has(quality, monkeypatch):
    hub = quality
    rana = M(hub, "rana")
    today = date.today()
    r = hub.create_record(rana, "ManagementReview", {
        "title": "Review", "period_from": (today - timedelta(days=7)).isoformat(),
        "period_through": today.isoformat()})
    ref = f"ManagementReview/{r['id']}"
    run = open_run(hub, "qms-management-review", ref)
    act = hub.pack.actions["qms.review-figures"]
    me = hub.engine.automation_actor(run)
    # more types counted the same way when the practice has them (documents, here); one it lacks is passed over
    asked = {"count": [{"type": "Document", "topic": "changes"}, {"type": "Complaint", "topic": "complaints"}]}

    def documents():
        out = act(hub.engine, run, None, asked, me)
        rows = hub.records.read(*ref.split("/"))["figures"]
        assert out == {"figures": len(rows)} and not [x for x in rows if x["topic"] == "complaints"]
        return {x["measure"]: x["count"] for x in rows if x["topic"] == "changes"}

    was = documents()
    hub.create_record(rana, "Document", {"title": "Complaint handling"})  # not yet in force: dated the day it was made
    now = documents()
    assert now["controlled documents in the period"] == was["controlled documents in the period"] + 1
    assert now["controlled documents in the period, now: Draft"] == \
        was.get("controlled documents in the period, now: Draft", 0) + 1
    with pytest.raises(ValueError, match="not a topic"):
        act(hub.engine, run, None, {"count": [{"type": "Document", "topic": "paperwork"}]}, me)
    # a practice whose packs have neither CAPAs nor audits: nothing of them is counted, and nothing fails
    real = hub.record_type
    monkeypatch.setattr(hub, "record_type", lambda t: None if t in ("CAPA", "Audit") else real(t))
    act(hub.engine, run, None, {}, me)
    assert hub.records.read(*ref.split("/")).get("figures") == []


QMS_FIGURES = [f"{kind} actions {what}" for kind in ("corrective", "preventive") for what in (
    "opened in the period", "opened in the period from an internal audit", "closed in the period",
    "open at the end of the period")] + [
    "internal audits planned in the period", "internal audits closed in the period",
    *(f"{words} by the audits closed in the period" for words in (
        "major nonconformities found", "minor nonconformities found", "observations made",
        "opportunities for improvement found"))]


def test_a_practice_names_more_records_its_reviews_count_and_one_that_names_none_gets_the_same_figures(quality,
                                                                                                    monkeypatch):
    """``[[practice.qms.review_figures]]`` in a practice's pack (qms 8): each more type its reviews count, under a topic
    of the figures, in its own words, by the date field it names (a record without that date is not counted), and by
    the choice fields it names (by default, the state each is in now). A type the practice lacks is passed over, and a
    setting that cannot be counted says why. A practice that names none gets qms's own figures, as before."""
    hub = quality
    rana = M(hub, "rana")
    today = date.today()
    r = hub.create_record(rana, "ManagementReview", {
        "title": "Review", "period_from": (today - timedelta(days=7)).isoformat(), "period_through": today.isoformat()})
    ref = f"ManagementReview/{r['id']}"
    run = open_run(hub, "qms-management-review", ref)
    act, me = hub.pack.actions["qms.review-figures"], hub.engine.automation_actor(run)
    dated = hub.create_record(rana, "CAPA", {"title": "A", "kind": "corrective", "problem": "P",
                                             "opened": today.isoformat()})
    hub.create_record(rana, "CAPA", {"title": "B", "kind": "preventive", "problem": "P"})  # undated: made today
    hub.create_record(rana, "CAPA", {"title": "C", "kind": "preventive", "problem": "P", "opened": "2020-01-01"})

    def counted(setting=None):
        practice = {k: v for k, v in hub.db.get_setting("practice").items() if k != "qms"}
        hub.db.set_setting("practice", {**practice, **({"qms": setting} if setting is not None else {})})
        out = act(hub.engine, run, None, {}, me)
        rows = hub.records.read(*ref.split("/"))["figures"]
        assert out == {"figures": len(rows)}
        return rows

    assert "qms" not in hub.practice  # the clinic's pack names none: qms's own figures, and only those
    plain = counted()
    assert [x["measure"] for x in plain] == QMS_FIGURES and counted({}) == plain == counted({"review_figures": []})
    state = hub.records.read("CAPA", dated["id"])["status"]
    said = hub.record_type("CAPA").state_label(state)  # its state in its words, as its page shows it: "Open"
    assert said != state
    rows = counted({"review_figures": [
        {"type": "CAPA", "topic": "corrective-action", "measure": "actions dated", "date": "opened",
         "by": ["kind", "status"]},
        {"type": "CAPA", "topic": "other", "measure": "corrective and preventive actions"},
        {"type": "Complaint", "topic": "complaints"}]})  # not a type of this practice's: passed over
    assert rows[:len(plain)] == plain  # qms's own first, unchanged
    assert rows[len(plain):] == [
        {"topic": "corrective-action", "measure": "actions dated in the period", "count": 1},  # A: B has no date
        {"topic": "corrective-action", "measure": "actions dated in the period, kind: corrective", "count": 1},
        {"topic": "corrective-action", "measure": f"actions dated in the period, now: {said}", "count": 1},
        # its own date (opened), else the day it was made: A and B, not C (opened in 2020); by its state
        {"topic": "other", "measure": "corrective and preventive actions in the period", "count": 2},
        {"topic": "other", "measure": f"corrective and preventive actions in the period, now: {said}", "count": 2}]
    # a state the type gives its own words is counted in them, never by its code
    words = schema.RecordType.state_label
    monkeypatch.setattr(schema.RecordType, "state_label",
                        lambda self, st: "Raised, not yet looked into" if st == state else words(self, st))
    assert counted({"review_figures": [{"type": "CAPA", "topic": "other", "measure": "actions"}]})[len(plain):] == [
        {"topic": "other", "measure": "actions in the period", "count": 2},
        {"topic": "other", "measure": "actions in the period, now: Raised, not yet looked into", "count": 2}]
    monkeypatch.undo()
    for bad, said in (({"type": "CAPA", "topic": "paperwork"}, "'paperwork' is not a topic"),
                      ({"type": "CAPA", "topic": "other", "date": "title"}, "CAPA has no date field 'title'"),
                      ({"type": "CAPA", "topic": "other", "by": ["title"]}, "CAPA has no choice field 'title'"),
                      ({"type": "CAPA", "topic": "other", "by": "kind"}, "by is a list of the choice fields"),
                      ({"type": "CAPA", "topic": "other", "where": "x"}, "where is not one of type, topic"),
                      ({"topic": "other"}, "each one names a type")):
        with pytest.raises(ValueError, match=r"\[\[practice\.qms\.review_figures\]\]") as exc:
            counted({"review_figures": [bad]})
        assert said in str(exc.value), str(exc.value)


# ------------------------------------------------------------------------------------- the inputs every review covers
def _names_inputs(hub, named):
    """The practice names the inputs every management review covers ([practice.qms] review_inputs_required), or, for
    None, names none."""
    practice = {k: v for k, v in hub.db.get_setting("practice").items() if k != "qms"}
    hub.db.set_setting("practice", {**practice, **({"qms": {"review_inputs_required": named}} if named else {})})


def _review(hub, **more):
    r = hub.create_record(M(hub, "rana"), "ManagementReview", {
        "title": "Review", "period_from": "2026-01-01", "period_through": date.today().isoformat(),
        "outputs": [{"decision": "Retrain", "kind": "improvement", "owner": "rana", "due": "2027-01-01"}], **more})
    return f"ManagementReview/{r['id']}"


def _hold(hub, ref):
    return hub.update_record(M(hub, "rana"), ref, {"status": "held", "held_on": date.today().isoformat(),
                                                   "attendees": ["rana", "noor"]})


def _inputs(hub, ref):
    return [(x["topic"], x.get("summary")) for x in hub.records.read(*ref.split("/")).get("inputs") or []]


def test_a_review_starts_with_the_inputs_the_practice_names_and_is_not_held_until_each_says_what_it_showed(
        quality, server):
    """``review_inputs_required`` in ``[practice.qms]`` (qms 9) names the inputs every management review covers, as
    ISO 13485 5.6.2 lists them. A review being prepared starts with a row for each, what it showed left to write; it
    is not recorded as held while one has no row, or says nothing, and the refusal names each, in words, on the
    move's screen too. Each written, it is held."""
    hub = quality
    rana = M(hub, "rana")
    _names_inputs(hub, ["feedback", "complaints", "audits"])
    ref = _review(hub)
    run = open_run(hub, "qms-management-review", ref)
    assert _inputs(hub, ref) == [("feedback", None), ("complaints", None), ("audits", None)]
    said = ("to move a management review to approval: each input the review covers says what it showed (not yet: "
            "Feedback, Complaint handling, Audits)")
    with refused(said):
        _hold(hub, ref)
    tok, url = token(hub, "rana"), f"/records/{ref}"
    who = re.findall(r'name="(assign:[^"]+)"', call(server, "GET", f"{url}/move?to=held", tok)[1])
    code, page = call(server, "POST", f"{url}/move", tok, form=[
        ("to", "held"), ("_screen", "1"), ("held_on", date.today().isoformat()), ("attendees", "rana"),
        ("attendees", "noor"), *[(n, "noor") for n in who]])
    assert code != 303 and "not yet: Feedback, Complaint handling, Audits" in page, code
    audits = {"topic": "audits", "summary": "One audit closed; a major and a minor nonconformity, each a CAPA."}
    hub.update_record(rana, ref, {"inputs": [audits]})  # the others taken out: no row is no better
    with refused("each input the review covers says what it showed (not yet: Feedback, Complaint handling)"):
        _hold(hub, ref)
    feedback = {"topic": "feedback", "summary": "Twelve customer surveys returned; all satisfied or better."}
    hub.update_record(rana, ref, {"inputs": [audits, feedback, {"topic": "complaints", "summary": "  "},
                                             {"topic": "other", "summary": "A second supplier for housings."}]})
    with refused("(not yet: Complaint handling)"):  # spaces say nothing
        _hold(hub, ref)
    hub.update_record(rana, ref, {"inputs": [audits, feedback, {"topic": "complaints", "summary": "None received."}]})
    assert _hold(hub, ref)["status"] == "held" and step_state(hub, run, "prepare") == "done"


def test_a_review_is_laid_out_only_with_the_inputs_it_has_no_row_for(quality):
    """A review made with some inputs written keeps them, and gets a row only for each named input it has none for."""
    hub = quality
    _names_inputs(hub, ["feedback", "complaints", "audits"])
    ref = _review(hub, inputs=[{"topic": "complaints", "summary": "Two received, both closed."}])
    assert _inputs(hub, ref) == [("complaints", "Two received, both closed."), ("feedback", None), ("audits", None)]
    run = open_run(hub, "qms-management-review", ref)
    act = hub.pack.actions["qms.review-inputs"]
    assert act(hub.engine, run, None, {}, hub.engine.automation_actor(run)) == {"inputs": 0}  # nothing more to lay out
    assert len(_inputs(hub, ref)) == 3


def test_a_practice_that_names_no_inputs_gets_none_laid_out_and_holds_a_review_to_the_rows_it_wrote(quality):
    """A practice that names none (the clinic's pack) gets no rows laid out, and its review is held as before: once it
    has inputs, each saying what it showed. What a row showed may wait while the review is prepared."""
    hub = quality
    rana = M(hub, "rana")
    assert "qms" not in hub.practice
    ref = _review(hub)
    assert _inputs(hub, ref) == []
    with refused("to move a management review to approval, fill in Inputs reviewed"):
        _hold(hub, ref)
    hub.update_record(rana, ref, {"inputs": [{"topic": "audits"}]})
    with refused("each input the review covers says what it showed (not yet: Audits)"):
        _hold(hub, ref)
    hub.update_record(rana, ref, {"inputs": [{"topic": "audits", "summary": "One audit."}]})
    assert _hold(hub, ref)["status"] == "held"


def test_inputs_named_that_are_not_a_review_s_topics_say_so_and_the_review_is_not_held(quality):
    """A setting that names what is not a topic of a review's inputs says so where it is read: the review is not held
    unchecked."""
    hub = quality
    ref = _review(hub, inputs=[{"topic": "feedback", "summary": "Good."}])
    _names_inputs(hub, ["feedback", "complaint-handling"])
    with refused("[practice.qms] review_inputs_required: 'complaint-handling' is not a topic of a review's inputs"):
        _hold(hub, ref)
    _names_inputs(hub, "feedback")
    with refused("[practice.qms] review_inputs_required is a list of the topics every review covers"):
        _hold(hub, ref)


# ------------------------------------------------------------------------------------------------ views
def test_the_audits_view_shows_open_audits_their_findings_and_the_reviews(quality):
    from nova import views
    hub = quality
    rana = M(hub, "rana")
    open_ref = _audit(hub)
    _report(hub, open_ref)  # reporting: four findings, two of them nonconformities
    hub.create_record(rana, "ManagementReview", {"title": "Review", "period_from": "2026-01-01",
                                                 "period_through": "2026-06-30"})
    got = {w["title"]: w for w in views.compute(hub, rana, hub.view("qms-audits"))}
    assert not [t for t, w in got.items() if w.get("note")], {t: w["note"] for t, w in got.items()}
    assert got["Findings in open audits"]["number"] == 4 and got["Nonconformities in open audits"]["number"] == 2
    hub.create_record(rana, "Audit", {"title": "Purchasing", "scope": "Purchasing", "lead_auditor": "dr-liam"})
    got = {w["title"]: w for w in views.compute(hub, rana, hub.view("qms-audits"))}
    board = got["Planned and open audits"]["groups"]
    assert {k: len(v) for k, v in board.items()} == {"planned": 1, "reporting": 1}
    assert got["Audit work open"]["total"] == 2  # preparing the one, signing the other's report
    assert got["Management reviews"]["total"] == 1
    capas = {w["title"]: w for w in views.compute(hub, rana, hub.view("qms-capas"))}
    assert capas["Raised from another record"]["total"] == 0
    for g in [i for i in hub.db.items.find({"step_id": "report", "status": {"$in": ["open", "claimed"]}})]:
        hub.engine.claim(M(hub, "dr-liam"), g["id"])
        hub.engine.decide(M(hub, "dr-liam"), g["id"], "close")
    capas = {w["title"]: w for w in views.compute(hub, rana, hub.view("qms-capas"))}
    assert capas["Raised from another record"]["total"] == 2
