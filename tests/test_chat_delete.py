"""Deleting a conversation: the person who started it deletes it, for good.

What it holds to: the chat, every message and every change drafted in it leave the database; what was kept from it
elsewhere stays as it is (a page made from an answer keeps its ``meta.kept`` mark, a comment kept on a record stays);
the track keeps the chat's events and gains ``chat.deleted`` with ids and a count, never words, and still verifies;
anyone else's conversation is "no such conversation" (another person's, and an agent's reach for any); a conversation
whose agent is answering is refused, in words that say what to do."""

import json

import pytest

from conftest import snapshot_hub
from nova import web_access
from nova.chat import chat_of
from nova.hub import Invalid, NotFound
from nova.web.server import App
from test_chat_web import _api
from test_internet_isolation import scripted
from test_source_agents import _post, page
from test_web import token

ETHAN, CHLOE, SOPHIE = "ethan", "chloe", "sophie"
ASSISTANT = "projects-assistant"
BUG = {"what": "type", "target": "Bug", "summary": "a field",
       "ops": [{"op": "add_field", "name": "seen_in", "label": "Seen in", "type": "text"}]}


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


def test_the_person_deletes_their_conversation_and_what_was_kept_from_it_stays(team):
    h, app = team, App(team)
    ref = page(h, "Handbook", "How we work.")
    cid, msgs = talk(h, ETHAN, ASSISTANT, "Write it up", {"calls": [{"name": "read", "args": {"ref": ref}}]},
                     {"text": "# Zebrafinch handbook\n\nPlan first, then build."})
    mid = [m for m in msgs if m["role"] == "agent"][-1]["id"]
    # kept as a page of its own, and as a comment on a record
    st, _, out = _post(app, "/records/WikiPage", ETHAN, h, {"title": "Zebrafinch handbook", "body": "Plan first.",
                                                            "owner": ETHAN, "_answer": mid})
    assert st in (302, 303), out[:300]
    (made,) = [p for p in h.records.search("WikiPage", limit=None) if p["title"] == "Zebrafinch handbook"]
    kept_ref = f"WikiPage/{made['id']}"
    mark = h.records.read("WikiPage", made["id"])["meta"]["kept"]
    assert _api(app, "POST", f"/api/chats/{cid}/messages/{mid}/keep-on", token(h, ETHAN), {"to": ref})[0] == 200
    before = [(e["seq"], e["action"]) for e in h.db.events.find({"subject": f"chat:{cid}"}, sort=[("seq", 1)])]
    assert held(h, cid)["chat_messages"] == len(msgs) == 3

    st, got = _api(app, "DELETE", f"/api/chats/{cid}", token(h, ETHAN))
    assert st == 200 and got == {"deleted": cid, "messages": 3}
    assert held(h, cid) == {"chats": 0, "chat_messages": 0, "config_drafts": 0}
    assert not h.db.chat_messages.get(mid)
    assert _api(app, "GET", f"/api/chats/{cid}?since=0", token(h, ETHAN))[0] == 404
    assert cid not in [c["id"] for c in chat_of(h).list(h.member(ETHAN))]
    # what was kept stays as it was
    assert h.records.read("WikiPage", made["id"])["meta"]["kept"] == mark and mark["by"] == ASSISTANT
    assert [c["kept"] for c in h.db.live_comments.find({"ref": ref})] == [True]
    assert h.records.read(*kept_ref.split("/"))["title"] == "Zebrafinch handbook"
    # the track keeps the chat's events, and says it was deleted: ids and a count, never words
    after = [(e["seq"], e["action"]) for e in h.db.events.find({"subject": f"chat:{cid}"}, sort=[("seq", 1)])]
    assert after[:-1] == before and after[-1][1] == "chat.deleted"
    ev = h.db.events.find_one({"action": "chat.deleted"})
    assert ev["actor"] == ETHAN and ev["data"] == {"chat": cid, "person": ETHAN, "messages": 3}
    for e in h.db.events.find({"subject": f"chat:{cid}"}):
        assert "zebrafinch" not in json.dumps(e, default=str).lower()
    assert h.track.verify()["ok"]


def test_the_changes_drafted_in_a_conversation_go_with_it(team):
    h = team
    cid, _ = talk(h, SOPHIE, "config-assistant", "please", {"calls": [{"name": "draft_change", "args": BUG}]},
                  {"text": "Drafted."})
    assert held(h, cid)["config_drafts"] == 1
    n = chat_of(h).delete(h.member(SOPHIE), cid)
    assert n == 3 and held(h, cid) == {"chats": 0, "chat_messages": 0, "config_drafts": 0}
    assert h.track.verify()["ok"]


def test_no_one_but_its_person_deletes_a_conversation(team):
    h, app = team, App(team)
    cid, msgs = talk(h, ETHAN, ASSISTANT, "hello", {"text": "Hello."})
    st, got = _api(app, "DELETE", f"/api/chats/{cid}", token(h, CHLOE))      # another person: there is none
    assert st == 404 and got["error"] == "there is no such conversation"
    with pytest.raises(NotFound):
        chat_of(h).delete(h.member(SOPHIE), cid)                             # a policy owner too: no override
    with pytest.raises(NotFound):
        chat_of(h).delete(h.member(ASSISTANT), cid)                          # nor an agent, on the track as refused
    assert h.db.events.exists({"action": "access.denied", "actor": ASSISTANT, "subject": f"chat:{cid}"})
    assert _api(app, "DELETE", f"/api/chats/{cid}", token(h, ASSISTANT))[0] in (403, 404)
    st, _ = _api(app, "DELETE", "/api/chats/ch-ffffffffffff", token(h, ETHAN))   # none at all reads the same
    assert st == 404
    assert held(h, cid) == {"chats": 1, "chat_messages": len(msgs), "config_drafts": 0}
    assert not h.db.events.exists({"action": "chat.deleted"})


def test_a_conversation_is_not_deleted_while_its_agent_is_answering(team):
    h, app = team, App(team)
    scripted(h, {"text": "Done."})
    chat, ethan = chat_of(h), h.member(ETHAN)
    cid = chat.start(ethan, ASSISTANT)["id"]
    _, seq = chat.ask(ethan, cid, "Is it done?")                             # asked; the answer has not come yet
    with pytest.raises(Invalid) as e:
        chat.delete(ethan, cid)
    assert str(e.value) == "Wait for the answer to finish, then delete the conversation."
    st, got = _api(app, "DELETE", f"/api/chats/{cid}", token(h, ETHAN))
    assert st >= 400 and got["error"] == "Wait for the answer to finish, then delete the conversation."
    assert held(h, cid)["chats"] == 1 and not h.db.events.exists({"action": "chat.deleted"})
    chat.answer(ETHAN, cid, seq)                                              # once it has answered, it may go
    assert chat.delete(ethan, cid) == 2 and held(h, cid)["chats"] == 0
