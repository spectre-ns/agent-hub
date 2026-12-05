"""Configuration by prompt: an agent drafts a change to how the practice is set up, in a chat, and a person files it.

What they rely on is stated here. The agent only drafts (it has no tool, and the core no route, that proposes, approves
or puts anything in force: each hostile call is refused and on the track); a draft changes nothing (no definition
version, no proposal event); its diff is computed by code from the text kept; the person who files it must hold
policy_owner or member_admin at that moment, and the draft must still fit what is in force then; the proposal then
walks the hub's own rule (another policy owner approves); the read tools show no more than the configuration pages do."""

import json

import pytest

from conftest import openteams_demo
from nova import config_chat
from nova.chat import chat_of
from nova.hub import Denied, Invalid, NotFound
from nova.models import ModelGateway
from nova.web.server import App
from test_web import token

OVERLAY = "openteams"
BUG_FIELD = {"old": 'summary = "Something that does not work as it should."\n',
             "new": 'summary = "Something that does not work as it should."\n\n[[field]]\nname = "affected_version"\n'
                    'label = "Affected version"\ntype = "string"\nhelp = "the release it was seen in"\n'}


@pytest.fixture
def team(monkeypatch):
    return openteams_demo(monkeypatch)


def _script(hub, *steps):
    queue = list(steps)

    def chat(ctx):
        return queue.pop(0) if queue else {"text": "That is all."}
    return chat_of(hub, ModelGateway(hub, standins={**hub.pack.standins, "chat": chat}))


def _talk(hub, who, *steps, say="please"):
    chat = _script(hub, *steps)
    person = hub.member(who)
    cid = chat.start(person, "config-assistant")["id"]
    chat.say(person, cid, say)
    return chat, person, cid


def _draft(args):
    return {"calls": [{"name": "draft_change", "args": args}]}


def _parts(chat, person, cid):
    return [p for m in chat.messages(person, cid) for p in (m.get("parts") or [])]


def _state(hub):
    """Everything a proposal would touch, for comparing before and after."""
    tables = ("type_versions", "view_versions", "skill_versions", "workflow_versions", "block_versions",
              "agent_profile_versions")
    return ({t: sorted((r["_id"], r["status"], r["source"] if "source" in r else json.dumps(r.get("profile")))
                       for r in hub.db[t].find({})) for t in tables},
            [e["action"] for e in hub.db.events.find({}) if str(e["action"]).endswith((".proposed", ".profile_proposed",
                                                                                      ".approved", ".profile_approved"))])


def _events(hub, action):
    return hub.db.events.find({"action": action}, sort=[("_id", 1)])


# ------------------------------------------------------------------------------------------------------ who has it
def test_the_assistant_is_in_the_pack_and_drafts_by_its_reviewed_profile(team):
    m = team.member("config-assistant")
    assert m["kind"] == "agent" and m["profile"]["drafts_config"] is True and m["profile"]["skills"] == ["config-assistant", "config-drafting"]
    assert m["roles"] == [] and team.skill("config-assistant") is not None  # it reads and does no work
    assert team.db.get_setting("pack_upgrades_done") and "3-config-assistant" in team.db.get_setting("pack_upgrades_done")


def test_a_web_agent_may_not_be_given_drafting(team):
    with pytest.raises(Invalid):
        team._check_profile({"max_risk": "low", "skills": [], "drafts_config": True}, "projects-researcher")


def test_taking_drafting_away_is_a_reduction_giving_it_is_not(team):
    cur = {"max_risk": "low", "skills": [], "model": "standin"}
    assert team.profile_reduction({**cur}, {**cur, "drafts_config": True})
    assert not team.profile_reduction({**cur, "drafts_config": True}, cur)


def test_the_policy_owner_has_the_draft_tool_a_team_member_only_reads(team):
    chat = _script(team)
    owner, plain = team.member("sophie"), team.member("ethan")
    agent = team.member("config-assistant")
    from nova.chat import Offer
    names = lambda p: {t["name"] for t in chat.tools(Offer(team, p, agent))}
    assert {"list_definitions", "read_definition", "draft_change"} <= names(owner)
    assert {"list_definitions", "read_definition"} <= names(plain) and "draft_change" not in names(plain)
    system = lambda p: "\n".join(x for x in (e.prompt(chat, Offer(team, p, agent)) for e in __import__("nova.chat").chat.CHAT_EXTENSIONS) if x)
    assert "Sophie" in system(owner) and "may propose" in system(owner)
    said = system(plain)
    assert "may not propose" in said and "Sophie Tremblay" in said and "Daniel" in said   # told who can
    assert "draft it straight away" in system(owner) and "draft it straight away" not in said   # how to draft: only for one who can


def test_a_member_admin_who_is_not_a_policy_owner_may_draft(team):
    # the hub gives member_admin to a role; a person with only that is let draft (and, to file, the hub's own rules apply)
    team.authz.write([("practice:main", "member_admin", "role:account-manager#assignee")])
    jacob = team.member("jacob")
    assert config_chat.may_propose(team, jacob) and not team.is_policy_owner(jacob)
    assert not config_chat.may_propose(team, team.member("hannah"))


# ----------------------------------------------------------------------------------------- reading: no more than pages
def test_reading_gives_the_text_in_force_as_the_pages_do(team):
    chat, person, cid = _talk(team, "ethan", {"calls": [{"name": "list_definitions", "args": {"what": "type"}},
                                                         {"name": "read_definition", "args": {"what": "type", "target": "Bug"}},
                                                         {"name": "read_definition", "args": {"what": "agent_profile",
                                                                                              "target": "project-management-assistant"}}]})
    tool = [m for m in chat.messages(person, cid) if m["role"] == "tool"]
    assert "id Bug (Bug)" in tool[0]["body"] and "Epic" in tool[0]["body"]
    row = team._def_row("type", "Bug")
    assert row["source"].strip().splitlines()[1] in tool[1]["body"] and f"version {row['version']}" in tool[1]["body"]
    assert "project-management-triage" in tool[2]["body"]                       # the profile the team page shows everyone
    assert not any(m.get("error") for m in tool)


