"""How hard an agent's model thinks: its reviewed profile's ``thinking`` on every step it works unattended, and in a chat
the level the person chooses beside the message box, within the profile's ``max_thinking``. Claude is sent it as its
``effort``, Ollama as ``think`` (low is off), a stand-in sees it; unsaid, each model thinks as it did. Nothing here
reaches a model server."""

import functools
import json
import time
from types import SimpleNamespace

import pytest

from conftest import M, item_for, quiet
from nova import models
from nova.agents.runner import AgentRunner, LocalClient
from nova.chat import chat_of
from nova.hub import Hub, Invalid
from nova.models import ModelGateway
from nova.pack import _check_thinking
from nova.web.server import App
from test_chat_web import _api, _get
from test_journey import _pat
from test_rules import HOSTED
from test_web import token

AGENT, SONNET, OPUS = "clinical-admin-agent", "anthropic/claude-sonnet-5-5", "anthropic/claude-opus-5-5"
ANSWER = '{"answer": {}, "escalate": true, "reason": "looked"}'


def _profile(hub, mid=AGENT, **keys):
    """The agent's profile in force, with ``keys`` (None: taken out), as an approved version would leave it."""
    prof = {**hub.member(mid)["profile"], **keys}
    hub.db.members.set(mid, {"profile": {k: v for k, v in prof.items() if v is not None}})


def _heard(hub):
    """A chat stand-in that keeps the thinking level each call was asked at (None: none was said)."""
    heard = []

    def chat(ctx):
        heard.append(ctx.get("thinking_level"))
        return {"text": "Done."}
    chat_of(hub, ModelGateway(hub, standins={**hub.pack.standins, "chat": chat}))
    return heard


def _answered(app, tok, cid):
    _api(app, "POST", f"/api/chats/{cid}/messages", tok, {"body": "Anything new?"})
    deadline = time.monotonic() + 30
    while True:
        st, got = _api(app, "GET", f"/api/chats/{cid}?since=0", tok)
        if not got["chat"]["busy"] or time.monotonic() > deadline:
            return got
        time.sleep(0.05)


# ---------------------------------------------------------------------------------------------------------- the chat
def test_a_person_sets_how_hard_the_agent_thinks_in_their_chat_and_it_is_kept(hub):
    app, amara = App(hub), token(hub, "dr-amara")
    cid = _api(app, "POST", "/api/chats", amara, {"agent": AGENT})[1]["chat"]["id"]
    st, got = _api(app, "GET", f"/api/chats/{cid}", amara)
    assert st == 200 and got["chat"]["thinking_level"] is None
    assert got["chat"]["thinking_choices"] == {"levels": ["low", "medium", "high", "max"], "cap": None,
                                               "default": None, "labels": {"low": "Low", "medium": "Medium",
                                                                           "high": "High", "max": "Max"}}
    for level in ("low", "medium", "high", "max", None, "high", "default"):
        st, got = _api(app, "POST", f"/api/chats/{cid}/thinking", amara, {"level": level})
        want = None if level == "default" else level
        assert st == 200 and got["chat"]["thinking_level"] == want
        assert _api(app, "GET", f"/api/chats/{cid}", amara)[1]["chat"]["thinking_level"] == want  # kept
        assert hub.db.chats.get(cid)["thinking_level"] == want
    st, got = _api(app, "POST", f"/api/chats/{cid}/thinking", amara, {"level": "maximum"})
    assert st == 422 and "choose low, medium, high or max" in got["error"]


