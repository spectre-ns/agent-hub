"""Where a pull request stands (its state, its review, its checks, from what GitHub says), and where an issue stands over
all of its pull requests. Pure functions of GitHub's own shapes, then the one place that writes an issue's roll-up.

The owner's rules, in one place:

* review: a review asked for (a request, and a re-request after changes) comes before changes requested, which comes
  before approved, which comes before none. A reviewer's latest decisive review (approved, changes requested, dismissed)
  is the one that counts; a comment alone changes nothing.
* an issue is ``merged`` when none of its pull requests is open or draft and at least one is merged. A pull request
  closed without merging never holds that back and, alone, gives ``closed``. Otherwise the most urgent open one is what
  it says: changes requested, review requested, approved, open, draft."""

from nova import schema

REL = "pull-request-for"          # the link a pull request's Stories field makes (the type says it too)
URGENT = ("changes-requested", "review-requested", "approved", "open", "draft")
LIVE = ("draft", "open", "review-requested", "changes-requested", "approved", "merged")   # a story's states of a live pull request
DECISIVE = ("APPROVED", "CHANGES_REQUESTED", "DISMISSED")
FAILING = ("failure", "timed_out", "cancelled", "action_required", "startup_failure")
PASSING = ("success", "neutral", "skipped")


def pull_state(p: dict) -> str:
    """draft, open, merged or closed, from a pull request as GitHub lists it."""
    if p.get("merged_at") or p.get("merged") is True:
        return "merged"
    if str(p.get("state") or "").lower() == "closed":
        return "closed"
    return "draft" if p.get("draft") else "open"


def decided(reviews, ok=None) -> dict:
    """Each reviewer's standing review: {login: 'APPROVED' | 'CHANGES_REQUESTED'}, in the order they gave it (oldest
    first), from the reviews as GitHub lists them. A comment, a pending review and one that was dismissed count for
    nothing; a later decision replaces an earlier one by the same person. ``ok(login, author_association)``: whose reviews
    count at all (the practice's own people: ``config.trusted``); a review by anyone else is left out, whatever it says.
    None: everyone's counts."""
    out: dict = {}
    rows = [r for r in reviews or [] if isinstance(r, dict)
            and (ok is None or ok(str(((r.get("user") or {}).get("login")) or ""), r.get("author_association")))]
    rows.sort(key=lambda r: (str(r.get("submitted_at") or ""), r.get("id") if isinstance(r.get("id"), int) else 0))
    for r in rows:
        who = str(((r.get("user") or {}).get("login")) or "").lower()
        state = str(r.get("state") or "").upper()
        if not who or state not in DECISIVE:
            continue
        out.pop(who, None)
        if state != "DISMISSED":
            out[who] = state
    return out


def review_of(reviews, requested, ok=None) -> str:
    """none, requested, changes-requested or approved. ``requested``: the people and teams whose review is asked for now.
    ``ok``: whose reviews count (see ``decided``)."""
    if requested:
        return "requested"
    states = set(decided(reviews, ok).values())
    if "CHANGES_REQUESTED" in states:
        return "changes-requested"
    return "approved" if "APPROVED" in states else "none"


def checks_of(runs, combined) -> str | None:
    """none, pending, passing or failing, from the check runs and the combined commit status of the pull request's head.
    None when neither was read (nothing to say). Failing beats pending beats passing."""
    if runs is None and combined is None:
        return None
    seen = failing = pending = False
    for r in runs or []:
        if not isinstance(r, dict):
            continue
        seen = True
        if str(r.get("status") or "").lower() != "completed":
            pending = True
        elif str(r.get("conclusion") or "").lower() in FAILING:
            failing = True
        elif str(r.get("conclusion") or "").lower() not in PASSING:
            pending = True
    if isinstance(combined, dict) and int(combined.get("total_count") or len(combined.get("statuses") or []) or 0) > 0:
        seen = True
        state = str(combined.get("state") or "").lower()
        if state in ("failure", "error"):
            failing = True
        elif state != "success":
            pending = True
    if failing:
        return "failing"
    if pending:
        return "pending"
    return "passing" if seen else "none"


def facet(pr: dict) -> str:
    """What one open or draft pull request says of its issue: its place in the urgent order."""
    if pr.get("state") == "draft":
        return "draft"
    return {"changes-requested": "changes-requested", "requested": "review-requested",
            "approved": "approved"}.get(str(pr.get("review") or "none"), "open")


def rollup(prs) -> str | None:
    """An issue's GitHub state over all its pull requests (records, or anything with ``state`` and ``review``); None
    when it has none."""
    prs = [p for p in prs if p]
    open_ = [facet(p) for p in prs if p.get("state") in ("draft", "open")]
    if open_:
        return min(open_, key=URGENT.index)
    if any(p.get("state") == "merged" for p in prs):
        return "merged"
    return "closed" if prs else None


def pulls_of(hub, issue_ref: str) -> list[tuple[str, dict]]:
    """Every pull request whose Stories names the issue, as (reference, record): found by the links that field makes (the
    hub's own way, as a workflow's ``for_each`` over ``linked`` finds them), each confirmed against the record itself."""
    refs = sorted({r["from_ref"] for r in hub.db.links.find({"to_ref": issue_ref, "rel": REL,
                                                             "from_ref": hub.family_rx("GitHubPullRequest")},
                                                            fields=["from_ref"])})
    found = hub.records.read_many(refs)
    return [(ref, found[ref]) for ref in refs
            if ref in found and issue_ref in {schema.ref_of(v) for v in found[ref].get("stories") or []}]


def settle_issue(hub, issue_ref: str, actor: dict, run_id: str | None = None) -> str | None:
    """Work out the issue's GitHub state from all its pull requests and write it when it changed. Returns the state it
    has now (None for an issue that never had a pull request: its field stays unset). Written as ``actor`` (the sync, or
    a workflow's automation with its ``run_id``): the field is only a workflow's to write."""
    rec = hub.records.read(*issue_ref.split("/", 1))
    if rec is None:
        return None
    new = rollup([p for _, p in pulls_of(hub, issue_ref)])
    cur = rec.get("github_state")
    if new is None:
        new = "none" if cur not in (None, "none") else cur   # all its pull requests were unlinked: say none
    if new == cur:
        return new
    hub.update_record(actor, issue_ref, {**rec, "github_state": new}, run_id=run_id)
    return new
