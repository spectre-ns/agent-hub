"""GitHub: the pull requests of a practice's repositories, followed on the stories they are for. Business data only, and
nothing here knows any one practice: which repositories, which project each belongs to, and which GitHub login is which
member are the practice's own settings (``[practice.github]``).

What it holds: ``summarize`` (one line for each pull request), ``ACTIONS`` (what its workflows do: settle, assign, move,
tell, link, comment), ``TICKS`` (the poll, every 30 seconds, self-throttled to ``poll_seconds``) and ``demo``. What other
code may call: ``read_pull`` (a pull request's change and discussion, read live), ``send_comment`` (a comment to GitHub),
``apply_pulls`` (GitHub's pull requests into records, the sync's own path) and ``demo_pulls`` (a demo's canned ones).

Nothing is stored of what GitHub holds but the facts the stories follow: no description, no diff, no comment text of
anyone else's. Nova reads with one token and writes only a comment, with another, and only for a person's confirmed words."""

import re


def summarize(rec: dict) -> str:
    if rec.get("resourceType") != "PullRequest":
        return ""
    bits = [str(rec.get("state") or "")]
    if rec.get("review") not in (None, "none"):
        bits.append(str(rec["review"]).replace("-", " "))
    if rec.get("checks") not in (None, "none"):
        bits.append(f"checks {rec['checks']}")
    return f"Pull request {rec.get('repo', '')}#{rec.get('number', '')}: {rec.get('title', '')} ({', '.join(b for b in bits if b)})"


# ----------------------------------------------------------------------------------------------------------- actions
def _act(name):
    def run(engine, run, step, params, actor):
        return getattr(lib.follow if name != "comment" else lib.send, f"act_{name}")(engine, run, step, params, actor)   # noqa: F821
    run.__name__ = f"act_{name}"
    return run


ACTIONS = {"github.settle": _act("settle"), "github.assign": _act("assign"), "github.advance": _act("advance"),
           "github.move": _act("move"), "github.tell": _act("tell"), "github.link": _act("link"),
           "github.comment": _act("comment")}


# -------------------------------------------------------------------------------------------------------------- clock
def _poll(hub, now):
    return lib.sync.sync(hub, now)   # noqa: F821


TICKS = {"github.sync": {"every": 30, "run": _poll}}


# ----------------------------------------------------------------------------------- what other code may call
def read_pull(hub, repo: str, number: int, *, actor: dict | None = None) -> dict:
    """A pull request of a configured repository, read live from GitHub (never stored), for an agent or a person to
    review: ``{repo, number, title, state, draft, author, branch, base, description, files: [...], reviews: [...],
    checks, link}``, every text in it cleaned and cut (lib/client.py ``shape``). Raises ValueError, in words, for a
    repository the practice has not named, and RuntimeError for what GitHub or the settings would not allow."""
    return lib.client.read_pull(hub, repo, number, actor=actor)   # noqa: F821


def send_comment(hub, pull_ref: str, text: str, *, signed: bool = True, actor: dict, run: dict | None = None) -> dict:
    """Comment on a pull request (the record ``"PullRequest/<id>"``) as ``actor``: ``{"sent", "why", "real"}``."""
    return lib.send.send_comment(hub, pull_ref, text, signed=signed, actor=actor, run=run)   # noqa: F821


def apply_pulls(hub, repo_cfg: dict, payloads: list[dict], actor: dict, *, now=None) -> list[str]:
    """GitHub's pull requests of one repository (``repo_cfg``: ``{"name": "owner/name", "project": "WEB"}``) into
    PullRequest records, returning the references of those that changed. The sync's own path; a test or a demo may use it."""
    return lib.sync.apply_pulls(hub, repo_cfg, payloads, actor, now=now)   # noqa: F821


def demo_pulls(hub, repo_name: str, keys, *, authors=None, reviewers=None) -> list[str]:
    """For a demo with ``stand_in = true``: the canned pull requests of ``repo_name`` against the demo's story ``keys``
    (a table by scenario, or a list in order: draft, review, changes, approved, merged, failing, closed, finished),
    followed so the stories move. Returns the pull requests' references."""
    return lib.sync.demo_pulls(hub, repo_name, keys, authors=authors, reviewers=reviewers)   # noqa: F821


def demo(hub) -> None:
    """Nothing is made on its own: it has no repository until a practice names one. A practice's demo calls
    ``demo_pulls`` with its own story keys (the openteams overlay does)."""
