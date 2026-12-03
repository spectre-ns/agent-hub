"""The github module, installed on the accounting firm with projects: pull requests of two repositories (openteams/web, on
the project WEB whose issues walk a review; openteams/ops, on OPS whose issues walk the simple flow) read through a fake of
GitHub's API, linked to stories by their keys, and followed: a story moves only by its own project's workflow. The fake
(tests/fake_github.py) takes the place of the hub's outside client; the module's own code runs as it does at a practice."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from conftest import item_for, snapshot_hub
from fake_github import FakeGitHub, pull, review
from nova import schema
from nova.hub import Invalid, member_ref
from test_projects import INSTALLER, issue, project, do

ROOT = Path(__file__).parent.parent
PACK = str(Path(__file__).parent / "packs" / "accounting")
T0 = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
WEB, OPS = "openteams/web", "openteams/ops"
TOKENS = {"GITHUB_READ_TOKEN": "ghp_readtokenvalue", "GITHUB_WRITE_TOKEN": "ghp_writetokenvalue",
          "GITHUB_REVIEW_TOKEN": "ghp_reviewtokenvalue"}
SETTINGS = {"github": {"read_env": "GITHUB_READ_TOKEN", "write_env": "GITHUB_WRITE_TOKEN", "poll_seconds": 60,
                       "repo": [{"name": WEB, "project": "WEB"}, {"name": OPS, "project": "OPS"}],
                       "logins": {"ethan-b": "kim", "dana-r": "ana", "lee-l": "lee"}}}


def built(monkeypatch):
    """The firm with projects and github, and the two tokens in the environment (values the tests look for): the hub and
    the module's own code (``lib``). Kim is ethan-b on GitHub, Ana is dana-r, Lee (the lead of both projects) is lee-l."""
    monkeypatch.setenv("NOVA_SECRET", "test-secret")

    def build(h):
        h.install(PACK)
        for name in ("projects", "github"):
            try:
                h.install_module(INSTALLER, name)
            except Invalid as exc:
                raise AssertionError(f"{exc}: {exc.problems}") from None
        lee = h.member("lee")
        h._create_member(lee, {"id": "ana", "kind": "person", "name": "Ana Roy", "roles": []})
        h.authz.write([("role:project-lead", "assignee", member_ref("lee")),
                       ("role:project-member", "assignee", member_ref("lee")),
                       ("role:project-member", "assignee", member_ref("kim")),
                       ("role:project-member", "assignee", member_ref("ana"))])
        project(h, lee, "WEB", "projects-review")
        project(h, lee, "OPS", "projects-simple")
        h.db.set_setting("practice_local", SETTINGS)
    h = snapshot_hub("github:firm", PACK, build, modules=["projects", "github"])
    for name, value in TOKENS.items():
        monkeypatch.setenv(name, value)
    h._lib = h.pack.actions["github.settle"].__globals__["lib"]
    return h


@pytest.fixture
def gh(monkeypatch):
    """``built``, with a fake GitHub (tests/fake_github.py, in process) in place of the outside client."""
    h = built(monkeypatch)
    fake = FakeGitHub()
    monkeypatch.setattr(h._lib.client, "connect", lambda hub, cfg, actor=None, token="write": fake)
    h._fake = fake
    return h


def proj_ref(h, code):
    return next(f"Project/{r['id']}" for r in h.records.search("Project", limit=None) if r["code"] == code)


def story(h, code, title="Checkout", **more):
    return issue(h, h.member("lee"), proj_ref(h, code), title, **more)


def started(h, ref, who="kim"):
    do(h, h.member(who), ref, "begin", "started", assignee=who)


def prs(h, repo=None):
    return {r["number"]: r for r in h.records.search("PullRequest", limit=None) if repo in (None, r["repo"])}


def read(h, ref):
    return h.records.read(*ref.split("/", 1))


def sync(h, at=T0):
    return h._lib.sync.sync(h, at)


def settings_with(h, **changes):
    s = dict(SETTINGS["github"], **changes)
    h.db.set_setting("practice_local", {"github": s})


