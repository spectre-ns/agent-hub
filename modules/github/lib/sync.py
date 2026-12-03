"""Keeping pull requests current: ``apply_pulls`` turns GitHub's pull requests into records (the one path the sync, the
demo's stand-in and a test all go through), and ``sync`` is the clock's poll of the practice's repositories.

``sync(hub, now)`` runs from the core's clock (``TICKS["github.sync"]``, every 30 seconds, outside any transaction) and
is self-throttled to ``poll_seconds``. For each repository it does every read from GitHub first (the changed pull
requests, their reviews and checks, and the checks of open ones again, since a check finishing does not move
``updated_at``), then writes through ``apply_pulls``, then starts ``github-follow`` on each pull request that changed. A
repository that is slow or refused does not stop the others; a rate limit sets ``backoff_until`` and nothing is said
while it lasts; the rest is raised once at the end, so the core logs it as ``tick.failed``.

What is kept between polls, in ``settings["github_sync"]``: ``last_run``, and for each repository its ``cursor`` (the
latest ``updated_at`` read), its first page's ``etag``, ``backoff_until``, ``check_from`` (where the next round of checks
read again starts) and, under the demo's stand-in, the canned pull requests (``stand_in``)."""

import time
from datetime import datetime, timedelta, timezone

SETTING = "github_sync"
ACTOR = {"id": "tick:github.sync", "kind": "automation", "name": "GitHub", "status": "active"}
FOLLOW = "github-follow"
MAX_DETAIL = 30          # pull requests whose reviews and checks one poll reads (the oldest changes first)
MAX_STALE = 30           # open pull requests whose checks one poll reads again
FIRST_PAGES = 1          # a first poll reads the most recent page only: the history before Nova was there is not fetched
BUDGET = 40.0            # seconds of reading one poll spends before it stops and goes on next time
BACKOFF = 60             # seconds to wait when GitHub limits the token and says no time
LISTS = ("stories", "keyed", "hand_linked")   # a record's fields compared as lists of references


# ---------------------------------------------------------------------------------------------------- what is kept
def load_state(hub) -> dict:
    s = hub.db.get_setting(SETTING, {}) or {}
    return {**s, "repos": [dict(r) for r in s.get("repos") or [] if isinstance(r, dict)]}


def save_state(hub, state: dict) -> None:
    hub.db.set_setting(SETTING, state)


def repo_state(state: dict, name: str) -> dict:
    """The repository's own row of the state (made when there is none)."""
    for r in state["repos"]:
        if str(r.get("repo")).lower() == name.lower():
            return r
    r = {"repo": name}
    state["repos"].append(r)
    return r


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse(text) -> datetime | None:
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).astimezone(timezone.utc) if text else None
    except ValueError:
        return None


def instant(hub, now=None) -> datetime:
    """``now`` (a time the clock gave: aware, or the practice's wall time) as an aware UTC time, else the hub's own now."""
    if isinstance(now, datetime):
        if now.tzinfo:
            return now.astimezone(timezone.utc)
        from nova import clock
        return clock.utc(now, hub.engine.zone())
    return hub.engine.instant()


# --------------------------------------------------------------------------------------------------- the one path
def _norm(v):
    """A field's value for comparing: a reference (or a list of them) as its text, a list in order."""
    from nova import schema
    if isinstance(v, list):
        return [schema.ref_of(x) or x for x in v]
    return schema.ref_of(v) or v if isinstance(v, dict) else v


def _same(name: str, old, new) -> bool:
    a, b = _norm(old), _norm(new)
    if name in LISTS:
        return sorted(map(str, a or [])) == sorted(map(str, b or []))
    return (a if a not in ("", []) else None) == (b if b not in ("", []) else None)


def _member(hub, cfg: dict, login: str) -> str | None:
    """The member a GitHub login is mapped to in the practice's settings, when that member is an active person."""
    mid = cfg["logins"].get(str(login or "").lower())
    row = hub.db.members.get(mid) if mid else None
    return mid if row and row.get("kind") == "person" and row.get("status") == "active" else None


