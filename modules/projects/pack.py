"""Projects: issues kept in projects, each walking its project's workflow. Business data only, and nothing here
knows any one practice: a project is a code, a lead and the workflow its issues walk, and an issue is raised, worked
and done.

What it holds: ``summarize`` (one line for each record, for search and the lists) and ``demo`` (two projects on
different workflows, issues at each state, releases)."""

import re

from nova import schema
from nova.expr import shift_date


def summarize(rec: dict) -> str:
    t = rec.get("resourceType")
    if t == "Project":
        return f"{rec.get('code', '')}: {rec.get('name', '')} ({rec.get('status', '')})"
    if t in ("Epic", "Story", "Bug", "ProjectTask", "Subtask"):
        who = f", {rec['assignee']}" if rec.get("assignee") else ""
        return f"{t if t != 'ProjectTask' else 'Task'}: {rec.get('title', '')} ({rec.get('status', '')}{who})"
    if t == "Component":
        return f"Component: {rec.get('name', '')}"
    if t == "Release":
        when = f", {rec['on']}" if rec.get("on") else ""
        return f"Release {rec.get('name', '')} ({rec.get('status', '')}{when})"
    if t == "WorkLog":
        return f"{rec.get('hours', '')} h on {rec.get('on', '')}"
    return ""


# ------------------------------------------------------------------------------------------- what the agents are shown
OPEN = ("todo", "in-progress", "in-review")


def _issue(hub, run):
    """The run's issue (or the project it is about), as stored, with its reference; (None, None) when it is gone."""
    ref = run.get("record") or ""
    if "/" not in ref:
        return None, None
    return ref, hub.records.read(*ref.split("/", 1))


def _project_of(hub, rec) -> dict | None:
    ref = schema.ref_of((rec or {}).get("project"))
    return hub.records.read(*ref.split("/", 1)) if ref and "/" in ref else None


def provide_components(engine, run, step, member):
    """The components of the issue's project, by name, for the agent that triages it."""
    hub = engine.hub
    _, rec = _issue(hub, run)
    proj = schema.ref_of((rec or {}).get("project"))
    if not proj:
        return []
    return [{"value": f"Component/{c['id']}", "label": c.get("name") or c["id"]}
            for c in hub.records.search("Component", limit=None) if schema.ref_of(c.get("project")) == proj]


def provide_open_issues(engine, run, step, member):
    """The open issues of the issue's project, other than itself, each by its key and title, so a likely duplicate is
    named by one of them."""
    hub = engine.hub
    me, rec = _issue(hub, run)
    proj = schema.ref_of((rec or {}).get("project"))
    if not proj:
        return []
    out = []
    for t in hub.concrete(["Issue"]):
        for r in hub.records.search(t, limit=None):
            if f"{t}/{r['id']}" != me and r.get("status") in OPEN and schema.ref_of(r.get("project")) == proj:
                out.append({"value": f"{t}/{r['id']}", "label": f"{(r.get('meta') or {}).get('key', '')} {r.get('title', '')}".strip()})
    return out[:200]


def provide_release_issues(engine, run, step, member):
    """The issues that name the run's release: each its key, kind, title and status, for the notes drafted from them."""
    hub = engine.hub
    ref, _ = _issue(hub, run)
    out = []
    for t in hub.concrete(["Issue"]):
        for r in hub.records.search(t, limit=None):
            if schema.ref_of(r.get("release")) == ref:
                out.append({"value": f"{t}/{r['id']}", "key": (r.get("meta") or {}).get("key", ""), "kind": t,
                            "title": r.get("title", ""), "status": r.get("status", ""),
                            "label": f"{(r.get('meta') or {}).get('key', '')} {r.get('title', '')} ({r.get('status', '')})"})
    return out[:200]


def provide_sprints(engine, run, step, member):
    """The planned sprints of the run's sprint's project, other than itself: where its unfinished issues may go."""
    hub = engine.hub
    me, rec = _issue(hub, run)
    proj = schema.ref_of((rec or {}).get("project"))
    return [{"value": f"Sprint/{r['id']}", "label": r.get("name") or r["id"]}
            for r in hub.records.search("Sprint", limit=None)
            if proj and schema.ref_of(r.get("project")) == proj and r.get("status") == "planned"
            and f"Sprint/{r['id']}" != me]


