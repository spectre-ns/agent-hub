"""The three chat features as one product: the full-window chat, configuration by prompt and document agents.

What they rely on, together: one extension point in the chat that both features use (arguments checked once, a tool not
offered refused alike); a drafted change's card on the line of the tool that drafted it and a document agent's sources on
the answer; which agent is which, read from Nova's own marks; a document agent never drafts and is never drafted for
(its own page is where it changes); the sources panel names only what the viewer may read; and a workflow state its
record type's status lacks is a problem on the card, not a surprise after approval."""

import json

import pytest

from conftest import snapshot_hub
from nova import config_chat, sources
from nova.chat import CHAT_EXTENSIONS, chat_of
from nova.hub import EVERYONE, Invalid
from nova.models import ModelGateway
from nova.web.server import App
from test_source_agents import (CHLOE, DANIEL, ETHAN, SOPHIE, a_third_policy_owner, ask, finds, lake_story, made,
                                made_by, _get, page)
from test_web import token


@pytest.fixture
def team(monkeypatch):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    return snapshot_hub("join:openteams", "openteams", lambda h: h.install("openteams", demo=True))


def _api(app, method, path, tok, body=None):
    from test_chat_page import _api as call
    return call(app, method, path, tok, body)


def _scripted(hub, *script):
    steps, seen = list(script), []

    def chat(ctx):
        seen.append(ctx)
        step = steps.pop(0) if steps else {"text": "That is all."}
        return step(ctx) if callable(step) else step
    chat_of(hub, ModelGateway(hub, standins={**hub.pack.standins, "chat": chat}, scripted=True))
    return seen


def _results(ctx):
    return [r["text"] for rd in ctx["rounds"] if rd["role"] == "results" for r in rd["results"]]


def _talk(hub, who, agent, text, *script):
    seen = _scripted(hub, *script)
    chat = chat_of(hub)
    cid = chat.start(hub.member(who), agent)["id"]
    chat.say(hub.member(who), cid, text)
    return seen, cid, chat.messages(hub.member(who), cid)


BUG = {"what": "type", "target": "Bug", "summary": "a field",
       "ops": [{"op": "add_field", "name": "seen_in", "label": "Seen in", "type": "text"}]}


# ------------------------------------------------------------------------------------------- one extension point
def test_both_features_use_the_one_extension_point_once_each(team):
    kinds = [type(e).__module__ + "." + type(e).__name__ for e in CHAT_EXTENSIONS]
    assert sorted(kinds) == ["nova.config_chat.ConfigChat", "nova.sources.Extension"]
    config_chat.install()
    sources.install()
    assert len(CHAT_EXTENSIONS) == 2        # asking again adds nothing
    for e in CHAT_EXTENSIONS:
        assert all(callable(getattr(e, n)) for n in ("tools", "handles", "prompt", "run"))


def test_an_extension_tool_not_offered_is_refused_alike_and_one_offered_has_its_arguments_checked(team):
    # an agent that is neither: both features' tools are names it was not given
    seen, cid, msgs = _talk(team, ETHAN, "project-management-assistant", "hello",
                            {"calls": [{"name": "sources_search", "args": {"query": "x"}},
                                       {"name": "draft_change", "args": BUG},
                                       {"name": "approve_everything", "args": {}}]}, {"text": "ok"})
    told = _results(seen[-1])
    assert all("there is no tool called" in t for t in told), told
    # the configuration assistant, for a policy owner: a call whose arguments are not the tool's is told so, once, by the
    # chat (not by the extension), and a bad draft_change is on the track as a refused draft
    seen, cid, msgs = _talk(team, SOPHIE, "config-assistant", "please",
                            {"calls": [{"name": "draft_change", "args": {"what": "type"}},
                                       {"name": "list_definitions", "args": {"what": "no-such-kind"}}]}, {"text": "ok"})
    told = _results(seen[-1])
    assert all("the arguments have problems" in t for t in told), told
    assert [e for e in team.db.events.find({"action": "chat.draft_refused"})]


