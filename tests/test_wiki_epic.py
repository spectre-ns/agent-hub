"""Plan an epic from a wiki page (the wiki-epic module): a project lead starts it on a page, and the epic is made in a
project they reach with the page as its source, its stories drafted from the page when asked."""

import tomllib
from pathlib import Path

import pytest

from conftest import item_for, quiet, snapshot_hub
from nova.agents.runner import run_all_local
from nova.hub import Invalid, member_ref
from nova.web.server import App
from test_projects import INSTALLER, PACK, assistant, issue, project, refused, start  # noqa: F401


@pytest.fixture
def plan(monkeypatch):
    """The accounting firm with the wiki, projects and wiki-epic installed. Lee leads and edits the wiki; Ana is a
    project lead of her own (no member of Lee's private project); Kim only works issues."""
    monkeypatch.setenv("NOVA_SECRET", "test-secret")

    def build(h):
        h.install(PACK)
        for name in ("wiki", "projects", "wiki-epic"):
            try:
                h.install_module(INSTALLER, name)
            except Invalid as exc:
                raise AssertionError(f"{exc}: {exc.problems}") from None
        lee = h.member("lee")
        h._create_member(lee, {"id": "ana", "kind": "person", "name": "Ana Roy", "roles": []})
        h.authz.write([("role:project-lead", "assignee", member_ref("lee")),
                       ("role:project-lead", "assignee", member_ref("ana")),
                       ("role:project-member", "assignee", member_ref("lee")),
                       ("role:project-member", "assignee", member_ref("kim")),
                       ("role:wiki-editor", "assignee", member_ref("lee"))])
    return snapshot_hub("wiki-epic:firm", PACK, build, modules=["wiki", "projects", "wiki-epic"])


def page(h, title="Checkout plan", body="- Take card payments at checkout\n- Keep a saved cart for a week"):
    return f"WikiPage/{h.create_record(h.member('lee'), 'WikiPage', {'title': title, 'body': body})['id']}"


def plan_it(h, who, ref, proj, title="New checkout", **more):
    return h.engine.start(who, "wiki-epic-plan", record=ref, inputs={"project": proj, "title": title, **more})


def epics(h):
    return [r for r in h.search_records(h.member("lee"), "Epic", limit=None)]


def test_the_module_installs_with_the_wiki_and_projects_and_lets_the_assistant_read_the_wiki(plan):
    assistant(plan)
    assert plan.may_read(plan.member("assist"), "WikiPage")  # the grant the source provider reads through


def test_a_lead_makes_an_epic_from_a_page_which_names_it_as_its_source_and_the_lead_as_reporter(plan):
    lee = plan.member("lee")
    web = project(plan, lee, "WEB")
    src = page(plan)
    run = plan_it(plan, lee, src, web, goal="A guest can pay.", stories=False)
    assert plan.engine.run(run["id"])["status"] == "completed"  # it acts at once, so the page may seed another epic
    (epic,) = epics(plan)
    ref = f"Epic/{epic['id']}"
    assert epic["title"] == "New checkout" and epic["description"] == "A guest can pay."
    assert epic["project"] == {"reference": web} and epic["source"] == {"reference": src}
    assert epic["reporter"] == "lee"
    assert plan.key_of(ref) == "WEB-1"
    assert not [r for r in plan.engine.runs(record=ref) if r["workflow_id"] == "projects-breakdown"]  # unticked
    assert plan.read_record(lee, src)["title"] == "Checkout plan"  # the page is not changed
    plan_it(plan, lee, src, web, title="Second epic", stories=False)  # the same page, another epic
    assert len(epics(plan)) == 2


def test_the_stories_are_drafted_from_the_page_unless_unticked_and_wait_for_the_lead(plan):
    lee = plan.member("lee")
    assistant(plan)
    web = project(plan, lee, "WEB")
    src = page(plan)
    plan_it(plan, lee, src, web)  # stories defaults to ticked
    (epic,) = epics(plan)
    ref = f"Epic/{epic['id']}"
    (bd,) = [r for r in plan.engine.runs(record=ref) if r["workflow_id"] == "projects-breakdown"]
    assert bd["status"] == "running"
    run_all_local(plan, log=quiet)
    assert [r["title"] for r in plan.read_record(lee, ref)["breakdown"]] == [
        "Take card payments at checkout", "Keep a saved cart for a week"]  # read from the page: the epic has no words
    assert not [r for r in plan.search_records(lee, "Story", limit=None)]  # nothing is made until the lead approves
    plan.engine.complete(lee, item_for(plan, plan.engine.run(bd["id"]), "approve"), {"outcome": "approved"})
    stories = [r for r in plan.search_records(lee, "Story", limit=None)]
    assert len(stories) == 2 and all(r["source"] == {"reference": src} for r in stories)