def provide_sprint_issues(engine, run, step, member):
    """The issues that name the run's sprint, each by its key, kind, title and status, for its summary."""
    hub = engine.hub
    ref, sprint = _issue(hub, run)
    carried = {schema.ref_of(v) for v in (sprint or {}).get("carried") or []}
    out = []
    for t in hub.concrete(["Issue"]):
        for r in hub.records.search(t, limit=None):
            here = f"{t}/{r['id']}"
            if schema.ref_of(r.get("sprint")) == ref or here in carried:
                key = (r.get("meta") or {}).get("key", "")
                status = "carried" if here in carried else r.get("status", "")  # carried over: not done in this sprint
                out.append({"value": here, "key": key, "kind": t, "title": r.get("title", ""), "status": status,
                            "label": f"{key} {r.get('title', '')} ({status})"})
    return out[:300]


PROVIDERS = {"projects-components": provide_components, "projects-open-issues": provide_open_issues,
             "projects-release-issues": provide_release_issues, "projects-sprints": provide_sprints,
             "projects-sprint-issues": provide_sprint_issues}


# --------------------------------------------------------------------------------------------------------- actions
def _agent_can(hub, skill: str) -> bool:
    """Whether an active agent that holds project-assistant, with an active sponsor, has ``skill``."""
    for m in hub.active_holders("project-assistant"):
        sponsor = hub.db.members.get(m["sponsor"]) if m.get("sponsor") else None
        if m["kind"] == "agent" and sponsor and sponsor.get("status") == "active" \
                and skill in (m.get("profile") or {}).get("skills", []):
            return True
    return False


def triage_wanted(engine, run, step, params, actor):
    """Whether the new issue is to be triaged: its project turned triage on (Project.triage), and an agent could read it."""
    hub = engine.hub
    _, rec = _issue(hub, run)
    proj = _project_of(hub, rec)
    return {"wanted": bool(proj and proj.get("triage") is True and _agent_can(hub, "projects-triage"))}


def assistant_can(engine, run, step, params, actor):
    """Whether an agent could do the work of a skill (``skill``): a sprint's summary is asked for only then."""
    return {"can": _agent_can(engine.hub, str(params.get("skill") or ""))}


def close_sprint(engine, run, step, params, actor):
    """The sprint's unfinished issues go to the sprint chosen (``carry_to``: a planned sprint of the project), or back to
    the backlog; the issues done or won't do stay with the sprint, which is what its summary and its velocity count."""
    hub = engine.hub
    ref = run["record"]
    to = str(params.get("carry_to") or "").strip() or None
    if to and "/" not in to:
        raise ValueError(f"where the issues go is a sprint, not {to!r}")
    moved = []
    for t in hub.concrete(["Issue"]):
        for r in hub.records.search(t, limit=None):
            if schema.ref_of(r.get("sprint")) == ref and r.get("status") in OPEN:
                hub.update_record(actor, f"{t}/{r['id']}", {"sprint": {"reference": to} if to else None},
                                  run_id=run["id"])
                moved.append(f"{t}/{r['id']}")
    if moved:
        hub.update_record(actor, ref, {"carried": [{"reference": m} for m in moved]}, run_id=run["id"])
    return {"moved": moved, "count": len(moved), "to": to or "backlog"}


def check_one_active_sprint(record: dict, hub, record_type) -> list[str]:
    """projects.one-active-sprint, a check on the move that starts a sprint: no other sprint of its project is active."""
    proj = schema.ref_of(record.get("project"))
    me = record.get("id")
    for r in hub.records.search("Sprint", limit=None):
        if r.get("status") == "active" and r["id"] != me and schema.ref_of(r.get("project")) == proj:
            return [f"the project's sprint {r.get('name') or r['id']} is still active: complete it before starting "
                    f"another"]
    return []


