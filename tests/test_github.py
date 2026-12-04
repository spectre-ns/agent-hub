"""The github module, installed on the accounting firm with projects: pull requests of two repositories (openteams/web, on
the project WEB whose issues walk a review; openteams/ops, on OPS whose issues walk the simple flow) read through a fake of
GitHub's API, linked to stories by their keys, and followed: a story moves only by its own project's workflow. The fake
(tests/fake_github.py) takes the place of the hub's outside client; the module's own code runs as it does at a practice."""

import json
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


def notes(h, who="lee"):
    """The open notices a member has, newest last, as their words."""
    return [i["title"] for i in h.db.items.find({"kind": "notice", "assignee": who, "status": "open"}, sort="created_at")]


def assignee_of(rec):
    """A story's assignee as a member id (a plain id or a reference to the member)."""
    got = rec.get("assignee")
    return str(schema.ref_of(got) or got or "").removeprefix("Member/").removeprefix("member:") or None


def result_of(h, run, step):
    """What an action step of a run answered (the track's ``action.ran``)."""
    return next(e["data"]["output"] for e in h.db.events.find({"run_id": run["id"], "action": "action.ran"})
                if e["data"]["step"] == step)


def readers(h, *names):
    """Whoever is given github-reader (a person who reads the pull requests: the comment on one is read as the pull request is)."""
    h.authz.write([("role:github-reader", "assignee", member_ref(n)) for n in names])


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
    opted = [{"name": WEB, "project": "WEB", "review": "comment"}]   # the review agent's token is its own (finding 19)
    for same in ("GITHUB_READ_TOKEN", "GITHUB_WRITE_TOKEN"):
        settings_with(gh, review_env=same, repo=opted)
        with pytest.raises(ValueError, match="review_env"):
            gh._lib.config.settings(gh)
    for key in ("review_max_lines", "review_max_files", "review_per_hour", "poll_seconds"):
        settings_with(gh, **{key: 0})   # zero is no number from 1 (or 30), not "left out"
        with pytest.raises(ValueError, match=key):
            gh._lib.config.settings(gh)


def test_a_mistake_in_the_table_is_said_by_the_first_poll_naming_the_table_and_the_key(gh):
    settings_with(gh, poll_seconds=10)
    with pytest.raises(ValueError) as why:
        sync(gh)
    assert "[practice.github]" in str(why.value) and "poll_seconds" in str(why.value)
    settings_with(gh, repo=[{"name": WEB, "project": "NOPE"}])
    gh._fake.put(WEB, pull(WEB, 1, "x"))
    with pytest.raises(RuntimeError) as why:
        sync(gh)
    assert WEB in str(why.value) and "NOPE" in str(why.value) and "[[practice.github.repo]]" in str(why.value) \
        and "project" in str(why.value)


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


def test_a_value_of_false_or_zero_is_kept_when_a_pull_request_is_made_and_the_same_read_again_writes_nothing(gh):
    s = story(gh, "WEB")
    p = pull(WEB, 2, f"{gh.key_of(s)} x", size=(0, 0, 1))      # nothing added or removed; the repository is public
    row, actor = {"name": WEB, "project": "WEB"}, gh._lib.sync.ACTOR
    (ref,) = gh._lib.sync.apply_pulls(gh, row, [p], actor, now=T0)
    made = read(gh, ref)
    assert made["additions"] == 0 and made["deletions"] == 0 and made["repo_private"] is False
    before = made["seen_at"]
    assert gh._lib.sync.apply_pulls(gh, row, [p], actor, now=T0 + timedelta(minutes=5)) == []
    assert read(gh, ref)["seen_at"] == before


def test_words_from_outside_lose_every_format_character_as_well_as_the_controls(gh):
    config = gh._lib.config
    hidden = "a\u200bb\u00adc\U000E0041d\u061ce\u202ef\ufeffg\x07h\u180ei"   # zero-width, soft hyphen, tag, bidi, BOM, bell
    assert config.plain(hidden, 50) == "abcdefghi" and config.block(hidden, 50) == "abcdefghi"
    assert config.plain("one\ttwo\nthree", 50) == "one two three" and config.block("a\nb\tc", 50) == "a\nb\tc"
    assert len(config.plain("x" * 500, 200)) == 200
    s = story(gh, "WEB")
    gh._fake.put(WEB, pull(WEB, 3, f"{gh.key_of(s)} fix\U000E0041\u200b it", branch="topic\u202e-x"))
    sync(gh)
    got = prs(gh)[3]
    assert got["title"].endswith("fix it") and got["branch"] == "topic-x"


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


def follow_runs(h):
    return [r for r in h.engine.runs() if r["workflow_id"] == "github-follow"]


def test_an_unchanged_poll_starts_no_follow_and_only_a_change_the_follow_reads_starts_one(gh, monkeypatch):
    s = story(gh, "OPS", "Report")
    started(gh, s)
    gh._fake.put(OPS, pull(OPS, 9, f"{gh.key_of(s)} report"))
    sync(gh, T0)
    ref = f"PullRequest/{prs(gh)[9]['id']}"
    n = len(follow_runs(gh))
    assert n == 1
    tried = []
    real = gh._lib.sync.start_follow
    monkeypatch.setattr(gh._lib.sync, "start_follow", lambda *a, **k: tried.append(a[1]) or real(*a, **k))
    for minutes in (2, 4):                                                       # nothing changed on GitHub: nothing starts
        assert sync(gh, T0 + timedelta(minutes=minutes))["changed"] == [] and not tried
    # something changed that no story reads (its size, its wording, a review wanted, when it was last seen): written, not followed
    gh._fake.pulls[OPS][9].update(updated_at="2026-12-01T13:00:00Z", additions=77, title=f"{gh.key_of(s)} report, reworded")
    gh._fake.version += 1
    out = sync(gh, T0 + timedelta(minutes=6))
    assert out["changed"] == [ref] and not tried and len(follow_runs(gh)) == n
    assert prs(gh)[9]["title"].endswith("reworded")                                # written, though no story reads it
    # a review asked for, a new commit: the follow reads those
    gh._fake.pulls[OPS][9].update(updated_at="2026-12-01T14:00:00Z", requested_reviewers=[{"login": "dana-r"}])
    gh._fake.version += 1
    sync(gh, T0 + timedelta(minutes=8))
    assert tried == [ref] and len(follow_runs(gh)) == n + 1
    gh._fake.pulls[OPS][9].update(updated_at="2026-12-01T15:00:00Z", head={**gh._fake.pulls[OPS][9]["head"], "sha": "c" * 40})
    gh._fake.version += 1
    sync(gh, T0 + timedelta(minutes=10))
    assert tried == [ref, ref] and len(follow_runs(gh)) == n + 2


def test_under_the_stand_in_an_unchanged_poll_starts_no_follow(gh):
    settings_with(gh, stand_in=True, repo=[{"name": OPS, "project": "OPS"}])
    stories = [story(gh, "OPS", f"Story {i}") for i in range(4)]
    gh._lib.sync.demo_pulls(gh, OPS, [gh.key_of(x) for x in stories])
    n = len(follow_runs(gh))
    assert n > 0
    for minutes in (2, 4, 6):
        assert sync(gh, T0 + timedelta(hours=1, minutes=minutes)) == {"stand_in": True, "changed": []}
    assert len(follow_runs(gh)) == n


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


def test_a_story_whose_state_could_not_be_written_fails_the_follow_and_the_other_story_stays_moved(gh, monkeypatch):
    a, b = story(gh, "OPS", "Report"), story(gh, "OPS", "Export")
    started(gh, a), started(gh, b)
    real = gh._lib.rollup.settle_issue

    def refuse_b(hub, ref, actor, run_id=None):
        got = real(hub, ref, actor, run_id)
        if ref == b and run_id:   # written, then refused: its savepoint leaves nothing of it
            raise ValueError("the story is locked")
        return got
    monkeypatch.setattr(gh._lib.rollup, "settle_issue", refuse_b)
    gh._fake.put(OPS, pull(OPS, 15, f"{gh.key_of(a)} {gh.key_of(b)} both", merged=True))
    sync(gh, T0)
    assert read(gh, a)["github_state"] == "merged" and read(gh, a)["status"] == "done"     # moved, and stays moved
    assert read(gh, b).get("github_state") in (None, "none") and read(gh, b)["status"] == "in-progress"
    run = gh.engine.runs(record=f"PullRequest/{prs(gh)[15]['id']}")[-1]
    assert run["status"] != "completed"
    assert run["steps"]["settled"]["state"] == "failed" and gh.key_of(b) in run["steps"]["settled"]["error"]
    assert gh.key_of(a) not in run["steps"]["settled"]["error"]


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
    p = gh._fake.put(OPS, pull(OPS, 4, f"{gh.key_of(ops)} x", asked=["dana-r"]))
    sync(gh, T0)
    assert read(gh, ops)["status"] == "in-progress" and read(gh, ops)["github_state"] == "review-requested"
    before = (notes(gh), len(gh.engine.runs(record=f"PullRequest/{prs(gh)[4]['id']}")), prs(gh)[4].get("told"))
    p.update(updated_at="2026-12-01T15:00:00Z", requested_reviewers=[],
             reviews=[review("dana-r", "APPROVED", "2026-12-01T14:30:00Z")])   # changed again: the next poll follows
    gh._fake.version += 1
    sync(gh, T0 + timedelta(minutes=3))
    assert prs(gh)[4]["review"] == "approved"
    assert (notes(gh), len(gh.engine.runs(record=f"PullRequest/{prs(gh)[4]['id']}")) - 1, prs(gh)[4].get("told")) == before
    assert read(gh, ops)["status"] == "in-progress"


