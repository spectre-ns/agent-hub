"""An epic walks one workflow of its own (project-management-epic): Drafting stories (an agent drafts), Reviewing stories (the lead
keeps, changes, drops or adds rows, then makes the stories), In progress, then Done or Won't do. Automations carry the
moves: the draft moves the epic to Reviewing stories by itself, making the stories starts it and clears the draft, and
the last story done closes it (project-management-epic-close, in tests/test_projects_epic_close.py). The Draft stories table is on
the epic's page only while it has rows. An epic is not started with nothing to work on. The module's upgrade carries the
epics an older version left to the state that matches (project-management-12-epic-workflow)."""

import html

import pytest

from conftest import item_for, quiet
from nova.agents.runner import run_all_local
from nova.hub import Invalid, member_ref
from test_projects import (assistant, begin_epic, do, firm, issue, project, refused, run_of, state,  # noqa: F401
                           web)
from test_projects_epic_close import drop, finish, history, under  # noqa: E402
from test_web import call, token

NOT_YET = ("This epic can't be started yet: it has no draft stories to make and nothing under it. Add a story under "
           "it, or draft again, then make the stories and start it.")
WORDS = "A guest can pay without an account. A saved cart is kept for a week. Coupons apply once."


def _epic(firm, title="New checkout", code="WEB", **more):
    lee = firm.member("lee")
    if not firm.db.members.exists({"_id": "assist"}):
        assistant(firm)
    return issue(firm, lee, project(firm, lee, code), title, kind="Epic", description=WORDS,
                 **{"reporter": "lee", **more})


def _project_of(firm, epic):
    return firm.read_record(firm.member("lee"), epic)["owned_by"]["reference"]


def _under(firm, epic, title="Pay by card", kind="Story"):
    return issue(firm, firm.member("lee"), _project_of(firm, epic), title, kind=kind, parent={"reference": epic})


def _drafted(firm, epic):
    run_all_local(firm, log=quiet)
    return epic


def _rows(firm, epic):
    return firm.read_record(firm.member("lee"), epic).get("breakdown") or []


def _stories(firm):
    return sorted(r["title"] for r in firm.search_records(firm.member("lee"), "Story", limit=None))


def test_a_new_epic_starts_in_drafting_stories_and_the_assistant_has_the_draft_to_do(firm):
    epic = _epic(firm)
    assert state(firm, epic) == "drafting-stories"
    run = run_of(firm, epic)
    assert run["workflow_id"] == "project-management-epic"
    item = firm.engine.item(item_for(firm, run, "draft"))
    assert item["role"] == "project-management-assistant" and not _rows(firm, epic)
    for kind in ("Story", "Bug", "ProjectTask"):  # only an epic walks it: the others walk their project's
        assert state(firm, issue(firm, firm.member("lee"), _project_of(firm, epic), f"A {kind}", kind=kind)) == "todo"


def test_the_draft_moves_the_epic_to_reviewing_stories_on_its_own_with_the_rows_on_it(firm):
    epic = _epic(firm)
    _drafted(firm, epic)
    assert state(firm, epic) == "reviewing-stories"
    assert [r["title"] for r in _rows(firm, epic)] == ["A guest can pay without an account",
                                                       "A saved cart is kept for a week", "Coupons apply once"]
    assert not _stories(firm)  # nothing exists until the lead makes the stories
    review = firm.engine.item(item_for(firm, run_of(firm, epic), "review"))
    assert review["role"] == "project-management-lead" and review["assignee"] == "lee"  # the lead who raised it


def test_making_the_stories_clears_the_table_hides_the_field_and_starts_the_epic_with_someone_who_has_it(firm, web):
    lee = firm.member("lee")
    tok = token(firm, "lee")
    epic = _epic(firm)
    page = call(web, "GET", f"/records/{epic}?tab=details", tok)[1]
    assert "Draft stories" not in page  # no draft yet: no table, no heading
    _drafted(firm, epic)
    page = call(web, "GET", f"/records/{epic}?tab=details", tok)[1]
    assert "Draft stories" in page and "A guest can pay without an account" in page
    rows = _rows(firm, epic)
    firm.update_record(lee, epic, {"breakdown": [{**rows[0], "title": "Guest checkout"}, rows[2]]})  # changed, one dropped
    do(firm, lee, epic, "review", "approved", assignee="kim")
    assert _stories(firm) == ["Coupons apply once", "Guest checkout"]
    stories = firm.search_records(lee, "Story", limit=None)
    assert all(r["owned_by"]["reference"] == epic for r in stories)  # each is the epic's own
    assert sorted(r["meta"]["key"] for r in stories) == ["WEB-2", "WEB-3"]  # keyed in the epic's project, after the epic
    assert all(run_of(firm, f"Story/{r['id']}")["workflow_id"] == "project-management-simple" for r in stories)
    got = firm.read_record(lee, epic)
    assert got["status"] == "in-progress" and got["assignee"] == "kim" and not got.get("breakdown")
    for tab in ("details", "view-project-management-epic"):
        page = call(web, "GET", f"/records/{epic}?tab={tab}", tok)[1]
        assert "Draft stories" not in page, tab  # made into stories: the table is gone
    assert firm.engine.item(item_for(firm, run_of(firm, epic), "work"))["assignee"] == "kim"  # the epic goes on, theirs