def test_max_is_a_level_a_person_may_choose_when_the_profile_allows_it_and_claude_is_sent_it_as_its_effort(hub):
    app, amara = App(hub), token(hub, "dr-amara")
    _profile(hub, max_thinking="max", thinking="high")
    cid = _api(app, "POST", "/api/chats", amara, {"agent": AGENT})[1]["chat"]["id"]
    choices = _api(app, "GET", f"/api/chats/{cid}", amara)[1]["chat"]["thinking_choices"]
    assert choices["levels"] == ["low", "medium", "high", "max"] and choices["cap"] == "max" and choices["default"] == "high"
    assert _api(app, "POST", f"/api/chats/{cid}/thinking", amara, {"level": "max"})[1]["chat"]["thinking_level"] == "max"
    _profile(hub, max_thinking="high")  # lowered below what the chat chose: the chat falls back to the profile's own
    assert hub.profile_reduction({"max_risk": "low", "skills": [], "max_thinking": "high"},
                                 {"max_risk": "low", "skills": [], "max_thinking": "max"})
    assert not hub.profile_reduction({"max_risk": "low", "skills": []}, {"max_risk": "low", "skills": [], "max_thinking": "max"})
    assert ModelGateway.level({"profile": {"thinking": "max"}}) == "max" and ModelGateway.level(None, "max") == "max"
    assert ModelGateway(hub).thinking_levels("anthropic/claude-opus-5-5") == ("low", "medium", "high", "max")
    assert ModelGateway(hub).thinking_levels("ollama/qwen3.5:4b") == ("low", "medium")  # on or off: max is on


def test_a_level_above_the_agent_s_limit_is_not_offered_and_is_refused_in_words(hub):
    _profile(hub, max_thinking="medium")
    app, amara = App(hub), token(hub, "dr-amara")
    cid = _api(app, "POST", "/api/chats", amara, {"agent": AGENT})[1]["chat"]["id"]
    choices = _api(app, "GET", f"/api/chats/{cid}", amara)[1]["chat"]["thinking_choices"]
    assert choices["levels"] == ["low", "medium"] and choices["cap"] == "medium"
    st, got = _api(app, "POST", f"/api/chats/{cid}/thinking", amara, {"level": "high"})
    assert st == 422 and got["error"] == "This agent's thinking is limited to medium by the practice."
    assert hub.db.chats.get(cid)["thinking_level"] is None
    assert _api(app, "POST", f"/api/chats/{cid}/thinking", amara, {"level": "medium"})[0] == 200


def test_nobody_sets_the_thinking_of_another_person_s_chat(hub):
    app, amara = App(hub), token(hub, "dr-amara")
    cid = _api(app, "POST", "/api/chats", amara, {"agent": AGENT})[1]["chat"]["id"]
    st, got = _api(app, "POST", f"/api/chats/{cid}/thinking", token(hub, "rana"), {"level": "high"})
    assert st == 404 and "high" not in json.dumps(got)
    assert hub.db.chats.get(cid)["thinking_level"] is None


def test_the_chosen_level_reaches_the_model_and_each_answer_s_event_says_it(hub):
    heard = _heard(hub)
    app, amara = App(hub), token(hub, "dr-amara")
    cid = _api(app, "POST", "/api/chats", amara, {"agent": AGENT})[1]["chat"]["id"]
    _answered(app, amara, cid)
    _api(app, "POST", f"/api/chats/{cid}/thinking", amara, {"level": "high"})
    got = _answered(app, amara, cid)
    assert got["messages"][-1]["body"] == "Done." and heard == [None, "high"]
    said = [e["data"] for e in hub.db.events.find({"action": "chat.answered"}, sort=[("seq", 1)])]
    assert "thinking" not in said[0] and said[1]["thinking"] == "high"  # ids and the level, nothing said
    assert set(said[1]) == {"chat", "message", "calls", "model", "thinking"}


def test_a_new_chat_starts_at_the_agent_s_own_level_and_follows_it(hub):
    heard = _heard(hub)
    _profile(hub, thinking="medium", max_thinking="high")
    app, amara = App(hub), token(hub, "dr-amara")
    cid = _api(app, "POST", "/api/chats", amara, {"agent": AGENT})[1]["chat"]["id"]
    chat = _api(app, "GET", f"/api/chats/{cid}", amara)[1]["chat"]
    assert chat["thinking_level"] is None and chat["thinking_choices"]["default"] == "medium"
    _answered(app, amara, cid)
    _api(app, "POST", f"/api/chats/{cid}/thinking", amara, {"level": "low"})
    _answered(app, amara, cid)
    _api(app, "POST", f"/api/chats/{cid}/thinking", amara, {"level": None})
    _answered(app, amara, cid)
    assert heard == ["medium", "low", "medium"]


