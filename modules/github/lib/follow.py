"""What a pull request does to the stories it is for: the actions of ``github-follow`` and ``github-link``.

A story is moved only by its own project's workflow, so every move here is ``record.advance`` (the core's action that
finishes the open work of a record's own run by the edge that leads to a state); nothing writes a story's status. Each
action goes story by story and keeps one story's trouble from stopping the others: what a story's workflow refuses is
told to the project lead, never raised. The follow workflow's table, row by row, is in workflows/github-follow.toml.

What is told is told once: ``told`` on the pull request holds a flag for each piece of news (a story with nobody to work
it, a pull request opened for a finished story, a story whose pull requests were all closed), so a poll that changes
the pull request again does not repeat it, and a flag goes when what it said no longer holds."""

from nova import schema

OPEN = ("todo", "in-progress", "in-review")
FINISHED = ("done", "wont-do")
WORDS = {"todo": "To do", "in-progress": "In progress", "in-review": "In review", "done": "Done", "wont-do": "Won't do"}
KINDS = ("unassigned", "finished", "closed", "assign-failed", "held")   # the news whose flags go once it no longer holds


def _lb():
    return lib   # noqa: F821 - the module loader's ``lib``


def _read(hub, ref):
    return hub.records.read(*str(ref).split("/", 1)) if ref and "/" in str(ref) else None


def _project_ref(hub, story: dict) -> str | None:
    """The project an issue is in: the project at the root of its owners (an issue is owned by an epic, a story or the project)."""
    chain = hub.owner_chain(story) if story else []
    return chain[-1] if chain else None


def _refs(values) -> list[str]:
    return [r for r in (schema.ref_of(v) for v in values or []) if r]


def _name(hub, ref: str, rec: dict) -> str:
    return f"{hub.key_of(ref) or ref} {rec.get('title') or ''}".strip()


def _pull_words(pr: dict) -> str:
    return f"{pr.get('repo')}#{int(pr.get('number') or 0)}"


def _phrase(words: list[str]) -> str:
    """"pull request a#1", "pull requests a#1 and a#2", "pull requests a#1, a#2 and a#3"."""
    if len(words) == 1:
        return f"pull request {words[0]}"
    return f"pull requests {', '.join(words[:-1])} and {words[-1]}"


def _merged_words(hub, sref: str, pr_ref: str, pr: dict) -> list[str]:
    """The merged pull requests that settle a story (every one, as ``owner/name#number``), or none when the story is not
    finished by a merge. The pull request that happened to change (a later one, closed unmerged) is not the one that
    settled it, so the words name the merged ones."""
    lb = _lb()
    pulls = {ref: p for ref, p in lb.rollup.pulls_of(hub, sref)}
    pulls.setdefault(pr_ref, pr)
    merged = sorted((p for p in pulls.values() if p.get("state") == "merged"),
                    key=lambda p: (str(p.get("repo") or ""), int(p.get("number") or 0)))
    return [_pull_words(p) for p in merged]


def _lead(hub, story: dict) -> str | None:
    """The project lead of a story's project (a member id), or None."""
    proj = _read(hub, _project_ref(hub, story))
    return (proj or {}).get("lead") or None


def _person(hub, mid) -> bool:
    row = hub.db.members.get(mid) if mid else None
    return bool(row and row.get("kind") == "person" and row.get("status") == "active")


def _tell(engine, run, step, text: str, story_ref: str, story: dict, about: str | None = None) -> None:
    """A notice to the story's project lead (the role's holders when the lead cannot be told)."""
    engine.alert(run, step, text, assignee=_lead(engine.hub, story), role="project-management-lead", about=about or story_ref)


def _write_told(hub, actor, run, pr_ref: str, told: list) -> None:
    pr = _read(hub, pr_ref)
    if pr is not None and list(pr.get("told") or []) != told:
        hub.update_record(actor, pr_ref, {**pr, "told": told}, run_id=run["id"])


