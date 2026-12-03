"""What a chat gives its model of the conversation: all of it, tool results whole, for as long as the model's context
window holds it; when it does not, older tool results become one-line stand-ins, then the oldest messages go (never the
person's first), then this answer's own oldest results; and the chat keeps how much of the window the last call used,
for the meter on the page. Nothing here reaches a model server."""

import json

import pytest

from conftest import M
from nova import keep
from nova.hub import Invalid
from nova.models import ModelError
from nova import chat as chatmod
from nova import models
from nova.chat import LEFT_OUT, STAND_IN, Chat, _size, _standin, chat_of
from nova.models import ModelGateway
from test_rules import _calls, _chat, _ellen_and_her_result

AGENT = "clinical-admin-agent"
GOAL = "Lets plan a feature for ns-spectre/Nova that allows agents to access slack conversations."


def _started(hub, *script):
    amara = M(hub, "dr-amara")
    ch, given = _chat(hub, *script)
    return ch, given, amara, ch.start(amara, AGENT)["id"]


def _talk(ch, cid, *turns, results=1000):
    """A conversation put straight into the chat: each turn is (person's words, [tool results' sizes]); the agent
    answers each one."""
    for i, (words, sizes) in enumerate(turns):
        ch._add(cid, "person", words)
        for j, size in enumerate(sizes):
            ch._add(cid, "tool", f"result {i}.{j} " + "x" * size, tool="web_fetch",
                    args={"url": f"https://example.com/{i}/{j}"})
        ch._add(cid, "agent", f"answer {i}")


def _window(ch, monkeypatch, chars: int):
    """The chat's model reads ``chars`` characters of the conversation, whatever else it is given."""
    monkeypatch.setattr(ch, "_window", lambda spec: (int(chars / chatmod.CONTEXT_MARGIN) + 1, 0, 1))


# ------------------------------------------------------------------------------------------------ the bug
def test_the_first_message_is_still_given_after_more_than_twenty_tool_messages(hub):
    """A person asks, the agent makes 25 calls, the person says "Keep going": the model still has the goal."""
    _, oref = _ellen_and_her_result(hub)
    ch, given, amara, cid = _started(hub, _calls(*[("read", {"ref": oref})] * 25), {"text": "I got part way."},
                                     {"text": "Done."})
    ch.say(amara, cid, GOAL)
    ch.say(amara, cid, "Keep going")
    seen = given[-1]["messages"]
    assert seen[0]["role"] == "person" and seen[0]["body"] == GOAL
    assert [m["role"] for m in seen].count("tool") == 25 and seen[-1] == {**seen[-1], "role": "person",
                                                                          "body": "Keep going"}
    assert all(m["body"] and not m["body"].startswith(STAND_IN) for m in seen if m["role"] == "tool")


# ------------------------------------------------------------------------------------------------ whole, or trimmed
def test_a_long_conversation_that_fits_the_window_is_given_whole(hub):
    ch, _, amara, cid = _started(hub)
    _talk(ch, cid, *[(f"question {i}", [60, 60]) for i in range(80)])  # 80 turns: far past the old 20 messages
    got, info = ch._fit(cid, None, 0)
    assert len(got) == 80 * 4 and info["trimmed"] == []
    assert got[0]["body"] == "question 0" and got[-1]["body"] == "answer 79"
    assert [m["body"] for m in got] == [m["body"] for m in ch.db.chat_messages.find({"chat": cid}, sort=[("n", 1)])]
    assert info["window"] == models.num_ctx() and 0 < info["used"] < info["window"]