# ---------------------------------------------------------------------------------------------- parts, in place
def test_a_card_stays_on_its_tool_line_and_the_sources_go_with_the_answer_once(team):
    _, cid, msgs = _talk(team, SOPHIE, "config-assistant", "please", {"calls": [{"name": "draft_change", "args": BUG}]},
                         {"text": "Drafted."})
    tool = next(m for m in msgs if m["role"] == "tool" and m["tool"] == "draft_change")
    assert [p["kind"] for p in tool["parts"]] == ["draft"] and not msgs[-1].get("parts")
    a = page(team, "Onboarding", "New staff get a laptop on day one.")
    aid = made(team, [f"record:{a}"], name="Onboarding helper")
    _, cid, msgs = _talk(team, CHLOE, aid, "What do new staff get?",
                         {"calls": [{"name": "sources_search", "args": {"query": "laptop"}}]},
                         {"text": "A laptop on day one (Onboarding)."})
    tool = next(m for m in msgs if m["role"] == "tool")
    assert not tool.get("parts")                                   # the sources are not drawn twice
    assert [p["kind"] for p in msgs[-1]["parts"]] == ["sources"]
    assert [i["title"] for i in msgs[-1]["parts"][0]["items"]] == ["Onboarding"]


# ------------------------------------------------------------------------------------------ which agent is which
def test_the_picker_and_the_panel_know_each_kind_from_nova_not_from_a_guess(team):
    a = page(team, "Onboarding", "New staff get a laptop on day one.")
    aid = made(team, [f"record:{a}"], name="Onboarding helper")
    app, tok = App(team), token(team, CHLOE)
    got = {x["id"]: [k["id"] for k in x["kinds"]] for x in _api(app, "GET", "/api/chats", tok)[1]["agents"]}
    assert got["config-assistant"] == ["configuration"] and got[aid] == ["documents"]
    assert got["projects-researcher"] == ["internet"] and got["project-management-assistant"] == []
    assert got["pr-reviewer"] == ["internet"] and "projects-planner" not in got   # the researcher alone plans
    # a profile that names sources makes nothing of an agent; the mark does
    team.db.members.set("project-management-assistant", {"profile": {**team.member("project-management-assistant")["profile"], "sources": ["x"]}})
    got = {x["id"]: [k["id"] for k in x["kinds"]] for x in _api(app, "GET", "/api/chats", tok)[1]["agents"]}
    assert got["project-management-assistant"] == []


def test_the_panel_lists_only_the_sources_the_viewer_may_read_and_counts_the_rest(team):
    open_page = page(team, "Onboarding", "New staff get a laptop on day one.")
    private, _proj = lake_story(team)            # a story only the Lakeshore people read
    aid = made_by(team, [f"record:{open_page}", f"record:{private}"], approver=a_third_policy_owner(team),
                  name="Mixed helper")           # Sophie proposes; Priya, who is on the project, approves
    app = App(team)

    def facts(who):
        cid = _api(app, "POST", "/api/chats", token(team, who), {"agent": aid})[1]["chat"]["id"]
        return _api(app, "GET", f"/api/chats/{cid}", token(team, who))[1]["chat"]["agent_facts"]
    outsider = facts(CHLOE)
    assert [i["label"] for i in outsider["documents"]["items"]] == ["Wiki page: Onboarding"]
    assert outsider["documents"]["hidden"] == 1
    assert "Lakeshore" not in json.dumps(outsider) and private not in json.dumps(outsider)   # no title, no ref
    assert outsider["href"] == f"/team/{aid}"                      # not an owner: no link to its page
    insider = facts("priya")
    assert insider["documents"]["hidden"] == 0 and len(insider["documents"]["items"]) == 2
    owner = facts(DANIEL)
    assert owner["href"] == f"/agents/{aid}"
    assert owner["documents"]["hidden"] == 1 and len(owner["documents"]["items"]) == 1   # an owner reads no more than anyone


