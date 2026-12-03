"""``record.advance``: a workflow finishes the open work of another record's own workflow, by the edge that leads to a
named state, with that edge's automations and checks. A record's status is its own workflow's to write (another
workflow's ``record.update`` of it is refused), so this is how one workflow closes work another walks.

The test workflow is a chore: waiting (a task with two edges, one of them to the end), working (a task with a required
answer), checking (a signed decision), finished. The type's own moves ask for hours and a reason where the edges lead
on, so a refused move can be shown.
"""

import pytest

from conftest import M, item_for
from nova import web_access
from nova.following import following_of

CHORE = '''id = "Chore"
data_class = "visits"
title = "{title}"
{top}
[[field]]
name = "title"
required = true
[[field]]
name = "trail"
[[field]]
name = "hours"
type = "number"
[[field]]
name = "reason"
[[field]]
name = "status"
type = "choice"
choices = ["waiting", "working", "checking", "finished"]
[lifecycle]
field = "status"
initial = "waiting"
abandoned = { "waiting" = "waiting", "working" = "working", "checking" = "checking" }
[[lifecycle.transition]]
from = ["working"]
to = "checking"
by = "workflow"
requires = ["hours"]
[[lifecycle.transition]]
from = ["waiting"]
to = "finished"
by = "workflow"
requires = ["reason"]
'''

CHORE_FLOW = '''id = "chore-flow"
title = "Chore"
record = "Chore"
[trigger]
starters = ["physician"]
[start]
to = "waiting"
[[state]]
id = "waiting"
label = "Waiting"
[[state.work]]
id = "take"
title = "Take it up"
kind = "task"
role = "physician"
[[state.work.fields]]
name = "note"
type = "text"
[[edge]]
id = "took"
label = "Start it"
from = "waiting"
to = "working"
[[edge.do]]
id = "mark"
title = "Note that it started"
action = "record.update"
[edge.do.params]
set = { trail = "started" }
[[edge]]
id = "skip"
label = "Skip it"
from = "waiting"
to = "finished"
[[state]]
id = "working"
label = "Working"
[[state.work]]
id = "do"
title = "Do it"
kind = "task"
role = "physician"
[[state.work.fields]]
name = "note"
type = "text"
required = true
[[edge]]
id = "did"
label = "Done"
from = "working"
to = "checking"
[[state]]
id = "checking"
label = "Checking"
[[state.work]]
id = "check"
title = "Check it"
kind = "gate"
role = "physician"
meaning = "I checked it"
[[edge]]
id = "pass"
from = "checking"
to = "finished"
[[edge]]
id = "fail"
from = "checking"
to = "working"
[[state]]
id = "finished"
label = "Finished"
'''

CLOSER = '''id = "{wid}"
title = "Close chores"
[trigger]
starters = ["physician"]
[[input]]
name = "target"
type = "string"
required = true
[start]
label = "Go"
[[start.do]]
id = "close"
title = "Advance it"
action = "record.advance"
[start.do.params]
ref = "{{input.target}}"
to = "{to}"
'''


@pytest.fixture
def chores(hub):
    rana, amara = M(hub, "rana"), M(hub, "dr-amara")
    flow = 'workflow = { id = "chore-flow", when = "record.status in [\'waiting\', \'working\', \'checking\']" }'
    hub.approve(amara, "type", "Chore", hub.propose("type", rana, CHORE.replace("{top}", ""), "chores")["version"])
    hub.approve_workflow(amara, "chore-flow", hub.propose_workflow(rana, CHORE_FLOW, "chores")["version"])
    hub.approve(amara, "type", "Chore", hub.propose("type", rana, CHORE.replace("{top}", flow), "walked")["version"])
    hub._closers = 0
    return hub


def _chore(hub, title="Sweep", **more):
    return f"Chore/{hub.create_record(M(hub, 'dr-amara'), 'Chore', {'title': title, **more})['id']}"


def _status(hub, ref):
    return hub.records.read(*ref.split("/", 1))["status"]


def _run(hub, ref):
    return hub.db.runs.find_one({"workflow_id": "chore-flow", "record": ref, "status": "running"})


