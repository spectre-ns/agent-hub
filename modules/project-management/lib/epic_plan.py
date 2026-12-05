"""Project management, planning an epic from a wiki page (folded in from wiki-epic): the action that gives the epic its title when the lead left it empty. Business data only; nothing here
knows any one practice."""

import re

PLAN = re.compile(r"^\s*plan\s*:\s*", re.I)   # a page named "Plan: Faster loading" is for the epic "Faster loading"


def _named(title: str) -> str:
    """A title as an epic is called: spaces tidied, without a leading "Plan:", its first letter a capital."""
    title = " ".join(title.split())
    title = PLAN.sub("", title).strip() or title
    return title[:1].upper() + title[1:]


def epic_title(engine, run, step, params, actor):
    """``project-management.epic-title``: the title the lead gave the epic (the form starts with the page's), else the page's own
    (read as the lead, who started it: a page they may not read gives nothing); either without a leading "Plan:" and
    with its first letter a capital. Refused, in words, when there is neither."""
    given = _named(str(params.get("title") or ""))
    if given:
        return {"title": given}
    hub = engine.hub
    ref = str(run.get("record") or "")
    page = None
    if "/" in ref and run.get("started_by"):
        try:
            page = hub.read_record(hub.member(run["started_by"]), ref)
        except Exception:  # noqa: BLE001 - not theirs to read, or gone: they name the epic themselves
            page = None
    title = _named(str((page or {}).get("title") or ""))
    if not title:
        raise ValueError("give the epic a title")
    return {"title": title}


ACTIONS = {"project-management.epic-title": epic_title}
