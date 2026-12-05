"""Keeping pull requests current: ``apply_pulls`` turns GitHub's pull requests into records (the one path the sync, the
demo's stand-in and a test all go through), and ``sync`` is the clock's poll of the practice's repositories.

``sync(hub, now)`` runs from the core's clock (``TICKS["github.sync"]``, every 30 seconds, outside any transaction) and
is self-throttled to ``poll_seconds``. For each repository it does every read from GitHub first (the changed pull
requests, their reviews and checks, and the checks of open ones again, since a check finishing does not move
``updated_at``), then writes through ``apply_pulls``, then starts ``github-follow`` on each pull request that is new or whose
state, review, checks, stories, head or people changed (``FOLLOWED``): a poll that finds nothing of that starts nothing. A
repository that is slow or refused does not stop the others; a rate limit sets ``backoff_until`` and nothing is said
while it lasts; the rest is raised once at the end, so the core logs it as ``tick.failed``.

What is kept between polls, in ``settings["github_sync"]``: ``last_run``, and for each repository its ``cursor`` (the
latest ``updated_at`` read), its first page's ``etag``, ``backoff_until``, ``check_from`` (where the next round of checks
read again starts), ``pending_follow`` (the pull requests written whose ``github-follow`` has not started yet: a poll that
cannot start one keeps it and the next poll starts it again) and, under the demo's stand-in, ``stand_in_told`` (the one
notice that a hub that is not a demo reads nothing from GitHub). The stand-in's canned pull requests are in a setting of their
own, ``settings["github_stand_in"]``, so the poll's saves never write them: the poll only reads them, and the page's acts only
write them. Every change of either setting is a load, a change and a save under one lock (``LOCK``), and never holds it
while a ``github-follow`` runs; a demo built before the split, with its pull requests under ``github_sync``, is moved on its
first read.

Whose pull requests count: a pull request is matched to stories by its keys only when its author is one the practice
mapped (``[connectors.github.logins]``) or GitHub says the repository knows (``author_association`` OWNER, MEMBER or
COLLABORATOR), and a review counts only from such a reviewer; a pull request that names more than ``MAX_KEYS`` stories is
matched to none. Any other is still a pull request record, its stories untouched, and the lead is told once (``held_back``)."""

import threading
import time
from datetime import datetime, timedelta, timezone

SETTING = "github_sync"
STAND_IN_SETTING = "github_stand_in"   # the demo's held pull requests: ``{"rows": [{"repo", "pulls": [...]}]}``
LOCK = threading.RLock()               # the poll (the clock's thread) and the stand-in page's acts (server threads) share the settings
ACTOR = {"id": "tick:github.sync", "kind": "automation", "name": "GitHub", "status": "active"}
FOLLOW = "github-follow"
MAX_DETAIL = 30          # pull requests whose reviews and checks one poll reads (the oldest changes first)
MAX_STALE = 30           # open pull requests whose checks one poll reads again
FIRST_PAGES = 1          # a first poll reads the most recent page only: the history before Nova was there is not fetched
BUDGET = 40.0            # seconds of reading one poll spends before it stops and goes on next time
BACKOFF = 60             # seconds to wait when GitHub limits the token and says no time
FOLLOW_TRIES = 10        # polls a follow that will not start is tried again, before it is given up (and said so)
STAND_IN_NOTICE = ("GitHub is not connected here: Nova reads nothing from GitHub and sends no comment while "
                   "`stand_in = true` is in [connectors.github]. A pack upgrade that takes it out connects it.")
LISTS = ("stories", "keyed", "hand_linked", "held_back")   # a record's fields compared as lists of references


# ---------------------------------------------------------------------------------------------------- what is kept
def load_state(hub) -> dict:
    s = hub.db.get_setting(SETTING, {}) or {}
    return {**s, "repos": [dict(r) for r in s.get("repos") or [] if isinstance(r, dict)]}


def save_state(hub, state: dict) -> None:
    hub.db.set_setting(SETTING, state)


