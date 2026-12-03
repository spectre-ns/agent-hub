"""The demo's stand-in for GitHub, as a model has a stand-in: canned pull requests in GitHub's own shapes, so the sync's
own code (``apply_pulls``) and the workflows that follow it run the whole path with no network and no token.

With ``stand_in = true`` in ``[practice.github]``: ``sync`` makes no call at all; ``demo_pulls`` (lib/sync.py) makes the
canned pull requests against a demo's real story keys; a comment "sent" is kept on its pull request marked as not really
sent (lib/send.py); ``read_pull`` answers from the canned ones. Nothing here is a mock of Nova's own code: only of GitHub.

Every canned pull request carries what GitHub says of who opened it (``author_association``): the demo's own people are
MEMBERs. The last scenario, ``stranger``, is one from someone the repository does not know: it names a story and moves
nothing (its stories are left out and the lead is told), and it is made only when the caller names a story for it."""

import hashlib

# one pull request for each way a story's pull request can stand, in the order a demo names the stories for them
SCENARIOS = ("draft", "review", "changes", "approved", "merged", "failing", "closed", "finished", "stranger")
FIRST_NUMBER = 101
TITLES = {"draft": "Draft the form", "review": "Ready for a look", "changes": "First pass", "approved": "Final touches",
          "merged": "The whole change", "failing": "Try the new totals", "closed": "A different approach",
          "finished": "A late follow-up", "stranger": "A fix from outside"}
STRANGER = "visiting-dev"   # a GitHub login the practice has not mapped, whose pull request the repository does not know
WORDS = "The demo's stand-in for GitHub: nothing left Nova"


def _sha(repo: str, number: int) -> str:
    return hashlib.sha1(f"{repo}#{number}".encode()).hexdigest()


def _keys(keys) -> dict:
    """``keys`` as {scenario: story key}: a table, or a list in the order of SCENARIOS (a shorter one makes fewer)."""
    if isinstance(keys, dict):
        return {s: str(k) for s, k in keys.items() if s in SCENARIOS and k}
    return {s: str(k) for s, k in zip(SCENARIOS, keys or []) if k}


def stand_in_pulls(repo: str = "openteams/web", keys=None, *, authors=None, reviewers=None, now: str | None = None,
                   titles=None) -> list[dict]:
    """The canned pull requests, as GitHub lists them with their reviews and checks attached (``reviews``,
    ``check_runs``, ``combined_status``): a draft, one with review requested, one with changes requested, one approved,
    one merged, one with a failing check, one closed without merging, one opened for a story already finished, and (when
    a story is named for it) one from a stranger. ``keys``: the story key each is for (a table by scenario, or a list in
    order); ``titles``: the story's own title for each key (so a pull request reads like its story); ``authors`` and
    ``reviewers``: GitHub logins, taken in turn (the demo's mapped ones). ``now``: the time they were last changed (ISO)."""
    named = _keys(keys if keys is not None else [f"WEB-{i}" for i in range(1, len(SCENARIOS) + 1)])
    titles = titles or {}
    authors, reviewers = list(authors or ["demo-dev"]), list(reviewers or ["demo-reviewer"])
    at = now or "2026-12-01T12:00:00Z"
    out = []
    for i, scenario in enumerate(SCENARIOS):
        key = named.get(scenario)
        if not key:
            continue
        n = FIRST_NUMBER + i
        stranger = scenario == "stranger"
        author, reviewer = (STRANGER if stranger else authors[i % len(authors)]), reviewers[i % len(reviewers)]
        merged = scenario == "merged"
        review = {"id": 1000 + n, "user": {"login": reviewer}, "author_association": "MEMBER", "submitted_at": at,
                  "body": "Looked it over."}
        ok = [{"name": "tests", "status": "completed", "conclusion": "success"}]
        pull = {"number": n, "title": f"{key}: {titles.get(key) or TITLES[scenario]}",
                "state": "closed" if scenario in ("merged", "closed") else "open", "draft": scenario == "draft",
                "merged_at": at if merged else None, "created_at": at, "updated_at": at,
                "user": {"login": author}, "author_association": "FIRST_TIME_CONTRIBUTOR" if stranger else "MEMBER",
                "head": {"ref": f"{key.lower()}-{scenario}", "sha": _sha(repo, n)},
                "base": {"ref": "main", "repo": {"private": False}}, "additions": 12 + i, "deletions": 3,
                "changed_files": 2, "body": f"Closes {key}\n\nA canned pull request for the demo.",
                "requested_reviewers": [{"login": reviewer}] if scenario == "review" else [], "requested_teams": [],
                "reviews": [], "check_runs": ok, "combined_status": {"state": "success", "total_count": 0, "statuses": []}}
        if scenario == "changes":
            pull["reviews"] = [{**review, "state": "CHANGES_REQUESTED", "body": "Please cover the new case with a test."}]
        elif scenario in ("approved", "merged"):
            pull["reviews"] = [{**review, "state": "APPROVED", "body": "Looks good."}]
        elif scenario == "draft":
            pull["check_runs"] = []
        elif scenario == "failing":
            pull["check_runs"] = [{"name": "tests", "status": "completed", "conclusion": "failure"}]
        out.append(pull)
    return out


def detail(hub, cfg: dict, repo: str, number: int) -> dict:
    """``read_pull``'s answer for a canned pull request (the ones ``demo_pulls`` made), with a canned change to read."""
    lb = lib   # noqa: F821 - the module loader's ``lib``
    rows = [r for r in lb.sync.load_state(hub).get("stand_in") or [] if str(r.get("repo")).lower() == repo.lower()]
    held = [p for r in rows for p in r.get("pulls") or [] if p.get("number") == number]
    if not held:
        raise ValueError(f"the demo's stand-in for GitHub has no pull request {repo}#{number}")
    pull = held[0]
    files = [{"filename": "src/options.py", "status": "modified", "additions": 4, "deletions": 1,
              "patch": "@@ -10,4 +10,7 @@ def run(args):\n     level = args.level\n"
                       "-    return render(level)\n+    if args.quiet:\n+        level = 0\n+    return render(level)\n"}]
    return lb.client.shape(cfg, repo, pull, pull.get("reviews"), pull.get("check_runs"), pull.get("combined_status"), files)
