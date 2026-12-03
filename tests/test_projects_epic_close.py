"""An epic closes by itself once everything under it, at every level, is complete (projects-epic-close), through its
project's own workflow and straight through a review; it is never closed, by automation or by hand, with something open
under it. These run on the core's ``record.advance`` (a workflow finishing the open work of a record's own run), which
the automation uses to take an epic along its workflow's edges."""

import pytest

from nova import engine as enginemod
from nova.hub import Invalid
from test_projects import do, firm, issue, project, refused, state  # noqa: F401 - firm is a fixture


def finish(h, who, ref, reviewer=None):
    """The issue worked from To do to Done as its assignee would, by its project's workflow: through a review by
    ``reviewer`` (not the one who did the work) where its project has one."""
    do(h, who, ref, "begin", "started", assignee=who["id"])
    if h.read_record(who, ref)["meta"]["workflow"] == "projects-review":
        reviewer = reviewer or ("lee" if who["id"] != "lee" else "kim")
        do(h, who, ref, "work", "finished", note="Done", assign={"projects-review/review": reviewer})
        do(h, h.member(reviewer), ref, "review", "approved", comment="Read it")
    else:
        do(h, who, ref, "work", "finished", note="Done")


def drop(h, who, ref):
    do(h, who, ref, "begin", "dropped", reason="Not needed")


def under(h, who, proj, parent, title, kind="Story", **more):
    return issue(h, who, proj, title, kind=kind, parent={"reference": parent}, **more)


def notices(h, words, to="lee"):
    return [r for r in h.db.items.find({"kind": "notice", "assignee": to}) if words in (r.get("title") or "")]


def runs_of(h, ref, wid):
    return [r for r in h.engine.runs(record=ref) if r["workflow_id"] == wid]


def history(h, ref):
    """The words the record's History carries on its moves (a version's comment), oldest first."""
    t, i = ref.split("/", 1)
    return [v["comment"] for v in h.db.record_versions.find({"type": t, "id": i}, sort="version") if v.get("comment")]


