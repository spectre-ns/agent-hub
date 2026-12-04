"""An epic closes by itself once everything under it, at every level, is complete (projects-epic-close), by its own
workflow's edge to Done, whichever workflow its project's issues walk; it is never closed, by automation or by hand,
with something open under it. These run on the core's ``record.advance`` (a workflow finishing the open work of a
record's own run), which the automation uses to take an epic along its workflow's edge."""

import pytest

from nova import engine as enginemod
from nova.hub import Invalid
from test_projects import begin_epic, do, firm, issue, project, refused, state, web  # noqa: F401 - firm, web are fixtures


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
    outer = issue(firm, lee, web, "Platform", kind="Epic")
    inner = under(firm, lee, web, outer, "Checkout", kind="Epic")
    story = under(firm, lee, web, inner, "Pay by card")
    task = under(firm, lee, web, story, "Tokenise the card", kind="ProjectTask")
    elsewhere = under(firm, lee, web, outer, "Search")
    begin_epic(firm, inner, "kim")
    begin_epic(firm, outer, "ana")
    finish(firm, kim, task)
    assert state(firm, story) == "todo" and state(firm, inner) == "in-progress"  # the story under it is not done
    finish(firm, kim, story)
    assert state(firm, inner) == "done"  # everything under it is done
    assert state(firm, outer) == "in-progress"  # Search is still open under the outer one
    assert [r["status"] for r in runs_of(firm, inner, "projects-epic")] == ["completed"]  # by its own workflow
    assert "Closed by Nova: every issue under it is complete (2 done)" in history(firm, inner)  # the History says who
    finish(firm, kim, elsewhere)
    assert state(firm, outer) == "done"  # the inner epic was done, and Search: it follows from the inside out
    assert firm.read_record(lee, outer)["assignee"] == "ana"  # kept, as the one who had it
    assert history(firm, outer)[-1] == "Closed by Nova: every issue under it is complete (4 done)"
    assert all(r["status"] == "completed" for r in runs_of(firm, story, "projects-epic-close"))
    assert firm.track.verify()["ok"]


