"""Attaching records and wiki pages to a message in a chat (``nova/chat_attach.py``): the message keeps their refs and
never their words; each time the agent answers they are read as the agent, the way its ``read`` tool reads them (both
members must reach the record, an agent's kept words written after it read outside ones stay framed as untrusted), and
given to the model with that message; a ref refused or missing is a plain note to the agent and is said to the person;
they count in what is fitted (an earlier turn's become stand-ins, this turn's are cut only when they alone overflow); a
web agent is given them under the same rule and gains no tool; and the track has ids and counts, never words."""

import json

import pytest

from conftest import M
from nova import chat_attach
from nova.chat import STAND_IN, Offer, chat_of
from nova.hub import Denied, Invalid
from test_chat_context import AGENT, GOAL, _started, _talk, _window
from test_internet_isolation import RESEARCHER, fakes, internet_on, scripted, team  # noqa: F401  (fixtures)
from test_kept_outside import ASSISTANT, ETHAN, FRAME, END, HOSTILE, web_page
from test_project_management import _project
from test_rules import _calls, _chat, _ellen_and_her_result


def _obs(hub, oref):
    return hub.records.read(*oref.split("/", 1))


def _texts(rec) -> list[str]:
    """The words of a record worth looking for elsewhere (its own words, not its type, its id or its references)."""
    out = []

    def walk(v):
        if isinstance(v, str) and len(v) >= 6:
            out.append(v)
        elif isinstance(v, dict):
            [walk(x) for k, x in v.items() if k not in ("meta", "resourceType", "id", "reference", "system")]
        elif isinstance(v, list):
            [walk(x) for x in v]
    walk(rec)
    assert len(out) >= 3
    return out


def _person_message(given, n=-1):
    return [m for m in given[n]["messages"] if m["role"] == "person"][-1]


# ------------------------------------------------------------------------------------------------ attach and read
def test_an_attached_record_is_kept_as_a_ref_and_read_by_the_agent_as_its_read_tool_reads_it(hub):
    ref, oref = _ellen_and_her_result(hub)
    amara = M(hub, "dr-amara")
    ch, given = _chat(hub, {"text": "It is final."}, _calls(("read", {"ref": oref})), {"text": "Same."})
    cid = ch.start(amara, AGENT)["id"]
    ch.say(amara, cid, "Is the result final?", attach=[oref])
    msg = ch.messages(amara, cid)[0]
    # what the message keeps: the ref, nothing of the record
    assert msg["parts"] == [{"kind": "attached", "ref": oref}] and msg["body"] == "Is the result final?"
    stored = json.dumps(list(hub.db.chat_messages.find({"chat": cid})), default=str)
    assert not any(t in stored for t in _texts(_obs(hub, oref)))
    # what the model was given with that turn: the record, framed as the person's attachment
    seen = _person_message(given)["body"]
    assert seen.startswith("Is the result final?\n\n[Attached by Dr. Amara") or "[Attached by" in seen
    assert f": {oref}]" in seen and f"[End of attached {oref}]" in seen
    # the same record the read tool gives, word for word
    # the read is on record as a tool's read is: the track, and the chat's resources
    reads = {"action": "chat.records_read", "data.tool": "attach", "data.chat": cid}
    (rec,) = list(hub.db.events.find(reads))
    assert rec["data"] == {"chat": cid, "person": "dr-amara", "tool": "attach", "refs": [oref]}
    assert (rec["cause"] and hub.db.events.find_one({"seq": rec["cause"]})["action"]) == "mcp.called"
    ch.say(amara, cid, "Read it too")
    (tool,) = [m for m in ch.messages(amara, cid) if m["role"] == "tool"]
    assert tool["body"] in seen
    assert hub.db.events.count(reads) == 2
    # (the next answer gives the record again, as it is now, and says it did)
    assert {(r["ref"], r["how"]) for r in ch.get(amara, cid)["resources"]} >= {(oref, "attached"), (oref, "read")}


def test_the_message_names_each_ref_once_and_the_answer_is_not_different_for_a_key_typed_twice(hub):
    _, oref = _ellen_and_her_result(hub)
    amara = M(hub, "dr-amara")
    ch, given = _chat(hub)
    cid = ch.start(amara, AGENT)["id"]
    ch.say(amara, cid, "Look", attach=[oref, oref, f" {oref} "])
    assert [p["ref"] for p in ch.messages(amara, cid)[0]["parts"]] == [oref]
    assert _person_message(given)["body"].count("[Attached by") == 1


