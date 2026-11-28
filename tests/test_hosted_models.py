"""Models off the premises: what a pack says of them, and what the gateway shows one. Nothing leaves this machine."""
from types import SimpleNamespace

import pytest

from practicehub import models
from practicehub.pack import _check_hosted_agents, _models, hosted_for

ENTRY = {"provider": "Anthropic", "region": "outside Canada", "models": ["anthropic/claude-sonnet-5-5"],
         "agents": ["tax-agent", "documents-agent"]}


def test_a_pack_lists_which_agents_may_use_a_model_off_the_premises_and_says_where_it_goes():
    got = _models({"hosted": [ENTRY, {**ENTRY, "models": ["anthropic/claude-opus-5-5"], "agents": ["tax-agent"]}]},
                  "pack.toml")
    assert got["hosted"][0]["agents"] == ["documents-agent", "tax-agent"]
    assert hosted_for(got, "tax-agent") == {s: {"provider": "Anthropic", "region": "outside Canada"}
                                            for s in ("anthropic/claude-sonnet-5-5", "anthropic/claude-opus-5-5")}
    assert list(hosted_for(got, "documents-agent")) == ["anthropic/claude-sonnet-5-5"]
    assert hosted_for(got, "intake-agent") == {} and hosted_for({}, "tax-agent") == {} and _models(None, "x") == {}
    for bad, says in (({"local": []}, "only \\[\\[models.hosted\\]\\]"),
                      ({"hosted": [{**ENTRY, "price": 2}]}, "nothing else"),
                      ({"hosted": [{**ENTRY, "region": " "}]}, "where it reads the data"),
                      ({"hosted": [{**ENTRY, "models": []}]}, "models is a list"),
                      ({"hosted": [{**ENTRY, "models": ["claude-sonnet-5-5"]}]}, "is not a model"),
                      ({"hosted": [{**ENTRY, "models": ["openai/gpt-5"]}]}, "is not a model"),
                      ({"hosted": [{**ENTRY, "agents": [""]}]}, "agents is a list"),
                      ({"hosted": [ENTRY, ENTRY]}, "listed already, in entry 1")):
        with pytest.raises(ValueError, match=says):
            _models(bad, "pack.toml")


def test_a_pack_does_not_put_an_agent_on_a_model_off_the_premises_without_listing_it():
    def pack(listed):
        member = {"id": "tax-agent", "kind": "agent", "profile": {"model": "ollama/qwen3.5:4b",
                                                                  "vision_model": "anthropic/claude-sonnet-5-5"}}
        return SimpleNamespace(models=listed, dir=SimpleNamespace(name="acct"),
                               all_parts=lambda: [SimpleNamespace(members=[member, {"id": "kim", "kind": "person"}])])

    _check_hosted_agents(pack(_models({"hosted": [ENTRY]}, "x")))
    with pytest.raises(ValueError, match="tax-agent names anthropic/claude-sonnet-5-5 as its vision_model"):
        _check_hosted_agents(pack({}))


def test_a_model_is_shown_only_the_files_it_takes_and_no_more_than_it_can_be_sent(monkeypatch):
    """The vision model is shown the pictures and PDFs it takes, up to MAX_SHOWN bytes in all; a picture past that,
    or one it does not take, is one it is told it cannot see; a PDF it does not take is left to its words."""
    seen = {}

    class Eyes:
        external, takes = False, models.PICTURE_TYPES

        def __call__(self, model, system, prompt, schema, ctx, pictures=(), thinking=None):
            seen.update(model=model, prompt=prompt, shown=[p["name"] for p in pictures])
            return {"answer": {}, "escalate": True, "reason": "looked"}

    gw = models.ModelGateway(None)
    gw.backends["ollama"] = Eyes()
    agent = {"id": "a", "name": "A", "profile": {"model": "ollama/words", "vision_model": "ollama/eyes"}}
    ctx = {"run": {"title": "Look at a letter"}, "step": {"id": "look", "title": "Look", "kind": "task", "risk": "low"},
           "fields": [], "schema": {"type": "object", "properties": {}}}
    files = [{"name": "a.png", "contentType": "image/png", "data": b"a" * 60},
             {"name": "b.pdf", "contentType": "application/pdf", "data": b"%PDF" + b"b" * 10},
             {"name": "c.heic", "contentType": "image/heic", "data": b"c" * 10},
             {"name": "d.jpg", "contentType": "image/jpeg", "data": b"d" * 50},
             {"name": "e.webp", "contentType": "image/webp", "data": b"e" * 40}]
    monkeypatch.setattr(models, "MAX_SHOWN", 100)
    gw.answer(agent, ctx, pictures=files)
    assert seen["model"] == "eyes" and seen["shown"] == ["a.png", "e.webp"]  # d.jpg would pass 100 bytes
    assert "c.heic (image/heic)" in seen["prompt"] and "d.jpg (image/jpeg)" in seen["prompt"]
    assert "b.pdf" not in seen["prompt"]  # its words are the step's, in the context
    Eyes.takes = models.PICTURE_TYPES | {models.DOCUMENT_TYPE}
    gw.answer(agent, ctx, pictures=files)
    assert seen["shown"] == ["a.png", "b.pdf"]
    assert "You are shown 2 files with this step" in seen["prompt"] and "page by page" in seen["prompt"]