def test_a_chosen_level_the_limit_no_longer_allows_falls_back_to_the_agent_s_own(hub):
    heard = _heard(hub)
    app, amara = App(hub), token(hub, "dr-amara")
    cid = _api(app, "POST", "/api/chats", amara, {"agent": AGENT})[1]["chat"]["id"]
    _api(app, "POST", f"/api/chats/{cid}/thinking", amara, {"level": "high"})
    _profile(hub, thinking="low", max_thinking="medium")  # lowered since: in force at once
    _answered(app, amara, cid)
    assert heard == ["low"]


def test_a_model_with_no_thinking_setting_offers_no_choice(hub):
    gw = ModelGateway(hub)
    assert gw.thinking_levels("litellm/qwen3") == () and gw.thinking_levels("ollama/qwen3.5:4b") == ("low", "medium")
    assert gw.thinking_levels(SONNET) == models.THINKING_LEVELS
    chat = chat_of(hub, gw)
    agent = {**hub.member(AGENT), "profile": {**hub.member(AGENT)["profile"], "model": "litellm/qwen3"}}
    assert chat.thinking_choices(agent)["levels"] == []
    ollama = chat.thinking_choices({**agent, "profile": {**agent["profile"], "model": "ollama/qwen3.5:4b"}})
    assert ollama["levels"] == ["low", "medium"] and ollama["labels"]["low"] == "Off" and ollama["labels"]["medium"] == "On"


# ------------------------------------------------------------------------------------- what each backend is sent
def _hosted(gw, profile):
    return {"id": "tax-agent", "name": "Tax", "profile": profile,
            "hosted_models": {s: {"provider": "Anthropic", "region": "outside Canada"} for s in (SONNET, OPUS)}}


CTX = {"run": {"title": "Draft"}, "step": {"id": "draft", "title": "Draft", "kind": "task", "risk": "low"},
       "fields": [], "schema": {"type": "object", "properties": {}}}


