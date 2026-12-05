"""Telling people about a proposal: the contracts lead when it is withdrawn, the lead and the managers when the agency answers.

Notices go to people only (``alert`` and the board never reach an agent). Each says the proposal's key and title and, for a
withdrawal, the reason the person typed, or the agency's answer; nothing else of the record, because a notice's title may be
shown where the record is not."""

MAX_TEXT = 200   # a notice's title


def _cap(text: str) -> str:
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT - 1].rstrip() + "…"


def _active_person(hub, mid) -> bool:
    row = hub.db.members.get(mid) if mid else None
    return bool(row and row.get("kind") == "person" and row.get("status") == "active")


def lead_ids(hub) -> list[str]:
    """The contracts lead: the person ``[practice.contracts] lead`` names when they are an active person, else each active person
    holding ``contracts-lead``."""
    try:
        named = lib.config.settings(hub)["lead"]   # noqa: F821
    except ValueError:
        named = ""
    if _active_person(hub, named):
        return [named]
    return [m["id"] for m in hub.active_holders("contracts-lead", persons_only=True)]


def manager_ids(hub) -> list[str]:
    """Each active person holding ``contracts-manager``."""
    return [m["id"] for m in hub.active_holders("contracts-manager", persons_only=True)]


def _name(hub, ref: str) -> str:
    rec = hub.records.read(*ref.split("/", 1)) or {}
    key = hub.key_of(ref) or ""
    title = " ".join(str(rec.get("title") or "").split())
    return " ".join(x for x in (key, f"“{title}”" if title else "") if x) or "A proposal"


def act_tell(engine, run, step, params, actor):
    """``contracts.tell``: tells the contracts lead, by a notice, that a proposal was withdrawn and why, or, with ``managers``, tells the
    lead and each manager the agency's answer. ``reason`` is the person's own words; ``answer`` is what the agency said, in
    words. People only: a notice is never sent to an agent."""
    hub = engine.hub
    ref = str(params.get("ref") or run["record"])
    what = _name(hub, ref)
    reason = " ".join(str(params.get("reason") or "").split())
    answer = " ".join(str(params.get("answer") or "").split())
    if answer:
        text = f"{what}: {answer}"
    else:
        text = f"{what} was withdrawn" + (f": {reason}" if reason else "")
    who = lead_ids(hub)
    if params.get("managers"):
        who += [m for m in manager_ids(hub) if m not in who]
    told = []
    for mid in who:
        if engine.alert(run, step, _cap(text), assignee=mid):   # never ``about``: the record is final, which would close it
            told.append(hub.member(mid)["name"])
    if not who:   # nobody holds the lead's role on duty: the practice's escalation role, as for any late work
        engine.alert(run, step, _cap(text), role="contracts-lead")
    names = told[0] if len(told) == 1 else ", ".join(told[:-1]) + " and " + told[-1] if told else ""
    return {"told": told, "summary": f"Sent a notice to {names}." if told else "No notice sent to a person: nobody on duty holds the contracts lead's role."}
