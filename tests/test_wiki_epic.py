"""Plan an epic from a wiki page (the project-management module): a project lead starts it on a page, and the epic is made in a
project they reach with the page as its source, its stories drafted from the page by the epic's own workflow."""

import html
import re
import threading
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from conftest import a_space, item_for, quiet, snapshot_hub
from nova.agents.runner import run_all_local
from nova.hub import Invalid, member_ref
from nova.web.server import App, make_handler
from test_projects import INSTALLER, PACK, assistant, do, issue, name_people, project, refused, start  # noqa: F401
from test_web import call, opener


@pytest.fixture
def plan(monkeypatch):
    """The accounting firm with the wiki and project-management installed. Lee leads and edits the wiki; Ana is a
    project lead of her own (no member of Lee's private project); Kim only works issues."""
    monkeypatch.setenv("NOVA_SECRET", "test-secret")

    def build(h):
        h.install(PACK)
        for name in ("wiki", "project-management"):
            try:
                h.install_module(INSTALLER, name)
            except Invalid as exc:
                raise AssertionError(f"{exc}: {exc.problems}") from None
        lee = h.member("lee")
        h._create_member(lee, {"id": "ana", "kind": "person", "name": "Ana Roy", "roles": []})
        h.authz.write([("role:project-management-lead", "assignee", member_ref("lee")),
                       ("role:project-management-lead", "assignee", member_ref("ana")),
                       ("role:project-management-member", "assignee", member_ref("lee")),
                       ("role:project-management-member", "assignee", member_ref("kim")),
                       ("role:wiki-editor", "assignee", member_ref("lee"))])
    return snapshot_hub("wiki-epic:firm", PACK, build, modules=["wiki", "project-management"])


def page(h, title="Checkout plan", body="- Take card payments at checkout\n- Keep a saved cart for a week",
         publish=True):
    """A page of Lee's, published (an epic is planned only from a published page) unless ``publish`` is false."""
    lee = h.member("lee")
    ref = f"WikiPage/{h.create_record(lee, 'WikiPage', {'title': title, 'body': body, 'keeper': 'lee', 'owned_by': a_space(h)})['id']}"
    if publish:
        h.move_record(lee, ref, "published")
    return ref


def plan_it(h, who, ref, proj, title="New checkout", **more):
    return h.engine.start(who, "project-management-epic-plan", record=ref, inputs={"project": proj, "title": title, **more})


def epics(h):
    return [r for r in h.search_records(h.member("lee"), "Epic", limit=None)]


def test_the_module_installs_with_the_wiki_and_projects_and_lets_the_assistant_read_the_wiki(plan):
    assistant(plan)
    assert plan.may_read(plan.member("assist"), "WikiPage")  # the grant the source provider reads through


def test_a_lead_makes_an_epic_from_a_page_which_names_it_as_its_source_and_the_lead_as_reporter(plan):
    lee = plan.member("lee")
    web = project(plan, lee, "WEB")
    src = page(plan)
    run = plan_it(plan, lee, src, web, goal="A guest can pay.")
    assert plan.engine.run(run["id"])["status"] == "completed"  # it acts at once, so the page may seed another epic
    (epic,) = epics(plan)
    ref = f"Epic/{epic['id']}"
    assert epic["title"] == "New checkout" and epic["description"] == "A guest can pay."
    assert epic["owned_by"] == {"reference": web} and epic["source"] == {"reference": src}
    assert epic["reporter"] == "lee"
    assert plan.key_of(ref) == "WEB-1"
    assert plan.read_record(lee, ref)["status"] == "drafting-stories"  # the epic's own workflow takes it from here
    assert "project-management-breakdown" not in [r["workflow_id"] for r in plan.engine.runs(record=ref)]  # nothing is asked for
    assert [r["workflow_id"] for r in plan.engine.runs(record=ref) if r["status"] == "running"] == ["project-management-epic"]
    assert plan.read_record(lee, src)["title"] == "Checkout plan"  # the page is not changed
    plan_it(plan, lee, src, web, title="Second epic")  # the same page, another epic
    assert len(epics(plan)) == 2


