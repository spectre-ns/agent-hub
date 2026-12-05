"""GitHub: the pull requests of a practice's repositories, followed on the stories they are for. Business data only, and
nothing here knows any one practice: which repositories, which project each belongs to, and which GitHub login is which
member are the practice's own settings (``[connectors.github]``).

What it holds: ``summarize`` (one line for each pull request), ``ACTIONS`` (what its workflows do: settle, assign, move,
tell, link, comment), ``TICKS`` (the poll, every 30 seconds, self-throttled to ``poll_seconds``), ``PANELS`` (a story's
Development panel and a pull request's On GitHub panel) and ``demo``. What other
code may call: ``read_pull`` (a pull request's change and discussion, read live), ``send_comment`` (a comment to GitHub),
``apply_pulls`` (GitHub's pull requests into records, the sync's own path) and ``demo_pulls`` (a demo's canned ones).

Nothing is stored of what GitHub holds but the facts the stories follow: no description, no diff, no comment text of
anyone else's. Nova reads with one token and writes only a comment, with another, and only for a person's confirmed words."""

import re


def summarize(rec: dict) -> str:
    if rec.get("resourceType") != "GitHubPullRequest":
        return ""
    bits = [str(rec.get("state") or "")]
    if rec.get("review") not in (None, "none"):
        bits.append(str(rec["review"]).replace("-", " "))
    if rec.get("checks") not in (None, "none"):
        bits.append(f"checks {rec['checks']}")
    return f"Pull request {rec.get('repo', '')}#{rec.get('number', '')}: {rec.get('title', '')} ({', '.join(b for b in bits if b)})"


# ----------------------------------------------------------------------------------------------------------- actions
def _act(part, name):
    def run(engine, run, step, params, actor):
        return getattr(getattr(lib, part), f"act_{name}")(engine, run, step, params, actor)   # noqa: F821
    run.__name__ = f"act_{name}"
    return run


ACTIONS = {"github.settle": _act("follow", "settle"), "github.settled": _act("follow", "settled"),
           "github.assign": _act("follow", "assign"),
           "github.advance": _act("follow", "advance"), "github.move": _act("follow", "move"),
           "github.tell": _act("follow", "tell"), "github.link": _act("follow", "link"),
           "github.comment": _act("send", "comment"),
           "github.post-review": _act("review", "post_review"), "github.review-recorded": _act("review", "recorded"),
           "github.send-findings": _act("review", "send_findings"), "github.review-handled": _act("review", "handled")}


# ------------------------------------------------------------------------------------------------ the review agent
def _provide_pull(engine, run, step, member):
    return lib.review.provide_pull(engine, run, step, member)   # noqa: F821


def _guard(values, ctx, hub=None):
    return lib.review.guard(values, ctx, hub=hub)   # noqa: F821


def _standin(ctx):
    return lib.review.standin(ctx)   # noqa: F821


def _comment_guard(values, ctx, hub=None):
    return lib.review.comment_guard(values, ctx, hub=hub)   # noqa: F821


def _comment_start(values, ctx, hub=None):
    return lib.review.comment_start(values, ctx, hub=hub)   # noqa: F821


PROVIDERS = {"github-pr": _provide_pull}
GUARDS = {"github-review": _guard, "github-comment": _comment_guard, "github-comment.start": _comment_start}
STANDINS = {"github-review": _standin}

# What the core's check of outside work reads (nova/web_access.py): the provider whose words strangers wrote, and the one
# action that may send an agent's words unread. The review agent posts its findings to the pull request itself.
OUTSIDE = {"github-pr": "the title, description and changes of a pull request, written by whoever opened it"}
UNREAD = {"github.post-review": {"params": ["text", "verdict"],
                                 "words": "posts the review agent's findings as a comment on the pull request the run is about"}}


# ------------------------------------------------------------------------------------------------- record pages
def _development(hub, member, ref, rec):
    out = lib.panel.development(hub, member, ref, rec)   # noqa: F821
    return {**out, "page": "github.stand-in"} if out else out   # a link to the stand-in's page, where there is one