def _story_line(line) -> dict | None:
    """One drafted story, ``Title | points | what it is`` (a bullet or a number before it is dropped), as a table row."""
    text = re.sub(r"^\s*(?:[-*\u2022]|\d+[.)])\s*", "", str(line or "")).strip()
    if not text:
        return None
    bits = [b.strip() for b in text.split("|")]
    row = {"title": bits[0][:200]}
    if len(bits) > 1 and re.fullmatch(r"\d+(\.\d+)?", bits[1]):
        row["points"] = float(bits[1]) if "." in bits[1] else int(bits[1])
        bits = [bits[0], *bits[2:]]
    elif len(bits) > 1 and not bits[1]:
        bits = [bits[0], *bits[2:]]
    if len(bits) > 1 and bits[1]:
        row["description"] = " | ".join(bits[1:])[:2000]
    return row if row["title"] else None


def draft_breakdown(engine, run, step, params, actor):
    """The agent's lines, as the epic's Draft stories: the rows the project lead then keeps, changes or drops."""
    hub = engine.hub
    lines = params.get("stories")
    if isinstance(lines, str):
        lines = lines.splitlines()
    rows = [r for r in (_story_line(x) for x in lines or []) if r][:12]
    if not rows:
        raise ValueError("there is no story in what the agent drafted")
    ref = run["record"]
    hub.update_record(actor, ref, {"breakdown": rows}, run_id=run["id"])
    return {"rows": len(rows), "reference": ref}


ACTIONS = {"projects.triage-wanted": triage_wanted, "projects.draft-breakdown": draft_breakdown,
           "projects.assistant-can": assistant_can, "projects.close-sprint": close_sprint}
CHECKS = {"projects.one-active-sprint": check_one_active_sprint}


# ------------------------------------------------------------------------------------------------------ stand-ins
def _ctx_issue(ctx):
    c = ctx.get("context") or {}
    return next((r for r in c.get("record:project-work") or [] if r.get("title")), None)


def standin_triage(ctx):
    """The stand-in model's triage: words in the issue, matched to the project's components and open issues."""
    rec = _ctx_issue(ctx)
    if not rec:
        return {"answer": {}, "escalate": True, "reason": "there is no issue to read"}
    c = ctx.get("context") or {}
    words = f"{rec.get('title') or ''} {rec.get('description') or ''}".lower()
    kind = "bug" if any(w in words for w in ("broken", "wrong", "error", "crash", "fails", "stopped", "bug")) else \
        "epic" if any(w in words for w in ("redesign", "rebuild", "overhaul", "programme")) else "task"
    priority = "high" if any(w in words for w in ("urgent", "asap", "outage", "cannot", "stopped")) else (
        "low" if "typo" in words else "medium")
    answer = {"kind": kind, "priority": priority, "why": f"Read as {'a' if kind != 'epic' else 'an'} {kind} from its "
                                                         f"words; {priority} because of how it is put."}
    for comp in c.get("provider:projects-components") or []:
        if str(comp["label"]).lower() in words:
            answer["component"] = comp["value"]
            break
    dups = [o["value"] for o in c.get("provider:projects-open-issues") or []
            if (rec.get("title") or "").strip().lower() and (rec["title"].strip().lower() in o["label"].lower())]
    if dups:
        answer["duplicates"] = dups[:3]
    return {"answer": answer, "reason": "read from the words of the issue"}


def standin_breakdown(ctx):
    """The stand-in model's breakdown: a story for each sentence or line of the epic's description, else three steps."""
    rec = _ctx_issue(ctx)
    if not rec:
        return {"answer": {}, "escalate": True, "reason": "there is no epic to break down"}
    text = str(rec.get("description") or "")
    parts = [p.strip(" -*") for p in re.split(r"[.\n]+", text) if len(p.strip(" -*")) > 8][:6]
    title = rec.get("title") or "the epic"
    if not parts:
        parts = [f"Plan {title}", f"Build {title}", f"Check {title}"]
    return {"answer": {"stories": [f"{p[:60]} | {3 if i else 5} | {p}." for i, p in enumerate(parts)]},
            "reason": "a story for each part of the epic's description"}