def _go(hub, ref, to, params="", wid=None):
    """Start a workflow that does only ``record.advance`` on ``ref`` to ``to`` (``params``: more of its table, in
    TOML), and give back its run."""
    hub._closers += 1
    wid = wid or f"close-{hub._closers}"
    src = CLOSER.replace("{wid}", wid).replace("{to}", to) + params
    rana, amara = M(hub, "rana"), M(hub, "dr-amara")
    hub.approve_workflow(amara, wid, hub.propose_workflow(rana, src, "closer")["version"])
    return hub.engine.run(hub.engine.start(amara, wid, inputs={"target": ref})["id"])


def _said(hub, run):
    """What the calling step said (its output), or its error."""
    st = run["steps"]["close"]
    return run["ctx"]["close"] if st["state"] == "done" else st


# -------------------------------------------------------------------------------------------------- the edge taken
def test_a_task_with_several_edges_is_finished_by_the_edge_that_leads_to_the_state(chores):
    hub = chores
    ref = _chore(hub)
    walked = _run(hub, ref)
    item = item_for(hub, walked, "take")
    run = _go(hub, ref, "working")
    said = _said(hub, run)
    assert said["advanced"] is True and "start it" in said["why"] and said["why"].endswith("it is working")
    assert _status(hub, ref) == "working"  # its own workflow moved it, by the edge
    assert hub.records.read(*ref.split("/", 1))["trail"] == "started"  # the edge's own automations ran
    after = hub.engine.run(walked["id"])
    assert after["steps"]["take"]["state"] == "done" and after["ctx"]["take"]["outcome"] == "took"
    assert after["steps"]["do"]["state"] == "active"  # the work placed in the next state
    assert hub.db.items.get(item)["status"] == "open"  # the same item went on to it, as when a person finishes
    assert hub.engine.item(item)["step_id"] == "do"


def test_the_edge_chosen_is_the_one_that_leads_there(chores):
    hub = chores
    ref = _chore(hub, reason="not needed")
    run = _go(hub, ref, "finished")  # the other edge out of waiting: it skips the work
    assert _said(hub, run)["advanced"] is True
    after = hub.engine.run(_run_any(hub, ref)["id"])
    assert _status(hub, ref) == "finished" and after["ctx"]["take"]["outcome"] == "skip"
    assert hub.records.read(*ref.split("/", 1)).get("trail") in (None, "")  # the other edge's automations did not run


def _run_any(hub, ref):
    return hub.db.runs.find_one({"workflow_id": "chore-flow", "record": ref})


# ------------------------------------------------------------------------------------ History and the track name it
def test_history_and_the_track_say_which_workflow_did_it(chores):
    hub = chores
    ref = _chore(hub)
    walked = _run(hub, ref)
    item = item_for(hub, walked, "take")
    run = _go(hub, ref, "working", wid="close-and-say")
    actor = f"workflow:close-and-say@v{run['version']}"
    hist = next(h for h in hub.db.items.get(item)["history"] if h["step"] == "take")
    assert hist["by"] == actor and hist["outcome"] == "took" and hist["done_at"]
    done = hub.db.events.find_one({"action": "item.completed", "run_id": walked["id"], "data.step": "take"})
    assert done["actor"] == actor and done["actor_kind"] == "automation" and done["data"]["output"]["outcome"] == "took"
    took = hub.db.events.find_one({"action": "item.claimed", "run_id": walked["id"], "data.step": "take"})
    assert took["actor"] == actor and took["data"]["how"] == f"taken by {actor}"
    ctx = hub.engine.run(walked["id"])["ctx"]["take"]
    assert ctx["by"] == actor and ctx["by_kind"] == "automation"
    ran = hub.db.events.find_one({"action": "action.ran", "run_id": run["id"]})
    assert ran["data"]["output"]["advanced"] is True


# ---------------------------------------------------------------------------------------------- the answer's fields
def test_the_work_s_fields_are_answered_by_the_answer_and_checked_as_a_person_s_is(chores):
    hub = chores
    ref = _chore(hub, hours=2)
    _go(hub, ref, "working")
    run = _go(hub, ref, "checking", '[start.do.params.answer]\nnote = "Swept the yard"\n')
    assert _said(hub, run)["advanced"] is True and _status(hub, ref) == "checking"
    assert hub.engine.run(_run(hub, ref)["id"])["ctx"]["do"]["note"] == "Swept the yard"