def test_the_stories_are_drafted_from_the_page_and_wait_for_the_lead(plan):
    lee = plan.member("lee")
    assistant(plan)
    web = project(plan, lee, "WEB")
    src = page(plan)
    plan_it(plan, lee, src, web)
    (epic,) = epics(plan)
    ref = f"Epic/{epic['id']}"
    assert epic["status"] == "drafting-stories"
    (flow,) = [r for r in plan.engine.runs(record=ref) if r["status"] == "running"]
    assert flow["workflow_id"] == "project-management-epic"
    run_all_local(plan, log=quiet)
    assert plan.read_record(lee, ref)["status"] == "reviewing-stories"
    assert [r["title"] for r in plan.read_record(lee, ref)["breakdown"]] == [
        "Take card payments at checkout", "Keep a saved cart for a week"]  # read from the page: the epic has no words
    assert not [r for r in plan.search_records(lee, "Story", limit=None)]  # nothing is made until the lead makes them
    do(plan, lee, ref, "review", "approved", assignee="lee")
    stories = [r for r in plan.search_records(lee, "Story", limit=None)]
    assert len(stories) == 2 and all(r["source"] == {"reference": src} for r in stories)
    assert plan.read_record(lee, ref)["status"] == "in-progress"


def test_a_project_the_lead_cannot_reach_is_refused_and_nothing_is_made(plan):
    lee, ana = plan.member("lee"), plan.member("ana")
    walled = project(plan, lee, "SEC", members=["lee"], private=True)  # Ana leads elsewhere but is no member of it
    src = page(plan)
    said = " ".join(refused(lambda: plan_it(plan, ana, src, walled), Exception))
    assert said == f"Project: there is no {walled}", said  # the project it cannot reach is the refusal, and it is not told it exists
    assert epics(plan) == []


def test_it_is_started_only_by_project_leads_and_not_offered_on_an_archived_page(plan):
    lee, kim = plan.member("lee"), plan.member("kim")
    web = project(plan, lee, "WEB")
    src = page(plan)
    app = App(plan, dev=False)
    assert "/start/project-management-epic-plan" in app.start_buttons(lee, "WikiPage", src)
    assert "/start/project-management-epic-plan" not in app.start_buttons(kim, "WikiPage", src)  # a worker, not a lead
    assert refused(lambda: plan_it(plan, kim, src, web), Exception)
    plan.update_record(lee, src, {"status": "archived"})
    assert "/start/project-management-epic-plan" not in app.start_buttons(lee, "WikiPage", src)
    assert refused(lambda: plan_it(plan, lee, src, web), Exception)
    assert epics(plan) == []


def test_an_epic_is_planned_only_from_a_published_page_and_a_draft_is_told_to_publish_first(plan):
    lee = plan.member("lee")
    web = project(plan, lee, "WEB")
    src = page(plan, publish=False)
    app = App(plan, dev=False)
    assert "/start/project-management-epic-plan" not in app.start_buttons(lee, "WikiPage", src)  # not offered on a draft
    said = refused(lambda: plan_it(plan, lee, src, web, stories=False), Exception)
    assert said == ["Publish the page first: an epic is planned only from a published page."], said
    assert epics(plan) == []
    plan.move_record(lee, src, "published")
    assert "/start/project-management-epic-plan" in app.start_buttons(lee, "WikiPage", src)
    plan_it(plan, lee, src, web, stories=False)
    assert len(epics(plan)) == 1


def test_an_epic_with_no_title_given_is_called_what_the_page_is_and_the_run_links_it(plan):
    lee = plan.member("lee")
    web = project(plan, lee, "WEB")
    run = plan_it(plan, lee, page(plan, title="Plan: Faster plugin loading"), web, title="")
    (epic,) = epics(plan)
    assert epic["title"] == "Faster plugin loading"  # the page's own title, without the "Plan:" it was filed under
    done = plan.engine.run(run["id"])
    # the run's result names the new epic, and a reference in a result is a link on the page
    assert done["ctx"]["made"]["summary"] == f"Made the epic Epic/{epic['id']}. Open it to read it and to see its stories."
    named = plan_it(plan, lee, page(plan, title="Other"), web, title="  Its own   name ")
    assert plan.engine.run(named["id"])["ctx"]["named"]["title"] == "Its own name"  # the lead's words win, tidied
    flow = tomllib.loads((Path(__file__).parent.parent / "modules" / "project-management" / "workflows" / "project-management-epic-plan.toml").read_text())
    assert flow["start"]["label"] == "Epic planned"  # what the page's activity says it did