def _existing(hub, name: str, numbers=None, states=None) -> dict[int, dict]:
    """The repository's pull requests as records (with their ``id``), by number: only those of ``numbers`` and, with
    ``states``, only those in one of them, asked of the database itself (never every pull request the practice has)."""
    flt = {"type": "PullRequest", "data.repo": name}
    if numbers is not None:
        flt["data.number"] = {"$in": sorted({int(n) for n in numbers})}
    if states is not None:
        flt["data.state"] = {"$in": list(states)}
    out = {}
    for row in hub.db.records.find(flt, fields=["data"]):
        rec = row["data"]
        try:
            out[int(rec["number"])] = rec
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _fields(hub, cfg: dict, row: dict, project: str, p: dict, have: dict | None) -> dict:
    """What a pull request payload says of the record, by field. Parts GitHub's payload did not carry (its reviews, its
    checks) are left as the record has them, and said ``none`` for a new one."""
    lb = lib   # noqa: F821 - the module loader's ``lib``
    name, number = row["name"], int(p["number"])
    head = p.get("head") if isinstance(p.get("head"), dict) else {}
    login = lb.config.login_of((p.get("user") or {}).get("login"))
    title = str(p.get("title") or "")
    branch = str(head.get("ref") or "")
    sha = str(head.get("sha") or "")
    out = {"project": project, "repo": name, "number": number,
           "title": lb.config.plain(title, lb.config.TITLE_CAP) or "(no title)",
           "on_github": lb.config.pull_link(cfg, name, number), "author_login": login,
           "author": _member(hub, cfg, login), "branch": lb.config.plain(branch, 200),
           "state": lb.rollup.pull_state(p), "merged_on": str(p.get("merged_at") or "")[:10] or None}
    if lb.config.SHA.fullmatch(sha):
        out["head_sha"] = sha
    if "reviews" in p or have is None:
        asked = [lb.config.login_of((u or {}).get("login")) for u in p.get("requested_reviewers") or []
                 if isinstance(u, dict)]
        teams = [t for t in p.get("requested_teams") or [] if isinstance(t, dict)]
        out["review"] = lb.rollup.review_of(p.get("reviews"), [a for a in asked if a] + teams)
        standing = list(lb.rollup.decided(p.get("reviews")))
        out["reviewer"] = next((m for m in (_member(hub, cfg, x) for x in [*asked, *reversed(standing)]) if m), None)
    if "check_runs" in p or "combined_status" in p:
        out["checks"] = lb.rollup.checks_of(p.get("check_runs"), p.get("combined_status")) or "none"
    elif have is None:
        out["checks"] = "none"
    for key in ("additions", "deletions", "changed_files"):
        if isinstance(p.get(key), int) and not isinstance(p.get(key), bool):
            out[key] = p[key]
    private = ((p.get("base") or {}).get("repo") or {}).get("private")
    if isinstance(private, bool):
        out["repo_private"] = private
    from nova import schema
    hand = [schema.ref_of(r) for r in (have or {}).get("hand_linked") or [] if schema.ref_of(r)]
    keyed = lb.match.keyed(hub, row["project"], project, title=title, branch=branch, body=p.get("body"))
    out["keyed"] = keyed
    out["stories"] = sorted({*keyed, *hand})
    return out


def _review(cfg: dict, repo_cfg: dict, p: dict, rec: dict | None, new: dict, asked: int) -> tuple[dict, bool]:
    """``new`` (a pull request's fields as read) with whether the review agent is to review it (``review_wanted``) and,
    when it is asked for but not to be, why not (``review_skip``). The second value is True when this poll turns the
    review on (a new start: counted against the hourly cap). A repository that did not opt in is left alone."""
    lb = lib   # noqa: F821
    if repo_cfg.get("review") != "comment":
        if rec and rec.get("review_wanted"):
            new = {**new, "review_wanted": False}   # opted out since: no review is waiting
        return new, False
    merged = {**(rec or {}), **new}
    for key in ("additions", "deletions", "changed_files"):
        if key in p and isinstance(p[key], int):
            merged[key] = p[key]
    ok, why = lb.review.wanted(cfg, repo_cfg, p, merged, recent=asked)
    out = {**new, "review_wanted": ok, "review_skip": None if ok else (why or None)}
    return out, bool(ok and not (rec or {}).get("review_wanted"))


