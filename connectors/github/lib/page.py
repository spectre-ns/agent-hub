"""The "GitHub stand-in" page (``PAGES["github.stand-in"]``, drawn by the core): the demo's pull requests of each
repository and what a person can do to them, as GitHub's own people would on GitHub. It is there only where
``[connectors.github]`` says ``stand_in = true`` (anywhere else it is not found) and only for people who may change project
work. It reads the stand-in's held pull requests and the pull request records the sync made, and writes nothing itself:
every button is ``lib/stage.py``'s act, which changes the stand-in's own data and nothing else."""

INTRO = ("GitHub is not connected here. This page plays GitHub for the demo: what you do here is what GitHub would "
         "tell Nova.")
OPEN_STATES = {"draft": ("Draft", "waiting"), "open": ("Open", "active"), "merged": ("Merged", "done"),
               "closed": ("Closed", "ended")}
REVIEWS = {"requested": ("Review requested", "waiting"), "changes-requested": ("Changes requested", "attention"),
           "approved": ("Approved", "done")}
CHECKS = {"failing": ("Checks failing", "attention"), "pending": ("Checks running", "waiting"),
          "passing": ("Checks passing", "done")}
KEYS_HELP = ("Name a story's key in the title or the branch (for example {example}), and Nova links the pull request to "
             "that story. Only keys of the repository's own project count: {codes}. A task or a bug works the same way. "
             "An epic's key links the pull request to the epic itself, so name an epic only for a pull request that is "
             "for the whole epic.")


def _lb():
    return lib   # noqa: F821


def _button(label: str, verb: str, hidden: dict, tone=None, fields=None, submit=None) -> dict:
    return {"label": label, "verb": verb, "hidden": hidden, "tone": tone, "fields": fields or [], "submit": submit}


def _named(hub, row: dict, project, p: dict) -> list[str]:
    """The issues a pull request's title and branch name, as "Story WEB-3" (the kind of each, so an epic is plain)."""
    lb = _lb()
    out = []
    text = [str(p.get("title") or ""), str((p.get("head") or {}).get("ref") or "")]
    for n in dict.fromkeys(m for t in text for m in lb.match.numbers_in(t, row["project"])):
        ref = lb.match.issue_ref(hub, row["project"], n, project) if project else None
        if ref:
            rt = hub.record_type(ref.split("/", 1)[0])
            out.append(f"{rt.label if rt else 'Issue'} {row['project']}-{n}")
    return out


