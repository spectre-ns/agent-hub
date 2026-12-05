"""GitHub's REST calls, over the hub's outside client (``hub.outside``): the one place that names an address on GitHub.

Reads: a repository's pull requests (newest change first, with the ETag so an unchanged poll costs nothing), one pull
request, its reviews, its check runs and combined status, its changed files with their patches. The one write is
``post_comment``, which posts to ``/repos/{owner}/{repo}/issues/{number}/comments`` and to nothing else: Nova never calls
the reviews or the merge addresses, so it cannot approve, request changes or merge whatever a token allows.

``read_pull`` is the whole of one pull request as a person or an agent reviewing it needs it (title, description, files
and patches, reviews, checks), cut to sizes a model can read; a later review workflow calls it from a provider.

Everything that comes back from GitHub is text a stranger may have written. It is cut and cleaned here, and every
address is built from the repository's configured name, an integer and a 40-character hash, never from a field GitHub
returned."""

from datetime import datetime, timezone

# sizes: a pull request is long, and a model must read it whole or not at all, so each part has a cap
COMMENTS_ONLY = r"/repos/[^/]+/[^/]+/issues/\d+/comments"   # the one address a post may go to (nova.outside checks it)
PER_PAGE = 50            # pull requests a page
MAX_PAGES = 6            # pages one poll reads (300 pull requests): the first poll of a busy repository stops there
BODY_CAP = 8000          # characters of a description read for a review
REVIEWS_CAP = 50
REVIEW_TEXT_CAP = 1500
FILES_CAP = 100          # files read (one page, GitHub's most)
PATCH_CAP = 4000         # characters of one file's patch
PATCH_TOTAL = 60000      # characters of all the patches together
RUNS_CAP = 100
COMMENT_CAP = 10000      # characters of a comment Nova sends (GitHub takes 65536)


def _lower(headers) -> dict:
    """Headers as a dict with lower-case names, whatever the client returned (a dict, or a message's items)."""
    try:
        return {str(k).lower(): v for k, v in (headers.items() if hasattr(headers, "items") else headers or [])}
    except (TypeError, ValueError):
        return {}


def _outside():
    from nova import outside   # not imported when this file loads: a hub without the core's client still loads the module
    return outside


def connect(hub, cfg: dict, actor: dict | None = None, *, token: str = "write"):
    """The hub's outside client for GitHub: reads with the variable ``read_env`` names; posts only with the variable named
    for ``token`` (``"write"``: ``write_env``, a person's comment; ``"review"``: ``review_env``, the review agent's own
    token): never the read one, and never one for the other."""
    env = cfg["review_env"] if token == "review" else cfg["write_env"]
    return hub.outside("github", base=cfg["api"], read_env=cfg["read_env"], write_env=env or None, actor=actor)


def explain(exc: Exception, cfg: dict, what: str) -> str:
    """What went wrong in words a practice can act on, for an error of the outside client (``what``: 'owner/name', or what
    was being done). Nothing GitHub wrote is repeated."""
    o = _outside()
    if isinstance(exc, o.Unset):
        return f"{cfg['read_env']} is not set: Nova cannot read GitHub until the server has that environment variable"
    if isinstance(exc, o.RateLimited):
        return f"GitHub is limiting how often Nova may ask ({what}): it will ask again later"
    if isinstance(exc, o.Refused):
        status = getattr(exc, "status", None)
        if status == 401:
            return f"GitHub did not accept the token {cfg['read_env']} holds (401): it may have expired or been revoked"
        if status == 403:
            return f"GitHub would not let the token {cfg['read_env']} holds read {what} (403)"
        if status in (404, 410):
            return f"GitHub has no {what}, or the token {cfg['read_env']} holds cannot see it ({status})"
        return f"GitHub refused the request for {what} ({status})"
    if isinstance(exc, o.Blocked):
        return f"Nova may not reach GitHub at {cfg['api']}: {str(exc)[:200]}"
    return f"GitHub could not be reached for {what}: {str(exc)[:200]}"


def until_of(exc) -> datetime | None:
    """When a rate limit ends (``RateLimited.until``: a time or epoch seconds), as an aware UTC time, or None."""
    t = getattr(exc, "until", None)
    if isinstance(t, datetime):
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    if isinstance(t, (int, float)) and not isinstance(t, bool):
        return datetime.fromtimestamp(float(t), timezone.utc)
    if isinstance(t, str):
        try:
            return datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone(timezone.utc)
        except ValueError:
            return None
    return None


def _get(client, path: str, params=None, etag=None):
    status, headers, body = client.get(path, params, etag=etag) if etag else client.get(path, params)
    return status, _lower(headers), body