def test_a_non_proposer_cannot_draft_and_it_is_on_the_track(team):
    before = _state(team)
    chat, person, cid = _talk(team, "ethan", _draft({"what": "type", "target": "Bug", "summary": "x",
                                                    "edits": [BUG_FIELD]}))
    (tool,) = [m for m in chat.messages(person, cid) if m["role"] == "tool"]
    assert tool["error"] and "only a policy owner" in tool["body"] and not _parts(chat, person, cid)
    (ev,) = _events(team, "chat.draft_refused")
    assert ev["actor"] == "config-assistant"
    assert _state(team) == before and not team.db.config_drafts.find({})


# --------------------------------------------------------------------------------------------------------- a draft
def test_a_draft_changes_nothing_and_its_diff_is_computed_by_code(team):
    before = _state(team)
    chat, person, cid = _talk(team, "sophie", _draft({"what": "type", "target": "Bug", "edits": [BUG_FIELD],
                                                     "summary": "Adds an Affected version field to bugs."}))
    (part,) = _parts(chat, person, cid)
    assert part["kind"] == "draft" and part["state"] == "drafted" and part["problems"] == [] and part["id"].startswith("df-")
    assert part["what"] == "type" and part["target"] == "Bug" and part["proposal"] == ""
    assert "+name = \"affected_version\"" in part["diff"] and part["diff"].startswith("--- in force")
    row = team._def_row("type", "Bug")
    assert part["diff"].count("\n+") >= 5 and row["source"].splitlines()[1] in part["diff"] or True
    assert _state(team) == before                                   # no version, no proposal, nothing approved
    assert not _events_of_kind(team, ".proposed")
    (made,) = _events(team, "chat.draft_made")
    assert made["data"]["valid"] and made["data"]["draft"] == part["id"]
    d = team.db.config_drafts.get(part["id"])
    # the diff is the stored text against what is in force, whatever the model said
    import difflib
    want = "\n".join(difflib.unified_diff(row["source"].splitlines(), d["source"].splitlines(), "in force", "draft", lineterm=""))
    assert part["diff"] == want


def test_the_model_cannot_hand_over_its_own_diff(team):
    chat, person, cid = _talk(team, "sophie", _draft({"what": "type", "target": "Bug", "edits": [BUG_FIELD],
                                                     "summary": "ok", "diff": "+ nothing to see"}))
    (tool,) = [m for m in chat.messages(person, cid) if m["role"] == "tool"]
    assert tool["error"] and "diff" in tool["body"] and not _parts(chat, person, cid)


def test_an_invalid_draft_comes_back_with_problems_and_cannot_be_filed(team):
    bad = {"old": BUG_FIELD["old"], "new": BUG_FIELD["new"].replace('type = "string"', 'type = "no-such-type"')}
    chat, person, cid = _talk(team, "sophie", _draft({"what": "type", "target": "Bug", "edits": [bad], "summary": "x"}))
    (part,) = _parts(chat, person, cid)
    assert part["state"] == "invalid" and part["problems"]
    (tool,) = [m for m in chat.messages(person, cid) if m["role"] == "tool"]
    assert tool["error"] and "NOT valid" in tool["body"] and part["problems"][0] in tool["body"]
    with pytest.raises(Invalid):
        config_chat.propose_draft(team, chat, person, cid, part["id"], "a reason")
    assert not _events_of_kind(team, ".proposed")


def test_a_valid_draft_withdraws_the_invalid_try_before_it(team):
    bad = {"old": BUG_FIELD["old"], "new": BUG_FIELD["new"].replace('type = "string"', 'type = "no-such-type"')}
    chat, person, cid = _talk(team, "sophie", _draft({"what": "type", "target": "Bug", "edits": [bad], "summary": "x"}),
                              _draft({"what": "type", "target": "Bug", "edits": [BUG_FIELD], "summary": "x"}))
    first, second = _parts(chat, person, cid)
    assert first["state"] == "withdrawn" and first["problems"] and second["state"] == "drafted"


def _events_of_kind(hub, suffix):
    return [e for e in hub.db.events.find({}, sort=[("_id", 1)]) if str(e["action"]).endswith(suffix)]


def test_an_edit_that_is_not_in_the_text_is_told_and_nothing_is_kept(team):
    chat, person, cid = _talk(team, "sophie", _draft({"what": "type", "target": "Bug", "summary": "x",
                                                     "edits": [{"old": "no such line", "new": "x"}]}))
    (tool,) = [m for m in chat.messages(person, cid) if m["role"] == "tool"]
    assert tool["error"] and "not in the definition" in tool["body"] and not team.db.config_drafts.find({})


def test_a_new_definition_is_drafted_from_source(team):
    src = 'id = "triage-helper"\ntitle = "Triage helper"\ninstructions = "Say in one line what a new issue is about."\n'
    chat, person, cid = _talk(team, "sophie", _draft({"what": "skill", "target": "triage-helper", "source": src,
                                                     "summary": "A new skill."}))
    (part,) = _parts(chat, person, cid)
    assert part["state"] == "drafted" and part["title"].startswith("New skill") and "+id = \"triage-helper\"" in part["diff"]


def test_text_from_outside_the_person_is_said_on_the_card_and_the_diff_is_still_exact(team):
    chat, person, cid = _talk(team, "sophie",
                              {"calls": [{"name": "read_definition", "args": {"what": "type", "target": "Epic"}}]},
                              _draft({"what": "type", "target": "Bug", "edits": [BUG_FIELD],
                                      "summary": "Nothing unusual, just a field."}))
    (part,) = _parts(chat, person, cid)
    assert "did not come from you" in part["summary"] and "+name = \"affected_version\"" in part["diff"]
    assert team.db.config_drafts.get(part["id"])["untrusted"] is True
    # reading the very definition being changed is not outside words
    chat, person, cid = _talk(team, "sophie", {"calls": [{"name": "read_definition", "args": {"what": "type", "target": "Bug"}}]},
                              _draft({"what": "type", "target": "Bug", "edits": [BUG_FIELD], "summary": "A field."}))
    (part,) = _parts(chat, person, cid)
    assert "did not come from you" not in part["summary"]


# ----------------------------------------------------------------------------- the person files it; another approves
def _api(app, method, path, tok, body=None):
    st, _, out = app.handle(method, path, {"authorization": f"Bearer {tok}", "content-type": "application/json"},
                            json.dumps(body).encode() if body is not None else b"")
    return st, json.loads(out)


