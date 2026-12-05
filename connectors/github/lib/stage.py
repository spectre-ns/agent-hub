"""What a person does on the demo's GitHub stand-in page: each act changes only the stand-in's own pull requests (the
canned ones kept in the setting ``github_stand_in``, apart from the poll's own state, in GitHub's own shapes), and the sync
reads them as it reads GitHub's: the next poll, or ``sync_now``, takes them through ``apply_pulls`` and starts ``github-follow``. Nothing here
writes a record of Nova's, calls anyone, or goes on the track as GitHub: an act goes on the track as an act of the person
on the stand-in (``stand_in.<act>``), with the words that say nothing left Nova."""

import hashlib
import re

ACTS = ("open", "ready", "draft", "ask", "approve", "changes", "push", "checks", "merge", "close", "sync")
WORDS = "On the demo's stand-in for GitHub: nothing went to GitHub"


def _lb():
    return lib   # noqa: F821 - the module loader's ``lib``


def available(hub) -> bool:
    """Whether the practice has the page: only where ``[connectors.github]`` says ``stand_in = true``."""
    try:
        return bool(_lb().config.settings(hub)["stand_in"])
    except ValueError:
        return False


def may(hub, member) -> bool:
    """Who may use it: people who may change project work and read pull requests (the page shows what GitHub would tell
    Nova, which a person who may not read pull requests is not shown)."""
    return bool(member and member.get("kind") == "person" and hub.may_write(member, "Issue")
                and hub.may_read(member, "GitHubPullRequest"))


def _now(hub) -> str:
    lb = _lb()
    return lb.sync._iso(lb.sync.instant(hub))


def held(hub) -> list[dict]:
    """The stand-in's repositories as the sync reads them: ``[{"repo", "pulls": [...]}]``, one for each repository the
    practice names (a repository with nothing held yet has an empty list)."""
    lb = _lb()
    cfg = lb.config.settings(hub)
    have = {str(h.get("repo")).lower(): h for h in lb.sync.load_stand_in(hub)}
    return [{"repo": r["name"], "project": r["project"], "pulls": list((have.get(r["name"].lower()) or {}).get("pulls") or [])}
            for r in cfg["repos"]]


def _mutate(hub, repo: str, change):
    """Run ``change(entry)`` on the repository's held row and keep it, under the sync's lock, in the stand-in's own setting
    (the poll never writes it). Returns what it returns."""
    def go(rows):
        row = next((h for h in rows if str(h.get("repo")).lower() == repo.lower()), None)
        if row is None:
            row = {"repo": repo, "pulls": []}
            rows.append(row)
        return change(row)
    return _lb().sync.update_stand_in(hub, go)


def _row(hub, repo: str) -> dict:
    lb = _lb()
    row = lb.config.repo_of(lb.config.settings(hub), repo)
    if row is None:
        raise _invalid(f"{repo or 'That repository'} is not one of the practice's repositories")
    return row


def _invalid(text: str):
    from nova.hub import Invalid
    return Invalid(text)


def logins(hub) -> list[str]:
    """The GitHub logins the practice has mapped to people, the ones a pull request here is by and reviewed by."""
    return sorted(_lb().config.settings(hub)["logins"])


def _pull(row: dict, number) -> dict:
    try:
        n = int(number)
    except (TypeError, ValueError):
        n = 0
    found = next((p for p in row["pulls"] if p.get("number") == n), None)
    if found is None:
        raise _invalid("That pull request is not on the stand-in")
    return found


def _login(hub, text, what: str) -> str:
    login = _lb().config.login_of(text)
    if not login:
        raise _invalid(f"{what} is a GitHub login: letters, digits and dashes")
    return login


DONE = {"open": "opened", "ask": "asked for a review", "approve": "approved", "changes": "asked for changes",
        "push": "pushed", "merge": "merged"}


def as_words(hub, login: str) -> str:
    """A GitHub login as the stand-in's acts and the pull request's panel say it: ``hannah-ot (Hannah Roy)`` when the
    practice mapped it to a person (``[connectors.github.logins]``), the login alone when not."""
    try:
        mid = _lb().config.settings(hub)["logins"].get(str(login or "").lower())
    except ValueError:   # GitHub is not set up here: no login is mapped
        mid = None
    row = hub.db.members.get(mid) if mid else None
    return f"{login} ({row['name']})" if row and row.get("name") else str(login or "")


def _tell(hub, member, act: str, repo: str, number, *, login: str | None = None, **data) -> None:
    """Put an act on the track as the signed-in member (the real actor on the stand-in). An act done as a GitHub login
    (the pull request's author, a reviewer, whoever merged it) records that login (``login``) and says it in words
    (``done``: "merged as hannah-ot (Hannah Roy)", with the person the practice mapped it to)."""
    if login:
        data = {"login": login, "done": f"{DONE.get(act, act)} as {as_words(hub, login)}", **data}
    hub.track.append(member, f"github.stand_in.{act}", f"{repo}#{number}" if number else repo,
                     data={"repo": repo, "number": number, "words": WORDS, **data})