def test_an_answer_that_does_not_pass_fails_the_calling_step_and_changes_nothing(chores):
    hub = chores
    ref = _chore(hub, hours=2)
    _go(hub, ref, "working")
    run = _go(hub, ref, "checking")  # the work's note is required: the answer has none
    st = run["steps"]["close"]
    assert st["state"] == "failed" and "Note is required" in st["error"]
    assert _status(hub, ref) == "working" and hub.engine.run(_run(hub, ref)["id"])["steps"]["do"]["state"] == "active"
    run = _go(hub, ref, "checking", '[start.do.params.answer]\nnotes = "typed wrong"\n')  # a field it has not
    assert run["steps"]["close"]["state"] == "failed" and "has no field notes" in run["steps"]["close"]["error"]
    assert _status(hub, ref) == "working"


def test_answer_and_assign_are_tables(chores):
    hub = chores
    ref = _chore(hub)
    run = _go(hub, ref, "working", 'answer = "no"\n')
    assert run["steps"]["close"]["state"] == "failed" and "answer is a table" in run["steps"]["close"]["error"]
    run = _go(hub, ref, "working", 'assign = "dr-liam"\n')
    assert run["steps"]["close"]["state"] == "failed" and "assign is a table" in run["steps"]["close"]["error"]
    assert _status(hub, ref) == "waiting"


def test_the_work_a_move_sets_going_is_given_to_the_person_chosen(chores):
    hub = chores
    ref = _chore(hub)
    run = _go(hub, ref, "working", '[start.do.params.assign]\n"chore-flow/do" = "dr-liam"\n')
    assert _said(hub, run)["advanced"] is True
    item = hub.db.items.find_one({"run_id": _run(hub, ref)["id"], "kind": {"$ne": "notice"},
                                  "status": {"$in": ["open", "claimed"]}})
    assert item["step_id"] == "do" and item["assignee"] == "dr-liam"


def test_a_pick_of_someone_who_does_not_hold_the_role_fails_the_step(chores):
    hub = chores
    ref = _chore(hub, hours=1)
    _go(hub, ref, "working")
    run = _go(hub, ref, "checking", '[start.do.params.answer]\nnote = "x"\n[start.do.params.assign]\n'
                                    '"chore-flow/check" = "jo"\n')  # jo is front desk
    st = run["steps"]["close"]
    assert st["state"] == "failed" and "physician" in st["error"]
    assert _status(hub, ref) == "working" and hub.engine.run(_run(hub, ref)["id"])["steps"]["do"]["state"] == "active"


# ------------------------------------------------------------------------------------------ the move's own checks
def test_an_edge_whose_move_requires_a_value_fails_the_calling_step_until_it_is_there(chores):
    hub = chores
    ref = _chore(hub)  # the move to finished requires a reason; the move to checking, hours
    run = _go(hub, ref, "finished")
    st = run["steps"]["close"]
    assert st["state"] == "failed" and "reason" in st["error"].lower()
    assert _status(hub, ref) == "waiting"
    assert hub.engine.run(_run(hub, ref)["id"])["steps"]["take"]["state"] == "active"  # nothing was done
    assert hub.db.events.find_one({"action": "item.completed", "run_id": _run(hub, ref)["id"]}) is None
    hub.update_record(M(hub, "dr-amara"), ref, {"reason": "Not needed"})
    assert _said(hub, _go(hub, ref, "finished"))["advanced"] is True
    assert _status(hub, ref) == "finished"


def test_the_requirement_of_a_one_way_edge_is_checked_before_the_work_is_taken(chores):
    hub = chores
    ref = _chore(hub)
    _go(hub, ref, "working")
    run = _go(hub, ref, "checking", '[start.do.params.answer]\nnote = "done"\n')  # hours are not on the chore
    st = run["steps"]["close"]
    assert st["state"] == "failed" and "hours" in st["error"].lower()
    assert _status(hub, ref) == "working"
    walked = _run(hub, ref)
    assert walked["steps"]["do"]["state"] == "active"
    hub.update_record(M(hub, "dr-amara"), ref, {"hours": 3})
    run = _go(hub, ref, "checking", '[start.do.params.answer]\nnote = "done"\n')
    assert _said(hub, run)["advanced"] is True and _status(hub, ref) == "checking"