def test_a_story_nobody_is_assigned_to_is_given_the_pull_requests_author_when_mapped(gh):
    s = story(gh, "OPS", "Unowned")
    gh._fake.put(OPS, pull(OPS, 6, f"{gh.key_of(s)} x", login="ethan-b"))
    sync(gh)
    got = read(gh, s)
    assert assignee_of(got) == "kim" and got["status"] == "in-progress"


def test_an_author_who_is_no_member_is_told_once_to_the_lead_and_nothing_is_guessed(gh):
    s = story(gh, "OPS", "Unowned")
    p = gh._fake.put(OPS, pull(OPS, 6, f"{gh.key_of(s)} x", login="stranger"))
    sync(gh, T0)
    assert not read(gh, s).get("assignee") and read(gh, s)["status"] == "todo"
    told = prs(gh)[6]["told"]
    assert any(t.startswith("unassigned:") for t in told)
    (said,) = notes(gh)                    # the lead is told, in words that name the story, the pull request and the way out
    assert gh.key_of(s) in said and f"{OPS}#6" in said and "stranger" in said and "Assign someone" in said
    assert "mapped" not in said and "settings" not in said
    p.update(updated_at="2026-12-01T15:00:00Z")
    gh._fake.version += 1
    sync(gh, T0 + timedelta(minutes=3))
    assert prs(gh)[6]["told"] == told and notes(gh) == [said]      # said once


def test_a_pull_request_opened_for_a_finished_story_reopens_nothing_and_says_so(gh):
    s = story(gh, "OPS", "Old")
    started(gh, s)
    do(gh, gh.member("kim"), s, "work", "finished", note="done")
    assert read(gh, s)["status"] == "done"
    gh._fake.put(OPS, pull(OPS, 8, f"{gh.key_of(s)} more"))
    sync(gh)
    assert read(gh, s)["status"] == "done"
    assert any(t.startswith("finished:") for t in prs(gh)[8]["told"])
    (said,) = notes(gh)
    assert gh.key_of(s) in said and f"{OPS}#8" in said and "Nothing was reopened" in said
    assert f"{gh.key_of(s)} more" not in said                      # the pull request's own title is not repeated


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
    (said,) = notes(gh)
    assert gh.key_of(s) in said and f"{OPS}#1" in said and "closed without merging" in said
    assert assignee_of(read(gh, s)) == "kim"                       # nothing was taken from the story, or given to it


def test_a_story_still_to_do_with_a_merged_pull_request_walks_to_done_in_the_one_run_with_an_assignee_from_the_author(gh):
    ops = story(gh, "OPS", "Quick fix")            # simple flow: To do, In progress, Done
    gh._fake.put(OPS, pull(OPS, 1, f"{gh.key_of(ops)} fix", merged=True, login="ethan-b"))
    sync(gh)
    got = read(gh, ops)
    assert got["status"] == "done" and assignee_of(got) == "kim"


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
    (said,) = notes(gh)
    assert gh.key_of(ops) in said and f"{OPS}#1" in said and "nobody is assigned" in said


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
    run = gh.engine.start(lee, "github-link", record=ref, inputs={"story": mine, "change": "unlink"})
    assert gh.engine.run(run["id"])["status"] == "completed"           # a wrong pick ends the run: never a stuck one
    said = result_of(gh, run, "link")["summary"]
    # another project's issue is refused at the start, in words, before any work is made (the picker never offers it)
    with pytest.raises(Invalid) as refused:
        gh.engine.start(lee, "github-link", record=ref, inputs={"story": theirs, "change": "link"})
    assert any("is not of the same project as this pull request: choose an issue of its own project" in p
               for p in refused.value.problems), refused.value.problems
    assert not gh.db.runs.find_one({"workflow_id": "github-link", "ctx.input.story": theirs})
    assert [schema.ref_of(r) for r in read(gh, ref)["stories"]] == [mine]
    assert said.startswith("Not linked: ") and "by its key" in said and "GitHub" in said
    assert not [i for i in gh.db.items.find({"kind": "notice"}) if "link" in i["title"].lower()]   # no escalation for a slip
    # an unlink of what was never linked, and a pick that is no issue, are said the same way
    other = story(gh, "OPS", "Other")
    run = gh.engine.start(lee, "github-link", record=ref, inputs={"story": other, "change": "unlink"})
    assert "is not linked to" in result_of(gh, run, "link")["summary"]


def test_the_link_dialog_offers_only_issues_of_the_pull_requests_own_project(gh, ghweb):
    mine, theirs = story(gh, "OPS", "Mine here"), story(gh, "WEB", "Theirs there")
    gh._fake.put(OPS, pull(OPS, 13, "No key here"))
    sync(gh)
    ref = f"PullRequest/{prs(gh)[13]['id']}"
    from test_web import call, token
    code, page = call(ghweb, "GET", f"/start/github-link?record={ref}", token(gh, "lee"))
    assert code == 200
    picker = page.split('name="story"', 1)[1].split("</select>", 1)[0]
    assert f'value="{mine}"' in picker and f'value="{theirs}"' not in picker, picker
    # a start that names another project's issue anyway is refused, and the dialog says why (not only that it has problems)
    code, page = call(ghweb, "POST", "/start", token(gh, "lee"), form={
        "_workflow": "github-link", "_record": ref, "_fixed": "1", "story": theirs, "change": "link"})
    assert code == 422 and "is not of the same project as this pull request" in page, (code, page[:500])


def test_the_link_dialog_does_not_narrow_by_a_field_the_reader_may_not_read(gh, ghweb):
    """The start form reads the record as its reader sees it: a project the pull request's data class withholds from
    them neither narrows the issues offered nor is shown, and a reader who may read it still gets the narrowed list."""
    mine, theirs = story(gh, "OPS", "Mine here"), story(gh, "WEB", "Theirs there")
    gh._fake.put(OPS, pull(OPS, 14, "No key here"))
    sync(gh)
    ref = f"PullRequest/{prs(gh)[14]['id']}"
    from test_web import call, token
    rt = gh.record_type("PullRequest")
    field = next(f for f in rt.fields if f["name"] == "project")

    def picker():
        code, page = call(ghweb, "GET", f"/start/github-link?record={ref}", token(gh, "lee"))
        assert code == 200
        return page.split('name="story"', 1)[1].split("</select>", 1)[0]
    shown = picker()
    assert f'value="{mine}"' in shown and f'value="{theirs}"' not in shown  # as it reads it, it narrows
    field["data_class"] = "unreadable-by-anyone"  # the field is withheld from every reader of the pull request
    try:
        assert gh.can(gh.member("lee"), "reader", "data_class:unreadable-by-anyone") is False
        assert "project" not in gh.redact(gh.member("lee"), gh.records.read(*ref.split("/", 1)))
        hidden = picker()
    finally:
        field.pop("data_class")
    assert f'value="{mine}"' in hidden and f'value="{theirs}"' in hidden  # nothing narrowed it: nothing was read


# ----------------------------------------------------------------------------------------------- comments
def test_a_comment_goes_to_the_comments_path_only_is_signed_and_is_kept_on_the_pull_request(gh):
    s = story(gh, "OPS")
    gh._fake.put(OPS, pull(OPS, 20, f"{gh.key_of(s)} x"))
    sync(gh)
    ref = f"PullRequest/{prs(gh)[20]['id']}"
    out = gh._lib.send.send_comment(gh, ref, "Please add a test.", actor=gh.member("kim"))
    assert out == {"sent": True, "why": "", "real": True, "id": 1}
    (path, body), = gh._fake.posted
    assert path == f"/repos/{OPS}/issues/20/comments" and body["body"].startswith("Please add a test.") and "Nova" in body["body"]
    row, = read(gh, ref)["comments_sent"]
    assert row["sent"] is True and row["text"].startswith("Please add a test.")