def apply_pulls(hub, repo_cfg: dict, payloads: list[dict], actor: dict, *, now=None) -> list[str]:
    """Turn GitHub's pull requests of one repository into PullRequest records, and return the references of those that
    changed or are new (``"PullRequest/<id>"``). A payload is a pull request as GitHub lists it with its ``reviews``,
    ``check_runs`` and ``combined_status`` attached; one marked ``checks_only`` only brings its checks (for a pull request
    already known). A pull request that is the same as its record writes nothing. Stories a pull request no longer names
    have their GitHub state worked out again. ``repo_cfg``: ``{"name": "owner/name", "project": "WEB"}``."""
    lb = lib   # noqa: F821
    from nova import schema
    cfg = lb.config.settings(hub)
    project = lb.match.project_ref(hub, repo_cfg["project"])
    if project is None:
        raise ValueError(f"{repo_cfg['name']}: there is no project coded {repo_cfg['project']}: make it, or correct the "
                         f"repository's project in [practice.github]")
    numbers = []
    for p in payloads:
        try:
            numbers.append(int(p["number"]))
        except (KeyError, TypeError, ValueError, AttributeError):
            pass
    have = _existing(hub, repo_cfg["name"], numbers)
    t = instant(hub, now)
    stamp = _iso(t)
    state = load_state(hub)
    rs = repo_state(state, repo_cfg["name"])
    starts = [x for x in rs.get("review_starts") or [] if (_parse(x) or t) > t - timedelta(hours=1)]
    asked = len(starts)
    changed, dropped = [], set()
    for p in payloads:
        if not isinstance(p, dict):
            continue
        try:
            number = int(p["number"])
        except (KeyError, TypeError, ValueError):
            continue
        rec = have.get(number)
        if p.get("checks_only"):
            if rec is None:
                continue
            new = {k: v for k, v in {
                "checks": lb.rollup.checks_of(p.get("check_runs"), p.get("combined_status")) or "none",
                "head_sha": ((p.get("head") or {}).get("sha") if lb.config.SHA.fullmatch(
                    str((p.get("head") or {}).get("sha") or "")) else None)}.items() if v is not None}
        else:
            new = _fields(hub, cfg, repo_cfg, project, p, rec)
            new, turned_on = _review(cfg, repo_cfg, p, rec, new, asked)
            if turned_on and rec is not None:
                asked += 1
                starts.append(stamp)
        if rec is None:
            made = hub.create_record(actor, "PullRequest", {k: v for k, v in new.items() if v not in (None, "", False)
                                                            and k != "review_wanted"} | {"seen_at": stamp})
            ref = f"PullRequest/{made['id']}"
            changed.append(ref)
            if new.get("review_wanted"):   # a second write, so the review's own start (an update) sees the new record
                asked += 1
                starts.append(stamp)
                hub.update_record(actor, ref, {**(hub.records.read(*ref.split("/", 1)) or made), "review_wanted": True})
            continue
        diff = {k: v for k, v in new.items() if not _same(k, rec.get(k), v)}
        if "review_wanted" in new and bool(rec.get("review_wanted")) == bool(new["review_wanted"]):
            diff.pop("review_wanted", None)
        if not diff:
            continue
        ref = f"PullRequest/{rec['id']}"
        if "stories" in new:
            dropped |= {r for r in (schema.ref_of(x) for x in rec.get("stories") or []) if r} - set(new["stories"])
        hub.update_record(actor, ref, {**rec, **diff, "seen_at": stamp})
        changed.append(ref)
    if starts != (rs.get("review_starts") or []):   # what the hourly cap counts: kept with the repository's own state
        state = load_state(hub)
        repo_state(state, repo_cfg["name"])["review_starts"] = starts
        save_state(hub, state)
    for issue in sorted(dropped):   # a story the pull request stopped naming: its roll-up without this one
        lb.rollup.settle_issue(hub, issue, actor)
    return changed