def test_a_project_the_lead_cannot_reach_is_refused_and_nothing_is_made(plan):
    lee, ana = plan.member("lee"), plan.member("ana")
    walled = project(plan, lee, "SEC", members=["lee"], private=True)  # Ana leads elsewhere but is no member of it
    src = page(plan)
    said = " ".join(refused(lambda: plan_it(plan, ana, src, walled, stories=False), Exception))
    assert said == f"Project: there is no {walled}", said  # the project it cannot reach is the refusal, and it is not told it exists
    assert epics(plan) == []


def test_it_is_started_only_by_project_leads_and_not_offered_on_an_archived_page(plan):
    lee, kim = plan.member("lee"), plan.member("kim")
    web = project(plan, lee, "WEB")
    src = page(plan)
    app = App(plan, dev=False)
    assert "/start/wiki-epic-plan" in app.start_buttons(lee, "WikiPage", src)
    assert "/start/wiki-epic-plan" not in app.start_buttons(kim, "WikiPage", src)  # a worker, not a lead
    assert refused(lambda: plan_it(plan, kim, src, web, stories=False), Exception)
    plan.update_record(lee, src, {"status": "archived"})
    assert "/start/wiki-epic-plan" not in app.start_buttons(lee, "WikiPage", src)
    assert refused(lambda: plan_it(plan, lee, src, web, stories=False), Exception)
    assert epics(plan) == []


def test_an_epic_with_no_title_given_is_called_what_the_page_is_and_the_run_links_it(plan):
    lee = plan.member("lee")
    web = project(plan, lee, "WEB")
    run = plan_it(plan, lee, page(plan, title="Plan: Faster plugin loading"), web, title="", stories=False)
    (epic,) = epics(plan)
    assert epic["title"] == "Faster plugin loading"  # the page's own title, without the "Plan:" it was filed under
    done = plan.engine.run(run["id"])
    # the run's result names the new epic, and a reference in a result is a link on the page
    assert done["ctx"]["made"]["summary"] == f"Made the epic Epic/{epic['id']}. Open it to read it and to see its stories."
    named = plan_it(plan, lee, page(plan, title="Other"), web, title="  Its own   name ", stories=False)
    assert plan.engine.run(named["id"])["ctx"]["named"]["title"] == "Its own name"  # the lead's words win, tidied
    flow = tomllib.loads((Path(__file__).parent.parent / "modules" / "wiki-epic" / "workflows" / "wiki-epic-plan.toml").read_text())
    assert flow["start"]["label"] == "Epic planned"  # what the page's activity says it did


def test_the_drafted_stories_go_for_approval_to_the_lead_who_planned_not_to_any_lead(plan):
    lee, ana = plan.member("lee"), plan.member("ana")
    plan.authz.write([("role:wiki-editor", "assignee", member_ref("ana"))])
    assistant(plan)
    web = project(plan, lee, "WEB")
    plan_it(plan, ana, page(plan), web)  # Ana plans it: Lee is a project lead too
    (epic,) = epics(plan)
    (bd,) = [r for r in plan.engine.runs(record=f"Epic/{epic['id']}") if r["workflow_id"] == "projects-breakdown"]
    run_all_local(plan, log=quiet)
    item = plan.engine.item(item_for(plan, plan.engine.run(bd["id"]), "approve"))
    assert item["assignee"] == "ana" and item["role"] == "project-lead"
    # asked for by hand on an epic's page, nobody is named and any project lead has it, as before
    other = issue(plan, lee, web, "Search", kind="Epic", description="Find things.")
    by_hand = start(plan, lee, "projects-breakdown", other)
    run_all_local(plan, log=quiet)
    item = plan.engine.item(item_for(plan, plan.engine.run(by_hand["id"]), "approve"))
    assert not item["assignee"] and item["role"] == "project-lead"
