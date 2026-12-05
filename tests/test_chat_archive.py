"""Archiving a conversation: the person who started it takes it out of their list. Nothing of it is deleted.

What it holds to: the chat, every message, every change drafted in it and the records its agent read stay in the
database (and what was kept from it elsewhere stays as it is); an archived chat leaves its person's list (it is listed
with ``archived=1``), still opens by its address, and takes no message until it is restored; the track gains
``chat.archived`` (ids and a count, never words) and ``chat.restored``, and still verifies; anyone else's conversation
is "no such conversation" (another person's, a policy owner's reach, an agent's); a conversation whose agent is
answering is refused, in words that say what to do. And the track answers "which records did the agent read in this
conversation": each chat call that shows it records is a ``chat.records_read`` event (the chat, the tool, the refs;
caused by the call's ``mcp.called``)."""

import json

import pytest

from conftest import a_space, snapshot_hub
from nova import web_access
from nova.chat import ARCHIVED, chat_of
from nova.hub import Invalid, NotFound
from nova.web.server import App
from test_chat_web import _api
from test_internet_isolation import scripted
from test_source_agents import _post, page
from test_web import token

ETHAN, CHLOE, SOPHIE = "ethan", "chloe", "sophie"
ASSISTANT = "project-management-assistant"
BUG = {"what": "type", "target": "Bug", "summary": "a field",
       "ops": [{"op": "add_field", "name": "seen_in", "label": "Seen in", "type": "text"}]}
WAIT = "Wait for the answer to finish, then archive the conversation."


@pytest.fixture
def team(monkeypatch):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    monkeypatch.delenv(web_access.ENV, raising=False)
    web_access.forget_tools()
    return snapshot_hub("keep:openteams", "openteams", lambda h: h.install("openteams", demo=True))


def talk(hub, who, agent, text, *script):
    scripted(hub, *script)
    chat = chat_of(hub)
    cid = chat.start(hub.member(who), agent)["id"]
    chat.say(hub.member(who), cid, text)
    return cid, chat.messages(hub.member(who), cid)


def held(hub, cid) -> dict:
    """What the database holds of the conversation, in every collection that keeps chat data."""
    return {"chats": hub.db.chats.count({"_id": cid}), "chat_messages": hub.db.chat_messages.count({"chat": cid}),
            "config_drafts": hub.db.config_drafts.count({"chat": cid})}


def listed(app, hub, who, archived=False) -> list[str]:
    st, got = _api(app, "GET", "/api/chats" + ("?archived=1" if archived else ""), token(hub, who))
    assert st == 200
    return [c["id"] for c in got["chats"]]


def test_the_person_archives_their_conversation_and_nothing_of_it_is_deleted(team):
    h, app = team, App(team)
    ref = page(h, "Handbook", "How we work.")
    cid, msgs = talk(h, ETHAN, ASSISTANT, "Write it up", {"calls": [{"name": "read", "args": {"ref": ref}}]},
                     {"text": "# Zebrafinch handbook\n\nPlan first, then build."})
    mid = [m for m in msgs if m["role"] == "agent"][-1]["id"]
    st, _, out = _post(app, "/records/WikiPage", ETHAN, h, {"title": "Zebrafinch handbook", "body": "Plan first.",
                                                            "keeper": ETHAN, "owned_by": a_space(h), "_answer": mid})
    assert st in (302, 303), out[:300]
    (made,) = [p for p in h.records.search("WikiPage", limit=None) if p["title"] == "Zebrafinch handbook"]
    mark = h.records.read("WikiPage", made["id"])["meta"]["kept"]
    assert _api(app, "POST", f"/api/chats/{cid}/messages/{mid}/keep-on", token(h, ETHAN), {"to": ref})[0] == 200
    before = [(e["seq"], e["action"]) for e in h.db.events.find({"subject": f"chat:{cid}"}, sort=[("seq", 1)])]
    kept = held(h, cid)
    assert kept == {"chats": 1, "chat_messages": 3, "config_drafts": 0}
    assert cid in listed(app, h, ETHAN)

    st, got = _api(app, "POST", f"/api/chats/{cid}/archive", token(h, ETHAN))
    assert st == 200 and got["chat"]["archived"]["by"] == ETHAN and got["chat"]["archived"]["at"]
    assert held(h, cid) == kept and h.db.chat_messages.get(mid)                # nothing is deleted
    assert [r["ref"] for r in h.db.chats.get(cid)["resources"]] == [ref]       # nor what the agent read
    assert cid not in listed(app, h, ETHAN) and listed(app, h, ETHAN, archived=True) == [cid]
    st, got = _api(app, "GET", f"/api/chats/{cid}?since=0", token(h, ETHAN))   # it still opens by its address
    assert st == 200 and got["chat"]["archived"] and len(got["messages"]) == 3
    st, got = _api(app, "POST", f"/api/chats/{cid}/messages", token(h, ETHAN), {"body": "more"})
    assert st == 422 and got["error"] == ARCHIVED == "This conversation is archived. Restore it to continue."
    assert held(h, cid) == kept
    assert _api(app, "POST", f"/api/chats/{cid}/archive", token(h, ETHAN))[0] == 200   # again: nothing new
    # what was kept stays as it was
    assert h.records.read("WikiPage", made["id"])["meta"]["kept"] == mark
    assert [c["kept"] for c in h.db.live_comments.find({"ref": ref})] == [True]
    # the track keeps the chat's events and says it was archived: ids and a count, never words
    after = [(e["seq"], e["action"]) for e in h.db.events.find({"subject": f"chat:{cid}"}, sort=[("seq", 1)])]
    assert after[:-1] == before and after[-1][1] == "chat.archived"
    (ev,) = h.db.events.find({"action": "chat.archived"})
    assert ev["actor"] == ETHAN and ev["data"] == {"chat": cid, "person": ETHAN, "messages": 3}

    st, got = _api(app, "POST", f"/api/chats/{cid}/restore", token(h, ETHAN))
    assert st == 200 and got["chat"]["archived"] is None
    assert cid in listed(app, h, ETHAN) and listed(app, h, ETHAN, archived=True) == []
    (ev,) = h.db.events.find({"action": "chat.restored"})
    assert ev["actor"] == ETHAN and ev["data"] == {"chat": cid, "person": ETHAN}
    for e in h.db.events.find({"subject": f"chat:{cid}"}):
        assert "zebrafinch" not in json.dumps(e, default=str).lower()
    scripted(h, {"text": "More."})
    chat_of(h).say(h.member(ETHAN), cid, "more")                              # restored, it takes messages again
    assert held(h, cid)["chat_messages"] == 5
    assert h.track.verify()["ok"]