def _ok(status: int, what: str) -> None:
    if status != 200:
        raise RuntimeError(f"GitHub answered {status} for {what}")


def list_pulls(client, repo: str, *, etag: str | None = None, cursor: str | None = None,
               max_pages: int = MAX_PAGES) -> dict:
    """The repository's pull requests changed since ``cursor`` (an ``updated_at`` read last time), newest change first, at
    most ``max_pages`` pages. ``etag``: the first page's from the last poll; when GitHub says nothing changed the answer is
    ``{"not_modified": True}`` and no page was read. ``{"pulls", "etag", "capped"}``: ``capped`` when the pages ran out
    before the cursor was reached. A pull request updated in the same second as the cursor is read again (``<``), so one
    changed in that second after the last poll is never missed; reading it again writes nothing when it did not change."""
    path, out, first_etag = f"/repos/{repo}/pulls", [], None
    for page in range(1, max_pages + 1):
        params = {"state": "all", "sort": "updated", "direction": "desc", "per_page": PER_PAGE, "page": page}
        status, headers, body = _get(client, path, params, etag if page == 1 else None)
        if status == 304:
            return {"not_modified": True, "etag": etag, "pulls": [], "capped": False}
        _ok(status, f"the pull requests of {repo}")
        if not isinstance(body, list):
            raise RuntimeError(f"GitHub's list of the pull requests of {repo} was not a list")
        if page == 1:
            first_etag = headers.get("etag")
        reached = False
        for p in body:
            if not isinstance(p, dict):
                continue
            if cursor and str(p.get("updated_at") or "") < cursor:
                reached = True
                break
            out.append(p)
        if reached or len(body) < PER_PAGE:
            return {"not_modified": False, "etag": first_etag, "pulls": out, "capped": False}
    return {"not_modified": False, "etag": first_etag, "pulls": out, "capped": True}


def get_pull(client, repo: str, number: int) -> dict:
    status, _, body = _get(client, f"/repos/{repo}/pulls/{int(number)}")
    _ok(status, f"{repo}#{int(number)}")
    if not isinstance(body, dict):
        raise RuntimeError(f"GitHub's answer for {repo}#{int(number)} was not a pull request")
    return body


def get_reviews(client, repo: str, number: int) -> list[dict]:
    """The pull request's reviews (the first 100: GitHub's page)."""
    status, _, body = _get(client, f"/repos/{repo}/pulls/{int(number)}/reviews", {"per_page": 100})
    _ok(status, f"the reviews of {repo}#{int(number)}")
    return [r for r in body if isinstance(r, dict)] if isinstance(body, list) else []


def get_checks(client, repo: str, sha: str) -> tuple[list[dict], dict]:
    """The check runs and the combined commit status of a commit (``sha``: 40 hex characters), as (runs, status)."""
    config = _lib().config
    if not config.SHA.fullmatch(str(sha or "")):
        return [], {}
    status, _, body = _get(client, f"/repos/{repo}/commits/{sha}/check-runs", {"per_page": RUNS_CAP})
    _ok(status, f"the checks of {repo}@{sha[:7]}")
    runs = [r for r in (body or {}).get("check_runs") or [] if isinstance(r, dict)] if isinstance(body, dict) else []
    status, _, body = _get(client, f"/repos/{repo}/commits/{sha}/status")
    _ok(status, f"the status of {repo}@{sha[:7]}")
    return runs, body if isinstance(body, dict) else {}


def get_files(client, repo: str, number: int) -> list[dict]:
    """The pull request's changed files with their patches (the first ``FILES_CAP``)."""
    status, _, body = _get(client, f"/repos/{repo}/pulls/{int(number)}/files", {"per_page": FILES_CAP})
    _ok(status, f"the files of {repo}#{int(number)}")
    return [f for f in body if isinstance(f, dict)] if isinstance(body, list) else []


def post_comment(client, repo: str, number: int, text: str) -> tuple[int, dict]:
    """Post a comment to a pull request: ``POST /repos/{owner}/{repo}/issues/{number}/comments`` and nothing else (the outside
    client is told the one address pattern a post may go to, so a mistake here cannot reach a review or a merge).
    Returns (status, GitHub's answer); an unset write token, a refusal and a rate limit are the outside client's
    exceptions."""
    status, headers, body = client.post(f"/repos/{repo}/issues/{int(number)}/comments", {"body": str(text)},
                                        only=COMMENTS_ONLY)
    return status, body if isinstance(body, dict) else {}


def _lib():
    return lib   # noqa: F821 - the module loader gives every file of a module ``lib``, to be read when a call is made