def test_an_epic_closes_once_everything_under_it_at_every_level_is_done_and_nested_epics_close_inside_out(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    outer = issue(firm, lee, web, "Platform", kind="Epic", assignee="ana")
    inner = under(firm, lee, web, outer, "Checkout", kind="Epic", assignee="kim")
    story = under(firm, lee, web, inner, "Pay by card")
    task = under(firm, lee, web, story, "Tokenise the card", kind="ProjectTask")
    elsewhere = under(firm, lee, web, outer, "Search")
    finish(firm, kim, task)
    assert state(firm, story) == "todo" and state(firm, inner) == "todo"  # the story under it is not done
    finish(firm, kim, story)
    assert state(firm, inner) == "done"  # everything under it is done: it went through In progress to Done
    assert state(firm, outer) == "todo"  # Search is still open under the outer one
    assert [r["status"] for r in runs_of(firm, inner, "projects-simple")] == ["completed"]  # by its own workflow
    assert "Closed by Nova: every issue under it is complete (2 done)" in history(firm, inner)  # the History says who
    finish(firm, kim, elsewhere)
    assert state(firm, outer) == "done"  # the inner epic was done, and Search: it follows from the inside out
    assert firm.read_record(lee, outer)["assignee"] == "ana"  # begun by the one who has it
    assert not runs_of(firm, outer, "projects-epic-recheck") and not runs_of(firm, inner, "projects-epic-recheck")  # its
    # own moves (begun, done) are not a person's: nothing looks again
    assert history(firm, outer)[-1] == "Closed by Nova: every issue under it is complete (4 done)"
    assert all(r["status"] == "completed" for r in runs_of(firm, story, "projects-epic-close"))
    assert firm.track.verify()["ok"]


def test_the_outer_epic_waits_for_the_inner_one_whichever_is_finished_first(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    outer = issue(firm, lee, web, "Platform", kind="Epic", assignee="ana")
    inner = under(firm, lee, web, outer, "Checkout", kind="Epic", assignee="kim")
    deep = under(firm, lee, web, inner, "Deep story")
    side = under(firm, lee, web, outer, "Side story")
    finish(firm, kim, side)
    assert (state(firm, inner), state(firm, outer)) == ("todo", "todo")  # the inner epic's story is still open
    finish(firm, kim, deep)
    assert (state(firm, inner), state(firm, outer)) == ("done", "done")  # both, in the one completing move


def test_an_epic_in_progress_closes_too_and_a_dropped_issue_counts_as_complete_when_one_is_done(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Checkout", kind="Epic", assignee="kim")
    do(firm, kim, epic, "begin", "started")  # begun already
    done_one, dropped = under(firm, lee, web, epic, "Pay by card"), under(firm, lee, web, epic, "Pay by cheque")
    drop(firm, kim, dropped)
    assert state(firm, epic) == "in-progress"  # one is still open
    finish(firm, kim, done_one)
    assert state(firm, epic) == "done"


def test_in_a_project_with_a_review_an_epic_closes_straight_through_it(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    ops = project(firm, lee, "OPS", "projects-review")
    todo = issue(firm, lee, ops, "From to do", kind="Epic", assignee="kim")
    first = under(firm, lee, ops, todo, "Order shelving")
    finish(firm, kim, first)  # reviewed by Lee, who did not do it
    assert state(firm, todo) == "done"  # To do, In progress, In review, Done: no one reviewed an epic by hand
    assert [r["status"] for r in runs_of(firm, todo, "projects-review")] == ["completed"]
    begun = issue(firm, lee, ops, "Begun", kind="Epic", assignee="kim")
    do(firm, kim, begun, "begin", "started")
    second = under(firm, lee, ops, begun, "Fit shelving")
    finish(firm, kim, second)
    assert state(firm, begun) == "done"
    in_review = issue(firm, lee, ops, "Sent for review", kind="Epic", assignee="kim")
    do(firm, kim, in_review, "begin", "started")
    do(firm, kim, in_review, "work", "finished", note="Planned", assign={"projects-review/review": "lee"})
    assert state(firm, in_review) == "in-review"  # someone sent the epic itself for review before its story was made
    third = under(firm, lee, ops, in_review, "Label shelving")
    finish(firm, kim, third)
    assert state(firm, in_review) == "done"


def test_an_epic_nobody_has_is_begun_by_the_lead_and_closed_and_the_history_says_so(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Nobody's epic", kind="Epic")  # no assignee, still to do
    story = under(firm, lee, web, epic, "Pay by card")
    dropped = under(firm, lee, web, epic, "Pay by cheque")
    drop(firm, kim, dropped)
    finish(firm, kim, story)
    assert state(firm, epic) == "done"
    assert firm.read_record(lee, epic)["assignee"] == "lee"  # the project's lead began it, for Nova
    assert history(firm, epic) == ["Started by Nova so it can be closed: every issue under it is complete (1 done, 1 won't do)",
                                   "Closed by Nova: every issue under it is complete (1 done, 1 won't do)"]
    assert not notices(firm, "nobody has the epic")


def test_an_epic_nobody_has_and_nobody_can_be_given_is_left_and_the_lead_is_told(firm, monkeypatch):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    monkeypatch.setitem(firm.pack.actions["projects.epic-settled"].__globals__, "_reviewer", lambda *a, **k: None)
    # (no one who works in the project)
    epic = issue(firm, lee, web, "Nobody's epic", kind="Epic")
    story = under(firm, lee, web, epic, "Pay by card")
    finish(firm, kim, story)
    assert state(firm, epic) == "todo"
    told = notices(firm, "nobody has the epic")
    assert len(told) == 1 and "WEB-1" in told[0]["title"] and told[0]["output"]["about"] == epic


@pytest.mark.parametrize("assigned", [True, False])
@pytest.mark.parametrize("flow, where", [("projects-simple", "todo"), ("projects-simple", "in-progress"),
                                         ("projects-review", "todo"), ("projects-review", "in-progress"),
                                         ("projects-review", "in-review")])
def test_an_epic_closes_in_every_state_it_can_be_in_assigned_or_not(firm, flow, where, assigned):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB", flow)
    epic = issue(firm, lee, web, "Checkout", kind="Epic", assignee="kim" if assigned or where != "todo" else None)
    if where != "todo":
        do(firm, kim, epic, "begin", "started")
    if where == "in-review":
        do(firm, kim, epic, "work", "finished", note="Planned", assign={"projects-review/review": "lee"})
    if not assigned and where != "todo":
        firm.update_record(lee, epic, {"assignee": None})  # whoever had it was taken off
        assert not firm.read_record(lee, epic).get("assignee")
    story = under(firm, lee, web, epic, "Pay by card")
    assert state(firm, epic) == where
    finish(firm, kim, story)
    assert state(firm, epic) == "done", (flow, where, assigned)
    assert history(firm, epic)[-1] == "Closed by Nova: every issue under it is complete (1 done)"


def leave_open(m):
    """What an epic that was complete before the upgrade looks like: the close finds nothing to move, so it is left."""
    advancing(m, lambda p: {"advanced": False, "why": "no open work", "code": "no-work"})


def test_an_epic_already_complete_stays_open_until_a_person_moves_it_and_then_it_closes(firm, monkeypatch):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Checkout", kind="Epic", assignee="kim")
    story = under(firm, lee, web, epic, "Pay by card")
    with monkeypatch.context() as m:
        leave_open(m)
        finish(firm, kim, story)
    assert state(firm, epic) == "todo"  # complete, and not closed: as an epic was before the upgrade
    assert not runs_of(firm, epic, "projects-epic-recheck")  # nothing looks again until a person moves it
    do(firm, kim, epic, "begin", "started")  # a person starts it
    assert state(firm, epic) == "done"
    assert history(firm, epic)[-1] == "Closed by Nova: every issue under it is complete (1 done)"
    assert all(r["status"] == "completed" for r in runs_of(firm, epic, "projects-epic-recheck"))
    # it was closed once the epic's own run had settled, after the step ended: the step says it was deferred, not that
    # it moved or told nobody, and the track says what came of it
    recheck = runs_of(firm, epic, "projects-epic-recheck")[0]
    assert recheck["ctx"]["close"] == {"moved": [], "told": [], "deferred": [epic]}
    later = firm.db.events.find({"action": "step.deferred", "run_id": recheck["id"]})
    assert [e["data"] for e in later] == [{"step": "close", "record": epic, "moved": True, "told": 0}]


def test_an_epic_already_complete_closes_when_a_person_moves_it_on_in_a_project_with_a_review(firm, monkeypatch):
    lee, kim = firm.member("lee"), firm.member("kim")
    ops = project(firm, lee, "OPS", "projects-review")
    epic = issue(firm, lee, ops, "Move", kind="Epic", assignee="kim")
    do(firm, kim, epic, "begin", "started")
    story = under(firm, lee, ops, epic, "Pack")
    with monkeypatch.context() as m:
        leave_open(m)
        finish(firm, kim, story)
    assert state(firm, epic) == "in-progress"
    do(firm, kim, epic, "work", "finished", note="Planned", assign={"projects-review/review": "lee"})  # sent for review
    assert state(firm, epic) == "done"  # not left in review: it was complete, so Nova took it on through
    assert history(firm, epic)[-1] == "Closed by Nova: every issue under it is complete (1 done)"


def test_a_person_starting_a_complete_epic_in_a_project_with_a_review_starts_exactly_one_recheck(firm, monkeypatch):
    """The recheck's own move on the way to Done (In review, made by the epic's own workflow for it) is not a person's, so
    it does not start the recheck again; a person's move by the work they did is theirs, whoever's workflow writes it."""
    lee, kim = firm.member("lee"), firm.member("kim")
    ops = project(firm, lee, "OPS", "projects-review")
    epic = issue(firm, lee, ops, "Move", kind="Epic", assignee="kim")
    story = under(firm, lee, ops, epic, "Pack")
    with monkeypatch.context() as m:
        leave_open(m)
        finish(firm, kim, story)
    assert state(firm, epic) == "todo"
    do(firm, kim, epic, "begin", "started")
    assert state(firm, epic) == "done"
    runs = runs_of(firm, epic, "projects-epic-recheck")
    assert len(runs) == 1 and runs[0]["status"] == "completed"
    heard = firm.db.events.find({"action": "record.transitioned", "subject": epic})
    assert [e["actor_kind"] for e in heard][0] == "automation"  # the workflow writes the move: the track says so


def test_a_move_no_person_made_does_not_start_the_recheck(firm):
    """An epic that is complete and open, moved by an automation (a pull request followed, here a stand-in workflow that
    advances it), is not closed by the recheck: only a person's move starts it."""
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Checkout", kind="Epic", assignee="kim")
    story = under(firm, lee, web, epic, "Pay by card")
    real = enginemod.CORE_ACTIONS["record.advance"]
    firm.engine  # noqa: B018
    from _pytest.monkeypatch import MonkeyPatch
    with MonkeyPatch.context() as m:
        advancing(m, lambda p: {"advanced": False, "why": "no open work", "code": "no-work"})
        finish(firm, kim, story)
    assert enginemod.CORE_ACTIONS["record.advance"] is real and state(firm, epic) == "todo"
    src = ('id = "stand-in-follow"\ntitle = "Follow"\nrecord = "Epic"\n[trigger]\nstarters = ["project-member"]\n'
           '[[input]]\nname = "target"\ntype = "string"\nrequired = true\n[start]\nlabel = "Go"\n[[start.do]]\n'
           'id = "move"\ntitle = "Move it"\naction = "record.advance"\n[start.do.params]\nref = "{{input.target}}"\n'
           'to = "in-progress"\n')
    firm.approve_workflow(lee, "stand-in-follow", firm.propose_workflow(kim, src, "stand-in")["version"])
    run = firm.engine.run(firm.engine.start(kim, "stand-in-follow", record=epic, inputs={"target": epic})["id"])
    assert run["steps"]["move"]["state"] == "done", run["steps"]["move"]
    assert state(firm, epic) == "in-progress"  # moved, and nothing closed it
    assert not runs_of(firm, epic, "projects-epic-recheck")


def test_an_epic_that_is_not_complete_is_left_alone_when_a_person_moves_it(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Checkout", kind="Epic", assignee="kim")
    under(firm, lee, web, epic, "Pay by card")  # still open
    do(firm, kim, epic, "begin", "started")
    assert state(firm, epic) == "in-progress"
    assert not history(firm, epic) and not notices(firm, "Nova could not close")
    only_dropped = issue(firm, lee, web, "Only dropped", kind="Epic", assignee="kim")
    drop(firm, kim, under(firm, lee, web, only_dropped, "Never"))
    do(firm, kim, only_dropped, "begin", "started")
    assert state(firm, only_dropped) == "in-progress"  # nothing under it is done: it is not closed
    empty = issue(firm, lee, web, "Nothing under it", kind="Epic", assignee="kim")
    do(firm, kim, empty, "begin", "started")
    assert state(firm, empty) == "in-progress"
    assert not [r for r in notices(firm, "everything under it was dropped") if r["output"]["about"] == empty]
    # (nobody is told of an epic a person just moved)


def test_an_epic_with_everything_under_it_dropped_stays_open_and_the_lead_is_told(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Checkout", kind="Epic", assignee="kim")
    a, b = under(firm, lee, web, epic, "Pay by card"), under(firm, lee, web, epic, "Pay by cheque")
    drop(firm, kim, a)
    assert not notices(firm, "everything under it was dropped")  # one is still open
    drop(firm, kim, b)
    assert state(firm, epic) == "todo"
    told = notices(firm, "everything under it was dropped")
    assert len(told) == 1 and told[0]["output"]["about"] == epic
    assert "Won't do" in told[0]["title"] and "add stories" in told[0]["title"]
    # once a person closes the epic itself, the notice is done with it
    do(firm, kim, epic, "begin", "dropped", reason="Nothing left to do")
    assert state(firm, epic) == "wont-do"
    assert not [r for r in firm.db.items.find({"kind": "notice", "assignee": "lee", "status": "open"})
                if r["output"] and r["output"].get("about") == epic]


def test_closing_an_epic_by_hand_is_refused_while_anything_under_it_is_open_at_any_level(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Checkout", kind="Epic", assignee="kim")
    story = under(firm, lee, web, epic, "Pay by card")
    deep = under(firm, lee, web, story, "Tokenise", kind="ProjectTask")
    do(firm, kim, epic, "begin", "started")
    for finishing in (lambda: do(firm, kim, epic, "work", "finished", note="Done"),  # as Done
                      lambda: do(firm, kim, epic, "work", "abandoned-work", reason="No")):  # or as Won't do
        said = " ".join(refused(finishing, Exception))
        assert said == "This epic can't be closed yet: 2 issues under it are still open: WEB-2, WEB-3.", said
        assert state(firm, epic) == "in-progress"
    finish(firm, kim, deep)  # the deepest is done, the story above it still is not
    assert " ".join(refused(lambda: do(firm, kim, epic, "work", "finished", note="Done"), Exception)) == (
        "This epic can't be closed yet: 1 issue under it is still open: WEB-2.")  # not behind "Can't finish the work:"
    # an epic of its own, with nothing under it, is closed by hand as ever
    alone = issue(firm, lee, web, "Alone", kind="Epic", assignee="kim")
    do(firm, kim, alone, "begin", "started")
    do(firm, kim, alone, "work", "finished", note="Done")
    assert state(firm, alone) == "done"
    # one whose issues were all dropped (the automation leaves it) is closed by hand, as Won't do or as Done
    quiet = issue(firm, lee, web, "Dropped under it", kind="Epic", assignee="kim")
    drop(firm, kim, under(firm, lee, web, quiet, "Never"))
    do(firm, kim, quiet, "begin", "started")
    do(firm, kim, quiet, "work", "abandoned-work", reason="Nothing came of it")
    assert state(firm, quiet) == "wont-do"


def test_a_hand_close_is_refused_in_a_review_project_too_and_a_story_a_bug_and_a_subtask_are_not_held(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    ops = project(firm, lee, "OPS", "projects-review")
    epic = issue(firm, lee, ops, "Move", kind="Epic", assignee="kim")
    under(firm, lee, ops, epic, "Pack")
    do(firm, kim, epic, "begin", "started")
    do(firm, kim, epic, "work", "finished", note="Planned", assign={"projects-review/review": "lee"})  # sent for review
    said = refused(lambda: do(firm, lee, epic, "review", "approved", comment="Fine"), Exception)  # but not made Done
    assert " ".join(said) == "This epic can't be closed yet: 1 issue under it is still open: OPS-2." \
        and state(firm, epic) == "in-review"  # nothing leads it: not "Can't review the work:"
    # the check is the epic's alone: a story, a bug or a task with a subtask open under it is closed as before
    web = project(firm, lee, "WEB")
    for kind in ("Story", "Bug", "ProjectTask"):
        parent = issue(firm, lee, web, f"A {kind}", kind=kind, assignee="kim")
        under(firm, lee, web, parent, "A step", kind="Subtask")
        do(firm, kim, parent, "begin", "started")
        do(firm, kim, parent, "work", "finished", note="Done")
        assert state(firm, parent) == "done", kind
    wont = issue(firm, lee, web, "Dropped with a step", kind="Story")
    under(firm, lee, web, wont, "A step", kind="Subtask")
    drop(firm, kim, wont)
    assert state(firm, wont) == "wont-do"


def test_the_check_names_the_open_issues_under_an_epic_and_passes_every_other_kind_at_once(firm):
    lee = firm.member("lee")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Checkout", kind="Epic")
    story = under(firm, lee, web, epic, "Pay by card")
    check = firm.pack.checks["projects.epic-open-under"]
    as_epic = {**firm.records.read(*epic.split("/", 1))}
    assert check(as_epic, hub=firm, record_type=firm.record_type("Epic")) == [
        "This epic can't be closed yet: 1 issue under it is still open: WEB-2."]
    as_story = {**firm.records.read(*story.split("/", 1))}
    assert check(as_story, hub=firm, record_type=firm.record_type("Story")) == []
    leaf = {**firm.records.read(*under(firm, lee, web, story, "A step", kind="Subtask").split("/", 1))}
    assert check(leaf, hub=firm, record_type=firm.record_type("Subtask")) == []
    # the rows are on Issue, so every kind has them, and an edge that makes the move keeps the check
    for kind in ("Epic", "Story", "Bug", "ProjectTask", "Subtask"):
        rt = firm.record_type(kind)
        for frm, to in (("in-progress", "done"), ("in-review", "done"), ("todo", "wont-do"), ("in-progress", "wont-do"),
                        ("in-review", "wont-do")):
            move = rt.transition(frm, to)
            assert move and any(c.get("code") == "projects.epic-open-under" for c in move.get("check") or []), (
                kind, frm, to)


def test_the_refusal_names_the_keys_in_natural_order_five_at_most_and_how_many_more(firm):
    lee = firm.member("lee")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Checkout", kind="Epic")
    keys = [firm.key_of(under(firm, lee, web, epic, f"Part {n}")) for n in range(11)]  # WEB-2 ... WEB-12
    assert keys[0] == "WEB-2" and keys[-1] == "WEB-12"
    check = firm.pack.checks["projects.epic-open-under"]
    said = check({**firm.records.read(*epic.split("/", 1))}, hub=firm, record_type=firm.record_type("Epic"))
    assert said == ["This epic can't be closed yet: 11 issues under it are still open: "
                    "WEB-2, WEB-3, WEB-4, WEB-5, WEB-6 and 6 more."]  # WEB-10 does not come before WEB-2


def test_the_refusal_sorts_keys_by_their_numbers_whatever_order_they_are_found_in(monkeypatch):
    mod = settled_module()
    hub = type("Hub", (), {"is_a": lambda self, t, base: True})()
    found = [{"id": f"i{n}", "meta": {"key": f"PLAT-{n}"}} for n in (12, 3, 10, 2, 21, 4, 1)]
    monkeypatch.setattr(mod, "open_under", lambda h, ref: found)
    said = mod.check_epic_open_under({"resourceType": "Epic", "id": "e1"}, hub, None)
    assert said == ["This epic can't be closed yet: 7 issues under it are still open: "
                    "PLAT-1, PLAT-2, PLAT-3, PLAT-4, PLAT-10 and 2 more."]


# ---------------------------------------------------------------- an epic that does not close, and what the lead hears
def advancing(monkeypatch, instead):
    """``record.advance`` as the epic close calls it, with ``instead(params)`` answering for the moves it names (a
    result, an exception to raise, or None to let the core do it)."""
    real = enginemod.CORE_ACTIONS["record.advance"]

    def advance(engine, run, step, params, actor):
        got = instead(params)
        if isinstance(got, Exception):
            raise got
        return got if got is not None else real(engine, run, step, params, actor)
    monkeypatch.setitem(enginemod.CORE_ACTIONS, "record.advance", advance)


def settled_module():
    from nova import pack as packmod
    return packmod.load_module("projects").module


@pytest.mark.parametrize("got, said", [
    ({"advanced": False, "why": "no edge there: nothing in 'Do the work' leads to done", "code": "no-edge"}, True),
    ({"advanced": False, "why": "'Review' decides on what an agent wrote: a person does it", "code": "draft-decision"}, True),
    ({"advanced": False, "why": "'Review' cannot be checked now", "code": "not-running"}, True),
    ({"advanced": False, "why": "no open work", "code": "no-work"}, False),
    ({"advanced": True, "why": "finished 'Do the work' by finished: it is done", "code": None}, False),
    # a result with no code: the words decide, as they did before there was one
    ({"advanced": False, "why": "no edge there: nothing in 'Do the work' leads to done"}, True),
    ({"advanced": False, "why": "no open work"}, False),
    ({"advanced": False, "why": "already done"}, False),
    ({"advanced": False, "why": "it is done, which is final"}, False)])
def test_a_move_that_did_not_happen_is_told_unless_there_was_nothing_to_do(got, said):
    assert settled_module()._stuck(got) is said


def test_the_lead_is_told_once_when_an_epic_s_move_does_not_happen_for_a_reason_that_matters(firm, monkeypatch):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Checkout", kind="Epic", assignee="kim")
    story = under(firm, lee, web, epic, "Pay by card")
    advancing(monkeypatch, lambda p: {"advanced": False, "code": "no-edge",
                                      "why": "no edge there: nothing in 'Do the work' leads to done"}
              if p["ref"] == epic else None)
    finish(firm, kim, story)
    assert state(firm, epic) == "todo"  # nothing moved it
    told = notices(firm, "Nova could not close it")
    assert len(told) == 1 and told[0]["output"]["about"] == epic
    assert told[0]["title"].startswith("WEB-1 Checkout: everything under it is complete, but Nova could not close it: ")
    assert "no edge there" in told[0]["title"] and told[0]["title"].endswith("Close it yourself on its page.")
    assert all(r["status"] == "completed" for r in runs_of(firm, story, "projects-epic-close"))  # a run that went through


def test_nothing_is_told_when_the_move_had_nothing_to_do(firm, monkeypatch):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Checkout", kind="Epic", assignee="kim")
    story = under(firm, lee, web, epic, "Pay by card")
    advancing(monkeypatch, lambda p: {"advanced": False, "why": "no open work", "code": "no-work"}
              if p["ref"] == epic else None)
    finish(firm, kim, story)
    assert state(firm, epic) == "todo" and not notices(firm, "Nova could not close it")


def test_an_inner_epic_stays_closed_when_the_move_of_the_one_outside_it_is_refused_and_the_lead_is_told(firm, monkeypatch):
    """The two are one chain of moves. A move that raises for the outer epic used to undo the inner one's close with it
    (the list was one savepoint), and the run was stuck on an urgent notice; now each epic's moves are their own."""
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    outer = issue(firm, lee, web, "Platform", kind="Epic", assignee="ana")
    inner = under(firm, lee, web, outer, "Checkout", kind="Epic", assignee="kim")
    story = under(firm, lee, web, inner, "Pay by card")
    advancing(monkeypatch, lambda p: Invalid("the answer has problems", ["the plan is not signed"])
              if p["ref"] == outer and p["to"] == "done" else None)
    finish(firm, kim, story)
    assert state(firm, inner) == "done"  # it stays closed
    assert state(firm, outer) == "todo"  # the outer one's moves stood or fell together: not left half way in progress
    told = notices(firm, "Nova could not close it")
    assert len(told) == 1 and "the plan is not signed" in told[0]["title"] and told[0]["output"]["about"] == outer
    assert not [r for r in firm.db.items.find({"kind": "notice", "priority": "urgent"})]  # no stuck run paged anyone
    assert all(r["status"] == "completed" for r in runs_of(firm, story, "projects-epic-close"))
    assert all(r["status"] == "completed" for r in runs_of(firm, inner, "projects-epic-close"))


def test_nested_epics_tell_the_lead_once_not_once_for_each_close_that_settles_the_outer_one(firm, monkeypatch):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    monkeypatch.setitem(firm.pack.actions["projects.epic-settled"].__globals__, "_reviewer", lambda *a, **k: None)
    outer = issue(firm, lee, web, "Platform", kind="Epic")  # nobody has it, and nobody can be given it
    inner = under(firm, lee, web, outer, "Checkout", kind="Epic", assignee="kim")
    story = under(firm, lee, web, inner, "Pay by card")
    finish(firm, kim, story)
    assert state(firm, inner) == "done" and state(firm, outer) == "todo"
    told = [r for r in notices(firm, "nobody has the epic") if r["output"]["about"] == outer]
    assert len(told) == 1, [r["title"] for r in told]


def test_an_overlay_s_own_kind_of_epic_is_held_and_closed_as_an_epic_is(firm, monkeypatch):
    """The module asks the hub whether a type is an Epic (``is_a``), not whether it is called Epic."""
    mod = settled_module()
    asked = []
    hub = type("Hub", (), {"is_a": lambda self, t, base: asked.append((t, base)) or t in ("Initiative", "Epic")})()
    monkeypatch.setattr(mod, "open_under", lambda h, ref: [{"id": "s1", "meta": {"key": "WEB-2"}}] if ref == "Initiative/i1" else [])
    check = mod.check_epic_open_under
    assert check({"resourceType": "Initiative", "id": "i1"}, hub, None) == [
        "This epic can't be closed yet: 1 issue under it is still open: WEB-2."]
    assert ("Initiative", "Epic") in asked
    assert check({"resourceType": "Story", "id": "s1"}, hub, None) == []  # a kind of story is not an epic