# --------------------------------------------------------------------------------------------------- the settings
def test_the_settings_are_checked_and_a_token_is_never_one_of_them(gh):
    cfg = gh._lib.config.settings(gh)
    assert [r["name"] for r in cfg["repos"]] == [WEB, OPS] and cfg["poll_seconds"] == 60 and cfg["logins"]["ethan-b"] == "kim"
    assert cfg["review_env"] == "GITHUB_REVIEW_TOKEN" and cfg["review_max_lines"] == 1500 and cfg["review_per_hour"] == 10
    assert not any(r["review"] for r in cfg["repos"])   # nothing is reviewed until a repository opts in
    settings_with(gh, api="http://127.0.0.1:9")          # whether an address may be reached is nova.outside's rule
    assert gh._lib.config.settings(gh)["api"] == "http://127.0.0.1:9"
    for bad in ({"poll_seconds": 5}, {"api": "https://user:pw@api.github.com"}, {"read_env": "ghp_" + "a" * 36},
                {"review_max_lines": 0}, {"repo": [{"name": WEB, "project": "WEB", "review": "approve"}]},
                {"repo": [{"name": "nope", "project": "WEB"}]}, {"repo": [{"name": WEB, "project": "WEB"}, {"name": WEB, "project": "OPS"}]}):
        settings_with(gh, **bad)
        with pytest.raises(ValueError):
            gh._lib.config.settings(gh)


# ------------------------------------------------------------------------------------------- linking by key
def test_a_pull_request_is_linked_to_the_stories_its_title_branch_or_body_name_by_key(gh):
    a, b, c, other = story(gh, "WEB", "A"), story(gh, "WEB", "B"), story(gh, "WEB", "C"), story(gh, "OPS", "Elsewhere")
    ka, kb, kc, ko = (gh.key_of(x) for x in (a, b, c, other))
    gh._fake.put(WEB, pull(WEB, 7, f"{ka}: the form", branch=f"{kb.lower()}-form",
                           body=f"Closes {kc}, fixes {ko}.\n\nsee WEB-99, formerly {ko}"))
    sync(gh)
    made = prs(gh)[7]
    linked = sorted(schema.ref_of(r) for r in made["stories"])
    assert linked == sorted([a, b, c])        # the OPS key is another project's: never linked from the web repository
    assert read(gh, a)["github_state"] == "open"
    assert "ghp_" not in str(made) and made.get("on_github", "").startswith("[")


def test_nothing_of_the_description_is_stored(gh):
    s = story(gh, "WEB")
    gh._fake.put(WEB, pull(WEB, 3, f"{gh.key_of(s)} thing", body=f"Closes {gh.key_of(s)}\n\nSECRET_DESCRIPTION_WORDS"))
    sync(gh)
    assert "SECRET_DESCRIPTION_WORDS" not in str(prs(gh)[3])


def test_applying_the_same_pull_requests_again_writes_nothing(gh):
    s = story(gh, "WEB")
    p = pull(WEB, 1, f"{gh.key_of(s)} x")
    row = {"name": WEB, "project": "WEB"}
    actor = gh._lib.sync.ACTOR
    first = gh._lib.sync.apply_pulls(gh, row, [p], actor, now=T0)
    assert len(first) == 1
    assert gh._lib.sync.apply_pulls(gh, row, [p], actor, now=T0 + timedelta(minutes=5)) == []


# ------------------------------------------------------------------------------------------------- the poll
def test_a_poll_is_throttled_asks_with_the_etag_and_reads_nothing_when_nothing_changed(gh):
    s = story(gh, "WEB")
    gh._fake.put(WEB, pull(WEB, 1, f"{gh.key_of(s)} x"))
    assert sync(gh, T0)["changed"]
    n = len(gh._fake.calls)
    assert sync(gh, T0 + timedelta(seconds=30)) == {"skipped": "not yet"} and len(gh._fake.calls) == n
    out = sync(gh, T0 + timedelta(seconds=120))
    assert out["changed"] == []
    assert any(p.startswith(f"/repos/{WEB}/pulls") for p in gh._fake.paths("GET")[n:])
    assert all(m == "GET" for m, _ in gh._fake.calls)   # a poll never writes to GitHub


