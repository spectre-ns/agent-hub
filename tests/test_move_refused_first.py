"""A move's checks are decided before the work is consumed: a person's work in a state with several ways out makes
the move of the edge its outcome chose, and if that move's checks (a rule, or code), its required fields or its fields'
rules would refuse it, finishing the work is refused where it is made: the call raises with the check's words, the item
stays open, nothing is written, no run is left stuck and nobody on the escalation role is told. ``record.advance``
finishing the same work says the same, and fails its calling step. What the edge's own automations write is not known
before it runs, so a rule that reads such a field, and a required field it fills, are left to the edge (the answer is
not refused for what the edge would make hold).

The made-up type is a parcel: its work (pack it) leaves by two edges, ship and drop, each a move the type checks with
code (``parcels.not-held``, a pack's code, standing in here) and ship asks for a tag the form gives.
"""

import re

import pytest

from conftest import M, item_for
from nova.hub import Invalid
from test_projects import begin_epic, do, firm, issue, project, run_of, state  # noqa: F401 - firm is a fixture

PARCEL = '''id = "Parcel"
data_class = "clinic-visits"
title = "{title}"
{top}
[[field]]
name = "title"
required = true
[[field]]
name = "tag"
[[field]]
name = "reason"
[[field]]
name = "hold"
[[field]]
name = "status"
type = "choice"
choices = ["open", "shipped", "dropped"]
[lifecycle]
field = "status"
initial = "open"
abandoned = { "open" = "open" }
[[lifecycle.transition]]
from = ["open"]
to = "shipped"
by = "workflow"
asks = ["tag"]
requires = ["tag"]
[[lifecycle.transition.check]]
code = "parcels.not-held"
[[lifecycle.transition]]
from = ["open"]
to = "dropped"
by = "workflow"
[[lifecycle.transition.check]]
code = "parcels.not-held"
[[lifecycle.transition.check]]
must = "record.reason != null"
message = "say why it is dropped"
'''

PARCEL_FLOW = '''id = "parcel-flow"
title = "Parcel"
record = "Parcel"
[trigger]
starters = ["clinic-physician"]
[start]
to = "open"
[[state]]
id = "open"
label = "Open"
[[state.work]]
id = "pack"
title = "Pack it"
kind = "task"
role = "clinic-physician"
[[state.work.fields]]
name = "tag"
type = "text"
outcomes = ["ship"]
[[state.work.fields]]
name = "reason"
type = "text"
required = true
outcomes = ["drop"]
[[edge]]
id = "ship"
label = "Ship it"
from = "open"
to = "shipped"
[[edge.do]]
id = "keep-tag"
title = "Keep the tag"
action = "record.update"
[edge.do.params]
ref = "{{run.record}}"
[edge.do.params.set]
tag = "{{pack.tag}}"
[[edge]]
id = "drop"
label = "Drop it"
from = "open"
to = "dropped"
[[edge.do]]
id = "keep-reason"
title = "Keep why"
action = "record.update"
[edge.do.params]
ref = "{{run.record}}"
[edge.do.params.set]
reason = "{{pack.reason}}"
[[state]]
id = "shipped"
label = "Shipped"
[[state]]
id = "dropped"
label = "Dropped"
'''

CLOSER = '''id = "{wid}"
title = "Close parcels"
[trigger]
starters = ["clinic-physician"]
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
[start.do.params.answer]
tag = "T-1"
'''

HELD = "it is held: release it first"


@pytest.fixture
def parcels(hub, monkeypatch):
    rana, amara = M(hub, "rana"), M(hub, "dr-amara")
    hub.approve(amara, "type", "Parcel", hub.propose("type", rana, PARCEL.replace("{top}", ""), "parcels")["version"])
    hub.approve_workflow(amara, "parcel-flow", hub.propose_workflow(rana, PARCEL_FLOW, "parcels")["version"])
    flow = 'workflow = { id = "parcel-flow", when = "record.status == \'open\'" }'
    hub.approve(amara, "type", "Parcel", hub.propose("type", rana, PARCEL.replace("{top}", flow), "walked")["version"])

    def not_held(record, hub, record_type):  # a pack's code: reads the record as it would be once moved
        return [HELD] if record.get("hold") == "yes" else []

    monkeypatch.setitem(hub.pack.checks, "parcels.not-held", not_held)
    hub._closers = 0
    return hub


def _parcel(hub, **more):
    ref = f"Parcel/{hub.create_record(M(hub, 'dr-amara'), 'Parcel', {'title': 'Crate', **more})['id']}"
    run = hub.db.runs.find_one({"workflow_id": "parcel-flow", "record": ref, "status": "running"})
    return ref, run, item_for(hub, run, "pack")


def _row(hub, ref):
    return hub.records.read(*ref.split("/", 1))


def _stuck(hub, run):
    """Whatever a refused move left behind on the walked run: failed steps, their events, urgent notices."""
    now = hub.engine.run(run["id"])
    return {"status": now["status"], "pack": now["steps"]["pack"]["state"],
            "failed": [s for s, v in now["steps"].items() if v["state"] == "failed" or v.get("moved") == "failed"],
            "events": hub.db.events.count({"run_id": run["id"], "action": {"$in": ["step.failed", "item.completed"]}}),
            "notices": hub.db.items.count({"kind": "notice", "run_id": run["id"]})}