def _on_github(hub, member, ref, rec):
    return lib.panel.pull_request(hub, member, ref, rec)   # noqa: F821


# a story's Development panel (its pull requests, their review and checks, a branch name and commit message to copy) and
# a pull request's On GitHub panel, in the side column of their pages; they read as the person may and write nothing
PANELS = {"github.development": {"of": "Issue", "show": _development},
          "github.on-github": {"of": "GitHubPullRequest", "show": _on_github}}


# ------------------------------------------------------------------------------------------------- the stand-in's page
def _stand_in_there(hub):
    return lib.stage.available(hub)   # noqa: F821


def _stand_in_may(hub, member):
    return lib.stage.may(hub, member)   # noqa: F821


def _stand_in_show(hub, member, query):
    return lib.page.show(hub, member, query)   # noqa: F821


def _stand_in_act(hub, member, verb, fields):
    return lib.stage.act(hub, member, verb, fields)   # noqa: F821


# where ``[connectors.github]`` says ``stand_in = true``, a page that plays GitHub for the demo: open, review, check and merge
# its pull requests; linked from the pull requests' list and a story's Development panel. Anywhere else it is not found.
PAGES = {"github.stand-in": {"title": "GitHub stand-in", "exists": _stand_in_there, "may": _stand_in_may,
                             "show": _stand_in_show, "act": _stand_in_act, "list_of": "GitHubPullRequest"}}


# -------------------------------------------------------------------------------------------------------------- clock
def _poll(hub, now):
    return lib.sync.sync(hub, now)   # noqa: F821


TICKS = {"github.sync": {"every": 30, "run": _poll, "name": "GitHub sync"}}


# ----------------------------------------------------------------------------------- what other code may call
def read_pull(hub, repo: str, number: int, *, actor: dict | None = None) -> dict:
    """A pull request of a configured repository, read live from GitHub (never stored), for an agent or a person to
    review: ``{repo, number, title, state, draft, author, branch, base, description, files: [...], reviews: [...],
    checks, link}``, every text in it cleaned and cut (lib/client.py ``shape``). Raises ValueError, in words, for a
    repository the practice has not named, and RuntimeError for what GitHub or the settings would not allow."""
    return lib.client.read_pull(hub, repo, number, actor=actor)   # noqa: F821


def send_comment(hub, pull_ref: str, text: str, *, signed: bool = True, actor: dict, run: dict | None = None) -> dict:
    """Send a comment to a pull request (the record ``"GitHubPullRequest/<id>"``) as ``actor``: ``{"sent", "why", "real"}``."""
    return lib.send.send_comment(hub, pull_ref, text, signed=signed, actor=actor, run=run)   # noqa: F821


def apply_pulls(hub, repo_cfg: dict, payloads: list[dict], actor: dict, *, now=None) -> list[str]:
    """GitHub's pull requests of one repository (``repo_cfg``: ``{"name": "owner/name", "project": "WEB"}``) into
    GitHubPullRequest records, returning the references of those that changed. The sync's own path; a test or a demo may use it."""
    return lib.sync.apply_pulls(hub, repo_cfg, payloads, actor, now=now)   # noqa: F821


def demo_pulls(hub, repo_name: str, keys, *, authors=None, reviewers=None) -> list[str]:
    """For a demo with ``stand_in = true``: the canned pull requests of ``repo_name`` against the demo's story ``keys``
    (a table by scenario, or a list in order: draft, review, changes, approved, merged, failing, closed, finished),
    followed so the stories move. Returns the pull requests' references."""
    return lib.sync.demo_pulls(hub, repo_name, keys, authors=authors, reviewers=reviewers)   # noqa: F821


def demo(hub) -> None:
    """Nothing is made on its own: it has no repository until a practice names one. A practice's demo calls
    ``demo_pulls`` with its own story keys (the openteams overlay does)."""