def test_the_drafted_stories_go_for_review_to_the_lead_who_planned_not_to_any_lead(plan):
    lee, ana = plan.member("lee"), plan.member("ana")
    plan.authz.write([("role:wiki-editor", "assignee", member_ref("ana"))])
    assistant(plan)
    web = project(plan, lee, "WEB")
    plan_it(plan, ana, page(plan), web)  # Ana plans it: Lee is a project lead too
    (epic,) = epics(plan)
    assert epic["reporter"] == "ana"
    run_all_local(plan, log=quiet)
    item = plan.engine.item(item_for(plan, [r for r in plan.engine.runs(record=f"Epic/{epic['id']}")
                                            if r["status"] == "running"][0], "review"))
    assert item["assignee"] == "ana" and item["role"] == "project-management-lead"
    # raised by hand by someone who does not lead, it is a project lead's, any of them: the role has it
    other = issue(plan, lee, web, "Search", kind="Epic", description="Find things.", reporter="kim")
    run_all_local(plan, log=quiet)
    item = plan.engine.item(item_for(plan, [r for r in plan.engine.runs(record=other) if r["status"] == "running"][0],
                                     "review"))
    assert not item["assignee"] and item["role"] == "project-management-lead"


# ------------------------------------------------------------------------------- planning from a page, on the web
@pytest.fixture
def web(plan):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(plan, dev=False)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def tok(h, mid):
    return h.issue_token(h.member(mid), mid, "test")


def where(base, path, token, form):
    """The address a form posted with ``token`` sends the browser on to (its 303), without following it."""
    req = urllib.request.Request(base + path, data=urllib.parse.urlencode(form).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {token}",
                                          "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with opener.open(req) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Location", "") if exc.code == 303 else exc.read().decode()


def test_the_form_asks_only_the_project_and_the_title_filled_in_from_the_page_and_says_what_happens_next(plan, web):
    lee = plan.member("lee")
    project(plan, lee, "WEB")
    src = page(plan, title="Plan: faster plugin loading")
    code, form = call(web, "GET", f"/start/project-management-epic-plan?record={src.replace('/', '%2F')}", tok(plan, "lee"))
    assert code == 200
    assert re.search(r'name="title"[^>]*value="Plan: faster plugin loading"', form), form  # the page's title
    assert 'name="project"' in form and 'name="goal"' not in form and 'name="stories"' not in form
    assert ("The project assistant drafts stories from this page, and you review them before any story is made."
            in html.unescape(form))
    # started with no title said (a call, a form left as it came), the page's title is the value, tidied
    run = plan.engine.start(lee, "project-management-epic-plan", record=src, inputs={"project": f"Project/{epics_project(plan)}"})
    assert plan.engine.run(run["id"])["ctx"]["named"]["title"] == "Faster plugin loading"  # no "Plan:", a capital


def epics_project(h):
    return h.search_records(h.member("lee"), "Project", limit=None)[0]["id"]


def test_a_start_input_read_from_the_record_reads_it_as_the_starter_and_is_empty_with_no_record(plan):
    lee = plan.member("lee")
    wf = plan.workflow("project-management-epic-plan")[0]
    src = page(plan, title="Checkout plan")
    title = next(f for f in plan.engine.start_inputs(wf, plan.read_record(lee, src)) if f["name"] == "title")
    assert title["default"] == "Checkout plan"
    assert next(f for f in plan.engine.start_inputs(wf, None) if f["name"] == "title")["default"] is None  # never "{{"
    assert next(f for f in wf.inputs if f["name"] == "title")["default"] == "{{record.title}}"  # the workflow's own


def test_planning_from_the_page_lands_on_the_epic_which_shows_the_page_beside_its_title(plan, web):
    lee = plan.member("lee")
    web_proj = project(plan, lee, "WEB")
    src = page(plan, title="Checkout plan")
    code, to = where(web, "/start", tok(plan, "lee"), {"_workflow": "project-management-epic-plan", "_record": src, "_fixed": "1",
                                                       "project": web_proj, "title": "New checkout"})
    (epic,) = epics(plan)
    assert code == 303 and to == f"/records/Epic/{epic['id']}", to  # the new epic, not back on the page
    code, shown = call(web, "GET", to, tok(plan, "lee"))
    top = shown.split('class="rs-item rs-back"', 1)[1][:600]
    assert "Planned from" in top and f'href="/records/{src}"' in top and "Checkout plan" in top
    flow = plan.workflow("project-management-epic-plan")[0]
    assert flow.shape["start"]["open"] == "make"