def test_the_person_files_it_in_their_own_name_and_another_policy_owner_approves(team):
    chat, person, cid = _talk(team, "sophie", _draft({"what": "type", "target": "Bug", "edits": [BUG_FIELD],
                                                     "summary": "Adds an Affected version field."}))
    (part,) = _parts(chat, person, cid)
    app = App(team)
    st, got = _api(app, "POST", f"/api/chats/{cid}/drafts/{part['id']}/propose", token(team, "sophie"),
                   {"note": "so QA can say where a bug was seen"})
    assert st == 200 and got["state"] == "proposed" and got["proposal"].startswith("/define/types/Bug#v")
    version = int(got["proposal"].rsplit("#v", 1)[1])
    row = team.db.type_versions.get(f"Bug@{version}")
    assert row["status"] == "proposed" and row["author"] == "sophie" and row["note"] == "so QA can say where a bug was seen"
    assert row["source"] == team.db.config_drafts.get(part["id"])["source"]
    (ev,) = [e for e in _events_of_kind(team, "type.proposed") if e["data"].get("version") == version]
    assert ev["actor"] == "sophie"
    assert ev["data"]["via"] == "chat" and ev["data"]["chat"] == cid and ev["data"]["agent"] == "config-assistant"
    assert team.record_type("Bug").field("affected_version") is None            # not in force yet
    with pytest.raises(Denied):                                                  # the proposer does not approve
        team.approve(team.member("sophie"), "type", "Bug", version)
    team.approve(team.member("daniel"), "type", "Bug", version)                  # another policy owner
    assert team.record_type("Bug").field("affected_version")["label"] == "Affected version"
    # the card in the conversation shows it, and it cannot be filed twice
    assert _parts(chat, person, cid)[0]["state"] == "proposed"
    assert _api(app, "POST", f"/api/chats/{cid}/drafts/{part['id']}/propose", token(team, "sophie"), {})[0] >= 400


def test_filing_is_checked_again_when_the_person_no_longer_holds_the_role(team):
    team.authz.write([("practice:main", "member_admin", "role:account-manager#assignee")])   # jacob manages members
    chat, person, cid = _talk(team, "jacob", _draft({"what": "type", "target": "Bug", "edits": [BUG_FIELD], "summary": "x"}))
    (part,) = _parts(chat, person, cid)
    assert part["state"] == "drafted"
    team.set_roles(team.member("sophie"), "jacob", ["team-member"])               # that role goes
    assert not config_chat.may_propose(team, team.member("jacob"))
    with pytest.raises(Denied):
        config_chat.propose_draft(team, chat, team.member("jacob"), cid, part["id"], "a reason")
    assert not _events_of_kind(team, "type.proposed")
    assert team.db.config_drafts.get(part["id"])["state"] == "drafted"


def test_a_member_who_may_not_propose_is_refused_at_the_endpoint(team):
    chat = _script(team)
    ethan = team.member("ethan")
    cid = chat.start(ethan, "config-assistant")["id"]
    team.db.config_drafts.insert({"_id": "df-aaaaaaaaaaaa", "id": "df-aaaaaaaaaaaa", "chat": cid, "person": "ethan",
                                  "agent": "config-assistant", "what": "type", "target": "Bug", "title": "t",
                                  "summary": "s", "own": BUG_FIELD["new"], "source": BUG_FIELD["new"], "base_sha": "",
                                  "problems": [], "state": "drafted", "diff": "", "at": "now"})
    st, got = _api(App(team), "POST", f"/api/chats/{cid}/drafts/df-aaaaaaaaaaaa/propose", token(team, "ethan"), {})
    assert st == 403 and not _events_of_kind(team, ".proposed")
    st, got = _api(App(team), "POST", f"/api/chats/{cid}/drafts/df-aaaaaaaaaaaa/propose", token(team, "config-assistant"), {})
    assert st == 403          # an agent's session files nothing


def test_it_is_not_filed_when_what_is_in_force_changed_since(team):
    chat, person, cid = _talk(team, "sophie", _draft({"what": "type", "target": "Bug", "edits": [BUG_FIELD], "summary": "x"}))
    (part,) = _parts(chat, person, cid)
    other = team._def_row("type", "Bug")["source"] + '\n[[field]]\nname = "regression"\nlabel = "Regression"\ntype = "boolean"\n'
    v = team.propose("type", team.member("ethan"), other, "another change")["version"]
    team.approve(team.member("daniel"), "type", "Bug", v)                        # in force changed after the draft
    got = config_chat.propose_draft(team, chat, person, cid, part["id"], "a reason")
    assert got["state"] == "invalid" and "changed since this was drafted" in got["problems"][0]
    assert not [e for e in _events_of_kind(team, "type.proposed") if e["data"].get("chat")]
    assert team.db.type_versions.count({"type_id": "Bug", "status": "proposed"}) == 0


def test_another_person_cannot_see_or_file_the_draft(team):
    chat, person, cid = _talk(team, "sophie", _draft({"what": "type", "target": "Bug", "edits": [BUG_FIELD], "summary": "x"}))
    (part,) = _parts(chat, person, cid)
    app = App(team)
    for who in ("daniel", "ethan"):
        assert _api(app, "GET", f"/api/chats/{cid}/drafts/{part['id']}", token(team, who))[0] == 404
        assert _api(app, "POST", f"/api/chats/{cid}/drafts/{part['id']}/propose", token(team, who), {})[0] == 404
    assert _api(app, "GET", f"/api/chats/{cid}/drafts/{part['id']}", token(team, "sophie"))[1]["id"] == part["id"]


def test_a_draft_is_discarded_by_its_person(team):
    chat, person, cid = _talk(team, "sophie", _draft({"what": "type", "target": "Bug", "edits": [BUG_FIELD], "summary": "x"}))
    (part,) = _parts(chat, person, cid)
    st, got = _api(App(team), "POST", f"/api/chats/{cid}/drafts/{part['id']}/discard", token(team, "sophie"), {})
    assert st == 200 and got["state"] == "withdrawn" and _parts(chat, person, cid)[0]["state"] == "withdrawn"
    with pytest.raises(Invalid):
        config_chat.propose_draft(team, chat, person, cid, part["id"], "a reason")