# ----------------------------------------------------------------------- answer-only agents never draft or are drafted
def test_a_document_agent_never_drafts_and_is_never_drafted_for(team):
    a = page(team, "Onboarding", "New staff get a laptop on day one.")
    aid = made(team, [f"record:{a}"], name="Onboarding helper")
    agent = team.member(aid)
    assert team.is_answer_only(agent) and not config_chat.drafting_agent(team, {**agent, "profile": {**agent["profile"],
                                                                                                "drafts_config": True}})
    with pytest.raises(Invalid):
        team._check_profile({"max_risk": "low", "skills": [], "drafts_config": True}, aid)
    # a draft of its profile is refused, with a pointer to its own page, and is on the track
    seen, cid, msgs = _talk(team, SOPHIE, "config-assistant", "please", {"calls": [
        {"name": "draft_change", "args": {"what": "agent_profile", "target": aid, "summary": "x",
                                          "source": json.dumps({"skills": ["config-assistant"]})}}]}, {"text": "ok"})
    told = _results(seen[-1])[0]
    assert f"/agents/{aid}" in told and "draft" in told
    assert not team.db.config_drafts.find({"chat": cid})
    assert [e for e in team.db.events.find({"action": "chat.draft_refused"}) if aid in json.dumps(e["data"])]
    # and it is told in the list, so the assistant does not try
    seen, cid, msgs = _talk(team, SOPHIE, "config-assistant", "please",
                            {"calls": [{"name": "list_definitions", "args": {"what": "agent_profile"}}]}, {"text": "ok"})
    assert f"/agents/{aid}" in _results(seen[-1])[0]


# -------------------------------------------------------------------------------- a workflow state the type lacks
def test_a_workflow_state_the_types_status_field_lacks_is_a_problem_on_the_card(team):
    ops = [{"op": "add_state", "id": "on-hold", "label": "On hold", "tone": "waiting", "work": {"instructions": "Wait."}},
           {"op": "add_edge", "id": "pause", "label": "Pause", "from": "in-progress", "to": "on-hold"},
           {"op": "add_edge", "id": "resume", "label": "Resume", "from": "on-hold", "to": "in-progress"}]
    for wid in ("project-management-simple", "project-management-review"):
        _, cid, msgs = _talk(team, SOPHIE, "config-assistant", "please", {"calls": [
            {"name": "draft_change", "args": {"what": "workflow", "target": wid, "summary": "w", "ops": ops}}]},
                             {"text": "ok"})
        part = next(p for m in msgs for p in (m.get("parts") or []) if p["kind"] == "draft")
        assert part["state"] == "invalid", part
        assert any("on-hold" in p and "add the state to the type first, or in the same change" in p
                   for p in part["problems"]), part["problems"]
    # the same words the type's check says once it is approved (the check this one runs earlier)
    assert "does not take" in part["problems"][0]


def test_that_problem_goes_once_the_type_has_the_state(team):
    """Adding the state to the type first (a person's proposal, approved) takes the status problem off the same draft."""
    src = team._def_row("type", "Issue")["source"]
    new = src.replace('"wont-do"', '"wont-do", "on-hold"', 1) if '"wont-do"' in src else None
    if new is None or new == src:
        pytest.skip("the type lists its states another way")
    v = team.propose("type", team.member(SOPHIE), new, "an on-hold state")["version"]
    team.approve(team.member(DANIEL), "type", "Issue", v)
    assert "on-hold" in team.record_type("Issue").states()
    ops = [{"op": "add_state", "id": "on-hold", "label": "On hold", "tone": "waiting", "work": {"instructions": "Wait."}},
           {"op": "add_edge", "id": "pause", "label": "Pause", "from": "in-progress", "to": "on-hold"},
           {"op": "add_edge", "id": "resume", "label": "Resume", "from": "on-hold", "to": "in-progress"}]
    _, cid, msgs = _talk(team, SOPHIE, "config-assistant", "please", {"calls": [
        {"name": "draft_change", "args": {"what": "workflow", "target": "project-management-simple", "summary": "w", "ops": ops}}]},
                         {"text": "ok"})
    part = next(p for m in msgs for p in (m.get("parts") or []) if p["kind"] == "draft")
    # the status check no longer names it (the type's own other check, where a cancelled state goes, is its own)
    assert not any("does not take" in p or "add the state to the type" in p for p in part["problems"]), part["problems"]


