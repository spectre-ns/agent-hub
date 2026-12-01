"""The projects module, installed in a practice that is not a clinic: the accounting firm of tests/packs/accounting.
Projects keyed by a code (WEB-1, OPS-1), issues that walk the workflow their project chooses, components, releases
signed by the project lead, work logs, the daily due sweep and the demo. Issues walk a simple workflow or one with a
review; each project picks."""

from pathlib import Path

import html
import json
import re
import threading
import urllib.parse
from http.server import ThreadingHTTPServer

import pytest

from conftest import item_for, snapshot_hub
from nova import mcp
from nova import views as viewmod
from nova.hub import Denied, Invalid, member_ref
from nova.web.server import App, make_handler
from test_web import call, token

ROOT = Path(__file__).parent.parent
PACK = str(Path(__file__).parent / "packs" / "accounting")
INSTALLER = {"id": "installer", "kind": "installer", "name": "Installer", "status": "active"}
RELEASED = "I release this version: nothing open is left in it"


@pytest.fixture
def firm(monkeypatch):
    """The accounting firm with projects. Lee leads and works; Kim and Ana work issues; Pat holds no project role."""
    monkeypatch.setenv("NOVA_SECRET", "test-secret")

    def build(h):
        h.install(PACK)
        h.install_module(INSTALLER, "projects")
        lee = h.member("lee")
        for mid, name in (("ana", "Ana Roy"), ("pat", "Pat Doyle")):
            h._create_member(lee, {"id": mid, "kind": "person", "name": name, "roles": []})
        h.authz.write([("role:project-lead", "assignee", member_ref("lee")),
                       ("role:project-member", "assignee", member_ref("lee")),
                       ("role:project-member", "assignee", member_ref("kim")),
                       ("role:project-member", "assignee", member_ref("ana"))])
    return snapshot_hub("projects:firm", PACK, build, modules=["projects"])


def today(h):
    return h.engine.now().date().isoformat()


def project(h, who, code, flow="projects-simple", **more):
    return f"Project/{h.create_record(who, 'Project', {'name': f'Project {code}', 'code': code, 'workflow': flow, **more})['id']}"


def issue(h, who, proj, title="Checkout", kind="Story", **more):
    return f"{kind}/{h.create_record(who, kind, {'title': title, 'project': {'reference': proj}, **more})['id']}"


def run_of(h, ref):
    return next(r for r in h.engine.runs(record=ref) if r["status"] == "running")


def do(h, who, ref, step, outcome, **answer):
    """The issue's open work done as ``who`` would on its page; ``assign`` is who does the work it sets going."""
    assign = answer.pop("assign", None)
    return h.engine.complete(who, item_for(h, run_of(h, ref), step), {"outcome": outcome, **answer},
                             assign=assign, assign_required=assign is not None)


def refused(fn, exc=Invalid):
    """What the problems said when ``fn`` is refused (``Invalid.problems``, else the one message)."""
    with pytest.raises(exc) as e:
        fn()
    return getattr(e.value, "problems", None) or [str(e.value)]


def state(h, ref):
    return h.read_record(h.member("lee"), ref)["status"]


def open_work(h, ref):
    """(step, assignee, role) of the work open on the issue now."""
    row = h.db.items.find_one({"run_id": run_of(h, ref)["id"], "status": {"$in": ["open", "claimed"]},
                               "kind": {"$ne": "notice"}})
    return row["step_id"], row["assignee"], row["role"]


