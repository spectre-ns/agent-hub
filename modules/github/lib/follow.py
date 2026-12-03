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
KINDS = ("unassigned", "finished", "closed", "assign-failed")   # the news whose flags go once it no longer holds


def _lb():
    return lib   # noqa: F821 - the module loader's ``lib``


def _read(hub, ref):
    return hub.records.read(*str(ref).split("/", 1)) if ref and "/" in str(ref) else None


def _refs(values) -> list[str]:
    return [r for r in (schema.ref_of(v) for v in values or []) if r]


def _name(hub, ref: str, rec: dict) -> str:
    return f"{hub.key_of(ref) or ref} {rec.get('title') or ''}".strip()


def _pull_words(pr: dict) -> str:
    return f"{pr.get('repo')}#{int(pr.get('number') or 0)}"


def _lead(hub, story: dict) -> str | None:
    """The project lead of a story's project (a member id), or None."""
    proj = _read(hub, schema.ref_of(story.get("project")))
    return (proj or {}).get("lead") or None


def _person(hub, mid) -> bool:
    row = hub.db.members.get(mid) if mid else None
    return bool(row and row.get("kind") == "person" and row.get("status") == "active")


def _tell(engine, run, step, text: str, story_ref: str, story: dict, about: str | None = None) -> None:
    """A notice to the story's project lead (the role's holders when the lead cannot be told)."""
    engine.alert(run, step, text, assignee=_lead(engine.hub, story), role="project-lead", about=about or story_ref)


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
            settled[sref] = lb.rollup.settle_issue(hub, sref, actor, run["id"])
        except Exception as exc:  # noqa: BLE001 - one story's refusal does not stop the others
            failed.append(sref)
            _tell(engine, run, step, f"{_name(hub, sref, story)}: its pull request state could not be written ({exc})",
                  sref, story)
    return {"settled": settled, "failed": failed,
            "summary": f"Worked out the pull request state of {len(settled)} stor{'y' if len(settled) == 1 else 'ies'}"
                       + (f"; {len(failed)} could not be written" if failed else "") + "."}


def act_assign(engine, run, step, params, actor):
    """``github.assign``: each story of the pull request that has nobody assigned gets the pull request's author (a
    member the GitHub login is mapped to). The assignee is no status, so any run may write it; a refusal (the person holds
    no project role, or is not in a private project) is told once to the project lead, with the reason. ``ref``: only that
    story."""
    hub = engine.hub
    pr_ref = str(run["record"])
    pr = _read(hub, pr_ref) or {}
    mid = pr.get("author")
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
                _tell(engine, run, step, f"{_name(hub, sref, story)}: the pull request {_pull_words(pr)} is by {who}, but "
                      f"{who} could not be made its assignee ({exc}). Assign someone to it yourself.", sref, story)
                _write_told(hub, actor, run, pr_ref, told + [flag])
    return {"assigned": done, "failed": failed,
            "summary": f"Assigned {len(done)} stor{'y' if len(done) == 1 else 'ies'} to the author."
            if done else "Nobody needed assigning."}


# ---------------------------------------------------------------------------------------------------------- moving
def _answer(hub, story: dict, pr: dict, frm: str, to: str):
    """What the story's open work is answered with when GitHub moves it, and who is given the next work: (answer, assign),
    or (None, None) when it cannot be answered (a move to In progress with nobody assigned). Each answer names the pull
    request, so the story's history says why it moved."""
    link = pr.get("on_github") or _pull_words(pr)
    what = f"pull request {link}"
    if (frm, to) == ("todo", "in-progress"):
        assignee = story.get("assignee")
        return ({"assignee": assignee}, None) if assignee else (None, None)
    if (frm, to) == ("in-review", "in-progress"):
        return {"comment": f"Changes were requested on the {what} on GitHub."}, None
    if to == "in-review":
        asked = {"requested": "review requested", "approved": "approved"}.get(pr.get("review"), "ready for review")
        if pr.get("state") == "merged":
            asked = "merged"
        answer = {"note": f"Sent for review because the {what} is {asked} on GitHub."}
        if not story.get("deliverable"):
            answer["deliverable"] = f"The {what} on GitHub."
        who = pr.get("reviewer")
        return answer, (who if who and who != story.get("assignee") and _person(hub, who) else None)
    if to == "done":
        if frm == "in-review":
            return {"comment": f"Merged on GitHub: the {what}."}, None
        answer = {"note": f"Merged on GitHub: the {what}."}
        if not story.get("deliverable"):
            answer["deliverable"] = f"The {what}, merged on GitHub."
        return answer, None
    return {}, None