# --------------------------------------------------------------------------------------------------------- settling
def act_settle(engine, run, step, params, actor):
    """``github.settle``: each story the pull request is for gets its GitHub state worked out again from all of its
    pull requests (not this one alone) and written when it changed."""
    hub, lb = engine.hub, _lb()
    pr_ref = str(params.get("ref") or run["record"])
    pr = _read(hub, pr_ref) or {}
    settled, failed = {}, []
    for sref in _refs(pr.get("stories")):
        story = _read(hub, sref)
        if story is None:
            continue
        try:
            with hub.db:   # a savepoint each: a story refused leaves nothing half-written, and the others stay
                settled[sref] = lb.rollup.settle_issue(hub, sref, actor, run["id"])
        except Exception as exc:  # noqa: BLE001 - one story's refusal does not stop the others
            failed.append(sref)
            _tell(engine, run, step, f"{_name(hub, sref, story)}: its pull request state could not be written ({_why_not(exc)})",
                  sref, story)
    return {"settled": settled, "failed": failed,
            "summary": f"Worked out the pull request state of {len(settled)} stor{'y' if len(settled) == 1 else 'ies'}"
                       + (f"; {len(failed)} could not be written" if failed else "") + "."}


def act_settled(engine, run, step, params, actor):
    """``github.settled``: the follow's last step. When ``settle`` could not write a story's state, this step fails, so
    the run shows it needs a person rather than reading "completed". It fails on its own: the stories that were written
    stay written (``settle`` already finished, and a failing step undoes only what it did itself)."""
    hub = engine.hub
    failed = [str(r) for r in ((run.get("ctx") or {}).get("settle") or {}).get("failed") or []]
    if failed:
        keys = ", ".join(hub.key_of(r) or r for r in failed)
        raise ValueError(f"The pull request state of {keys} could not be written. The project lead was told why. "
                         f"Put it right on the story, then start \"Update its stories now\" again.")
    return {"summary": "Every story's pull request state was written."}


def act_assign(engine, run, step, params, actor):
    """``github.assign``: each story of the pull request that has nobody assigned gets the pull request's author (a
    member the GitHub login is mapped to), unless the pull request was closed without merging. The assignee is no status, so any run may write it; a refusal (the person holds
    no project role, or is not in a private project) is told once to the project lead, with the reason. ``ref``: only that
    story."""
    hub = engine.hub
    pr_ref = str(run["record"])
    pr = _read(hub, pr_ref) or {}
    mid = pr.get("author") if pr.get("state") != "closed" else None   # one closed unmerged is no one's start of the work
    done, failed = [], []
    for sref in ([str(params["ref"])] if params.get("ref") else _refs(pr.get("stories"))):
        story = _read(hub, sref)
        if story is None or not mid or story.get("assignee") or story.get("status") in FINISHED:
            continue
        try:
            hub.update_record(actor, sref, {**story, "assignee": mid}, run_id=run["id"])
            done.append(sref)
        except Exception as exc:  # noqa: BLE001 - said in words, once, to whoever answers for the project
            failed.append(sref)
            flag, told = f"assign-failed:{sref}", list((_read(hub, pr_ref) or {}).get("told") or [])
            if flag not in told:
                who = (hub.db.members.get(mid) or {}).get("name") or mid
                _tell(engine, run, step, f"{_name(hub, sref, story)}: pull request {_pull_words(pr)} is by {who}, but "
                      f"{who} could not be made its assignee ({_why_not(exc)}). Assign someone on the story's page.",
                      sref, story)
                _write_told(hub, actor, run, pr_ref, told + [flag])
    return {"assigned": done, "failed": failed,
            "summary": f"Assigned {len(done)} stor{'y' if len(done) == 1 else 'ies'} to the author."
            if done else "Nobody needed assigning."}


# ---------------------------------------------------------------------------------------------------------- moving
REVIEW_FLOW, REVIEW_STEP = "project-management-review", "review"   # the projects workflow with a review, and the work In review


def _workflow_of(hub, story: dict) -> str | None:
    """The workflow id the story walks: its own (meta), else the project's."""
    wid = (story.get("meta") or {}).get("workflow")
    if wid:
        return wid
    proj = _read(hub, _project_ref(hub, story))
    return (proj or {}).get("workflow")


def _may_review(engine, hub, sref: str, story: dict, mine: str) -> set | None:
    """The people the story's review step may be given to now, as its workflow says (its role's people whom its ``not_by``,
    the project's reach and the people the work is for do not keep off it: ``Engine.assignable``), or None when it cannot be
    worked out (no open work, no review step)."""
    rt = hub.record_type(sref.split("/", 1)[0])
    opened = hub.open_step(hub.type_for(rt, story) if rt else rt, sref) if rt else None
    if not opened:
        return None
    wrun, wf, wstep, _ = opened
    review = next((s for s in wf.steps if s.id == REVIEW_STEP), None)
    if review is None:
        return None
    n = engine.assignable(wf.id, wf.title, review, run=wrun, mover={"id": mine} if mine else None, doing=wstep.id,
                          rec=story, about=sref)
    return {m["id"] for m in n["people"]} if n else set()