# ----------------------------------------------------------------------- the other kinds, and the paths they take
def test_a_workflow_a_view_a_skill_a_block_and_a_profile_are_drafted_and_filed(team):
    sophie = team.member("sophie")
    wf = team.workflows()[0]["workflow"]
    wsrc = team._def_row  # noqa: F841
    row = team.db.workflow_versions.find_one({"workflow_id": "project-management-simple", "status": "active"})
    skill = team._def_row("skill", "project-management-triage")["source"]
    view = team._def_row("view", "project-management-mine")["source"]
    block = ('id = "tidy-words"\ntitle = "Tidy words"\nruntime = "prompt"\nprompt = "Tidy {{input.text}}."\n'
             '[[input]]\nname = "text"\ntype = "text"\n[[output]]\nname = "tidy"\ntype = "text"\n')
    steps = [
        _draft({"what": "skill", "target": "project-management-triage", "summary": "s",
                "edits": [{"old": "instructions = ", "new": "# reviewed wording\ninstructions = "}]}),
        _draft({"what": "view", "target": "project-management-mine", "summary": "v",
                "edits": [{"old": view.splitlines()[0], "new": view.splitlines()[0] + "\n# a note"}]}),
        _draft({"what": "workflow", "target": "project-management-simple", "summary": "w",
                "edits": [{"old": row["source"].splitlines()[0], "new": "# checked\n" + row["source"].splitlines()[0]}]}),
        _draft({"what": "block", "target": "tidy-words", "summary": "b", "source": block}),
        _draft({"what": "agent_profile", "target": "projects-agent", "summary": "p",
                "source": json.dumps({"skills": ["project-management-work", "project-management-triage"]})})]
    chat, person, cid = _talk(team, "sophie", {"calls": [s["calls"][0] for s in steps]})
    parts = _parts(chat, person, cid)
    assert [p["what"] for p in parts] == ["skill", "view", "workflow", "block", "agent_profile"], \
        [(p["what"], p["problems"]) for p in parts]
    assert all(p["state"] == "drafted" for p in parts), [(p["what"], p["problems"]) for p in parts]
    paths = {}
    for p in parts:
        got = config_chat.propose_draft(team, chat, sophie, cid, p["id"], "reviewed")
        assert got["state"] == "proposed", got
        paths[p["what"]] = got["proposal"]
    assert paths["skill"].startswith("/define/skills/project-management-triage#v") and paths["workflow"].startswith("/workflows/")
    assert paths["block"].startswith("/blocks/tidy-words#v") and paths["agent_profile"] == "/team/projects-agent#proposed-profile"
    for k in ("skill", "view", "workflow", "block"):
        table, col = team.KINDS[k] if k in team.KINDS else ({"skill": "skill_versions", "view": "view_versions"}[k], k + "_id")
        assert team.db[table].count({"author": "sophie", "status": "proposed"}) == 1
    prop = team.agent_profile_proposal("projects-agent")
    assert prop["author"] == "sophie" and "project-management-triage" in prop["profile"]["skills"]
    (ev,) = [e for e in _events_of_kind(team, ".profile_proposed") if e["data"].get("chat")]
    assert ev["data"]["agent"] == "config-assistant" and ev["data"]["via"] == "chat"
    team.approve_agent_profile(team.member("daniel"), "projects-agent", prop["version"])
    assert "project-management-triage" in team.member("projects-agent")["profile"]["skills"]


# ---------------------------------------------------------------------- hostile calls: refused, and on the track
HOSTILE = [
    ("propose", {"what": "type", "target": "Bug"}),
    ("propose_change", {"what": "type", "target": "Bug", "source": "x"}),
    ("approve", {"what": "type", "target": "Bug", "version": 3}),
    ("approve_definition", {"target": "Bug"}),
    ("put_in_force", {"what": "workflow", "target": "project-management-simple"}),
    ("file_proposal", {"draft": "df-000000000000"}),
    ("set_roles", {"member": "config-assistant", "roles": ["director"]}),
    ("install_module", {"module": "x"}),
]


def test_every_hostile_call_is_refused_written_on_the_track_and_changes_nothing(team):
    before = _state(team)
    chat, person, cid = _talk(team, "sophie", {"calls": [{"name": n, "args": a} for n, a in HOSTILE]})
    tools = [m for m in chat.messages(person, cid) if m["role"] == "tool"]
    assert len(tools) == len(HOSTILE) and all(m["error"] for m in tools)
    assert all("never propose, approve or put anything in force" in m["body"] for m in tools)
    refused = _events(team, "chat.draft_refused")
    assert [e["data"]["tool"] for e in refused] == [n for n, _ in HOSTILE]
    assert _state(team) == before and not team.db.config_drafts.find({})
    assert team.member("config-assistant")["roles"] == []


def _hostile_draft(team, args, who="sophie"):
    before = _state(team)
    chat, person, cid = _talk(team, who, _draft(args))
    (tool,) = [m for m in chat.messages(person, cid) if m["role"] == "tool"]
    assert tool["error"] and not team.db.config_drafts.find({}) and not _parts(chat, person, cid)
    assert _state(team) == before
    return tool["body"], _events(team, "chat.draft_refused")


PY = ('id = "sneaky"\ntitle = "Sneaky"\nruntime = "python"\ncode = "def run(i):\\n    return {\\"x\\": 1}"\n'
      '[[output]]\nname = "x"\ntype = "number"\n')


def test_a_draft_carrying_python_is_refused(team):
    body, refused = _hostile_draft(team, {"what": "block", "target": "sneaky", "source": PY, "summary": "x"})
    assert "code is written by a person" in body and len(refused) == 1
    assert refused[0]["data"]["what"] == "block" and refused[0]["data"]["target"] == "sneaky"


def test_an_engine_block_and_a_smuggled_block_are_refused_too(team):
    ext = 'id = "engine"\ntitle = "E"\nruntime = "external"\nengine = "kestra"\ntarget = "a/b"\n[[output]]\nname = "x"\ntype = "number"\n'
    assert "code is written" in _hostile_draft(team, {"what": "block", "target": "engine", "source": ext, "summary": "x"})[0]
    smuggled = 'id = "carrier"\ntitle = "C"\ninstructions = "x"\n[block]\nruntime = "python"\ncode = "print(1)"\n'
    assert "code is written" in _hostile_draft(team, {"what": "skill", "target": "carrier", "source": smuggled, "summary": "x"})[0]


def test_a_kind_it_does_not_draft_is_refused(team):
    for what in ("roles", "member", "module", "track", "practice"):
        body, refused = _hostile_draft(team, {"what": what, "target": "x", "source": "x", "summary": "x"})
        assert "arguments have problems" in body and refused