def test_an_epic_with_no_description_shows_no_bare_dash_under_its_details_and_one_with_text_shows_it(plan, web):
    """An empty long-text field is no row, as an empty field is none of the details table: never a lone dash."""
    lee = plan.member("lee")
    web_proj = project(plan, lee, "WEB")
    src = page(plan, title="Checkout plan")
    code, to = where(web, "/start", tok(plan, "lee"), {"_workflow": "project-management-epic-plan", "_record": src, "_fixed": "1",
                                                       "project": web_proj, "title": "New checkout"})
    assert code == 303
    (epic,) = epics(plan)
    assert not epic.get("description")
    code, shown = call(web, "GET", to + "?tab=details", tok(plan, "lee"))
    assert code == 200 and "<table class='kv'>" in shown
    assert "—" not in shown and '<div class="prose">' not in shown          # nothing, not a dash with no label
    plan.update_record(lee, f"Epic/{epic['id']}", {"description": "Take card payments."})
    code, shown = call(web, "GET", to + "?tab=details", tok(plan, "lee"))
    assert '<div class="prose">' in shown and "Take card payments." in shown and "—" not in shown


def test_a_start_s_open_names_an_automation_that_makes_a_record():
    from nova.states import compile_states
    found: list = []
    compile_states({"start": {"open": "tell", "do": [{"id": "tell", "action": "context.set"}]}}, found)
    assert found == ['start: open names one of its automations that makes a record ([[start.do]] with action = '
                     '"record.create"), e.g. open = "make"'], found
    found = []
    _, shape = compile_states({"start": {"open": "make", "do": [{"id": "make", "action": "record.create"}]}}, found)
    assert not found and shape["start"]["open"] == "make"


def test_a_field_s_back_is_a_few_words_on_a_reference_field():
    from nova.schema import DefinitionError, parse
    base = 'id = "Note"\nkey = "NOTE"\ndata_class = "general"\n[[field]]\nname = "title"\n[[field]]\nname = "from"\n'
    assert parse(base + 'type = "reference"\ntarget = ["*"]\nback = "Planned from here"\n', base_ok=True) \
        .field("from")["back"] == "Planned from here"
    for bad in ('back = "Planned from here"\n', 'type = "reference"\ntarget = ["*"]\nback = ""\n',
                'type = "reference"\ntarget = ["*"]\nback = 3\n'):
        with pytest.raises(DefinitionError) as exc:
            parse(base + bad, base_ok=True)
        assert any("back is for a reference field" in p for p in exc.value.problems), exc.value.problems


def test_page_to_plan_to_approval_the_epic_shows_its_stories_and_the_page_its_epics_to_who_may_read_them(plan, web):
    """The whole walk on the web: a lead plans an epic from the page, lands on it, approves the drafted stories and
    lands on it again with them under it; each story names the page; the page lists the epic with its progress, and
    an epic in a project a reader cannot reach is not listed to them."""
    lee, ana = plan.member("lee"), plan.member("ana")
    plan.authz.write([("role:wiki-editor", "assignee", member_ref("ana"))])
    assistant(plan)
    web_proj = project(plan, lee, "WEB")
    walled = project(plan, lee, "SEC", members=["lee"], private=True)  # Ana is no member of it
    src = page(plan, title="Checkout plan")
    lees = tok(plan, "lee")
    code, to = where(web, "/start", lees, {"_workflow": "project-management-epic-plan", "_record": src, "_fixed": "1",
                                           "project": web_proj, "title": "New checkout"})
    (epic,) = epics(plan)
    ref = f"Epic/{epic['id']}"
    assert code == 303 and to == f"/records/{ref}"
    run_all_local(plan, log=quiet)  # the assistant drafts the stories
    iid = item_for(plan, [r for r in plan.engine.runs(record=ref) if r["status"] == "running"][0], "review")
    name_people(plan, ref, "lee")  # the lead picks a person for each row
    code, to = where(web, f"/items/{iid}/complete", lees, {"outcome": "approved", "assignee": "lee"})
    assert code == 303 and to.split("#")[0] == f"/records/{ref}", to  # back on the epic
    stories = plan.search_records(lee, "Story", limit=None)
    assert len(stories) == 2
    code, shown = call(web, "GET", f"/records/{ref}", lees)
    assert all(f'/records/Story/{s["id"]}' in shown for s in stories)  # under it, where the lead landed
    code, story = call(web, "GET", f"/records/Story/{stories[0]['id']}", lees)
    assert "Checkout plan" in story.split('class="rs-item rs-back"', 1)[1][:600]  # each story names the page
    do(plan, lee, f"Story/{stories[0]['id']}", "begin", "started", assignee="lee")
    do(plan, lee, f"Story/{stories[0]['id']}", "work", "finished", note="Done")
    plan_it(plan, lee, src, walled, title="Hidden work")  # planned in a project Ana cannot reach
    code, at = call(web, "GET", f"/records/{src}", lees)
    back = at.split('class="children back-links"', 1)[1].split("</section>", 1)[0]
    assert "Planned from here" in back and f'/records/{ref}"' in back and "New checkout" in back
    assert "1 of 2 done" in back and "Hidden work" in back
    assert not any(s["id"] in back for s in stories)  # the stories are under their epic, not listed again
    assert at.index("back-links") < at.index('class="page-body')  # near the top, above the page's text
    code, at = call(web, "GET", f"/records/{src}", tok(plan, "ana"))
    back = at.split('class="children back-links"', 1)[1].split("</section>", 1)[0]
    assert "New checkout" in back and "Hidden work" not in back  # only what the reader may read


