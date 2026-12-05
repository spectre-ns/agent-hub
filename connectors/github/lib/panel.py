"""The side panels the module gives a record's page (``PANELS`` in pack.py, drawn by the core): Development on a story,
as Jira's development panel is, and On GitHub on a pull request.

Each reads as the person looking may: the pull requests a story has are those ``hub.linked`` gives them (a person who
may not read pull requests sees no panel), and each record is read with ``hub.read_record``. Nothing is written, and
nothing is read from GitHub: what is shown is what the last poll kept. Every link to GitHub is built from the
repository's name and the number (``config.pull_link``'s rule), never from an address GitHub sent."""

import re
import unicodedata

from nova import schema

LINK_REL = "pull-request-for"
OPEN_STATES = ("draft", "open")
BRANCH_MAX = 50
NOT_CONNECTED = "GitHub is not connected here, so nothing on this page is read from GitHub or changes with it."
DEMO = "GitHub is not connected in this demo: these pull requests are examples, and their GitHub pages do not exist."


def _lb():
    return lib   # noqa: F821 - the module loader's ``lib``


def _settings(hub) -> dict | None:
    try:
        return _lb().config.settings(hub)
    except ValueError:
        return None


def _connection_note(hub, cfg) -> str | None:
    """What the panel says when GitHub is not connected (the stand-in): a demo says its pull requests are examples."""
    if not cfg or not cfg.get("stand_in"):
        return None
    return DEMO if hub.is_demo() else NOT_CONNECTED


def _choice(rt, name: str, value) -> dict:
    """A choice of a pull request as a lozenge: its type's label and tone for the value."""
    f = rt.field(name) if rt else None
    label = ((f or {}).get("labels") or {}).get(str(value), str(value or ""))
    return {"text": label, "tone": ((f or {}).get("tones") or {}).get(str(value))}


def _page(cfg, repo: str, number, text: str = "Open on GitHub") -> dict | None:
    if not cfg or not repo:
        return None
    try:
        n = int(number)
    except (TypeError, ValueError):
        return None
    return {"href": f"{cfg['web']}/{repo}/pull/{n}", "text": text.format(repo=repo, number=n)}


def _review_comment(cfg, rec: dict) -> dict | None:
    """A link to the review's comment on GitHub, when one was posted: built from the configured host, the repository, the
    number and the comment's id (the digits the record kept), never from the address the record holds as it is."""
    found = re.search(r"#issuecomment-(\d{1,18})$", str(rec.get("review_url") or ""))
    page = _page(cfg, rec.get("repo"), rec.get("number"), "The review's comment on GitHub")
    if not found or not page:
        return None
    return {**page, "href": f"{page['href']}#issuecomment-{found.group(1)}"}


def slug(text: str) -> str:
    """Lower-case letters and digits, each run of anything else one dash (an accent is dropped from its letter)."""
    plain = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")


def branch_name(key: str, title: str) -> str:
    """``<key>-<the title in lower-case words joined by dashes>``, cut at a dash to at most 50 characters: a branch Nova
    links to the story by its key (COMM-17 -> comm-17-print-the-version-in-the-help-text)."""
    name = slug(f"{key} {title}")
    if len(name) > BRANCH_MAX:
        cut = name[:BRANCH_MAX + 1]
        name = cut[:cut.rfind("-")] if cut.rfind("-") > len(slug(key)) else name[:BRANCH_MAX]
    return name.strip("-")


def _pulls(hub, me, ref: str) -> list[dict]:
    out = []
    for link in hub.linked(me, ref):
        pref = link["ref"]
        if link["rel"] != LINK_REL or not hub.is_a(pref.split("/", 1)[0], "GitHubPullRequest"):
            continue
        try:
            pr = hub.read_record(me, pref)
        except Exception:  # noqa: BLE001 - one the person may not open is not shown
            continue
        if pr:
            out.append({**pr, "_ref": pref})
    return sorted(out, key=lambda p: (str(p.get("repo") or ""), int(p.get("number") or 0)))


def _rollup(prs: list[dict]) -> str | None:
    """The review and checks of the pull requests still open, in a few words (a merged or closed one waits on nothing)."""
    live = [p for p in prs if p.get("state") in OPEN_STATES]
    if not live:
        return None
    reviews = {p.get("review") for p in live}
    checks = {p.get("checks") for p in live}
    review = ("Changes requested" if "changes-requested" in reviews else
              "Review requested" if "requested" in reviews else
              "Approved" if reviews == {"approved"} else "Not reviewed yet")
    check = ("checks failing" if "failing" in checks else "checks running" if "pending" in checks else
             "checks passing" if checks == {"passing"} else "no checks yet")
    return f"{review}, {check}."


