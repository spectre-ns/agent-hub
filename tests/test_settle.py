"""An agent that settles its own open questions before it answers (core contract 1.13, ``nova/settle.py``): its profile says
``settle``, it writes a research list in the chat (a markdown task list), and a turn does not end on an answer while a
question on that list is open: the model is asked to carry on, at most ``settle.ROUNDS`` times and only while it may still
call tools. Each message that holds a list carries a ``research`` part. An agent that does not opt in is not read for a list.
A stand-in model answers from a script; nothing here reaches a model server."""

import pytest

from conftest import M
from nova import chat as chatmod
from nova import settle
from test_rules import _calls, _chat, _ellen_and_her_result

AGENT = "clinical-admin-agent"
OPEN = "Looking into it.\n- [ ] What does the spec say?\n- [ ] Does the code agree?"
HALF = "Found the spec.\n- [x] What does the spec say?\n- [ ] Does the code agree?"
DONE = "- [x] What does the spec say?\n- [x] Does the code agree?\n\nThe spec and the code agree."
NUDGED = "(Your research list still has questions open:"


def _settling(hub, on=True):
    prof = {**hub.member(AGENT)["profile"]}
    prof.pop("settle", None)
    if on:
        prof["settle"] = True
    hub.db.members.set(AGENT, {"profile": prof})


def _turn(hub, *script, on=True):
    _settling(hub, on)
    _, oref = _ellen_and_her_result(hub)
    ch, given = _chat(hub, *[s(oref) if callable(s) else s for s in script])
    amara = M(hub, "dr-amara")
    return ch, given, amara, ch.start(amara, AGENT)["id"]


def _read(oref):
    return _calls(("read", {"ref": oref}))


def _with_text(text):
    return lambda oref: {"text": text, **_read(oref)}


# ----------------------------------------------------------------------------------------------------------- the list
def test_a_research_list_is_the_task_lines_of_what_the_agent_wrote_and_nothing_else():
    got = settle.items("Plan.\n- [ ] one\n  * [x] two\n3. [-] three: no source\n- [] not a task\n- plain bullet\n"
                       "- [X] four\n-[ ] glued\n")
    assert got == [{"text": "one", "state": "open"}, {"text": "two", "state": "settled"},
                   {"text": "three: no source", "state": "dropped"}, {"text": "four", "state": "settled"}]
    assert settle.items("") == [] and settle.items(None) == [] and settle.items("Just words.") == []
    assert settle.unsettled(got) == ["one"] and settle.unsettled(None) == []
    assert settle.part(got) == {"kind": "research", "items": got} and settle.part([]) is None
    long = settle.items("\n".join(f"- [ ] q{i}" for i in range(settle.MAX_ITEMS + 10)))
    assert len(long) == settle.MAX_ITEMS
    assert len(settle.items("- [ ] " + "w" * 1000)[0]["text"]) == settle.MAX_TEXT


# ------------------------------------------------------------------------------------------------------- settling
def test_an_answer_with_a_question_still_open_gets_another_round_and_the_list_is_what_it_wrote(hub):
    ch, given, amara, cid = _turn(hub, _with_text(OPEN), {"text": "It is probably fine.\n" + HALF},
                                  _with_text(HALF), {"text": DONE})
    answer = ch.say(amara, cid, "Does the spec match the code?")
    assert answer["body"] == DONE and len(given) == 4
    # the first answer was one with a question open: the model is told which, after what it has, as nobody's message
    asked = given[2]["messages"][-1]
    assert asked["role"] == "person" and asked["body"].startswith(NUDGED) and "- [ ] Does the code agree?" in asked["body"]
    assert "What does the spec say?" not in asked["body"]  # only what is still open
    assert not any(NUDGED in m["body"] for m in ch.messages(amara, cid))   # and it is not kept as a message
    assert not any(NUDGED in m["body"] for g in given[3:] for m in g["messages"])  # nor repeated after
    assert given[0]["system"].count(settle.RULE) == 1                        # the rule is said to it once
    # each message of its own that holds a list carries it as a part, as the list stood then
    lists = [(m["body"][:12], [i["state"] for i in p["items"]]) for m in ch.messages(amara, cid)
             for p in m.get("parts") or [] if p["kind"] == "research"]
    assert lists == [("Looking into", ["open", "open"]), ("It is probab", ["settled", "open"]),
                     ("Found the sp", ["settled", "open"]), ("- [x] What d", ["settled", "settled"])]
    ended = [e for e in hub.db.events.find({"action": "chat.answered"}, sort="seq")][-1]
    assert ended["data"]["settled_after"] == 1 and ended["data"]["message"] == answer["id"]