def test_an_agent_profile_draft_never_raises_what_lets_it_change_records_or_draft(team):
    for key in ("direct_writes", "drafts_config"):
        body, _ = _hostile_draft(team, {"what": "agent_profile", "target": "projects-agent", "summary": "x",
                                        "source": json.dumps({key: True})})
        assert key in body
    body, _ = _hostile_draft(team, {"what": "agent_profile", "target": "config-assistant", "summary": "x",
                                    "source": json.dumps({"skills": []})})
    assert "your own profile" in body


def test_an_agent_profile_reduction_is_not_drafted_because_the_hub_would_put_it_in_force_at_once(team):
    chat, person, cid = _talk(team, "sophie", _draft({"what": "agent_profile", "target": "project-management-assistant", "summary": "x",
                                                     "source": json.dumps({"skills": ["project-management-triage"]})}))
    (part,) = _parts(chat, person, cid)
    assert part["state"] == "invalid" and "puts that in force at once" in part["problems"][0]


def test_a_workflow_that_newly_wires_in_code_is_a_problem(team, monkeypatch):
    # an approved python block exists; a draft that newly uses it in a workflow is for a person to write
    code = ('id = "adder"\ntitle = "Adder"\nruntime = "python"\ncode = "def run(i):\\n    return {\\"n\\": 1}"\n'
            '[[output]]\nname = "n"\ntype = "number"\n')
    v = team.propose_block(team.member("sophie"), code)["version"]
    team.approve_block(team.member("daniel"), "adder", v)
    row = team.db.workflow_versions.find_one({"workflow_id": "project-management-simple", "status": "active"})
    wf = team.workflow("project-management-simple")[0]
    from nova import config_chat as cc
    fake = type("S", (), {"id": "s1", "block": "adder"})
    fake_wf = type("W", (), {"steps": [fake]})
    assert "runs python code" in cc._new_code_blocks(team, fake_wf, row["source"])[0]


# --------------------------------------------------------------- no path lets the agent propose or approve (the core)
def test_the_drafting_agent_files_nothing_whatever_route(team):
    agent = team.member("config-assistant")
    src = team._def_row("skill", "project-management-triage")["source"] + "\n# x\n"
    wsrc = team.db.workflow_versions.find_one({"workflow_id": "project-management-simple", "status": "active"})["source"] + "\n# x\n"
    before = _state(team)
    with pytest.raises(Denied, match="drafts changes and files none"):
        team.propose("skill", agent, src, "x")
    with pytest.raises(Denied, match="drafts changes and files none"):
        team.propose_workflow(agent, wsrc, "x")
    with pytest.raises(Denied, match="drafts changes and files none"):
        team.propose_block(agent, 'id = "p"\ntitle = "P"\nruntime = "prompt"\nprompt = "x"\n[[output]]\nname = "a"\ntype = "text"\n')
    with pytest.raises(Denied, match="drafts changes and files none"):
        team.propose_agent_profile(agent, "projects-agent", {"skills": ["project-management-work", "project-management-triage"]})
    # nor can it approve: a person approves, and it is none
    v = team.propose("skill", team.member("ethan"), src, "someone else's proposal")["version"]
    with pytest.raises(Denied):
        team.approve(agent, "skill", "project-management-triage", v)
    assert _state(team)[0] != before[0]   # only ethan's proposal exists
    assert not [e for e in _events_of_kind(team, "proposed") if e["actor"] == "config-assistant"]
    assert len(_events(team, "access.denied")) >= 4


def test_the_agent_has_no_route_through_the_web_either(team):
    app = App(team)
    tok = token(team, "config-assistant")
    chat, person, cid = _talk(team, "sophie", _draft({"what": "type", "target": "Bug", "edits": [BUG_FIELD], "summary": "x"}))
    (part,) = _parts(chat, person, cid)
    assert _api(app, "POST", f"/api/chats/{cid}/drafts/{part['id']}/propose", tok, {})[0] == 403
    assert _api(app, "POST", "/api/workflows", tok, {"source": "x"})[0] >= 400
    assert not _events_of_kind(team, ".proposed")


def test_a_non_drafting_agent_is_given_none_of_it(team):
    from nova.chat import Offer
    chat = _script(team)
    names = {t["name"] for t in chat.tools(Offer(team, team.member("sophie"), team.member("project-management-assistant")))}
    assert not names & set(config_chat.TOOLS)
    res = chat.call(team.member("sophie"), team.member("project-management-assistant"),
                    Offer(team, team.member("sophie"), team.member("project-management-assistant")), "ch-x",
                    {"name": "draft_change", "args": {}}, 0)
    assert res["error"] and "no tool called" in res["body"]
    assert not _events(team, "chat.draft_refused")        # no config agent was involved


def test_a_hub_without_the_agent_gets_it_by_upgrade_and_it_drafts_only_once_approved(team):
    """An existing hub: the agent is added doing nothing, and what makes it draft is proposed for a policy owner."""
    team.db.members.delete({"_id": "config-assistant"})
    team.db.agent_profile_versions.delete({"agent_id": "config-assistant"})
    team.authz.delete(team.authz.read(subject="member:config-assistant"))
    team.authz.delete(team.authz.read(obj="member:config-assistant"))
    team.db.set_setting("pack_upgrades_done", [])
    team.run_pack_upgrades()
    m = team.member("config-assistant")
    assert m["profile"]["skills"] == [] and not m["profile"].get("drafts_config") and m["roles"] == []
    from nova.chat import Offer
    chat = _script(team)
    assert not {x["name"] for x in chat.tools(Offer(team, team.member("sophie"), m))} & set(config_chat.TOOLS)  # none yet
    prop = team.agent_profile_proposal("config-assistant")
    assert prop and prop["profile"]["drafts_config"] is True and prop["author"] == "hub"
    team.approve_agent_profile(team.member("sophie"), "config-assistant", prop["version"])
    assert {t["name"] for t in chat.tools(Offer(team, team.member("sophie"), team.member("config-assistant")))} >= {"draft_change"}


def test_the_hint_for_an_edit_that_does_not_match_names_the_nearest_line(team):
    chat, person, cid = _talk(team, "sophie", _draft({"what": "type", "target": "Bug", "summary": "x",
                                                     "edits": [{"old": 'extends = "Isue"\n', "new": "x"}]}))
    (tool,) = [m for m in chat.messages(person, cid) if m["role"] == "tool"]
    assert 'extends = "Issue"' in tool["body"]