def _reviewer(engine, sref: str, story: dict, pr: dict) -> str | None:
    """Whom a story sent for review goes to: one of the people its review step may be given to (so never someone its own
    ``not_by`` or the project's reach keeps off it), who is not the one who works the story and, when the project lists
    its members, one of them. The pull request's own reviewer first, then the project's lead, then the others. None when
    there is nobody."""
    hub = engine.hub
    proj = _read(hub, _project_ref(hub, story)) or {}
    members = [str(m).removeprefix("member:") for m in proj.get("members") or []]
    lead = str(proj.get("lead") or "").removeprefix("member:")
    mine = str(schema.ref_of(story.get("assignee")) or story.get("assignee") or "").removeprefix("member:")
    may = _may_review(engine, hub, sref, story, mine)
    if not may:
        return None
    first = str(schema.ref_of(pr.get("reviewer")) or pr.get("reviewer") or "").removeprefix("member:")
    return next((m for m in dict.fromkeys([first, lead, *members, *sorted(may)])
                 if m and m != mine and m in may and (not members or m in members)), None)


def _answer(engine, sref: str, story: dict, pr: dict, frm: str, to: str, merged: list[str] | None = None):
    """What the story's open work is answered with when GitHub moves it, and who is given the work the move sets going:
    ``(answer, assign)``; ``assign`` is the engine's picks (``{"project-management-review/review": "<member>"}``), empty when none
    is needed. ``(None, {})`` when it cannot be answered (a move to In progress with nobody assigned). Each answer names
    the pull request in plain words (the Pull requests tab has the link); the move's History line is ``_said``."""
    hub = engine.hub
    what = _phrase(merged) if merged else f"pull request {_pull_words(pr)}"
    if (frm, to) == ("todo", "in-progress"):
        assignee = str(schema.ref_of(story.get("assignee")) or story.get("assignee") or "").removeprefix("member:")
        return ({"assignee": assignee}, {}) if assignee else (None, {})
    if (frm, to) == ("in-review", "in-progress"):
        return {"comment": f"Changes were requested on {what} on GitHub."}, {}
    if to == "in-review":
        asked = {"requested": "review requested", "approved": "approved"}.get(pr.get("review"), "ready for review")
        if merged or pr.get("state") == "merged":
            asked = "merged"
        answer = {"note": f"Sent for review because {what} {'are' if merged and len(merged) > 1 else 'is'} {asked} on GitHub."}
        if _workflow_of(hub, story) == REVIEW_FLOW:
            who = _reviewer(engine, sref, story, pr)
            return (answer, {f"{REVIEW_FLOW}/{REVIEW_STEP}": who}) if who else (None, {})
        return answer, {}
    if to == "done":
        if frm == "in-review":
            return {"comment": f"Merged on GitHub: {what}."}, {}
        return {"note": f"Merged on GitHub: {what}."}, {}
    return {}, {}


def _because(pr: dict, frm: str, to: str, merged: list[str] | None = None) -> str:
    """Why a story was moved, in a few words: said in the follow run's step, so the story's History names the pull request."""
    what = _phrase(merged) if merged else f"pull request {_pull_words(pr)}"
    was = "were" if merged and len(merged) > 1 else "was"
    if (frm, to) == ("todo", "in-progress"):
        return f"Started because {what} was opened"
    if (frm, to) == ("in-review", "in-progress"):
        return f"Sent back to In progress because changes were requested on {what}"
    if to == "in-review":
        return f"Sent for review because {what} is ready for it"
    if to == "done":
        return f"Done because {what} {was} merged"
    return f"Moved because {what} changed"


