"""The whole-window chat page, ``/chat`` and ``/chat/<id>``: a person's own pages only, no floating button on it, a
conversation another person started is not found, its entry on the sidebar, the New agent link for a policy owner
only, the agents marked by kind with a line on what each is, and a message's ``parts`` (a drafted change, the sources
an answer used) passed through the API as the hub stored them. How it is drawn is tested in
tests/test_chat_page_in_browser.py."""

import json

from nova.chat import chat_of
from nova.web.server import App
from test_chat_web import DOCK, _api, _get, _scripted
from test_web import token

PART = {"kind": "draft", "id": "df-0123456789ab", "what": "workflow", "target": "bug", "title": "A change",
        "summary": "Words.", "diff": "--- a\n+++ b\n+x", "problems": [], "state": "drafted", "proposal": ""}
SOURCES = {"kind": "sources", "items": [{"ref": "Document/d1", "title": "A document", "href": "/records/Document/d1",
                                         "where": "p. 3"}]}


def _owner(hub) -> str:
    return next(m["id"] for m in hub.members("person") if m["status"] == "active" and hub.is_policy_owner(m))


def _other(hub, owner: str) -> str:
    return next(m["id"] for m in hub.members("person") if m["status"] == "active" and m["id"] != owner
                and not hub.is_policy_owner(m) and chat_of(hub).agents(m))


def test_the_page_is_a_person_s_own_and_has_no_floating_button(hub):
    app = App(hub)
    amara = token(hub, "dr-amara")
    st, page = _get(app, "/chat", amara)
    assert st == 200 and "data-chat-page" in page and DOCK not in page
    assert 'data-view="list"' in page and 'href="/chat"' in page
    assert 'data-view="pick"' in _get(app, "/chat?new=1", amara)[1]
    cid = _api(app, "POST", "/api/chats", amara, {"agent": "clinical-admin-agent"})[1]["chat"]["id"]
    st, page = _get(app, f"/chat/{cid}", amara)
    assert st == 200 and f'data-cid="{cid}"' in page and 'data-view="chat"' in page and DOCK not in page
    assert st == 200 and DOCK in _get(app, "/", amara)[1]  # the rest of the work keeps it
    assert _get(app, "/chat", None)[0] in (303, 401)  # signed out: sign in first
    assert _get(app, "/chat", token(hub, "scribe-agent"))[0] == 403  # an agent talks with nobody


def test_a_conversation_another_person_started_is_not_found(hub):
    app = App(hub)
    amara = token(hub, "dr-amara")
    cid = _api(app, "POST", "/api/chats", amara, {"agent": "clinical-admin-agent"})[1]["chat"]["id"]
    assert _get(app, f"/chat/{cid}", token(hub, "rana"))[0] == 404
    assert _get(app, "/chat/ch-000000000000", amara)[0] == 404


def test_the_sidebar_lists_chat_and_only_a_policy_owner_is_offered_new_agent(hub):
    app = App(hub)
    owner = _owner(hub)
    other = _other(hub, owner)
    for who, offered in ((owner, True), (other, False)):
        st, page = _get(app, "/chat", token(hub, who))
        assert st == 200 and '<a class="nav on" href="/chat" aria-current="page">' in page
        assert ('href="/agents/new"' in page) is offered and ('data-owner="1"' in page) is offered
    assert 'href="/chat"' in _get(app, "/", token(hub, other))[1]  # on the work pages too


def test_the_agents_carry_their_kinds_and_a_line_on_what_each_is(hub):
    _scripted(hub)
    app = App(hub)
    amara = token(hub, "dr-amara")
    agents = {a["id"]: a for a in _api(app, "GET", "/api/chats", amara)[1]["agents"]}
    plain = agents["clinical-admin-agent"]
    assert plain["kinds"] == [] and plain["about"]  # every agent has its line
    member = hub.member("clinical-admin-agent")
    # a reviewed profile that says it drafts configuration makes it a configuration agent; a profile naming "sources"
    # (a guess the page once made) makes it nothing: only the mark on the member row makes an agent a document agent
    hub.db.members.set("clinical-admin-agent", {"profile": {**member["profile"], "drafts_config": True,
                                                            "sources": ["Document/a", "Document/b"]}})
    agents = {a["id"]: a for a in _api(app, "GET", "/api/chats", amara)[1]["agents"]}
    assert [k["id"] for k in agents["clinical-admin-agent"]["kinds"]] == ["configuration"]
    cid = _api(app, "POST", "/api/chats", amara, {"agent": "clinical-admin-agent"})[1]["chat"]["id"]
    facts = _api(app, "GET", f"/api/chats/{cid}", amara)[1]["chat"]["agent_facts"]
    assert "documents" not in facts and facts["may"] and [k["id"] for k in facts["kinds"]] == ["configuration"]
    # the mark makes it a document agent, and one that only answers never drafts, whatever its profile says
    from nova.hub import EVERYONE
    hub.db.members.set("clinical-admin-agent", {"answers_from": "documents"})
    hub.db.agent_source_versions.insert({"_id": "clinical-admin-agent@1", "agent_id": "clinical-admin-agent", "version": 1,
                                         "status": "active", "talk_roles": [EVERYONE], "sources": [], "name": "x",
                                         "title": "", "instructions": "x" * 30, "model": "standin"})
    agents = {a["id"]: a for a in _api(app, "GET", "/api/chats", amara)[1]["agents"]}
    assert [k["id"] for k in agents["clinical-admin-agent"]["kinds"]] == ["documents"]


def test_a_message_s_parts_reach_the_page_as_stored(hub):
    _scripted(hub)
    app = App(hub)
    amara = token(hub, "dr-amara")
    cid = _api(app, "POST", "/api/chats", amara, {"agent": "clinical-admin-agent"})[1]["chat"]["id"]
    chat_of(hub)._add(cid, "agent", "Here is a draft.", parts=[PART, SOURCES])
    chat_of(hub)._add(cid, "agent", "No parts here.")
    got = _api(app, "GET", f"/api/chats/{cid}?since=0", amara)[1]["messages"]
    assert got[0]["parts"] == [PART, SOURCES] and "parts" not in got[1]
    assert json.dumps(got[0]["parts"]) == json.dumps([PART, SOURCES])