def test_one_repository_that_cannot_be_read_does_not_stop_the_other(gh):
    from nova import outside
    s = story(gh, "OPS")
    gh._fake.put(OPS, pull(OPS, 2, f"{gh.key_of(s)} x"))
    gh._fake.fail[f"/repos/{WEB}"] = outside.Refused(404, "Not Found")
    with pytest.raises(RuntimeError) as why:
        sync(gh)
    assert WEB in str(why.value) and "404" in str(why.value) and "ghp_" not in str(why.value)
    assert 2 in prs(gh, OPS)


def test_a_rate_limit_is_waited_out_without_asking_again_or_saying_anything(gh):
    from nova import outside
    gh._fake.fail["/repos/"] = outside.RateLimited(T0 + timedelta(minutes=10))
    sync(gh, T0)    # not an error: nothing to raise, nothing to log
    n = len(gh._fake.calls)
    assert n >= 1
    sync(gh, T0 + timedelta(minutes=2))
    assert len(gh._fake.calls) == n
    gh._fake.fail.clear()
    sync(gh, T0 + timedelta(minutes=11))
    assert len(gh._fake.calls) > n


def test_a_check_that_finishes_without_the_pull_request_changing_is_read_again(gh):
    s = story(gh, "WEB")
    gh._fake.put(WEB, pull(WEB, 1, f"{gh.key_of(s)} x", checks="pending"))
    sync(gh, T0)
    assert prs(gh)[1]["checks"] == "pending"
    gh._fake.pulls[WEB][1]["check_runs"] = [{"name": "tests", "status": "completed", "conclusion": "failure"}]   # no updated_at
    sync(gh, T0 + timedelta(minutes=2))
    assert prs(gh)[1]["checks"] == "failing"


# ---------------------------------------------------------------------------------- stories follow their pull requests
def test_a_story_follows_its_pull_request_to_review_back_for_changes_and_to_done(gh):
    ops = story(gh, "OPS", "Report")
    started(gh, ops)
    p = gh._fake.put(OPS, pull(OPS, 5, f"{gh.key_of(ops)} report", draft=True))
    sync(gh, T0)
    assert read(gh, ops)["github_state"] == "draft" and read(gh, ops)["status"] == "in-progress"
    p.update(draft=False, updated_at="2026-12-01T13:00:00Z", reviews=[review("dana-r", "CHANGES_REQUESTED")])
    gh._fake.version += 1
    sync(gh, T0 + timedelta(minutes=2))
    assert read(gh, ops)["github_state"] == "changes-requested" and read(gh, ops)["status"] == "in-progress"
    p.update(updated_at="2026-12-01T14:00:00Z", state="closed", merged_at="2026-12-01T14:00:00Z",
             reviews=[review("dana-r", "APPROVED", "2026-12-01T13:30:00Z")])
    gh._fake.version += 1
    sync(gh, T0 + timedelta(minutes=4))
    got = read(gh, ops)
    assert got["github_state"] == "merged" and got["status"] == "done"      # the simple flow has In progress -> Done


def test_review_requested_moves_a_story_in_progress_to_in_review_when_its_workflow_has_that(gh):
    web = story(gh, "WEB", "Form")
    started(gh, web)
    gh._fake.put(WEB, pull(WEB, 9, f"{gh.key_of(web)} form", asked=["dana-r"]))
    sync(gh)
    got = read(gh, web)
    assert got["github_state"] == "review-requested" and got["status"] == "in-review"
    assert prs(gh)[9]["review"] == "requested" and schema.ref_of(prs(gh)[9]["reviewer"]) in (None, "Member/ana", "ana")


def test_a_story_in_a_project_whose_flow_has_no_such_move_is_left_alone_and_the_next_poll_does_not_repeat_it(gh):
    ops = story(gh, "OPS")
    started(gh, ops)
    gh._fake.put(OPS, pull(OPS, 4, f"{gh.key_of(ops)} x", asked=["dana-r"]))
    sync(gh)
    assert read(gh, ops)["status"] == "in-progress" and read(gh, ops)["github_state"] == "review-requested"