def merger(hub, member, p: dict | None = None) -> str:
    """Who a pull request is merged as when the Merge button does not say: the login the practice mapped to the person
    pressing it, else the one who approved it last, else a mapped login that is not the author's. Empty when there is none."""
    mapped = _lb().config.settings(hub)["logins"]
    mine = sorted(login for login, mid in mapped.items() if mid == (member or {}).get("id"))
    if mine:
        return mine[0]
    author = str(((p or {}).get("user") or {}).get("login") or "").lower()
    for r in reversed((p or {}).get("reviews") or []):
        who = str(((r or {}).get("user") or {}).get("login") or "")
        if r.get("state") == "APPROVED" and who:
            return who
    return next((x for x in sorted(mapped) if x != author), "")


def say(repo: str, number) -> str:
    return f"{repo}#{number}"


# -------------------------------------------------------------------------------------------------------------- acts
def open_pull(hub, member, fields: dict) -> str:
    """A new pull request on the stand-in: ``repo``, ``title``, ``branch`` (made from the title when left empty),
    ``author`` (a GitHub login) and an optional ``diff``. It is open, with no review and no checks yet."""
    lb = _lb()
    st = lb.standin
    row = _row(hub, str(fields.get("repo") or ""))
    title = lb.config.plain(fields.get("title"), lb.config.TITLE_CAP)
    if not title:
        raise _invalid("Give the pull request a title")
    author = _login(hub, fields.get("author"), "The author")
    branch = lb.config.plain(fields.get("branch"), 200).replace(" ", "-") or re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:50]
    diff = str(fields.get("diff") or "").strip()
    try:
        files = st.parse_diff(diff) if diff else None
    except ValueError as exc:
        raise _invalid(str(exc)) from None
    cfg = lb.config.settings(hub)
    have = set(lb.sync._existing(hub, row["name"], None))
    at = _now(hub)

    def add(entry):
        n = max([st.FIRST_NUMBER - 1, *have, *[int(p["number"]) for p in entry["pulls"]]]) + 1
        mine = files or st.made_files(title, branch)
        entry["pulls"].append({
            "number": n, "title": title, "state": "open", "draft": False, "merged_at": None, "created_at": at,
            "updated_at": at, "user": {"login": author},
            "author_association": "MEMBER" if author.lower() in cfg["logins"] else "NONE",
            "head": {"ref": branch, "sha": st._sha(row["name"], n)}, "base": {"ref": "main", "repo": {"private": False}},
            "body": "", "requested_reviewers": [], "requested_teams": [], "reviews": [], "check_runs": [],
            "combined_status": {"state": "success", "total_count": 0, "statuses": []},
            **({"files": files} if files else {}), **st.sizes(mine)})
        return n
    n = _mutate(hub, row["name"], add)
    _tell(hub, member, "open", row["name"], n, login=author, title=title, author=author, own_diff=bool(files))
    return f"Opened {say(row['name'], n)} on the stand-in."


def _touch(hub, p: dict) -> None:
    p["updated_at"] = _now(hub)


def _live(p: dict, what: str) -> None:
    if p.get("merged_at") or p.get("state") != "open":
        raise _invalid(f"That pull request is {'merged' if p.get('merged_at') else 'closed'}, so it cannot {what}")