def test_finishing_work_whose_edge_move_is_refused_is_refused_at_the_call_and_nothing_is_consumed(parcels):
    hub = parcels
    amara = M(hub, "dr-amara")
    ref, run, item = _parcel(hub, hold="yes")
    before = _stuck(hub, run)
    assert before == {"status": "running", "pack": "active", "failed": [], "events": 0, "notices": 0}
    for answer in ({"outcome": "ship", "tag": "T-9"}, {"outcome": "drop", "reason": "Lost"}):  # either way out
        with pytest.raises(Invalid) as e:
            hub.engine.complete(amara, item, answer)
        assert e.value.args[0] == f"Can't pack it: {HELD}."
        assert hub.db.items.get(item)["status"] == "open"  # still there to try again
        assert _stuck(hub, run) == before  # no step failed, no event, nobody told
        assert _row(hub, ref)["status"] == "open" and not _row(hub, ref).get("tag")  # nothing written
    hub.update_record(amara, ref, {"hold": ""})  # the person put it right and tries again
    hub.engine.complete(amara, item, {"outcome": "ship", "tag": "T-9"})
    assert _row(hub, ref)["status"] == "shipped" and _row(hub, ref)["tag"] == "T-9"
    assert _stuck(hub, run)["failed"] == [] and hub.engine.run(run["id"])["status"] == "completed"


def test_what_the_edge_writes_is_left_to_the_edge_not_asked_of_the_record_before_it(parcels):
    """Ship requires a tag and Drop's rule wants a reason: the record has neither yet, the edge's own automations
    write them from the answer, so neither refuses the answer before the edge runs."""
    hub = parcels
    amara = M(hub, "dr-amara")
    ref, run, item = _parcel(hub)
    hub.engine.complete(amara, item, {"outcome": "drop", "reason": "Lost in the post"})
    assert _row(hub, ref)["status"] == "dropped" and _row(hub, ref)["reason"] == "Lost in the post"
    ref, run, item = _parcel(hub)
    hub.engine.complete(amara, item, {"outcome": "ship", "tag": "T-2"})
    assert _row(hub, ref)["status"] == "shipped" and _row(hub, ref)["tag"] == "T-2"


def _go(hub, ref, to):
    hub._closers += 1
    wid = f"close-{hub._closers}"
    src = CLOSER.replace("{wid}", wid).replace("{to}", to)
    hub.approve_workflow(M(hub, "dr-amara"), wid, hub.propose_workflow(M(hub, "rana"), src, "closer")["version"])
    return hub.engine.run(hub.engine.start(M(hub, "dr-amara"), wid, record=ref, inputs={"target": ref})["id"])


def test_record_advance_finishing_the_same_work_is_refused_the_same_way(parcels):
    hub = parcels
    ref, run, item = _parcel(hub, hold="yes")
    before = _stuck(hub, run)
    closer = _go(hub, ref, "shipped")
    st = closer["steps"]["close"]
    assert st["state"] == "failed" and f"Can't pack it: {HELD}." in st["error"]  # said as the dialog says it
    assert hub.db.items.get(item)["status"] == "open" and _stuck(hub, run) == before
    assert _row(hub, ref)["status"] == "open"
    hub.update_record(M(hub, "dr-amara"), ref, {"hold": ""})
    assert _go(hub, ref, "shipped")["steps"]["close"]["state"] == "done"
    assert _row(hub, ref)["status"] == "shipped"


def test_an_epic_with_open_issues_under_it_is_refused_at_the_call_with_its_work_still_open(firm):
    """The project-management module's case, as a person finishing an epic's work on its page makes it: refused in the
    dialog's words, the work still open to try again, and no run stuck, no step failed, nobody on the escalation
    role told."""
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Checkout", kind="Epic", reporter="lee")
    issue(firm, lee, web, "Pay by card", kind="Story", parent={"reference": epic})
    begin_epic(firm, epic, "kim")  # in progress, with its story open under it
    run = run_of(firm, epic)
    item = item_for(firm, run, "work")
    notices = firm.db.items.count({"kind": "notice"})
    for answer in ({"outcome": "finished", "note": "Done"}, {"outcome": "abandoned-work", "reason": "No"}):
        with pytest.raises(Invalid) as e:
            firm.engine.complete(kim, item, answer)
        said = " ".join(getattr(e.value, "problems", None) or [str(e.value)])
        # the check's own sentence stands alone (nothing like "Can't do the work:" leads it): the open issues, by key
        assert e.value.args[0] == "This epic can't be closed yet: 1 issue under it is still open: WEB-2.", said
        assert firm.db.items.get(item)["status"] in ("open", "claimed")  # still there
        now = firm.engine.run(run["id"])
        assert now["status"] == "running" and now["steps"]["work"]["state"] == "active"
        assert not [s for s, v in now["steps"].items() if v["state"] == "failed" or v.get("moved") == "failed"]
        assert firm.db.events.count({"run_id": run["id"], "action": "step.failed"}) == 0
        assert firm.db.events.count({"run_id": run["id"], "action": "item.completed", "data.step": "work"}) == 0
        assert firm.db.items.count({"kind": "notice"}) == notices
        assert state(firm, epic) == "in-progress"
