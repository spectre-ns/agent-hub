"""Wiki to epic: the action that gives the epic its title when the lead left it empty. Business data only; nothing here
knows any one practice."""

import re

PLAN = re.compile(r"^\s*plan\s*:\s*", re.I)   # a page named "Plan: Faster loading" is for the epic "Faster loading"


def epic_title(engine, run, step, params, actor):
    """``wiki-epic.title``: the title the lead gave the epic, else the page's own (read as the lead, who started it:
    a page they may not read gives nothing), without a leading "Plan:". Refused, in words, when there is neither."""
    given = " ".join(str(params.get("title") or "").split())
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
    title = " ".join(str((page or {}).get("title") or "").split())
    title = PLAN.sub("", title).strip() or title
    if not title:
        raise ValueError("give the epic a title")
    return {"title": title}


ACTIONS = {"wiki-epic.title": epic_title}