def development(hub, me, ref: str, rec: dict):
    """Development, on a story's page: its pull requests counted by state, the review and checks of the open ones, a row
    for each (number, title, state, review, checks, a link to it on GitHub), and help to name a branch and a commit so
    Nova links them. No panel for a person who may not read pull requests, nor for a story of a project with no
    repository and no pull request."""
    if not hub.may_read(me, "GitHubPullRequest"):
        return None
    cfg = _settings(hub)
    chain = hub.owner_chain(rec)   # the project is where the owners end
    project = hub.records.read(*chain[-1].split("/", 1)) if chain else None
    code = str((project or {}).get("code") or "").upper()
    repos = [r for r in (cfg or {}).get("repos") or [] if code and r["project"] == code]
    prs = _pulls(hub, me, ref)
    if not repos and not prs:
        return None
    prt = hub.record_type("GitHubPullRequest")
    counts: dict = {}
    for p in prs:
        counts[p.get("state")] = counts.get(p.get("state"), 0) + 1
    order = [s for s in ("open", "draft", "merged", "closed") if s in counts]
    tags = [{"text": f"{counts[s]} {_choice(prt, 'state', s)['text'].lower()}", "tone": _choice(prt, "state", s)["tone"]}
            for s in order]
    lines = [f"{len(prs)} pull request{'s' if len(prs) != 1 else ''}" + (f". {_rollup(prs)}" if _rollup(prs) else ".")
             if prs else "No pull request yet."]
    rows = []
    for p in prs:
        bits = [_choice(prt, "state", p.get("state"))]
        if p.get("state") in OPEN_STATES and p.get("review") not in (None, "", "none"):
            bits.append(_choice(prt, "review", p["review"]))
        if p.get("checks") not in (None, "", "none"):
            c = _choice(prt, "checks", p["checks"])
            bits.append({**c, "text": f"Checks {c['text'].lower()}"})
        rows.append({"ref": p["_ref"], "text": f"#{int(p.get('number') or 0)} {p.get('title') or ''}".strip(),
                     "tags": bits, "detail": str(p.get("repo") or ""), "link": _page(cfg, p.get("repo"), p.get("number"))})
    key = hub.key_of(ref) or ""
    title = str(rec.get("title") or "")
    copy = [{"label": "Copy branch name", "text": branch_name(key, title)},
            {"label": "Copy commit message", "text": f"{key} {title}".strip()}] if key else []
    what = (hub.record_type(ref.split("/", 1)[0]).label or "story").lower()
    note = (f"Nova links a pull request to this {what} when its title, branch or a “Closes {key}” line names the key."
            if key else "")
    said = _connection_note(hub, cfg)
    return {"title": "Development", "tags": tags, "lines": lines, "rows": rows, "copy": copy,
            "note": [n for n in (note, said) if n]}


def pull_request(hub, me, ref: str, rec: dict):
    """On GitHub, on a pull request's page: a link to it on GitHub, its state, review and checks, the stories it is for
    as links, and a plain word when GitHub is not connected here."""
    cfg = _settings(hub)
    prt = hub.record_type("GitHubPullRequest")
    tags = [_choice(prt, "state", rec.get("state"))]
    if rec.get("review") not in (None, "", "none"):
        tags.append(_choice(prt, "review", rec["review"]))
    if rec.get("checks") not in (None, "", "none"):
        c = _choice(prt, "checks", rec["checks"])
        tags.append({**c, "text": f"Checks {c['text'].lower()}"})
    rows = []
    for sref in [r for r in (schema.ref_of(v) for v in rec.get("stories") or []) if r]:
        try:
            story = hub.read_record(me, sref)
        except Exception:  # noqa: BLE001 - a story the person may not open is not shown
            continue
        if not story:
            continue
        srt = hub.record_type(sref.split("/", 1)[0])
        srt = hub.type_for(srt, story) if srt else srt
        lc = (srt.lifecycle or {}) if srt else {}
        st = schema.first(story, lc["path"]) if lc else None
        rows.append({"ref": sref, "text": f"{hub.key_of(sref) or ''} {story.get('title') or ''}".strip(),
                     "tags": [{"text": srt.state_label(st), "tone": (lc.get("tones") or {}).get(str(st))}] if st else []})
    lines = [f"For {len(rows)} stor{'ies' if len(rows) != 1 else 'y'}:" if rows else "Not linked to a story."]
    # who each act on GitHub was done as, in words, with the person the practice mapped the account to
    said = lib.stage.as_words   # noqa: F821 - the module loader's ``lib``
    who = [f"Opened as {said(hub, rec['author_login'])}." if rec.get("author_login") else "",
           f"{'Approved' if rec.get('review') == 'approved' else 'Asked for changes'}"
           f" as {said(hub, rec['reviewer_login'])}." if rec.get("reviewer_login") and rec.get("review") in
           ("approved", "changes-requested") else "",
           f"Merged as {said(hub, rec['merged_by_login'])}." if rec.get("merged_by_login") else ""]
    lines = [w for w in who if w] + lines
    comment = _review_comment(cfg, rec)
    return {"title": "On GitHub", "link": _page(cfg, rec.get("repo"), rec.get("number"), "Open {repo}#{number} on GitHub"),
            "tags": tags,
            "lines": lines, "rows": rows, "note": _connection_note(hub, cfg) or "",
            **({"links": [comment]} if comment else {})}