@pytest.mark.parametrize("which,words", [("unset", "set GITHUB_WRITE_TOKEN"), ("refused", "403"), ("limited", "limiting"),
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
    assert out["why"].endswith(".") and out["why"][0].isupper()           # a sentence a person reads, ending where it should
    row, = read(gh, ref)["comments_sent"]
    assert row["sent"] is False and row["text"].startswith("Hello") and words in row["note"]


def test_a_comment_that_did_not_go_is_told_in_two_sentences_and_the_run_ends_as_not_sent(gh):
    from nova import outside
    s = story(gh, "OPS")
    gh._fake.put(OPS, pull(OPS, 23, f"{gh.key_of(s)} x"))
    sync(gh)
    ref = f"PullRequest/{prs(gh)[23]['id']}"
    kim = gh.member("kim")
    readers(gh, "kim")
    gh._fake.fail["/repos/"] = outside.Refused(403, "no")
    run = gh.engine.start(kim, "github-comment", record=ref, inputs={"body": "A draft"})
    gh.engine.complete(kim, item_for(gh, run, "compose"), {"outcome": "send", "body": "Please look", "signed": False})
    done = gh.engine.run(run["id"])
    assert done["status"] == "completed" and done["at"] == "kept-here"          # not the state a sent one ends in
    (said,) = [n for n in notes(gh, "kim") if n.startswith("Your comment")]
    assert said.startswith("Your comment was not sent to GitHub. ") and "(403)" in said
    assert said.endswith("Your words are kept on the pull request's page, under Comments from Nova.")
    assert ". Your words" in said and "The words" not in said                    # two sentences, not one run on
    run = gh.engine.start(kim, "github-comment", record=ref, inputs={"body": "Again"})
    gh._fake.fail.clear()
    gh.engine.complete(kim, item_for(gh, run, "compose"), {"outcome": "send", "body": "Please look", "signed": False})
    assert gh.engine.run(run["id"])["at"] == "handled"                           # sent


def test_in_a_demo_a_comment_says_so_in_plain_words_and_never_the_word_stand_in(gh):
    settings_with(gh, stand_in=True, repo=[{"name": OPS, "project": "OPS"}])
    s = story(gh, "OPS")
    (ref,) = gh._lib.sync.demo_pulls(gh, OPS, [gh.key_of(s)])
    out = gh._lib.send.send_comment(gh, ref, "Hi", actor=gh.member("kim"))
    assert out["why"] == "Not sent: GitHub is not connected here." and out["real"] is False
    assert "stand-in" not in read(gh, ref)["comments_sent"][0]["note"].lower()


def test_the_comment_workflow_sends_only_what_its_starter_confirms(gh):
    s = story(gh, "OPS")
    gh._fake.put(OPS, pull(OPS, 22, f"{gh.key_of(s)} x"))
    sync(gh)
    ref = f"PullRequest/{prs(gh)[22]['id']}"
    kim = gh.member("kim")
    readers(gh, "kim")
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
    stories = [story(gh, "OPS", f"Story {i}") for i in range(9)]    # the ninth is for a pull request from a stranger
    for s in stories[:6]:
        started(gh, s)
    keys = [gh.key_of(s) for s in stories]
    refs = gh._lib.sync.demo_pulls(gh, OPS, keys)
    assert len(refs) == 9 and not gh._fake.calls
    assert sorted(p["state"] for p in prs(gh).values()) == sorted(["draft", "open", "open", "open", "open", "merged",
                                                                    "closed", "open", "open"])
    assert read(gh, stories[4])["github_state"] == "merged"          # the fifth scenario is the merged one
    assert prs(gh)[101]["title"] == f"{keys[0]}: Story 0"           # a pull request reads like its story
    stranger = prs(gh)[109]                                           # opened by someone Nova does not know: nothing moves
    assert stranger["author_login"] == "visiting-dev" and not stranger.get("stories") and held(gh, 109) == [stories[8]]
    assert read(gh, stories[8])["status"] == "todo" and read(gh, stories[8]).get("github_state") in (None, "none")
    assert len([n for n in notes(gh) if f"{OPS}#109" in n]) == 1
    before = {p["id"]: p["seen_at"] for p in prs(gh).values()}
    follows = lambda: len([r for r in gh.engine.runs() if r["workflow_id"] == "github-follow"])   # noqa: E731
    runs = follows()
    sync(gh)                                                          # the stand-in is read again: nothing changes
    assert not gh._fake.calls and {p["id"]: p["seen_at"] for p in prs(gh).values()} == before
    assert follows() == runs                                          # not even a follow started again
    out = gh._lib.send.send_comment(gh, refs[0], "Hi", actor=gh.member("kim"))
    assert out["real"] is False and out["sent"] is False and not gh._fake.posted
    assert gh._lib.client.read_pull(gh, OPS, 101)["number"] == 101


# ----------------------------------------------------------------------- whose pull requests and reviews count
def held(h, number, repo=OPS):
    return [schema.ref_of(r) for r in prs(h, repo)[number].get("held_back") or []]


def test_a_pull_request_from_someone_nova_does_not_know_is_recorded_and_moves_no_story_and_the_lead_is_told_once(gh):
    s = story(gh, "OPS", "Mine")
    started(gh, s)
    stranger = gh._fake.put(OPS, pull(OPS, 31, f"{gh.key_of(s)} a fix", login="drive-by", association="NONE",
                                      body=f"Fixes {gh.key_of(s)}"))
    sync(gh, T0)
    got = prs(gh)[31]                                   # still a pull request Nova holds ...
    assert got["state"] == "open" and got["author_login"] == "drive-by" and not got.get("stories")
    assert held(gh, 31) == [s] and "does not know" in got["held_why"]
    assert read(gh, s)["status"] == "in-progress" and read(gh, s).get("github_state") in (None, "none")   # ... its story untouched
    (said,) = notes(gh)
    assert said == (f"Pull request {OPS}#31 names {gh.key_of(s)} but was opened by someone Nova does not know (drive-by). "
                    f"To follow it, open it and choose “Link this pull request to an issue”.")
    assert "a fix" not in said
    stranger.update(updated_at="2026-12-01T15:00:00Z", state="closed", merged_at="2026-12-01T15:00:00Z")   # merged: still nothing
    gh._fake.version += 1
    sync(gh, T0 + timedelta(minutes=3))
    assert prs(gh)[31]["state"] == "merged" and read(gh, s)["status"] == "in-progress" and notes(gh) == [said]


@pytest.mark.parametrize("login,association,counts", [("ethan-b", "NONE", True), ("someone", "MEMBER", True),
                                                      ("someone", "OWNER", True), ("someone", "COLLABORATOR", True),
                                                      ("someone", "CONTRIBUTOR", False), ("someone", "FIRST_TIME_CONTRIBUTOR", False),
                                                      ("someone", "NONE", False), ("someone", None, False)])
def test_only_a_mapped_login_or_one_the_repository_knows_is_matched_to_stories(gh, login, association, counts):
    s = story(gh, "OPS", "Mine")
    gh._fake.put(OPS, pull(OPS, 32, f"{gh.key_of(s)} x", login=login, association=association))
    sync(gh)
    assert bool(prs(gh)[32].get("stories")) is counts and (read(gh, s).get("github_state") == "open") is counts


def test_a_pull_request_that_names_more_than_five_stories_is_matched_to_none_and_five_are_all_matched(gh):
    five = [story(gh, "OPS", f"Part {i}") for i in range(5)]
    sixth = story(gh, "OPS", "Part 5")
    gh._fake.put(OPS, pull(OPS, 33, "A big sweep", body="\n".join(f"Closes {gh.key_of(x)}" for x in five)))
    gh._fake.put(OPS, pull(OPS, 34, "An even bigger sweep", body="\n".join(f"Closes {gh.key_of(x)}" for x in [*five, sixth])))
    sync(gh)
    assert sorted(schema.ref_of(r) for r in prs(gh)[33]["stories"]) == sorted(five)
    assert not prs(gh)[34].get("stories") and sorted(held(gh, 34)) == sorted([*five, sixth])
    assert all(read(gh, x)["github_state"] == "open" for x in five) and read(gh, sixth).get("github_state") in (None, "none")
    (said,) = [n for n in notes(gh) if f"{OPS}#34" in n]
    assert "6 issues" in said and "more than the 5" in said and "none are linked" in said and "Link this pull request" in said
    assert not [n for n in notes(gh) if f"{OPS}#33" in n]


def test_a_person_may_link_what_a_stranger_opened_and_it_then_counts_but_a_strangers_review_never_does(gh):
    s = story(gh, "OPS", "Mine")
    started(gh, s)
    gh._fake.put(OPS, pull(OPS, 35, "No key", login="drive-by", association="NONE", body=f"Closes {gh.key_of(s)}",
                           reviews=[review("rando", "CHANGES_REQUESTED", association="NONE")]))
    sync(gh)
    ref = f"PullRequest/{prs(gh)[35]['id']}"
    assert not prs(gh)[35].get("stories") and prs(gh)[35]["review"] == "none"     # nothing counted, review included
    gh.engine.start(gh.member("kim"), "github-link", record=ref, inputs={"story": s, "change": "link"})
    got = prs(gh)[35]
    assert [schema.ref_of(r) for r in got["stories"]] == [s] and not got.get("held_back") and not got.get("held_why")
    assert read(gh, s)["github_state"] == "open" and read(gh, s)["status"] == "in-progress"   # the stranger's "changes requested" is not heard
    assert prs(gh)[35]["review"] == "none"


def test_a_review_counts_only_from_a_mapped_or_known_reviewer(gh):
    s = story(gh, "OPS", "Mine")
    started(gh, s)
    p = gh._fake.put(OPS, pull(OPS, 36, f"{gh.key_of(s)} x", reviews=[review("rando", "CHANGES_REQUESTED", association="NONE")]))
    sync(gh, T0)
    assert prs(gh)[36]["review"] == "none" and read(gh, s)["github_state"] == "open"
    p.update(updated_at="2026-12-01T15:00:00Z", reviews=[review("rando", "CHANGES_REQUESTED", association="NONE"),
                                                         review("dana-r", "CHANGES_REQUESTED", association="NONE")])   # mapped: counts
    gh._fake.version += 1
    sync(gh, T0 + timedelta(minutes=3))
    assert prs(gh)[36]["review"] == "changes-requested" and read(gh, s)["github_state"] == "changes-requested"
    p.update(updated_at="2026-12-01T16:00:00Z", reviews=[review("dana-r", "CHANGES_REQUESTED", association="NONE"),
                                                         review("outsider", "DISMISSED", "2026-12-01T15:30:00Z", association="NONE"),
                                                         review("rando", "APPROVED", "2026-12-01T15:40:00Z", association="NONE")])
    gh._fake.version += 1
    sync(gh, T0 + timedelta(minutes=6))
    assert prs(gh)[36]["review"] == "changes-requested"        # a stranger's approval does not outweigh a colleague's request
    p.update(updated_at="2026-12-01T17:00:00Z", reviews=[review("maintainer", "APPROVED", "2026-12-01T16:30:00Z", association="OWNER")])
    gh._fake.version += 1
    sync(gh, T0 + timedelta(minutes=9))
    assert prs(gh)[36]["review"] == "approved"                 # a known reviewer (the repository's owner) counts


def test_nothing_a_pull_request_wrote_is_in_what_the_stories_notices_and_runs_carry(gh):
    s = story(gh, "OPS", "Old")
    started(gh, s)
    do(gh, gh.member("kim"), s, "work", "finished", note="done")
    marker = "TITLEMARK"
    gh._fake.put(OPS, pull(OPS, 37, f"{gh.key_of(s)} {marker}", branch=f"{gh.key_of(s).lower()}-BRANCHMARK"))
    new = story(gh, "OPS", "New")
    started(gh, new)
    gh._fake.put(OPS, pull(OPS, 38, f"{gh.key_of(new)} {marker}", branch="BRANCHMARK", merged=True))
    sync(gh)
    assert read(gh, new)["status"] == "done" and notes(gh)
    everything = json.dumps({"story": [read(gh, new), read(gh, s)], "notices": [i for i in gh.db.items.find({"kind": "notice"})],
                             "runs": [r for r in gh.db.runs.find({"workflow_id": "github-follow"})],
                             "ran": [e["data"] for e in gh.db.events.find({"action": "action.ran"})]}, default=str)
    assert marker not in everything and "BRANCHMARK" not in everything
    assert "](" not in json.dumps(read(gh, new), default=str)          # no link markup in a plain-text field
    assert not read(gh, new).get("deliverable")                      # a merge is no one's writing: History says it


def test_the_pull_request_class_is_read_by_people_and_not_by_the_role_agents_hold(gh):
    import tomllib
    from nova.hub import member_ref
    can = lambda name: gh.can(gh.member(name), "reader", "data_class:github")   # noqa: E731
    assert can("lee") and not can("kim") and not can("ana")      # a project-member does not read it; the lead does
    gh.authz.write([("role:github-reader", "assignee", member_ref("kim"))])
    assert can("kim") and not can("ana")                         # whoever the pack gives github-reader (a person)
    doc = tomllib.loads((ROOT / "modules" / "github" / "module.toml").read_text())
    readers = sorted(r for r, g in doc["grants"].items() if "github" in g.get("read", []) + g.get("write", []))
    assert readers == ["github-reader", "project-admin", "project-lead"]    # no role an agent holds (not project-member, not the reviewer)
    assert "github-reader" in {r["id"] for r in doc["roles"]}
    overlay = tomllib.loads((ROOT / "overlays" / "openteams" / "pack.toml").read_text())
    for m in overlay["members"]:
        roles = set(m.get("roles") or [])
        if m.get("kind") == "agent":
            assert not roles & {"github-reader", "project-lead", "project-admin"}, m["id"]
        elif roles & {"project-member", "project-lead"}:
            assert "github-reader" in roles, m["id"]
    assert not any("github" in (g.get("read") or []) for g in overlay["grants"].values())


# ------------------------------------------------------------------------------------------ the stand-in says so
def test_a_hub_that_is_not_a_demo_is_told_once_that_nothing_is_read_from_github_and_a_demo_is_not(gh, monkeypatch):
    settings_with(gh, stand_in=True)
    said = ("GitHub is not connected here: Nova reads nothing from GitHub and sends no comment while "
            "`stand_in = true` is in [practice.github]. A pack upgrade that takes it out connects it.")
    sync(gh, T0)
    assert [n["title"] for n in gh.db.items.find({"kind": "notice"}) if n["title"] == said] == [said]
    sync(gh, T0 + timedelta(minutes=5))
    assert len([n for n in gh.db.items.find({"kind": "notice", "title": said})]) == 1       # told once
    gh.db.set_setting("github_sync", {})
    monkeypatch.setattr(gh, "is_demo", lambda: True)
    before = gh.db.items.count({"kind": "notice"})
    sync(gh, T0 + timedelta(minutes=10))
    assert gh.db.items.count({"kind": "notice"}) == before                                   # a demo says nothing


# -------------------------------------------------------------------------------------- a follow that fails to start
def test_a_follow_that_could_not_start_is_started_again_by_a_later_poll(gh, monkeypatch):
    ops = story(gh, "OPS", "Report")
    started(gh, ops)
    gh._fake.put(OPS, pull(OPS, 40, f"{gh.key_of(ops)} report", asked=["dana-r"]))
    real = gh._lib.sync.start_follow
    monkeypatch.setattr(gh._lib.sync, "start_follow", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("could not start")))
    with pytest.raises(RuntimeError, match="did not start"):
        sync(gh, T0)
    assert prs(gh)[40]["review"] == "requested"
    assert read(gh, ops).get("github_state") in (None, "none")                 # the story did not move
    (row,) = [r for r in gh.db.get_setting("github_sync")["repos"] if r["repo"] == OPS]
    assert [x["ref"] for x in row["pending_follow"]] == [f"PullRequest/{prs(gh)[40]['id']}"]
    monkeypatch.setattr(gh._lib.sync, "start_follow", real)                      # the cause is gone; GitHub has nothing new
    sync(gh, T0 + timedelta(minutes=3))
    assert read(gh, ops)["github_state"] == "review-requested"                   # the follow ran at last
    (row,) = [r for r in gh.db.get_setting("github_sync")["repos"] if r["repo"] == OPS]
    assert not row["pending_follow"]
    n = len(gh.engine.runs(record=f"PullRequest/{prs(gh)[40]['id']}"))
    sync(gh, T0 + timedelta(minutes=6))
    assert len(gh.engine.runs(record=f"PullRequest/{prs(gh)[40]['id']}")) == n   # and is not started over and over


def test_under_the_stand_in_one_follow_that_cannot_start_does_not_stop_the_rest(gh, monkeypatch):
    settings_with(gh, stand_in=True, repo=[{"name": OPS, "project": "OPS"}])
    stories = [story(gh, "OPS", f"Story {i}") for i in range(8)]
    gh._lib.sync.demo_pulls(gh, OPS, [gh.key_of(x) for x in stories])
    state = gh.db.get_setting("github_stand_in")
    for held_one in state["rows"]:
        for p in held_one["pulls"][:3]:
            p["draft"] = not p["draft"]                                           # three of the held pull requests changed state
    gh.db.set_setting("github_stand_in", state)
    tried = []

    def start(hub, ref, actor=None):
        tried.append(ref)
        if len(tried) == 1:
            raise RuntimeError("could not start")

    monkeypatch.setattr(gh._lib.sync, "start_follow", start)
    with pytest.raises(RuntimeError, match="did not start"):
        sync(gh, T0 + timedelta(hours=1))
    assert len(set(tried)) == 3                                                    # the others were still followed


# --------------------------------------------------------------------------------------------- how a move is refused
def claims_by_the_follow(h):
    """The times the follow took a story's open work (the track's ``item.claimed``, by the workflow)."""
    return [e for e in h.db.events.find({"action": "item.claimed"}) if "github-follow" in str(e["data"].get("how"))]


def test_a_move_the_story_s_workflow_refuses_says_why_in_words_leaves_no_trace_and_is_told_once(gh, monkeypatch):
    web = story(gh, "WEB", "Form")
    started(gh, web)
    gh._create_member(gh.member("lee"), {"id": "visitor", "kind": "person", "name": "Visitor Vee", "roles": []})
    monkeypatch.setattr(gh._lib.follow, "_reviewer", lambda *a, **k: "visitor")   # someone who may not review
    before = len(claims_by_the_follow(gh))
    gh._fake.put(WEB, pull(WEB, 41, f"{gh.key_of(web)} form", asked=["dana-r"]))
    sync(gh)
    assert read(gh, web)["status"] == "in-progress"
    assert len(claims_by_the_follow(gh)) == before             # the "taken by" event of the refused move was undone
    said = [n for n in notes(gh) if "could not be moved" in n]
    assert len(said) == 1 and "the answer has problems" not in said[0]
    assert "project-member" in said[0] and said[0].rstrip().endswith("Move it yourself on its page.")
    assert f"{WEB}#41" in said[0] and "](" not in said[0]


def test_the_reviewer_is_picked_from_who_the_review_may_be_given_to_not_from_the_roles_holders(gh, monkeypatch):
    web = story(gh, "WEB", "Form")
    started(gh, web)
    original = gh.engine.assignable

    def bar_ana(*a, **k):                     # the review's own rules keep Ana off it (not_by, or the project's reach)
        got = original(*a, **k)
        if got:
            got = {**got, "people": [m for m in got["people"] if m["id"] != "ana"]}
        return got

    monkeypatch.setattr(gh.engine, "assignable", bar_ana)
    gh._fake.put(WEB, pull(WEB, 42, f"{gh.key_of(web)} form", asked=["dana-r"]))   # dana-r is Ana: asked first
    sync(gh)
    assert read(gh, web)["status"] == "in-review"
    run = next(r for r in gh.engine.runs(record=web) if r["status"] == "running")
    item = gh.db.items.find_one({"run_id": run["id"], "step_id": "review", "status": {"$in": ["open", "claimed"]}})
    assert item["assignee"] == "lee"                           # not Ana, not Kim who works it
    assert not [n for n in notes(gh) if "could not be moved" in n]


def test_a_story_goes_to_review_on_approval_and_back_to_in_progress_on_changes_with_the_pull_request_named(gh):
    web = story(gh, "WEB", "Form")
    started(gh, web)
    p = gh._fake.put(WEB, pull(WEB, 43, f"{gh.key_of(web)} form", reviews=[review("dana-r", "APPROVED")]))
    sync(gh, T0)
    assert read(gh, web)["github_state"] == "approved" and read(gh, web)["status"] == "in-review"
    p.update(updated_at="2026-12-01T15:00:00Z", requested_reviewers=[],
             reviews=[review("dana-r", "CHANGES_REQUESTED", "2026-12-01T14:30:00Z")])
    gh._fake.version += 1
    sync(gh, T0 + timedelta(minutes=3))
    assert read(gh, web)["github_state"] == "changes-requested" and read(gh, web)["status"] == "in-progress"
    said = " ".join(str(e["data"]["output"].get("summary")) for e in gh.db.events.find({"action": "action.ran"})
                    if e["data"].get("action") == "github.move")
    assert f"is In review: sent for review because pull request {WEB}#43 is ready for it." in said
    assert f"is In progress: sent back to in progress because changes were requested on pull request {WEB}#43." in said
    said_on_story = json.dumps([r.get("ctx") for r in gh.db.runs.find({"record": web})], default=str)   # what the walked work was answered
    assert f"Sent for review because pull request {WEB}#43 is approved on GitHub." in said_on_story   # in plain words
    assert f"Changes were requested on pull request {WEB}#43 on GitHub." in said_on_story and "](" not in said_on_story


def test_a_story_started_by_a_pull_request_says_which_one_and_a_closed_one_gives_it_no_assignee(gh):
    open_one, dropped = story(gh, "OPS", "Real work"), story(gh, "OPS", "Dropped")
    gh._fake.put(OPS, pull(OPS, 44, f"{gh.key_of(open_one)} go", login="ethan-b"))
    gh._fake.put(OPS, pull(OPS, 45, f"{gh.key_of(dropped)} no", login="ethan-b", state="closed"))   # closed, never merged
    sync(gh)
    assert assignee_of(read(gh, open_one)) == "kim" and read(gh, open_one)["status"] == "in-progress"
    assert assignee_of(read(gh, dropped)) is None and read(gh, dropped)["status"] == "todo"      # nobody is given it
    said = " ".join(str(e["data"]["output"].get("summary")) for e in gh.db.events.find({"action": "action.ran"})
                    if e["data"].get("action") == "github.move")
    assert f"is In progress: started because pull request {OPS}#44 was opened." in said
    assert "#45" not in said


def test_the_walk_asks_for_a_review_when_the_workflow_says_there_is_no_edge_to_done_by_its_code_or_by_the_old_words():
    import importlib.util
    spec = importlib.util.spec_from_file_location("follow_under_test", ROOT / "modules" / "github" / "lib" / "follow.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    no_edge = mod._no_edge
    assert no_edge({"code": "no-edge", "why": "anything"}) is True
    assert no_edge({"code": "no-work", "why": "no edge there"}) is False         # the code is what counts, once there is one
    assert no_edge({"code": "draft-decision", "why": "no move"}) is False
    assert no_edge({"why": "no edge there: nothing leads to done"}) is True       # until the core's code is in: the words
    assert no_edge({"why": "its project's workflow has no move from A to B"}) is True
    assert no_edge({"why": "no open work"}) is False


# ------------------------------------------------------------------------- the story's page: Development, and History
@pytest.fixture
def ghweb(gh):
    """The hub served, as a person's browser reads it."""
    import threading
    from http.server import ThreadingHTTPServer
    from nova.web.server import App, make_handler
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(gh, dev=False)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def page_of(gh, base, ref, who):
    from test_web import call, token
    code, page = call(base, "GET", f"/records/{ref}", token(gh, who))
    assert code == 200, page[:300]
    return page


def side_panel(page, title):
    """The side panel titled ``title`` on a record's page, or None."""
    for part in page.split('<section class="side-block side-panel"')[1:]:
        part = part.split("</section>", 1)[0]
        if f">{title}<" in part:
            return part
    return None


def test_a_stories_pull_requests_tab_shows_the_github_address_as_a_link_under_a_plain_title_and_no_raw_marks(gh, ghweb):
    s = story(gh, "WEB", "Pay by card")
    started(gh, s)
    gh._fake.put(WEB, pull(WEB, 5, f"{gh.key_of(s)} card form"))
    sync(gh)
    from test_web import call, token
    code, page = call(ghweb, "GET", f"/records/{s}?tab=view-github-pull-requests", token(gh, "lee"))
    assert code == 200 and "<th scope='col'>On GitHub</th>" in page and "On github" not in page
    assert f'<a href="https://github.com/{WEB}/pull/5" rel="noopener noreferrer">{WEB}#5</a>' in page
    assert "](" not in page and f"[{WEB}#5]" not in page                              # no raw marks in the cell


def test_a_story_page_has_a_development_panel_with_its_pull_requests_by_state_review_checks_and_links(gh, ghweb):
    s = story(gh, "WEB", "Pay by card <b>now</b>")
    started(gh, s)
    key = gh.key_of(s)
    gh._fake.put(WEB, pull(WEB, 5, f"{key} card form", asked=("dana-r",), checks="failure"))
    gh._fake.put(WEB, pull(WEB, 6, f"{key} first try", merged=True))
    sync(gh)
    panel = side_panel(page_of(gh, ghweb, s, "lee"), "Development")
    assert panel, "the lead sees the story's Development panel"
    assert "1 open" in panel and "1 merged" in panel                                  # counted by state
    assert "2 pull requests. Review requested, checks failing." in panel              # the open one's review and checks
    assert f"#5 {key} card form" in panel and f"#6 {key} first try" in panel
    assert "Checks failing" in panel and "Review requested" in panel
    for n in (5, 6):                                                                  # each opens on GitHub, in a new tab
        assert (f'<a class="sp-out" href="https://github.com/{WEB}/pull/{n}" target="_blank" '
                f'rel="noopener noreferrer">Open on GitHub') in panel
    assert "(opens in a new tab)" in panel
    assert f'href="/records/PullRequest/{prs(gh)[5]["id"]}"' in panel                # each row is the pull request's page
    branch = f"{key.lower()}-pay-by-card-b-now-b"
    assert f'data-copy="{branch}">Copy branch name</button>' in panel
    assert f'data-copy="{key} Pay by card &lt;b&gt;now&lt;/b&gt;">Copy commit message</button>' in panel  # escaped
    assert "<b>now</b>" not in panel
    assert (f"Nova links a pull request to this story when its title, branch or a “Closes {key}” line names the key."
            in panel)
    assert "not connected" not in panel                                              # a connected hub says nothing of it
    assert side_panel(page_of(gh, ghweb, s, "kim"), "Development") is None            # kim may not read pull requests


def test_a_story_of_a_project_with_no_repository_and_no_pull_request_has_no_development_panel(gh, ghweb):
    from test_projects import project
    lee = gh.member("lee")
    project(gh, lee, "DOC", "projects-simple")
    s = story(gh, "DOC", "Write the guide")
    assert side_panel(page_of(gh, ghweb, s, "lee"), "Development") is None
    s2 = story(gh, "OPS", "Nothing yet")                                              # a repository, no pull request
    panel = side_panel(page_of(gh, ghweb, s2, "lee"), "Development")
    assert panel and "No pull request yet." in panel and "Copy branch name" in panel


def test_the_branch_name_is_the_key_and_title_in_lower_case_words_cut_at_a_dash_to_fifty():
    import importlib.util
    spec = importlib.util.spec_from_file_location("panel_under_test", ROOT / "modules" / "github" / "lib" / "panel.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.branch_name("COMM-17", "Print the version in the help text") == "comm-17-print-the-version-in-the-help-text"
    assert mod.branch_name("WEB-3", "Café: “naïve” résumé!") == "web-3-cafe-naive-resume"
    long = mod.branch_name("WEB-3", "Make the checkout page remember the card a person used last time")
    assert len(long) <= 50 and long.startswith("web-3-make-the-checkout") and not long.endswith("-")
    assert long == "web-3-make-the-checkout-page-remember-the-card-a"
    assert len(mod.branch_name("WEB-3", "x" * 80)) == 50                              # one long word is cut where it must


def test_a_pull_request_page_has_an_on_github_panel_with_its_stories_as_links_and_says_github_is_not_connected(gh, ghweb):
    s = story(gh, "OPS", "Report")
    started(gh, s)
    gh._fake.put(OPS, pull(OPS, 7, f"{gh.key_of(s)} report", draft=True))
    sync(gh)
    pr = f"PullRequest/{prs(gh)[7]['id']}"
    page = page_of(gh, ghweb, pr, "lee")
    panel = side_panel(page, "On GitHub")
    assert panel and f'href="https://github.com/{OPS}/pull/7" target="_blank"' in panel
    assert f"Open {OPS}#7 on GitHub" in panel and "For 1 story:" in panel
    assert f'href="/records/{s}"' in panel and f"{gh.key_of(s)} Report" in panel and "In progress" in panel
    assert "GitHub account" in page and "Opened by (GitHub)" not in page            # the login's label says what it is
    assert "not connected" not in panel
    settings_with(gh, stand_in=True)                                                  # a stand-in: the page says so
    assert ("GitHub is not connected here, so nothing on this page is read from GitHub or changes with it."
            in side_panel(page_of(gh, ghweb, pr, "lee"), "On GitHub"))
    assert "GitHub is not connected here" in side_panel(page_of(gh, ghweb, s, "lee"), "Development")


def test_a_table_field_on_the_details_takes_the_whole_width_under_its_label_with_short_columns_kept_narrow(gh, ghweb):
    """Comments from Nova is a table of rows: it is not squeezed into the value column (where its comment wrapped a word to
    a line and its last column ran over the side panel) but sits under its label across the details, in a box of its own."""
    s = story(gh, "OPS", "Report")
    gh._fake.put(OPS, pull(OPS, 7, f"{gh.key_of(s)} report"))
    sync(gh)
    ref = f"PullRequest/{prs(gh)[7]['id']}"
    gh._lib.send.send_comment(gh, ref, "Please add a test for the long case.", actor=gh.member("kim"))
    page = page_of(gh, ghweb, ref, "lee")
    label = page.index("<tr class='kv-wide'><th colspan=2 scope=colgroup>Comments from Nova</th></tr>")
    cell = page[page.index("<tr class='kv-wide'><td colspan=2>", label):]
    box = cell[:cell.index("</table>")]
    assert box.count('<div class="tablewrap"><table class="rows">') == 1 and "Please add a test for the long case." in box
    import re
    heads = {name: kind for kind, name in re.findall(r"<th class=\"([a-z -]+)\" scope='col'>([^<]+)</th>", box)}
    assert heads == {"When": "col-short", "Sent by": "col-mid", "Comment": "col-long", "Reached GitHub": "col-short",
                     "What happened": "col-mid"}                       # a date and a yes or no keep to their own words
    from nova.web import assets
    assert "table.kv tr.kv-wide .tablewrap{width:0;min-width:100%" in assets.CSS   # it adds no width: it scrolls in its box
    assert "<tr><th>Repository</th><td>" in page                     # a plain field stays a label and a value in one row


def test_when_the_follow_moves_a_story_its_history_says_why_in_words(gh):
    web, ops = story(gh, "WEB", "Card"), story(gh, "OPS", "Report")
    started(gh, web)
    gh._fake.put(WEB, pull(WEB, 8, f"{gh.key_of(web)} card", asked=("dana-r",)))
    gh._fake.put(OPS, pull(OPS, 9, f"{gh.key_of(ops)} report", login="ethan-b"))
    sync(gh)

    def said(ref):
        t, i = ref.split("/", 1)
        return [v.get("comment") for v in gh.db.record_versions.find({"type": t, "id": i}, sort="version")
                if v.get("comment")]
    assert f"Moved to In review: pull request {WEB}#8 was opened for review on GitHub" in said(web)
    assert said(ops) == [f"Moved to In progress: pull request {OPS}#9 was opened on GitHub"]
    p = gh._fake.pulls[WEB][8]
    p.update(updated_at="2026-12-01T15:00:00Z", requested_reviewers=[], reviews=[review("dana-r", "CHANGES_REQUESTED", "2026-12-01T14:30:00Z")])
    gh._fake.version += 1
    sync(gh, T0 + timedelta(minutes=3))
    assert said(web)[-1] == f"Moved to In progress: changes were requested on pull request {WEB}#8 on GitHub"
    assert "card" not in " ".join(said(web))                                          # the title is never in it


# ------------------------------------------------------------------------------- the core: a module's side panels
def test_a_side_panel_draws_only_a_web_link_opens_it_in_a_new_tab_and_one_that_fails_hides_itself(gh, ghweb, monkeypatch):
    s = story(gh, "OPS", "Report")
    shown = {"title": "Odd <i>one</i>", "tags": [{"text": "x", "tone": "attention"}], "lines": ["<b>a</b>"],
             "link": {"href": "javascript:alert(1)", "text": "bad"},
             "rows": [{"ref": s, "text": "me", "link": {"href": "https://u:p@example.com/x", "text": "creds"}},
                      {"text": "plain", "link": {"href": "http://example.com/ok?a=1&b=2", "text": "ok"}}],
             "copy": [{"label": "Copy", "text": "a\"b<c"}], "note": ["one", "two"]}

    def boom(hub, me, ref, rec):
        raise RuntimeError("broken")
    panels = {**gh.pack.panels, "t.odd": {"of": "Issue", "show": lambda hub, me, ref, rec: shown},
              "t.boom": {"of": "Issue", "show": boom}, "t.other": {"of": "PullRequest", "show": lambda *a: shown}}
    monkeypatch.setattr(gh.pack, "panels", panels)
    page = page_of(gh, ghweb, s, "lee")
    panel = side_panel(page, "Odd &lt;i&gt;one&lt;/i&gt;")
    assert panel and page.count("Odd &lt;i&gt;one&lt;/i&gt;") == 1          # of Issue: once; the PullRequest one is not here
    assert "javascript:" not in panel and "bad" not in panel                  # only an http(s) address is a link
    assert "u:p@" not in panel and "creds" not in panel                       # nor one that carries a credential
    assert 'href="http://example.com/ok?a=1&amp;b=2" target="_blank" rel="noopener noreferrer"' in panel
    assert f'href="/records/{s}"' in panel and "&lt;b&gt;a&lt;/b&gt;" in panel
    assert 'data-copy="a&quot;b&lt;c"' in panel and "<p class=\"muted small sp-note\">two</p>" in panel
    assert "broken" not in page and "Development" in page                     # the failing one hides; the page and others draw


def test_a_pack_s_side_panels_are_checked_when_it_loads():
    from nova.pack import _panels
    show = lambda *a: None   # noqa: E731
    assert _panels({"github.dev": {"of": "Issue", "show": show}}, "github", "the module github") == {
        "github.dev": {"of": "Issue", "show": show}}
    for bad, words in [({"dev": {"of": "Issue", "show": show}}, "<module>.<name>"),
                       ({"other.dev": {"of": "Issue", "show": show}}, "(github.)"),
                       ({"github.dev": {"of": "", "show": show}}, "of"),
                       ({"github.dev": {"of": "Issue", "show": "x"}}, "show"),
                       ([], "table")]:
        with pytest.raises(ValueError) as e:
            _panels(bad, "github", "the module github")
        assert words in str(e.value), (bad, str(e.value))


def test_the_copy_button_puts_its_text_on_the_clipboard_and_says_so_or_selects_it_to_copy_by_hand(gh):
    from test_drag_in_browser import _in_chrome
    frag = ('<section class="side-block side-panel"><p class="sp-copy"><button type="button" class="btn" '
            'data-copy="web-3-pay-by-card">Copy branch name</button> <code>web-3-pay-by-card</code></p></section>')
    got = _in_chrome(frag, """
      const b = document.querySelector("button[data-copy]"), copied = [];
      Object.defineProperty(window, "isSecureContext", { value: true });
      Object.defineProperty(navigator, "clipboard", { value: { writeText: (t) => { copied.push(t); return Promise.resolve(); } } });
      b.click();
      until(() => b.textContent === "Copied", "the button to say Copied").then(() => {
        out.copied = copied; out.said = b.textContent;
        navigator.clipboard.writeText = () => Promise.reject(new Error("denied"));
        b.click();
        return until(() => b.textContent.startsWith("Selected"), "the fallback");
      }).then(() => { out.fallback = b.textContent; out.selected = String(getSelection()); say(); })
        .catch((e) => { out.error = e.message; say(); });
    """)
    assert got["copied"] == ["web-3-pay-by-card"] and got["said"] == "Copied"
    assert got["fallback"] == "Selected: press Ctrl+C" and got["selected"] == "web-3-pay-by-card"


def test_the_sync_s_work_is_named_in_words_on_the_banner_and_in_history_and_the_record_block_names_its_class(gh, ghweb):
    s = story(gh, "OPS", "Report")
    started(gh, s)
    gh._fake.put(OPS, pull(OPS, 7, f"{gh.key_of(s)} report"))
    sync(gh)
    pr = f"PullRequest/{prs(gh)[7]['id']}"
    seen = 0
    for ref in (pr, s):
        page = page_of(gh, ghweb, ref, "lee")
        assert "tick:" not in page, "no raw actor id on the page"
        seen += page.count("GitHub sync")
    assert seen, "the sync is named where it acted (banner, History)"
    assert "GitHub sync" in gh.actor_words("tick:github.sync")
    assert gh.actor_words("tick:projects.nothing") == "Scheduled work (projects)"   # no name given: its module
    assert gh.actor_words("clock") == "Nova" and gh.actor_words("lee") is None
    page = page_of(gh, ghweb, pr, "lee")
    assert "Pull request, kept with GitHub<br>" in page                             # the class's own name, not lowercased
    from nova.web.server import App
    app = App(gh, dev=False)
    assert app._class_in_a_sentence("github") == "GitHub"                         # a capital inside a word stays
    for named, said in (("Project work", "project work"), ("Clients", "clients"), ("CRM and Clients", "CRM and clients"),
                        ("GitHub", "GitHub"), ("QMS records", "QMS records")):
        app._class_title = lambda cid, named=named: named
        assert app._class_in_a_sentence("x") == said
    del app._class_title
    assert app.who("tick:github.sync").count("GitHub sync") == 1 and app.member_name("tick:github.sync") == "GitHub sync"


# ================================================================================== fixes found by walking it again
def said_on(h, ref):
    t, i = ref.split("/", 1)
    return [v.get("comment") for v in h.db.record_versions.find({"type": t, "id": i}, sort="version") if v.get("comment")]


def merge(h, repo, number, at="2026-12-01T16:00:00Z"):
    h._fake.pulls[repo][number].update(state="closed", merged_at=at, updated_at=at)
    h._fake.version += 1


def test_a_story_finished_by_a_merge_names_the_merged_pull_request_not_the_one_closed_after_it(gh):
    s = story(gh, "OPS", "Two attempts")
    started(gh, s)
    k = gh.key_of(s)
    gh._fake.put(OPS, pull(OPS, 108, f"{k} first"))
    gh._fake.put(OPS, pull(OPS, 109, f"{k} second"))
    sync(gh, T0)
    merge(gh, OPS, 108)
    sync(gh, T0 + timedelta(minutes=2))
    assert read(gh, s)["status"] == "in-progress"                      # 109 is still open
    gh._fake.pulls[OPS][109].update(state="closed", updated_at="2026-12-01T17:00:00Z")   # closed, never merged
    gh._fake.version += 1
    sync(gh, T0 + timedelta(minutes=4))
    got = read(gh, s)
    assert got["status"] == "done"
    assert said_on(gh, s)[-1] == f"Moved to Done: pull request {OPS}#108 was merged on GitHub"
    assert f"{OPS}#109" not in " ".join(said_on(gh, s)) and f"{OPS}#109" not in json.dumps(got, default=str)
    assert not got.get("deliverable")                                  # never labelled as an agent's writing


def test_a_story_finished_by_two_merges_names_them_both(gh):
    s = story(gh, "OPS", "Two parts")
    started(gh, s)
    k = gh.key_of(s)
    for n in (110, 111, 112):
        gh._fake.put(OPS, pull(OPS, n, f"{k} part {n}"))
    sync(gh, T0)
    merge(gh, OPS, 110)
    merge(gh, OPS, 111)
    gh._fake.pulls[OPS][112].update(state="closed", updated_at="2026-12-01T17:00:00Z")
    sync(gh, T0 + timedelta(minutes=2))
    got = read(gh, s)
    assert got["status"] == "done"
    assert said_on(gh, s)[-1] == f"Moved to Done: pull requests {OPS}#110 and {OPS}#111 were merged on GitHub"
    assert not got.get("deliverable")
    assert "#112" not in " ".join(said_on(gh, s))


def test_a_story_already_linked_by_its_key_is_not_linked_by_hand_and_unlinking_says_the_key_still_links_it(gh):
    s = story(gh, "OPS", "Keyed")
    gh._fake.put(OPS, pull(OPS, 114, f"{gh.key_of(s)} work"))
    sync(gh)
    ref = f"PullRequest/{prs(gh)[114]['id']}"
    lee = gh.member("lee")
    run = gh.engine.start(lee, "github-link", record=ref, inputs={"story": s, "change": "link"})
    said = result_of(gh, run, "link")["summary"]
    assert "already linked" in said and "by its key" in said
    assert not read(gh, ref).get("hand_linked") and [schema.ref_of(r) for r in read(gh, ref)["stories"]] == [s]
    # a hand link that was made before the key was written: unlinking takes the hand link off and says the key still links it
    gh.update_record(gh._lib.sync.ACTOR, ref, {**read(gh, ref), "hand_linked": [s]})
    run = gh.engine.start(lee, "github-link", record=ref, inputs={"story": s, "change": "unlink"})
    said = result_of(gh, run, "link")["summary"]
    assert "stays linked by its key" in said and "unlinked from" not in said
    assert not read(gh, ref).get("hand_linked") and [schema.ref_of(r) for r in read(gh, ref)["stories"]] == [s]


def test_a_story_whose_only_pull_request_merged_before_anyone_was_assigned_is_finished_once_it_is_assigned(gh):
    s = story(gh, "OPS", "Waiting for someone")
    k = gh.key_of(s)
    gh._fake.put(OPS, pull(OPS, 120, f"{k} the fix", login="drive-by", association="NONE", merged=True))
    sync(gh, T0)
    ref = f"PullRequest/{prs(gh)[120]['id']}"
    gh.engine.start(gh.member("lee"), "github-link", record=ref, inputs={"story": s, "change": "link"})   # linked by hand
    assert read(gh, s)["status"] == "todo" and not read(gh, s).get("assignee")
    assert any(t.startswith("unassigned:") for t in read(gh, ref)["told"])
    assert any("nobody is assigned" in n for n in notes(gh))
    started(gh, s)                                                    # the lead starts progress with Kim
    assert read(gh, s)["status"] == "in-progress"
    sync(gh, T0 + timedelta(minutes=3))                               # nothing changed on GitHub: the sync looks again
    assert read(gh, s)["status"] == "done"
    assert not any(t.startswith("unassigned:") for t in read(gh, ref)["told"])


def test_an_agent_cannot_start_a_comment_and_nor_can_a_person_who_may_not_read_pull_requests(gh):
    from test_projects import worker
    s = story(gh, "OPS")
    gh._fake.put(OPS, pull(OPS, 130, f"{gh.key_of(s)} x"))
    sync(gh)
    ref = f"PullRequest/{prs(gh)[130]['id']}"
    bot = worker(gh)                                                  # an agent holding project-member
    with pytest.raises(Invalid, match="only for a person"):
        gh.engine.start(bot, "github-comment", record=ref, inputs={"body": "Hi"})
    with pytest.raises(Invalid, match="may not read pull requests"):
        gh.engine.start(gh.member("kim"), "github-comment", record=ref, inputs={"body": "Hi"})   # kim reads none yet
    assert not [r for r in gh.engine.runs(record=ref) if r["workflow_id"] == "github-comment"]
    readers(gh, "kim")
    assert gh.engine.start(gh.member("kim"), "github-comment", record=ref, inputs={"body": "Hi"})["status"] == "running"


BAD_COMMENTS = [
    "See [the page](https://evil.example/phish).", "See [here][1].\n\n[1]: //evil.example/phish", "[m]: mailto:x@evil.example",
    "Thanks @octocat for this", "Thanks \uff20octocat", "Fine.\n/approve", "A token ghp_\u200b" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8",
]


@pytest.mark.parametrize("text", BAD_COMMENTS)
def test_a_persons_comment_is_checked_as_the_findings_are_and_refused_in_words_that_say_what_to_change(gh, text):
    readers(gh, "kim")
    s = story(gh, "OPS")
    gh._fake.put(OPS, pull(OPS, 131, f"{gh.key_of(s)} x"))
    sync(gh)
    ref = f"PullRequest/{prs(gh)[131]['id']}"
    kim = gh.member("kim")
    run = gh.engine.start(kim, "github-comment", record=ref, inputs={"body": "A draft"})
    with pytest.raises(Invalid) as refused:
        gh.engine.complete(kim, item_for(gh, run, "compose"), {"outcome": "send", "body": text})
    said = " ".join(refused.value.problems)
    assert "your comment" in said and "evil.example" not in said and "ghp_" not in said and "octocat" not in said
    assert not gh._fake.posted
    with pytest.raises(Invalid):                                       # a draft at the start is refused the same
        gh.engine.start(kim, "github-comment", record=ref, inputs={"body": text})
    with pytest.raises(ValueError):                                    # and the action that sends is the last word
        gh._lib.send.act_comment(gh.engine, {**gh.engine.run(run["id"]), "started_by": "kim"}, None,
                                 {"ref": ref, "text": text}, gh.engine.automation_actor(run))
    assert not gh._fake.posted and not read(gh, ref).get("comments_sent")


def test_a_comment_too_long_is_refused_never_cut_and_one_that_fits_with_its_signature_is_sent_whole(gh):
    import tomllib
    readers(gh, "kim")
    s = story(gh, "OPS")
    gh._fake.put(OPS, pull(OPS, 132, f"{gh.key_of(s)} x"))
    sync(gh)
    ref = f"PullRequest/{prs(gh)[132]['id']}"
    kim = gh.member("kim")
    send, cap = gh._lib.send, gh._lib.client.COMMENT_CAP
    wf = tomllib.loads((ROOT / "modules" / "github" / "workflows" / "github-comment.toml").read_text())
    field = next(f for f in wf["state"][0]["work"][0]["fields"] if f["name"] == "body")
    assert wf["input"][0]["max_length"] == field["max_length"] == send.room(True) < cap     # the form says what is sent
    words = ("lorem ipsum " * 2000)
    run = gh.engine.start(kim, "github-comment", record=ref, inputs={"body": "A draft"})
    with pytest.raises(Invalid) as refused:
        gh.engine.complete(kim, item_for(gh, run, "compose"), {"outcome": "send", "body": words[:15027]})
    assert not gh._fake.posted                                         # refused, not sent as the first 10000
    with pytest.raises(ValueError, match="shorten it by"):             # and the one place that sends does not cut either
        send.send_comment(gh, ref, words[:cap], actor=kim)
    assert not gh._fake.posted and not read(gh, ref).get("comments_sent")
    fits = words[:send.room(True)]
    gh.engine.complete(kim, item_for(gh, run, "compose"), {"outcome": "send", "body": fits})
    (_, body), = gh._fake.posted
    assert body["body"].startswith(fits) and "-- sent from Nova by" in body["body"] and len(body["body"]) <= cap
    row, = read(gh, ref)["comments_sent"]
    assert row["text"] == body["body"]                                 # the kept copy is the sent one, signature and all


def test_a_comments_words_are_in_the_track_only_for_those_who_may_read_the_pull_request(gh):
    from nova.visibility import Viewer
    readers(gh, "kim")
    s = story(gh, "OPS")
    gh._fake.put(OPS, pull(OPS, 133, f"{gh.key_of(s)} x"))
    sync(gh)
    ref = f"PullRequest/{prs(gh)[133]['id']}"
    kim = gh.member("kim")
    run = gh.engine.start(kim, "github-comment", record=ref, inputs={"body": "Secret draft words"})
    gh.engine.complete(kim, item_for(gh, run, "compose"), {"outcome": "send", "body": "Some private words for the author"})
    events = [e for e in gh.db.events.find({"run_id": run["id"]}) if e["action"] in ("run.started", "item.completed", "action.ran")]
    assert any("private words" in json.dumps(e["data"]) for e in events)       # the chain has them for those who read it
    for name, sees in (("kim", True), ("lee", True), ("ana", False)):
        shown = json.dumps([e["data"] for e in Viewer(gh, gh.member(name)).events(events)])
        assert ("private words" in shown or "Secret draft" in shown) is sees, name


# ------------------------------------------------- the work a pull request starts is taken by its author who has it
def _open_item(h, ref):
    opened = h.open_step(h.type_for(h.record_type(ref.split("/", 1)[0]), read(h, ref)), ref)
    return opened[3] if opened else None


def _claims(h, item):
    return [e for e in sorted(h.db.events.find({"action": "item.claimed"}), key=lambda e: e["seq"])
            if e["subject"] == f"item:{item['id']}"]


def test_a_pull_request_by_the_person_a_story_is_given_to_takes_the_work_for_them_caused_by_the_follow(gh):
    from nova.web.holder import holder
    s = story(gh, "OPS", "Given to its author", assignee="kim")
    gh._fake.put(OPS, pull(OPS, 140, f"{gh.key_of(s)} the change"))          # ethan-b is Kim
    sync(gh)
    assert read(gh, s)["status"] == "in-progress"
    item = _open_item(gh, s)
    assert item["status"] == "claimed" and item["claimed_by"] == "kim" and item["assignee"] == "kim"
    assert holder(item)["how"] == "taken"                                     # no longer "given, not yet taken"
    mine = [e for e in _claims(gh, item) if e["actor"] == "kim"]
    assert len(mine) == 1 and mine[0]["actor_kind"] == "person"
    follows = {r["id"] for r in gh.db.runs.find({"workflow_id": "github-follow"})}
    cause = gh.track.get(mine[0]["cause"])                                    # the track says why: the follow's own event
    assert cause is not None and cause["run_id"] in follows


def test_a_story_with_no_one_assigned_is_given_to_the_author_who_takes_it_and_one_given_to_someone_else_is_left(gh):
    mine = story(gh, "OPS", "Nobody yet")
    other = story(gh, "OPS", "Ana has it", assignee="ana")
    gh._fake.put(OPS, pull(OPS, 141, f"{gh.key_of(mine)} one"))
    gh._fake.put(OPS, pull(OPS, 142, f"{gh.key_of(other)} two"))
    sync(gh)
    a, b = _open_item(gh, mine), _open_item(gh, other)
    assert read(gh, mine)["assignee"] == "kim" and a["status"] == "claimed" and a["claimed_by"] == "kim"
    assert read(gh, other)["status"] == "in-progress" and b["status"] == "open" and b["assignee"] == "ana"
    assert not b.get("claimed_by") and not [e for e in _claims(gh, b) if e["actor_kind"] == "person"]


# ------------------------------------------------------------------------------- who merged, as GitHub really tells it
def test_who_merged_is_read_from_the_pull_request_itself_because_githubs_list_never_says(gh):
    """GitHub's list has no ``merged_by`` (only the pull request's own answer does): the poll asks for it once, for a
    merged pull request it does not yet hold with who merged it, and never again for one it does."""
    s = story(gh, "OPS", "Report")
    started(gh, s)
    k = gh.key_of(s)
    gh._fake.put(OPS, pull(OPS, 1, f"{k} the report", merged=True, merged_by="dana-r"))
    listed = gh._fake.get(f"/repos/{OPS}/pulls", {"per_page": 50, "page": 1})[2]
    assert listed[0]["merged_at"] and "merged_by" not in listed[0]                 # the list, as GitHub gives it
    sync(gh)
    rec = prs(gh)[1]
    assert rec["state"] == "merged" and rec["merged_by_login"] == "dana-r" and rec["merged_by"] == "ana"
    assert gh._fake.paths("GET").count(f"/repos/{OPS}/pulls/1") == 1
    gh._fake.pulls[OPS][1]["updated_at"] = "2026-12-01T16:00:00Z"                    # listed again, changed: nothing to ask
    gh._fake.version += 1
    sync(gh, T0 + timedelta(minutes=2))
    assert gh._fake.paths("GET").count(f"/repos/{OPS}/pulls/1") == 1 and prs(gh)[1]["merged_by_login"] == "dana-r"


def test_a_merged_pull_request_whose_own_read_fails_stays_merged_without_who_merged_it_and_the_poll_goes_on(gh):
    from nova import outside
    s = story(gh, "OPS", "Report")
    started(gh, s)
    k = gh.key_of(s)
    gh._fake.put(OPS, pull(OPS, 1, f"{k} the report", merged=True, merged_by="dana-r"))
    gh._fake.put(OPS, pull(OPS, 2, f"{k} the other one", updated="2026-12-01T10:30:00Z"))
    gh._fake.fail[f"/repos/{OPS}/pulls/1"] = outside.Refused(502, "bad gateway")
    got = sync(gh)                                                                   # the poll does not fail
    assert prs(gh)[1]["state"] == "merged" and not prs(gh)[1].get("merged_by_login") and not prs(gh)[1].get("merged_by")
    assert prs(gh)[2]["state"] == "open" and len(got["changed"]) == 2
    assert read(gh, s)["github_state"] == "open"                                     # the story still follows the open one
    gh._fake.fail.clear()                                                            # GitHub is back: the next change reads it
    gh._fake.pulls[OPS][1]["updated_at"] = "2026-12-01T16:00:00Z"
    gh._fake.version += 1
    sync(gh, T0 + timedelta(minutes=2))
    assert prs(gh)[1]["merged_by_login"] == "dana-r" and prs(gh)[1]["merged_by"] == "ana"