def test_its_types_family_and_fields(firm):
    rts = firm.record_types()
    assert {"Project", "Issue", "Epic", "Story", "Bug", "ProjectTask", "Subtask", "Component", "Release",
            "WorkLog"} <= set(rts)
    assert rts["Issue"].abstract and rts["ProjectTask"].label == "Task" and rts["ProjectTask"].plural == "Tasks"
    assert all(rts[t].ancestors[0] == "Issue" for t in ("Epic", "Story", "Bug", "ProjectTask", "Subtask"))
    assert rts["Project"].key == "PRJ" and rts["Component"].key == "COMP" and rts["Release"].key == "RLS"
    assert rts["WorkLog"].key == "WLOG" and rts["WorkLog"].part_of["field"] == "issue"
    assert rts["Issue"].key_from["field"] == "project" and rts["Story"].key == ""  # shared: set by none under it
    assert rts["Project"].field("code").get("key_code")
    assert rts["Project"].field("workflow")["choices"] == ["projects-simple", "projects-review"]
    assert rts["Issue"].workflow["from"] == "project.workflow"
    assignee = rts["Issue"].field("assignee")  # a member who holds project-member: a person or an agent
    assert (assignee["type"], assignee["roles"], assignee["agents"]) == ("member", ["project-member"], True)
    for name in ("estimate", "logged"):
        assert rts["Issue"].field(name)["type"] == "decimal" and rts["Issue"].field(name)["scale"] == 2
    assert rts["Issue"].field("logged")["by"] == "workflow"  # only the log-hours workflow writes it
    assert rts["Issue"].parent == "parent" and all(rts[t].parent == "parent" for t in (
        "Epic", "Story", "Bug", "ProjectTask", "Subtask"))  # one tree of the family, each kind narrowing its parent field
    assert rts["Story"].field("parent")["target"] == ["Epic"] and not rts["Story"].field("parent").get("required")
    assert rts["Subtask"].field("parent")["required"] and rts["Subtask"].field("parent")["target"] == [
        "Story", "Bug", "ProjectTask"]
    assert {x["rel"] for x in rts["Issue"].links} == {"blocks", "relates-to", "duplicates"}
    assert all(x["to"] == ["*"] for x in rts["Issue"].links)
    lee = firm.member("lee")
    web = project(firm, lee, "WEB")
    with pytest.raises(Invalid):  # nothing is only an issue: it is an epic, a story, a bug, a task or a subtask
        firm.create_record(lee, "Issue", {"title": "Loose", "project": {"reference": web}})