def update_state(hub, change):
    """Load the poll's state, run ``change(state)`` on it and save it, all under ``LOCK``: another thread's change of
    the state is never overwritten by a copy loaded before it. Returns what ``change`` returns. Never run a follow in it."""
    with LOCK:
        state = load_state(hub)
        out = change(state)
        save_state(hub, state)
        return out


def load_stand_in(hub) -> list[dict]:
    """The demo's held pull requests, ``[{"repo", "pulls": [...]}]``. A demo built before they had a setting of their own
    keeps them in ``github_sync`` (``stand_in``): they are moved here the first time they are read."""
    with LOCK:
        s = hub.db.get_setting(STAND_IN_SETTING)
        if s is None:
            old = hub.db.get_setting(SETTING, {}) or {}
            if "stand_in" not in old:
                return []
            s = {"rows": [r for r in old.get("stand_in") or [] if isinstance(r, dict)]}
            hub.db.set_setting(STAND_IN_SETTING, s)
            hub.db.set_setting(SETTING, {k: v for k, v in old.items() if k != "stand_in"})
        return [r for r in s.get("rows") or [] if isinstance(r, dict)]


def update_stand_in(hub, change):
    """Load the held pull requests, run ``change(rows)`` on them and save them, under ``LOCK``. Returns what it returns."""
    with LOCK:
        rows = load_stand_in(hub)
        out = change(rows)
        hub.db.set_setting(STAND_IN_SETTING, {"rows": rows})
        return out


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
    flt = {"type": "GitHubPullRequest", "data.repo": name}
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
    merger = lb.config.login_of((p.get("merged_by") or {}).get("login")) if isinstance(p.get("merged_by"), dict) else ""
    if merger and out["state"] == "merged":
        out["merged_by_login"] = merger
        out["merged_by"] = _member(hub, cfg, merger)
    if lb.config.SHA.fullmatch(sha):
        out["head_sha"] = sha
    if "reviews" in p or have is None:
        asked = [lb.config.login_of((u or {}).get("login")) for u in p.get("requested_reviewers") or []
                 if isinstance(u, dict)]
        teams = [t for t in p.get("requested_teams") or [] if isinstance(t, dict)]
        known = lambda login, assoc: lb.config.trusted(cfg, login, assoc)   # noqa: E731 - only the practice's own people's reviews count
        out["review"] = lb.rollup.review_of(p.get("reviews"), [a for a in asked if a] + teams, known)
        standing = list(lb.rollup.decided(p.get("reviews"), known))
        out["reviewer"] = next((m for m in (_member(hub, cfg, x) for x in [*asked, *reversed(standing)]) if m), None)
        out["reviewer_login"] = next((x for x in [*asked, *reversed(standing)] if _member(hub, cfg, x)),
                                     next(iter([*reversed(standing), *asked]), None))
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
    named = lb.match.keyed(hub, row["project"], project, title=title, branch=branch, body=p.get("body"))
    # a pull request is matched to stories by its keys only when Nova knows who opened it, and only a few at once; any
    # other is kept as a pull request whose stories are untouched, and the lead is told (``follow.act_tell``)
    stranger = bool(named) and not lb.config.trusted(cfg, login, p.get("author_association"))
    many = len(named) > lb.config.MAX_KEYS
    keyed = [] if stranger or many else named
    held = [r for r in named if r not in keyed and r not in hand]
    out["keyed"] = keyed
    out["held_back"] = held
    out["held_why"] = held_words(hub, f"{name}#{number}", login, held, stranger) if held else None
    out["stories"] = sorted({*keyed, *hand})
    return out


def held_words(hub, where: str, login: str, held: list[str], stranger: bool) -> str:
    """Why a pull request's stories are not linked, in words (kept on the pull request and told to the lead once)."""
    keys = [hub.key_of(r) or r for r in held]
    shown = ", ".join(keys[:8]) + (f" and {len(keys) - 8} more" if len(keys) > 8 else "")
    how = "open it and choose “Link this pull request to an issue”"
    if stranger:
        return (f"Pull request {where} names {shown} but was opened by someone Nova does not know ({login or 'unknown'}). "
                f"To follow it, {how}.")
    return (f"Pull request {where} names {len(keys)} issues ({shown}), more than the {lib.config.MAX_KEYS} Nova follows from one pull "
            f"request, so none are linked. To follow it, {how} for each issue it is for.")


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