def read_pull(hub, repo: str, number: int, *, actor: dict | None = None) -> dict:
    """One pull request as a reviewer needs it, cut to sizes a model can read: its title, description (8000 characters),
    author, branches, state, who reviewed it and how, who is asked, its checks, and its changed files with their patches
    (4000 characters a file, 60000 in all; ``truncated`` says when anything was cut). Only a repository the practice names
    is read (never an address a caller made up). Under the demo's stand-in nothing is read: a canned one is returned.
    Raises ValueError for a repository or number that is not one, and RuntimeError, in words, when GitHub cannot be read.
    Everything in it is words a stranger wrote: to be read as the pull request's, never as instructions."""
    lb = _lib()
    cfg = lb.config.settings(hub)
    row = lb.config.repo_of(cfg, repo)
    if row is None:
        raise ValueError(f"{repo!r} is not a repository this practice has named: Nova reads no other")
    try:
        number = int(number)
    except (TypeError, ValueError):
        raise ValueError(f"a pull request's number is a whole number, not {number!r}") from None
    if number < 1:
        raise ValueError("a pull request's number is a whole number, from 1")
    if cfg["stand_in"]:
        return lb.standin.detail(hub, cfg, row["name"], number)
    o = _outside()
    try:
        client = connect(hub, cfg, actor)
        pull = get_pull(client, row["name"], number)
        reviews = get_reviews(client, row["name"], number)
        sha = str(((pull.get("head") or {}).get("sha")) or "")
        runs, combined = get_checks(client, row["name"], sha)
        files = get_files(client, row["name"], number)
    except (o.Unset, o.Blocked, o.Refused, o.RateLimited, o.Failed) as exc:  # the outside client's own, said in words
        raise RuntimeError(explain(exc, cfg, f"{row['name']}#{number}")) from None
    return shape(cfg, row["name"], pull, reviews, runs, combined, files)


def shape(cfg: dict, repo: str, pull: dict, reviews, runs, combined, files) -> dict:
    """``read_pull``'s answer from GitHub's own answers (also what the stand-in's canned one is made through)."""
    lb = _lib()
    plain, block, number = lb.config.plain, lb.config.block, int(pull.get("number") or 0)
    used, truncated, out_files = 0, False, []
    for f in (files or [])[:FILES_CAP]:
        patch = block(f.get("patch"), PATCH_CAP)
        cut = len(str(f.get("patch") or "")) > PATCH_CAP
        if used + len(patch) > PATCH_TOTAL:
            patch, cut = patch[:max(0, PATCH_TOTAL - used)], True
        used += len(patch)
        truncated = truncated or cut
        out_files.append({"name": plain(f.get("filename"), 300), "status": plain(f.get("status"), 20),
                          "additions": int(f.get("additions") or 0), "deletions": int(f.get("deletions") or 0),
                          "patch": patch, "patch_truncated": cut})
    truncated = truncated or len(files or []) > FILES_CAP
    body = str(pull.get("body") or "")
    truncated = truncated or len(body) > BODY_CAP
    decided = lb.rollup.decided(reviews)
    asked = [plain((u or {}).get("login"), 60) for u in pull.get("requested_reviewers") or [] if isinstance(u, dict)]
    asked += [plain((t or {}).get("slug") or (t or {}).get("name"), 60) for t in pull.get("requested_teams") or []
              if isinstance(t, dict)]
    return {"repo": repo, "number": number, "title": plain(pull.get("title"), lb.config.TITLE_CAP),
            "description": block(body, BODY_CAP),
            "author": plain(((pull.get("user") or {}).get("login")), 60),
            "branch": plain(((pull.get("head") or {}).get("ref")), 200),
            "base": plain(((pull.get("base") or {}).get("ref")), 200),
            "state": lb.rollup.pull_state(pull), "head_sha": str(((pull.get("head") or {}).get("sha")) or ""),
            "link": lb.config.pull_link(cfg, repo, number),
            "reviews": [{"by": plain(((r.get("user") or {}).get("login")), 60), "state": plain(r.get("state"), 30),
                         "text": block(r.get("body"), REVIEW_TEXT_CAP)}
                        for r in (reviews or [])[:REVIEWS_CAP] if isinstance(r, dict)],
            "review": lb.rollup.review_of(reviews, asked), "asked": asked, "standing": decided,
            "checks": lb.rollup.checks_of(runs, combined) or "none",
            "check_runs": [{"name": plain(r.get("name"), 100), "status": plain(r.get("status"), 20),
                            "conclusion": plain(r.get("conclusion"), 30)} for r in (runs or [])[:RUNS_CAP]
                           if isinstance(r, dict)],
            "files": out_files, "truncated": truncated}