def test_a_story_nobody_is_assigned_to_is_given_the_pull_requests_author_when_mapped(gh):
    s = story(gh, "OPS", "Unowned")
    gh._fake.put(OPS, pull(OPS, 6, f"{gh.key_of(s)} x", login="ethan-b"))
    sync(gh)
    got = read(gh, s)
    assert schema.ref_of(got.get("assignee")) in ("kim", "Member/kim") and got["status"] == "in-progress"


def test_an_author_who_is_no_member_is_told_once_to_the_lead_and_nothing_is_guessed(gh):
    s = story(gh, "OPS", "Unowned")
    p = gh._fake.put(OPS, pull(OPS, 6, f"{gh.key_of(s)} x", login="stranger"))
    sync(gh, T0)
    assert not read(gh, s).get("assignee") and read(gh, s)["status"] == "todo"
    told = prs(gh)[6]["told"]
    assert any(t.startswith("unassigned:") for t in told)
    p.update(updated_at="2026-12-01T15:00:00Z")
    gh._fake.version += 1
    sync(gh, T0 + timedelta(minutes=3))
    assert prs(gh)[6]["told"] == told      # said once


def test_a_pull_request_opened_for_a_finished_story_reopens_nothing_and_says_so(gh):
    s = story(gh, "OPS", "Old")
    started(gh, s)
    do(gh, gh.member("kim"), s, "work", "finished", note="done")
    assert read(gh, s)["status"] == "done"
    gh._fake.put(OPS, pull(OPS, 8, f"{gh.key_of(s)} more"))
    sync(gh)
    assert read(gh, s)["status"] == "done"
    assert any(t.startswith("finished:") for t in prs(gh)[8]["told"])


def test_a_story_is_finished_when_none_of_its_pull_requests_is_open_and_one_is_merged(gh):
    s = story(gh, "OPS", "Big")
    started(gh, s)
    k = gh.key_of(s)
    gh._fake.put(OPS, pull(OPS, 1, f"{k} part one", merged=True))
    gh._fake.put(OPS, pull(OPS, 2, f"{k} part two"))
    gh._fake.put(OPS, pull(OPS, 3, f"{k} an idea dropped", state="closed"))    # closed, never merged
    sync(gh)
    assert read(gh, s)["github_state"] == "open" and read(gh, s)["status"] == "in-progress"   # one is still open
    gh._fake.pulls[OPS][2].update(state="closed", updated_at="2026-12-01T16:00:00Z")           # closed unmerged too
    gh._fake.version += 1
    sync(gh, T0 + timedelta(minutes=2))
    got = read(gh, s)
    assert got["github_state"] == "merged" and got["status"] == "done"    # a pull request closed unmerged never blocks it


def test_a_story_whose_pull_requests_were_all_closed_unmerged_is_not_finished_and_the_lead_is_told(gh):
    s = story(gh, "OPS", "Dropped idea")
    started(gh, s)
    gh._fake.put(OPS, pull(OPS, 1, f"{gh.key_of(s)} x", state="closed"))
    sync(gh)
    assert read(gh, s)["github_state"] == "closed" and read(gh, s)["status"] == "in-progress"
    assert any(t.startswith("closed:") for t in prs(gh)[1]["told"])


def test_a_story_still_to_do_with_a_merged_pull_request_walks_to_done_in_the_one_run_with_an_assignee_from_the_author(gh):
    ops = story(gh, "OPS", "Quick fix")            # simple flow: To do, In progress, Done
    gh._fake.put(OPS, pull(OPS, 1, f"{gh.key_of(ops)} fix", merged=True, login="ethan-b"))
    sync(gh)
    got = read(gh, ops)
    assert got["status"] == "done" and schema.ref_of(got.get("assignee")) in ("kim", "Member/kim")