def test_a_conversation_over_a_small_window_is_trimmed_in_order_and_down_to_seventy_percent(hub, monkeypatch):
    ch, _, amara, cid = _started(hub)
    # first goal, three earlier turns of two results, then the current turn: a question and three results
    _talk(ch, cid, (GOAL, [2000, 2000]), ("second", [2000, 2000]), ("third", [2000, 2000]))
    ch._add(cid, "person", "Keep going")
    for j in range(3):
        ch._add(cid, "tool", f"current {j} " + "y" * 2000, tool="web_fetch", args={"url": f"https://example.com/c{j}"})
    all_ = [{k: m[k] for k in ("id", "role", "body", "tool", "args") if m.get(k) is not None}
            for m in ch.db.chat_messages.find({"chat": cid}, sort=[("n", 1)])]
    whole = sum(_size(m) for m in all_)
    old_tools = [m for m in all_[:-4] if m["role"] == "tool"]
    after_1 = whole - sum(_size(m) - _size({**m, "body": _standin(m)}) for m in old_tools)  # every old result a stand-in
    head = _size(all_[0]) + len(LEFT_OUT) + sum(_size(m) for m in all_[-4:])  # first, marker, this turn whole

    _window(ch, monkeypatch, whole)  # it fits: nothing is changed
    got, info = ch._fit(cid, None, 0)
    assert got == all_ and info["trimmed"] == []

    _window(ch, monkeypatch, (after_1 + 400) / chatmod.TRIM_TO)  # 1. older tool results become stand-ins, oldest first
    got, info = ch._fit(cid, None, 0)
    assert info["trimmed"] == ["results"] and len(got) == len(all_)
    assert [m["body"].startswith(STAND_IN) for m in got if m["role"] == "tool"] == [True] * 6 + [False] * 3
    assert all(m["tool"] == "web_fetch" and m["args"] for m in got if m["role"] == "tool")  # still well-formed
    assert info["standin_to"] > 0 and info["dropped_to"] == 0

    _window(ch, monkeypatch, (head + 200) / chatmod.TRIM_TO)  # 2. then the oldest messages; the first is kept
    got, info = ch._fit(cid, None, 0)
    assert info["trimmed"] == ["results", "messages"] or info["trimmed"] == ["messages"]
    assert got[0]["body"] == GOAL and got[1] == {"id": "left-out", "role": "agent", "body": LEFT_OUT}
    assert got[2]["role"] == "person" and got[2]["body"] != GOAL
    assert got[-4:] == all_[-4:] and info["dropped_to"] > 0  # this turn's results are still whole

    cur = [m for m in all_[-4:] if m["role"] == "tool"]  # 3. last this turn's own results: the newest whole
    floor = _size(all_[0]) + len(LEFT_OUT) + _size(all_[-4]) + sum(len(_standin(m)) + 40 for m in cur)
    _window(ch, monkeypatch, (floor + _size(cur[-1]) + 10) / chatmod.TRIM_TO)
    got, info = ch._fit(cid, None, 0)
    assert "messages" in info["trimmed"] and "current" in info["trimmed"]
    assert [m["body"].startswith(STAND_IN) for m in got[-3:]] == [True, True, False]
    assert got[-1] == cur[-1] and got[0]["body"] == GOAL and got[-4]["body"] == "Keep going"


def test_a_trim_stays_put_for_many_rounds_so_the_models_cache_keeps_hitting(hub, monkeypatch):
    """Over the window, the conversation is trimmed to 70% of it and then left as it is: each round adds a result and
    what the model was given the round before is a prefix of what it is given now, until the next trim."""
    ch, _, amara, cid = _started(hub)
    _talk(ch, cid, (GOAL, [1500, 1500]), ("second", [1500, 1500]))
    ch._add(cid, "person", "Keep going")
    _window(ch, monkeypatch, 9000)
    before, trims, rounds = None, 0, 30
    for r in range(rounds):
        ch._add(cid, "tool", f"round {r} " + "z" * 600, tool="web_fetch", args={"url": f"https://example.com/r{r}"})
        got, info = ch._fit(cid, None, 0)
        ch._context(cid, info)
        assert info["used"] <= 9001 and got[0]["body"] == GOAL
        if before is not None and got[:len(before)] != before:
            trims += 1
        before = got
    assert 0 < trims <= rounds // 3, trims  # trimmed now and then, not with every round
    assert got[-1]["body"].startswith("round 29")  # the newest is whole


def test_a_stand_in_names_the_tool_and_its_main_argument_and_keeps_the_error_flag(hub, monkeypatch):
    m = {"id": "cm-1", "role": "tool", "tool": "web_fetch", "args": {"url": "https://github.com/spectre-ns/nova"},
         "body": "a page", "error": True}
    assert _standin(m) == ("(earlier: web_fetch https://github.com/spectre-ns/nova — its result is not repeated; "
                           "call it again if you need it)")
    assert _standin({"role": "tool", "tool": "search", "args": {"type": "Observation", "text": "ferret"}}).startswith(
        "(earlier: search ferret —")
    assert _standin({"role": "tool", "tool": "x", "args": None}).startswith("(earlier: x —")
    ch, _, amara, cid = _started(hub)
    _talk(ch, cid, ("first", [3000]), ("second", []))
    ch._add(cid, "tool", "boom " + "z" * 3000, tool="read", args={"ref": "Observation/x"}, error=True)
    ch._add(cid, "person", "again")
    got, _ = ch._fit(cid, None, 0)  # nothing left to trim is the person's message; the tool is of an earlier turn
    msgs = [m for m in ch.db.chat_messages.find({"chat": cid}, sort=[("n", 1)])]
    assert len(msgs) == len(got)
    _window(ch, monkeypatch, 1500)
    got, _ = ch._fit(cid, None, 0)
    errored = [m for m in got if m["role"] == "tool" and m.get("error")]
    assert errored and errored[0]["body"].startswith("(earlier: read Observation/x")