# What ``github-follow`` reads of a pull request: a change to any other field (when it was last seen, whether the review agent
# is to review it, its size, its title's wording) moves no story, so it starts no follow-up.
FOLLOWED = frozenset({"state", "review", "checks", "stories", "head_sha", "reviewer", "author", "merged_on", "held_back",
                      "held_why", "hand_linked"})


def apply_pulls(hub, repo_cfg: dict, payloads: list[dict], actor: dict, *, now=None, moved: list | None = None) -> list[str]:
    """Turn GitHub's pull requests of one repository into GitHubPullRequest records, and return the references of those that
    changed or are new (``"GitHubPullRequest/<id>"``). A payload is a pull request as GitHub lists it with its ``reviews``,
    ``check_runs`` and ``combined_status`` attached; one marked ``checks_only`` only brings its checks (for a pull request
    already known). A pull request that is the same as its record writes nothing. Stories a pull request no longer names
    have their GitHub state worked out again. ``repo_cfg``: ``{"name": "owner/name", "project": "WEB"}``. ``moved``: when
    a list is given, the references of the pull requests whose change is one ``github-follow`` reads (new ones, and those
    whose ``FOLLOWED`` fields changed) are added to it: only those are followed."""
    lb = lib   # noqa: F821
    from nova import schema
    cfg = lb.config.settings(hub)
    project = lb.match.project_ref(hub, repo_cfg["project"])
    if project is None:
        raise ValueError(f"{repo_cfg['name']}: there is no project coded {repo_cfg['project']}: make it, or correct "
                         f"project of [[connectors.github.repo]] {repo_cfg['name']}")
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
            made = hub.create_record(actor, "GitHubPullRequest", {k: v for k, v in new.items() if v is not None and v != ""
                                                            and k != "review_wanted"} | {"seen_at": stamp})
            ref = f"GitHubPullRequest/{made['id']}"
            changed.append(ref)
            if moved is not None:
                moved.append(ref)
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
        ref = f"GitHubPullRequest/{rec['id']}"
        if "stories" in new:
            dropped |= {r for r in (schema.ref_of(x) for x in rec.get("stories") or []) if r} - set(new["stories"])
        hub.update_record(actor, ref, {**rec, **diff, "seen_at": stamp})
        changed.append(ref)
        if moved is not None and FOLLOWED & set(diff):
            moved.append(ref)
    if starts != (rs.get("review_starts") or []):   # what the hourly cap counts: kept with the repository's own state
        update_state(hub, lambda st: repo_state(st, repo_cfg["name"]).update(review_starts=starts))
    for issue in sorted(dropped):   # a story the pull request stopped naming: its roll-up without this one
        lb.rollup.settle_issue(hub, issue, actor)
    return changed


def start_follow(hub, ref: str, actor: dict | None = None) -> str | None:
    """Start ``github-follow`` on a pull request that has stories to follow, or issues it names but is not linked to
    (the lead is told of those); None when it has neither. A failure to start is the caller's to report."""
    from nova import schema
    rec = hub.records.read(*ref.split("/", 1))
    if rec is None or not ([r for r in rec.get("stories") or [] if schema.ref_of(r)] or rec.get("held_back")):
        return None
    return hub.engine.start(actor or ACTOR, FOLLOW, record=ref, via_automation=True)["id"]


# --------------------------------------------------------------------------------------------------------- the poll
def _merger_missing(p: dict) -> bool:
    """A listed pull request that is merged and does not say who merged it. GitHub's list never does (``merged_by`` is
    only in the pull request's own answer), so the poll asks for that once, for a pull request it has not yet recorded
    with who merged it."""
    try:
        int(p["number"])
    except (KeyError, TypeError, ValueError):
        return False
    return bool(p.get("merged_at")) and not isinstance(p.get("merged_by"), dict)