def test_a_message_with_no_attachments_is_given_to_the_model_as_it_was_written(hub):
    ch, given, amara, cid = _started(hub)
    ch.say(amara, cid, "Hello")
    assert given[0]["messages"] == [{"id": given[0]["messages"][0]["id"], "role": "person", "body": "Hello"}]


def test_what_may_be_attached_is_checked_before_the_message_is_stored(hub):
    _, oref = _ellen_and_her_result(hub)
    ch, _, amara, cid = _started(hub)
    for bad in ("not a ref", "../x", 7):
        with pytest.raises(Invalid):
            ch.ask(amara, cid, "x", attach=[bad])
    with pytest.raises(Invalid):
        ch.ask(amara, cid, "x", attach="Observation/x")
    with pytest.raises(Invalid, match="at most 8"):
        ch.ask(amara, cid, "x", attach=[f"Observation/x{i}" for i in range(9)])
    assert ch.get(amara, cid)["n"] == 0 and not ch.get(amara, cid)["busy"]  # none of them was stored, nor left busy


# ------------------------------------------------------------------------------------------------ both may read
def test_a_record_the_agent_may_not_read_is_not_given_and_the_person_is_told_it_was_not_added(hub):
    """Dr. Amara may read the lab result; the intake agent may not: it is refused, said so in the message and noted to
    the agent, and nothing of the record reaches the model."""
    _, oref = _ellen_and_her_result(hub)
    amara = M(hub, "dr-amara")
    assert hub.may_read(amara, "Observation") and not hub.may_read(M(hub, "intake-agent"), "Observation")
    ch, given = _chat(hub)
    cid = ch.start(amara, "intake-agent")["id"]
    ch.say(amara, cid, "What does it say?", attach=[oref])
    (part,) = ch.messages(amara, cid)[0]["parts"]
    assert part["ref"] == oref and part["why"] == f"{oref} is not one you and {amara['name']} may both read"
    body = _person_message(given)["body"]
    assert f"[Not attached: {oref} is not one you and {amara['name']} may both read]" in body
    assert not any(t in json.dumps(given, default=str) for t in _texts(_obs(hub, oref)))
    denied = hub.db.events.find_one({"action": "access.denied", "subject": oref, "actor": "intake-agent"})
    assert denied and denied["data"]["what"] == "chat"
    assert not hub.db.events.find_one({"action": "chat.records_read", "data.tool": "attach", "data.chat": cid})


def test_a_record_the_person_may_not_read_is_not_given_though_the_agent_may(hub):
    """The desk may not read lab results; the clinical agent may. In their chat it is not given, and the picker's rule
    (``attachable``) says so before the message is sent."""
    _, oref = _ellen_and_her_result(hub)
    jo, agent = M(hub, "jo"), M(hub, AGENT)
    assert hub.may_read(agent, "Observation") and not hub.may_read(jo, "Observation")
    ch, given = _chat(hub)
    cid = ch.start(jo, AGENT)["id"]
    assert ch.attachable(jo, agent, Offer(hub, jo, agent), oref).endswith("may both read")
    ch.say(jo, cid, "What does it say?", attach=[oref])
    assert "why" in ch.messages(jo, cid)[0]["parts"][0]
    assert "[Not attached:" in _person_message(given)["body"]
    assert not any(t in json.dumps(given, default=str) for t in _texts(_obs(hub, oref)))


def test_a_ref_that_is_not_there_is_a_plain_note(hub):
    ch, given, amara, cid = _started(hub)
    ch.say(amara, cid, "Look", attach=["Observation/nope"])
    assert ch.messages(amara, cid)[0]["parts"] == [{"kind": "attached", "ref": "Observation/nope",
                                                    "why": "there is no Observation/nope"}]
    assert "[Not attached: there is no Observation/nope]" in _person_message(given)["body"]


def test_rights_taken_away_after_the_message_are_checked_again_when_it_is_answered(hub):
    """The words are read at answer time, not copied in: a later answer in the same chat does not give what the person
    may no longer read."""
    _, oref = _ellen_and_her_result(hub)
    amara = M(hub, "dr-amara")
    ch, given = _chat(hub)
    cid = ch.start(amara, AGENT)["id"]
    ch.say(amara, cid, "First", attach=[oref])
    assert "[End of attached" in _person_message(given, 0)["body"]
    hub.may_read = lambda m, t, _orig=hub.may_read: False if (m["id"] == "dr-amara" and t == "Observation") else _orig(m, t)
    ch.say(amara, cid, "Second")
    first = given[1]["messages"][0]["body"]
    assert f"[Not attached: {oref} is not one you and {amara['name']} may both read]" in first
    assert not any(t in first for t in _texts(_obs(hub, oref)))