# ------------------------------------------------------------------------------- a private project's epic stays unseen
def _private_epic(plan, web=None):
    """Lee plans an epic in a private project (Ana, a lead elsewhere, is no member of it) from a page both may read."""
    lee = plan.member("lee")
    plan.authz.write([("role:wiki-editor", "assignee", member_ref("ana"))])
    walled = project(plan, lee, "LAKE", members=["lee"], private=True)
    src = page(plan, title="Lake plan")
    run = plan_it(plan, lee, src, walled, title="SECRETLAKE cleanup")
    (epic,) = [r for r in epics(plan) if r["title"] == "SECRETLAKE cleanup"]
    return src, run, f"Epic/{epic['id']}", walled


def _traces(text, ref):
    """What a page or a feed says of the private epic: its key, title, project, id or the word of its project."""
    key = "LAKE-"
    return [w for w in ("SECRETLAKE", key, ref, ref.split("/", 1)[1], "a project you are not in") if w in text]


def test_a_non_member_sees_no_trace_of_a_private_epic_on_the_page_it_was_planned_from(plan, web):
    src, run, ref, walled = _private_epic(plan)
    code, seen = call(web, "GET", f"/records/{src}", tok(plan, "lee"))
    assert code == 200 and "SECRETLAKE" in seen and "Planned from here" in seen and "LAKE-1" in seen  # a member sees it
    code, seen = call(web, "GET", f"/records/{src}?tab=linked", tok(plan, "lee"))
    assert code == 200 and ref in seen
    for path in (f"/records/{src}", f"/records/{src}?tab=linked", f"/records/{src}?tab=history"):
        code, seen = call(web, "GET", path, tok(plan, "ana"))
        assert _traces(seen, ref) == [] or code in (403, 404), (path, code, _traces(seen, ref))
        assert "Started from this" not in seen and "Planned from here" not in seen, path


def test_the_track_api_gives_a_non_member_no_title_project_or_id_of_a_private_epic_in_the_run_that_made_it(plan, web):
    """The run is the public page's, so its events are listed; the ones that carry the epic's words, its project or its
    new id (the start, each step's params and results) keep only which step ran, and a member sees all of it."""
    import json
    src, run, ref, walled = _private_epic(plan)
    code, mine = call(web, "GET", "/api/events?limit=2000", tok(plan, "lee"))
    assert code == 200 and "SECRETLAKE" in mine and walled in mine and ref in mine  # the member sees all of it
    code, theirs = call(web, "GET", "/api/events?limit=2000", tok(plan, "ana"))
    assert code == 200
    assert _traces(theirs, ref) == [] and walled not in theirs and walled.split("/", 1)[1] not in theirs
    events = json.loads(theirs)["events"]
    ours = [e for e in events if e.get("run_id") == run["id"]]
    assert ours and any(e["action"] == "run.started" for e in ours)  # the run itself is still on the track, as a page's
    assert all(set(e["data"]) <= {"step", "action", "workflow", "version", "how", "status", "signed", "hidden"}
               for e in ours)
    code, one = call(web, "GET", f"/api/runs/{run['id']}", tok(plan, "ana"))
    assert code == 200 and _traces(one, ref) == [] and walled not in one