def _said(pr: dict, frm: str, to: str, merged: list[str] | None = None) -> str:
    """What the story's History says on a move GitHub made: where it went and what happened on GitHub, in plain words
    ("Moved to In review: pull request owner/name#12 was opened for review on GitHub"). The pull request is named as
    ``owner/name#number`` only: never its title or branch, which are words from outside."""
    what = _phrase(merged) if merged else f"pull request {_pull_words(pr)}"
    if merged or pr.get("state") == "merged":
        happened = f"{what} {'were' if merged and len(merged) > 1 else 'was'} merged"
    elif (frm, to) == ("in-review", "in-progress"):
        happened = f"changes were requested on {what}"
    elif to == "in-review":
        happened = {"approved": f"{what} was approved",
                    "requested": f"{what} was opened for review"}.get(pr.get("review"), f"{what} is ready for review")
    elif pr.get("state") == "draft":
        happened = f"{what} was opened as a draft"
    else:
        happened = f"{what} was opened"
    return f"Moved to {WORDS.get(to, to)}: {happened} on GitHub"


def _stuck(engine, run, step, pr: dict, sref: str, story: dict, frm: str, to: str, words: str) -> None:
    """Tell the project lead, once, that a story could not be moved (and why)."""
    flag, told = f"stuck:{sref}:{frm}:{to}", list(pr.get("told") or [])
    if flag not in told:
        _tell(engine, run, step, f"{_name(engine.hub, sref, story)} could not be moved from {WORDS.get(frm, frm)} to "
              f"{WORDS.get(to, to)} to follow pull request {_pull_words(pr)}: {words}. Move it yourself on its page.",
              sref, story)
        _write_told(engine.hub, engine.automation_actor(run), run, str(run["record"]), told + [flag])


def _why_not(exc: Exception) -> str:
    """What refused a move, in words: the reasons an ``Invalid`` carries (its ``str`` is only the heading), else its text."""
    problems = [str(x) for x in getattr(exc, "problems", None) or [] if x]
    return ("; ".join(problems) or str(exc)).removeprefix("record.advance: ").rstrip(". ")


def act_advance(engine, run, step, params, actor):
    """``github.advance``: move the story ``ref`` to the state ``to`` through ``record.advance`` (the story's own
    workflow takes its open work, answered with what GitHub says). Returns ``{advanced, why, code, summary}``. A project
    whose workflow has no such move is passed over quietly; a story nobody is assigned to, or that has nobody to review it, is
    not moved and the lead is told once; a refusal of the story's workflow is told to the project lead once and returned,
    never raised, and leaves nothing of the attempt behind."""
    from nova.engine import CORE_ACTIONS
    hub = engine.hub
    sref, to = str(params.get("ref") or ""), str(params.get("to") or "")
    story, pr = _read(hub, sref), _read(hub, run["record"])
    if story is None or pr is None:
        return {"advanced": False, "why": "the story or the pull request is gone", "summary": "Nothing to move."}
    frm = story.get("status")
    rt = hub.record_type(sref.split("/", 1)[0])
    rt = hub.type_for(rt, story) if rt else rt
    if rt is None or not rt.transition(frm, to):
        why = f"its project's workflow has no move from {WORDS.get(frm, frm)} to {WORDS.get(to, to)}"
        return {"advanced": False, "why": why, "code": "no-edge", "summary": f"{_name(hub, sref, story)}: {why}."}
    merged = _merged_words(hub, sref, str(run["record"]), pr) if story.get("github_state") == "merged" else None
    answer, assign = _answer(engine, sref, story, pr, frm, to, merged)
    if answer is None:
        why = ("nobody is assigned to it" if to == "in-progress" else
               "nobody who works in the project can be sent it to review")
        if to == "in-review":
            _stuck(engine, run, step, pr, sref, story, frm, to, why)
        return {"advanced": False, "why": why, "summary": f"{_name(hub, sref, story)}: {why}; not moved."}
    advance = CORE_ACTIONS.get("record.advance")
    if advance is None:
        raise ValueError("this Nova's core has no record.advance: the github module needs a newer core")
    given = {"ref": sref, "to": to, "answer": answer, "say": _said(pr, frm, to, merged), **({"assign": assign} if assign else {})}
    try:
        with hub.db:   # a savepoint: a move the story's workflow refuses leaves nothing of the attempt (a "taken by" event) behind
            out = advance(engine, run, step, given, actor) or {}
    except Exception as exc:  # noqa: BLE001 - the story's own workflow refused: told, not raised
        words = _why_not(exc)
        _stuck(engine, run, step, pr, sref, story, frm, to, words)
        return {"advanced": False, "why": words, "summary": f"{_name(hub, sref, story)} was not moved: {words}."}
    moved = bool(out.get("advanced"))
    return {"advanced": moved, "why": str(out.get("why") or ""), "code": out.get("code"),
            "because": _because(pr, frm, to, merged) if moved else None,
            "summary": f"{_name(hub, sref, story)} moved to {WORDS.get(to, to)}. {_because(pr, frm, to, merged)}." if moved
            else f"{_name(hub, sref, story)} stays {WORDS.get(frm, frm)}" + (f": {out['why']}." if out.get("why") else ".")}


