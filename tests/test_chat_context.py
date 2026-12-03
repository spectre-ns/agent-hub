"""What a chat gives its model of the conversation: all of it, tool results whole, for as long as the model's context
window holds it; when it does not, older tool results become one-line stand-ins, then the oldest messages go (never the
person's first), then this answer's own oldest results; and the chat keeps how much of the window the last call used,
for the meter on the page. Nothing here reaches a model server."""

import json

from conftest import M
from nova import chat as chatmod
from nova import models
from nova.chat import LEFT_OUT, STAND_IN, _size, _standin, chat_of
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


def test_a_conversation_over_a_small_window_is_trimmed_in_order(hub, monkeypatch):
    ch, _, amara, cid = _started(hub)
    # first goal, three earlier turns of two results, then the current turn: a question and three results
    _talk(ch, cid, (GOAL, [2000, 2000]), ("second", [2000, 2000]), ("third", [2000, 2000]))
    ch._add(cid, "person", "Keep going")
    for j in range(3):
        ch._add(cid, "tool", f"current {j} " + "y" * 2000, tool="web_fetch", args={"url": f"https://example.com/c{j}"})
    all_ = [{k: m[k] for k in ("id", "role", "body", "tool", "args") if m.get(k) is not None}
            for m in ch.db.chat_messages.find({"chat": cid}, sort=[("n", 1)])]
    whole = sum(_size(m) for m in all_)

    _window(ch, monkeypatch, whole)  # it fits: nothing is changed
    got, info = ch._fit(cid, None, 0)
    assert got == all_ and info["trimmed"] == []

    _window(ch, monkeypatch, whole - 5000)  # 1. older tool results become stand-ins, the oldest first
    got, info = ch._fit(cid, None, 0)
    assert info["trimmed"] == ["results"] and len(got) == len(all_)
    standins = [m for m in got if m["body"].startswith(STAND_IN)]
    assert 1 <= len(standins) < 6 and standins == [m for m in got if m["role"] == "tool"][:len(standins)]
    assert [m["body"] for m in got if m["role"] == "tool"][-3:] == [m["body"] for m in all_ if m["role"] == "tool"][-3:]
    assert all(m["tool"] == "web_fetch" and m["args"] for m in standins)  # still well-formed tool messages

    # 2. then the oldest messages: the first is kept, the marker says so, what follows starts with a person
    keep_current = sum(_size(m) for m in all_[-4:]) + _size(all_[0]) + len(LEFT_OUT) + 200
    _window(ch, monkeypatch, keep_current)
    got, info = ch._fit(cid, None, 0)
    assert info["trimmed"] == ["results", "messages"]
    assert got[0]["body"] == GOAL and got[1] == {"id": "left-out", "role": "agent", "body": LEFT_OUT}
    assert got[2]["role"] == "person" and got[2]["body"] != GOAL
    assert got[-4:] == all_[-4:]  # this turn's results are still whole

    # 3. last this turn's own results, the oldest first, the newest whole
    cur = [m for m in all_[-4:] if m["role"] == "tool"]
    floor = _size(all_[0]) + len(LEFT_OUT) + _size(all_[-4]) + sum(len(_standin(m)) + 40 for m in cur)
    _window(ch, monkeypatch, floor + _size(cur[-1]) + 10)
    got, info = ch._fit(cid, None, 0)
    assert info["trimmed"] == ["results", "messages", "current"]
    assert [m["body"].startswith(STAND_IN) for m in got[-3:]] == [True, True, False]
    assert got[-1] == cur[-1] and got[0]["body"] == GOAL and got[-4]["body"] == "Keep going"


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
    assert set(ctx) == {"used", "window", "model", "trimmed", "source", "at"}  # numbers and labels: never words
    # what the model says it read (the cache's tokens count too) is kept instead of the estimate
    ch.gateway._standins = {**hub.pack.standins, "chat": lambda ctx: {
        "text": "Still here.", "usage": {"input_tokens": 1200, "cache_read_input_tokens": 900,
                                          "cache_creation_input_tokens": 100, "output_tokens": 5}}}
    ch.say(amara, cid, "And now?")
    ctx = ch.get(amara, cid)["context"]
    assert ctx["source"] == "usage" and ctx["used"] == 2200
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