def test_the_outer_epic_waits_for_the_inner_one_whichever_is_finished_first(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    outer = issue(firm, lee, web, "Platform", kind="Epic")
    inner = under(firm, lee, web, outer, "Checkout", kind="Epic")
    deep = under(firm, lee, web, inner, "Deep story")
    side = under(firm, lee, web, outer, "Side story")
    begin_epic(firm, inner, "kim")
    begin_epic(firm, outer, "ana")
    finish(firm, kim, side)
    assert (state(firm, inner), state(firm, outer)) == ("in-progress", "in-progress")  # the inner epic's story is open
    finish(firm, kim, deep)
    assert (state(firm, inner), state(firm, outer)) == ("done", "done")  # both, in the one completing move


def test_a_dropped_issue_counts_as_complete_when_one_is_done(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Checkout", kind="Epic")
    done_one, dropped = under(firm, lee, web, epic, "Pay by card"), under(firm, lee, web, epic, "Pay by cheque")
    begin_epic(firm, epic, "kim")
    drop(firm, kim, dropped)
    assert state(firm, epic) == "in-progress"  # one is still open
    finish(firm, kim, done_one)
    assert state(firm, epic) == "done"


def test_an_epic_still_being_drafted_or_reviewed_is_not_closed_and_what_is_above_it_waits(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    outer = issue(firm, lee, web, "Platform", kind="Epic")
    inner = under(firm, lee, web, outer, "Checkout", kind="Epic")  # never started: Drafting stories
    story = under(firm, lee, web, inner, "Pay by card")
    begin_epic(firm, outer, "ana")
    assert state(firm, inner) in ("drafting-stories", "reviewing-stories")
    finish(firm, kim, story)
    assert state(firm, inner) in ("drafting-stories", "reviewing-stories") and state(firm, outer) == "in-progress"
    assert not notices(firm, "Nova could not close it")


def test_in_a_project_with_a_review_an_epic_closes_the_same_way_its_own_workflow_has_no_review(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    ops = project(firm, lee, "OPS", "projects-review")
    epic = issue(firm, lee, ops, "From to do", kind="Epic")
    first = under(firm, lee, ops, epic, "Order shelving")
    begin_epic(firm, epic, "kim")
    finish(firm, kim, first)  # the story is reviewed by Lee, who did not do it; the epic is not reviewed by anyone
    assert state(firm, epic) == "done"
    assert [r["status"] for r in runs_of(firm, epic, "projects-epic")] == ["completed"]
    assert not runs_of(firm, epic, "projects-review")


def test_an_epic_nobody_has_in_progress_is_closed_all_the_same_and_the_history_says_so(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Nobody's epic", kind="Epic")
    story = under(firm, lee, web, epic, "Pay by card")
    dropped = under(firm, lee, web, epic, "Pay by cheque")
    begin_epic(firm, epic, "kim")
    firm.update_record(lee, epic, {"assignee": None})  # whoever had it was taken off
    assert not firm.read_record(lee, epic).get("assignee")
    drop(firm, kim, dropped)
    finish(firm, kim, story)
    assert state(firm, epic) == "done"
    assert history(firm, epic)[-1] == "Closed by Nova: every issue under it is complete (1 done, 1 won't do)"
    assert not notices(firm, "nobody has the epic")


@pytest.mark.parametrize("assigned", [True, False])
@pytest.mark.parametrize("flow", ["projects-simple", "projects-review"])
def test_an_epic_closes_assigned_or_not_in_a_project_on_either_workflow(firm, flow, assigned):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB", flow)
    epic = issue(firm, lee, web, "Checkout", kind="Epic")
    story = under(firm, lee, web, epic, "Pay by card")
    begin_epic(firm, epic, "kim")
    if not assigned:
        firm.update_record(lee, epic, {"assignee": None})
    assert state(firm, epic) == "in-progress"
    finish(firm, kim, story)
    assert state(firm, epic) == "done", (flow, assigned)
    assert history(firm, epic)[-1] == "Closed by Nova: every issue under it is complete (1 done)"


def leave_open(m):
    """What an epic that was complete before the upgrade looks like: the close finds nothing to move, so it is left."""
    advancing(m, lambda p: {"advanced": False, "why": "no open work", "code": "no-work"})


def test_an_epic_already_complete_before_the_upgrade_is_closed_when_the_next_issue_under_it_is_completed(firm, monkeypatch):
    """There is no recheck workflow now: an epic that was complete and open (the close found nothing to move) closes
    at the next issue completed under it, or by hand."""
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Checkout", kind="Epic")
    story = under(firm, lee, web, epic, "Pay by card")
    begin_epic(firm, epic, "kim")
    with monkeypatch.context() as m:
        leave_open(m)
        finish(firm, kim, story)
    assert state(firm, epic) == "in-progress"  # complete, and not closed
    extra = under(firm, lee, web, epic, "Pay by cheque")
    assert state(firm, epic) == "in-progress"
    finish(firm, kim, extra)
    assert state(firm, epic) == "done"
    assert history(firm, epic)[-1] == "Closed by Nova: every issue under it is complete (2 done)"
    by_hand = issue(firm, lee, web, "By hand", kind="Epic")
    done = under(firm, lee, web, by_hand, "Done story")
    begin_epic(firm, by_hand, "kim")
    with monkeypatch.context() as m:
        leave_open(m)
        finish(firm, kim, done)
    do(firm, kim, by_hand, "work", "finished", note="All done")  # a person closes it, as ever
    assert state(firm, by_hand) == "done"


def test_an_epic_that_is_not_complete_is_left_alone_when_something_under_it_is_completed(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Checkout", kind="Epic")
    first, second = under(firm, lee, web, epic, "Pay by card"), under(firm, lee, web, epic, "Pay by cheque")
    begin_epic(firm, epic, "kim")
    finish(firm, kim, first)  # still open under it
    assert state(firm, epic) == "in-progress"
    assert not [h for h in history(firm, epic) if h.startswith("Closed")] and not notices(firm, "Nova could not close")
    only_dropped = issue(firm, lee, web, "Only dropped", kind="Epic")
    never = under(firm, lee, web, only_dropped, "Never")
    begin_epic(firm, only_dropped, "kim")
    drop(firm, kim, never)
    assert state(firm, only_dropped) == "in-progress"  # nothing under it is done: it is not closed
    assert state(firm, second) == "todo"


def test_an_epic_with_everything_under_it_dropped_stays_open_and_the_lead_is_told(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Checkout", kind="Epic")
    a, b = under(firm, lee, web, epic, "Pay by card"), under(firm, lee, web, epic, "Pay by cheque")
    begin_epic(firm, epic, "kim")
    drop(firm, kim, a)
    assert not notices(firm, "everything under it was dropped")  # one is still open
    drop(firm, kim, b)
    assert state(firm, epic) == "in-progress"
    told = notices(firm, "everything under it was dropped")
    assert len(told) == 1 and told[0]["output"]["about"] == epic
    assert "Won't do" in told[0]["title"] and "add stories" in told[0]["title"]
    # once a person closes the epic itself, the notice is done with it
    do(firm, kim, epic, "work", "abandoned-work", reason="Nothing left to do")
    assert state(firm, epic) == "wont-do"
    assert not [r for r in firm.db.items.find({"kind": "notice", "assignee": "lee", "status": "open"})
                if r["output"] and r["output"].get("about") == epic]


def test_closing_an_epic_by_hand_is_refused_while_anything_under_it_is_open_at_any_level(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Checkout", kind="Epic")
    story = under(firm, lee, web, epic, "Pay by card")
    deep = under(firm, lee, web, story, "Tokenise", kind="ProjectTask")
    begin_epic(firm, epic, "kim")
    said = " ".join(refused(lambda: do(firm, kim, epic, "work", "abandoned-work", reason="No"), Exception))
    assert "This epic can't be closed yet: 2 issues under it are still open: WEB-2, WEB-3." in said, said
    assert state(firm, epic) == "in-progress"
    # (as Done there is no hand to do it: Nova closes the epic, and the same check holds the automation's move)
    check = firm.pack.checks["projects.epic-open-under"]
    assert check({**firm.records.read(*epic.split("/", 1))}, hub=firm, record_type=firm.record_type("Epic"))
    finish(firm, kim, deep)  # the deepest is done, the story above it still is not
    assert "This epic can't be closed yet: 1 issue under it is still open: WEB-2." in " ".join(
        refused(lambda: do(firm, kim, epic, "work", "abandoned-work", reason="No"), Exception))
    # one whose issues were all dropped (the automation leaves it) is closed by hand, as Won't do
    quiet_one = issue(firm, lee, web, "Dropped under it", kind="Epic")
    never = under(firm, lee, web, quiet_one, "Never")
    begin_epic(firm, quiet_one, "kim")
    drop(firm, kim, never)
    do(firm, kim, quiet_one, "work", "abandoned-work", reason="Nothing came of it")
    assert state(firm, quiet_one) == "wont-do"


def test_a_story_a_bug_and_a_subtask_are_not_held_by_what_is_open_under_them(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    # the check is the epic's alone: a story, a bug or a task with a subtask open under it is closed as before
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
                        ("in-review", "wont-do"), ("drafting-stories", "wont-do"), ("reviewing-stories", "wont-do")):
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
    epic = issue(firm, lee, web, "Checkout", kind="Epic")
    story = under(firm, lee, web, epic, "Pay by card")
    begin_epic(firm, epic, "kim")
    advancing(monkeypatch, lambda p: {"advanced": False, "code": "no-edge",
                                      "why": "no edge there: nothing in 'Do the work' leads to done"}
              if p["ref"] == epic else None)
    finish(firm, kim, story)
    assert state(firm, epic) == "in-progress"  # nothing moved it
    told = notices(firm, "Nova could not close it")
    assert len(told) == 1 and told[0]["output"]["about"] == epic
    assert told[0]["title"].startswith("WEB-1 Checkout: everything under it is complete, but Nova could not close it: ")
    assert "no edge there" in told[0]["title"] and told[0]["title"].endswith("Close it yourself on its page.")
    assert all(r["status"] == "completed" for r in runs_of(firm, story, "projects-epic-close"))  # a run that went through


def test_nothing_is_told_when_the_move_had_nothing_to_do(firm, monkeypatch):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Checkout", kind="Epic")
    story = under(firm, lee, web, epic, "Pay by card")
    begin_epic(firm, epic, "kim")
    advancing(monkeypatch, lambda p: {"advanced": False, "why": "no open work", "code": "no-work"}
              if p["ref"] == epic else None)
    finish(firm, kim, story)
    assert state(firm, epic) == "in-progress" and not notices(firm, "Nova could not close it")


def test_an_inner_epic_stays_closed_when_the_move_of_the_one_outside_it_is_refused_and_the_lead_is_told(firm, monkeypatch):
    """The two are one chain of moves. A move that raises for the outer epic used to undo the inner one's close with it
    (the list was one savepoint), and the run was stuck on an urgent notice; now each epic's moves are their own."""
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    outer = issue(firm, lee, web, "Platform", kind="Epic")
    inner = under(firm, lee, web, outer, "Checkout", kind="Epic")
    story = under(firm, lee, web, inner, "Pay by card")
    begin_epic(firm, inner, "kim")
    begin_epic(firm, outer, "ana")
    advancing(monkeypatch, lambda p: Invalid("the answer has problems", ["the plan is not signed"])
              if p["ref"] == outer and p["to"] == "done" else None)
    finish(firm, kim, story)
    assert state(firm, inner) == "done"  # it stays closed
    assert state(firm, outer) == "in-progress"  # the outer one is left where it got to
    told = notices(firm, "Nova could not close it")
    assert len(told) == 1 and "the plan is not signed" in told[0]["title"] and told[0]["output"]["about"] == outer
    assert not [r for r in firm.db.items.find({"kind": "notice", "priority": "urgent"})]  # no stuck run paged anyone
    assert all(r["status"] == "completed" for r in runs_of(firm, story, "projects-epic-close"))
    assert all(r["status"] == "completed" for r in runs_of(firm, inner, "projects-epic-close"))


def test_nested_epics_tell_the_lead_once_not_once_for_each_close_that_settles_the_outer_one(firm, monkeypatch):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    outer = issue(firm, lee, web, "Platform", kind="Epic")
    inner = under(firm, lee, web, outer, "Checkout", kind="Epic")
    story = under(firm, lee, web, inner, "Pay by card")
    begin_epic(firm, inner, "kim")
    begin_epic(firm, outer, "ana")
    advancing(monkeypatch, lambda p: {"advanced": False, "code": "no-edge", "why": "no edge there"}
              if p["ref"] == outer else None)
    finish(firm, kim, story)
    assert state(firm, inner) == "done" and state(firm, outer) == "in-progress"
    told = [r for r in notices(firm, "Nova could not close it") if r["output"]["about"] == outer]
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


def follow_notices(h, ref, to):
    """The notices that tell ``to`` that a record they follow changed (``nova/following.py``)."""
    return [r for r in h.db.items.find({"kind": "notice", "assignee": to}) if (r.get("output") or {}).get("follows") == ref]


def test_nova_closing_an_epic_tells_each_person_who_follows_it_that_someone_else_moved_it(firm):
    """Ana, who has the epic (its type's ``followers``), and Kim, who follows it by choice, are told when Nova closes it:
    the move is the workflow's, not theirs (Kim finished the last story), so each notice counts one more change."""
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Platform", kind="Epic")
    story = under(firm, lee, web, epic, "Pay by card")
    begin_epic(firm, epic, "ana")
    firm.following.follow(kim, epic)
    before = {who: sum(int(r.get("repeats") or 1) for r in follow_notices(firm, epic, who)) for who in ("ana", "kim")}
    finish(firm, kim, story)
    assert state(firm, epic) == "done" and "Closed by Nova" in history(firm, epic)[-1]
    for who in ("ana", "kim"):
        told = follow_notices(firm, epic, who)
        assert len(told) == 1 and told[0]["status"] == "open", who            # one open notice, however many changes
        assert int(told[0]["repeats"]) > before[who], who                    # and the close is counted in it
        assert told[0]["title"].startswith(f"{firm.key_of(epic)}:")
    last = [e for e in firm.db.events.find({"subject": epic, "action": "follow.told"}) if "kim" in e["data"]["told"]][-1]
    assert sorted(last["data"]["told"]) == ["ana", "kim"] and str(last["actor"]).startswith("workflow:")   # Nova's move
    assert firm.track.verify()["ok"]


def closed_notices(h, to="lee"):
    return [r for r in h.db.items.find({"kind": "notice", "assignee": to}) if (r.get("output") or {}).get("closed")]


def test_when_nova_closes_an_epic_its_lead_is_told_and_the_notice_stays_on_their_work_after_the_epic_is_done(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Platform", kind="Epic")
    story = under(firm, lee, web, epic, "Pay by card")
    begin_epic(firm, epic, "ana")
    assert not closed_notices(firm)
    finish(firm, kim, story)                                     # Kim finishes the last story: Nova closes the epic
    assert state(firm, epic) == "done"
    (told,) = closed_notices(firm)
    assert told["title"] == f"Nova closed {firm.key_of(epic)}: everything under it is done"
    assert told["status"] == "open" and told["output"]["closed"] == epic and not told["output"].get("about")
    assert firm.db.runs.get(told["run_id"])["record"] == epic    # it opens the epic, from Your work
    assert not closed_notices(firm, "kim") and not closed_notices(firm, "ana")   # the lead is told, not everyone
    firm.engine.close_notices_about([epic], firm.member("lee"), None, "the epic is done")   # what a completed record does
    assert [r["status"] for r in closed_notices(firm)] == ["open"]                      # it is not about the epic: it stays
    assert firm.track.verify()["ok"]


def test_a_lead_who_follows_the_epic_is_told_of_its_close_once_in_the_one_follow_notice(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Platform", kind="Epic")
    story = under(firm, lee, web, epic, "Pay by card")
    begin_epic(firm, epic, "ana")
    firm.following.follow(lee, epic)
    finish(firm, kim, story)
    both = [r for r in firm.db.items.find({"kind": "notice", "assignee": "lee"})
            if (r.get("output") or {}).get("follows") == epic or (r.get("output") or {}).get("closed") == epic]
    assert len(both) == 1 and both[0]["title"].startswith("Nova closed ") and both[0]["status"] == "open"
    assert both[0]["output"]["follows"] == epic and both[0]["output"]["closed"] == epic


def test_a_lead_who_closes_the_epic_by_hand_is_not_told_that_nova_closed_it(firm):
    lee = firm.member("lee")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Checkout", kind="Epic")
    never = under(firm, lee, web, epic, "Never")
    begin_epic(firm, epic, "lee")
    drop(firm, lee, never)                                       # nothing done under it: Nova leaves it open
    do(firm, lee, epic, "work", "abandoned-work", reason="Nothing came of it")
    assert state(firm, epic) == "wont-do"
    assert not closed_notices(firm) and not notices(firm, "Nova closed")


def test_the_notice_of_a_close_is_a_row_on_your_work_that_opens_the_epic_after_it_is_done(firm, web):
    from test_web import call, token
    lee, kim = firm.member("lee"), firm.member("kim")
    proj = project(firm, lee, "WEB")
    epic = issue(firm, lee, proj, "Platform", kind="Epic")
    story = under(firm, lee, proj, epic, "Pay by card")
    begin_epic(firm, epic, "ana")
    finish(firm, kim, story)
    assert state(firm, epic) == "done"
    (told,) = closed_notices(firm)
    code, page = call(web, "GET", "/", token(firm, "lee"))
    assert code == 200
    row = next(r for r in page.split("<tr>") if told["id"] in r)
    assert f"Nova closed {firm.key_of(epic)}: everything under it is done" in row
    assert f'href="/items/{told["id"]}"' in row and f'href="/records/{epic}#work"' in row