def start_follow(hub, ref: str, actor: dict | None = None) -> str | None:
    """Start ``github-follow`` on a pull request that has stories to follow; None when it has none. A failure to start
    is the caller's to report."""
    from nova import schema
    rec = hub.records.read(*ref.split("/", 1))
    if rec is None or not [r for r in rec.get("stories") or [] if schema.ref_of(r)]:
        return None
    return hub.engine.start(actor or ACTOR, FOLLOW, record=ref, via_automation=True)["id"]


# --------------------------------------------------------------------------------------------------------- the poll
def _read_repo(hub, cfg: dict, row: dict, rs: dict, t: datetime, deadline: float) -> tuple[list[dict], dict, set]:
    """Everything one repository needs from GitHub, read before anything is written: (payloads, what to keep after).
    The changed pull requests oldest change first (at most ``MAX_DETAIL``), each with its reviews and checks, then the
    checks of the open ones read again (``updated_at`` does not move when a check finishes). The third is the numbers of
    those read again for their checks alone."""
    lb = lib   # noqa: F821
    o = lb.client._outside()
    name, client = row["name"], lb.client.connect(hub, cfg, ACTOR)
    listed = lb.client.list_pulls(client, name, etag=rs.get("etag"), cursor=rs.get("cursor"),
                                  max_pages=lb.client.MAX_PAGES if rs.get("cursor") else FIRST_PAGES)
    pulls = sorted(listed["pulls"], key=lambda p: str(p.get("updated_at") or ""))
    more = len(pulls) > MAX_DETAIL
    payloads = []
    for p in pulls[:MAX_DETAIL]:
        if time.monotonic() > deadline:
            more = True
            break
        number, sha = int(p["number"]), str(((p.get("head") or {}).get("sha")) or "")
        try:
            p["reviews"] = lb.client.get_reviews(client, name, number)
            p["check_runs"], p["combined_status"] = lb.client.get_checks(client, name, sha)
            if row.get("review") == "comment" and p.get("state") == "open" and not p.get("draft"):
                one = lb.client.get_pull(client, name, number)   # the list has no size: the pull request itself does
                p.update({k: one[k] for k in ("additions", "deletions", "changed_files") if isinstance(one.get(k), int)})
                p["base"] = one.get("base") or p.get("base")
        except o.Refused:   # this one cannot be read in full: it is kept with what the list says, and the rest go on
            p["reviews"], p["check_runs"], p["combined_status"] = [], [], {}
        payloads.append(p)
    keep = {"cursor": max([str(p.get("updated_at") or "") for p in payloads] + [str(rs.get("cursor") or "")]) or None,
            "etag": None if more or listed["capped"] else listed["etag"], "capped": bool(listed["capped"])}
    if listed["not_modified"]:
        keep.update(cursor=rs.get("cursor"), etag=rs.get("etag"))
    seen = {int(p["number"]) for p in payloads}
    picked = []
    openn = sorted((n, r) for n, r in _existing(hub, name, None, ("draft", "open")).items()
                   if n not in seen and r.get("head_sha"))
    if openn:
        start = int(rs.get("check_from") or 0) % len(openn)
        picked = (openn[start:] + openn[:start])[:MAX_STALE]
        keep["check_from"] = (start + len(picked)) % len(openn)
        for n, r in picked:
            if time.monotonic() > deadline:
                break
            try:
                runs, combined = lb.client.get_checks(client, name, r["head_sha"])
            except o.Refused:
                continue
            payloads.append({"number": n, "checks_only": True, "head": {"sha": r["head_sha"]}, "check_runs": runs,
                             "combined_status": combined})
    return payloads, keep, {n for n, _ in picked} if openn else set()


