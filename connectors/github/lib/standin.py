"""The demo's stand-in for GitHub, as a model has a stand-in: canned pull requests in GitHub's own shapes, so the sync's
own code (``apply_pulls``) and the workflows that follow it run the whole path with no network and no token.

With ``stand_in = true`` in ``[connectors.github]``: ``sync`` makes no call at all; ``demo_pulls`` (lib/sync.py) makes the
canned pull requests against a demo's real story keys; a comment "sent" is kept on its pull request marked as not really
sent (lib/send.py); ``read_pull`` answers from the canned ones. Nothing here is a mock of Nova's own code: only of GitHub.

Every canned pull request carries a small change of its own (``files``, made from what it is called: ``made_files``); one
that has none is shown a change made the same way, never another pull request's. Every canned pull request carries what GitHub says of who opened it (``author_association``): the demo's own people are
MEMBERs. The last scenario, ``stranger``, is one from someone the repository does not know: it names a story and moves
nothing (its stories are left out and the lead is told), and it is made only when the caller names a story for it."""

import hashlib
import re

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


# ------------------------------------------------------------------------------------------------------ its change
def _words(title: str, branch: str) -> list[str]:
    """The words a pull request's change is named from: its title without the story key in front of it, else its branch."""
    plain = re.sub(r"^\s*[A-Za-z][A-Za-z0-9]*-\d+\s*[:\-]?\s*", "", str(title or ""))
    words = re.findall(r"[a-z0-9]+", plain.lower())[:6]
    if not words:
        words = re.findall(r"[a-z0-9]+", re.sub(r"^[a-z][a-z0-9]*-\d+-?", "", str(branch or "").lower()))[:6]
    return words or ["change"]


def _hunk(start: int, rows: list[tuple[str, str]]) -> tuple[str, int, int]:
    """A unified hunk from (op, text) rows (op: ' ', '+' or '-'), with its counts of lines added and taken out."""
    old = sum(1 for o, _ in rows if o in " -")
    new = sum(1 for o, _ in rows if o in " +")
    body = "\n".join(f"{o}{t}" for o, t in rows)
    return (f"@@ -{start},{old} +{start},{new} @@\n{body}\n",
            sum(1 for o, _ in rows if o == "+"), sum(1 for o, _ in rows if o == "-"))


def made_files(title: str, branch: str = "") -> list[dict]:
    """A small, plausible change for a pull request that has none of its own, made from its title and branch alone (no
    model, nothing random: the same words always give the same change): a function named for the title added to a module,
    and a test for it. It says nothing the title does not, so a reader finds no contradiction in it."""
    words = _words(title, branch)
    name = "_".join(words)
    name = f"change_{name}" if name[0].isdigit() else name
    said = re.sub(r"\s+", " ", re.sub(r"^\s*[A-Za-z][A-Za-z0-9]*-\d+\s*[:\-]?\s*", "", str(title or "")).replace('"', "'")
                  .replace("\\", "")).strip()[:80] or " ".join(words)
    h = int(hashlib.sha1(f"{title}\n{branch}".encode()).hexdigest(), 16)
    start = 8 + h % 30
    returns = ("options", "dict(options)", "{**options}")[h % 3]
    patch, add, drop = _hunk(start, [(" ", ""), (" ", ""), ("+", f"def {name}(options):"),
                                     ("+", f'    """{said}."""'), ("+", f"    return {returns}"), ("+", ""),
                                     ("+", ""), (" ", "def main():")])
    test, tadd, tdrop = _hunk(1, [("+", f"from src.{name} import {name}"), ("+", ""), ("+", ""),
                                  ("+", f"def test_{name}():"), ("+", f"    assert {name}({{}}) == {{}}")])
    test = test.replace("@@ -1,0 +1,5 @@", "@@ -0,0 +1,5 @@")
    return [{"filename": f"src/{name}.py", "status": "modified", "additions": add, "deletions": drop, "patch": patch},
            {"filename": f"tests/test_{name}.py", "status": "added", "additions": tadd, "deletions": tdrop, "patch": test}]


def parse_diff(text: str) -> list[dict]:
    """A diff a person pasted (git's own, or one file's hunks) as the files GitHub lists, each with its patch (the hunks)
    and its counts. Raises ValueError, in words, for text that holds no change or is more than a small stand-in needs."""
    text = str(text or "").replace("\r\n", "\n").strip("\n")
    if len(text) > 20000:
        raise ValueError("a diff here is at most 20,000 characters: the demo needs only a small one")
    if "@@" not in text:
        raise ValueError("that is not a diff: it has no @@ line that begins a change")
    files, cur = [], None
    for line in text.split("\n"):
        m = re.match(r"diff --git a/(\S+) b/(\S+)", line)
        if m:
            cur = {"filename": m.group(2), "status": "modified", "additions": 0, "deletions": 0, "hunks": []}
            files.append(cur)
            continue
        if cur is None and line.startswith("@@"):
            cur = {"filename": "changes.txt", "status": "modified", "additions": 0, "deletions": 0, "hunks": []}
            files.append(cur)
        if cur is None:
            continue
        if line.startswith("new file mode"):
            cur["status"] = "added"
        elif line.startswith("deleted file mode"):
            cur["status"] = "removed"
        elif line.startswith("+++ b/") and not cur["hunks"]:
            cur["filename"] = line[6:].strip() or cur["filename"]
        elif line.startswith(("+++", "---", "index ", "similarity ", "rename ", "old mode", "new mode")) and not cur["hunks"]:
            continue
        elif line.startswith("@@") or cur["hunks"]:
            cur["hunks"].append(line)
            if line.startswith("+") and not line.startswith("+++"):
                cur["additions"] += 1
            elif line.startswith("-") and not line.startswith("---"):
                cur["deletions"] += 1
    out = [{"filename": f["filename"], "status": f["status"], "additions": f["additions"], "deletions": f["deletions"],
            "patch": "\n".join(f["hunks"]) + "\n"} for f in files if f["hunks"]]
    if not out:
        raise ValueError("that is not a diff: it has no @@ line that begins a change")
    return out


def sizes(files: list[dict]) -> dict:
    """The counts GitHub's pull request carries for its change."""
    return {"additions": sum(int(f.get("additions") or 0) for f in files),
            "deletions": sum(int(f.get("deletions") or 0) for f in files), "changed_files": len(files)}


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
                "base": {"ref": "main", "repo": {"private": False}}, "body": f"Closes {key}\n\nA canned pull request for the demo.",
                "requested_reviewers": [{"login": reviewer}] if scenario == "review" else [], "requested_teams": [],
                "reviews": [], "check_runs": ok, "combined_status": {"state": "success", "total_count": 0, "statuses": []}}
        if merged:   # GitHub's list has no merged_by: the poll reads it from the pull request's own answer (sync._as_listed)
            pull["merged_by"] = {"login": reviewer}
        pull["files"] = made_files(pull["title"], pull["head"]["ref"])   # its own change, made from what it is called
        pull.update(sizes(pull["files"]))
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
    rows = [r for r in lb.sync.load_stand_in(hub) if str(r.get("repo")).lower() == repo.lower()]
    held = [p for r in rows for p in r.get("pulls") or [] if p.get("number") == number]
    if not held:
        raise ValueError(f"the demo's stand-in for GitHub has no pull request {repo}#{number}")
    pull = held[0]
    files = pull.get("files") or made_files(pull.get("title"), (pull.get("head") or {}).get("ref"))   # one with none of its own
    return lb.client.shape(cfg, repo, pull, pull.get("reviews"), pull.get("check_runs"), pull.get("combined_status"), files)