# --------------------------------------------------------------------------------------------------- links, demo
def test_the_team_page_of_a_document_agent_links_to_its_page_and_its_page_to_a_new_chat(team):
    a = page(team, "Onboarding", "New staff get a laptop on day one.")
    aid = made(team, [f"record:{a}"], name="Onboarding helper")
    app = App(team)
    for who, linked in ((DANIEL, True), (CHLOE, False)):
        st, html = _get(app, f"/team/{aid}", who, team)
        assert st == 200 and (f'href="/agents/{aid}"' in html) is linked
    st, html = _get(app, f"/agents/{aid}", DANIEL, team)
    assert f'href="/chat?new=1&amp;agent={aid}"' in html and "Talk with it" in html
    st, html = _get(app, "/chat", DANIEL, team)
    assert 'href="/agents/new"' in html and 'href="/agents"' in html          # a policy owner's rail foot
    st, html = _get(app, "/chat", CHLOE, team)
    assert st == 200 and 'href="/agents/new"' not in html and 'href="/agents"' not in html


def test_the_demo_has_one_approved_wiki_helper_that_anyone_may_talk_with_and_the_track_verifies(team):
    ver = sources.active_version(team, "docs-wiki-helper")
    assert ver and ver["sources"] == [{"kind": "type", "type": "WikiPage"}] and ver["talk_roles"] == [EVERYONE]
    assert ver["author"] != ver["approved_by"] and {ver["author"], ver["approved_by"]} == {SOPHIE, DANIEL}
    member = team.member("docs-wiki-helper")
    assert team.is_document_agent(member) and team.may_talk(team.member("hannah"), member)
    v = team.verify()
    assert v["ok"], v


# ------------------------------------------------------- what a source names is not what a person may be shown of it
def _public_story(hub, words):
    """A story of the open Platform project (anyone who reads stories reads it), with words of its own."""
    proj = next(p for p in hub.records.search("Project") if p.get("code") == "PLAT")
    s = next(r for r in hub.records.search("Story", limit=50) if hub.owner_chain(r)[-1] == f"Project/{proj['id']}")
    hub.update_record(hub.member(CHLOE), f"Story/{s['id']}", {"description": words})
    return f"Story/{s['id']}"


def _what_the_asker_is_shown(hub, aid, who, question, answer):
    """The whole of a conversation with a document agent as one person has it: the passages the model is given, the
    answer's sources part, and the panel and the agent-sources API the page draws (as json)."""
    from test_source_agents import results
    msg, seen, msgs = ask(hub, who, aid, question, {"calls": [{"name": "sources_search", "args": {"query": question}}]},
                          {"text": answer})
    app = App(hub)
    cid = _api(app, "POST", "/api/chats", token(hub, who), {"agent": aid})[1]["chat"]["id"]
    facts = _api(app, "GET", f"/api/chats/{cid}", token(hub, who))[1]["chat"]["agent_facts"]
    st, api = _get(app, f"/api/agents/{aid}/sources", who, hub)
    assert st == 200
    given = " ".join(r for ctx in seen for r in results(ctx))
    return given, msg.get("parts") or [], json.dumps(facts) + api, json.dumps(msgs)


def test_a_type_source_with_a_private_record_gives_the_asker_only_the_records_they_may_read(team):
    """_refs of ``type:``: the hub lists every Story (the Lakeshore one too); the asker is shown only the open one, in
    the search, the answer's sources part and the Details panel, which says only that one source is hidden."""
    h = team
    private, _proj = lake_story(h)                     # "...the rollback codeword is marmalade." (Lakeshore people)
    open_story = _public_story(h, "Environments are cleaned up on Friday evening, the tangerine rule.")
    title = h.title(h.records.read(*private.split("/")))
    aid = made_by(h, ["type:Story"], approver=a_third_policy_owner(h), name="Story reader")
    assert {r["ref"] for r in sources.resolve(h, sources.active_version(h, aid)["sources"])} >= {private, open_story}
    q = "tangerine rule rollback codeword"
    assert {x["ref"] for x in finds(h, aid, "priya", q)} == {private, open_story}   # on the project: both
    hits = finds(h, aid, CHLOE, q)
    assert [x["ref"] for x in hits] == [open_story] and "marmalade" not in json.dumps(hits)
    # the stories Priya reads and Chloe does not (the private project's, as many as the demo has): counted, not a literal
    walled = [r for r in h.records.search("Story", limit=None)
              if h.kept_from(h.member(CHLOE), f"Story/{r['id']}", reaching=True)
              and not h.kept_from(h.member("priya"), f"Story/{r['id']}", reaching=True)]
    assert private in [f"Story/{r['id']}" for r in walled]
    assert sources.search(h, h.member(CHLOE), aid, q)["documents"] + len(walled) \
        == sources.search(h, h.member("priya"), aid, q)["documents"]
    assert sources.read(h, h.member(CHLOE), aid, f"{private}#description", 0) is None
    given, parts, panel, thread = _what_the_asker_is_shown(h, aid, CHLOE, q, "Friday evening.")
    assert "tangerine" in given and "marmalade" not in given
    assert [i["ref"] for i in parts[0]["items"]] == [f"{open_story}#description"]
    for shown in (json.dumps(parts), panel, thread):
        assert "marmalade" not in shown and private not in shown and title not in shown
    assert json.loads(_get(App(h), f"/api/agents/{aid}/sources", CHLOE, h)[1])["hidden"] == 1