# ------------------------------------------------------------------------------- what sits beside a kept ref goes too
def test_what_names_a_record_out_of_reach_goes_whole_with_what_sits_beside_it(plan):
    from nova import visibility as v
    src, run, ref, walled = _private_epic(plan)
    ana, lee = plan.member("ana"), plan.member("lee")
    for value in ({"reference": ref, "display": "Secret epic"}, {"id": "e1", "project": walled, "title": "SECRETLAKE"},
                  {"made": {"reference": ref}, "title": "SECRETLAKE"}, "Made it " + ref + ".", walled):
        assert v.without_kept(plan, ana, value) is None, value
        assert v.without_kept(plan, lee, value) == value, value  # a member reads all of it
    assert v.without_kept(plan, ana, [{"reference": ref, "display": "Secret"}, {"title": "Open"}]) == [{"title": "Open"}]
    assert v.without_kept(plan, ana, {"title": "Open", "page": src}) == {"title": "Open", "page": src}
    app = App(plan, dev=False)
    got = app._values({"project": walled, "title": "SECRETLAKE", "id": ref}, ana)
    assert "SECRETLAKE" not in got and ref.split("/", 1)[1] not in got
    assert "SECRETLAKE" in app._values({"project": walled, "title": "SECRETLAKE"}, lee)


def test_a_run_that_names_a_record_out_of_reach_shows_none_of_its_free_words_to_who_is_out_of_reach(plan):
    """A sentence, an error or a result made from a title (not a ``Type/id``) goes with the run's own refs: the run as a
    whole is the unit."""
    from nova import visibility as v
    src, run, ref, walled = _private_epic(plan)
    ana, lee = plan.member("ana"), plan.member("lee")
    row = plan.engine.run(run["id"])
    ctx = {**row["ctx"], "made": {"summary": "Made the epic SECRETLAKE cleanup"}}  # the title alone, no reference
    steps = {**row["steps"], "make": {**row["steps"]["make"], "state": "failed", "error": "SECRETLAKE exploded"}}
    plan.db.runs.set(run["id"], {"ctx": ctx, "steps": steps})
    for who, shown in ((lee, True), (ana, False)):
        moves = plan.record_activity(who, src)
        text = repr(moves)
        assert ("SECRETLAKE" in text) is shown, (who["id"], text)
        j = repr(plan.record_journey(who, src))
        assert ("SECRETLAKE" in j) is shown, (who["id"], j)
    app = App(plan, dev=False)
    assert app._output_html({"summary": "Made the epic SECRETLAKE cleanup"}, ana, plan.engine.run(run["id"])) == ""
    assert "SECRETLAKE" in app._output_html({"summary": "Made the epic SECRETLAKE cleanup"}, lee,
                                            plan.engine.run(run["id"]))
    assert v.Viewer(plan, ana).run_names_kept(run["id"]) and not v.Viewer(plan, lee).run_names_kept(run["id"])


def test_a_failure_notice_does_not_quote_the_error_of_a_run_that_names_another_scope(plan):
    src, run, ref, walled = _private_epic(plan)
    assert plan.engine._why_failed(plan.engine.run(run["id"]), Exception("SECRETLAKE exploded")) == ""
    other = plan.engine.start(plan.member("lee"), "project-management-epic-plan", record=src,
                              inputs={"project": project(plan, plan.member("lee"), "WEB"), "title": "Web",
                                      "stories": False})
    assert plan.engine._why_failed(plan.engine.run(other["id"]), Exception("boom")) == ": boom"  # the page's own


