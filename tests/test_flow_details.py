"""What a click on a workflow's graph says (nova/web/flow_details.py): the details of a state, of a way out and of where a
record enters, built on the server from the compiled workflow, for shipped workflows: one with an agent's work
(the Drafting stories state of project-management-epic), one whose automations go through a table's rows, one whose way out is taken with no one's click
and one with a signed decision (dms-document), and one that sends an agent's words unread (github-review).

The page puts these in the workflow's page and its proposed versions, and puts nothing there the page does not
already carry (the workflow's text) or the Team pages do not say of an agent to every member."""

import json
import re
from pathlib import Path

import pytest

from conftest import snapshot_hub
from nova.hub import Invalid
from nova.web.server import App
from test_projects import INSTALLER

PACK = str(Path(__file__).parent / "packs" / "accounting")


@pytest.fixture
def firm(monkeypatch):
    """The accounting firm with projects, github and the documents module, and a project assistant (an agent that holds
    project-management-assistant and has the skill that drafts a breakdown) beside Lee, the lead."""
    monkeypatch.setenv("NOVA_SECRET", "test-secret")

    def build(h):
        h.install(PACK)
        for name in ("wiki", "project-management", "github", "dms"):
            try:
                h.install_module(INSTALLER, name)
            except Invalid as exc:
                raise AssertionError(f"{exc}: {exc.problems}") from None
        h._create_member(h.member("lee"), {
            "id": "assist", "kind": "agent", "name": "Project assistant", "sponsor": "lee", "roles": ["project-management-assistant"],
            "profile": {"model": "standin", "max_risk": "low", "thinking": "medium", "skills": ["project-management-breakdown"]}})
    return snapshot_hub("flow-details:firm", PACK, build, modules=["wiki", "project-management", "github", "dms"])


def details(hub, wid):
    wf = hub.workflow(wid)[0]
    return App(hub, dev=False).flow_details(wf)


def texts(panel):
    """Every word a panel says, as one text, to look a phrase up in."""
    out = [panel["title"], panel["sub"], *panel["chips"]]
    for sec in panel["sections"]:
        out.append(sec["h"])
        for it in sec["items"]:
            out += [it.get("k", ""), it.get("t", ""), it.get("s", ""), it.get("more", ""), it.get("tag", "")]
    return "\n".join(out)


def section(panel, heading):
    return next(s for s in panel["sections"] if s["h"] == heading)


def test_a_state_where_an_agent_works_says_who_it_is_and_what_it_is_given(firm):
    d = details(firm, "project-management-epic")
    drafting = d["states"]["drafting-stories"]
    said = texts(drafting)
    assert drafting["title"] == "Drafting stories" and drafting["sub"] == "drafting-stories"
    # the work, who does it, and the agent by name with its skill, model, thinking and highest risk
    work = section(drafting, "Draft the stories of the epic")
    assert work["id"] == "draft"
    assert {"k": "Done by", "t": "A person or an agent that holds Project assistant"} in work["items"]
    agent = next(i for i in work["items"] if i.get("k") == "Agent" and i.get("t") == "Project assistant")
    assert agent["tag"] == "AI"
    for want in ("Skill: ", "Model: standin", "Thinking: medium", "Highest risk it may take: low"):
        assert want in agent["s"]
    assert drafting["agents"] == {"draft": ["Project assistant"]}
    # what it gets, its time and who is told when it is late
    assert "Project management issue, which the practice computes" in said
    assert {"k": "Due", "t": "in 1 day"} in work["items"] and {"k": "If it is late", "t": "Project lead is told"} in work["items"]
    # the ways out: one, to the state where the lead reviews the stories
    ways = section(drafting, "Ways out")["items"]
    assert [w["pick"] for w in ways] == ["edge:drafted"] and "Reviewing stories" in ways[0]["s"]


def test_an_agent_that_reads_outside_words_is_said_to_write_only_a_draft(firm):
    wf = firm.workflow("project-management-epic")[0]
    app = App(firm, dev=False)
    from nova.web.flow_details import _Ctx
    ctx = _Ctx(app, wf)
    got = ctx.agents(wf.step("draft"))
    assert [a["name"] for a in got] == ["Project assistant"] and got[0]["draft"] is False
    firm.is_web_agent = lambda m: m["id"] == "assist"  # as a pack that lists it under [internet] would
    ctx = _Ctx(app, wf)
    items = app._agent_items(ctx, wf.step("draft"), ctx.agents(wf.step("draft"))[0])
    assert any(i.get("tag") == "draft only" and "only a draft" in i["t"] and "A person decides" in i["t"] for i in items)