def test_two_projects_are_keyed_by_their_own_code_and_walk_their_own_workflow(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web, ops = project(firm, lee, "WEB"), project(firm, lee, "OPS", "projects-review")
    a, b, c = issue(firm, lee, web, "One"), issue(firm, lee, web, "Two", kind="Bug"), issue(firm, lee, ops, "Three")
    assert [firm.key_of(r) for r in (a, b, c)] == ["WEB-1", "WEB-2", "OPS-1"]
    assert firm.find_key(lee, "web-2")["ref"] == b and firm.find_key(lee, "OPS-1")["ref"] == c
    assert firm.read_record(lee, a)["meta"]["workflow"] == "projects-simple"
    assert firm.read_record(lee, c)["meta"]["workflow"] == "projects-review"
    assert {run_of(firm, r)["workflow_id"] for r in (a, b)} == {"projects-simple"}
    assert run_of(firm, c)["workflow_id"] == "projects-review"
    assert {r["meta"]["key"] for r in firm.search_records(lee, "Issue", limit=None)} == {"WEB-1", "WEB-2", "OPS-1"}
    # walked differently: WEB's story is done by its assignee, OPS's goes through someone else's review first
    do(firm, kim, a, "begin", "started", assignee="kim")
    do(firm, kim, a, "work", "finished", note="Built it")
    assert state(firm, a) == "done"
    do(firm, kim, c, "begin", "started", assignee="kim")
    do(firm, kim, c, "work", "sent-for-review", assign={"projects-review/review": "lee"})
    assert state(firm, c) == "in-review"
    do(firm, lee, c, "review", "approved", comment="Read it")
    assert state(firm, c) == "done"
    # an epic of WEB is WEB-3: the family counts together, each code on its own
    assert firm.key_of(issue(firm, lee, web, "Roadmap", kind="Epic")) == "WEB-3"
    assert firm.key_of(issue(firm, lee, ops, "More", kind="ProjectTask")) == "OPS-2"


def test_the_simple_workflow_walks_to_each_of_its_ends(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    # raised with nobody to do it: it waits for anyone who holds the role; with an assignee, for that person
    free, owned = issue(firm, lee, web, "Free"), issue(firm, lee, web, "Owned", assignee="kim")
    assert open_work(firm, free) == ("begin", None, "project-member")
    assert open_work(firm, owned) == ("begin", "kim", "project-member")
    assert state(firm, free) == "todo"
    # the work goes to a named person: picked, and required
    assert refused(lambda: do(firm, kim, free, "begin", "started")) == ["Who does it is required"]
    do(firm, kim, free, "begin", "started", assignee="ana")
    assert open_work(firm, free) == ("work", "ana", "project-member") and firm.read_record(lee, free)["assignee"] == "ana"
    do(firm, kim, owned, "begin", "started")  # an assignee it has: that person, unless another is named
    assert open_work(firm, owned) == ("work", "kim", "project-member")
    # stop progress goes back to To do, for its assignee again
    do(firm, kim, owned, "work", "stopped")
    assert state(firm, owned) == "todo" and open_work(firm, owned) == ("begin", "kim", "project-member")
    do(firm, kim, owned, "begin", "started")
    do(firm, kim, owned, "work", "finished", note="Done")
    assert state(firm, owned) == "done" and firm.engine.run(run_of_done(firm, owned))["status"] == "completed"
    # won't do, from To do and from In progress, says why
    assert refused(lambda: do(firm, firm.member("ana"), free, "work", "abandoned-work")) == [
        "Why it will not be done is required"]
    do(firm, firm.member("ana"), free, "work", "abandoned-work", reason="Not needed any more")
    assert state(firm, free) == "wont-do"
    early = issue(firm, lee, web, "Early")
    do(firm, lee, early, "begin", "dropped", reason="Duplicate")
    assert state(firm, early) == "wont-do"
    for ref in (owned, free, early):  # both ends end the run, and nothing is left to do
        assert not [r for r in firm.engine.runs(record=ref) if r["status"] == "running"]
    with pytest.raises(Invalid, match="a story does not move from done to to do"):  # no way by hand back out of Done
        firm.move_record(lee, owned, "todo")


def run_of_done(h, ref):
    return next(r for r in h.engine.runs(record=ref) if r["status"] == "completed")["id"]


def test_the_review_workflow_is_done_by_someone_other_than_whoever_did_the_work(firm):
    lee, kim, ana = firm.member("lee"), firm.member("kim"), firm.member("ana")
    ops = project(firm, lee, "OPS", "projects-review")
    a = issue(firm, lee, ops, "Order shelving", assignee="kim")
    do(firm, kim, a, "begin", "started")
    # In review is picked where it is sent: required, and never the one who did the work
    assert refused(lambda: firm.engine.complete(kim, item_for(firm, run_of(firm, a), "work"),
                                                {"outcome": "sent-for-review"}, assign_required=True)) == [
        "choose who does “Review the work”"]
    need = firm.engine.assignments_needed(run_of(firm, a), firm.engine.step_of(
        firm.engine.item(item_for(firm, run_of(firm, a), "work")))[2], "sent-for-review", kim)
    assert [p["id"] for p in need[0]["people"]] == ["ana", "lee"]
    assert need[0]["barred"] == [{"id": "kim", "name": "Kim Doucette",
                                  "why": "whoever did 'Do the work' does not also do this"}]
    do(firm, kim, a, "work", "sent-for-review", note="Ordered", assign={"projects-review/review": "ana"})
    assert state(firm, a) == "in-review" and open_work(firm, a) == ("review", "ana", "project-member")
    with pytest.raises(Denied, match="may not take 'Review the work': it is assigned to someone else"):
        do(firm, kim, a, "review", "approved")
    # sent back, it is its assignee's again; reviewed again by someone else, it is done
    do(firm, ana, a, "review", "sent-back", comment="The second shelf is missing")
    assert state(firm, a) == "in-progress" and open_work(firm, a) == ("work", "kim", "project-member")
    do(firm, kim, a, "work", "sent-for-review", assign={"projects-review/review": "lee"}, note="Both shelves")
    do(firm, lee, a, "review", "approved", comment="Both are there")
    assert state(firm, a) == "done" and not [r for r in firm.engine.runs(record=a) if r["status"] == "running"]
    # and it ends as Won't do from To do or In progress too
    b, c = issue(firm, lee, ops, "B"), issue(firm, lee, ops, "C", assignee="kim")
    do(firm, lee, b, "begin", "dropped", reason="Not needed")
    do(firm, kim, c, "begin", "started")
    do(firm, kim, c, "work", "abandoned-work", reason="Bought it instead")
    assert (state(firm, b), state(firm, c)) == ("wont-do", "wont-do")


def test_an_issue_moved_to_another_project_is_rekeyed_handed_over_and_found_by_its_old_key(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web, ops = project(firm, lee, "WEB"), project(firm, lee, "OPS", "projects-review")
    a = issue(firm, lee, web, "Alpha")
    do(firm, kim, a, "begin", "started", assignee="kim")
    assert firm.key_of(a) == "WEB-1"
    firm.update_record(lee, a, {"project": {"reference": ops}})
    rec = firm.read_record(lee, a)
    assert (rec["meta"]["key"], rec["meta"]["workflow"], rec["status"]) == ("OPS-1", "projects-review", "in-progress")
    assert firm.find_key(lee, "WEB-1") == {"key": "OPS-1", "ref": a, "was": "WEB-1"}  # its old key still finds it
    assert firm.find_key(lee, "OPS-1")["ref"] == a
    (rekeyed,) = firm.db.events.find({"action": "record.rekeyed", "subject": a})
    assert (rekeyed["data"]["from_key"], rekeyed["data"]["key"]) == ("WEB-1", "OPS-1")
    (handed,) = firm.db.events.find({"action": "record.handed_over", "subject": a})
    assert (handed["data"]["from"], handed["data"]["to"]) == ("projects-simple", "projects-review")
    runs = {r["workflow_id"]: r["status"] for r in firm.engine.runs(record=a)}
    assert runs == {"projects-simple": "cancelled", "projects-review": "running"}  # the old run stopped, a new one runs
    assert open_work(firm, a) == ("work", "kim", "project-member")  # in progress, where it was, for its assignee
    # it now walks the review workflow
    do(firm, kim, a, "work", "sent-for-review", assign={"projects-review/review": "lee"})
    assert state(firm, a) == "in-review"
    with pytest.raises(Invalid, match="has no “In review” state, where this story is now"):
        firm.update_record(lee, a, {"project": {"reference": web}})  # the simple workflow has no review: refused
    assert firm.key_of(a) == "OPS-1" and firm.track.verify()["ok"]
    # a project that switches its workflow hands over the issues it holds, from where each is
    b = issue(firm, lee, web, "Beta")
    do(firm, kim, b, "begin", "started", assignee="kim")
    firm.update_record(lee, web, {"workflow": "projects-review"})
    assert firm.read_record(lee, b)["meta"]["workflow"] == "projects-review"
    assert run_of(firm, b)["workflow_id"] == "projects-review" and open_work(firm, b)[0] == "work"
    assert firm.key_of(b) == "WEB-2", "the project did not change, so the key did not"


def test_a_project_code_is_one_to_eight_capitals_and_digits_and_stays_once_it_keys_an_issue(firm):
    lee = firm.member("lee")
    for bad in ("web", "1AB", "WEB-1", "TOOLONG123"):
        assert refused(lambda: project(firm, lee, bad)) == [
            f"Code: one to eight capital letters and digits, starting with a letter (WEB, OPS2), not {bad!r}"]
    web = project(firm, lee, "WEB")
    assert refused(lambda: project(firm, lee, "WEB")) == ["Code: the project Project WEB already has the code WEB"]
    firm.update_record(lee, web, {"code": "SITE"})  # nothing is keyed by it yet
    issue(firm, lee, web)
    assert refused(lambda: firm.update_record(lee, web, {"code": "WEB"})) == [
        "Code: records are keyed SITE (SITE-1, SITE-2...), so it stays SITE"]
    assert refused(lambda: project(firm, lee, "ABC", "projects-fancy")) == [  # one of the two it offers
        "Project: Workflow: 'projects-fancy' is not one of projects-simple, projects-review"]


def test_what_each_kind_of_issue_may_be_part_of_and_who_may_be_picked(firm):
    lee = firm.member("lee")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Epic", kind="Epic")
    story = issue(firm, lee, web, "Story", kind="Story", parent={"reference": epic})
    bug = issue(firm, lee, web, "Bug", kind="Bug")
    assert refused(lambda: issue(firm, lee, web, "Step", kind="Subtask")) == ["Subtask: Parent is required"]
    assert refused(lambda: issue(firm, lee, web, "Step", kind="Subtask", parent={"reference": epic})) == [
        f"Subtask: Parent: {epic} is not a Story or Bug or ProjectTask"]  # never part of an epic
    issue(firm, lee, web, "Step", kind="Subtask", parent={"reference": bug})
    assert refused(lambda: issue(firm, lee, web, "Other", kind="Story", parent={"reference": bug})) == [
        f"Story: Parent: {bug} is not a Epic"]  # a story is part of an epic
    assert firm.read_record(lee, story)["parent"]["reference"] == epic
    assert refused(lambda: issue(firm, lee, web, "Pat's", assignee="pat")) == [  # Pat holds no project role
        "Assignee: only someone who is a project member may be chosen"]
    assert refused(lambda: issue(firm, lee, web, "Urgent", priority="now")) == [
        "Story: Priority: 'now' is not one of lowest, low, medium, high, highest"]


def test_grants_everyone_reads_a_member_works_issues_and_a_lead_keeps_projects(firm):
    lee, ana, pat = firm.member("lee"), firm.member("ana"), firm.member("pat")
    web = project(firm, lee, "WEB")
    a = issue(firm, lee, web, "Alpha")
    comp = f"Component/{firm.create_record(lee, 'Component', {'project': {'reference': web}, 'name': 'Checkout'})['id']}"
    for who in (ana, pat):  # everyone reads projects and issues
        assert firm.read_record(who, web)["code"] == "WEB" and firm.read_record(who, a)["title"] == "Alpha"
        assert firm.read_record(who, comp)["name"] == "Checkout"
    with pytest.raises(Denied):
        issue(firm, pat, web, "No role")
    mine = issue(firm, ana, web, "Ana's", kind="Bug")  # a member raises and works issues
    firm.update_record(ana, mine, {"priority": "high"})
    for what, make in (("Project", lambda: project(firm, ana, "ZZZ")),
                       ("Component", lambda: firm.create_record(ana, "Component", {
                           "project": {"reference": web}, "name": "Mine"})),
                       ("Release", lambda: firm.create_record(ana, "Release", {
                           "project": {"reference": web}, "name": "9.9"}))):
        with pytest.raises(Denied):  # projects, components and releases are the lead's
            make()
    with pytest.raises(Denied):
        firm.update_record(ana, web, {"name": "Taken over"})
    firm.update_record(lee, web, {"name": "Website"})


def test_a_release_is_refused_while_an_issue_naming_it_is_open_and_signed_by_the_project_lead(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    rel = f"Release/{firm.create_record(lee, 'Release', {'project': {'reference': web}, 'name': '2.0'})['id']}"
    a = issue(firm, lee, web, "Alpha", release={"reference": rel}, assignee="kim")
    b = issue(firm, lee, web, "Beta", release={"reference": rel}, assignee="kim")
    other = issue(firm, lee, web, "Gamma")  # names no release: not in the way
    assert firm.read_record(lee, rel)["status"] == "unreleased"
    why = ("to move a release to released: every issue that names it is done or won't do first")
    assert refused(lambda: firm.move_record(lee, rel, "released", signature=RELEASED), Denied) == [why]
    do(firm, kim, a, "begin", "started")
    do(firm, kim, a, "work", "finished", note="Done")
    assert refused(lambda: firm.move_record(lee, rel, "released", signature=RELEASED), Denied) == [why]  # Beta is open
    do(firm, kim, b, "begin", "dropped", reason="Not needed")  # closed as won't do counts as finished
    with pytest.raises(Denied):  # Kim is a project member, not a lead
        firm.move_record(kim, rel, "released", signature=RELEASED)
    with pytest.raises(Invalid):  # it is signed
        firm.move_record(lee, rel, "released")
    firm.move_record(lee, rel, "released", signature=RELEASED)
    rec = firm.read_record(lee, rel)
    assert (rec["status"], rec["released_by"], rec["released_on"]) == ("released", "lee", today(firm))
    assert [(g["meaning"], g["by"]) for g in firm.signatures(lee, rel)] == [(RELEASED, "lee")]
    with pytest.raises(Invalid):  # what was released stays as it was
        firm.update_record(lee, rel, {"name": "2.1"})
    assert state(firm, other) == "todo"


@pytest.mark.xfail(strict=True, reason="needs the core's decimal increment: record.update's increment takes a float "
                                       "or an int, so the step fails ('the amount for logged is not a number')")
def test_a_work_log_adds_its_hours_to_its_issue(firm):
    """Written as the plan intends (projects-log-hours increments the issue's Logged by the log's hours, exact to the
    hundredth). It fails until the core's increment takes a decimal: then this test passes, and the xfail goes."""
    lee = firm.member("lee")
    a = issue(firm, lee, project(firm, lee, "WEB"), "Alpha")
    for hours in ("1.50", "2.25"):
        firm.create_record(lee, "WorkLog", {"issue": {"reference": a}, "hours": hours, "on": today(firm), "who": "lee"})
    assert str(firm.read_record(lee, a)["logged"]) == "3.75"


def test_a_work_log_is_part_of_its_issue_and_keeps_its_hours_exactly(firm):
    lee = firm.member("lee")
    a = issue(firm, lee, project(firm, lee, "WEB"), "Alpha", estimate="4")
    assert str(firm.read_record(lee, a)["estimate"]) == "4.00"
    w = firm.create_record(lee, "WorkLog", {"issue": {"reference": a}, "hours": "1.5", "on": today(firm), "who": "lee",
                                            "note": "Wrote it"})
    assert str(w["hours"]) == "1.50" and w["meta"]["key"].startswith("WLOG-")
    assert [rt.id for rt in firm.part_types("Story")] == ["WorkLog"]
    parts, _ = firm.parts(lee, a)
    assert [r["id"] for r in parts["WorkLog"]] == [w["id"]]
    for bad in ("0", "-1", "lots"):
        with pytest.raises(Invalid):
            firm.create_record(lee, "WorkLog", {"issue": {"reference": a}, "hours": bad, "on": today(firm),
                                                "who": "lee"})
    with pytest.raises(Denied):  # logging hours is a member's
        firm.create_record(firm.member("pat"), "WorkLog", {"issue": {"reference": a}, "hours": "1",
                                                           "on": today(firm), "who": "pat"})
    assert refused(lambda: firm.update_record(lee, a, {"logged": "10"}), Denied) == [
        "Logged (hours) changes only through a workflow (it is not edited by hand)"]  # only the workflow writes the total


def test_an_open_issue_past_its_due_date_is_marked_by_the_daily_sweep(firm):
    from datetime import timedelta
    lee = firm.member("lee")
    web = project(firm, lee, "WEB")
    late = issue(firm, lee, web, "Late", due="2020-01-01", assignee="kim")
    soon = issue(firm, lee, web, "Soon", due="2999-01-01")
    undated = issue(firm, lee, web, "Undated")
    closed = issue(firm, lee, web, "Closed", due="2020-01-01")
    do(firm, lee, closed, "begin", "dropped", reason="Not needed")
    when = firm.engine.now().replace(hour=9, minute=0, second=0, microsecond=0)
    firm.engine.tick(when)
    assert firm.read_record(lee, late)["overdue_on"] == "2020-01-01"
    assert [firm.read_record(lee, r).get("overdue_on") for r in (soon, undated, closed)] == [None, None, None]
    assert state(firm, late) == "todo", "a sweep only marks: it never moves the issue"
    sweeps = lambda: [r for r in firm.engine.runs(record=late) if r["workflow_id"] == "projects-due"]  # noqa: E731
    assert len(sweeps()) == 1 and sweeps()[0]["status"] == "completed"
    firm.engine.tick(when)  # marked once for a due date: the same date is not marked again
    assert len(sweeps()) == 1
    firm.update_record(lee, late, {"due": "2020-02-01"})  # a new date that has passed is marked again
    firm.engine.tick(when + timedelta(days=1))
    assert firm.read_record(lee, late)["overdue_on"] == "2020-02-01" and len(sweeps()) == 2


def test_its_views_list_the_open_issues_and_the_releases_to_go(firm):
    lee = firm.member("lee")
    web = project(firm, lee, "WEB")
    issue(firm, lee, web, "Alpha", due="2020-01-01")
    b = issue(firm, lee, web, "Beta", kind="Bug")
    do(firm, lee, b, "begin", "dropped", reason="Not needed")
    rel = firm.create_record(lee, "Release", {"project": {"reference": web}, "name": "2.0"})
    widgets = viewmod.compute(firm, lee, firm.view("projects-issues"))
    board = next(w for w in widgets if w["kind"] == "board")
    assert board["counts"] == {"todo": 1, "wont-do": 1}
    assert next(w for w in widgets if w["title"] == "Open issues")["total"] == 1
    late = next(w for w in widgets if w["title"] == "Past their due date" and w["kind"] == "table")
    assert len(late["rows"]) == 1
    releases = next(w for w in viewmod.compute(firm, lee, firm.view("projects-releases")) if w["title"] == "Unreleased")
    assert [r["id"] for r in releases["rows"]] == [rel["id"]]


def test_its_mcp_server_makes_each_kind_of_issue_but_no_issue_that_is_only_an_issue(firm):
    names = {t["name"] for t in mcp.tools(firm, "projects", firm.member("lee"))}
    assert {"create_project", "create_epic", "create_story", "create_bug", "create_projecttask", "create_subtask",
            "create_release", "create_component", "create_worklog", "search_issue", "read_issue",
            "view_projects_issues"} <= names
    assert "create_issue" not in names and "update_issue" not in names


def test_the_demo_has_two_projects_on_different_workflows_issues_at_every_state_and_releases(firm):
    code = next(m for m in firm.pack.modules if m.id == "projects").module
    code.demo(firm)
    lee = firm.member("lee")
    projects = {r["code"]: r for r in firm.records.search("Project", limit=None)}
    assert {k: v["workflow"] for k, v in projects.items()} == {"WEB": "projects-simple", "OPS": "projects-review"}
    issues = firm.search_records(lee, "Issue", limit=None)
    assert {r["status"] for r in issues} == {"todo", "in-progress", "in-review", "done", "wont-do"}
    assert {r["meta"]["key"].split("-")[0] for r in issues} == {"WEB", "OPS"}
    assert {r["resourceType"] for r in issues} == {"Epic", "Story", "Bug", "ProjectTask", "Subtask"}
    assert [r for r in issues if r["status"] == "todo" and not r.get("assignee")]  # raised, nobody to do it yet
    assert len([r for r in issues if r.get("due", "9") < today(firm) and r["status"] not in ("done", "wont-do")]) == 1
    releases = {r["name"]: r["status"] for r in firm.records.search("Release", limit=None)}
    assert releases == {"1.0": "released", "2.0": "unreleased", "Spring": "unreleased"}
    assert len(firm.records.search("Component", limit=None)) == 3
    # each issue is keyed by its project's code and walked by its project's workflow, from where it is
    for r in issues:
        ref = f"{r['resourceType']}/{r['id']}"
        flow = projects[r["meta"]["key"].split("-")[0]]["workflow"]
        assert r["meta"]["workflow"] == flow
        if r["status"] in ("todo", "in-progress", "in-review"):
            assert run_of(firm, ref)["workflow_id"] == flow
    # nothing the demo did is stuck: no step failed and waits for someone to retry it
    assert [i["title"] for i in firm.db.items.find({"status": {"$in": ["open", "claimed"]}})
            if "failed" in (i.get("title") or "")] == []
    assert firm.track.verify()["ok"]
    assert code.summarize({"resourceType": "Bug", "title": "Alpha", "status": "todo"}) == "Bug: Alpha (todo)"


def test_it_names_no_practice_and_no_shared_pack_installs_it_by_default():
    mod = ROOT / "modules" / "projects"
    text = "\n".join(p.read_text() for p in mod.rglob("*") if p.is_file() and p.suffix in (".toml", ".py"))
    for word in ("patient", "diagnos", "physician", "Patient", "Practitioner", "Observation", "lighthouse", "Lighthouse",
                 "clinic", "Clinic", "accounting", "tax"):
        assert word not in text, word
    # optional: no shared pack installs it by default (a custom overlay names the modules its own practice runs)
    import tomllib
    for p in (ROOT / "packs").rglob("pack.toml"):
        doc = tomllib.loads(p.read_text())
        assert doc.get("base") or "projects" not in doc.get("modules", []), p


@pytest.fixture
def web(firm):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(firm, dev=False)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def test_subtasks_stories_and_epics_are_one_tree_that_runs_across_the_kinds(firm, web):
    lee = firm.member("lee")
    proj = project(firm, lee, "WEB")
    epic = issue(firm, lee, proj, "Checkout", kind="Epic")
    story = issue(firm, lee, proj, "Pay by card", kind="Story", parent={"reference": epic})
    step = issue(firm, lee, proj, "Validate the number", kind="Subtask", parent={"reference": story})
    lone = issue(firm, lee, proj, "Loose task", kind="ProjectTask")
    assert set(firm.tree_types("Subtask")) == {"Epic", "Story", "Bug", "ProjectTask", "Subtask"}
    assert [(d, r["title"]) for d, r in firm.tree(lee, "Epic")] == [
        (0, "Checkout"), (1, "Pay by card"), (2, "Validate the number"), (0, "Loose task")]
    assert [a["title"] for a in firm.ancestors(lee, step)] == ["Checkout", "Pay by card"]
    assert [k["title"] for k in firm.children(lee, epic)] == ["Pay by card"]
    assert [k["title"] for k in firm.children(lee, story)] == ["Validate the number"]
    assert firm.children(lee, step) == [] and firm.ancestors(lee, lone) == []
    tok = token(firm, "lee")
    code, page = call(web, "GET", f"/records/{epic}", tok)  # an epic's page lists what is under it, with its kind
    assert code == 200 and "Pay by card" in page and 'class="kind-badge">Story' in page
    assert "/records/Story/new?parent=" + urllib.parse.quote(epic) in page  # a story is added under an epic
    assert "/records/Subtask/new?parent=" not in page  # a subtask is part of a story, never of an epic
    code, page = call(web, "GET", f"/records/{story}", tok)
    assert "/records/Subtask/new?parent=" + urllib.parse.quote(story) in page and "Validate the number" in page
    crumbs = page.split('class="crumbs"', 1)[1].split("</nav>", 1)[0] if 'class="crumbs"' in page else page
    assert f"/records/{epic}" in crumbs  # the epic above it, by its own type's address
    code, page = call(web, "GET", f"/records/{step}", tok)
    assert f"/records/{epic}" in page and f"/records/{story}" in page  # both above the subtask
    assert "Pay by card" in page and "Checkout" in page
    code, form = call(web, "GET", f"/records/Subtask/new?parent={urllib.parse.quote(story)}", tok)
    assert code == 200 and f'value="{story}"' in form or story.split("/")[1] in form  # the parent is filled in


def _moves(page, ref):
    got = re.search(rf'data-card="{ref}" data-moves="([^"]*)"', page)
    return json.loads(html.unescape(got.group(1))) if got else None


def test_a_board_of_issues_offers_the_workflow_s_edges_as_the_dialogs_the_issue_page_opens(firm, web):
    """An issue is moved by its project's workflow: its card, dragged to the column an edge reaches, opens that edge's
    dialog (naming who does the work after, for a review the other members), and the move is made when it is sent."""
    lee, kim = firm.member("lee"), firm.member("kim")
    ops = project(firm, lee, "OPS", "projects-review")
    story = issue(firm, lee, ops, "Pay by card")
    tok = token(firm, "lee")
    code, board = call(web, "GET", "/views/projects-issues", tok)
    assert code == 200
    moves = _moves(board, story)
    assert set(moves) == {"in-progress", "wont-do"}  # the edges out of To do; a card is never offered where none leads
    assert moves["in-progress"]["how"] == "screen" and moves["in-progress"]["label"] == "Start progress…"
    href = moves["in-progress"]["href"]
    assert href.startswith(f"/items/{open_item(firm, story)}/answer?outcome=started&_back=")
    code, dialog = call(web, "GET", href, tok)
    assert code == 200 and 'name="assignee"' in dialog  # who does it: the person picker the page's dialog has
    assert state(firm, story) == "todo"
    code, _ = call(web, "POST", f"/items/{open_item(firm, story)}/complete", tok,
                   form={"outcome": "started", "assignee": "kim", "_dialog": "1", "_back": "/views/projects-issues"})
    assert state(firm, story) == "in-progress"
    assert _moves(call(web, "GET", "/views/projects-issues", tok)[1], story) is None  # Kim holds the work now, not Lee
    after = _moves(call(web, "GET", "/views/projects-issues", token(firm, "kim"))[1], story)
    assert "in-review" in after and after["in-review"]["href"].split("?")[0].endswith("/answer")
    code, send = call(web, "GET", after["in-review"]["href"], token(firm, "kim"))  # sending it on names its reviewer
    assert code == 200 and 'name="assign:projects-review/review"' in send
    # whoever the step is not for is offered no edge: Pat holds no project role
    assert _moves(call(web, "GET", "/views/projects-issues", token(firm, "pat"))[1], story) is None


def open_item(h, ref):
    return h.db.items.find_one({"run_id": run_of(h, ref)["id"], "status": {"$in": ["open", "claimed"]}})["id"]
