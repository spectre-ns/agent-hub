"""The demo's stand-in for GitHub: a change of its own for each pull request, and the "GitHub stand-in" page where a project
lead opens, reviews, checks and merges them. Each act changes only the stand-in's data; the sync (or Sync now) takes it
through ``apply_pulls`` and the real github-follow workflow. Nothing goes on the track as GitHub."""

import html
import importlib.util
import re
import urllib.parse
from pathlib import Path

import pytest

from nova.hub import Invalid, member_ref
from test_github import (OPS, ROOT, WEB, built, ghweb, gh, page_of, prs, read, settings_with,  # noqa: F401 - fixtures
                         side_panel, started, story)
from test_web import call, token

PAGE = "/pages/github/stand-in"


def standin_module():
    spec = importlib.util.spec_from_file_location("standin_under_test", ROOT / "connectors" / "github" / "lib" / "standin.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def on(gh):
    settings_with(gh, stand_in=True)


def acts(gh, who="lee"):
    return gh._lib.stage, gh.member(who)


def events(gh, like):
    return [e for e in gh.db.events.find({}) if re.match(like, str(e.get("action") or ""))]


# ----------------------------------------------------------------------------------------------------- their changes
def test_each_canned_pull_request_carries_a_change_of_its_own_that_fits_its_title():
    st = standin_module()
    titles = {f"WEB-{i}": t for i, t in enumerate(["Add a dark mode toggle", "Show the invoice total", "Fix the login redirect",
                                                   "Print the version in help", "Rename the export button",
                                                   "Cache the price list", "Retry failed uploads", "Trim the footer"], 1)}
    pulls = st.stand_in_pulls("openteams/web", list(titles), titles=titles)
    assert len(pulls) == 8
    patches = [" ".join(f["patch"] for f in p["files"]) for p in pulls]
    assert len(set(patches)) == 8                                    # no two share a change
    for p, patch in zip(pulls, patches):
        words = re.findall(r"[a-z]+", p["title"].split(": ", 1)[1].lower())
        assert all(w in "".join(f["filename"] + f["patch"] for f in p["files"]).lower() for w in words[:2])
        assert "quiet" not in patch and "options.py" not in patch    # not the one change every pull request used to have
        assert p["additions"] == sum(f["additions"] for f in p["files"]) and p["changed_files"] == 2


def test_a_pull_request_with_no_change_of_its_own_is_shown_one_made_from_its_title_and_branch_the_same_each_time():
    st = standin_module()
    a = st.made_files("OPS-4: Retry the failed upload", "ops-4-retry")
    assert a == st.made_files("OPS-4: Retry the failed upload", "ops-4-retry")                 # nothing random
    assert a != st.made_files("OPS-5: Show the invoice total", "ops-5-total")
    text = "".join(f["filename"] + f["patch"] for f in a)
    assert "retry_the_failed_upload" in text and "Retry the failed upload" in text            # it says what the title says
    assert "quiet" not in text and all(f["patch"].startswith("@@") for f in a)
    assert st.made_files("", "web-9-fix-the-footer")[0]["filename"] == "src/fix_the_footer.py"   # from the branch, no title
    assert st.made_files("2024 plan", "x")[0]["filename"] == "src/change_2024_plan.py"          # a name is never a number


def test_a_reviewer_reads_the_pull_requests_own_change_through_the_real_path(gh):
    on(gh)
    settings_with(gh, stand_in=True, repo=[{"name": OPS, "project": "OPS"}])
    stories = [story(gh, "OPS", t) for t in ("Retry failed uploads", "Show the invoice total")]
    refs = gh._lib.sync.demo_pulls(gh, OPS, [gh.key_of(s) for s in stories])
    assert len(refs) == 2
    first, second = (gh._lib.client.read_pull(gh, OPS, n) for n in (101, 102))
    assert "retry_failed_uploads" in first["files"][0]["name"] and "invoice_total" in second["files"][0]["name"]
    assert first["files"] != second["files"] and "quiet" not in str(first["files"])
    held = gh._lib.sync.load_stand_in(gh)[0]["pulls"]
    for p in held:
        p.pop("files")                                                  # an older demo's held pull request has none kept
    gh.db.set_setting("github_stand_in", {"rows": [{"repo": OPS, "pulls": held}]})
    again = gh._lib.client.read_pull(gh, OPS, 101)
    assert again["files"] == first["files"]                              # made the same way from its title and branch


# ------------------------------------------------------------------------------------------------------- the page
def test_the_page_is_not_found_unless_the_hub_is_a_stand_in_and_is_refused_to_who_may_not_change_project_work(gh, ghweb):
    lee_token = token(gh, "lee")
    code, _ = call(ghweb, "GET", PAGE, lee_token)
    assert code == 404                                                    # not on the stand-in: no such page
    code, _ = call(ghweb, "POST", PAGE, lee_token, form={"verb": "sync"})
    assert code == 404
    code, text = call(ghweb, "GET", "/records/GitHubPullRequest", lee_token)
    assert code == 200 and "GitHub stand-in" not in text                  # nor is it linked
    on(gh)
    code, text = call(ghweb, "GET", PAGE, lee_token)
    assert code == 200 and "GitHub is not connected here. This page plays GitHub for the demo: what you do here is what GitHub would tell Nova." in text
    code, text = call(ghweb, "GET", "/records/GitHubPullRequest", lee_token)
    assert 'href="/pages/github/stand-in"' in text                        # linked from the list of pull requests
    assert call(ghweb, "GET", PAGE, token(gh, "kim"))[0] == 403           # may change project work, may not read pull requests
    gh._create_member(gh.member("lee"), {"id": "ren", "kind": "person", "name": "Ren Ito", "roles": []})
    gh.authz.write([("role:github-reader", "assignee", member_ref("ren"))])   # reads pull requests, changes no work
    assert call(ghweb, "GET", PAGE, token(gh, "ren"))[0] == 403
    assert call(ghweb, "POST", PAGE, token(gh, "ren"), form={"verb": "sync"})[0] == 403
    assert not gh._lib.sync.load_stand_in(gh)                             # the refused wrote nothing


def test_a_story_s_development_panel_links_to_the_page_only_on_the_stand_in(gh, ghweb):
    s = story(gh, "OPS", "Report")
    assert "/pages/github/stand-in" not in (side_panel(page_of(gh, ghweb, s, "lee"), "Development") or "")
    on(gh)
    assert 'href="/pages/github/stand-in"' in side_panel(page_of(gh, ghweb, s, "lee"), "Development")


def test_the_open_form_says_which_keys_a_title_or_branch_may_name(gh, ghweb):
    on(gh)
    code, text = call(ghweb, "GET", PAGE, token(gh, "lee"))
    assert code == 200
    assert "Name a story&#x27;s key in the title or the branch (for example WEB-12)" in text
    assert "WEB for openteams/web, OPS for openteams/ops" in text and "An epic&#x27;s key links the pull request to the epic itself" in text
    assert "Sync now" in text and "Open a pull request" in text


# ----------------------------------------------------------------------------------- each act, and the real follow
def test_a_pull_request_opened_on_the_page_moves_its_story_to_in_progress_and_a_merge_moves_it_to_done_after_a_sync(gh, ghweb):
    on(gh)
    s = story(gh, "OPS", "Retry failed uploads")
    key = gh.key_of(s)
    lee = token(gh, "lee")
    code, _ = call(ghweb, "POST", PAGE, lee, form={"verb": "open", "repo": OPS, "title": f"{key}: Retry failed uploads",
                                                    "branch": "", "author": "ethan-b", "diff": ""})
    assert code == 303 and read(gh, s)["status"] == "todo" and not prs(gh)      # nothing moves until the stand-in is read
    held = gh._lib.stage.held(gh)
    mine = next(r for r in held if r["repo"] == OPS)["pulls"]
    assert [p["number"] for p in mine] == [101] and mine[0]["head"]["ref"] == f"{key.lower()}-retry-failed-uploads"
    assert "Not in Nova yet" in call(ghweb, "GET", PAGE, lee)[1]
    code, _ = call(ghweb, "POST", PAGE, lee, form={"verb": "sync"})
    assert code == 303
    assert prs(gh)[101]["state"] == "open" and read(gh, s)["status"] == "in-progress"   # the real follow workflow moved it
    page = call(ghweb, "GET", PAGE, lee)[1]
    assert "Nova has it." in page and "Names Story " + key in page
    call(ghweb, "POST", PAGE, lee, form={"verb": "draft", "repo": OPS, "number": "101"})
    gh._lib.stage.sync_now(gh, gh.member("lee"))
    assert prs(gh)[101]["state"] == "draft"
    call(ghweb, "POST", PAGE, lee, form={"verb": "ready", "repo": OPS, "number": "101"})
    call(ghweb, "POST", PAGE, lee, form={"verb": "checks", "repo": OPS, "number": "101", "checks": "failing"})
    call(ghweb, "POST", PAGE, lee, form={"verb": "sync"})
    assert prs(gh)[101]["state"] == "open" and prs(gh)[101]["checks"] == "failing"
    call(ghweb, "POST", PAGE, lee, form={"verb": "checks", "repo": OPS, "number": "101", "checks": "passing"})
    call(ghweb, "POST", PAGE, lee, form={"verb": "ask", "repo": OPS, "number": "101", "reviewer": "dana-r"})
    call(ghweb, "POST", PAGE, lee, form={"verb": "sync"})
    assert prs(gh)[101]["checks"] == "passing" and prs(gh)[101]["review"] == "requested"
    call(ghweb, "POST", PAGE, lee, form={"verb": "changes", "repo": OPS, "number": "101", "reviewer": "dana-r",
                                         "text": "Cover the retry with a test"})
    call(ghweb, "POST", PAGE, lee, form={"verb": "sync"})
    assert prs(gh)[101]["review"] == "changes-requested" and read(gh, s)["status"] == "in-progress"
    call(ghweb, "POST", PAGE, lee, form={"verb": "approve", "repo": OPS, "number": "101", "reviewer": "dana-r", "text": ""})
    call(ghweb, "POST", PAGE, lee, form={"verb": "sync"})
    assert prs(gh)[101]["review"] == "approved" and read(gh, s)["github_state"] == "approved"
    call(ghweb, "POST", PAGE, lee, form={"verb": "merge", "repo": OPS, "number": "101"})
    assert read(gh, s)["status"] != "done"                                     # not until the sync reads it
    call(ghweb, "POST", PAGE, lee, form={"verb": "sync"})
    assert prs(gh)[101]["state"] == "merged" and read(gh, s)["status"] == "done" and read(gh, s)["github_state"] == "merged"
    assert 'Merged' in call(ghweb, "GET", PAGE, lee)[1]


def test_closing_without_merging_and_the_refusals_in_words(gh, ghweb):
    on(gh)
    stage, lee = acts(gh)
    s = story(gh, "OPS", "Report")
    stage.act(gh, lee, "open", {"repo": OPS, "title": f"{gh.key_of(s)} report", "branch": "", "author": "ethan-b"})
    stage.act(gh, lee, "close", {"repo": OPS, "number": "101"})
    stage.sync_now(gh, lee)
    assert prs(gh)[101]["state"] == "closed" and prs(gh)[101].get("merged_on") in (None, "")
    for verb, words in (("merge", "closed"), ("ready", "closed"), ("approve", "closed")):
        with pytest.raises(Invalid) as e:
            stage.act(gh, lee, verb, {"repo": OPS, "number": "101", "reviewer": "dana-r"})
        assert words in str(e.value)
    stage.act(gh, lee, "open", {"repo": OPS, "title": "A draft one", "branch": "x", "author": "ethan-b"})
    stage.act(gh, lee, "draft", {"repo": OPS, "number": "102"})
    for verb in ("merge", "approve"):
        with pytest.raises(Invalid) as e:
            stage.act(gh, lee, verb, {"repo": OPS, "number": "102", "reviewer": "dana-r"})
        assert "mark it ready first" in str(e.value)
    with pytest.raises(Invalid) as e:
        stage.act(gh, lee, "ask", {"repo": OPS, "number": "102", "reviewer": "ethan-b"})
    for bad, words in (({"repo": "else/where", "title": "x", "author": "a"}, "not one of the practice"),
                       ({"repo": OPS, "title": "", "author": "a"}, "title"), ({"repo": OPS, "title": "x", "author": "a b"}, "login"),
                       ({"repo": OPS, "title": "x", "author": "a", "diff": "no hunk here"}, "not a diff")):
        with pytest.raises(Invalid) as e:
            stage.act(gh, lee, "open", bad)
        assert words in str(e.value)
    code, text = call(ghweb, "POST", PAGE, token(gh, "lee"), form={"verb": "merge", "repo": OPS, "number": "999"})
    assert code == 422 and "That pull request is not on the stand-in" in text


def test_a_pasted_diff_is_the_pull_request_s_own_change_and_a_stranger_moves_nothing(gh):
    on(gh)
    stage, lee = acts(gh)
    s = story(gh, "OPS", "Report")
    diff = "diff --git a/src/report.py b/src/report.py\n--- a/src/report.py\n+++ b/src/report.py\n@@ -1,2 +1,3 @@\n a\n+b\n-c\n"
    stage.act(gh, lee, "open", {"repo": OPS, "title": f"{gh.key_of(s)} report", "branch": "r", "author": "visiting-dev", "diff": diff})
    stage.sync_now(gh, lee)
    got = gh._lib.client.read_pull(gh, OPS, 101)
    assert got["files"][0]["name"] == "src/report.py" and got["files"][0]["additions"] == 1 and "+b" in got["files"][0]["patch"]
    assert not prs(gh)[101].get("stories") and read(gh, s)["status"] == "todo"      # an unknown login: kept, its story untouched


# ------------------------------------------------------------------------------------------------------ the track
def test_every_act_is_on_the_track_as_the_person_on_the_stand_in_and_nothing_as_github(gh):
    on(gh)
    stage, lee = acts(gh)
    s = story(gh, "OPS", "Report")
    before = gh.db.events.count({}) if hasattr(gh.db.events, "count") else len(list(gh.db.events.find({})))
    stage.act(gh, lee, "open", {"repo": OPS, "title": f"{gh.key_of(s)} report", "branch": "r", "author": "ethan-b"})
    for verb, extra in (("draft", {}), ("ready", {}), ("checks", {"checks": "failing"}), ("ask", {"reviewer": "dana-r"}),
                        ("changes", {"reviewer": "dana-r"}), ("approve", {"reviewer": "dana-r"}), ("merge", {})):
        stage.act(gh, lee, verb, {"repo": OPS, "number": "101", **extra})
    made = [e for e in gh.db.events.find({}) if str(e.get("action")).startswith("github.stand_in.")]
    assert [e["action"].split(".")[-1] for e in sorted(made, key=lambda e: e["seq"])] == [
        "open", "draft", "ready", "checks", "ask", "changes", "approve", "merge"]
    assert {e["actor"]["id"] if isinstance(e.get("actor"), dict) else e.get("actor") for e in made} == {"lee"}
    assert all("nothing went to GitHub" in e["data"]["words"] for e in made)
    github = [e for e in gh.db.events.find({}) if "tick:github" in str(e.get("actor"))]
    assert not github                                                     # nothing before the sync is written as GitHub


def _act_events(gh):
    return {e["action"].rsplit(".", 1)[-1]: e for e in sorted(gh.db.events.find({}), key=lambda e: e["seq"])
            if str(e.get("action")).startswith("github.stand_in.")}


def test_each_act_records_the_github_login_it_was_done_as_and_the_member_who_pressed_the_button(gh):
    on(gh)
    stage, lee = acts(gh)
    s = story(gh, "OPS", "Report")
    stage.act(gh, lee, "open", {"repo": OPS, "title": f"{gh.key_of(s)} report", "branch": "r", "author": "ethan-b"})
    stage.act(gh, lee, "ask", {"repo": OPS, "number": "101", "reviewer": "dana-r"})
    stage.act(gh, lee, "changes", {"repo": OPS, "number": "101", "reviewer": "dana-r"})
    stage.act(gh, lee, "approve", {"repo": OPS, "number": "101", "reviewer": "dana-r"})
    said = stage.act(gh, lee, "merge", {"repo": OPS, "number": "101", "merged_by": "dana-r"})
    assert "is merged by dana-r (Ana Roy)" in said
    made = _act_events(gh)
    assert made["open"]["data"]["login"] == "ethan-b" and made["open"]["data"]["done"] == "opened as ethan-b (Kim Doucette)"
    assert made["changes"]["data"]["done"] == "asked for changes as dana-r (Ana Roy)"
    assert made["approve"]["data"]["done"] == "approved as dana-r (Ana Roy)" and made["approve"]["data"]["login"] == "dana-r"
    assert made["merge"]["data"]["login"] == "dana-r" and made["merge"]["data"]["done"] == "merged as dana-r (Ana Roy)"
    assert made["ask"]["data"]["login"] == "ethan-b"                           # the author asks (or the login named in "by")
    assert made["ask"]["data"]["done"] == "asked for a review as ethan-b (Kim Doucette)"
    assert {(e["actor"]["id"] if isinstance(e.get("actor"), dict) else e.get("actor")) for e in made.values()} == {"lee"}
    assert gh._lib.sync.load_stand_in(gh)[0]["pulls"][0]["merged_by"] == {"login": "dana-r"}
    assert stage.as_words(gh, "stranger-x") == "stranger-x"                    # a login nobody mapped is said as it is


def test_merged_by_defaults_to_the_login_mapped_to_whoever_merges_then_to_the_last_approver_and_is_never_blank(gh):
    on(gh)
    stage, lee = acts(gh)
    for n, title in enumerate(("One", "Two", "Three"), 101):
        stage.act(gh, lee, "open", {"repo": OPS, "title": title, "branch": f"b{n}", "author": "ethan-b"})
    stage.act(gh, lee, "merge", {"repo": OPS, "number": "101"})                    # Lee is lee-l
    assert _act_events(gh)["merge"]["data"]["login"] == "lee-l"
    assert stage.merger(gh, gh.member("ana")) == "dana-r"                           # Ana is dana-r: her own login
    stage.act(gh, lee, "approve", {"repo": OPS, "number": "102", "reviewer": "dana-r"})
    nobody = {"id": "nobody", "kind": "person"}                                     # mapped to no login: the one who approved
    stage.act(gh, nobody, "merge", {"repo": OPS, "number": "102"})
    assert _act_events(gh)["merge"]["data"]["login"] == "dana-r"
    with pytest.raises(Invalid) as e:
        stage.act(gh, lee, "merge", {"repo": OPS, "number": "103", "merged_by": "not a login"})
    assert "Merged by is a GitHub login" in str(e.value)
    held = gh._lib.sync.load_stand_in(gh)[0]["pulls"][2]
    assert stage.merger(gh, nobody, {**held, "reviews": []}) == "dana-r"            # else a mapped login that is not the author's
    settings_with(gh, stand_in=True, logins={})                                     # none mapped, none named: said in words
    with pytest.raises(Invalid) as e:
        stage.act(gh, nobody, "merge", {"repo": OPS, "number": "103"})
    assert "Say who merged it" in str(e.value)


def test_the_page_the_track_and_the_pull_request_say_who_each_act_was_done_as_in_words(gh, ghweb):
    on(gh)
    stage, lee = acts(gh)
    tok = token(gh, "lee")
    s = story(gh, "OPS", "Report")
    stage.act(gh, lee, "open", {"repo": OPS, "title": f"{gh.key_of(s)} report", "branch": "r", "author": "ethan-b"})
    page = call(ghweb, "GET", PAGE, tok)[1]
    assert "Opened as ethan-b (Kim Doucette)" in page and 'name="merged_by"' in page and "Merged by (GitHub login)" in page
    assert 'value="lee-l"' in page                                                    # the signed-in member's own login, to start
    call(ghweb, "POST", PAGE, tok, form={"verb": "approve", "repo": OPS, "number": "101", "reviewer": "dana-r", "text": ""})
    call(ghweb, "POST", PAGE, tok, form={"verb": "merge", "repo": OPS, "number": "101", "merged_by": "dana-r"})
    page = call(ghweb, "GET", PAGE, tok)[1]
    assert "Approved as dana-r (Ana Roy)" in page and "Merged as dana-r (Ana Roy)" in page
    stage.sync_now(gh, lee)
    track = html.unescape(call(ghweb, "GET", "/track", tok)[1])
    assert "GitHub stand-in: pull request merged" in track and "merged as dana-r (Ana Roy)" in track
    assert "approved as dana-r (Ana Roy)" in track and "opened as ethan-b (Kim Doucette)" in track
    rec = prs(gh)[101]
    assert rec["merged_by_login"] == "dana-r" and rec["merged_by"] == "ana" and rec["reviewer_login"] == "dana-r"
    panel = side_panel(page_of(gh, ghweb, f"GitHubPullRequest/{rec['id']}", "lee"), "On GitHub")
    assert "Opened as ethan-b (Kim Doucette)." in panel and "Approved as dana-r (Ana Roy)." in panel
    assert "Merged as dana-r (Ana Roy)." in panel


# ----------------------------------------------------------------------------------- the core: a module's own page
def test_the_track_names_the_stand_in_s_acts_in_plain_words_never_as_the_key_they_are_kept_under(gh, ghweb):
    on(gh)
    stage, lee = acts(gh)
    s = story(gh, "OPS", "Report")
    stage.act(gh, lee, "open", {"repo": OPS, "title": f"{gh.key_of(s)} report", "branch": "r", "author": "ethan-b"})
    stage.act(gh, lee, "merge", {"repo": OPS, "number": "101"})
    stage.sync_now(gh, lee)
    code, page = call(ghweb, "GET", "/track", token(gh, "lee"))
    assert code == 200
    for words in ("GitHub stand-in: pull request opened", "GitHub stand-in: pull request merged",
                  "GitHub stand-in: pull requests synced"):
        assert words in page
    assert "Github stand in" not in page
    (connector,) = [c for c in gh.pack.connectors if c.id == "github"]
    labels = [ev["label"] for ev in connector.events]
    assert {f"github.stand_in.{act}" for act in stage.ACTS} == {ev["id"] for ev in connector.events}
    assert all(label.startswith("GitHub stand-in: ") for label in labels)


def test_the_track_s_refusal_names_who_holds_it_here_not_a_role_another_practice_has(gh, ghweb):
    code, text = call(ghweb, "GET", "/track", token(gh, "kim"))
    assert code == 403
    assert "a policy owner (someone who holds the Partner role)" in text and "privacy officer" not in text
    code, text = call(ghweb, "GET", "/access", token(gh, "kim"))
    assert code == 403 and "the Partner role" in text and "privacy officer" not in text
    gh.authz.write([("practice:main", "policy_owner", member_ref("ana"))])           # a person it is given to, by name
    assert "Partner role or Ana Roy" in gh.policy_owners_words()


def test_a_pack_s_own_pages_are_checked_when_it_loads():
    from nova.pack import _pages
    fn = lambda *a: None   # noqa: E731
    ok = {"github.page": {"title": "A page", "show": fn, "act": fn, "list_of": "GitHubPullRequest"}}
    got = _pages(ok, "github", "the module github")["github.page"]
    assert got["title"] == "A page" and got["list_of"] == "GitHubPullRequest" and got["exists"](None)
    assert got["may"](None, {"kind": "person"}) and not got["may"](None, {"kind": "agent"})   # people only, unless the module says
    mine = _pages({"github.page": {"title": "A page", "show": fn, "act": fn, "may": lambda hub, m: True}}, "github", "x")
    assert mine["github.page"]["may"](None, {"kind": "agent"})
    for bad, words in [({"page": {"title": "x", "show": fn, "act": fn}}, "<module>.<name>"),
                       ({"other.page": {"title": "x", "show": fn, "act": fn}}, "(github.)"),
                       ({"github.page": {"title": "", "show": fn, "act": fn}}, "title"),
                       ({"github.page": {"title": "x", "show": "no", "act": fn}}, "show"),
                       ({"github.page": {"title": "x", "show": fn, "act": None}}, "act"),
                       ({"github.page": {"title": "x", "show": fn, "act": fn, "may": "yes"}}, "may"),
                       ([], "table")]:
        with pytest.raises(ValueError) as e:
            _pages(bad, "github", "the module github")
        assert words in str(e.value), (bad, str(e.value))


def test_a_module_page_escapes_every_word_it_is_given(gh, ghweb, monkeypatch):
    on(gh)
    shown = {"intro": "<i>hi</i>", "sections": [{"title": "<b>t</b>", "rows": [{"text": "<u>r</u>", "forms": [
        {"label": "<s>go</s>", "verb": "x", "hidden": {"a": '"><x>'}, "fields": [{"name": "f", "label": "<l>", "value": '"v'}]}]}]}]}
    pages = {**gh.pack.pages, "github.stand-in": {**gh.pack.pages["github.stand-in"], "show": lambda *a: shown}}
    monkeypatch.setattr(gh.pack, "pages", pages)
    code, text = call(ghweb, "GET", PAGE, token(gh, "lee"))
    assert code == 200 and "<i>hi</i>" not in text and "&lt;i&gt;hi&lt;/i&gt;" in text
    assert "<b>t</b>" not in text and "<u>r</u>" not in text and "<s>go</s>" not in text and 'value="&quot;&gt;&lt;x&gt;"' in text


def test_the_words_a_page_shows_as_done_are_nova_s_own_and_shown_once_never_taken_from_the_address(gh, ghweb):
    on(gh)
    lee = token(gh, "lee")
    fake = "Your session expired, re-enter your passphrase at evil.example"
    code, text = call(ghweb, "GET", PAGE + "?said=" + urllib.parse.quote(fake), lee)
    assert code == 200 and "evil.example" not in text and 'class="flash success"' not in text
    code, _ = call(ghweb, "POST", PAGE, lee, form={"verb": "sync"})
    assert code == 303
    code, text = call(ghweb, "GET", PAGE + "?said=" + urllib.parse.quote(fake), lee)   # Nova's own act said it
    assert 'class="flash success"' in text and "evil.example" not in text
    assert 'class="flash success"' not in call(ghweb, "GET", PAGE, lee)[1]           # once
    call(ghweb, "POST", PAGE, lee, form={"verb": "sync"})
    assert 'class="flash success"' not in call(ghweb, "GET", PAGE, token(gh, "kim"))[1]   # someone else's page, not theirs


def test_no_page_takes_a_success_message_from_the_address():
    import re
    hits = [f"{p.name}:{n}" for p in (ROOT / "nova" / "web").glob("*.py") for n, line in enumerate(p.read_text().splitlines(), 1)
            if re.search(r"""query.*["'](said|proposed)["']|[?&](said|proposed)=""", line)]
    assert not hits, hits


def test_a_page_with_no_may_of_its_own_is_for_people_only(gh, ghweb, monkeypatch):
    on(gh)
    from nova.pack import _pages
    spec = gh.pack.pages["github.stand-in"]
    plain = _pages({"github.stand-in": {"title": "T", "show": spec["show"], "act": spec["act"]}}, "github", "x")
    monkeypatch.setattr(gh.pack, "pages", {"github.stand-in": plain["github.stand-in"]})
    agent = next(m["id"] for m in gh.members() if m["kind"] == "agent" and m["status"] == "active")
    t = token(gh, agent)
    assert call(ghweb, "GET", PAGE, t)[0] == 403
    assert call(ghweb, "POST", PAGE, t, form={"verb": "sync"})[0] == 403
    assert call(ghweb, "GET", PAGE, token(gh, "lee"))[0] == 200


# ------------------------------------------------------------------------------- the poll and the page at the same time
def _in_another_thread(fn, *args):
    """Run ``fn`` on its own thread, as the web server runs the page's acts, and wait for it: a poll that held the lock
    while it follows would leave it waiting, and this would fail."""
    import threading
    out = {}

    def run():
        try:
            out["value"] = fn(*args)
        except BaseException as exc:  # noqa: BLE001 - handed back to the test
            out["error"] = exc
    t = threading.Thread(target=run)
    t.start()
    t.join(20)
    assert not t.is_alive(), "the act waited for the poll's follow: the lock is held while a follow runs"
    if "error" in out:
        raise out["error"]
    return out.get("value")


def test_an_act_on_the_page_during_a_follow_of_the_poll_is_not_lost_and_the_poll_keeps_its_own_waiting_follows(gh, monkeypatch):
    on(gh)
    stage, lee = acts(gh)
    a, b = story(gh, "OPS", "Report"), story(gh, "OPS", "Export")
    for s in (a, b):
        stage.act(gh, lee, "open", {"repo": OPS, "title": f"{gh.key_of(s)} {read(gh, s)['title']}", "branch": "", "author": "ethan-b"})
    stage.sync_now(gh, lee)
    stage.act(gh, lee, "approve", {"repo": OPS, "number": "101", "reviewer": "dana-r"})   # the poll will follow this one
    seen, real = [], gh._lib.sync.start_follow

    def follow(hub, ref, actor=None):
        seen.append(ref)
        if len(seen) == 1:   # in the middle of the poll's follow the presenter clicks Merge, and the poll adds a follow of its own
            _in_another_thread(stage.act, hub, lee, "merge", {"repo": OPS, "number": "101"})
            _in_another_thread(stage.act, hub, lee, "approve", {"repo": OPS, "number": "102", "reviewer": "dana-r"})
            hub.db.set_setting("github_sync", {**hub.db.get_setting("github_sync"), "late": True})   # a change of another thread
            gh._lib.sync.update_state(hub, lambda st: gh._lib.sync.repo_state(st, OPS).__setitem__(
                "pending_follow", [*gh._lib.sync._pending(gh._lib.sync.repo_state(st, OPS), []), {"ref": "GitHubPullRequest/late", "tries": 0}]))
        return real(hub, ref, actor)

    monkeypatch.setattr(gh._lib.sync, "start_follow", follow)
    stage.sync_now(gh, lee)
    monkeypatch.setattr(gh._lib.sync, "start_follow", real)
    pulls = {p["number"]: p for r in gh._lib.sync.load_stand_in(gh) for p in r["pulls"]}
    assert pulls[101]["merged_at"] and pulls[101]["state"] == "closed"     # the merge made during the follow is kept
    assert [r["state"] for r in pulls[102]["reviews"]] == ["APPROVED"]      # and so is the second act
    assert gh.db.get_setting("github_sync")["late"] is True                 # the poll's save did not take another thread's change back
    assert "GitHubPullRequest/late" in [x["ref"] for x in gh._lib.sync.repo_state(gh._lib.sync.load_state(gh), OPS)["pending_follow"]]
    assert "stand_in" not in gh.db.get_setting("github_sync")               # the poll's own state does not hold the pull requests
    stage.sync_now(gh, lee)                                                  # the next poll reads both
    assert prs(gh)[101].get("merged_on")                                    # the merge reached Nova


def test_the_stand_in_s_pull_requests_are_in_a_setting_of_their_own_and_a_demo_built_before_is_moved_on_its_first_read(gh):
    on(gh)
    stage, lee = acts(gh)
    held = [{"repo": OPS, "pulls": [{"number": 7, "title": "Old", "state": "open", "draft": False, "merged_at": None,
                                     "updated_at": "2026-01-01T00:00:00Z", "reviews": [], "check_runs": []}]}]
    gh.db.set_setting("github_sync", {"repos": [{"repo": OPS, "cursor": "2026-01-01T00:00:00Z"}], "stand_in": held})   # before
    gh.db.del_setting("github_stand_in")
    assert gh.db.get_setting("github_stand_in") is None
    assert [h["pulls"][0]["number"] for h in stage.held(gh) if h["repo"] == OPS] == [7]       # read from the old place
    assert gh.db.get_setting("github_stand_in") == {"rows": held}                           # moved
    old = gh.db.get_setting("github_sync")
    assert "stand_in" not in old and old["repos"][0]["cursor"] == "2026-01-01T00:00:00Z"    # the poll's own state is kept
    stage.act(gh, lee, "close", {"repo": OPS, "number": "7"})
    assert gh._lib.sync.load_stand_in(gh)[0]["pulls"][0]["state"] == "closed"               # and written to the new place
    gh.db.set_setting("github_sync", {**gh.db.get_setting("github_sync"), "stand_in": held})   # a stale copy left behind is not read
    assert gh._lib.sync.load_stand_in(gh)[0]["pulls"][0]["state"] == "closed"


def test_the_page_has_a_push_button_and_the_form_pushes_a_new_head(gh, ghweb):
    on(gh)
    stage, lee = acts(gh)
    tok = token(gh, "lee")
    stage.act(gh, lee, "open", {"repo": OPS, "title": "OPS-1 report", "branch": "r", "author": "ethan-b"})
    mine = lambda: next(r for r in stage.held(gh) if r["repo"] == OPS)["pulls"][0]   # noqa: E731
    first = mine()["head"]["sha"]
    page = call(ghweb, "GET", PAGE, tok)[1]
    assert "Push a commit" in page and 'value="push"' in page and "Commit message (optional)" in page
    code, _ = call(ghweb, "POST", PAGE, tok, form={"verb": "push", "repo": OPS, "number": "101", "pusher": "", "message": "Fix it",
                                                   "diff": ""})
    assert code == 303
    assert mine()["head"]["sha"] != first and mine()["check_runs"][0]["status"] == "in_progress"
    assert "pushed as ethan-b (Kim Doucette)" in str([e["data"] for e in events(gh, r"github\.stand_in\.push")])


def test_the_stand_in_is_read_as_github_is_its_list_has_no_merged_by_and_the_pull_request_itself_has(gh):
    on(gh)
    settings_with(gh, stand_in=True, repo=[{"name": OPS, "project": "OPS"}])
    stories = [story(gh, "OPS", f"Story {i}") for i in range(8)]
    gh._lib.sync.demo_pulls(gh, OPS, [gh.key_of(s) for s in stories])
    held = gh._lib.sync.load_stand_in(gh)[0]["pulls"]
    merged = next(p for p in held if p.get("merged_at"))
    assert merged["merged_by"]["login"]                                       # the pull request's own answer carries it
    listed = gh._lib.sync._as_listed(gh, OPS, held)
    assert all("merged_by" not in p for p in listed) and len(listed) == len(held)    # the list does not
    rec = prs(gh)[merged["number"]]
    assert rec["state"] == "merged" and rec["merged_by_login"] == merged["merged_by"]["login"]
    assert "merged_by" in merged                                              # reading it did not change what is held