def test_automations_that_go_through_a_table_are_said_in_order_with_their_action_ids(firm):
    d = details(firm, "project-management-epic")
    approved = d["edges"]["approved"]
    assert approved["title"] == "Make the stories and start" and approved["chips"] == ["a person's move", "5 automations"]
    items = section(approved, "On the way")["items"]
    make, clear = items[0], items[1]
    assert make["k"] == "1. Make a story for each row" and make["id"] == "make" and make["s"] == "action: record.create"
    assert make["t"] == "Makes one Story for each row of Draft stories." and make["tag"] == "for each"
    assert clear["k"] == "2. Clear the draft" and clear["s"] == "action: record.update"
    assert clear["t"] == "Changes this record: clears Draft stories and clears Asked of the draft."
    assert items[2]["id"] == "assign" and items[2]["s"] == "action: record.update"
    assert [i.get("id") for i in items[3:5]] == ["settle", "close"]  # then it is looked at, and closed if complete already
    # the record then moves, and the way out is a person's choice among three
    assert "Then the record moves to In progress" in items[-1]["t"]
    who = section(approved, "Who takes it")["items"][0]
    assert who["k"] == "A person's move" and "Whoever does the work in Reviewing stories" in who["t"]


def test_an_action_a_pack_adds_is_said_by_its_own_first_line_and_named_small(firm):
    d = details(firm, "project-management-epic")
    first = section(d["edges"]["drafted"], "On the way")["items"][0]
    assert first["t"].startswith("The agent's lines") or first["t"].startswith("Runs the practice's own")
    assert first["s"] == "action: project-management.draft-breakdown"


def test_a_way_out_of_an_automated_state_is_taken_with_no_click_and_says_what_decides_it(firm):
    d = details(firm, "dms-document")
    wf = firm.workflow("dms-document")[0]
    autos = [s["id"] for s in wf.shape["states"] if s["automated"]]
    assert autos
    state = d["states"][autos[0]]
    assert "automated" in state["chips"]
    outs = [e for e in wf.shape["edges"] if e["from"] == autos[0]]
    panel = d["edges"][outs[0]["id"]]
    assert panel["auto"] is True and panel["chips"][0] == "automatic"
    taken = section(panel, "Who takes it")["items"]
    assert taken[0]["k"] == "Automatic" and "No one clicks it" in taken[0]["t"]
    assert taken[1]["k"] == "Its place" and f"of {len(outs)} ways out" in taken[1]["t"]
    # a way out of a person's state is not automatic
    person = next(e for e in wf.shape["edges"] if e["from"] not in autos)
    assert d["edges"][person["id"]]["auto"] is False


def test_a_signed_decision_says_who_signs_what_signing_says_and_what_it_decides_between(firm):
    d = details(firm, "dms-document")
    wf = firm.workflow("dms-document")[0]
    gate = next(s for s in wf.steps if s.kind == "gate")
    state = next(s for s in wf.shape["states"] if gate.id in s["work"])
    panel = d["states"][state["id"]]
    work = section(panel, gate.title)
    keys = {i.get("k"): i for i in work["items"]}
    assert keys["Kind"]["t"] == "A decision that is signed"
    assert "Signed by" in keys and "Decides between" in keys
    assert gate.meaning in keys["Signing says"]["t"] if gate.meaning else True
    assert len(state["out"]) > 1
    labels = ", ".join(next(e for e in wf.shape["edges"] if e["id"] == x)["label"] for x in state["out"][:1])
    assert labels in keys["Decides between"]["t"]


def test_an_automation_that_sends_an_agents_words_unread_says_so(firm):
    d = details(firm, "github-review")
    wf = firm.workflow("github-review")[0]
    post = next(a for e in wf.shape["edges"] for a in e["do"] if a.get("unread"))
    edge = next(e for e in wf.shape["edges"] if post in e["do"])
    item = next(i for i in section(d["edges"][edge["id"]], "On the way")["items"] if i.get("id") == post["id"])
    assert item["tag"] == "unread" and "with no person reading them first" in item["more"]
    assert "If it fails, the record goes to" in item["more"] or not post.get("on_fail")