def _no_edge(res: dict) -> bool:
    """Whether a refused move is "the story's workflow has no such move" (so the walk tries the next). The core's
    ``record.advance`` says so with ``code == "no-edge"``; the wording test is the fallback only until that code is in
    every core this module meets."""
    if res.get("code") is not None:
        return res["code"] == "no-edge"
    why = str(res.get("why") or "")
    return "no edge" in why or "no move" in why


# What the story's own roll-up (``github_state``, worked out from ALL of its pull requests) asks of its status, as the next
# state to go to from each status; the walk goes on from where the story got to, and stops at the first move that is not
# made (a project whose workflow has no such move, nobody to work or review it). "merged" is the owner's rule: no pull
# request for the story is open or draft and at least one is merged (a pull request closed without merging never holds
# it back); a story still To do then walks To do, In progress, (In review, in a project that reviews,) Done in the one
# follow run. "done" from In progress is tried first and In review only when the story's workflow has no such edge.
NEXT = {
    "draft": {"todo": "in-progress"},
    "open": {"todo": "in-progress"},
    "review-requested": {"todo": "in-progress", "in-progress": "in-review"},
    "approved": {"todo": "in-progress", "in-progress": "in-review"},
    "changes-requested": {"todo": "in-progress", "in-review": "in-progress"},
    "merged": {"todo": "in-progress", "in-progress": "done", "in-review": "done"},
}
MAX_WALK = 4


def _take_for_author(engine, run, step, sref: str, pr: dict) -> bool:
    """A story the follow just left In progress, whose open work is given to the pull request's author (the member its
    GitHub login is mapped to): the author is working it, on GitHub, so the work is taken by them through the engine's own
    claim, as theirs, caused by this run's step (the track and the story's History say they took it, and the follow that
    made them). Work given to anyone else, one already taken, one the author may not take, or a pull request nobody
    maps to a member is left as it is."""
    hub = engine.hub
    mid = str(schema.ref_of(pr.get("author")) or pr.get("author") or "").removeprefix("member:")
    story = _read(hub, sref)
    if not mid or pr.get("state") == "closed" or story is None or story.get("status") != "in-progress":
        return False
    if not _person(hub, mid) or str(schema.ref_of(story.get("assignee")) or story.get("assignee") or "").removeprefix("member:") != mid:
        return False
    rt = hub.record_type(sref.split("/", 1)[0])
    opened = hub.open_step(hub.type_for(rt, story) if rt else rt, sref) if rt else None
    if not opened:
        return False
    item = opened[3]
    if item.get("status") != "open" or item.get("assignee") != mid:
        return False
    cause = (run["steps"].get(step.id) or {}).get("cause") or run.get("root_event")
    try:
        with hub.db:   # a savepoint: a claim the engine refuses leaves nothing of the attempt behind
            member = hub.member(mid)
            if not engine.eligibility(member, item)[0]:   # asked first: a refusal would put "refused" on the track
                return False
            engine.claim(member, item["id"], cause=cause)
    except Exception:  # noqa: BLE001 - the work stays given, not taken: the author takes it on its page
        return False
    return True


