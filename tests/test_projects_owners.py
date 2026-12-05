"""The project-management module's upgrade from the module it was (projects): an old issue's Project and Parent move into
its owner, a story under no epic goes in the project's Unplanned epic, an issue under a kind that cannot own it goes to
the nearest one that can (said on its History), and a component, release, sprint and work log are owned by what they named.
The old records are written as the old version stored them, straight into the store."""
import pytest

from test_projects import firm, INSTALLER, plan_of, project, state  # noqa: F401 - the firm fixture
from nova import schema
import test_projects


def old(h, rtype, data, key=None):
    """A record as the old module stored it (no owner), with no check of the new types."""
    return f"{rtype}/{h.records.create(rtype, data, key=key)['id']}"


def ref(r):
    return {"reference": r}


def run_upgrade(h):
    pack = test_projects.pack
    h.upgrade_state = {}
    actor = {"id": "hub", "kind": "automation", "name": "Nova"}
    while True:
        got = pack.upgrade_owners(h, actor)
        assert got is not None, "the types are in force: the upgrade runs"
        if not got.get("more"):
            return got


def test_each_old_record_is_given_the_owner_its_old_fields_named(firm):
    lee = firm.member("lee")
    proj = project(firm, lee, "WEB")
    epic = old(firm, "Epic", {"title": "Checkout", "project": ref(proj), "status": "todo"}, key="WEB-91")
    story = old(firm, "Story", {"title": "Pay", "project": ref(proj), "parent": ref(epic), "status": "todo"}, key="WEB-92")
    sub = old(firm, "Subtask", {"title": "Validate", "project": ref(proj), "parent": ref(story), "status": "todo"}, key="WEB-93")
    bug = old(firm, "Bug", {"title": "Cut off", "project": ref(proj), "parent": ref(story), "status": "todo"}, key="WEB-94")
    comp = old(firm, "Component", {"name": "Checkout", "project": ref(proj)})
    log = old(firm, "WorkLog", {"issue": ref(story), "hours": "1.00", "on": "2026-12-01", "who": "kim"})
    got = run_upgrade(firm)
    assert got["owned"] >= 6
    owner = lambda r: schema.ref_of(firm.records.read(*r.split("/", 1))["owned_by"])  # noqa: E731
    assert owner(epic) == proj and owner(story) == epic and owner(sub) == story
    assert owner(bug) == proj  # a bug under a story cannot be owned by it: the project's own
    assert owner(comp) == proj and owner(log) == story
    for r in (epic, story, sub, bug, comp, log):
        rec = firm.records.read(*r.split("/", 1))
        assert "project" not in rec and "parent" not in rec and "issue" not in rec, r
    said = [v.get("comment", "") for v in firm.db.record_versions.find({"id": bug.split("/", 1)[1]})]
    assert any("it was under WEB-92 Pay" in c and "now the project's own" in c for c in said), said
    assert firm.owner_chain(firm.records.read(*sub.split("/", 1))) == [story, epic, proj]  # the links follow
    assert firm.key_of(story) == "WEB-92"  # a key is kept


def test_a_story_under_no_epic_goes_in_the_projects_unplanned_epic_made_once(firm):
    lee = firm.member("lee")
    proj, other = project(firm, lee, "WEB"), project(firm, lee, "OPS")
    a = old(firm, "Story", {"title": "A", "project": ref(proj), "status": "todo"}, key="WEB-91")
    b = old(firm, "Story", {"title": "B", "project": ref(proj), "status": "todo"}, key="WEB-92")
    c = old(firm, "Story", {"title": "C", "project": ref(other), "status": "todo"}, key="OPS-91")
    task = old(firm, "ProjectTask", {"title": "T", "project": ref(proj), "status": "todo"}, key="WEB-93")
    step = old(firm, "Subtask", {"title": "S", "project": ref(proj), "parent": ref(task), "status": "todo"}, key="WEB-94")
    run_upgrade(firm)
    owner = lambda r: schema.ref_of(firm.records.read(*r.split("/", 1))["owned_by"])  # noqa: E731
    epics = [e for e in firm.records.search("Epic", limit=None) if e["title"] == "Unplanned"]
    assert len(epics) == 2 and {schema.ref_of(e["owned_by"]) for e in epics} == {proj, other}
    mine = next(f"Epic/{e['id']}" for e in epics if schema.ref_of(e["owned_by"]) == proj)
    assert owner(a) == owner(b) == mine and owner(c) != mine
    assert firm.records.read(*mine.split("/", 1))["status"] == "in-progress"
    # a subtask under a task, with no story above it, goes under a story made for it in the same epic
    unplanned_story = owner(step)
    assert unplanned_story.startswith("Story/") and firm.records.read(*unplanned_story.split("/", 1))["title"] == "Unplanned work"
    assert owner(unplanned_story) == mine
    run_upgrade(firm)   # nothing left to do: nothing is made again
    assert len([e for e in firm.records.search("Epic", limit=None) if e["title"] == "Unplanned"]) == 2


def test_a_record_that_has_an_owner_is_not_touched_again(firm):
    lee = firm.member("lee")
    proj = project(firm, lee, "WEB")
    epic = plan_of(firm, lee, proj)
    before = firm.records.read(*epic.split("/", 1))["meta"]["versionId"]
    run_upgrade(firm)
    assert firm.records.read(*epic.split("/", 1))["meta"]["versionId"] == before