def test_an_agent_that_answers_from_its_documents_is_given_no_record(hub, monkeypatch):
    _, oref = _ellen_and_her_result(hub)
    amara, agent = M(hub, "dr-amara"), M(hub, AGENT)
    ch, given = _chat(hub)
    cid = ch.start(amara, AGENT)["id"]
    _, seq = ch.ask(amara, cid, "Look", attach=[oref])  # when it was an agent that reads records
    assert "why" not in ch.messages(amara, cid)[0]["parts"][0]
    monkeypatch.setattr(hub, "is_document_agent", lambda a: a["id"] == AGENT)  # and now it answers from documents
    monkeypatch.setattr(hub, "may_talk", lambda p, a: True)
    assert "answers from its documents only" in ch.attachable(amara, agent, Offer(hub, amara, agent), oref)
    ch.answer(amara["id"], cid, seq)
    assert "[Not attached: Clinical admin agent answers from its documents only" in _person_message(given)["body"]
    assert not any(t in json.dumps(given, default=str) for t in _texts(_obs(hub, oref)))


# ------------------------------------------------------------------------------------------------ a private project
def _lake_bug(team):
    lake, _ = _project(team, "LAKE")
    return next(f"Bug/{r['id']}" for r in team.records.search("Bug", limit=None) if r["owned_by"]["reference"] == lake)


def test_a_private_projects_record_is_given_only_when_both_are_on_it(team):
    """Ethan and the assistant are on the private engagement; Noah and the other agent are not. A record of it is
    attached by none of them but the pair that both reach it, and a title is never shown to the others."""
    h = team
    bug = _lake_bug(h)
    title = h.records.read(*bug.split("/", 1))["title"]
    ethan, noah = h.member(ETHAN), h.member("noah")
    cases = [(ethan, "project-management-assistant", True), (noah, "project-management-assistant", False),
             (ethan, "projects-agent", False), (noah, "projects-agent", False)]
    for person, agent, given_ in cases:
        seen = scripted(h)
        ch = chat_of(h)
        cid = ch.start(person, agent)["id"]
        ch.say(person, cid, "What is this?", attach=[bug])
        (part,) = ch.messages(person, cid)[0]["parts"]
        body = _person_message(seen)["body"]
        assert ("why" not in part) is given_, (person["id"], agent)
        assert (f"[End of attached {bug}]" in body) is given_ and (title in body) is given_
        if not given_:
            assert title not in json.dumps(seen, default=str) and title not in json.dumps(part, default=str)
    # and the picker: the same rule, for the person's own chat with the agent
    from nova.web.server import App
    from test_web import token
    app = App(h)
    for who, agent, listed in [(ethan, "project-management-assistant", True), (noah, "project-management-assistant", False),
                               (ethan, "projects-agent", False)]:
        cid = chat_of(h).start(who, agent)["id"]
        st, _, out = app.handle("GET", f"/api/links/suggest?type=&q={title.split()[0]}&chat={cid}",
                                {"authorization": f"Bearer {token(h, who['id'])}"}, b"")
        assert st == 200
        rows = json.loads(out)["records"]
        assert (bug in [r["ref"] for r in rows]) is listed, (who["id"], agent)
        assert not listed or all(set(r) >= {"ref", "key", "href", "words", "about"} for r in rows)
        if not listed:
            assert title not in out.decode()


# ------------------------------------------------------------------------------------------------ outside words
def test_a_page_kept_from_outside_words_keeps_its_frame_when_attached(team, fakes, internet_on):
    h = team
    ref = web_page(h)
    assert (h.records.read(*ref.split("/", 1))["meta"].get("kept") or {}).get("outside") is True
    seen = scripted(h)
    ch = chat_of(h)
    ethan = h.member(ETHAN)
    cid = ch.start(ethan, ASSISTANT)["id"]
    ch.say(ethan, cid, "Summarise that page", attach=[ref])
    body = _person_message(seen)["body"]
    assert FRAME in body and END in body and body.index(FRAME) < body.index(HOSTILE) < body.index(END)
    # as the read tool gives it
    scripted(h, {"calls": [{"name": "read", "args": {"ref": ref}}]}, {"text": "Read."})
    cid2 = chat_of(h).start(ethan, ASSISTANT)["id"]
    chat_of(h).say(ethan, cid2, "Read it")
    (tool,) = [m for m in chat_of(h).messages(ethan, cid2) if m["role"] == "tool"]
    assert tool["body"] in body
    # a person reads their own page as it is: the message and the page itself hold no frame
    assert FRAME not in json.dumps(list(h.db.chat_messages.find({"chat": cid})), default=str)
    assert FRAME not in h.records.read(*ref.split("/", 1))["body"]