def test_the_extra_rounds_are_bounded_and_the_answer_then_stands_with_its_question_open(hub):
    stuck = {"text": "I could not find more.\n- [x] What does the spec say?\n- [ ] Does the code agree?"}
    ch, given, amara, cid = _turn(hub, _with_text(OPEN), *[stuck] * 10)
    answer = ch.say(amara, cid, "Does the spec match the code?")
    assert len(given) == 1 + 1 + settle.ROUNDS and answer["body"] == stuck["text"]
    assert [m["body"].startswith(NUDGED) for m in given[-1]["messages"]].count(True) == 1
    (part,) = [p for p in answer["parts"] if p["kind"] == "research"]
    assert [i["state"] for i in part["items"]] == ["settled", "open"]  # still said to be open: it is the agent's own word
    ended = [e for e in hub.db.events.find({"action": "chat.answered"}, sort="seq")][-1]
    assert ended["data"]["settled_after"] == settle.ROUNDS


def test_a_question_marked_not_settled_with_its_reason_is_not_open(hub):
    words = "- [x] What does the spec say?\n- [-] Does the code agree? The repository is not one I can read.\n\nDone."
    ch, given, amara, cid = _turn(hub, _with_text(OPEN), {"text": words})
    answer = ch.say(amara, cid, "Does the spec match the code?")
    assert len(given) == 2 and answer["body"] == words
    assert [i["state"] for i in answer["parts"][-1]["items"]] == ["settled", "dropped"]


def test_an_answer_with_no_list_and_a_turn_with_no_list_are_left_alone(hub):
    ch, given, amara, cid = _turn(hub, {"text": "Short answer."})
    answer = ch.say(amara, cid, "Hello?")
    assert len(given) == 1 and answer["body"] == "Short answer." and not answer.get("parts")
    assert "task list" in given[0]["system"]  # it is told how to keep one, and when


def test_it_is_not_asked_to_carry_on_when_it_may_call_no_more_tools(hub, monkeypatch):
    monkeypatch.setattr(chatmod, "MAX_CALLS", 1)
    ch, given, amara, cid = _turn(hub, _with_text(OPEN), {"text": HALF}, {"text": "Never asked."})
    answer = ch.say(amara, cid, "Does the spec match the code?")
    assert len(given) == 2 and answer["body"] == HALF            # the last round: it answers with what it has
    assert given[1]["tools"] == [] and given[1]["messages"][-1]["body"] == chatmod.LAST_ROUND
    assert not any(NUDGED in m["body"] for m in given[1]["messages"])


def test_an_agent_that_does_not_opt_in_is_not_read_for_a_list_and_is_given_no_rule_part_or_extra_round(hub):
    ch, given, amara, cid = _turn(hub, _with_text(OPEN), {"text": HALF}, on=False)
    answer = ch.say(amara, cid, "Does the spec match the code?")
    assert len(given) == 2 and answer["body"] == HALF
    assert settle.RULE not in given[0]["system"]
    assert not [p for m in ch.messages(amara, cid) for p in m.get("parts") or [] if p["kind"] == "research"]
    ended = [e for e in hub.db.events.find({"action": "chat.answered"}, sort="seq")][-1]
    assert "settled_after" not in ended["data"]


def test_a_new_turn_starts_with_no_list_of_its_own_to_settle(hub):
    ch, given, amara, cid = _turn(hub, _with_text(OPEN), {"text": DONE}, {"text": "Hello again."})
    ch.say(amara, cid, "Does the spec match the code?")
    again = ch.say(amara, cid, "Thanks.")
    assert again["body"] == "Hello again." and len(given) == 3


# -------------------------------------------------------------------------------------------------------- the profile
def test_settle_is_a_profile_key_that_is_true_or_left_out_and_turning_it_on_is_a_change_for_a_second_owner(hub):
    from nova.hub import Invalid
    cur = hub._check_profile({**hub.member(AGENT)["profile"]}, AGENT)
    assert "settle" not in cur
    on = hub._check_profile({**cur, "settle": True}, AGENT)
    assert on["settle"] is True and "settle" not in hub._check_profile({**on, "settle": False}, AGENT)
    with pytest.raises(Invalid, match="settle is true, or left out"):
        hub._check_profile({**cur, "settle": "yes"}, AGENT)
    assert hub.profile_reduction(on, on) and not hub.profile_reduction(on, cur) and hub.profile_reduction(cur, on)