def test_a_tree_source_that_reaches_a_record_out_of_scope_never_shows_it_to_the_asker(team):
    """_refs of ``tree:``: the hub walks the links under the root, whoever may read what it finds. A story of the private
    project linked under an open epic (a link made across scopes) is found by the walk, and still not shown."""
    h = team
    private, _proj = lake_story(h)
    open_story = _public_story(h, "Environments are cleaned up on Friday evening, the tangerine rule.")
    epic = h.records.read(*open_story.split("/"))["owned_by"]["reference"]
    private_rec = h.records.read(*private.split("/"))
    h.db.links.insert({"_id": f"{private}|owned_by|{epic}", "from_ref": private, "rel": "owned_by", "to_ref": epic})
    aid = made_by(h, [f"tree:{epic}"], approver=a_third_policy_owner(h), name="Epic reader")
    assert private in {r["ref"] for r in sources.resolve(h, sources.active_version(h, aid)["sources"])}   # walked
    q = "tangerine rule rollback codeword"
    assert [x["ref"] for x in finds(h, aid, CHLOE, q)] == [open_story]
    assert any(x["ref"] == private for x in finds(h, aid, "priya", q))
    given, parts, panel, thread = _what_the_asker_is_shown(h, aid, CHLOE, q, "Friday evening.")
    assert "marmalade" not in given and [i["ref"] for i in parts[0]["items"]] == [f"{open_story}#description"]
    for shown in (json.dumps(parts), panel, thread):
        assert "marmalade" not in shown and private not in shown and h.title(private_rec) not in shown
    # the source itself names a record she may read (the epic), but not all it holds: the panel does not offer it as hers
    assert json.loads(_get(App(h), f"/api/agents/{aid}/sources", CHLOE, h)[1])["sources"] == []


def test_warm_and_the_index_tell_a_caller_numbers_and_a_page_counts_only_what_its_viewer_may_read(team):
    """The index is the hub's: it holds the private words, and what comes back of building it is numbers. A page's count
    of what is indexed is of the documents its viewer may read."""
    h = team
    private, _proj = lake_story(h)
    _public_story(h, "Environments are cleaned up on Friday evening, the tangerine rule.")
    title = h.title(h.records.read(*private.split("/")))
    aid = made_by(h, ["type:Story"], approver=a_third_policy_owner(h), name="Story reader")
    specs = sources.active_version(h, aid)["sources"]
    got = sources.warm(h, specs)
    assert set(got) == {"documents", "passages", "unreadable"} and all(isinstance(v, int) for v in got.values())
    assert "marmalade" not in json.dumps(got) and title not in json.dumps(got)
    assert h.db.source_passages.count({"ref": private}) >= 1                  # built, with the private words in it
    app = App(h)
    seen = {}
    for who in (SOPHIE, DANIEL):
        st, pg = _get(app, f"/agents/{aid}", who, h)
        assert st == 200 and "marmalade" not in pg
        seen[who] = int(pg.split("<p class='muted'>")[1].split(" ")[0])
    assert seen[SOPHIE] == sources.indexed_for(h, h.member(SOPHIE), specs) and seen[DANIEL] == sources.indexed_for(
        h, h.member(DANIEL), specs)
    assert seen[DANIEL] < seen[SOPHIE]            # Daniel is on no Lakeshore project: that story is not counted for him
    assert sources.indexed_for(h, h.member(CHLOE), specs) == seen[DANIEL]
