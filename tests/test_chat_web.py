"""Talking to an agent in the browser: the button on a person's pages only, a turn posted and the answer waited for,
and a conversation nobody else reads."""

import json
import time
from datetime import datetime, timedelta, timezone

from nova.chat import chat_of
from nova.models import ModelGateway
from nova.web.server import App
from test_portal import Browser, _sign_in, person, portal_app
from test_rules import _ellen_and_her_result
from test_web import token

DOCK = "data-chat-dock"


def _get(app, path, tok=None):
    st, h, body = app.handle("GET", path, {"authorization": f"Bearer {tok}"} if tok else {}, b"")
    return st, body.decode()


def _api(app, method, path, tok, body=None):
    st, _, out = app.handle(method, path, {"authorization": f"Bearer {tok}", "content-type": "application/json"},
                            json.dumps(body).encode() if body is not None else b"")
    return st, json.loads(out)


def _scripted(hub, *script):
    steps = list(script)

    def chat(ctx):
        return steps.pop(0) if steps else {"text": "That is all."}
    chat_of(hub, ModelGateway(hub, standins={**hub.pack.standins, "chat": chat}))


def test_the_chat_button_is_on_a_person_s_pages_only(hub):
    app = App(hub)
    amara = token(hub, "dr-amara")
    assert DOCK in _get(app, "/", amara)[1]  # the work
    assert DOCK in _get(app, "/settings", amara)[1]  # the settings, in their own shell
    assert DOCK not in _get(app, "/login")[1]  # signed out
    st, page = _get(app, "/", token(hub, "scribe-agent"))  # an agent's session (it talks with nobody here)
    assert DOCK not in page
    rx = hub.records.search("MedicationRequest")[0]
    st, page = _get(app, f"/records/MedicationRequest/{rx['id']}/export?format=print", amara)
    assert st == 200 and "window.print()" in page and DOCK not in page
    person(hub)
    b = Browser(portal_app(hub))
    _sign_in(b)
    assert DOCK not in b.go("GET", "/me")[2]  # the portal: a patient talks with the practice, not its agents
    assert ".chat-fab" in app.handle("GET", "/static/app.css", {}, b"")[2].decode()


def test_a_chat_turn_is_posted_and_its_answer_waited_for(hub):
    _, oref = _ellen_and_her_result(hub)
    _scripted(hub, {"calls": [{"name": "read", "args": {"ref": oref}}]}, {"text": "Her result is in."})
    app = App(hub)
    amara = token(hub, "dr-amara")
    st, got = _api(app, "GET", "/api/chats", amara)
    assert st == 200 and "clinical-admin-agent" in {a["id"] for a in got["agents"]} and got["chats"] == []
    st, got = _api(app, "POST", "/api/chats", amara, {"agent": "clinical-admin-agent"})
    assert st == 200
    cid = got["chat"]["id"]
    st, got = _api(app, "POST", f"/api/chats/{cid}/messages", amara, {"body": "What came back for Ellen?"})
    assert st == 200 and got["message"]["n"] == 1 and got["message"]["role"] == "person"
    since, seen, deadline = 1, [], time.monotonic() + 30
    while True:  # as the panel does: each wait returns once there is something new
        st, got = _api(app, "GET", f"/api/chats/{cid}?since={since}&busy=1&wait=5", amara)
        assert st == 200
        seen += got["messages"]
        since = max([since] + [m["n"] for m in got["messages"]])
        if not got["chat"]["busy"] or time.monotonic() > deadline:
            break
    assert not got["chat"]["busy"]
    tool, answer = [m for m in seen if m["role"] == "tool"], seen[-1]
    assert answer["role"] == "agent" and answer["body"] == "Her result is in."
    used = got["chat"]["resources"]
    assert [(r["ref"], r["how"]) for r in used] == [(oref, "read")] and used[0]["href"].endswith(oref.split("/")[1])
    assert tool[0]["line"] == f"Read {used[0]['label']}" and tool[0]["links"][0]["ref"] == oref
    st, got = _api(app, "GET", "/api/chats", amara)
    assert got["chats"][0]["id"] == cid and got["chats"][0]["title"] == "What came back for Ellen?"


def test_a_tool_line_names_its_record_as_the_records_used_do(hub):
    """A tool line names the record its call took (read, search ``about``, update, move, start ``record``) by its key
    and title as the person may see them, as the fold of records the conversation used does, never by its id; a
    reference the model got wrong, which names no record, is shown as it wrote it."""
    pref, oref = _ellen_and_her_result(hub)
    wrong = "Observation/000000000000"
    _scripted(hub, {"calls": [{"name": "read", "args": {"ref": oref}},
                              {"name": "search", "args": {"type": "Observation", "about": pref}},
                              {"name": "update", "args": {"ref": oref, "data": {}}},
                              {"name": "move", "args": {"ref": oref, "to": "amended"}},
                              {"name": "start", "args": {"workflow": "no-such-workflow", "record": pref}},
                              {"name": "read", "args": {"ref": wrong}}]})
    app = App(hub)
    amara = token(hub, "dr-amara")
    cid = _api(app, "POST", "/api/chats", amara, {"agent": "clinical-admin-agent"})[1]["chat"]["id"]
    _api(app, "POST", f"/api/chats/{cid}/messages", amara, {"body": "Ellen's result?"})
    deadline = time.monotonic() + 30
    while True:
        st, got = _api(app, "GET", f"/api/chats/{cid}?since=0", amara)
        if not got["chat"]["busy"] or time.monotonic() > deadline:
            break
        time.sleep(0.05)
    lines = [m["line"] for m in got["messages"] if m["role"] == "tool"]
    me = hub.member("dr-amara")
    name = {r: app._chat_ref(me, r)["label"] for r in (pref, oref)}
    assert hub.key_of(oref) in name[oref] and hub.key_of(pref) in name[pref]
    assert name[oref] in {r["label"] for r in got["chat"]["resources"]}  # as the fold names it
    assert lines[0] == f"Read {name[oref]}"
    assert lines[1] == f"Searched lab results about {name[pref]}"
    assert lines[2].startswith(f"Tried to change {name[oref]}")
    assert lines[3].startswith(f"Tried to move {name[oref]} to amended")
    assert lines[4].startswith(f"Tried to start no-such-workflow on {name[pref]}")
    assert lines[5].startswith(f"Tried to read {wrong}")
    assert not any(r.split("/")[1] in line for line in lines[:5] for r in (pref, oref))