def _row(hub, cfg, row, project, p, record, people, member=None) -> dict:
    lb = _lb()
    state = lb.rollup.pull_state(p)
    known = lambda login, assoc: lb.config.trusted(cfg, login, assoc)   # noqa: E731
    asked = [str((u or {}).get("login")) for u in p.get("requested_reviewers") or []]
    review = lb.rollup.review_of(p.get("reviews"), asked, known)
    checks = lb.rollup.checks_of(p.get("check_runs"), p.get("combined_status")) or "none"
    tags = [{"text": OPEN_STATES[state][0], "tone": OPEN_STATES[state][1]}]
    if state in ("draft", "open") and review in REVIEWS:
        tags.append({"text": REVIEWS[review][0], "tone": REVIEWS[review][1]})
    if checks in CHECKS:
        tags.append({"text": CHECKS[checks][0], "tone": CHECKS[checks][1]})
    author = str((p.get("user") or {}).get("login") or "")
    others = [x for x in people if x.lower() != author.lower()]
    who = {"kind": "select", "options": [[x, x] for x in others], "label": "Reviewer"} if others else \
          {"kind": "text", "label": "Reviewer's GitHub login"}
    hid = {"repo": row["name"], "number": p["number"]}
    forms = []
    if state in ("draft", "open"):
        forms.append(_button("Mark ready" if state == "draft" else "Mark draft", "ready" if state == "draft" else "draft", hid))
        if state == "open":
            forms.append(_button("Request review", "ask", hid, fields=[
                {**who, "name": "reviewer", "required": True},
                {"name": "by", "label": "Asked by (GitHub login, the author's if empty)", "kind": "text", "suggest": [author]}],
                submit="Request review"))
            forms.append(_button("Approve", "approve", hid, fields=[
                {**who, "name": "reviewer", "required": True},
                {"name": "text", "label": "What they say (optional)", "kind": "text"}], submit="Approve"))
            forms.append(_button("Request changes", "changes", hid, fields=[
                {**who, "name": "reviewer", "required": True},
                {"name": "text", "label": "What they ask for (optional)", "kind": "text"}], submit="Request changes"))
        forms.append(_button("Push a commit", "push", hid, fields=[
            {"name": "pusher", "label": "Pushed by (GitHub login, the author's if empty)", "kind": "text", "suggest": [author]},
            {"name": "message", "label": "Commit message (optional)", "kind": "text"},
            {"name": "diff", "label": "Its change (optional)", "kind": "textarea",
             "help": "Paste a diff, or leave it empty and the stand-in makes a small one. The pull request gets a new head and "
                     "its checks start again."}], submit="Push"))
        forms.append(_button("Set checks", "checks", hid, fields=[{
            "name": "checks", "label": "Checks are", "kind": "select", "value": checks if checks in CHECKS else "passing",
            "options": [["passing", "Passing"], ["failing", "Failing"], ["pending", "Pending"]]}], submit="Set checks"))
        if state == "open":
            forms.append(_button("Merge", "merge", hid, tone="primary", fields=[
                {"name": "merged_by", "label": "Merged by (GitHub login)", "suggest": people, "required": True,
                 "value": lb.stage.merger(hub, member, p), "help": "The login the merge is done as: yours if the practice mapped one."}],
                submit="Merge"))
        forms.append(_button("Close without merging", "close", hid, tone="danger"))
    named = _named(hub, row, project, p)
    # who each act was done as, in words, with the person the practice mapped the login to
    reviews = [f"{'Approved' if r.get('state') == 'APPROVED' else 'Asked for changes'} as "
               f"{lb.stage.as_words(hub, (r.get('user') or {}).get('login'))}."
               for r in p.get("reviews") or [] if (r.get("user") or {}).get("login")
               and r.get("state") in ("APPROVED", "CHANGES_REQUESTED")]
    merged = str((p.get("merged_by") or {}).get("login") or "")
    lines = [f"Opened as {lb.stage.as_words(hub, author) if author else 'no one'} from the branch {(p.get('head') or {}).get('ref') or ''}.",
             *reviews, *([f"Merged as {lb.stage.as_words(hub, merged)}."] if merged else []),
             ("Names " + ", ".join(named) + "." if named else "Names no story, so Nova links it to none."),
             ("Nova has it." if record else "Not in Nova yet: it comes with the next sync.")]
    return {"text": f"#{p['number']} {p.get('title') or ''}", "ref": f"GitHubPullRequest/{record['id']}" if record else None,
            "tags": tags, "lines": lines, "forms": forms}


def show(hub, member, query):
    lb = _lb()
    cfg = lb.config.settings(hub)
    people = lb.stage.logins(hub)
    repos = lb.stage.held(hub)
    have = {}
    for r in repos:
        have[r["repo"]] = lb.sync._existing(hub, r["repo"], [p["number"] for p in r["pulls"]]) if r["pulls"] else {}
    sections = []
    for r in repos:
        row = lb.config.repo_of(cfg, r["repo"])
        project = lb.match.project_ref(hub, row["project"])
        rows = [_row(hub, cfg, row, project, p, have[r["repo"]].get(p["number"]), people, member)
                for p in sorted(r["pulls"], key=lambda x: -int(x["number"]))]
        sections.append({"title": r["repo"], "lines": [
            f"Its pull requests belong to the project {row['project']}. "
            + (f"{len(rows)} on the stand-in." if rows else "None yet: open one below.")], "rows": rows})
    codes = ", ".join(f"{r['project']} for {r['repo']}" for r in repos)
    options = [[r["repo"], r["repo"]] for r in repos]
    example = f"{repos[0]['project']}-12" if repos else "WEB-12"
    sections.append({"title": "", "forms": [{
        "label": "Open a pull request", "verb": "open", "open": True, "submit": "Open pull request",
        "help": KEYS_HELP.format(example=example, codes=codes or "the project of each repository"),
        "fields": [
            {"name": "repo", "label": "Repository", "kind": "select", "options": options, "required": True},
            {"name": "title", "label": "Title", "required": True},
            {"name": "branch", "label": "Branch", "help": "Leave it empty and the stand-in makes one from the title."},
            {"name": "author", "label": "Who opened it (GitHub login)", "suggest": people, "required": True,
             "value": people[0] if people else "",
             "help": "A login the practice has mapped to a person, or Nova treats it as a stranger's pull request."},
            {"name": "diff", "label": "Its change (optional)", "kind": "textarea",
             "help": "Paste a diff, or leave it empty and the stand-in makes a small one from the title and branch."}]}]})
    return {"intro": INTRO,
            "lines": [f"Nova reads these on its next sync (about every {cfg['poll_seconds']} seconds), or press Sync now."],
            "forms": [_button("Sync now", "sync", {}, tone="primary")], "sections": sections}