# ------------------------------------------------------------------------------------------------ a web agent
def test_a_web_agent_is_given_attachments_by_the_same_rule_and_gains_no_tool(team, fakes, internet_on):
    h = team
    bug = _lake_bug(h)
    open_ref = f"Project/{next(r['id'] for r in h.records.search('Project', limit=None) if r['code'] != 'LAKE')}"
    ethan = h.member(ETHAN)
    assert h.is_web_agent(h.member(RESEARCHER))
    # the demo puts the researcher on the private engagement, as the assistant is: here it is taken off it
    lake, rec = _project(h, "LAKE")
    h.update_record(h.member(rec["lead"]), lake, {"members": [m for m in rec["members"] if m != RESEARCHER]})
    seen = scripted(h)
    ch = chat_of(h)
    cid = ch.start(ethan, RESEARCHER)["id"]
    ch.say(ethan, cid, "Look at these", attach=[open_ref, bug])
    assert [p["ref"] for p in ch.messages(ethan, cid)[0]["parts"]] == [open_ref, bug]
    body = _person_message(seen)["body"]
    # the researcher is not on the private project: that one is refused, the open one is read
    assert f"[End of attached {open_ref}]" in body and f"[Not attached: {bug} is not one you and" in body
    # no agent gains a tool: what the model was offered is what the chat offered before (reads, the web; no write)
    names = {t["name"] for t in ch.tools(Offer(h, ethan, h.member(RESEARCHER)))}
    assert names <= {"find", "search", "read", "describe", "web_search", "web_fetch"} and "attach" not in names
    assert names >= {"find", "search", "read", "describe"} and not names & {"create", "update", "move", "start"}
    # and the person may talk to it from the picker's rule too
    offer = Offer(h, ethan, h.member(RESEARCHER))
    assert ch.attachable(ethan, h.member(RESEARCHER), offer, open_ref) is None
    assert ch.attachable(ethan, h.member(RESEARCHER), offer, bug)


# ------------------------------------------------------------------------------------------------ fitting
def test_an_earlier_turns_attachment_is_a_stand_in_when_trimming_and_this_turns_stays_whole(hub, monkeypatch):
    ref, oref = _ellen_and_her_result(hub)
    amara = M(hub, "dr-amara")
    ch, given = _chat(hub)
    cid = ch.start(amara, AGENT)["id"]
    ch.say(amara, cid, "First", attach=[oref])
    ch.say(amara, cid, "Second", attach=[oref])
    whole = given[-1]["messages"]
    assert [m["body"].count("[End of attached") for m in whole if m["role"] == "person"] == [1, 1]
    key = _obs(hub, oref)["meta"]["key"]
    # a window with no room for the two: the first turn's goes to a stand-in and the second's stays whole
    _, info = ch._fit(cid, None, 0, _bound(ch, hub, amara, cid))
    assert info["trimmed"] == []
    size = sum(len(m["body"]) + 40 for m in whole)
    _window(ch, monkeypatch, size - 50)
    got, info = ch._fit(cid, None, 0, _bound(ch, hub, amara, cid))
    people = [m for m in got if m["role"] == "person"]
    assert info["trimmed"] == ["attached"]
    assert f"(earlier: attached {key} ({oref}) — call read again if you need it)" in people[0]["body"]
    assert "[End of attached" not in people[0]["body"] and "[End of attached" in people[1]["body"]
    assert STAND_IN in people[0]["body"] and people[0]["body"].startswith("First")


def _bound(ch, hub, person, cid):
    """What an answer binds before it fits the conversation: who, the offer and the room for one result."""
    agent = hub.member(ch.db.chats.get(cid)["agent"])
    a = chat_attach.Attachments(ch, cid, 0)
    a.bind(person, agent, Offer(hub, person, agent), 4000)
    return a


def test_an_attachment_that_alone_overflows_the_window_is_cut_and_says_so(hub, monkeypatch):
    _, oref = _ellen_and_her_result(hub)
    amara = M(hub, "dr-amara")
    ch, given = _chat(hub)
    cid = ch.start(amara, AGENT)["id"]
    ch.say(amara, cid, GOAL, attach=[oref])
    full = _person_message(given)["body"]
    _window(ch, monkeypatch, len(full) - 300)  # the record alone no longer fits, whatever else goes
    ch.say(amara, cid, "Again", attach=[oref])
    cut = [m for m in given[-1]["messages"] if m["role"] == "person"][-1]["body"]
    assert chat_attach.CUT.strip() in cut and "[End of attached" in cut and len(cut) < len(full)
    assert "cut" in ch.get(amara, cid)["context"]["trimmed"]