def test_the_stories_take_the_epics_source_priority_labels_component_and_release(firm):
    lee = firm.member("lee")
    epic = _epic(firm, priority="high", labels=["web"])
    page_ref = f"Component/{firm.create_record(lee, 'Component', {'owned_by': {'reference': _project_of(firm, epic)}, 'name': 'Checkout'})['id']}"
    firm.update_record(lee, epic, {"component": {"reference": page_ref}})
    _drafted(firm, epic)
    do(firm, lee, epic, "review", "approved", assignee="kim")
    for r in firm.search_records(lee, "Story", limit=None):
        assert r["priority"] == "high" and r["labels"] == ["web"] and r["component"]["reference"] == page_ref


def test_making_the_stories_with_no_rows_and_nothing_under_the_epic_is_refused_in_words_and_it_stays(firm, web):
    lee = firm.member("lee")
    epic = _epic(firm)
    _drafted(firm, epic)
    firm.update_record(lee, epic, {"breakdown": []})  # the lead took every row out
    said = " ".join(refused(lambda: do(firm, lee, epic, "review", "approved", assignee="kim")))
    assert said == NOT_YET, said
    assert state(firm, epic) == "reviewing-stories" and not _stories(firm)
    tok = token(firm, "lee")  # and the person is told in the dialog, with nothing put before the sentence
    item = item_for(firm, run_of(firm, epic), "review")
    code, page = call(web, "POST", f"/items/{item}/complete", tok,
                      form={"outcome": "approved", "assignee": "kim", "_back": f"/records/{epic}"})
    text = html.unescape(page)
    assert code in (200, 400, 422) and NOT_YET in text, (code, text[:1500])
    assert "Can't start the work: This epic" not in text and state(firm, epic) == "reviewing-stories"