# ------------------------------------------------------------------------------------------------ the window
def test_the_context_window_of_each_model(hub, monkeypatch):
    gw = ModelGateway(hub)
    assert gw.context_window("anthropic/claude-opus-5-5") == 1_000_000
    assert gw.context_window("anthropic/claude-sonnet-5-5") == 1_000_000
    assert gw.context_window("anthropic/claude-haiku-5-5") == 1_000_000
    assert gw.context_window("anthropic/claude-haiku-4-5") == 200_000
    assert gw.context_window("anthropic/claude-something-new") == 200_000  # not known: the smaller, safer one
    gw.backends["anthropic"].windows["claude-something-new"] = 777_000  # what the models API said wins
    assert gw.context_window("anthropic/claude-something-new") == 777_000
    monkeypatch.setenv("OLLAMA_NUM_CTX", "12345")
    assert gw.context_window("ollama/qwen3.5:4b") == 12345 == models.num_ctx()
    assert gw.context_window("standin") == 12345
    monkeypatch.setenv("LITELLM_CONTEXT", "64000")
    assert gw.context_window("litellm/anything") == 64000
    assert gw.answer_room("anthropic/claude-opus-5-5") == models.ANSWER_TOKENS
    assert gw.answer_room("ollama/x") == 3086  # a quarter of a small window
    assert gw.spec_of({"profile": {"model": "anthropic/claude-opus-5-5"}}) == "anthropic/claude-opus-5-5"
    assert gw.spec_of({}) == "standin" and ModelGateway(hub, scripted=True).spec_of(
        {"profile": {"model": "anthropic/claude-opus-5-5"}}) == "standin"


def test_the_models_api_window_is_kept_when_the_models_are_listed(hub, monkeypatch):
    a = models.Anthropic(api_key="k")
    monkeypatch.setattr(models, "_get", lambda *x, **y: {"data": [
        {"id": "claude-opus-5-5", "display_name": "Opus", "max_input_tokens": 1_000_000},
        {"id": "claude-haiku-4-5", "max_input_tokens": 200_000}, {"id": "claude-odd"}]})
    assert [m["name"] for m in a.models()] == ["claude-opus-5-5", "claude-haiku-4-5", "claude-odd"]
    assert a.windows == {"claude-opus-5-5": 1_000_000, "claude-haiku-4-5": 200_000}
    assert a.window("claude-odd") == 200_000


# ------------------------------------------------------------------------------------------------ the meter
def test_the_chat_keeps_how_much_of_the_window_the_last_call_used(hub, monkeypatch):
    _, oref = _ellen_and_her_result(hub)
    ch, given, amara, cid = _started(hub, _calls(("read", {"ref": oref})), {"text": "Here."})
    assert ch.get(amara, cid)["context"] is None
    ch.say(amara, cid, "Is it final?")
    ctx = ch.get(amara, cid)["context"]
    assert ctx["source"] == "estimate" and ctx["window"] == models.num_ctx() and ctx["model"] == "standin"
    assert ctx["trimmed"] == [] and 0 < ctx["used"] < ctx["window"] and ctx["at"]
    assert set(ctx) == {"used", "window", "model", "trimmed", "source", "at", "standin_to", "dropped_to"}  # never words
    # what the model says it read (the cache's tokens count too) is kept instead of the estimate
    ch.gateway._standins = {**hub.pack.standins, "chat": lambda ctx: {
        "text": "Still here.", "usage": {"input_tokens": 1200, "cache_read_input_tokens": 900,
                                          "cache_creation_input_tokens": 100, "output_tokens": 5}}}
    ch.say(amara, cid, "And now?")
    ctx = ch.get(amara, cid)["context"]
    assert ctx["source"] == "usage" and ctx["used"] == 2200 and 1.0 <= ctx["chars_per_token"] <= 8.0
    # and a conversation that has to be trimmed says so
    _window(ch, monkeypatch, 300)
    ch.say(amara, cid, "Once more")
    assert "messages" in ch.get(amara, cid)["context"]["trimmed"] or "results" in ch.get(amara, cid)["context"]["trimmed"]
    assert not any("Is it final" in json.dumps(e, default=str) for e in hub.db.events.find({"action": {"$regex": "^chat"}}))