def act_advance(engine, run, step, params, actor):
    """``github.advance``: move the story ``ref`` to the state ``to`` through ``record.advance``, answering the open work
    of its own run with what GitHub says. A project whose workflow has no such move (a simple one has no In review) is
    passed over quietly. A refusal is told to the project lead once and returned, never raised."""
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
        return {"advanced": False, "why": why, "summary": f"{_name(hub, sref, story)}: {why}."}
    answer, assign = _answer(hub, story, pr, frm, to)
    if answer is None:
        return {"advanced": False, "why": "nobody is assigned to it", "summary": "Nobody is assigned: not moved."}
    advance = CORE_ACTIONS.get("record.advance")
    if advance is None:
        raise ValueError("this Nova's core has no record.advance: the github module needs a newer core")
    given = {"ref": sref, "to": to, "answer": answer, **({"assign": assign} if assign else {})}
    try:
        out = advance(engine, run, step, given, actor) or {}
    except Exception as exc:  # noqa: BLE001 - the story's own workflow refused: told, not raised
        pr_ref, flag = str(run["record"]), f"stuck:{sref}:{frm}:{to}"
        told = list(pr.get("told") or [])
        if flag not in told:
            _tell(engine, run, step, f"{_name(hub, sref, story)} could not be moved from {WORDS.get(frm, frm)} to "
                  f"{WORDS.get(to, to)} to follow the pull request {_pull_words(pr)}: {exc}", sref, story)
            _write_told(hub, actor, run, pr_ref, told + [flag])
        return {"advanced": False, "why": str(exc), "summary": f"{_name(hub, sref, story)} was not moved: {exc}"}
    moved = bool(out.get("advanced"))
    return {"advanced": moved, "why": str(out.get("why") or ""),
            "summary": f"{_name(hub, sref, story)} moved to {WORDS.get(to, to)}." if moved
            else f"{_name(hub, sref, story)} stays {WORDS.get(frm, frm)}" + (f": {out['why']}." if out.get("why") else ".")}


# What the story's own roll-up (``github_state``, worked out from all of its pull requests) asks of its status: the states
# to walk to, in order, by the status it is in. A walk stops at the first move that is not made (a project whose workflow
# has no such move, a review that needs a person's signature): the story stays where it got to.
PATHS = {
    "draft": {"todo": ["in-progress"]},
    "open": {"todo": ["in-progress"]},
    "review-requested": {"todo": ["in-progress", "in-review"], "in-progress": ["in-review"]},
    "approved": {"todo": ["in-progress", "in-review"], "in-progress": ["in-review"]},
    "changes-requested": {"todo": ["in-progress"], "in-review": ["in-progress"]},
    "merged": {"in-progress": ["done"], "in-review": ["done"]},
}