def test_claude_is_sent_the_profile_s_level_as_its_effort_and_unsaid_its_own(monkeypatch):
    monkeypatch.delenv("NOVA_MODEL_EFFORT", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")  # a hosted model with no key is not ready; the call itself is stubbed
    gw, bodies, told = ModelGateway(None, allow_external=True), [], []

    def message(body, thinking):
        bodies.append(body)
        text = ANSWER if "format" in body["output_config"] else "Hello."
        return {"model": body["model"], "content": [{"type": "text", "text": text}], "stop_reason": "end_turn"}
    monkeypatch.setattr(gw.backends["anthropic"], "_message", message)
    gw.answer(_hosted(gw, {"model": OPUS, "thinking": "low"}), CTX, audit=told.append)
    gw.chat(_hosted(gw, {"model": OPUS, "thinking": "low"}), "sys", [{"role": "person", "body": "hi"}], [])
    gw.chat(_hosted(gw, {"model": OPUS, "thinking": "low"}), "sys", [{"role": "person", "body": "hi"}], [], level="high")
    gw.answer(_hosted(gw, {"model": OPUS}), CTX)  # unsaid: the model's own
    monkeypatch.setattr(gw.backends["anthropic"], "effort", "high")  # NOVA_MODEL_EFFORT, as the server read it
    gw.chat(_hosted(gw, {"model": OPUS}), "sys", [{"role": "person", "body": "hi"}], [])
    gw.answer(_hosted(gw, {"model": OPUS, "thinking": "low"}), CTX)
    gw.chat(_hosted(gw, {"model": OPUS, "thinking": "high"}), "sys", [{"role": "person", "body": "hi"}], [], level="max")
    assert [b["output_config"]["effort"] for b in bodies] == ["low", "low", "high", "medium", "high", "low", "max"]
    assert told[0]["thinking"] == "low" and told[0]["spec"] == OPUS  # the track is told the level it was sent at


def test_ollama_is_told_to_think_at_medium_and_high_and_not_at_low_and_unsaid_as_before(monkeypatch):
    gw, bodies = ModelGateway(None), []

    def chat(body, thinking):
        bodies.append(body)
        return {"message": {"content": ANSWER if "format" in body else "Hello."}}
    monkeypatch.setattr(gw.backends["ollama"], "_chat", chat)
    agent = lambda level: {"id": "a", "name": "A", "profile": {"model": "ollama/qwen3.5:4b",  # noqa: E731
                                                                **({"thinking": level} if level else {})}}
    for level in ("low", "medium", "high"):
        gw.answer(agent(level), CTX)
    gw.chat(agent("medium"), "sys", [{"role": "person", "body": "hi"}], [], level="low")
    monkeypatch.delenv("OLLAMA_THINK", raising=False)
    gw.answer(agent(None), CTX)
    monkeypatch.setenv("OLLAMA_THINK", "1")
    gw.answer(agent(None), CTX)
    assert [b["think"] for b in bodies] == [False, True, True, False, False, True]


def test_litellm_is_told_no_level():
    import inspect
    src = inspect.getsource(models.LiteLLM.chat) + inspect.getsource(models.LiteLLM.__call__)
    assert "reasoning_effort" not in src and "level" in inspect.signature(models.LiteLLM.chat).parameters


# --------------------------------------------------------------------------------------------- unattended work
def _booking(hub, n=0):
    """A visit asked for and read (for the ``n``-th patient): the scheduling agent's step waits for it."""
    family = sorted({p["name"][0]["family"] for p in hub.records.search("Patient")})[n]
    run = hub.engine.start(M(hub, "jo"), "clinic-appointment-request", record=_pat(hub, family),
                           inputs={"reason": "my knee hurts when I run", "kind": "new-concern"})
    hub.engine.complete(M(hub, "noor"), item_for(hub, run, "triage"), {"outcome": "book-a-slot"})
    return run


def _reviewed(hub, mid, changes):
    """A profile change as the practice makes one: proposed by one person, approved by a second."""
    out = hub.propose_agent_profile(M(hub, "rana"), mid, changes)
    if out.get("status") != "active":
        hub.approve_agent_profile(M(hub, "dr-amara"), mid, out["version"])


@pytest.mark.parametrize("level", ["medium", None])
def test_an_agent_works_its_steps_at_its_reviewed_profile_s_level_and_unsaid_as_before(hub, level):
    seen = []

    def spy(fn):
        @functools.wraps(fn)
        def heard(ctx, *a, **kw):
            if ctx.get("agent") == "scheduling-agent":
                seen.append(ctx.get("thinking_level", "unsaid"))
            return fn(ctx, *a, **kw)
        return heard
    gw = ModelGateway(hub, standins={k: spy(f) if callable(f) else f for k, f in hub.pack.standins.items()})
    if level:
        _reviewed(hub, "scheduling-agent", {"thinking": level})
    assert hub.member("scheduling-agent")["profile"].get("thinking") == level
    _booking(hub)
    assert AgentRunner(LocalClient(hub, "scheduling-agent"), gw, quiet).work_once() >= 1
    assert seen and set(seen) == {level or "unsaid"}


def test_a_step_sent_off_the_premises_says_on_the_track_the_level_it_was_sent_at(hub, monkeypatch):
    monkeypatch.setattr(hub.pack, "models", HOSTED)
    sent = []

    class Hosted:  # stands for Claude
        external, takes = True, frozenset()

        def __call__(self, model, system, prompt, schema, ctx, pictures=(), thinking=None, **kw):
            sent.append(kw.get("level"))
            return {"answer": {}, "escalate": True, "reason": "looked", "served_by": model, "usage": {}}
    gw = ModelGateway(hub, allow_external=True)
    gw.backends["anthropic"] = Hosted()
    _reviewed(hub, "scheduling-agent", {"model": SONNET})
    _booking(hub)
    AgentRunner(LocalClient(hub, "scheduling-agent"), gw, quiet).work_once()
    _reviewed(hub, "scheduling-agent", {"thinking": "high"})
    _booking(hub, 1)
    AgentRunner(LocalClient(hub, "scheduling-agent"), gw, quiet).work_once()
    used = [e["data"] for e in hub.db.events.find({"action": "item.model_used"}, sort=[("seq", 1)])]
    assert sent == [None, "high"] and "thinking" not in used[0] and used[1]["thinking"] == "high"
    assert hub.track.verify()["ok"]


# ------------------------------------------------------------------------------------------------- the profile
def test_a_profile_s_levels_are_low_medium_high_or_max_and_its_own_is_within_its_limit(hub):
    rana = M(hub, "rana")
    for bad, says in (({"thinking": "most"}, "thinking is low, medium, high or max, or left out"),
                      ({"max_thinking": 3}, "max_thinking is low, medium, high or max, or left out"),
                      ({"thinking": "high", "max_thinking": "medium"}, r"thinking is high, above max_thinking \(medium\)")):
        with pytest.raises(Invalid, match=says):
            hub.propose_agent_profile(rana, AGENT, bad)
    # lowering the limit only lets it do less: in force at once; its own level is a change a second person approves
    assert hub.propose_agent_profile(rana, AGENT, {"max_thinking": "high"})["status"] == "active"
    assert hub.propose_agent_profile(rana, AGENT, {"max_thinking": "medium"})["status"] == "active"
    assert hub.propose_agent_profile(rana, AGENT, {"max_thinking": "high"})["status"] != "active"
    assert hub.propose_agent_profile(rana, AGENT, {"thinking": "low"})["status"] != "active"
    cur = {"max_risk": "low", "skills": [], "thinking": "low"}
    assert Hub.profile_reduction({**cur, "max_thinking": "low"}, cur)
    assert not Hub.profile_reduction({**cur, "thinking": "medium"}, cur)
    assert not Hub.profile_reduction({**cur, "thinking": None}, cur)


def test_a_pack_s_agent_levels_are_checked_when_it_loads():
    def pack(profile):
        member = {"id": "tax-agent", "kind": "agent", "profile": profile}
        return SimpleNamespace(dir=SimpleNamespace(name="acct"), all_parts=lambda: [SimpleNamespace(members=[member])])
    _check_thinking(pack({"thinking": "medium", "max_thinking": "high"}))
    _check_thinking(pack({}))
    with pytest.raises(ValueError, match="tax-agent: max_thinking is 'most'; it is low, medium, high or max"):
        _check_thinking(pack({"max_thinking": "most"}))
    with pytest.raises(ValueError, match=r"tax-agent: thinking is high, above its max_thinking \(low\)"):
        _check_thinking(pack({"thinking": "high", "max_thinking": "low"}))


def test_the_profile_page_shows_the_levels_in_plain_words_and_a_change_is_proposed(hub):
    app, rana = App(hub), token(hub, "rana")
    st, page = _get(app, f"/team/{AGENT}", rana)
    assert st == 200 and "Thinking on its work" in page and "Most thinking a person may choose in a chat" in page
    assert "A person chatting with it may choose less, never more." in page
    form = {"model": hub.member(AGENT)["profile"]["model"], "max_risk": hub.member(AGENT)["profile"]["max_risk"],
            "skills": hub.member(AGENT)["profile"]["skills"], "thinking": "medium", "max_thinking": "high"}
    st, h, _ = app.handle("POST", f"/team/{AGENT}/profile", {"authorization": f"Bearer {rana}",
                                                             "content-type": "application/x-www-form-urlencoded"},
                          _form(form))
    assert st in (200, 303)
    waiting = hub.db.agent_profile_versions.find_one({"agent_id": AGENT, "status": "proposed"})
    assert waiting["profile"]["thinking"] == "medium" and waiting["profile"]["max_thinking"] == "high"
    page = _get(app, f"/team/{AGENT}", rana)[1]
    assert "<td>Thinking on its work</td>" in page or "Thinking on its work" in page.split("proposed", 1)[-1]
    assert hub.member(AGENT)["profile"].get("thinking") is None  # not in force until a second person approves


def _form(d):
    import urllib.parse
    return urllib.parse.urlencode([(k, x) for k, v in d.items() for x in (v if isinstance(v, list) else [v])]).encode()