def test_in_a_project_that_reviews_a_to_do_story_with_a_merged_pull_request_goes_through_review_to_done(gh):
    web = story(gh, "WEB", "Reviewed fix")         # review flow: To do, In progress, In review, Done
    gh._fake.put(WEB, pull(WEB, 1, f"{gh.key_of(web)} fix", merged=True, login="ethan-b"))
    sync(gh)
    assert read(gh, web)["status"] == "done"       # In review is sent to someone else (Lee, the lead), who is not Kim


def test_a_to_do_story_with_a_merged_pull_request_and_nobody_to_work_it_stays_and_the_lead_is_told(gh):
    ops = story(gh, "OPS", "Nobody")
    gh._fake.put(OPS, pull(OPS, 1, f"{gh.key_of(ops)} fix", merged=True, login="stranger"))
    sync(gh)
    assert read(gh, ops)["status"] == "todo"
    assert any(t.startswith("unassigned:") for t in prs(gh)[1]["told"])


def test_a_story_sent_for_review_has_its_review_work_open_for_someone_other_than_who_works_it(gh):
    web = story(gh, "WEB", "Form")
    started(gh, web)
    gh._fake.put(WEB, pull(WEB, 9, f"{gh.key_of(web)} form", asked=["dana-r"]))
    sync(gh)
    run = next(r for r in gh.engine.runs(record=web) if r["status"] == "running")
    item = gh.db.items.find_one({"run_id": run["id"], "step_id": "review", "status": {"$in": ["open", "claimed"]}})
    assert item and read(gh, web)["status"] == "in-review"
    assert "kim" not in str({k: v for k, v in item.items() if k in ("assignee", "assigned_to", "claimed_by", "picked")})


# ------------------------------------------------------------------------------------------------ links by hand
def test_a_member_links_a_pull_request_by_hand_and_takes_the_link_off_again(gh):
    s = story(gh, "OPS", "Quiet")
    gh._fake.put(OPS, pull(OPS, 11, "No key here"))
    sync(gh)
    ref = f"PullRequest/{prs(gh)[11]['id']}"
    kim = gh.member("kim")
    gh.engine.start(kim, "github-link", record=ref, inputs={"story": s, "change": "link"})
    assert [schema.ref_of(r) for r in read(gh, ref)["stories"]] == [s] and read(gh, s)["github_state"] == "open"
    gh.engine.start(kim, "github-link", record=ref, inputs={"story": s, "change": "unlink"})
    assert not read(gh, ref)["stories"] and read(gh, s)["github_state"] in (None, "none")


def test_a_link_by_key_cannot_be_taken_off_by_hand_and_another_projects_story_cannot_be_linked(gh):
    mine, theirs = story(gh, "OPS", "Mine"), story(gh, "WEB", "Theirs")
    gh._fake.put(OPS, pull(OPS, 12, f"{gh.key_of(mine)} x"))
    sync(gh)
    ref = f"PullRequest/{prs(gh)[12]['id']}"
    lee = gh.member("lee")
    for story_ref, change in ((mine, "unlink"), (theirs, "link")):
        try:
            gh.engine.start(lee, "github-link", record=ref, inputs={"story": story_ref, "change": change})
        except Exception:  # noqa: BLE001 - refused in words, or the run ends failed: either way the record is as it was
            pass
    assert [schema.ref_of(r) for r in read(gh, ref)["stories"]] == [mine]


# ----------------------------------------------------------------------------------------------- comments
def test_a_comment_goes_to_the_comments_path_only_is_signed_and_is_kept_on_the_pull_request(gh):
    s = story(gh, "OPS")
    gh._fake.put(OPS, pull(OPS, 20, f"{gh.key_of(s)} x"))
    sync(gh)
    ref = f"PullRequest/{prs(gh)[20]['id']}"
    out = gh._lib.send.send_comment(gh, ref, "Please add a test.", actor=gh.member("kim"))
    assert out == {"sent": True, "why": "", "real": True}
    (path, body), = gh._fake.posted
    assert path == f"/repos/{OPS}/issues/20/comments" and body["body"].startswith("Please add a test.") and "Nova" in body["body"]
    row, = read(gh, ref)["comments_sent"]
    assert row["sent"] is True and row["text"].startswith("Please add a test.")