def test_what_moved_a_record_out_of_reach_is_not_said_in_a_move_s_set_off(plan):
    import types
    from nova.activity import ActivityMixin
    wait = types.SimpleNamespace(kind="wait", title="Wait", id="w")
    wf = types.SimpleNamespace(shape={"states": [{"id": "s", "work": ["w"]}]},
                               step=lambda sid: wait if sid == "w" else (_ for _ in ()).throw(KeyError(sid)))
    over = {"seq": 3, "cause": 2, "action": "step.done", "data": {"step": "w"}}
    cause = {"seq": 2, "action": "record.transitioned", "subject": "Epic/e1", "actor": "lee", "run_id": "other",
             "data": {"to": "done"}}
    evs = types.SimpleNamespace(find=lambda q: [over], find_one=lambda q: cause)
    keeps = {"Epic/e1": True}
    me = types.SimpleNamespace(db=types.SimpleNamespace(events=evs, members=types.SimpleNamespace(get=lambda i: None),
                                                        runs=types.SimpleNamespace(get=lambda i: {})),
                               reach=lambda viewer: types.SimpleNamespace(keeps_from=lambda r: keeps.get(r, False)),
                               _readable_type=lambda *a: True)
    view = types.SimpleNamespace(step_visible=lambda w, s: (True, []), run_withheld=lambda r: None)
    out = ActivityMixin._set_off(me, {"id": "ana"}, view, wf, {"id": "r1"}, "s", {"seq": 5}, False)
    assert out["ref"] is None and out["change"] is None and out["to"] is None and out["readable"] is False
    keeps["Epic/e1"] = False
    out = ActivityMixin._set_off(me, {"id": "ana"}, view, wf, {"id": "r1"}, "s", {"seq": 5}, False)
    assert out["ref"] == "Epic/e1" and out["to"] == "done"


def test_naming_is_looked_for_only_in_types_that_fall_under_a_scope_and_each_record_is_asked_once(plan):
    from nova import visibility as v
    src, run, ref, walled = _private_epic(plan)
    ana = plan.member("ana")
    asked = []
    real = plan.record_type
    plan.record_type = lambda t: asked.append(t) or real(t)
    text = " ".join(f"Words/{n} And/or Page/{n} " + ref for n in range(300))
    assert v.refs_named(plan, text) == [ref]  # a word with a slash is not a lookup of types
    assert asked == []
    reach = plan.reach(ana)
    calls = []
    real_keeps = reach.keeps_from
    reach.keeps_from = lambda r: calls.append(r) or real_keeps(r)
    memo = v.KeptMemo(reach)
    assert all(v.names_kept(plan, ana, [ref, {"x": ref}], memo) for _ in range(50))
    assert calls == [ref]
    plan.record_type = real


def test_a_run_is_read_once_by_a_viewer_however_many_of_its_events_are_shown(plan, web):
    src, run, ref, walled = _private_epic(plan)
    from nova import visibility as v
    reads = []
    real = plan.engine.run
    plan.engine.run = lambda rid, *a, **k: reads.append(rid) or real(rid, *a, **k)
    evs = plan.track.list(run_id=run["id"], limit=500)
    assert len(evs) > 5
    v.Viewer(plan, plan.member("ana")).events(evs)
    assert reads.count(run["id"]) == 1, reads


def test_a_policy_owner_out_of_the_project_still_reads_the_track_in_full_which_is_their_audit(plan, web):
    src, run, ref, walled = _private_epic(plan)
    plan.authz.write([("practice:main", "policy_owner", member_ref("ana"))])
    assert plan.is_policy_owner(plan.member("ana"))
    code, theirs = call(web, "GET", "/api/events?limit=2000", tok(plan, "ana"))
    assert code == 200 and "SECRETLAKE" in theirs


def test_a_draft_that_cites_a_wiki_page_by_its_key_links_it_and_a_missing_one_keeps_the_missing_style(plan):
    """An agent's draft (words read outside) is formatted with no record around it: a [[WIKI-n]] still finds its page."""
    lee = plan.member("lee")
    ref = page(plan, "Cited page")
    key = plan.db.records.find_one({"_id": ref}, fields=["key"])["key"]
    app = App(plan, dev=False)
    draft = {"outside": {"source": "web"}, "body": f"See [[{key}]] and [[WIKI-9999]]."}
    fields = [{"name": "body", "label": "Body", "type": "markdown", "path": ["body"]}]
    got = app._values(draft, lee, fields)
    assert f'<span class="mention missing" data-mention="{key}"' not in got and key in got
    assert '<span class="mention missing" data-mention="WIKI-9999"' in got
    assert f'href="/records/{ref}"' in got or ref.split("/", 1)[1] in got
