"""The github module through the real outside client: ``hub.outside`` (nova/outside.py) speaking HTTP to a fake GitHub on
127.0.0.1 (tests/fake_github.py ``HttpGitHub``), reached only through the test hook ``mcp_client._allow_for_tests``. What
this holds that the in-process fake cannot: the right token on the right call and no other, ETags and 304 as the wire
has them, a 403 and a rate limit as the client words them, and the track's note of each call."""

import json
from datetime import timedelta

import pytest

from fake_github import HttpGitHub, pull
from nova import mcp_client
from test_github import (OPS, T0, TOKENS, WEB, built, prs, read, settings_with, story, started,  # noqa: F401 - fixtures
                         sync)


@pytest.fixture
def wire(monkeypatch):
    """The firm with github, whose API address is the fake GitHub on 127.0.0.1, and the real outside client."""
    h = built(monkeypatch)
    srv = HttpGitHub()
    settings_with(h, api=srv.url)
    with mcp_client._allow_for_tests(srv.netloc):
        h._srv = srv
        yield h
    srv.close()


def calls(h, srv, method=None):
    return [x for x in srv.hits if method in (None, x["method"])]


def test_one_poll_end_to_end_reads_with_the_read_token_alone_and_links_the_story(wire):
    s = story(wire, "OPS", "Report")
    started(wire, s)
    wire._srv.put(OPS, pull(OPS, 5, f"{wire.key_of(s)} report", asked=["dana-r"]))
    out = sync(wire)
    assert out["changed"] and prs(wire)[5]["review"] == "requested"
    assert read(wire, s)["github_state"] == "review-requested"
    hits = calls(wire, wire._srv)
    assert hits and all(x["method"] == "GET" for x in hits)
    assert {x["authorization"] for x in hits} == {f"Bearer {TOKENS['GITHUB_READ_TOKEN']}"}   # the read token, no other
    assert any(x["path"] == f"/repos/{OPS}/pulls" and x["query"].get("state") == "all" for x in hits)
    assert any(x["path"].endswith("/reviews") for x in hits) and any(x["path"].endswith("/check-runs") for x in hits)
    noted = wire.db.get_setting("github_sync", {})
    assert TOKENS["GITHUB_READ_TOKEN"] not in str(noted) and TOKENS["GITHUB_READ_TOKEN"] not in str(prs(wire))


def test_the_second_poll_sends_the_etag_and_a_304_reads_nothing_more(wire):
    s = story(wire, "OPS")
    wire._srv.put(OPS, pull(OPS, 1, f"{wire.key_of(s)} x"))
    sync(wire, T0)
    before = len(wire._srv.hits)
    out = sync(wire, T0 + timedelta(minutes=3))
    assert out["changed"] == []
    new = wire._srv.hits[before:]
    first = [x for x in new if x["path"] == f"/repos/{OPS}/pulls"]
    assert first and first[0]["if_none_match"].startswith('W/"')            # asked with the last answer's ETag
    assert not any(x["path"].endswith("/reviews") for x in new)               # and 304 meant: nothing else was read
    assert wire.db.get_setting("github_sync", {})["repos"]


def test_a_403_is_said_in_words_naming_the_repository_and_never_the_token(wire):
    wire._srv.answer[f"/repos/{WEB}/"] = (403, {"X-RateLimit-Remaining": "4999"}, {"message": "Resource not accessible"})
    with pytest.raises(RuntimeError) as why:
        sync(wire)
    words = str(why.value)
    assert WEB in words and "403" in words and TOKENS["GITHUB_READ_TOKEN"] not in words


def test_a_rate_limit_waits_without_asking_again_until_it_ends(wire):
    reset = str(int((T0 + timedelta(minutes=10)).timestamp()))
    wire._srv.answer["/repos/"] = (403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": reset}, {"message": "rate"})
    sync(wire, T0)                       # nothing raised: a limit is waited out, not an error
    n = len(wire._srv.hits)
    assert n >= 1
    sync(wire, T0 + timedelta(minutes=2))
    assert len(wire._srv.hits) == n      # inside the wait nothing is asked
    wire._srv.answer.clear()
    sync(wire, T0 + timedelta(minutes=11))
    assert len(wire._srv.hits) > n       # and after it, it is


def test_a_comment_goes_with_the_write_token_to_the_comments_address_alone(wire):
    s = story(wire, "OPS")
    wire._srv.put(OPS, pull(OPS, 8, f"{wire.key_of(s)} x"))
    sync(wire)
    ref = f"GitHubPullRequest/{prs(wire)[8]['id']}"
    out = wire._lib.send.send_comment(wire, ref, "Please add a test.", actor=wire.member("kim"))
    assert out["sent"] is True
    posts = calls(wire, wire._srv, "POST")
    assert [x["path"] for x in posts] == [f"/repos/{OPS}/issues/8/comments"]
    assert posts[0]["authorization"] == f"Bearer {TOKENS['GITHUB_WRITE_TOKEN']}"
    gets = calls(wire, wire._srv, "GET")
    assert all(x["authorization"] == f"Bearer {TOKENS['GITHUB_READ_TOKEN']}" for x in gets)


def test_a_comment_with_no_write_token_set_sends_nothing_and_says_which_variable(wire, monkeypatch):
    s = story(wire, "OPS")
    wire._srv.put(OPS, pull(OPS, 8, f"{wire.key_of(s)} x"))
    sync(wire)
    monkeypatch.delenv("GITHUB_WRITE_TOKEN")
    ref = f"GitHubPullRequest/{prs(wire)[8]['id']}"
    out = wire._lib.send.send_comment(wire, ref, "Hello", actor=wire.member("kim"))
    assert out["sent"] is False and "GITHUB_WRITE_TOKEN" in out["why"]
    assert not calls(wire, wire._srv, "POST")


def test_every_call_is_on_the_track_without_a_token_or_a_body(wire):
    s = story(wire, "OPS")
    wire._srv.put(OPS, pull(OPS, 8, f"{wire.key_of(s)} x"))
    sync(wire)
    ref = f"GitHubPullRequest/{prs(wire)[8]['id']}"
    wire._lib.send.send_comment(wire, ref, "A secret-ish remark", actor=wire.member("kim"))
    rows = list(wire.db.events.find({"action": "outside.called"}, sort="seq"))
    assert rows and {r["data"]["service"] for r in rows} == {"github"} and "POST" in {r["data"]["method"] for r in rows}
    everything = json.dumps(list(wire.db.events.find({})), default=str)
    assert TOKENS["GITHUB_READ_TOKEN"] not in everything and TOKENS["GITHUB_WRITE_TOKEN"] not in everything
    assert "A secret-ish remark" not in str(rows)     # the call's note holds no body