def test_the_track_says_which_records_the_agent_read_in_a_conversation(team):
    h = team
    one, two = page(h, "Handbook", "How we work."), page(h, "Onboarding", "Your first week.")
    cid, _ = talk(h, ETHAN, ASSISTANT, "What do we have?",
                  {"calls": [{"name": "read", "args": {"ref": one}}]},
                  {"calls": [{"name": "search", "args": {"type": "WikiPage", "text": "Onboarding"}}]},
                  {"text": "Two pages."})
    chat_of(h).archive(h.member(ETHAN), cid)
    reads = list(h.db.events.find({"action": "chat.records_read", "data.chat": cid}, sort=[("seq", 1)]))
    assert [(e["actor"], e["subject"], e["data"]["tool"]) for e in reads] == [
        (ASSISTANT, f"chat:{cid}", "read"), (ASSISTANT, f"chat:{cid}", "search")]
    assert reads[0]["data"] == {"chat": cid, "person": ETHAN, "tool": "read", "refs": [one]}
    assert two in reads[1]["data"]["refs"]
    for e in reads:                                    # caused by the call, which was caused by the person's question
        call = h.db.events.find_one({"seq": e["cause"]})
        assert call["action"] == "mcp.called" and call["data"]["how"] == "chat"
        assert h.db.events.find_one({"seq": call["cause"]})["data"]["chat"] == cid
    assert {r for e in reads for r in e["data"]["refs"]} >= {one, two}
    assert h.track.verify()["ok"]


def test_the_changes_drafted_in_a_conversation_stay_when_it_is_archived(team):
    h = team
    cid, _ = talk(h, SOPHIE, "config-assistant", "please", {"calls": [{"name": "draft_change", "args": BUG}]},
                  {"text": "Drafted."})
    kept = held(h, cid)
    assert kept["config_drafts"] == 1
    assert chat_of(h).archive(h.member(SOPHIE), cid)["archived"]
    assert held(h, cid) == kept
    assert chat_of(h).restore(h.member(SOPHIE), cid)["archived"] is None
    assert h.track.verify()["ok"]


def test_no_one_but_its_person_archives_or_restores_a_conversation(team):
    h, app = team, App(team)
    cid, _ = talk(h, ETHAN, ASSISTANT, "hello", {"text": "Hello."})
    for what in ("archive", "restore"):
        st, got = _api(app, "POST", f"/api/chats/{cid}/{what}", token(h, CHLOE))   # another person: there is none
        assert st == 404 and got["error"] == "there is no such conversation"
        with pytest.raises(NotFound):
            getattr(chat_of(h), what)(h.member(SOPHIE), cid)                     # a policy owner too: no override
        with pytest.raises(NotFound):
            getattr(chat_of(h), what)(h.member(ASSISTANT), cid)                  # nor an agent, on the track
        assert _api(app, "POST", f"/api/chats/{cid}/{what}", token(h, ASSISTANT))[0] in (403, 404)
        assert _api(app, "POST", f"/api/chats/ch-ffffffffffff/{what}", token(h, ETHAN))[0] == 404
    assert h.db.events.exists({"action": "access.denied", "actor": ASSISTANT, "subject": f"chat:{cid}"})
    assert _api(app, "DELETE", f"/api/chats/{cid}", token(h, ETHAN))[0] in (404, 405, 501)   # no delete at all
    assert not h.db.chats.get(cid).get("archived")
    assert not h.db.events.exists({"action": {"$in": ["chat.archived", "chat.restored"]}})


def test_a_conversation_is_not_archived_while_its_agent_is_answering(team):
    h, app = team, App(team)
    scripted(h, {"text": "Done."})
    chat, ethan = chat_of(h), h.member(ETHAN)
    cid = chat.start(ethan, ASSISTANT)["id"]
    _, seq = chat.ask(ethan, cid, "Is it done?")                             # asked; the answer has not come yet
    with pytest.raises(Invalid) as e:
        chat.archive(ethan, cid)
    assert str(e.value) == WAIT
    st, got = _api(app, "POST", f"/api/chats/{cid}/archive", token(h, ETHAN))
    assert st >= 400 and got["error"] == WAIT
    assert not h.db.chats.get(cid).get("archived") and not h.db.events.exists({"action": "chat.archived"})
    chat.answer(ETHAN, cid, seq)                                              # once it has answered, it may be
    assert chat.archive(ethan, cid)["archived"]["by"] == ETHAN and held(h, cid)["chat_messages"] == 2