def test_ollama_and_the_proxy_say_what_they_read(hub, monkeypatch):
    o = models.Ollama()
    monkeypatch.setattr(o, "_chat", lambda body, thinking: {"message": {"content": "hi"}, "prompt_eval_count": 321,
                                                            "eval_count": 7})
    assert o.chat("m", "sys", [{"role": "user", "text": "hello"}], [], {})["usage"] == {"input_tokens": 321,
                                                                                         "output_tokens": 7}
    monkeypatch.setattr(models, "_post", lambda *a, **k: {"choices": [{"message": {"content": "hi"}}],
                                                         "usage": {"prompt_tokens": 55, "completion_tokens": 3}})
    got = models.LiteLLM(url="http://x").chat("m", "sys", [{"role": "user", "text": "hello"}], [], {})
    assert got["usage"] == {"input_tokens": 55, "output_tokens": 3}


# ------------------------------------------------------------------------------------------------ the providers
def test_what_each_provider_is_sent_stays_well_formed_with_stand_ins_and_a_marker(hub, monkeypatch):
    ch, _, amara, cid = _started(hub)
    _talk(ch, cid, (GOAL, [2000, 2000]), ("second", [2000]), ("third", [2000, 2000]))
    ch._add(cid, "person", "Keep going")
    for j in range(2):
        ch._add(cid, "tool", f"c{j} " + "y" * 2000, tool="web_fetch", args={"url": f"https://example.com/c{j}"})
    for chars in (10**6, 9000, 6000, 3000):  # whole, stand-ins, messages left out, this turn's results too
        _window(ch, monkeypatch, chars)
        history, _ = ch._fit(cid, None, 0)
        assert history[0]["role"] == "person" and history[0]["body"] == GOAL
        rs = models.rounds(history)
        assert rs[0]["role"] == "user"
        # each result answers a call of the assistant round before it, by its id and name
        for i, r in enumerate(rs):
            if r["role"] == "results":
                calls = {c["id"]: c["name"] for c in rs[i - 1]["calls"]}
                assert [x["id"] for x in r["results"]] == list(calls) and all(calls[x["id"]] == x["name"] for x in r["results"])
        # Ollama: a tool message names its tool; the proxy: its call's id, which an assistant message made before it
        for ollama in (True, False):
            sent = models._openai_messages("sys", rs, ollama=ollama)
            made = set()
            for m in sent:
                for c in m.get("tool_calls") or []:
                    made.add(c.get("id"))
                if m["role"] == "tool":
                    assert m["content"] and (m["tool_name"] if ollama else m["tool_call_id"] in made)
        # Claude: user and assistant turns alternate, and each tool_result answers a tool_use just before it
        a, body = models.Anthropic(api_key="k"), {}

        def message(b, thinking=None):
            body.update(b)
            return {"content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn", "usage": {}}
        monkeypatch.setattr(a, "_message", message)
        a.chat("claude-opus-5-5", "sys", rs, [], {})
        msgs = body["messages"]
        assert msgs[0]["role"] == "user" and all(x["role"] != y["role"] for x, y in zip(msgs, msgs[1:]))
        for i, m in enumerate(msgs):
            for blk in m["content"]:
                if blk["type"] == "tool_result":
                    assert blk["tool_use_id"] in {b["id"] for b in msgs[i - 1]["content"] if b["type"] == "tool_use"}
                    assert blk["content"]


def test_a_gateway_without_a_window_gives_the_conversation_the_local_one(hub):
    """A fake gateway (a test's, or a stand-in's) knows no window: the smaller local one is used, and it still works."""
    class Plain:
        def chat(self, *a, **k):
            return {"text": "ok", "calls": [], "model": None}
    ch = chat_of(hub, Plain())
    amara = M(hub, "dr-amara")
    cid = ch.start(amara, AGENT)["id"]
    assert ch.say(amara, cid, "hello")["body"] == "ok"
    assert ch.get(amara, cid)["context"]["window"] == models.num_ctx()