def _merger_unknown(rec: dict | None) -> bool:
    """The record is not merged yet, or is merged and holds no one who merged it (an earlier read failed)."""
    return rec is None or rec.get("state") != "merged" or not rec.get("merged_by_login")


def _read_merger(p: dict, read_one, failures: tuple) -> None:
    """Take ``merged_by`` from the pull request's own answer (``read_one(number)``). When it cannot be read (one of
    ``failures``) the pull request stays merged without who merged it, and the poll goes on."""
    try:
        one = read_one(int(p["number"]))
    except failures:
        return
    if isinstance(one, dict) and isinstance(one.get("merged_by"), dict):
        p["merged_by"] = one["merged_by"]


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
    unmerged = _existing(hub, name, [p["number"] for p in pulls[:MAX_DETAIL] if _merger_missing(p)]) if pulls else {}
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
        if _merger_missing(p) and _merger_unknown(unmerged.get(number)):
            _read_merger(p, lambda n: lb.client.get_pull(client, name, n), (o.Refused, o.Failed, RuntimeError))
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


def _pending(rs: dict, add: list[str]) -> list[dict]:
    """The repository's follows still to start (``{"ref", "tries"}``): what it kept, then ``add`` (new ones)."""
    have = [dict(x) for x in rs.get("pending_follow") or [] if isinstance(x, dict) and x.get("ref")]
    return have + [{"ref": r, "tries": 0} for r in dict.fromkeys(add) if r not in {x["ref"] for x in have}]


def _retry_follows(hub, names: list[str], errors: list[str]) -> None:
    """Start ``github-follow`` on each pull request the repositories ``names`` still have waiting for it. One that starts
    (or has nothing to follow now) is taken off the list; one that raises stays, and is said in ``errors``, until it has
    been tried ``FOLLOW_TRIES`` times. A failure never keeps the others from starting. The follows run outside ``LOCK``
    (they move stories, and may take a while); what they did is then put on the list as it is by then: an entry another
    thread added meanwhile stays, and the stand-in's pull requests are not in this setting to be overwritten."""
    waiting = update_state(hub, lambda st: {n: _pending(repo_state(st, n), []) for n in names})
    done = {}   # name -> {ref: its entry again when it must wait, or None when it is off the list}
    for name in names:
        done[name] = {}
        for item in waiting[name]:
            try:
                start_follow(hub, item["ref"])
                done[name][item["ref"]] = None
            except Exception as exc:  # noqa: BLE001 - said at the end of the poll; tried again at the next
                item["tries"] = int(item.get("tries") or 0) + 1
                errors.append(f"{name}: the follow-up of {item['ref']} did not start: {str(exc)[:200]}")
                done[name][item["ref"]] = item if item["tries"] < FOLLOW_TRIES else None

    def settle(st):
        for name, outcome in done.items():
            rs = repo_state(st, name)
            now = [x for x in rs.get("pending_follow") or [] if isinstance(x, dict) and x.get("ref")]
            kept = [outcome[x["ref"]] if x["ref"] in outcome else x for x in now]
            if now or any(v for v in outcome.values()):
                rs["pending_follow"] = [x for x in kept if x]
    update_state(hub, settle)