def standin_release_notes(ctx):
    """The stand-in model's notes: what is done, by its key, and what is still open apart."""
    c = ctx.get("context") or {}
    issues = c.get("provider:projects-release-issues") or []
    if not issues:
        return {"answer": {}, "escalate": True, "reason": "no issue names this release"}
    done = [i for i in issues if i.get("status") == "done"]
    left = [i for i in issues if i.get("status") not in ("done", "wont-do")]
    fixed = [i for i in done if i.get("kind") == "Bug"]
    new = [i for i in done if i.get("kind") != "Bug"]
    lines = []
    for head, group in (("New", new), ("Fixed", fixed), ("Still open", left)):
        if group:
            lines += [f"### {head}", *[f"- {i['key']} {i['title']}" for i in group], ""]
    return {"answer": {"notes": "\n".join(lines).strip()}, "reason": "from the issues that name the release"}


def standin_work(ctx):
    """The stand-in model's work: it says it did the issue and finishes it. (Nothing is really done: a demo agent.)"""
    rec = _ctx_issue(ctx)
    if not rec:
        return {"answer": {}, "escalate": True, "reason": "there is no issue to work"}
    if any(w in f"{rec.get('title')} {rec.get('description') or ''}".lower() for w in ("decide", "call ", "visit")):
        return {"answer": {}, "escalate": True, "reason": "it needs a person's decision or a conversation"}
    return {"answer": {"outcome": "finished", "note": f"Worked on “{rec.get('title')}” and finished it."},
            "reason": "did what the issue asks"}


def standin_sprint_summary(ctx):
    c = ctx.get("context") or {}
    issues = c.get("provider:projects-sprint-issues") or []
    done = [i for i in issues if i.get("status") == "done"]
    left = [i for i in issues if i.get("status") not in ("done", "wont-do")]
    text = f"{len(done)} of {len(issues)} issues were done."
    if left:
        text += " Carried over: " + ", ".join(i["key"] for i in left) + "."
    return {"answer": {"summary": text}, "reason": "counted from the sprint's issues"}


STANDINS = {"projects-triage": standin_triage, "projects-breakdown": standin_breakdown,
            "projects-release-notes": standin_release_notes, "projects-work": standin_work,
            "projects-sprint-summary": standin_sprint_summary}


# ---------------------------------------------------------------------------------------------------- the demo
def _open_item(hub, ref: str) -> dict | None:
    """The work open on the issue now: its own workflow's, the one item its run walks."""
    for run in hub.db.runs.find({"record": ref, "status": "running"}):
        for row in hub.db.items.find({"run_id": run["id"], "status": {"$in": ["open", "claimed"]}}):
            if row.get("kind") != "notice":
                return row
    return None