def act_move(engine, run, step, params, actor):
    """``github.move``: each story the pull request is for is moved as ``NEXT`` says of its roll-up (read after
    ``github.settle``), one move at a time through ``github.advance``, until it gets nowhere. Returns what each story did."""
    hub = engine.hub
    pr_ref = str(params.get("ref") or run["record"])
    pr = _read(hub, pr_ref) or {}
    out, why = {}, []
    for sref in _refs(pr.get("stories")):
        moved, tried = [], set()
        for _ in range(MAX_WALK):
            story = _read(hub, sref)
            if story is None:
                break
            to = (NEXT.get(story.get("github_state")) or {}).get(story.get("status"))
            if not to or (story.get("status"), to) in tried:
                break
            tried.add((story.get("status"), to))
            res = act_advance(engine, run, step, {"ref": sref, "to": to}, actor)
            if not res.get("advanced") and to == "done" and story.get("status") == "in-progress" and _no_edge(res):
                to = "in-review"   # a project that reviews: the finished work goes to its review first
                tried.add((story.get("status"), to))
                res = act_advance(engine, run, step, {"ref": sref, "to": to}, actor)
            if not res.get("advanced"):
                break
            moved.append(to)
            why.append(f"{_name(hub, sref, _read(hub, sref) or {})} is {WORDS.get(to, to)}: {res['because'].lower()}.")
        if moved:
            out[sref] = moved
            if "in-progress" in moved:   # started (or sent back) by a pull request of the person the work is given to
                _take_for_author(engine, run, step, sref, pr)
    n = len(out)
    return {"moved": out, "summary": (f"Moved {n} stor{'y' if n == 1 else 'ies'} to follow the pull request. "
                                      + " ".join(why)) if n else "No story needed moving."}


# ----------------------------------------------------------------------------------------------------------- telling
def act_tell(engine, run, step, params, actor):
    """``github.tell``: the news a person has to act on, told once each: a story waiting to start with a pull request but
    no one to work it and an author who is mapped to no member; a pull request opened (or reopened) for a story that is
    already done or won't-do (nothing is reopened: raise a follow-up); a story whose pull requests were all closed
    without merging. The project lead is told, and the story's assignee too when it is a finished story."""
    hub, lb = engine.hub, _lb()
    pr_ref = str(params.get("ref") or run["record"])
    pr = _read(hub, pr_ref) or {}
    told = list(pr.get("told") or [])
    now, said = set(), 0
    login = pr.get("author_login") or "the author"
    for sref in _refs(pr.get("stories")):
        story = _read(hub, sref)
        if story is None:
            continue
        status, g, name = story.get("status"), story.get("github_state"), _name(hub, sref, story)
        if f"assign-failed:{sref}" in told and not story.get("assignee"):
            now.add(f"assign-failed:{sref}")
        if status == "todo" and g in lb.rollup.LIVE and not story.get("assignee") and not pr.get("author"):
            flag = f"unassigned:{sref}"
            now.add(flag)
            if flag not in told:
                _tell(engine, run, step, f"{name}: pull request {_pull_words(pr)} is open for it, but nobody is assigned, "
                      f"and Nova does not know who {login} is. Assign someone on the story's page. To have Nova do it "
                      f"next time, ask a policy owner to add {login} to the GitHub logins.", sref, story)
                told.append(flag)
                said += 1
        if status in FINISHED and pr.get("state") in ("draft", "open"):
            flag = f"finished:{sref}"
            now.add(flag)
            if flag not in told:
                text = (f"{name} is {'done' if status == 'done' else 'closed as Won' + chr(39) + 't do'}, but pull "
                        f"request {_pull_words(pr)} is {'a draft' if pr.get('state') == 'draft' else 'still open'} for "
                        f"it. Nothing was reopened: raise a follow-up issue if there is more to do.")
                lead, mine = _lead(hub, story), story.get("assignee")
                engine.alert(run, step, text, assignee=lead, role="project-management-lead", about=pr_ref)
                if mine and mine != lead and _person(hub, mine):
                    engine.alert(run, step, text, assignee=mine, about=pr_ref)
                told.append(flag)
                said += 1
        if g == "closed" and status in OPEN:
            flag = f"closed:{sref}"
            now.add(flag)
            if flag not in told:
                _tell(engine, run, step, f"{name}: every pull request for it was closed without merging "
                      f"({_pull_words(pr)}), so the story is not finished. Open another pull request, or close the story "
                      f"yourself.", sref, story)
                told.append(flag)
                said += 1
    held = [r for r in _refs(pr.get("held_back")) if r not in _refs(pr.get("stories"))]
    if held and pr.get("held_why"):   # named by a pull request Nova does not follow (a stranger's, or naming too many)
        flag = f"held:{pr_ref}"
        now.add(flag)
        if flag not in told:
            proj = _read(hub, schema.ref_of(pr.get("project"))) or {}
            engine.alert(run, step, str(pr["held_why"]), assignee=proj.get("lead") or None, role="project-management-lead",
                         about=pr_ref)
            told.append(flag)
            said += 1
    told = [f for f in told if f.split(":", 1)[0] not in KINDS or f in now]   # what no longer holds is forgotten
    _write_told(hub, actor, run, pr_ref, told)
    return {"told": said, "summary": f"Told {said} piece{'' if said == 1 else 's'} of news." if said else "Nothing to tell."}