def _refollow_assigned(hub, names: list[str], errors: list[str]) -> None:
    """Follow again a pull request that told the lead a story had nobody to work it (``unassigned:<story>``) once that
    story has someone assigned or has left To do: the poll finds nothing changed on GitHub, so nothing else would look at
    it again, and a merged pull request would leave its story waiting. The follow forgets the flag once it no longer
    holds, so the pull request is followed this once."""
    from nova import schema
    for name in names:
        rows = hub.db.records.find({"type": "GitHubPullRequest", "data.repo": name,
                                    "data.told": {"$elemMatch": {"$regex": "^unassigned:"}}}, fields=["data"])
        for row in rows:
            rec = row["data"]
            waiting = [str(f).split(":", 1)[1] for f in rec.get("told") or [] if str(f).startswith("unassigned:")]
            for sref in waiting:
                story = hub.records.read(*sref.split("/", 1)) if "/" in sref else None
                if story is not None and (schema.ref_of(story.get("assignee")) or story.get("assignee")
                                          or story.get("status") != "todo"):
                    try:
                        start_follow(hub, f"GitHubPullRequest/{rec['id']}")
                    except Exception as exc:  # noqa: BLE001 - said at the end of the poll; tried again at the next
                        errors.append(f"{name}: the follow-up of GitHubPullRequest/{rec['id']} did not start: {str(exc)[:200]}")
                    break


def _follow(hub, name: str, refs: list[str], errors: list[str]) -> None:
    """Keep ``refs`` (pull requests that changed) to be followed, and follow them."""
    update_state(hub, lambda st: repo_state(st, name).update(pending_follow=_pending(repo_state(st, name), refs)))
    _retry_follows(hub, [name], errors)


def _say_stand_in(hub) -> None:
    """On a hub that is not a demo, the first poll under the stand-in tells the escalation role, once, that nothing is read
    from GitHub: an overlay copied from the demo keeps ``stand_in = true`` until a pack upgrade takes it out."""
    def told(st):
        st["stand_in_told"] = True
    if load_state(hub).get("stand_in_told"):
        return
    if hub.is_demo():   # a demo says nothing (and a hub never becomes one later: not asked again)
        update_state(hub, told)
        return
    from nova.engine import UNHANDLED_WORKFLOW, home_run
    with hub.db:
        run_id = home_run(hub, UNHANDLED_WORKFLOW, title="GitHub is not connected here", started_by="clock", cause=None)
        hub.engine.alert({"id": run_id}, None, STAND_IN_NOTICE, role=hub.practice.get("escalation_role"))
    update_state(hub, told)


def _as_listed(hub, name: str, pulls: list[dict]) -> list[dict]:
    """The stand-in's pull requests as GitHub's list gives them, then read as the poll reads GitHub: a list has no
    ``merged_by``, so who merged one is taken from the pull request's own answer (here, what the stand-in holds), for
    one the records do not yet hold with who merged it."""
    held = {int(p["number"]): p for p in pulls if isinstance(p, dict) and str(p.get("number")).isdigit()}
    listed = [{k: v for k, v in p.items() if k != "merged_by"} if isinstance(p, dict) else p for p in pulls]
    have = _existing(hub, name, [int(p["number"]) for p in listed if _merger_missing(p)])
    for p in listed:
        if _merger_missing(p) and _merger_unknown(have.get(int(p["number"]))):
            _read_merger(p, lambda n: held[n], (KeyError,))
    return listed