def test_cutting_takes_the_longest_first_and_leaves_each_something():
    items = [{"ref": "A/1", "text": "a" * 3000}, {"ref": "B/1", "text": "b" * 900}, {"ref": "C/1", "text": "c" * 100}]
    assert chat_attach.cut(items, 1200)
    assert len(items[2]["text"]) == 100 and len(items[1]["text"]) == 900 and len(items[0]["text"]) < 3000
    assert 3000 + 900 + 100 - sum(len(i["text"]) for i in items) >= 1200 - 70 and items[0]["text"].endswith(chat_attach.CUT)
    huge = [{"ref": "A/1", "text": "a" * 5000}, {"ref": "B/1", "text": "b" * 5000}]
    assert chat_attach.cut(huge, 10**6)
    assert all(chat_attach.MIN_KEPT - 5 <= len(i["text"]) <= chat_attach.MIN_KEPT for i in huge)  # something is left
    assert not chat_attach.cut([{"ref": "A/1", "text": "short"}], 50)


def test_attachments_count_in_the_meter(hub):
    _, oref = _ellen_and_her_result(hub)
    amara = M(hub, "dr-amara")
    ch, given = _chat(hub)
    cid = ch.start(amara, AGENT)["id"]
    ch.say(amara, cid, "Look")
    plain = ch.get(amara, cid)["context"]["used"]
    ch.say(amara, cid, "Look at this", attach=[oref])
    withit = ch.get(amara, cid)["context"]["used"]
    assert withit > plain + len(_person_message(given)["body"]) // 4


# ------------------------------------------------------------------------------------------------ the track
def test_the_track_has_ids_and_counts_never_the_words(hub):
    _, oref = _ellen_and_her_result(hub)
    amara = M(hub, "dr-amara")
    ch, given = _chat(hub, _calls(("read", {"ref": oref})), {"text": "Done."})
    cid = ch.start(amara, AGENT)["id"]
    ch.say(amara, cid, "Please read the lab result carefully", attach=[oref, "Observation/nope"])
    asked = hub.db.events.find_one({"action": "chat.asked", "data.chat": cid})
    assert asked["data"] == {"chat": cid, "agent": AGENT, "message": asked["data"]["message"], "attached": 1,
                             "not_added": 1}
    mine = [e for e in hub.db.events.find({}, limit=100000) if json.dumps(e, default=str).find(cid) >= 0]
    assert any(e["action"] == "chat.records_read" and e["data"]["tool"] == "attach" for e in mine)
    blob = json.dumps(mine, default=str)
    assert "Please read the lab result" not in blob
    assert not any(t in blob for t in _texts(_obs(hub, oref)))


# ------------------------------------------------------------------------------------------------ the page's routes
def test_the_page_attaches_by_the_message_route_and_draws_each_part_as_a_chip(hub):
    from nova.web.server import App
    from test_web import token
    _, oref = _ellen_and_her_result(hub)
    ch, _, amara, cid = _started(hub)
    app = App(hub)
    tok = token(hub, "dr-amara")
    st, _, out = app.handle("POST", f"/api/chats/{cid}/messages", {"authorization": f"Bearer {tok}",
                                                                    "content-type": "application/json"},
                            json.dumps({"body": "Look at it", "attach": [oref, "Observation/nope"]}).encode())
    assert st == 200
    parts = json.loads(out)["message"]["parts"]
    assert parts[0]["ref"] == oref and parts[0]["href"].endswith(oref.split("/")[1]) and parts[0]["label"]
    assert "why" not in parts[0] and parts[1]["why"] == "there is no Observation/nope"
    st, _, out = app.handle("GET", f"/api/chats/{cid}", {"authorization": f"Bearer {tok}"}, b"")
    assert json.loads(out)["chat"]["can_attach"] is True
    st, _, out = app.handle("POST", f"/api/chats/{cid}/messages", {"authorization": f"Bearer {tok}",
                                                                    "content-type": "application/json"},
                            json.dumps({"body": "x", "attach": ["nonsense"]}).encode())
    assert st in (400, 422) and b"not a record" in out
    # a chat that is not theirs is not there, for the picker too
    st, _, out = app.handle("GET", f"/api/links/suggest?type=&q=lab&chat={cid}", {"authorization": f"Bearer {token(hub, 'jo')}"}, b"")
    assert st == 404