# --------------------------------------------------------------------------------------- what it does not take
def test_a_decision_is_never_taken(chores):
    hub = chores
    ref = _chore(hub, hours=1)
    _go(hub, ref, "working")
    _go(hub, ref, "checking", '[start.do.params.answer]\nnote = "done"\n')
    run = _go(hub, ref, "finished")
    said = _said(hub, run)
    assert said["advanced"] is False and "decision" in said["why"]
    assert _status(hub, ref) == "checking"
    assert hub.engine.run(_run(hub, ref)["id"])["steps"]["check"]["state"] == "active"  # a person's to decide
    gate = item_for(hub, _run(hub, ref), "check")
    hub.engine.claim(M(hub, "dr-amara"), gate)
    hub.engine.decide(M(hub, "dr-amara"), gate, "pass")
    assert _status(hub, ref) == "finished"


def test_work_that_decides_on_what_an_agent_wrote_from_outside_words_is_never_taken(chores, monkeypatch):
    """The rule itself is ``web_access.decides_on_draft`` (tests/test_web_work.py); here the engine asks it, before
    anything is taken, and answers ``advanced`` false rather than an error."""
    hub = chores
    ref = _chore(hub)
    monkeypatch.setattr(web_access, "decides_on_draft", lambda wf, step, roles, pack: step.id == "take")
    said = _said(hub, _go(hub, ref, "working"))
    assert said["advanced"] is False and "'Take it up' decides on what an agent wrote from outside words" in said["why"]
    assert said["why"].endswith("a person does it")
    assert _status(hub, ref) == "waiting"
    assert hub.engine.run(_run(hub, ref)["id"])["steps"]["take"]["state"] == "active"
    monkeypatch.undo()
    assert _said(hub, _go(hub, ref, "working"))["advanced"] is True  # the same work, once it decides on no draft


def test_no_open_work_a_record_already_there_and_no_edge_are_not_errors(chores):
    hub = chores
    ref = _chore(hub, hours=1)
    said = _said(hub, _go(hub, ref, "waiting"))
    assert said["advanced"] is False and said["why"].startswith("already")  # it is waiting now
    said = _said(hub, _go(hub, ref, "checking"))
    assert said["advanced"] is False and said["why"].startswith("no edge there")  # no edge from waiting leads there
    assert _status(hub, ref) == "waiting"
    done = _chore(hub, reason="r")
    _go(hub, done, "finished")
    assert _status(hub, done) == "finished"
    run = _go(hub, done, "working")  # its work is over: nothing is open
    assert _said(hub, run) == {"advanced": False, "why": "no open work"}
    assert run["status"] == "completed"
    run = _go(hub, "Patient/" + hub.records.search("Patient", limit=1)[0]["id"], "working")
    assert _said(hub, run) == {"advanced": False, "why": "no open work"}  # a record with no workflow of its own
    gone = _go(hub, "Chore/not-there", "working")
    assert gone["steps"]["close"]["state"] == "failed" and "there is no Chore/not-there" in gone["steps"]["close"]["error"]


def test_a_workflow_does_not_advance_what_it_is_walking_itself(chores):
    hub = chores
    ref = _chore(hub)
    walked = _run(hub, ref)
    run = {"id": walked["id"], "steps": {}, "ctx": {}}
    from nova import engine as engmod
    step = hub.workflow("chore-flow")[0].step("take")
    with pytest.raises(ValueError, match="does not finish its own work"):
        engmod.act_record_advance(hub.engine, run, step, {"ref": ref, "to": "working"}, hub.engine.automation_actor(walked))


# ------------------------------------------------------------------------------------------------ taken from a person
def test_work_a_person_had_claimed_is_still_taken(chores):
    hub = chores
    amara = M(hub, "dr-amara")
    ref = _chore(hub)
    walked = _run(hub, ref)
    item = item_for(hub, walked, "take")
    hub.engine.claim(amara, item)
    run = _go(hub, ref, "working", wid="close-claimed")
    assert _said(hub, run)["advanced"] is True and _status(hub, ref) == "working"
    actor = f"workflow:close-claimed@v{run['version']}"
    took = hub.db.events.find_one({"action": "item.claimed", "run_id": walked["id"], "data.step": "take",
                                   "actor": actor})
    assert took["data"]["from"] == "dr-amara"  # the track says whose it was
    hist = next(h for h in hub.db.items.get(item)["history"] if h["step"] == "take")
    assert hist["by"] == actor
    assert hub.engine.item(item)["claimed_by"] != "dr-amara"  # at the next work, nobody holds it