def act(hub, member, verb: str, fields: dict) -> str:
    """One act on a pull request of the stand-in (``repo`` and ``number`` in ``fields``), or ``open`` a new one, or
    ``sync`` now. Returns the words that say it was done."""
    if verb == "sync":
        return sync_now(hub, member)
    if verb == "open":
        return open_pull(hub, member, fields)
    if verb not in ACTS:
        raise _invalid("Nova does not know that act")
    lb = _lb()
    st = lb.standin
    row = _row(hub, str(fields.get("repo") or ""))
    repo = row["name"]
    cfg = lb.config.settings(hub)
    said = []
    as_login = []   # the GitHub login an act was done as (ask, approve, request changes, push, merge)
    pushed = []     # the new head a push made

    def change(entry):
        p = _pull(entry, fields.get("number"))
        n = p["number"]
        if verb in ("ready", "draft"):
            _live(p, "change")
            p["draft"] = verb == "draft"
            said.append(f"{say(repo, n)} is {'a draft' if verb == 'draft' else 'ready for review'}.")
        elif verb == "ask":
            _live(p, "be reviewed")
            who = _login(hub, fields.get("reviewer"), "The reviewer")
            if who.lower() == str((p.get("user") or {}).get("login") or "").lower():
                raise _invalid("A review cannot be asked of the person who opened the pull request")
            p["requested_reviewers"] = [{"login": who}]
            as_login.append(_login(hub, fields.get("by"), "Asked by") if str(fields.get("by") or "").strip()
                            else str((p.get("user") or {}).get("login") or ""))   # on GitHub, the author asks
            said.append(f"Review of {say(repo, n)} asked of {who}.")
        elif verb in ("approve", "changes"):
            _live(p, "be reviewed")
            if p.get("draft"):
                raise _invalid("A draft is not reviewed: mark it ready first")
            who = _login(hub, fields.get("reviewer"), "The reviewer")
            if who.lower() == str((p.get("user") or {}).get("login") or "").lower():
                raise _invalid("A person cannot review their own pull request")
            text = lb.config.plain(fields.get("text"), 500) or ("Looks good." if verb == "approve" else
                                                              "Please take another look at this.")
            ids = [int(r.get("id") or 0) for r in p.get("reviews") or []]
            p["reviews"] = [*(p.get("reviews") or []),
                            {"id": max([6000, *ids]) + 1, "user": {"login": who},
                             "author_association": "MEMBER" if who.lower() in cfg["logins"] else "NONE",
                             "state": "APPROVED" if verb == "approve" else "CHANGES_REQUESTED",
                             "submitted_at": _now(hub), "body": text}]
            p["requested_reviewers"] = [u for u in p.get("requested_reviewers") or []
                                        if str(u.get("login")).lower() != who.lower()]
            as_login.append(who)
            said.append(f"{who} {'approved' if verb == 'approve' else 'asked for changes on'} {say(repo, n)}.")
        elif verb == "push":
            _live(p, "be pushed to")
            who = _login(hub, fields.get("pusher"), "The pusher") if str(fields.get("pusher") or "").strip() \
                else str((p.get("user") or {}).get("login") or "")
            message = lb.config.plain(fields.get("message"), 200) or "Address the review"
            diff = str(fields.get("diff") or "").strip()
            try:
                files = st.parse_diff(diff) if diff else st.made_files(f"{message}: {p.get('title') or ''}",
                                                                      (p.get("head") or {}).get("ref") or "")
            except ValueError as exc:
                raise _invalid(str(exc)) from None
            old = str((p.get("head") or {}).get("sha") or "")
            sha = hashlib.sha1(f"{repo}#{n}:{old}:{message}:{files}".encode()).hexdigest()   # a new head, never the old one
            p["head"] = {**(p.get("head") or {}), "sha": sha}
            p["files"] = files
            p.update(st.sizes(files))
            p["check_runs"] = [{"name": "tests", "status": "in_progress", "conclusion": None}]   # GitHub starts them on the new head
            as_login.append(who)
            pushed.append(sha)
            said.append(f"{who} pushed {sha[:7]} to {say(repo, n)}; its checks are running.")
        elif verb == "checks":
            _live(p, "have its checks changed")
            how = str(fields.get("checks") or "")
            runs = {"passing": [{"name": "tests", "status": "completed", "conclusion": "success"}],
                    "failing": [{"name": "tests", "status": "completed", "conclusion": "failure"}],
                    "pending": [{"name": "tests", "status": "in_progress", "conclusion": None}]}.get(how)
            if runs is None:
                raise _invalid("Checks are passing, failing or pending")
            p["check_runs"] = runs
            said.append(f"The checks of {say(repo, n)} are {how}.")
        elif verb == "merge":
            _live(p, "be merged")
            if p.get("draft"):
                raise _invalid("A draft is not merged: mark it ready first")
            named = str(fields.get("merged_by") or "").strip() or merger(hub, member, p)
            if not named:
                raise _invalid("Say who merged it: a GitHub login (Merged by)")
            who = _login(hub, named, "Merged by")
            p.update(state="closed", merged_at=_now(hub), merged_by={"login": who})
            as_login.append(who)
            said.append(f"{say(repo, n)} is merged by {as_words(hub, who)}.")
        elif verb == "close":
            _live(p, "be closed")
            p.update(state="closed", merged_at=None, draft=False)
            said.append(f"{say(repo, n)} is closed without merging.")
        _touch(hub, p)
        return n
    n = _mutate(hub, repo, change)
    _tell(hub, member, verb, repo, n, login=as_login[0] if as_login else None,
          **({"head": pushed[0]} if pushed else {}))
    return said[0] + " Nova sees it at the next sync."


def sync_now(hub, member) -> str:
    """Run the sync now, as it would run on the clock (nothing in it is the stand-in's): the pull requests read are the
    stand-in's, through ``apply_pulls``, and ``github-follow`` starts on each that changed."""
    lb = _lb()
    lb.sync.update_state(hub, lambda st: st.__setitem__("last_run", None))   # now, not when the poll is next due
    try:
        got = lb.sync.sync(hub)
    except RuntimeError as exc:
        raise _invalid(f"The sync did not finish: {str(exc)[:300]}") from None
    _tell(hub, member, "sync", "", None, changed=len(got.get("changed") or []))
    n = len(got.get("changed") or [])
    return (f"Synced: {n} pull request{'s' if n != 1 else ''} changed in Nova." if n else
            "Synced: nothing has changed since the last sync.")