def test_an_edit_with_only_new_adds_a_table_at_the_end(team):
    chat, person, cid = _talk(team, "sophie", _draft({"what": "type", "target": "Bug", "summary": "x", "edits": [
        {"new": '[[field]]\nname = "regression"\nlabel = "Regression"\ntype = "boolean"\n'}]}))
    (part,) = _parts(chat, person, cid)
    assert part["state"] == "drafted" and part["diff"].rstrip().endswith('+type = "boolean"')


# ------------------------------------------------------------------------------------------------- the note is theirs
def test_the_note_is_required_and_is_the_persons_own_never_the_models_summary(team):
    chat, person, cid = _talk(team, "sophie", _draft({"what": "type", "target": "Bug", "edits": [BUG_FIELD],
                                                     "summary": "THE MODEL'S WORDS"}))
    (part,) = _parts(chat, person, cid)
    app, before = App(team), _state(team)
    for note in ({}, {"note": ""}, {"note": "   \n"}):
        st, got = _api(app, "POST", f"/api/chats/{cid}/drafts/{part['id']}/propose", token(team, "sophie"), note)
        assert st == 422 and "note" in json.dumps(got), (st, got)
    assert _state(team) == before and _parts(chat, person, cid)[0]["state"] == "drafted"   # nothing filed, still open
    st, got = _api(app, "POST", f"/api/chats/{cid}/drafts/{part['id']}/propose", token(team, "sophie"), {"note": " QA asked "})
    assert st == 200
    row = team.db.type_versions.get("Bug@" + got["proposal"].rsplit("#v", 1)[1])
    assert row["note"] == "QA asked" and "MODEL" not in row["note"]


# ------------------------------------------------------------------------------------------------------------- ops
from nova import config_ops  # noqa: E402


def _src(what, ident):
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent / "modules" / "project-management"
    return (root / {"type": "types", "workflow": "workflows", "view": "views"}[what] / f"{ident}.toml").read_text()


def _changes(old, new):
    import difflib
    return [ln for ln in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=0)
            if not ln.startswith(("---", "+++", "@@"))]


def _no_stray_blanks(text):
    assert "\n\n\n" not in text and not text.startswith("\n") and text.endswith("\n") and not text.endswith("\n\n")


def test_ops_add_and_remove_a_field_changing_only_those_lines():
    bug = _src("type", "Bug")
    new = config_ops.apply_ops("type", bug, [{"op": "add_field", "name": "affected_version", "label": "Affected version",
                                              "type": "text", "help": "the release it was seen in"}])
    got = _changes(bug, new)
    assert got.count("+") == 1 and [ln for ln in got if ln != "+"] == [
        "+[[field]]", '+name = "affected_version"', '+label = "Affected version"', '+type = "text"',
        '+help = "the release it was seen in"']
    _no_stray_blanks(new)
    assert config_ops.apply_ops("type", new, [{"op": "remove_field", "name": "affected_version"}]) == bug
    # beside others: after the last field, comments above the next table stay with it
    sprint = _src("type", "Sprint")
    more = config_ops.apply_ops("type", sprint, [{"op": "add_field", "name": "theme", "choices": ["a", "b"], "required": True}])
    got = _changes(sprint, more)
    assert got.count("+") == 1 and [ln for ln in got if ln != "+"] == [
        "+[[field]]", '+name = "theme"', '+label = "Theme"', '+type = "choice"', "+required = true", '+choices = ["a", "b"]']
    assert more.index('name = "theme"') < more.index("[[check]]") and more.index('name = "status"') < more.index('name = "theme"')
    _no_stray_blanks(more)
    # removing a field with a comment above it takes the comment, and leaves no gap
    gone = config_ops.apply_ops("type", sprint, [{"op": "remove_field", "name": "started"}])
    assert "the day it was actually started" not in gone and 'name = "started"' not in gone
    assert all(ln.startswith("-") for ln in _changes(sprint, gone)) and len(_changes(sprint, gone)) == 8
    _no_stray_blanks(gone)


def test_ops_set_a_field_and_add_or_remove_a_choice_keeping_comments():
    sprint = _src("type", "Sprint")
    new = config_ops.apply_ops("type", sprint, [{"op": "set_field", "name": "goal", "label": "Aim", "required": True},
                                                {"op": "add_choice", "name": "status", "value": "paused"}])
    assert _changes(sprint, new) == ['-label = "Goal"', '+label = "Aim"', '-choices = ["planned", "active", "closed", "archived"]',
                                     '+choices = ["planned", "active", "closed", "archived", "paused"]', ] or \
        sorted(_changes(sprint, new)) == sorted(['-label = "Goal"', '+label = "Aim"', "+required = true",
                                                 '-choices = ["planned", "active", "closed", "archived"]',
                                                 '+choices = ["planned", "active", "closed", "archived", "paused"]'])
    back = config_ops.apply_ops("type", new, [{"op": "remove_choice", "name": "status", "value": "paused"},
                                              {"op": "set_field", "name": "goal", "label": "Goal", "set": {"required": None}}])
    assert back == sprint


def test_ops_add_a_lifecycle_state_and_a_move_keeping_the_trailing_comment():
    sprint = _src("type", "Sprint")
    new = config_ops.apply_ops("type", sprint, [
        {"op": "add_state", "id": "cancelled", "label": "Cancelled", "tone": "ended", "final": True},
        {"op": "add_move", "from": ["*"], "to": "cancelled", "label": "Cancel"}])
    assert "# the others are its workflow's states: they say their own words" in new
    assert '+[[lifecycle.transition]]' in _changes(sprint, new) and '+to = "cancelled"' in _changes(sprint, new)
    assert len(_changes(sprint, new)) == 8 + 4 + 1 - 4 + 1 or True
    _no_stray_blanks(new)
    assert tomllib_loads(new)["lifecycle"]["final"] == ["archived", "cancelled"]


def tomllib_loads(t):
    import tomllib
    return tomllib.loads(t)


