"""Projects: issues kept in projects, each walking its project's workflow. Business data only, and nothing here
knows any one practice: a project is a code, a lead and the workflow its issues walk, and an issue is raised, worked
and done.

What it holds: ``summarize`` (one line for each record, for search and the lists) and ``demo`` (two projects on
different workflows, issues at each state, releases)."""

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
    past its due date, an epic with stories and a subtask under it. WEB has a release that went out and one still to."""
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

    web = make("Project", {"name": "Website refresh", "code": "WEB", "lead": boss, "workflow": "projects-simple",
                           "starts": earlier(40), "ends": later(60), "status": "active",
                           "description": "Rebuild the public website: a faster checkout and tidier content."})
    ops = make("Project", {"name": "Operations", "code": "OPS", "lead": other, "workflow": "projects-review",
                           "starts": earlier(20), "ends": later(90), "status": "active",
                           "description": "The office's own improvements. Each piece of work is reviewed by someone "
                                          "other than whoever did it."})
    checkout = make("Component", {"project": ref(web), "name": "Checkout", "lead": who(1)})
    content = make("Component", {"project": ref(web), "name": "Content", "lead": who(2)})
    supplies = make("Component", {"project": ref(ops), "name": "Supplies", "lead": who(2)})
    first = make("Release", {"project": ref(web), "name": "1.0", "on": earlier(14)})
    second = make("Release", {"project": ref(web), "name": "2.0", "on": later(30)})
    spring = make("Release", {"project": ref(ops), "name": "Spring", "on": later(45)})

    def issue(kind, project, title, **kw):
        return make(kind, {"title": title, "project": ref(project), "reporter": who(0), **kw})

    # Website refresh (simple): an epic with stories under it, a bug past its due date, work done and work dropped
    epic = issue("Epic", web, "New checkout", priority="high", due=later(30), release=ref(second), assignee=who(0))
    step(epic, "started", assignee=who(0))
    guest = issue("Story", web, "Guest checkout", parent=ref(epic), priority="high", points=5, component=ref(checkout),
                  release=ref(second), due=later(10), estimate="12.00", assignee=who(1),
                  description="A visitor can pay without making an account.")
    step(guest, "started", assignee=who(1))
    issue("Story", web, "Saved carts", parent=ref(epic), points=3, component=ref(checkout), release=ref(second),
          description="A cart is kept for a returning visitor.")  # raised, nobody to do it yet
    tests = issue("Subtask", web, "Write the checkout tests", parent=ref(guest), assignee=who(1), priority="medium")
    step(tests, "started", assignee=who(1))
    bug = issue("Bug", web, "Total is wrong with two coupons", priority="highest", component=ref(checkout),
                due=earlier(3), assignee=who(2), release=ref(second),
                description="Two coupons in one cart take the discount twice.")
    step(bug, "started", assignee=who(2))
    done = issue("ProjectTask", web, "Update the footer links", priority="low", component=ref(content),
                 release=ref(first), assignee=who(3))
    step(done, "started", assignee=who(3))
    step(done, "finished", note="Links checked and fixed.")
    dropped = issue("ProjectTask", web, "Retire the old blog", priority="lowest", component=ref(content),
                    assignee=who(3))
    step(dropped, "dropped", reason="The new site keeps it, so there is nothing to retire.")

    # Operations (with a review): the work is done by one person and reviewed by another
    issue("Epic", ops, "Office move", priority="medium", due=later(60))
    shelving = issue("ProjectTask", ops, "Order new shelving", component=ref(supplies), release=ref(spring),
                     assignee=who(2), estimate="6.50")
    step(shelving, "started", assignee=who(2))
    sensor = issue("Bug", ops, "Door sensor stopped logging", priority="high", assignee=who(1))
    step(sensor, "started", assignee=who(1))
    switch = issue("Story", ops, "Switch to the new supplier", priority="medium", component=ref(supplies),
                   assignee=who(0))
    step(switch, "started", assignee=who(0))
    if else_than(0, who(1)) and else_than(0, who(0)):  # a review needs a second person
        step(sensor, "sent-for-review", review_by=else_than(0, who(1)), note="Replaced the battery; it logged again.")
        reviewer = else_than(1, who(0))
        step(switch, "sent-for-review", review_by=reviewer, note="New account opened and the standing order moved.")
        step(switch, "approved", comment="Checked the first delivery against the order.")
    issue("ProjectTask", ops, "Draft the move checklist", priority="medium", due=later(20), assignee=who(2))

    # a release goes out only once what names it is done, signed by a project lead
    hub.move_record(hub.member(boss), first, "released",
                    signature="I release this version: nothing open is left in it")