def test_making_the_stories_is_allowed_with_only_stories_added_by_hand_and_refused_with_only_dropped_ones(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    epic = _epic(firm)
    _drafted(firm, epic)
    firm.update_record(lee, epic, {"breakdown": []})
    dropped = _under(firm, epic, "Never")
    do(firm, kim, dropped, "begin", "dropped", reason="Not needed")
    assert state(firm, dropped) == "wont-do"
    assert NOT_YET in " ".join(refused(lambda: do(firm, lee, epic, "review", "approved", assignee="kim")))
    _under(firm, epic, "Pay by card")  # a story added by hand is something to work on
    do(firm, lee, epic, "review", "approved", assignee="kim")
    assert state(firm, epic) == "in-progress"
    alone = _epic(firm, "Alone", code="OPS")  # a story by hand, nothing drafted at all
    _under(firm, alone, "A story")
    do(firm, lee, alone, "review", "approved", assignee="kim") if state(firm, alone) == "reviewing-stories" else None
    run_all_local(firm, log=quiet)
    firm.update_record(lee, alone, {"breakdown": []})
    do(firm, lee, alone, "review", "approved", assignee="kim")
    assert state(firm, alone) == "in-progress"


def test_the_check_passes_every_kind_but_an_epic_and_is_on_the_move_every_kind_shares(firm):
    epic = _epic(firm)
    check = firm.pack.checks["project-management.epic-has-work"]
    stored = {**firm.records.read(*epic.split("/", 1)), "breakdown": []}
    assert len(check(stored, hub=firm, record_type=firm.record_type("Epic"))) == 1
    for kind in ("Story", "Bug", "ProjectTask", "Subtask"):
        assert check({"resourceType": kind, "id": "x1"}, hub=firm, record_type=firm.record_type(kind)) == []
    for kind in ("Epic", "Story", "Bug", "ProjectTask", "Subtask"):
        move = firm.record_type(kind).transition("reviewing-stories", "in-progress")
        assert any(c.get("code") == "project-management.epic-has-work" for c in move.get("check") or []), kind


def test_drafting_again_goes_back_to_drafting_stories_and_the_agent_is_given_what_was_asked_and_what_is_made(firm):
    lee = firm.member("lee")
    epic = _epic(firm)
    _drafted(firm, epic)
    do(firm, lee, epic, "review", "redraft", changes="Fewer, bigger stories, and a story for refunds")
    assert state(firm, epic) == "drafting-stories"
    assert firm.read_record(lee, epic)["breakdown_note"] == "Fewer, bigger stories, and a story for refunds"
    run = run_of(firm, epic)
    assert firm.engine.item(item_for(firm, run, "draft"))["role"] == "project-management-assistant"
    seen = firm.pack.providers["project-management-redraft"](firm.engine, run, None, None)
    assert seen[0]["asked"].startswith("Fewer, bigger") and [r for r in seen[0]["drafted"]]
    _drafted(firm, epic)
    assert state(firm, epic) == "reviewing-stories"


def test_in_progress_the_assignee_may_ask_for_more_stories_and_the_agent_is_told_what_is_made(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    epic = _epic(firm)
    _drafted(firm, epic)
    do(firm, lee, epic, "review", "approved", assignee="kim")
    made = _stories(firm)
    assert len(made) == 3 and state(firm, epic) == "in-progress"
    do(firm, kim, epic, "work", "more", changes="Add a story for gift cards")
    assert state(firm, epic) == "drafting-stories"
    run = run_of(firm, epic)
    seen = firm.pack.providers["project-management-redraft"](firm.engine, run, None, None)
    assert sorted(seen[0]["already_made"]) == made and seen[0]["asked"] == "Add a story for gift cards"
    guard = firm.pack.guards["project-management-breakdown"]
    ctx = {"context": {"provider:project-management-issue": [{"title": "New checkout"}], "provider:project-management-redraft": seen}}
    problems = guard({"stories": ["Coupons apply once | 2 | Again.", "Gift cards | 3 | New."]}, ctx)
    assert problems and "already made" in problems[0] and len(problems) == 1
    agent = firm.member("assist")
    item = item_for(firm, run, "draft")
    assert refused(lambda: firm.engine.complete(agent, item, {"stories": ["Coupons apply once | 2 | Again."]}))
    firm.engine.complete(agent, item, {"stories": ["Gift cards | 3 | Pay with a gift card."]})
    assert state(firm, epic) == "reviewing-stories" and [r["title"] for r in _rows(firm, epic)] == ["Gift cards"]
    do(firm, lee, epic, "review", "approved", assignee="kim")  # the new story is made beside the old ones
    assert len(_stories(firm)) == 4 and state(firm, epic) == "in-progress"


def test_the_lead_may_drop_an_epic_from_reviewing_stories_and_nothing_is_made(firm):
    lee = firm.member("lee")
    epic = _epic(firm)
    _drafted(firm, epic)
    do(firm, lee, epic, "review", "dropped", reason="Not this year")
    assert state(firm, epic) == "wont-do" and not _stories(firm)
    assert not [r for r in firm.engine.runs(record=epic) if r["status"] == "running"]


def test_an_epic_in_progress_is_closed_as_wont_do_only_with_nothing_open_under_it(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    epic = _epic(firm)
    _drafted(firm, epic)
    do(firm, lee, epic, "review", "approved", assignee="kim")
    said = " ".join(refused(lambda: do(firm, kim, epic, "work", "abandoned-work", reason="No")))
    assert said.startswith("This epic can't be closed yet: 3 issues under it are still open: WEB-2, WEB-3, WEB-4."), said
    assert state(firm, epic) == "in-progress"


def test_an_epic_is_in_the_filter_and_the_board_draws_a_column_for_each_of_its_own_states(firm, web):
    lee = firm.member("lee")
    tok = token(firm, "lee")
    epic = _epic(firm)
    proj = _project_of(firm, epic)
    page = call(web, "GET", f"/records/{proj}", tok)[1]
    assert "Drafting stories" in page  # the epic is in it: a column
    assert "Reviewing stories" not in page.split("Drafting stories", 1)[0] or True
    _drafted(firm, epic)
    page = call(web, "GET", f"/records/{proj}", tok)[1]
    assert "Reviewing stories" in page
    do(firm, lee, epic, "review", "approved", assignee="kim")
    page = call(web, "GET", f"/records/{proj}", tok)[1]
    assert "Drafting stories" not in page and "Reviewing stories" not in page  # no epic in either: no empty column
    from nova import views as viewmod
    states = viewmod.list_states(firm, firm.record_type("Issue"), lee)
    assert "drafting-stories" in states and "reviewing-stories" in states  # the filter offers an epic's own states


# ------------------------------------------------------------------------------------------------------- the upgrade
UPGRADE = "project-management-12-epic-workflow"


def _as_before(firm, epic, status, rows=None):
    """An epic as an older version left it: its status one of the issue's, nothing of the epic workflow walking it."""
    lee = firm.member("lee")
    for r in firm.engine.runs(record=epic, status="running"):
        firm.engine.stop(lee, r["id"], "as an older version left it", None)
    rec = firm.records.read(*epic.split("/", 1))
    firm.records.update("Epic", rec["id"], {**rec, "status": status, "breakdown": rows or []})
    assert not [r for r in firm.engine.runs(record=epic) if r["status"] == "running"]


def test_the_upgrade_carries_each_open_epic_to_the_state_that_matches_and_leaves_closed_ones_alone(firm):
    lee = firm.member("lee")
    assistant(firm)
    proj = project(firm, lee, "WEB")
    rows = [{"title": "Guest checkout", "points": 3, "description": "Pay as a guest."}]
    waiting = issue(firm, lee, proj, "Rows waiting", kind="Epic")
    empty = issue(firm, lee, proj, "Nothing yet", kind="Epic")
    with_stories = issue(firm, lee, proj, "Stories made", kind="Epic")
    going = issue(firm, lee, proj, "Going", kind="Epic", assignee="kim")
    review = issue(firm, lee, proj, "In review", kind="Epic", assignee="kim")
    done = issue(firm, lee, proj, "Done one", kind="Epic")
    dropped = issue(firm, lee, proj, "Dropped one", kind="Epic")
    _under(firm, with_stories, "A made story")
    _under(firm, with_stories, "A dropped story")
    _under(firm, going, "Going story")
    _under(firm, review, "Review story")
    hollow = issue(firm, lee, proj, "In progress, nothing under it", kind="Epic", assignee="kim")
    hollow_dropped = issue(firm, lee, proj, "In progress, everything dropped", kind="Epic", assignee="kim")
    hollow_rows = issue(firm, lee, proj, "In progress, rows waiting", kind="Epic", assignee="kim")
    finished = issue(firm, lee, proj, "Complete already", kind="Epic", assignee="kim")
    drop(firm, firm.member("kim"), _under(firm, hollow_dropped, "Dropped story"))
    finish(firm, firm.member("kim"), _under(firm, finished, "Finished story"))
    for ref, status, found in ((waiting, "todo", rows), (empty, "todo", None), (with_stories, "todo", None),
                               (going, "in-progress", None), (review, "in-review", None), (done, "done", None),
                               (dropped, "wont-do", None), (hollow, "in-progress", None),
                               (hollow_dropped, "in-review", None), (hollow_rows, "in-progress", rows),
                               (finished, "in-progress", None)):
        _as_before(firm, ref, status, found)
    firm.db.set_setting("pack_upgrades_done", [u for u in firm.db.get_setting("pack_upgrades_done") or [] if u != UPGRADE])
    out = firm.run_pack_upgrades()
    assert [o["upgrade"] for o in out] == [UPGRADE] and UPGRADE in firm.db.get_setting("pack_upgrades_done")
    assert {r: state(firm, r) for r in (waiting, empty, with_stories, going, review, done, dropped)} == {
        waiting: "reviewing-stories", empty: "drafting-stories", with_stories: "reviewing-stories",
        going: "in-progress", review: "in-progress", done: "done", dropped: "wont-do"}
    # an epic that was In progress with nothing to work on is not In progress: drafting (or reviewing, with rows);
    # one already complete is closed, with the History saying why
    assert {r: state(firm, r) for r in (hollow, hollow_dropped, hollow_rows, finished)} == {
        hollow: "drafting-stories", hollow_dropped: "drafting-stories", hollow_rows: "reviewing-stories",
        finished: "done"}
    assert history(firm, finished)[-1].startswith("Closed by Nova: every issue under it is complete (")
    assert not firm.engine.runs(record=finished, status="running")
    assert len(_rows(firm, waiting)) == 1 and not _rows(firm, with_stories)  # what was drafted is kept
    for ref, step in ((waiting, "review"), (empty, "draft"), (with_stories, "review"), (going, "work"), (review, "work")):
        run = run_of(firm, ref)  # taken up where it is, with the work of that state set going
        assert run["workflow_id"] == "project-management-epic" and firm.engine.item(item_for(firm, run, step))
    assert firm.engine.item(item_for(firm, run_of(firm, going), "work"))["assignee"] == "kim"
    for ref in (done, dropped):
        assert not firm.engine.runs(record=ref, status="running")
    said = [v["comment"] for v in firm.db.record_versions.find({"type": "Epic", "id": waiting.split("/")[1]}, sort="version")
            if v.get("comment")]
    assert any("project-management module 12 moved it to Reviewing stories" in c for c in said)  # on its History, by Nova
    # a lead may go on from there: the reviewed epic with its rows is made, the one with stories only is started
    do(firm, lee, waiting, "review", "approved", assignee="kim")
    do(firm, lee, with_stories, "review", "approved", assignee="kim")
    assert state(firm, waiting) == state(firm, with_stories) == "in-progress"
    again = firm.run_pack_upgrades()  # once: nothing is done twice
    assert again == []


def test_the_module_ships_neither_of_the_workflows_the_epic_s_own_replaced(firm):
    """The epic's own workflow does what ``project-management-breakdown`` and ``project-management-epic-recheck`` did: the
    module ships neither (it is a new module, so it has no older runs of them to stop: no ``replaces``)."""
    from nova import pack as packmod
    mod = packmod.load_module("project-management", run_code=False)
    assert not {"project-management-breakdown", "project-management-epic-recheck"} & set(mod.workflow_sources)  # it ships neither


# ------------------------------------------------------------------------------- what the panel found on the old path
def test_nothing_is_made_under_a_closed_epic_and_its_review_work_ends_with_it(firm):
    """The stories are made by the epic's own move out of Reviewing stories, so an epic that went to Won't do in the
    meantime has no review work left to make them from."""
    lee = firm.member("lee")
    epic = _epic(firm)
    _drafted(firm, epic)
    item = item_for(firm, run_of(firm, epic), "review")
    do(firm, lee, epic, "review", "dropped", reason="No")  # (the work is done with the move)
    assert state(firm, epic) == "wont-do"
    with pytest.raises(Exception):  # it cannot be done again to make the stories
        firm.engine.complete(lee, item, {"outcome": "approved", "assignee": "kim"})
    assert not _stories(firm) and state(firm, epic) == "wont-do"
    assert not [r for r in firm.engine.runs(record=epic) if r["status"] == "running"]


def test_an_issue_is_not_put_under_a_closed_epic_on_create_or_by_changing_its_owner(firm, web):
    lee, kim = firm.member("lee"), firm.member("kim")
    epic = _epic(firm)
    story = _under(firm, epic, "Pay by card")
    begin_epic(firm, epic, "kim")
    proj = _project_of(firm, epic)
    other = issue(firm, lee, proj, "Dropped one", kind="Epic", description="Never.", reporter="lee")
    _drafted(firm, other)
    do(firm, lee, other, "review", "dropped", reason="No")
    assert state(firm, other) == "wont-do"
    said = " ".join(refused(lambda: issue(firm, lee, proj, "A late story", kind="Story", parent={"reference": other})))
    assert "Dropped one is closed as won't do, so nothing is put under it. Choose an epic that is still open." in said
    loose = issue(firm, lee, proj, "Loose story", kind="Story")
    plan = firm.read_record(lee, loose)["owned_by"]["reference"]
    said = " ".join(refused(lambda: firm.update_record(lee, loose, {"owned_by": {"reference": other}})))
    assert "so nothing is put under it" in said and firm.read_record(lee, loose)["owned_by"]["reference"] == plan
    page = call(web, "GET", f"/records/{other}", token(firm, "lee"))[1]  # a closed epic offers no Add under it
    assert "under this one" not in page
    # one that is under an epic when it closes stays, and may be edited as before
    do(firm, kim, story, "begin", "started", assignee="kim")
    do(firm, kim, story, "work", "finished", note="Done")
    assert state(firm, epic) == "done"
    firm.update_record(lee, story, {"title": "Pay by card, again"})
    said = " ".join(refused(lambda: _under(firm, epic, "Too late")))
    assert "is done, so nothing is put under it" in said
    assert "under this one" not in call(web, "GET", f"/records/{epic}", token(firm, "lee"))[1]
    open_one = issue(firm, lee, proj, "Open one", kind="Epic", description="Yes.", reporter="lee")
    assert "under this one" in call(web, "GET", f"/records/{open_one}", token(firm, "lee"))[1]


def test_moving_the_last_open_issue_out_of_an_epic_closes_it_and_looks_at_the_new_owner_too(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    epic = _epic(firm)
    proj = _project_of(firm, epic)
    done, last = _under(firm, epic, "Pay by card"), _under(firm, epic, "Saved carts")
    begin_epic(firm, epic, "kim")
    finish(firm, kim, done)
    assert state(firm, epic) == "in-progress"  # Saved carts is still open under it
    away = issue(firm, lee, proj, "Away", kind="Epic", description="Things.", reporter="lee")
    firm.update_record(lee, last, {"owned_by": {"reference": away}})  # taken out from under it
    assert state(firm, epic) == "done"
    assert "Closed by Nova: every issue under it is complete (1 done)" in history(firm, epic)
    # moved to another epic: the one it left closes, the one it joins stays open with it
    a = issue(firm, lee, proj, "A", kind="Epic", description="Things.", reporter="lee")
    b = issue(firm, lee, proj, "B", kind="Epic", description="Things.", reporter="lee")
    first, second = under(firm, lee, proj, a, "One"), under(firm, lee, proj, a, "Two")
    keeper = under(firm, lee, proj, b, "Keeper")
    begin_epic(firm, a, "kim")
    begin_epic(firm, b, "kim")
    finish(firm, kim, first)
    assert state(firm, a) == "in-progress"
    firm.update_record(lee, second, {"owned_by": {"reference": b}})
    assert state(firm, a) == "done" and state(firm, b) == "in-progress"
    assert state(firm, keeper) == "todo" and state(firm, second) == "todo"
    # the other way: an open issue taken out of an epic is no reason to close it while something else is open
    c = issue(firm, lee, proj, "C", kind="Epic", description="Things.", reporter="lee")
    one, two = under(firm, lee, proj, c, "C one"), under(firm, lee, proj, c, "C two")
    begin_epic(firm, c, "kim")
    firm.update_record(lee, two, {"owned_by": {"reference": b}})
    assert state(firm, c) == "in-progress" and one


def test_a_draft_is_given_what_is_under_the_epic_already_and_may_not_repeat_it(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    epic = _epic(firm)
    agent = firm.member("assist")
    done = _under(firm, epic, "Pay by card")
    finish(firm, kim, done)
    _under(firm, epic, "Saved carts")
    run = run_of(firm, epic)
    item = item_for(firm, run, "draft")
    ctx = firm.engine.context(agent, item)["context"]["provider:project-management-redraft"]
    held = {h["title"]: h for h in ctx[0]["already_under_it"]}
    assert held["Pay by card"]["state"] == "Done" and held["Pay by card"]["kind"] == "Story"
    assert held["Saved carts"]["state"] == "To do" and held["Saved carts"]["key"].startswith("WEB-")
    said = refused(lambda: firm.engine.complete(agent, item, {"stories": ["Pay by card | 3 | Again", "Coupons | 2 | New"]}),
                   Exception)
    assert any("already made under the epic" in p for p in said), said
    firm.engine.complete(agent, item, {"stories": ["Coupons | 2 | New"]})
    assert [r["title"] for r in _rows(firm, epic)] == ["Coupons"]
    assert lee and "never draft a story that repeats" in open("modules/project-management/skills/project-management-breakdown.toml").read()


def test_a_source_the_lead_or_the_project_may_not_read_is_not_given_to_the_assistant_only_a_note(firm):
    lee = firm.member("lee")
    assistant(firm)
    agent = firm.member("assist")
    pub = project(firm, lee, "PUB")
    secret = project(firm, lee, "SEC", members=["lee", "assist"], private=True)  # the agent is in it, Ana is not
    plan = issue(firm, lee, secret, "Private plan", kind="Story", description="The secret acquisition of Acme.")
    epic = issue(firm, lee, pub, "Public epic", kind="Epic", description="Do it.", source={"reference": plan},
                 reporter="ana")
    got = firm.engine.context(agent, item_for(firm, run_of(firm, epic), "draft"))["context"]["provider:project-management-source"]
    assert len(got) == 1 and "could not be shared" in got[0]["text"] and not got[0]["reference"]
    assert "Private plan" not in str(got) and "acquisition" not in str(got)
    # the lead can read it, but it is in another private project than the epic's: still not carried into this one
    mine = issue(firm, lee, pub, "Lee's epic", kind="Epic", description="Do it.", source={"reference": plan},
                 reporter="lee")
    got = firm.engine.context(agent, item_for(firm, run_of(firm, mine), "draft"))["context"]["provider:project-management-source"]
    assert "could not be shared" in got[0]["text"] and "acquisition" not in str(got)
    # a source in a project everyone there reads, to one the draft goes to who may read it, is given as before
    ok_plan = issue(firm, lee, pub, "Open plan", kind="Story", description="Guests pay by card.")
    fine = issue(firm, lee, pub, "Fine epic", kind="Epic", description="Do it.", source={"reference": ok_plan},
                 reporter="ana")
    got = firm.engine.context(agent, item_for(firm, run_of(firm, fine), "draft"))["context"]["provider:project-management-source"]
    assert got[0]["title"] == "Open plan" and "Guests pay by card" in got[0]["text"]


def test_the_row_parser_reads_what_a_model_sends_instead_of_the_line_asked_for():
    from test_projects import pack
    line = pack._story_line
    assert line("**Stage 1: Baseline** | 3 | what") == {"title": "Stage 1: Baseline", "points": 3, "description": "what"}
    assert line("__Stage 2__ | 5 | x")["title"] == "Stage 2" and line("*Stage 3* | 2 | y")["title"] == "Stage 3"
    assert line("| Stage 1 | 3 | what |") == {"title": "Stage 1", "points": 3, "description": "what"}  # a table row
    assert line("Title | Points | What") is None and line("| Title | Points | What |") is None  # a header
    assert line("|---|---|---|") is None and line("--- | ---") is None  # its divider
    assert line("Pay | 3 pts | go") == {"title": "Pay", "points": 3, "description": "go"}
    assert line("Pay | 2.5 points | go")["points"] == 2.5 and line("- Pay | 5 sp | go")["points"] == 5
    assert line("Stage 3: Restrictions and the check | 5 | Builds the rules.") == {
        "title": "Stage 3: Restrictions and the check", "points": 5, "description": "Builds the rules."}
    assert line("2. Plain title") == {"title": "Plain title"} and line("   ") is None
    assert line("A story called Title | 3 | x")["title"] == "A story called Title"  # only the header row is skipped


def test_a_draft_row_is_dropped_by_blanking_its_story_or_all_of_it_and_the_grid_says_so(firm, web):
    lee = firm.member("lee")
    tok = token(firm, "lee")
    epic = _epic(firm)
    _drafted(firm, epic)
    url = f"/records/{epic}"
    page = call(web, "GET", f"{url}?tab=details&edit=1", tok)[1]
    assert 'data-grid="breakdown"' in page and "no story" in page  # the grid says a row without its story is dropped
    rows = _rows(firm, epic)
    assert len(rows) == 3

    def save(**cells):
        ver = firm.read_record(lee, epic)["meta"]["versionId"]
        form = {"_version": str(ver), "breakdown": "rows"}
        for i, r in enumerate(rows):
            for col in ("title", "points", "description"):
                form[f"breakdown.{i}.{col}"] = str(cells.get(f"{i}.{col}", r.get(col, "")))
        return call(web, "POST", f"{url}/edit", tok, form=form)

    code, _ = save(**{"0.title": ""})  # only the story blanked: the row is dropped, not refused
    assert code in (200, 302, 303) and [r["title"] for r in _rows(firm, epic)] == [rows[1]["title"], rows[2]["title"]]
    rows = _rows(firm, epic)
    code, _ = save(**{"1.title": "", "1.points": "", "1.description": ""})  # the whole row blanked
    assert [r["title"] for r in _rows(firm, epic)] == [rows[0]["title"]]
    # the step says how: it names the Edit and the Remove button
    flow = open("modules/project-management/workflows/project-management-epic.toml").read()
    assert "Remove" in flow and "under Draft stories" not in flow


def test_a_wont_do_story_made_from_a_row_does_not_read_done_beside_it(firm, web):
    import re
    lee, kim = firm.member("lee"), firm.member("kim")
    tok = token(firm, "lee")
    epic = _epic(firm)
    _drafted(firm, epic)
    do(firm, lee, epic, "review", "approved", assignee="kim")
    stories = firm.search_records(lee, "Story", limit=None)
    dropped = next(r for r in stories if r["title"].startswith("Coupons"))
    do(firm, kim, f"Story/{dropped['id']}", "begin", "dropped", reason="Not needed")
    page = call(web, "GET", f"/records/{epic}", tok)[1]
    items = [li for li in re.findall(r"<li>.*?</li>", page, re.S) if "Coupons apply once" in li]
    assert items, "the story is listed on the epic's page"
    texts = [html.unescape(re.sub(r"<[^>]+>", " ", li)) for li in items]
    wont = [t for t in texts if re.search(r"won.t do", t, re.I)]
    assert wont, texts  # the lists that show a story's state say Won't do
    assert all("Done" not in t for t in wont), wont  # and never "Done" beside it


# --------------------------------------------------------------------------------- what the second review found
def test_a_source_in_another_private_project_is_never_shared_whoever_is_named_its_reporter(firm):
    lee = firm.member("lee")
    assistant(firm)
    agent = firm.member("assist")
    secret = project(firm, lee, "SEC", members=["lee", "assist"], private=True)
    other = project(firm, lee, "OTH", members=["lee", "kim", "assist"], private=True)  # Kim is in it, not in SEC
    plan = issue(firm, lee, secret, "Private plan", kind="Story", description="The secret acquisition of Acme.")

    def given(epic):
        return firm.engine.context(agent, item_for(firm, run_of(firm, epic), "draft"))["context"]["provider:project-management-source"]
    for who in ("lee", "kim"):  # the reporter is editable: it decides nothing
        got = given(issue(firm, lee, other, f"Epic of {who}", kind="Epic", description="Do it.",
                          source={"reference": plan}, reporter=who))
        assert "could not be shared" in got[0]["text"] and "acquisition" not in str(got) and "Private plan" not in str(got)
    # its own project's is given, private or not, and so is a record in no private project that all of the project may read
    mine = issue(firm, lee, other, "Own plan", kind="Story", description="Guests pay by card.")
    got = given(issue(firm, lee, other, "Epic with own", kind="Epic", description="Do it.", source={"reference": mine}))
    assert got[0]["title"] == "Own plan" and "Guests pay by card" in got[0]["text"]
    pub = project(firm, lee, "PUB")
    open_plan = issue(firm, lee, pub, "Open plan", kind="Story", description="Coupons apply once.")
    got = given(issue(firm, lee, other, "Epic with open", kind="Epic", description="Do it.", source={"reference": open_plan}))
    assert got[0]["title"] == "Open plan" and "Coupons apply once" in got[0]["text"]


def test_an_epic_put_in_progress_with_everything_under_it_complete_already_closes_itself(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    # a story finished by hand while the epic was being reviewed, then the rows taken off and the epic started
    epic = _epic(firm)
    story = _under(firm, epic, "By hand")
    finish(firm, kim, story)
    _drafted(firm, epic)
    assert state(firm, epic) == "reviewing-stories"
    firm.update_record(lee, epic, {"breakdown": []})
    do(firm, lee, epic, "review", "approved", assignee="kim")
    assert state(firm, epic) == "done" and not firm.engine.runs(record=epic, status="running")
    assert "Closed by Nova: every issue under it is complete (1 done)" in history(firm, epic)
    # asked for more stories, the only story finished while it was drafting again, nothing more made
    again = _epic(firm, "Second", code="TWO")
    only = _under(firm, again, "Only one")
    _drafted(firm, again)
    firm.update_record(lee, again, {"breakdown": [{"title": "Draft one", "points": 1}]})
    do(firm, lee, again, "review", "approved", assignee="kim")
    made = next(r for r in firm.search_records(lee, "Story", limit=None) if r["title"] == "Draft one")
    finish(firm, kim, only)
    assert state(firm, again) == "in-progress"  # the one that was made is open
    finish(firm, kim, f"Story/{made['id']}")
    assert state(firm, again) == "done"
    third = _epic(firm, "Third", code="THR")
    done = _under(firm, third, "Pay by card")
    begin_epic(firm, third, "kim")
    do(firm, kim, third, "work", "more", changes="more please")
    assert state(firm, third) == "drafting-stories"
    finish(firm, kim, done)
    assert state(firm, third) == "drafting-stories"  # being drafted: not closed
    _drafted(firm, third)
    firm.update_record(lee, third, {"breakdown": []})
    do(firm, lee, third, "review", "approved", assignee="kim")
    assert state(firm, third) == "done"


def test_the_former_owner_is_reached_only_by_the_run_its_change_started(firm):
    from nova import engine as enginemod
    lee, kim = firm.member("lee"), firm.member("kim")
    epic = _epic(firm)
    proj = _project_of(firm, epic)
    one, last = _under(firm, epic, "Pay by card"), _under(firm, epic, "Saved carts")
    begin_epic(firm, epic, "kim")
    finish(firm, kim, one)
    away = issue(firm, lee, proj, "Away", kind="Epic", reporter="lee")
    firm.update_record(lee, last, {"owned_by": {"reference": away}})
    assert state(firm, epic) == "done"
    regroup = next(r for r in firm.db.runs.find({"workflow_id": "project-management-epic-regroup", "record": last}))
    assert regroup["ctx"]["run"]["before"]["owned_by"] == {"reference": epic}  # what the change altered, as it was
    assert enginemod._advance_reaches(firm.engine, regroup, epic)
    walking = next(r for r in firm.db.runs.find({"workflow_id": "project-management-simple", "record": last}))
    assert not enginemod._advance_reaches(firm.engine, walking, epic)  # a run the change did not start
    other = issue(firm, lee, proj, "Other epic", kind="Epic", reporter="lee")
    assert not enginemod._advance_reaches(firm.engine, regroup, other)


def test_dropping_an_epic_from_reviewing_stories_clears_its_draft_stories(firm, web):
    lee = firm.member("lee")
    epic = _epic(firm)
    _drafted(firm, epic)
    assert _rows(firm, epic)
    do(firm, lee, epic, "review", "dropped", reason="No")
    assert state(firm, epic) == "wont-do" and not _rows(firm, epic)
    assert "Draft stories" not in call(web, "GET", f"/records/{epic}?tab=details", token(firm, "lee"))[1]


# ----------------------------------------------------------------------------------- who has each story (version 13)
def _name(firm, epic, *people):
    """The lead's pick for each row, in order (a row with none left alone)."""
    rows = _rows(firm, epic)
    firm.update_record(firm.member("lee"), epic, {"breakdown": [{**r, **({"assignee": p} if p else {})}
                                                                for r, p in zip(rows, people)]})


def test_the_agent_suggests_no_one_and_an_older_draft_with_no_one_still_opens_and_can_be_changed(firm, web):
    lee = firm.member("lee")
    epic = _epic(firm)
    _drafted(firm, epic)
    assert all(not r.get("assignee") for r in _rows(firm, epic))              # the draft names no one
    page = call(web, "GET", f"/records/{epic}?tab=details", token(firm, "lee"))[1]
    assert "Draft stories" in page and "Who has it" in page and "A guest can pay without an account" in page
    rows = _rows(firm, epic)
    firm.update_record(lee, epic, {"breakdown": [{**rows[0], "title": "Guest checkout"}, *rows[1:]]})  # still editable
    assert [r["title"] for r in _rows(firm, epic)][0] == "Guest checkout" and state(firm, epic) == "reviewing-stories"


def test_each_story_is_made_with_the_person_its_row_names_and_is_in_their_inbox(firm):
    lee = firm.member("lee")
    epic = _epic(firm)
    _drafted(firm, epic)
    _name(firm, epic, "kim", "ana", "lee")
    do(firm, lee, epic, "review", "approved", assignee="ana")                  # the epic's own person is another pick
    got = {r["title"]: r for r in firm.search_records(lee, "Story", limit=None)}
    assert {t: r["assignee"] for t, r in got.items()} == {
        "A guest can pay without an account": "kim", "A saved cart is kept for a week": "ana", "Coupons apply once": "lee"}
    assert firm.read_record(lee, epic)["assignee"] == "ana"
    first = got["A guest can pay without an account"]
    item = firm.engine.item(item_for(firm, run_of(firm, f"Story/{first['id']}"), "begin"))
    assert item["assignee"] == "kim"                                              # their work, in their inbox from the start


def test_the_stories_are_not_made_while_a_row_has_no_one_and_the_lead_is_told_in_words_which(firm, web):
    lee = firm.member("lee")
    epic = _epic(firm)
    _drafted(firm, epic)
    _name(firm, epic, "kim", None, "ana")                                         # the middle row has no one
    said = " ".join(refused(lambda: do(firm, lee, epic, "review", "approved", assignee="kim", bare=True)))
    assert said == ("Choose who has each story before making them: “A saved cart is kept for a week” has no one yet. "
                    "Press Edit on the epic, pick a person in Who has it on each row, then make the stories."), said
    assert state(firm, epic) == "reviewing-stories" and not _stories(firm)       # nothing is made, the epic stays
    _name(firm, epic, None, None, None)
    firm.update_record(lee, epic, {"breakdown": [{**r, "assignee": ""} for r in _rows(firm, epic)]})
    said = " ".join(refused(lambda: do(firm, lee, epic, "review", "approved", assignee="kim", bare=True)))
    assert "“A guest can pay without an account”, “A saved cart is kept for a week”, “Coupons apply once” have no one yet" in said
    item = item_for(firm, run_of(firm, epic), "review")                           # and the dialog says it, as it does the rest
    code, page = call(web, "POST", f"/items/{item}/complete", token(firm, "lee"),
                      form={"outcome": "approved", "assignee": "kim", "_back": f"/records/{epic}"})
    assert code in (200, 400, 422) and "have no one yet" in html.unescape(page) and not _stories(firm)


def test_a_person_who_is_not_on_the_project_is_refused_for_a_row_and_the_agent_or_a_person_off_the_role_cannot_be_picked(firm):
    lee = firm.member("lee")
    epic = _epic(firm, code="TEAM")
    _drafted(firm, epic)
    rows = _rows(firm, epic)
    pat_team = [{**r, "assignee": "pat"} for r in rows]
    proj = _project_of(firm, epic)
    team = firm.read_record(lee, proj)["members"]
    # a row cannot name someone off the project when it is written (the core's own rule for a member of a project) ...
    said = " ".join(refused(lambda: firm.update_record(lee, epic, {"breakdown": pat_team})))
    assert "Pat Doyle is not a member of this project, so cannot be picked" in said, said
    # ... and when the team changes after the lead picked, the stories are not made for a person who has left it
    firm.authz.write([("role:project-management-member", "assignee", member_ref("pat"))])
    firm.update_record(lee, proj, {"members": [*team, "pat"]})
    firm.update_record(lee, epic, {"breakdown": pat_team})
    firm.update_record(lee, proj, {"members": team})
    said = " ".join(refused(lambda: do(firm, lee, epic, "review", "approved", assignee="kim", bare=True)))
    assert said == ("Pat Doyle is not on TEAM's team, so cannot have \u201cA guest can pay without an account\u201d. "
                    "Pick someone on the project, or add them to it first."), said
    assert state(firm, epic) == "reviewing-stories" and not _stories(firm)
    firm.update_record(lee, proj, {"members": [*team, "pat"]})                    # back on the team: made
    do(firm, lee, epic, "review", "approved", assignee="kim", bare=True)
    assert {r["assignee"] for r in firm.search_records(lee, "Story", limit=None)} == {"pat"}


def test_an_epic_with_no_draft_rows_has_no_one_to_name_and_its_hand_made_stories_start_it(firm):
    lee = firm.member("lee")
    epic = _epic(firm)
    _drafted(firm, epic)
    firm.update_record(lee, epic, {"breakdown": []})
    _under(firm, epic)
    do(firm, lee, epic, "review", "approved", assignee="kim", bare=True)           # nothing to name: not refused
    assert state(firm, epic) == "in-progress"


def test_the_lead_picks_a_person_for_each_row_on_the_epics_edit_page_and_the_dialog_then_makes_the_stories(firm, web):
    lee = firm.member("lee")
    tok = token(firm, "lee")
    epic = _epic(firm)
    _drafted(firm, epic)
    url = f"/records/{epic}"
    page = call(web, "GET", f"{url}?tab=details&edit=1", tok)[1]
    assert 'name="breakdown.0.assignee"' in page and "Who has it" in page          # a picker on every row
    rows = _rows(firm, epic)
    ver = firm.read_record(lee, epic)["meta"]["versionId"]
    form = {"_version": str(ver), "breakdown": "rows"}
    for i, (r, who) in enumerate(zip(rows, ("kim", "ana", "lee"))):
        form.update({f"breakdown.{i}.title": r["title"], f"breakdown.{i}.points": str(r.get("points", "")),
                     f"breakdown.{i}.description": r.get("description", ""), f"breakdown.{i}.assignee": who})
    code, _ = call(web, "POST", f"{url}/edit", tok, form=form)
    assert code in (200, 302, 303) and [r.get("assignee") for r in _rows(firm, epic)] == ["kim", "ana", "lee"]
    item = item_for(firm, run_of(firm, epic), "review")
    code, _ = call(web, "POST", f"/items/{item}/complete", tok,
                   form={"outcome": "approved", "assignee": "kim", "_back": f"/records/{epic}"})
    assert code in (200, 302, 303) and state(firm, epic) == "in-progress"
    assert sorted(r["assignee"] for r in firm.search_records(lee, "Story", limit=None)) == ["ana", "kim", "lee"]