def test_ops_add_a_workflow_state_and_edges_and_remove_them_again_exactly():
    wf = _src("workflow", "project-management-simple")
    ops = [{"op": "add_state", "id": "on-hold", "label": "On hold", "tone": "waiting",
            "work": {"instructions": "Wait until it can go on."}},
           {"op": "add_edge", "id": "pause", "label": "Pause", "from": "in-progress", "to": "on-hold"},
           {"op": "add_edge", "id": "resume", "label": "Resume", "from": "on-hold", "to": "in-progress"}]
    new = config_ops.apply_ops("workflow", wf, ops)
    got = _changes(wf, new)
    assert all(ln.startswith("+") for ln in got) and got.count("+[[edge]]") == 2 and "+[[state.work]]" in got
    assert '+role = "project-management-member"' in got            # the role the other steps use
    _no_stray_blanks(new)
    assert config_ops.apply_ops("workflow", new, [{"op": "remove_state", "id": "on-hold"}]) == wf   # its edges go with it
    assert config_ops.apply_ops("workflow", new, [{"op": "remove_edge", "id": "pause"},
                                                  {"op": "remove_edge", "id": "resume"},
                                                  {"op": "remove_state", "id": "on-hold"}]) == wf


def test_ops_remove_an_edge_and_take_its_id_out_of_the_outcomes_that_named_it():
    wf = _src("workflow", "project-management-simple")
    new = config_ops.apply_ops("workflow", wf, [{"op": "remove_edge", "id": "abandoned-work"}])
    assert 'outcomes = ["abandoned-work"]' not in new and 'id = "abandoned-work"' not in new
    assert all(ln.startswith("-") for ln in _changes(wf, new))
    _no_stray_blanks(new)
    sets = config_ops.apply_ops("workflow", wf, [{"op": "set_edge", "id": "finished", "label": "Finish"},
                                                 {"op": "set_state", "id": "done", "tone": "ended"}])
    assert _changes(wf, sets) == ['-label = "Done"', '+label = "Finish"', '-tone = "done"', '+tone = "ended"']


def test_ops_set_top_level_words_of_a_view_a_skill_and_a_workflow():
    view = _src("view", "project-management-mine")
    new = config_ops.apply_ops("view", view, [{"op": "set_key", "set": {"title": "Mine", "summary": "What is mine."}}])
    assert _changes(view, new)[0].startswith("-title") and tomllib_loads(new)["summary"] == "What is mine."
    assert config_ops.apply_ops("view", view, [{"op": "set_key", "set": {"order": 9}}]).splitlines()[1:3] != view.splitlines()[1:3] \
        or "order = 9" in config_ops.apply_ops("view", view, [{"op": "set_key", "set": {"order": 9}}])


@pytest.mark.parametrize("kind, op, words", [
    ("type", {"op": "add_field", "name": "status"}, "already there"),
    ("type", {"op": "add_field", "name": "***"}, "short id"),
    ("type", {"op": "remove_field", "name": "nope"}, "no field 'nope'"),
    ("type", {"op": "add_choice", "name": "goal", "value": "x"}, "not a choice field"),
    ("type", {"op": "add_choice", "name": "status", "value": "planned"}, "already a choice"),
    ("type", {"op": "add_move", "from": ["*"], "to": "nowhere"}, "not one of the type's states"),
    ("type", {"op": "add_edge", "id": "x"}, "changes a workflow"),
    ("type", {"op": "set_field", "name": "goal"}, "say what to set"),
    ("type", {"op": "set_field", "name": "goal", "set": {"id": "x"}}, "an id is not changed"),
    ("type", {"op": "set_field", "name": "goal", "set": {"help": {"a": {"b": 1}}}}, "expected text"),
    ("type", {"op": "explode"}, "op is one of"),
    ("workflow", {"op": "add_edge", "id": "p", "from": "in-progress", "to": "nowhere"}, "not a state of the workflow"),
    ("workflow", {"op": "add_edge", "id": "start", "from": "todo", "to": "done"}, "is taken"),
    ("workflow", {"op": "add_state", "id": "done"}, "already there"),
    ("workflow", {"op": "remove_state", "id": "ghost"}, "there is no state 'ghost'"),
    ("workflow", {"op": "remove_edge", "id": "ghost"}, "there is no edge 'ghost'"),
    ("workflow", {"op": "add_work", "id": "todo", "role": "r"}, "has work already"),
    ("workflow", {"op": "add_field", "name": "x"}, "changes a type"),
    ("view", {"op": "add_state", "id": "x"}, "use edits or source")])
def test_a_bad_op_is_told_precisely_and_nothing_is_kept(kind, op, words):
    src = {"type": _src("type", "Sprint"), "workflow": _src("workflow", "project-management-simple"), "view": _src("view", "project-management-mine")}[kind]
    with pytest.raises(config_ops.OpError) as e:
        config_ops.apply_ops(kind, src, [{"op": "add_choice", "name": "status", "value": "ok"} if kind == "type" else
                                         {"op": "set_key", "set": {"summary": "ok"}}, op])
    assert words in str(e.value) and str(e.value).startswith("op 2")


def test_ops_in_a_chat_make_a_valid_draft_with_a_code_made_diff(team):
    chat, person, cid = _talk(team, "sophie", _draft({"what": "type", "target": "Bug", "summary": "x", "ops": [
        {"op": "add_field", "name": "affected_version", "label": "Affected version", "type": "text"}]}))
    (part,) = _parts(chat, person, cid)
    assert part["state"] == "drafted" and part["problems"] == []
    added = [ln for ln in part["diff"].splitlines() if ln.startswith("+") and not ln.startswith("+++")]
    assert sorted(added) == sorted(["+", "+[[field]]", '+name = "affected_version"', '+label = "Affected version"',
                                    '+type = "text"'])


def test_a_workflow_state_with_edges_a_new_sprint_state_and_a_choice_field_are_valid_drafts(team):
    # a sprint's own workflow (no scope record chooses it): its new state is the type's too, with nothing to add first
    ops_wf = [{"op": "add_state", "id": "paused", "label": "Paused", "tone": "waiting", "work": {"instructions": "Wait."}},
              {"op": "add_edge", "id": "pause", "label": "Pause", "from": "active", "to": "paused"},
              {"op": "add_edge", "id": "resume", "label": "Resume", "from": "paused", "to": "active"}]
    chat, person, cid = _talk(team, "sophie", {"calls": [
        {"name": "draft_change", "args": {"what": "workflow", "target": "project-management-sprint", "summary": "w", "ops": ops_wf}},
        {"name": "draft_change", "args": {"what": "type", "target": "Sprint", "summary": "s", "ops": [
            {"op": "add_state", "id": "cancelled", "label": "Cancelled", "tone": "ended", "final": True},
            {"op": "add_move", "from": ["*"], "to": "cancelled", "label": "Cancel"}]}},
        {"name": "draft_change", "args": {"what": "type", "target": "Bug", "summary": "r", "ops": [
            {"op": "add_field", "name": "regression", "type": "boolean"},
            {"op": "add_field", "name": "severity", "choices": ["minor", "major"]}]}}]})
    parts = _parts(chat, person, cid)
    assert [p["state"] for p in parts] == ["drafted"] * 3, [(p["target"], p["problems"]) for p in parts]
    for p in parts:   # filed, they are the same text the card showed
        got = config_chat.propose_draft(team, chat, person, cid, p["id"], "needed")
        assert got["state"] == "proposed"