def demo(hub) -> None:
    """Demo only: every person is a project member and the policy owners lead projects. Two projects, Website refresh
    (WEB) on the simple workflow and Operations (OPS) on the one with a review, with their components, and issues at
    every state: raised with nobody to do them yet, assigned, in progress, in review, done, closed as won't do, one
    past its due date, an epic with stories and a subtask under it. WEB has a release that went out and one still to.
    It is back-dated (``hub.as_of``): the work began three weeks ago, and its sprints have the history, and the points, of a
    team that had worked them: one completed, one part-way through."""
    from nova.hub import member_ref

    people = [m for m in hub.members("person") if m.get("status") == "active"]
    owners = [m for m in people if hub.is_policy_owner(m)]
    if not owners:
        return
    me = {"id": "module:projects", "kind": "automation", "name": "Projects demo", "status": "active"}
    hub.authz.write([("role:project-member", "assignee", member_ref(m["id"])) for m in people]
                    + [("role:project-lead", "assignee", member_ref(m["id"])) for m in owners])
    ids = [m["id"] for m in people]

    def who(n):  # the n-th person, round again when there are fewer
        return ids[n % len(ids)]

    def else_than(n, *kept):  # the n-th person, or the next, who is not one of ``kept`` (a review is by someone else)
        return next((p for p in (ids[(n + k) % len(ids)] for k in range(len(ids))) if p not in kept), None)

    boss, other = owners[0]["id"], owners[-1]["id"]
    for mid, row in (("projects-assistant", {"name": "Project assistant", "roles": ["project-assistant"],
                                             "profile": {"max_risk": "low", "skills": [
                                                 "projects-triage", "projects-breakdown", "projects-release-notes",
                                                 "projects-sprint-summary"]}}),
                     ("projects-agent", {"name": "Project agent", "roles": ["project-member"],
                                         "profile": {"max_risk": "low", "skills": ["projects-work"]}})):
        try:
            hub.member(mid)
        except Exception:  # noqa: BLE001 - not there yet: a sponsor, the narrowest roles and no model of its own (the hub's default)
            hub._create_member(me, {"id": mid, "kind": "agent", "sponsor": boss, **row})
    today = hub.engine.now().date().isoformat()

    def make(rtype, values, by=me):
        rt, rec = hub.record_type(rtype), {}
        for name, v in values.items():
            if v is not None:
                f = rt.field(name)
                rec = schema.set_in(rec, schema.locate(rec, f["path"], f["with"]).split("."), v, f["with"])
        return f"{rtype}/{hub.create_record(by, rtype, rec)['id']}"

    def ref(r):
        return {"reference": r}

    def later(n):
        return shift_date(today, "+", n, "d")

    def earlier(n):
        return shift_date(today, "-", n, "d")

    def step(r, outcome, assignee=None, review_by=None, **answer):
        """The issue's open work done as its assignee (anyone who holds the role when it has none), as on its page:
        ``assignee`` is who does the work it starts, ``review_by`` who reviews what it sends for review."""
        item = _open_item(hub, r)
        if item is None:
            return
        actor = hub.member(item["assignee"] or who(0))
        pick = {"projects-review/review": review_by} if review_by else None
        hub.engine.complete(actor, item["id"], {"outcome": outcome, **({"assignee": assignee} if assignee else {}),
                                                **answer}, assign=pick, assign_required=bool(pick))

    def at(days_ago, when="10:00"):
        """The clock set back to that day, so what is written has the history a team that had worked a while would."""
        return hub.as_of(days_ago, when)

    # the work began three weeks ago: the projects, their sprints and the first backlog are entered then, and the
    # issues move on over the days after, so the sprint's burndown and the cumulative flow have a past to draw
    with at(22, "09:00"):
        web = make("Project", {"name": "Website refresh", "code": "WEB", "lead": boss, "workflow": "projects-simple",
                               "starts": earlier(40), "ends": later(60), "status": "active",
                               "description": "Rebuild the public website: a faster checkout and tidier content."})
        ops = make("Project", {"name": "Operations", "code": "OPS", "lead": other, "workflow": "projects-review",
                               "starts": earlier(20), "ends": later(90), "status": "active",
                               "description": "The office's own improvements. Each piece of work is reviewed by "
                                              "someone other than whoever did it."})
        checkout = make("Component", {"project": ref(web), "name": "Checkout", "lead": who(1)})
        content = make("Component", {"project": ref(web), "name": "Content", "lead": who(2)})
        supplies = make("Component", {"project": ref(ops), "name": "Supplies", "lead": who(2)})
        first = make("Release", {"project": ref(web), "name": "1.0", "on": earlier(14)})
        second = make("Release", {"project": ref(web), "name": "2.0", "on": later(30)})
        spring = make("Release", {"project": ref(ops), "name": "Spring", "on": later(45)})

        def issue(kind, project, title, **kw):
            return make(kind, {"title": title, "project": ref(project), "reporter": who(0), **kw})

        # Website refresh (simple): an epic with stories under it, a bug past its due date, work done and work dropped
        epic = issue("Epic", web, "New checkout", priority="high", starts=earlier(30), due=later(30),
                     release=ref(second), assignee=who(0))
        guest = issue("Story", web, "Guest checkout", parent=ref(epic), priority="high", points=5,
                      component=ref(checkout), release=ref(second), due=later(10), estimate="12.00", assignee=who(1),
                      description="A visitor can pay without making an account.")
        saved_carts = issue("Story", web, "Saved carts", parent=ref(epic), points=3, component=ref(checkout),
                            release=ref(second), description="A cart is kept for a returning visitor.")  # nobody yet
        tests = issue("Subtask", web, "Write the checkout tests", parent=ref(guest), assignee=who(1),
                      priority="medium")
        bug = issue("Bug", web, "Total is wrong with two coupons", priority="highest", component=ref(checkout),
                    due=earlier(3), assignee=who(2), release=ref(second),
                    description="Two coupons in one cart take the discount twice.")
        done = issue("ProjectTask", web, "Update the footer links", priority="low", points=2, component=ref(content),
                     release=ref(first), assignee=who(3))
        dropped = issue("ProjectTask", web, "Retire the old blog", priority="lowest", points=1, component=ref(content),
                        assignee=who(3))
        agent_task = issue("ProjectTask", web, "Update the copyright year in the footer", priority="low",
                           component=ref(content), assignee="projects-agent")
        contact = issue("ProjectTask", web, "Fix the contact form", priority="medium", points=3,
                        component=ref(content), assignee=who(1))
        copy = issue("ProjectTask", web, "Tidy the home page copy", priority="low", points=2, component=ref(content),
                     assignee=who(2))
        hero = issue("ProjectTask", web, "Compress the hero image", priority="low", points=2, component=ref(content),
                     assignee=who(3))
        badge = issue("Bug", web, "Cart badge shows the wrong count", priority="medium", points=2,
                      component=ref(checkout), assignee=who(1))
        shipping = issue("ProjectTask", web, "Update the shipping page", priority="low", points=3,
                         component=ref(content), assignee=who(2))

    # sprints: WEB's first is completed (what it did not finish went to the second, which is active) and a third is
    # planned; OPS has one active. The issues are in order: the backlog is what is in no sprint
    def sprint_step(r, outcome, **answer):
        item = _open_item(hub, r)
        hub.engine.complete(hub.member(boss), item["id"], {"outcome": outcome, **answer})

    def in_sprint(sprint_ref, *issues):
        for i in issues:
            hub.update_record(hub.member(boss), i, {"sprint": ref(sprint_ref)})

    with at(22, "09:30"):
        sprint1 = make("Sprint", {"project": ref(web), "name": "Sprint 1",
                                  "goal": "Tidy the content and fix the footer.",
                                  "starts": earlier(21), "ends": earlier(8)})
        sprint2 = make("Sprint", {"project": ref(web), "name": "Sprint 2", "goal": "Guest checkout, with its tests.",
                                  "starts": earlier(7), "ends": later(6)})
        make("Sprint", {"project": ref(web), "name": "Sprint 3", "goal": "Saved carts and the coupon fix.",
                        "starts": later(7), "ends": later(20)})
    with at(22, "16:00"):
        in_sprint(sprint1, done, dropped, saved_carts, contact, copy, hero)
    with at(21, "09:00"):
        sprint_step(sprint1, "started")
    with at(20):
        step(epic, "started", assignee=who(0))
    with at(19):
        step(done, "started", assignee=who(3))
    with at(18):
        step(contact, "started", assignee=who(1))
    with at(17):
        step(dropped, "dropped", reason="The new site keeps it, so there is nothing to retire.")
    with at(16, "15:00"):
        step(done, "finished", note="Links checked and fixed.")
    with at(14):
        step(copy, "started", assignee=who(2))
    with at(14, "16:00"):  # a release goes out only once what names it is done, signed by a project lead
        hub.move_record(hub.member(boss), first, "released",
                        signature="I release this version: nothing open is left in it")
    with at(13, "15:00"):
        step(contact, "finished", note="The form sends again.")
    with at(12):
        step(hero, "started", assignee=who(3))
    with at(11, "15:00"):
        step(copy, "finished", note="Shorter, and in the same voice.")
    with at(9, "15:00"):
        step(hero, "finished", note="Down to a fifth of its size.")
    with at(8, "17:00"):
        sprint_step(sprint1, "completed", carry_to=sprint2)  # the saved carts were not finished: they go on to Sprint 2
    with at(8, "17:30"):
        in_sprint(sprint2, guest, tests, bug, agent_task, badge, shipping)
    with at(7, "09:00"):
        sprint_step(sprint2, "started")
    with at(6):
        step(guest, "started", assignee=who(1))
        step(badge, "started", assignee=who(1))

    # Operations (with a review): the work is done by one person and reviewed by another
    with at(6, "11:00"):
        ops_epic = issue("Epic", ops, "Office move", priority="medium", starts=earlier(5), due=later(60),
                         description="Move the office to the new floor. Order and fit the shelving. Update the signs "
                                     "and the address on the website.")
        shelving = issue("ProjectTask", ops, "Order new shelving", component=ref(supplies), release=ref(spring),
                         assignee=who(2), estimate="6.50", points=3)
        sensor = issue("Bug", ops, "Door sensor stopped logging", priority="high", assignee=who(1), points=2)
        switch = issue("Story", ops, "Switch to the new supplier", priority="medium", component=ref(supplies),
                       assignee=who(0), points=5)
        issue("ProjectTask", ops, "Draft the move checklist", priority="medium", due=later(20), assignee=who(2))
        ops_sprint = make("Sprint", {"project": ref(ops), "name": "Sprint 1",
                                     "goal": "Order the shelving and fix the sensor.",
                                     "starts": earlier(5), "ends": later(9)})
    with at(6, "16:00"):
        in_sprint(ops_sprint, shelving, sensor, switch)
    with at(5, "09:00"):
        sprint_step(ops_sprint, "started")
    with at(5):
        step(tests, "started", assignee=who(1))
        step(bug, "started", assignee=who(2))
    with at(4):
        step(shipping, "started", assignee=who(2))
        step(shelving, "started", assignee=who(2))
        step(sensor, "started", assignee=who(1))
        step(switch, "started", assignee=who(0))
    with at(4, "15:00"):
        step(badge, "finished", note="The badge counts what is in the cart.")
    with at(3):
        step(agent_task, "started", assignee="projects-agent")
    with at(3, "14:00"):
        if else_than(0, who(1)) and else_than(0, who(0)):  # a review needs a second person
            step(sensor, "finished", review_by=else_than(0, who(1)), note="Replaced the battery; it logged again.")
            step(switch, "finished", review_by=else_than(1, who(0)),
                 note="New account opened and the standing order moved.")
    with at(3, "16:00"):
        make("WorkLog", {"issue": ref(guest), "hours": "3.50", "on": earlier(3), "who": who(1),
                         "note": "Sketched the flow"})
    with at(2, "11:00"):
        if else_than(0, who(1)) and else_than(0, who(0)):
            step(switch, "approved", comment="Checked the first delivery against the order.")
    with at(2, "15:00"):
        step(shipping, "finished", note="The new rates are on the page.")
    with at(2, "16:00"):
        make("WorkLog", {"issue": ref(guest), "hours": "2.25", "on": earlier(2), "who": who(1),
                         "note": "Built the form"})
    with at(1, "16:00"):
        make("WorkLog", {"issue": ref(tests), "hours": "1.00", "on": earlier(1), "who": who(1),
                         "note": "First tests"})
        make("WorkLog", {"issue": ref(bug), "hours": "0.75", "on": earlier(1), "who": who(2),
                         "note": "Found the cause"})

    # the project now asks for triage of what is raised
    hub.update_record(hub.member(boss), web, {"triage": True})
    issue("Bug", web, "Product photos load slowly on the checkout page", priority=None,
          description="The photos on the checkout page take several seconds to appear.")

    # a lead asks for an epic to be broken down and a release's notes to be drafted: the agent drafts, the lead decides
    hub.engine.start(hub.member(boss), "projects-breakdown", record=ops_epic)
    hub.engine.start(hub.member(boss), "projects-release-notes", record=second)