# --------------------------------------------------------------------------------------------- followers are told
def test_the_people_following_the_record_are_told_as_when_a_person_finishes_the_task(chores):
    hub = chores
    ref = _chore(hub)
    liam = M(hub, "dr-liam")
    following_of(hub).follow(liam, ref)
    _go(hub, ref, "working")
    told = hub.db.items.find_one({"kind": "notice", "assignee": "dr-liam", "output.follows": ref})
    assert told and told["status"] == "open"
    assert hub.db.events.find_one({"action": "follow.told", "subject": ref})


# ------------------------------------------------------------------------------- a guard on the work's answer is run
@pytest.fixture
def guarded(chores):
    """The chore flow with a skill on its ``do`` work (``lab-triage``, whose guard each test replaces), so the answer
    to that work has a guard to pass. Records made after this walk the new version."""
    hub = chores
    src = CHORE_FLOW.replace('id = "do"\ntitle = "Do it"\nkind = "task"\n', 'id = "do"\ntitle = "Do it"\nkind = "task"\nskill = "lab-triage"\n')
    assert src != CHORE_FLOW
    hub.approve_workflow(M(hub, "dr-amara"), "chore-flow", hub.propose_workflow(M(hub, "rana"), src, "skilled")["version"])
    return hub


ANSWER = '[start.do.params.answer]\nnote = "Swept the yard"\n'


def test_a_guard_that_passes_for_an_automation_lets_the_work_be_taken(guarded, monkeypatch):
    hub = guarded
    seen = []

    def guard(values, ctxview):
        seen.append((values, ctxview))
        return []
    monkeypatch.setitem(hub.pack.guards, "lab-triage", guard)
    ref = _chore(hub, hours=2)
    _go(hub, ref, "working")
    run = _go(hub, ref, "checking", ANSWER)
    assert _said(hub, run)["advanced"] is True and _status(hub, ref) == "checking"
    values, view = seen[0]  # run as a person's answer is checked: the answer, the view, and who answers
    assert values["note"] == "Swept the yard"
    assert view["by"] == {"id": f"workflow:{run['workflow_id']}@v{run['version']}", "kind": "automation"}
    assert view["step"]["id"] == "do" and view["run"]["record"] == ref and "context" in view and "fields" in view


def test_a_guard_that_refuses_fails_the_calling_step_in_its_words_and_changes_nothing(guarded, monkeypatch):
    hub = guarded
    monkeypatch.setitem(hub.pack.guards, "lab-triage", lambda values, ctxview: ["the note must name the room swept"])
    ref = _chore(hub, hours=2)
    _go(hub, ref, "working")
    run = _go(hub, ref, "checking", ANSWER)
    st = run["steps"]["close"]
    assert st["state"] == "failed" and "does not pass the step's checks" in st["error"]
    assert "the note must name the room swept" in st["error"]
    assert _status(hub, ref) == "working" and hub.engine.run(_run(hub, ref)["id"])["steps"]["do"]["state"] == "active"


def test_a_guard_whose_code_is_not_running_leaves_the_work_not_taken(guarded, monkeypatch):
    hub = guarded
    monkeypatch.setattr(hub.pack, "guards", {})  # not loaded: its code waits for review
    monkeypatch.setattr(hub, "code_not_running", lambda kind, did: "its module is not running" if did == "lab-triage" else None)
    ref = _chore(hub, hours=2)
    _go(hub, ref, "working")
    run = _go(hub, ref, "checking", ANSWER)
    said = _said(hub, run)
    assert said["advanced"] is False and "cannot be checked now" in said["why"] and "its module is not running" in said["why"]
    assert _status(hub, ref) == "working" and hub.engine.run(_run(hub, ref)["id"])["steps"]["do"]["state"] == "active"


# ----------------------------------------------------------------------------- another workflow's plain write stays refused
def test_another_workflow_still_cannot_write_the_status_by_record_update(chores):
    hub = chores
    ref = _chore(hub)
    wid = "writes-status"
    src = CLOSER.replace("{wid}", wid).replace("record.advance", "record.update").replace(
        'to = "{to}"\n', '[start.do.params.set]\nstatus = "working"\n')
    hub.approve_workflow(M(hub, "dr-amara"), wid, hub.propose_workflow(M(hub, "rana"), src, "plain")["version"])
    run = hub.engine.run(hub.engine.start(M(hub, "dr-amara"), wid, inputs={"target": ref})["id"])
    assert run["steps"]["close"]["state"] == "failed" and "only its own workflow" in run["steps"]["close"]["error"]
    assert _status(hub, ref) == "waiting"