def test_where_a_record_enters_says_how_the_workflow_starts_and_its_automations(firm):
    d = details(firm, "project-management-release-notes")
    how = section(d["start"], "How it starts")["items"]
    assert how[0] == {"k": "By hand", "t": "A person who holds Project lead may start it"}
    assert any(i["k"] == "One at a time" and "each record" in i["t"] for i in how)
    assert any(i["k"] == "Offered, and started, only when" for i in how)
    # a workflow no one starts by hand: a record enters it in its first state, and what an entry does first is said
    start = details(firm, "project-management-epic")["start"]
    assert section(start, "How it starts")["items"][0] == {"k": "By hand", "t": "No one starts it by hand"}
    assert section(start, "Where it goes")["items"][0]["t"] == "Drafting stories"
    entry = section(start, "On the way in")["items"]
    assert [i["id"] for i in entry[:2]] == ["from-reviewing", "from-in-progress"]
    assert "Only when the epic is Reviewing stories" in entry[0]["more"]
    # an acts-only workflow: no states or ways out; its automations are the whole of it
    gh = details(firm, "github-follow")
    assert gh["states"] == {} and gh["edges"] == {}
    items = section(gh["start"], "On the way in")["items"]
    assert [i["id"] for i in items][:2] == ["settle", "assign"] and items[1]["t"]
    assert "Waits for “Work out each story's GitHub state”" in items[1]["more"]


def test_a_schedule_is_said_as_a_person_says_it(firm):
    d = details(firm, "project-management-due")
    how = section(d["start"], "How it starts")["items"]
    assert any(i["k"] == "On a schedule" and i["t"] and i["s"] for i in how)


def test_every_shipped_workflow_reads_without_a_gap(firm):
    """Each workflow in force gives a panel for each of its states and edges, all text, none of it markup."""
    for row in firm.workflows():
        wf = row["workflow"]
        d = App(firm, dev=False).flow_details(wf)
        json.dumps(d)
        assert set(d["states"]) == {s["id"] for s in (wf.shape or {}).get("states", [])}
        assert set(d["edges"]) == {e["id"] for e in (wf.shape or {}).get("edges", [])}
        for panel in [d["start"], *d["states"].values(), *d["edges"].values()]:
            if panel:
                assert panel["title"] and panel["sections"]
                assert "{{" not in texts(panel), (wf.id, texts(panel))


def test_the_workflows_page_carries_the_details_and_the_proposed_version_is_drawn_the_same(firm):
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer

    from nova.web.server import make_handler
    app = App(firm, dev=True)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{httpd.server_port}"
        req = urllib.request.Request(base + "/workflows/project-management-epic", headers={"Cookie": "nova_as=lee"})
        page = urllib.request.urlopen(req).read().decode()
        boot = json.loads(re.search(r'id="wf-boot">(.*?)</script>', page, re.S).group(1).replace("<\\/", "</"))
        assert boot["readonly"] and set(boot["details"]) == {"start", "states", "edges"}
        assert "data-wf-view=\"wf-boot\"" in page and "wf-detail" in page
        # a version proposed and not yet approved is drawn by the same graph, with its own details
        source = firm.workflow("project-management-epic")[1]["source"].replace("Put the drafted stories on the epic",
                                                                          "Put the drafted rows on the epic")
        firm.propose_workflow(firm.member("lee"), source, "Say it differently")
        page = urllib.request.urlopen(urllib.request.Request(base + "/workflows/project-management-epic",
                                                             headers={"Cookie": "nova_as=lee"})).read().decode()
        assert 'data-wf-view="v2-boot"' in page and 'id="v2-boot"' in page
        proposed = json.loads(re.search(r'id="v2-boot">(.*?)</script>', page, re.S).group(1).replace("<\\/", "</"))
        edge = proposed["details"]["edges"]["drafted"]
        assert "Put the drafted rows on the epic" in texts(edge)
    finally:
        httpd.shutdown()


def test_an_automation_that_starts_another_workflow_names_it_by_its_title(firm):
    d = details(firm, "project-management-sprint")
    said = [i["t"] for p in d["edges"].values() for sec in p["sections"] for i in sec["items"] if i.get("s") == "action: workflow.start"]
    assert said == ["Starts the Summarise a sprint workflow on this record."]