def act_move(engine, run, step, params, actor):
    """``github.move``: each story the pull request is for is moved as ``PATHS`` says of its roll-up (read after
    ``github.settle``), one move at a time through ``github.advance``. A merged story still In progress goes to Done when
    its workflow has that move, and to In review when it has not. Returns what each story did."""
    hub = engine.hub
    pr_ref = str(params.get("ref") or run["record"])
    pr = _read(hub, pr_ref) or {}
    out = {}
    for sref in _refs(pr.get("stories")):
        story = _read(hub, sref)
        if story is None:
            continue
        walk = list((PATHS.get(story.get("github_state")) or {}).get(story.get("status")) or [])
        moved = []
        for to in walk:
            res = act_advance(engine, run, step, {"ref": sref, "to": to}, actor)
            if not res.get("advanced") and to == "done" and story.get("status") == "in-progress":
                res = act_advance(engine, run, step, {"ref": sref, "to": "in-review"}, actor)   # no direct move: review
                to = "in-review"
            if not res.get("advanced"):
                break
            moved.append(to)
        if moved:
            out[sref] = moved
    n = len(out)
    return {"moved": out, "summary": f"Moved {n} stor{'y' if n == 1 else 'ies'} to follow the pull request." if n
            else "No story needed moving."}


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
                _tell(engine, run, step, f"{name}: pull request {_pull_words(pr)} is open for it, but nobody is assigned "
                      f"and {login} on GitHub is not mapped to a member (the GitHub logins in the practice's settings). "
                      f"Assign someone, or map the login.", sref, story)
                told.append(flag)
                said += 1
        if status in FINISHED and pr.get("state") in ("draft", "open"):
            flag = f"finished:{sref}"
            now.add(flag)
            if flag not in told:
                text = (f"{name} is {'done' if status == 'done' else 'closed as Won' + chr(39) + 't do'}, but pull "
                        f"request {_pull_words(pr)} ({pr.get('title') or ''}) is {pr.get('state')} for it. Nothing was "
                        f"reopened: raise a follow-up issue if there is more to do.")
                lead, mine = _lead(hub, story), story.get("assignee")
                engine.alert(run, step, text, assignee=lead, role="project-lead", about=pr_ref)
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
    told = [f for f in told if f.split(":", 1)[0] not in KINDS or f in now]   # what no longer holds is forgotten
    _write_told(hub, actor, run, pr_ref, told)
    return {"told": said, "summary": f"Told {said} piece{'' if said == 1 else 's'} of news." if said else "Nothing to tell."}


# ------------------------------------------------------------------------------------------------------ linking by hand
def act_link(engine, run, step, params, actor):
    """``github.link``: a person links a story to the pull request, or takes a link they made off. The story must be an
    issue of the pull request's own project. A story linked by its key in the title, branch or description is not
    unlinked here (the next read of the pull request would link it again): the key comes out of the text. The story's
    GitHub state is worked out again, and ``github-follow`` is started on the pull request, so the story moves as the poll
    would have moved it."""
    hub, lb = engine.hub, _lb()
    pr_ref, sref = str(params.get("ref") or run["record"]), schema.ref_of(params.get("story")) or str(params.get("story") or "").strip()
    change = str(params.get("change") or "link")
    pr, story = _read(hub, pr_ref), _read(hub, sref)
    if pr is None:
        raise ValueError(f"there is no {pr_ref}")
    if story is None or not hub.is_a(sref.split("/", 1)[0], "Issue"):
        raise ValueError(f"{sref or 'that'} is not a story, bug or task: name the issue to link")
    name = _name(hub, sref, story)
    if schema.ref_of(story.get("project")) != schema.ref_of(pr.get("project")):
        raise ValueError(f"{name} is in another project than {pr.get('repo')}: a pull request is linked only to issues of "
                         f"its own project")
    hand, keyed = _refs(pr.get("hand_linked")), _refs(pr.get("keyed"))
    if change == "unlink":
        if sref not in hand:
            if sref in keyed:
                raise ValueError(f"{name} is linked by its key in the title, branch or description of the pull request, "
                                 f"not by hand: take the key out of the text on GitHub, and it is unlinked when Nova "
                                 f"next reads it")
            raise ValueError(f"{name} is not linked to {_pull_words(pr)}")
        hand.remove(sref)
    elif sref not in hand:
        hand.append(sref)
    stories = sorted({*keyed, *hand})
    hub.update_record(actor, pr_ref, {**pr, "hand_linked": hand, "stories": stories}, run_id=run["id"])
    lb.rollup.settle_issue(hub, sref, actor, run["id"])
    follow = None
    try:   # the story follows its pull requests from here on, as if the poll had just found this one changed
        follow = engine.start(actor, "github-follow", record=pr_ref, via_automation=True, parent=run["id"])["id"]
    except Exception as exc:  # noqa: BLE001 - the link is made; what follows from it can be started again by a poll
        follow = None
        engine.alert(run, step, f"{name} is linked, but following the pull request did not start: {str(exc)[:200]}",
                     assignee=_lead(hub, story), role="project-lead", about=pr_ref)
    words = "unlinked from" if change == "unlink" else "linked to"
    return {"stories": stories, "follow": follow, "summary": f"{name} is {words} {_pull_words(pr)}."}