def test_another_person_s_chat_is_not_found_and_an_agent_has_none(hub):
    _scripted(hub)
    app = App(hub)
    amara = token(hub, "dr-amara")
    cid = _api(app, "POST", "/api/chats", amara, {"agent": "clinical-admin-agent"})[1]["chat"]["id"]
    rana = token(hub, "rana")
    assert _api(app, "GET", f"/api/chats/{cid}", rana)[0] == 404
    assert _api(app, "POST", f"/api/chats/{cid}/messages", rana, {"body": "hello"})[0] == 404
    assert cid not in {c["id"] for c in _api(app, "GET", "/api/chats", rana)[1]["chats"]}
    assert _api(app, "GET", "/api/chats", token(hub, "scribe-agent"))[0] == 403
    assert hub.db.chat_messages.find_one({"chat": cid}) is None  # nothing was said


def test_a_turn_being_answered_says_so_however_long_its_model_takes(hub, monkeypatch):
    """A model has no time limit, so a long turn is not a dead one: while a turn is answered, its chat's busy mark
    is renewed, and only a turn whose machine stopped renewing it is taken to have died."""
    from nova import chat as chatmod
    monkeypatch.setattr(chatmod, "BEAT_SECONDS", 0.05)
    beats = []

    def slow(ctx):  # as if the model had been at it a long while: the mark is renewed as it goes on
        hub.db.chats.update({"_id": cid}, {"$set": {"busy.at": "2000-01-01T00:00:00Z"}})
        time.sleep(0.4)
        beats.append(hub.db.chats.get(cid)["busy"]["at"])
        return {"text": "Done, slowly."}
    chat_of(hub, ModelGateway(hub, standins={**hub.pack.standins, "chat": slow}))
    ch = chat_of(hub)
    rana = hub.member("rana")
    cid = ch.start(rana, "scheduling-agent")["id"]
    assert ch.say(rana, cid, "Take your time.")["body"] == "Done, slowly."
    assert beats[0] > "2000-01-01T00:00:00Z" and hub.db.chats.get(cid)["busy"] is None


def test_a_turn_left_busy_on_another_machine_is_cut_off_only_once_it_stops_saying_so(hub):
    from nova import chat as chatmod
    from nova.db import utcnow
    ch = chat_of(hub)
    rana = hub.member("rana")
    cid = ch.start(rana, "scheduling-agent")["id"]
    hub.db.chats.set(cid, {"busy": {"at": utcnow(), "host": "another-machine", "pid": 1}})
    assert ch.get(rana, cid)["busy"]  # it said so just now: still being answered there
    old = (datetime.now(timezone.utc) - timedelta(seconds=chatmod.STALE_SECONDS + 5)).isoformat()
    hub.db.chats.set(cid, {"busy": {"at": old, "host": "another-machine", "pid": 1}})
    ch.get(rana, cid)
    assert hub.db.chats.get(cid)["busy"] is None
    assert ch.messages(rana, cid)[-1]["body"].startswith("My answer was cut off")


def test_a_tool_line_says_what_worked_and_only_a_failed_call_is_tried(hub):
    """A call that worked reads as what it did (``Searched the web for “…”``, ``Read <host>``); "Tried" is only for
    a call that failed or was refused, and says why."""
    app = App(hub)
    me = hub.member("dr-amara")
    line = lambda tool, args, **kw: app._chat_line(me, {"tool": tool, "args": args, **kw})
    assert line("web_search", {"query": "Nova accounting"}) == "Searched the web for “Nova accounting”"
    assert line("web_fetch", {"url": "https://www.example.org/a/b?x=1"}) == "Read www.example.org"
    assert line("mcp_x_lookup", {}) == "Used mcp_x_lookup"
    assert line("web_search", {"query": "q"}, error=True, body="internet access is off on this server (X is not "
                "set). Ask an owner.") == "Tried to search the web for “q”: internet access is off on this server (X is not set)"
    assert line("web_fetch", {"url": "https://a.example/"}, error=True, body="the host did not answer") \
        == "Tried to read a.example: the host did not answer"
    assert line("nothing_like_it", {}, error=True, body="there is no such tool") == \
        "Tried to use nothing_like_it: there is no such tool"
    assert not any("Tried" in line(t, {}) for t in ("find", "describe", "sources_read"))