# ------------------------------------------------------------------------------------------------------ linking by hand
def _not_linked(why: str) -> dict:
    """A link or unlink that cannot be made: the run ends with this plain result, not a failure (the person chose
    wrongly; it is not for a policy owner to put right)."""
    return {"linked": False, "stories": [], "follow": None, "summary": f"Not linked: {why}"}


def act_link(engine, run, step, params, actor):
    """``github.link``: a person links a story to the pull request, or takes a link they made off. The story must be an
    issue of the pull request's own project. A story linked by its key in the title, branch or description is not
    unlinked here (the next read of the pull request would link it again): the key comes out of the text. The story's
    GitHub state is worked out again, and ``github-follow`` is started on the pull request, so the story moves as the poll
    would have moved it. A pick that cannot be made (another project's issue, nothing to unlink, a link made by the key)
    ends the run with "Not linked: <why>", never a failed step. A link by hand counts for a pull request by anyone."""
    hub, lb = engine.hub, _lb()
    pr_ref, sref = str(params.get("ref") or run["record"]), schema.ref_of(params.get("story")) or str(params.get("story") or "").strip()
    change = str(params.get("change") or "link")
    pr, story = _read(hub, pr_ref), _read(hub, sref)
    if pr is None:
        raise ValueError(f"there is no {pr_ref}")
    if story is None or not hub.is_a(sref.split("/", 1)[0], "Issue"):
        return _not_linked("that is not a story, bug or task. Pick an issue.")
    name = _name(hub, sref, story)
    if _project_ref(hub, story) != schema.ref_of(pr.get("project")):
        proj = _read(hub, schema.ref_of(pr.get("project"))) or {}
        return _not_linked(f"{name} is in another project. Pick an issue of {proj.get('title') or proj.get('code') or 'the same project'}"
                           f", the project of {pr.get('repo')}.")
    hand, keyed = _refs(pr.get("hand_linked")), _refs(pr.get("keyed"))
    if change == "unlink":
        if sref not in hand:
            if sref in keyed:
                return _not_linked(f"{name} is linked by its key in the title, branch or description of the pull request, "
                                   f"not by hand. Take the key out of the text on GitHub, and it is unlinked when Nova "
                                   f"next reads it.")
            return _not_linked(f"{name} is not linked to {_pull_words(pr)}.")
        hand.remove(sref)
    elif sref in keyed:   # its key in the text links it already: a hand link beside it would only be a second, silent one
        return {"linked": False, "stories": sorted({*keyed, *hand}), "follow": None,
                "summary": f"{name} is already linked to {_pull_words(pr)} by its key in the title, branch or description, "
                           f"so nothing was added."}
    elif sref not in hand:
        hand.append(sref)
    stories = sorted({*keyed, *hand})
    held = [r for r in _refs(pr.get("held_back")) if r not in stories]   # linked now: no longer left out
    hub.update_record(actor, pr_ref, {**pr, "hand_linked": hand, "stories": stories, "held_back": held,
                                      "held_why": pr.get("held_why") if held else None}, run_id=run["id"])
    lb.rollup.settle_issue(hub, sref, actor, run["id"])
    follow = None
    try:   # the story follows its pull requests from here on, as if the poll had just found this one changed
        follow = engine.start(actor, "github-follow", record=pr_ref, via_automation=True, parent=run["id"])["id"]
    except Exception as exc:  # noqa: BLE001 - the link is made; what follows from it can be started again by a poll
        follow = None
        engine.alert(run, step, f"{name} is linked, but following the pull request did not start: {str(exc)[:200]}",
                     assignee=_lead(hub, story), role="project-management-lead", about=pr_ref)
    words = "unlinked from" if change == "unlink" else "linked to"
    if change == "unlink" and sref in keyed:   # a hand link made before its key was written: the key still links it
        return {"linked": True, "stories": stories, "follow": follow,
                "summary": f"The link you made from {name} to {_pull_words(pr)} was taken off, but it stays linked by its "
                           f"key in the title, branch or description. Take the key out of the text on GitHub to unlink it."}
    return {"linked": True, "stories": stories, "follow": follow, "summary": f"{name} is {words} {_pull_words(pr)}."}