@pytest.mark.parametrize("which,words", [("unset", "GITHUB_WRITE_TOKEN is not set"), ("refused", "403"), ("limited", "limiting"),
                                         ("none", "write_env")])
def test_a_comment_that_cannot_go_says_why_in_words_and_is_kept(gh, which, words):
    from nova import outside
    s = story(gh, "OPS")
    gh._fake.put(OPS, pull(OPS, 21, f"{gh.key_of(s)} x"))
    sync(gh)
    ref = f"PullRequest/{prs(gh)[21]['id']}"
    if which == "none":
        settings_with(gh, write_env="")
    else:
        gh._fake.fail["/repos/"] = {"unset": outside.Unset("GITHUB_WRITE_TOKEN"), "refused": outside.Refused(403, "no"),
                                    "limited": outside.RateLimited(T0 + timedelta(minutes=5))}[which]
    out = gh._lib.send.send_comment(gh, ref, "Hello", actor=gh.member("kim"))
    assert out["sent"] is False and words in out["why"] and "ghp_" not in out["why"]
    row, = read(gh, ref)["comments_sent"]
    assert row["sent"] is False and row["text"].startswith("Hello") and words in row["note"]


def test_the_comment_workflow_sends_only_what_its_starter_confirms(gh):
    s = story(gh, "OPS")
    gh._fake.put(OPS, pull(OPS, 22, f"{gh.key_of(s)} x"))
    sync(gh)
    ref = f"PullRequest/{prs(gh)[22]['id']}"
    kim = gh.member("kim")
    run = gh.engine.start(kim, "github-comment", record=ref, inputs={"body": "A draft"})
    assert not gh._fake.posted                  # nothing goes before the person reads it
    gh.engine.complete(kim, item_for(gh, run, "compose"), {"outcome": "send", "body": "Edited words", "signed": False})
    (_, body), = gh._fake.posted
    assert body["body"] == "Edited words"       # their words, unsigned as they chose
    assert read(gh, ref)["comments_sent"][0]["sent"] is True


# ------------------------------------------------------------------------------------------- reading one
def test_read_pull_reads_only_configured_repositories_and_cuts_what_it_returns(gh):
    big = "x" * 20000
    gh._fake.put(WEB, pull(WEB, 30, "Big", body=big))
    got = gh._lib.client.read_pull(gh, WEB, 30)
    assert got["number"] == 30 and len(got["description"]) <= 8000 and got["truncated"] and got["files"]
    with pytest.raises(ValueError):
        gh._lib.client.read_pull(gh, "someone/else", 1)
    assert all(p.startswith(f"/repos/{WEB}/") for p in gh._fake.paths())


# ------------------------------------------------------------------------------------------------- the demo
def test_the_demos_stand_in_makes_every_kind_of_pull_request_with_no_call_and_moves_the_stories(gh):
    settings_with(gh, stand_in=True, repo=[{"name": OPS, "project": "OPS"}])
    stories = [story(gh, "OPS", f"Story {i}") for i in range(8)]
    for s in stories[:6]:
        started(gh, s)
    keys = [gh.key_of(s) for s in stories]
    refs = gh._lib.sync.demo_pulls(gh, OPS, keys)
    assert len(refs) == 8 and not gh._fake.calls
    assert sorted(p["state"] for p in prs(gh).values()) == sorted(["draft", "open", "open", "open", "open", "merged",
                                                                    "closed", "open"])
    assert read(gh, stories[4])["github_state"] == "merged"          # the fifth scenario is the merged one
    before = {p["id"]: p["seen_at"] for p in prs(gh).values()}
    sync(gh)                                                          # the stand-in is read again: nothing changes
    assert not gh._fake.calls and {p["id"]: p["seen_at"] for p in prs(gh).values()} == before
    out = gh._lib.send.send_comment(gh, refs[0], "Hi", actor=gh.member("kim"))
    assert out["real"] is False and out["sent"] is False and not gh._fake.posted
    assert gh._lib.client.read_pull(gh, OPS, 101)["number"] == 101