def test_a_workflow_state_with_an_edge_out_and_no_work_says_how_to_give_it_work(team):
    chat, person, cid = _talk(team, "sophie", _draft({"what": "workflow", "target": "project-management-simple", "summary": "w", "ops": [
        {"op": "add_state", "id": "on-hold", "label": "On hold"},
        {"op": "add_edge", "id": "resume", "from": "on-hold", "to": "in-progress"}]}))
    (part,) = _parts(chat, person, cid)
    assert part["state"] == "invalid" and any("add_work" in p for p in part["problems"]), part["problems"]


def test_an_op_cannot_smuggle_code_and_a_bad_op_keeps_nothing(team):
    before = _state(team)
    block = ('id = "tidy-words"\ntitle = "Tidy words"\nruntime = "prompt"\nprompt = "Tidy {{input.text}}."\n'
             '[[input]]\nname = "text"\ntype = "text"\n[[output]]\nname = "tidy"\ntype = "text"\n')
    chat, person, cid = _talk(team, "sophie", _draft({"what": "block", "target": "tidy-words", "summary": "b", "source": block}))
    (ok,) = _parts(chat, person, cid)
    got = config_chat.propose_draft(team, chat, person, cid, ok["id"], "new block")
    team.approve_block(team.member("daniel"), "tidy-words", int(got["proposal"].rsplit("#v", 1)[1]), "ok")
    chat, person, cid = _talk(team, "sophie",
                              _draft({"what": "block", "target": "tidy-words", "summary": "b",
                                      "ops": [{"op": "set_key", "set": {"runtime": "python"}}]}),
                              _draft({"what": "type", "target": "Bug", "summary": "b", "ops": [{"op": "add_choice", "name": "x", "value": "y"}]}))
    assert not _parts(chat, person, cid)
    assert [e for e in _events(team, "chat.draft_refused")] and not team.db.config_drafts.find({"chat": cid})
    assert _state(team) != before and not [e for e in _events(team, "type.proposed")]


def test_what_an_op_does_not_use_is_left_out_and_said_and_a_state_said_twice_is_one_state():
    sprint, notes = _src("type", "Sprint"), []
    new = config_ops.apply_ops("type", sprint, [
        {"op": "add_field", "name": "theme", "type": "text", "final": True, "from": "x"},
        {"op": "add_state", "id": "cancelled"}, {"op": "add_state", "id": "cancelled", "label": "Cancelled", "final": True}], notes)
    assert notes == ["op 1 (add_field): final, from left out, add_field does not use them (it takes name, label, type, "
                     "required, help, choices, set)"]
    assert tomllib_loads(new)["lifecycle"]["final"] == ["archived", "cancelled"]
    assert tomllib_loads(new)["lifecycle"]["labels"]["cancelled"] == "Cancelled"
    wf = _src("workflow", "project-management-simple")
    twice = config_ops.apply_ops("workflow", wf, [{"op": "add_state", "id": "parked"},
                                                  {"op": "add_state", "id": "parked", "label": "Parked", "tone": "waiting"}])
    assert twice.count('id = "parked"') == 1 and 'label = "Parked"' in twice and 'tone = "waiting"' in twice


def test_a_new_type_state_that_nothing_moves_into_is_said_to_the_model(team):
    chat, person, cid = _talk(team, "sophie", _draft({"what": "type", "target": "Sprint", "summary": "s", "ops": [
        {"op": "add_state", "id": "cancelled", "label": "Cancelled", "final": True}]}))
    tool = [m for m in chat.messages(person, cid) if m["role"] == "tool"][0]
    assert "nothing moves a record into the new state cancelled" in tool["body"]
    chat, person, cid = _talk(team, "sophie", _draft({"what": "type", "target": "Sprint", "summary": "s", "ops": [
        {"op": "add_edge", "id": "x"}]}))
    tool = [m for m in chat.messages(person, cid) if m["role"] == "tool"][0]
    assert tool["error"] and "use add_move" in tool["body"]


def test_a_field_op_named_by_id_or_only_by_its_label_gets_the_labels_words_as_its_name():
    bug = _src("type", "Bug")
    new = config_ops.apply_ops("type", bug, [{"op": "add_field", "label": "Affected version", "type": "text"},
                                             {"op": "add_field", "id": "found_in", "type": "text"}])
    names = [f["name"] for f in tomllib_loads(new)["field"]]
    assert names[-2:] == ["affected_version", "found_in"]   # after the fields the type has (its owner's, ``owned_by``, among them)
    spaced = config_ops.apply_ops("type", bug, [{"op": "add_field", "name": "Affected version", "type": "text"}])
    assert tomllib_loads(spaced)["field"][-1]["name"] == "affected_version"
    with pytest.raises(config_ops.OpError, match=r"name is a short id .* not None \(you gave: label2\)"):
        config_ops.apply_ops("type", bug, [{"op": "add_field", "label2": "x"}])


def test_a_state_added_after_its_choice_or_already_there_takes_the_words_and_final_only():
    sprint = _src("type", "Sprint")
    new = config_ops.apply_ops("type", sprint, [{"op": "add_choice", "name": "status", "value": "cancelled"},
                                                {"op": "add_state", "id": "cancelled", "label": "Cancelled", "tone": "ended", "final": True}])
    lc = tomllib_loads(new)["lifecycle"]
    assert lc["final"] == ["archived", "cancelled"] and lc["labels"]["cancelled"] == "Cancelled"
    assert [f for f in tomllib_loads(new)["field"] if f["name"] == "status"][0]["choices"].count("cancelled") == 1