def sync(hub, now=None) -> dict:
    """The clock's poll (``TICKS["github.sync"]``). Returns what it did (``{"changed": [...], ...}``) for a test; raises
    one error, in words, naming each repository that could not be read, so the core logs it."""
    lb = lib   # noqa: F821
    cfg = lb.config.settings(hub)
    if not cfg["repos"]:
        return {"skipped": "no repository is named in [practice.github]"}
    t = instant(hub, now)
    state = load_state(hub)
    last = _parse(state.get("last_run"))
    if last and (t - last).total_seconds() < cfg["poll_seconds"]:
        return {"skipped": "not yet"}
    state["last_run"] = _iso(t)
    save_state(hub, state)
    if cfg["stand_in"]:   # no call at all: what the demo made is read again through the same path (nothing changes)
        changed = []
        for held in state.get("stand_in") or []:
            row = lb.config.repo_of(cfg, held.get("repo"))
            if row:
                changed += apply_pulls(hub, row, held.get("pulls") or [], ACTOR, now=t)
        for ref in changed:
            start_follow(hub, ref)
        return {"stand_in": True, "changed": changed}
    o = lb.client._outside()
    errors, changed, deadline = [], [], time.monotonic() + BUDGET
    for row in cfg["repos"]:
        rs = repo_state(state, row["name"])
        until = _parse(rs.get("backoff_until"))
        if until and until > t:
            continue   # GitHub asked Nova to wait: nothing is asked and nothing is logged
        try:
            payloads, keep, again = _read_repo(hub, cfg, row, rs, t, deadline)
            refs = apply_pulls(hub, row, payloads, ACTOR, now=t)
            state = load_state(hub)   # apply_pulls keeps the repository's review count in it: this poll's changes go on that
            rs = repo_state(state, row["name"])
            rs.update(keep, backoff_until=None)
            save_state(hub, state)
            for ref in refs:
                try:
                    if (hub.records.read(*ref.split("/", 1)) or {}).get("number") in again:
                        continue   # only its checks moved: nothing a story follows
                    start_follow(hub, ref)
                except Exception as exc:  # noqa: BLE001 - said once at the end; the others are still followed
                    errors.append(f"{row['name']}: the follow-up of {ref} did not start: {str(exc)[:200]}")
            changed += refs
        except o.RateLimited as exc:
            until = lb.client.until_of(exc) or t + timedelta(seconds=BACKOFF)
            for r in cfg["repos"]:   # a token's limit is every repository's
                repo_state(state, r["name"])["backoff_until"] = _iso(until)
            save_state(hub, state)
            break
        except (o.Unset, o.Blocked, o.Refused, o.Failed) as exc:
            errors.append(lb.client.explain(exc, cfg, row["name"]))
        except Exception as exc:  # noqa: BLE001 - a repository's trouble does not stop the others
            errors.append(f"{row['name']}: {str(exc)[:300]}")
    if errors:
        raise RuntimeError("; ".join(dict.fromkeys(errors)))
    return {"changed": changed}


# ------------------------------------------------------------------------------------------------------------ the demo
def demo_pulls(hub, repo_name: str, keys, *, authors=None, reviewers=None) -> list[str]:
    """For a demo (``stand_in = true``): make the stand-in's canned pull requests of the repository against the demo's real
    story keys, through ``apply_pulls`` as the sync does, then run ``github-follow`` on each, so the stories move as they
    would. ``keys``: the story key each is for, a table by scenario (``draft``, ``review``, ``changes``, ``approved``,
    ``merged``, ``failing``, ``closed``, ``finished``) or a list in that order. ``authors`` and ``reviewers``: GitHub
    logins (the practice's mapped ones, in turn, when none are given). Returns the references of the pull requests."""
    lb = lib   # noqa: F821
    cfg = lb.config.settings(hub)
    if not cfg["stand_in"]:
        raise ValueError("the demo's canned pull requests are made only where [practice.github] says stand_in = true")
    row = lb.config.repo_of(cfg, repo_name)
    if row is None:
        raise ValueError(f"{repo_name!r} is not a repository named in [practice.github]")
    logins = list(cfg["logins"]) or ["demo-dev"]
    authors = list(authors or logins)
    reviewers = list(reviewers or (logins[1:] + logins[:1] if len(logins) > 1 else ["demo-reviewer"]))
    t = instant(hub)
    pulls = lb.standin.stand_in_pulls(row["name"], keys, authors=authors, reviewers=reviewers, now=_iso(t))
    refs = apply_pulls(hub, row, pulls, ACTOR, now=t)
    state = load_state(hub)
    held = [h for h in state.get("stand_in") or [] if str(h.get("repo")).lower() != row["name"].lower()]
    state["stand_in"] = held + [{"repo": row["name"], "pulls": pulls}]
    save_state(hub, state)
    for ref in refs:
        start_follow(hub, ref)
    return refs