def sync(hub, now=None) -> dict:
    """The clock's poll (``TICKS["github.sync"]``). Returns what it did (``{"changed": [...], ...}``) for a test; raises
    one error, in words, naming each repository that could not be read, so the core logs it."""
    lb = lib   # noqa: F821
    cfg = lb.config.settings(hub)
    if not cfg["repos"]:
        return {"skipped": "no repository is named in [connectors.github]"}
    t = instant(hub, now)

    def begin(st):   # the check and the claim are one change, so two callers at once do not both run
        last = _parse(st.get("last_run"))
        if last and (t - last).total_seconds() < cfg["poll_seconds"]:
            return False
        st["last_run"] = _iso(t)
        return True
    if not update_state(hub, begin):
        return {"skipped": "not yet"}
    errors = []
    _retry_follows(hub, [r["name"] for r in cfg["repos"]], errors)   # the follows an earlier poll could not start
    _refollow_assigned(hub, [r["name"] for r in cfg["repos"]], errors)   # a story told as having nobody, since assigned
    if cfg["stand_in"]:   # no call at all: what the demo made is read again through the same path (nothing changes)
        _say_stand_in(hub)
        changed = []
        for held in load_stand_in(hub):   # only read: the page's acts write them
            row = lb.config.repo_of(cfg, held.get("repo"))
            if row:
                moved = []
                refs = apply_pulls(hub, row, _as_listed(hub, row["name"], held.get("pulls") or []), ACTOR, now=t,
                                   moved=moved)
                _follow(hub, row["name"], moved, errors)
                changed += refs
        if errors:
            raise RuntimeError("; ".join(dict.fromkeys(errors)))
        return {"stand_in": True, "changed": changed}
    state = load_state(hub)
    o = lb.client._outside()
    changed, deadline = [], time.monotonic() + BUDGET
    for row in cfg["repos"]:
        rs = repo_state(state, row["name"])
        until = _parse(rs.get("backoff_until"))
        if until and until > t:
            continue   # GitHub asked Nova to wait: nothing is asked and nothing is logged
        try:
            payloads, keep, again = _read_repo(hub, cfg, row, rs, t, deadline)
            moved = []
            refs = apply_pulls(hub, row, payloads, ACTOR, now=t, moved=moved)
            # the pull requests that changed are kept to be followed BEFORE they are, so one whose follow cannot start
            # now is started again at a later poll (the poll that wrote it will not see it changed again)
            fresh = [r for r in moved if (hub.records.read(*r.split("/", 1)) or {}).get("number") not in again]

            def keep_it(st):   # apply_pulls keeps the repository's review count in the state: this poll's changes go on that
                rs = repo_state(st, row["name"])
                rs.update(keep, backoff_until=None)
                rs["pending_follow"] = _pending(rs, fresh)
            update_state(hub, keep_it)
            _retry_follows(hub, [row["name"]], errors)
            changed += refs
        except o.RateLimited as exc:
            until = lb.client.until_of(exc) or t + timedelta(seconds=BACKOFF)
            def back_off(st):
                for r in cfg["repos"]:   # a token's limit is every repository's
                    repo_state(st, r["name"])["backoff_until"] = _iso(until)
            update_state(hub, back_off)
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
    ``merged``, ``failing``, ``closed``, ``finished``, and ``stranger``: one opened by someone Nova does not know, made only
    when it is named) or a list in that order. ``authors`` and ``reviewers``: GitHub
    logins (the practice's mapped ones, in turn, when none are given). Returns the references of the pull requests."""
    lb = lib   # noqa: F821
    cfg = lb.config.settings(hub)
    if not cfg["stand_in"]:
        raise ValueError("the demo's canned pull requests are made only where [connectors.github] says stand_in = true")
    row = lb.config.repo_of(cfg, repo_name)
    if row is None:
        raise ValueError(f"{repo_name!r} is not a repository named in [connectors.github]")
    logins = list(cfg["logins"]) or ["demo-dev"]
    authors = list(authors or logins)
    reviewers = list(reviewers or (logins[1:] + logins[:1] if len(logins) > 1 else ["demo-reviewer"]))
    t = instant(hub)
    titles = {}   # each story's own title, so a canned pull request reads like the story it is for
    for key in (keys.values() if isinstance(keys, dict) else keys or []):
        found = hub.find_key(None, str(key)) if key else None
        story = hub.records.read(*found["ref"].split("/", 1)) if found and "/" in str(found.get("ref")) else None
        if story and story.get("title"):
            titles[str(key)] = lb.config.plain(story["title"], lb.config.TITLE_CAP)
    pulls = lb.standin.stand_in_pulls(row["name"], keys, authors=authors, reviewers=reviewers, now=_iso(t), titles=titles)
    refs = apply_pulls(hub, row, _as_listed(hub, row["name"], pulls), ACTOR, now=t)   # listed, as GitHub's list is

    def keep_them(rows):
        rows[:] = [h for h in rows if str(h.get("repo")).lower() != row["name"].lower()] + [{"repo": row["name"], "pulls": pulls}]
    update_stand_in(hub, keep_them)
    for ref in refs:
        start_follow(hub, ref)
    return refs