# ------------------------------------------------------------------------------------------------ how big a token is
OPUS = "anthropic/claude-opus-5-5"


def test_claude_is_counted_at_two_and_a_half_characters_a_token_and_a_call_s_usage_corrects_it(hub):
    ch, _, amara, cid = _started(hub)
    _talk(ch, cid, ("first", [3000, 3000]), ("second", [3000]))
    got, fit = ch._fit(cid, OPUS, 0)
    assert fit["window"] == 1_000_000 and fit["used"] == -(-fit["chars"] // 2.5)  # not four a token
    # the call says what it read: the characters a token was seen to be are kept, and the smaller of that and 2.5 used
    ch._context(cid, fit, {"input_tokens": 100, "cache_read_input_tokens": int(fit["chars"] / 1.5) - 100})
    ctx = ch.db.chats.get(cid)["context"]
    assert round(ctx["chars_per_token"], 1) == 1.5 and ctx["source"] == "usage"
    _, again = ch._fit(cid, OPUS, 0)
    assert again["observed"] == ctx["chars_per_token"] and abs(again["used"] - fit["chars"] / 1.5) < 5
    assert again["used"] > fit["used"]  # a denser text than counted: counted denser from now on
    ch._context(cid, fit, {"input_tokens": int(fit["chars"] / 4)})  # looser text (4 a token) is not counted at 4
    _, loose = ch._fit(cid, OPUS, 0)
    assert loose["used"] == fit["used"]
    _, seen = ch._fit(cid, OPUS, 0)
    ch._context(cid, seen)  # an estimate carries what was seen forward
    assert ch.db.chats.get(cid)["context"]["chars_per_token"] == seen["observed"] > 3.9


class _Small:
    """A hosted model with a small window whose tokens are 1.5 characters (counted at 2.5): it refuses what is too long
    as Anthropic does, and says how long it was."""
    scripted = False

    def __init__(self, fail_always=False):
        self.calls, self.fail_always = [], fail_always

    def spec_of(self, agent):
        return OPUS

    def context_window(self, spec):
        return 30_000 if spec == OPUS else 32768

    def answer_room(self, spec):
        return 3000

    def external(self, spec):
        return True

    def chat(self, agent, system, messages, tools, ctx=None, thinking=None, audit=None, level=None, held=None):
        tokens = int(sum(len(m.get("body") or "") for m in messages) / 1.5)
        self.calls.append(tokens)
        if tokens > 20_000 or self.fail_always:
            raise ModelError("https://api.anthropic.com/v1/messages answered 400: "
                             f'{{"error": {{"message": "prompt is too long: {max(tokens, 21000)} tokens > 20000 maximum"}}}}')
        return {"text": "Here.", "calls": [], "model": OPUS, "usage": {"input_tokens": tokens}}


def test_a_request_the_model_calls_too_long_is_fitted_again_once_and_the_chat_is_never_stuck(hub):
    gw = _Small()
    ch, amara = Chat(hub, gw), M(hub, "dr-amara")
    cid = ch.start(amara, AGENT)["id"]
    _talk(ch, cid, *[(f"turn {i}", [8000]) for i in range(4)])  # 32k characters: 21k tokens at 1.5, 13k counted at 2.5
    said = ch.say(amara, cid, "Keep going")
    assert said["body"] == "Here." and not said.get("error")
    assert len(gw.calls) == 2 and gw.calls[0] > 20_000 >= gw.calls[1]  # refused once, then fitted and answered
    ctx = ch.get(amara, cid)["context"]
    assert ctx["limit"] == 20_000 and ctx["window"] == 20_000 and 1.0 <= ctx["chars_per_token"] < 2.5
    assert ctx["trimmed"] and ctx["source"] == "usage"
    gw.calls.clear()
    assert ch.say(amara, cid, "And again")["body"] == "Here." and len(gw.calls) == 1  # what it learned is kept


def test_a_chat_whose_model_keeps_refusing_ends_the_turn_in_words_and_the_next_turn_starts_fitted(hub):
    gw = _Small(fail_always=True)
    ch, amara = Chat(hub, gw), M(hub, "dr-amara")
    cid = ch.start(amara, AGENT)["id"]
    _talk(ch, cid, *[(f"turn {i}", [8000]) for i in range(4)])
    said = ch.say(amara, cid, "Keep going")
    assert said["error"] and len(gw.calls) == 2 and not ch.get(amara, cid)["busy"]  # tried twice, then said so
    assert ch.get(amara, cid)["context"]["limit"] == 20_000  # and it learned the model's window and the token's size
    gw.fail_always, gw.calls = False, []
    assert ch.say(amara, cid, "Try again")["body"] == "Here." and len(gw.calls) == 1


def test_only_a_refusal_for_length_is_learned_from(hub):
    ch, _, amara, cid = _started(hub)
    _, fit = ch._fit(cid, OPUS, 0)
    assert not ch._learn(cid, fit, ModelError("answered 500: overloaded"))
    assert not ch._learn(cid, fit, ModelError("prompt is too long: 900 tokens > 1000 maximum"))
    assert ch._learn(cid, fit, ModelError('answered 400: prompt is too long: 1,160,000 tokens > 1,000,000 maximum'))
    assert ch.db.chats.get(cid)["context"]["limit"] == 1_000_000


# ------------------------------------------------------------------------------------------------ the request to Claude
def _sent_to_claude(rs, tools, held=None):
    a, body = models.Anthropic(api_key="k"), {}

    def message(b, thinking=None):
        body.update(b)
        return {"content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn", "usage": {}}
    a._message = message
    a.chat("claude-opus-5-5", "sys", rs, tools, {"held_tools": held} if held else {})
    return body


TOOL = {"name": "read", "description": "Read.", "schema": {"type": "object", "properties": {}}}


def test_the_conversation_is_cached_by_a_breakpoint_on_the_last_block_beside_the_system_one(hub):
    ch, _, amara, cid = _started(hub)
    _talk(ch, cid, ("first", [100, 100]), ("second", [100]))
    ch._add(cid, "person", "Keep going")
    history, _ = ch._fit(cid, None, 0)
    body = _sent_to_claude(models.rounds(history), [TOOL])
    marks = [b for m in body["messages"] for b in m["content"] if "cache_control" in b]
    assert marks == [body["messages"][-1]["content"][-1]] and marks[0]["cache_control"] == {"type": "ephemeral"}
    assert body["system"][0]["cache_control"] == {"type": "ephemeral"}  # two of the four breakpoints
    again = _sent_to_claude(models.rounds(history + [{"id": "x", "role": "tool", "body": "r", "tool": "read",
                                                       "args": {}}]), [TOOL])
    last = again["messages"][-1]["content"][-1]
    assert last["type"] == "tool_result" and last["cache_control"] == {"type": "ephemeral"}
    assert [b for m in again["messages"] for b in m["content"] if "cache_control" in b] == [last]  # it moves on


def test_at_the_cap_the_tools_are_still_declared_and_the_model_told_to_use_none(hub, monkeypatch):
    """Claude refuses a conversation with tool calls in it and no tools declared: at the last round the tools go with
    ``tool_choice`` none, so it can only answer in words. Without calls in the way, nothing of the sort is sent."""
    rs = models.rounds([{"id": "1", "role": "person", "body": "go"},
                        {"id": "2", "role": "tool", "body": "r", "tool": "read", "args": {}}])
    body = _sent_to_claude(rs, [], held=[TOOL])
    assert [t["name"] for t in body["tools"]] == ["read"] and body["tool_choice"] == {"type": "none"}
    body = _sent_to_claude(rs, [TOOL])
    assert "tool_choice" not in body and len(body["tools"]) == 1
    assert "tools" not in _sent_to_claude(models.rounds([{"id": "1", "role": "person", "body": "go"}]), [])
    # and the chat sends them: its last round has no tools to call, and holds the ones it had
    monkeypatch.setattr(chatmod, "MAX_CALLS", 2)
    _, oref = _ellen_and_her_result(hub)
    ch, given, amara, cid = _started(hub, _calls(*[("read", {"ref": oref})] * 5), {"text": "Done."})
    ch.say(amara, cid, "Look")
    assert given[-1]["tools"] == [] and [t["name"] for t in given[-1]["held_tools"]] == [t["name"] for t in ch.tools(
        chatmod.Offer(hub, amara, M(hub, AGENT)))]
    assert "held_tools" not in given[0]


# ------------------------------------------------------------------------------------------------ the last round
def test_the_last_round_tells_the_model_plainly_that_it_has_no_more_tools(hub, monkeypatch):
    monkeypatch.setattr(chatmod, "MAX_CALLS", 2)
    _, oref = _ellen_and_her_result(hub)
    ch, given, amara, cid = _started(hub, _calls(*[("read", {"ref": oref})] * 5), {"text": "Here is what I found."})
    said = ch.say(amara, cid, "Look")
    assert said["body"] == "Here is what I found."
    last = given[-1]["messages"][-1]
    assert given[-1]["tools"] == [] and last["role"] == "person" and last["body"] == chatmod.LAST_ROUND
    assert "No more tools" in last["body"] and "Answer now" in last["body"]
    assert all(m["body"] != chatmod.LAST_ROUND for g in given[:-1] for m in g["messages"])  # only the last round
    assert not any(m["body"] == chatmod.LAST_ROUND for m in ch.messages(amara, cid))  # and it is nobody's message
    # the request is one Claude takes: after the results, in the same turn, the note; the tools declared, none to use
    rs = models.rounds(given[-1]["messages"])
    body = _sent_to_claude(rs, [], held=given[-1]["held_tools"])
    user = body["messages"][-1]
    assert user["role"] == "user" and [b["type"] for b in user["content"]][-3:] == ["tool_result", "tool_result", "text"]
    assert user["content"][-1]["cache_control"] == {"type": "ephemeral"} and body["tool_choice"] == {"type": "none"}
    assert all(x["role"] != y["role"] for x, y in zip(body["messages"], body["messages"][1:]))


def test_an_empty_answer_after_the_tools_says_what_was_looked_up_and_invites_more(hub, monkeypatch):
    monkeypatch.setattr(chatmod, "MAX_CALLS", 2)
    _, oref = _ellen_and_her_result(hub)
    ch, _, amara, cid = _started(hub, _calls(("read", {"ref": oref}), ("search", {"type": "Observation", "text": "ferret"})),
                                 {"text": ""})
    said = ch.say(amara, cid, "Look")
    assert "used as many tools as I may" in said["body"] and "What I looked up: read " + oref in said["body"]
    assert "search ferret" in said["body"] and "Ask me to go on" in said["body"]
    assert not said.get("error") and ch.messages(amara, cid)[-1]["body"] == said["body"]  # kept, not thrown away
    ch, _, amara, cid = _started(hub, _calls(("read", {"ref": oref})), {"text": ""})  # empty before the cap too
    said = ch.say(amara, cid, "Look")
    assert said["body"].startswith("I looked things up but did not put") and oref in said["body"]
    ch, _, amara, cid = _started(hub, {"text": ""})  # nothing looked up: as before
    assert ch.say(amara, cid, "Hello")["body"] == "(no answer)"


def test_a_refusal_reaches_the_model_once_not_as_x_colon_x(hub):
    assert Chat._told(Invalid("the move is not allowed")) == {"body": "the move is not allowed", "error": True}
    assert Chat._told(Invalid("bad fields", ["title is required", "state is unknown"]))["body"] == (
        "bad fields: title is required; state is unknown")
    assert Chat._told(Invalid("bad fields", ["bad fields", "title is required"]))["body"] == "bad fields: title is required"
    assert Chat._told(ModelError("plain"))["body"] == "plain"


def test_nova_s_note_that_the_agent_gave_no_answer_is_marked_and_is_not_one_to_keep(hub, monkeypatch):
    monkeypatch.setattr(chatmod, "MAX_CALLS", 2)
    _, oref = _ellen_and_her_result(hub)
    ch, _, amara, cid = _started(hub, _calls(("read", {"ref": oref}), ("read", {"ref": oref})), {"text": ""},
                                 {"text": "A real answer."}, {"text": ""})
    capped = ch.say(amara, cid, "Look")
    assert capped["notice"] and "used as many tools" in capped["body"]
    with pytest.raises(Invalid, match="nothing to keep"):
        keep.answer(hub, ch, amara, capped["id"])
    real = ch.say(amara, cid, "Again")  # an ordinary answer is not marked, and is kept as before
    assert real["body"] == "A real answer." and not real.get("notice")
    assert keep.answer(hub, ch, amara, real["id"])["text"] == "A real answer."
    empty = ch.say(amara, cid, "Hello?")  # nothing looked up and nothing said: the note too
    assert empty["body"] == "(no answer)" and empty["notice"]
    assert [m.get("notice") for m in ch.messages(amara, cid) if m["role"] == "agent"] == [True, None, True]
