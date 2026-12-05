"""A project-based organisation. The pack itself is lean (who the work is for, its directors and its people); the work is
the project-management module's. What is here is the demo: the records of a services company, a client engagement, an internal
platform and a community release, made as projects with their issues and a sprint, and (for the modules a practice runs)
a small handbook, a statement of work and a few client contacts. A practice that runs the project-management (with its epic planning and research) and
github modules also gets the whole path from an idea to finished work, with no model and no network: a researcher's kept
answer and a plan made with it as draft wiki pages, an epic planned from the plan, an epic whose stories are followed by
pull requests in every state (the connection to GitHub is the module's stand-in), and an epic one story from closing.
Nothing here knows any one organisation: the demo reaches its people by their roles, and makes only what the modules
the practice runs can hold."""

from nova import schema
from nova.expr import shift_date
from nova.hub import member_ref

# the modules' own demos are written for any practice (a clinic's handbook, a lab result's procedure, a tax enquiry);
# this organisation's demo makes its own, for the modules it runs
DEMO_REPLACES = ["project-management", "wiki", "dms", "crm", "github"]


def summarize(rec: dict) -> str | None:
    if rec.get("resourceType") == "Client":
        return f"{rec.get('name', '')} ({rec.get('kind', '')})"
    return None  # the core names the rest from their types


# ---------------------------------------------------------------------------------------------------- the demo
def _runs(hub, module: str) -> bool:
    return module in (hub.db.get_setting("modules") or [])


def _holders(hub, role: str) -> list[dict]:
    return [m for m in hub.members("person") if m.get("status") == "active" and role in (m.get("roles") or [])]


def _grant(hub, role: str, people: list[dict]) -> None:
    """The role to those who should hold it in a demo, when nobody does (an overlay that gave it to its people keeps
    its own choice)."""
    if not _holders(hub, role):
        hub.authz.write([(f"role:{role}", "assignee", member_ref(m["id"])) for m in people])


def _agent(hub, role: str, mid: str, name: str, skills: list[str], sponsor: str) -> str:
    """The agent that holds the role, else one made here (no model of its own: Nova's default, a local one)."""
    for m in hub.members("agent"):
        if m.get("status") == "active" and role in (m.get("roles") or []):
            return m["id"]
    me = {"id": "pack:project-management", "kind": "automation", "name": "Demo", "status": "active"}
    hub._create_member(me, {"id": mid, "kind": "agent", "name": name, "sponsor": sponsor, "roles": [role],
                            "profile": {"max_risk": "low", "skills": skills}})
    return mid


def demo(hub) -> None:
    people = [m for m in hub.members("person") if m.get("status") == "active"]
    owners = [m for m in people if hub.is_policy_owner(m)]
    if not owners:
        return
    me = {"id": "pack:project-management", "kind": "automation", "name": "Demo", "status": "active"}

    def make(rtype, values, by=me):
        rt, rec = hub.record_type(rtype), {}
        for name, v in values.items():
            if v is not None:
                f = rt.field(name)
                rec = schema.set_in(rec, schema.locate(rec, f["path"], f["with"]).split("."), v, f["with"])
        return f"{rtype}/{hub.create_record(by, rtype, rec)['id']}"

    # the clients: who the work is for
    keeper = (_holders(hub, "account-manager") or owners)[0]["id"]
    client = {}
    for key, name, kind, contact, email in (
            ("lake", "Lakeshore Credit Union", "client", "Marie Dubois", "marie.dubois@lakeshore.example"),
            ("platform", "Our own engineering teams", "internal", "The platform group", None),
            ("community", "Sandpiper open-source community", "community", "The maintainers' list",
             "maintainers@sandpiper.example")):
        client[key] = make("Client", {"name": name, "kind": kind, "contact_name": contact, "email": email,
                                      "responsible": keeper, "active": True})
    made = {}
    if _runs(hub, "project-management"):
        made = _projects(hub, make, people, owners, client)
    if _runs(hub, "wiki"):
        _wiki(hub, people, owners)
        _wiki_helper(hub, owners)
        _path(hub, owners, made)
    if _runs(hub, "dms"):
        _documents(hub, owners)
    if _runs(hub, "crm"):
        _contacts(hub, make, owners, keeper)


# ------------------------------------------------------------------------------------------------------ projects
def _open_item(hub, ref: str) -> dict | None:
    """The work open on the issue now: its own workflow's, the one item its run walks."""
    for run in hub.db.runs.find({"record": ref, "status": "running"}):
        for row in hub.db.items.find({"run_id": run["id"], "status": {"$in": ["open", "claimed"]}}):
            if row.get("kind") != "notice":
                return row
    return None


def _projects(hub, make, people, owners, client) -> None:
    ids = [m["id"] for m in people]
    _grant(hub, "project-management-member", people)
    _grant(hub, "project-management-lead", owners)
    leads = [m["id"] for m in _holders(hub, "project-management-lead")] or [owners[0]["id"]]
    # those who work issues, people who do not lead first: the leads keep to their projects
    workers = sorted((m["id"] for m in _holders(hub, "project-management-member")), key=lambda i: i in leads) or ids

    def who(n):  # the n-th person who works issues, round again when there are fewer
        return workers[n % len(workers)]

    def else_than(n, *kept):  # the n-th person who works issues, or the next, who is not one of ``kept``
        return next((p for p in (workers[(n + k) % len(workers)] for k in range(len(workers))) if p not in kept), None)

    boss, other = leads[0], leads[-1]
    mid = leads[1] if len(leads) > 2 else boss  # a third who leads (the community release)
    mate = else_than(1, other)  # reviews the private project's lead's work, and is reviewed by them
    p0, p1 = other, mate or other
    assistant = _agent(hub, "project-management-assistant", "project-management-assistant", "Project assistant",
                       ["project-management-triage", "project-management-breakdown", "project-management-release-notes", "project-management-sprint-summary"],
                       boss)
    agent = _agent(hub, "project-management-member", "projects-agent", "Project agent", ["project-management-work"], boss)
    # the practice's researcher (an agent that answers and plans in a chat and reads the projects it and the person may
    # both reach), when it has one: on the private engagement as the assistant is, or it could read nothing of it
    researcher = [m["id"] for m in hub.members("agent")
                  if m["id"] == "projects-researcher" and m.get("status") == "active"]
    today = hub.engine.now().date().isoformat()

    def ref(r):
        return {"reference": r}

    def later(n):
        return shift_date(today, "+", n, "d")

    def earlier(n):
        return shift_date(today, "-", n, "d")

    def step(r, outcome, assignee=None, review_by=None, by=None, **answer):
        """The issue's open work done as its assignee (anyone who holds the role when it has none), as on its page;
        ``by``: who does it when that is not its assignee (the assistant that drafts an epic's stories, the lead who
        reviews them). An outcome of none is a state with one way out."""
        item = _open_item(hub, r)
        if item is None:
            return
        actor = hub.member(by or item["assignee"] or who(0))
        pick = {"project-management-review/review": review_by} if review_by else None
        hub.engine.complete(actor, item["id"], {**({"outcome": outcome} if outcome else {}),
                                                **({"assignee": assignee} if assignee else {}),
                                                **answer}, assign=pick, assign_required=bool(pick))

    def start_epic(epic_ref, lead, assignee):
        """An epic whose stories are made already (by hand, as below) is begun: the assistant drafts, the lead who has
        no use for the draft takes its rows out (the stories under the epic are the work) and makes the stories, which
        starts the epic."""
        step(epic_ref, None, by=assistant, stories=["Read through what is there | 1 | Look at what the epic already has."])
        hub.update_record(hub.member(lead), epic_ref, {"breakdown": []})
        step(epic_ref, "approved", by=lead, assignee=assignee)

    def sprint_step(r, outcome, by=boss, **answer):
        item = _open_item(hub, r)
        hub.engine.complete(hub.member(by), item["id"], {"outcome": outcome, **answer})

    def in_sprint(sprint_ref, *issues, by=boss):
        for i in issues:
            hub.update_record(hub.member(by), i, {"sprint": ref(sprint_ref)})

    def at(days_ago, when="10:00"):
        return hub.as_of(days_ago, when)

    with at(22, "09:00"):
        lake = make("Project", {
            "name": "Lakeshore reporting migration", "code": "LAKE", "lead": p0, "workflow": "project-management-review",
            "starts": earlier(20), "ends": later(80), "status": "active", "private": True,
            "members": list(dict.fromkeys([p0, p1, who(2), assistant, *researcher])),
            "description": "Move Lakeshore Credit Union's nightly reports onto an open-source data stack, and teach "
                           "their analysts to run it. Private to the people on the engagement. Each piece of work is "
                           "reviewed by someone other than whoever did it."})
        plat = make("Project", {
            "name": "Internal platform", "code": "PLAT", "lead": boss, "workflow": "project-management-simple",
            "starts": earlier(40), "ends": later(60), "status": "active", "private": False,
            "members": list(dict.fromkeys([boss, who(0), who(1), who(2), who(3)])),
            "description": "The environments and tooling the teams build on: self-service environments, monitoring "
                           "and the build pipeline. Open to everyone who works here."})
        comm = make("Project", {
            "name": "Community release", "code": "COMM", "lead": mid, "workflow": "project-management-simple",
            "starts": earlier(35), "ends": later(30), "status": "active", "private": False,
            "members": list(dict.fromkeys([mid, who(1), who(2), who(3), agent])),
            "description": "The next release of Sandpiper, an open-source library the community maintains: its fixes, "
                           "its plugin documentation and its notes."})
        pipelines = make("Component", {"owned_by": ref(lake), "name": "Pipelines", "lead": p1})
        training = make("Component", {"owned_by": ref(lake), "name": "Training", "lead": who(2)})
        envs = make("Component", {"owned_by": ref(plat), "name": "Environments", "lead": who(1)})
        watch = make("Component", {"owned_by": ref(plat), "name": "Monitoring", "lead": who(2)})
        core = make("Component", {"owned_by": ref(comm), "name": "Core library", "lead": who(1)})
        docs = make("Component", {"owned_by": ref(comm), "name": "Documentation", "lead": who(2)})
        phase1 = make("Release", {"owned_by": ref(lake), "name": "Phase 1", "on": later(40)})
        monthly = make("Release", {"owned_by": ref(plat), "name": "2026.12", "on": later(14)})
        old = make("Release", {"owned_by": ref(comm), "name": "3.1", "on": earlier(14)})
        new = make("Release", {"owned_by": ref(comm), "name": "3.2", "on": later(21)})

        lake_side = [lake]   # the project and its epics: whose issues the engagement's own people raise

        def issue(kind, owner, title, **kw):
            """An issue under its owner: an epic, a bug or a task is a project's, a story an epic's, a subtask a story's."""
            return make(kind, {"title": title, "owned_by": ref(owner),
                               "reporter": p0 if owner in lake_side else who(0), **kw})

        # the internal platform (simple): an epic with stories under it, a bug past its due date, work done and dropped
        epic = issue("Epic", plat, "Self-service environments", priority="high", starts=earlier(30), due=later(30),
                     release=ref(monthly), assignee=who(0),
                     description="A team creates a working environment from a template, and it is cleaned up when "
                                 "they are done with it.")
        create = issue("Story", epic, "Create an environment from a template", priority="high",
                       points=5, component=ref(envs), release=ref(monthly), due=later(10), estimate="12.00",
                       assignee=who(1), description="A team picks a template and has an environment in minutes.")
        issue("Story", epic, "Tear down idle environments", points=3, component=ref(envs),
              release=ref(monthly), description="An environment nobody has used for two weeks is removed, with a "
                                                "warning first.")
        tests = issue("Subtask", create, "Write the template tests", assignee=who(1),
                      priority="medium")
        cert = issue("Bug", plat, "Staging certificate expires without a warning", priority="highest",
                     component=ref(watch), due=earlier(3), assignee=who(2), release=ref(monthly),
                     description="The staging certificate lapsed last month and nobody was told until a build failed.")
        dash = issue("ProjectTask", plat, "Add the build dashboard to the monitoring page", priority="low", points=2,
                     component=ref(watch), assignee=who(3))
        old_ci = issue("ProjectTask", plat, "Retire the old build server", priority="lowest", points=1,
                       component=ref(watch), assignee=who(3))
        tags = issue("ProjectTask", plat, "Tag every environment with its team", priority="medium", points=3,
                     component=ref(envs), assignee=who(1))
        alerts = issue("ProjectTask", plat, "Tidy the alert wording", priority="low", points=2, component=ref(watch),
                       assignee=who(2))
        quota = issue("Bug", plat, "Environment quota shows the wrong total", priority="medium", points=2,
                      component=ref(envs), assignee=who(1))

        # the community release (simple): fixes, documentation, and a release that went out
        shipped = issue("ProjectTask", comm, "Update the licence headers", priority="low", points=2,
                        component=ref(core), release=ref(old), assignee=who(3))
        installer = issue("Bug", comm, "Installer fails on case-sensitive file systems", priority="high", points=3,
                          component=ref(core), release=ref(new), assignee=who(1), due=later(5),
                          description="The installer looks for a file with a different capital letter and stops.")
        api_epic = issue("Epic", comm, "Plugin API", priority="medium", starts=earlier(20), due=later(20),
                         release=ref(new), assignee=who(2),
                         description="Document the plugin API so authors can write against it.")
        api_docs = issue("Story", api_epic, "Document the new plugin API", priority="medium", points=5,
                         component=ref(docs), release=ref(new), assignee=who(2),
                         description="Each call of the plugin API has a page: what it does, what it returns and an "
                                     "example.")
        issue("Bug", comm, "Wrong version shown by the command line tool", priority="medium", points=1,
              component=ref(core), release=ref(new))  # nobody yet
        fix_agent = issue("ProjectTask", comm, "Draft the opening paragraph of the plugin guide", priority="low",
                          component=ref(docs), assignee=agent,
                          description="Two or three sentences at the top of the plugin guide: what a plugin is for "
                                      "and who writes one.")
        quick = issue("ProjectTask", comm, "Correct the commands in the quick-start guide", priority="medium",
                      points=2, component=ref(docs), release=ref(new), assignee=who(2),
                      description="Two commands in the guide name a flag the tool no longer has.")
        drop = issue("ProjectTask", comm, "Port the old theme", priority="lowest", points=1, component=ref(docs),
                     assignee=who(3))

    with at(22, "09:30"):
        sprint1 = make("Sprint", {"owned_by": ref(plat), "name": "Sprint 1", "goal": "Tidy the monitoring and retire "
                                  "the old build server.", "starts": earlier(21), "ends": earlier(8)})
        sprint2 = make("Sprint", {"owned_by": ref(plat), "name": "Sprint 2",
                                  "goal": "Environments from a template, with tests.",
                                  "starts": earlier(7), "ends": later(6)})
        make("Sprint", {"owned_by": ref(plat), "name": "Sprint 3", "goal": "Tear down idle environments.",
                        "starts": later(7), "ends": later(20)})
    with at(22, "16:00"):
        in_sprint(sprint1, dash, old_ci, alerts, tags)
    with at(21, "09:00"):
        sprint_step(sprint1, "started")
    with at(20):
        start_epic(epic, boss, who(0))
        start_epic(api_epic, mid, who(2))
        step(shipped, "started", assignee=who(3))
    with at(19):
        step(dash, "started", assignee=who(3))
        step(tags, "started", assignee=who(1))
    with at(17):
        step(old_ci, "dropped", reason="The new pipeline replaces it, so there is nothing to retire.")
        step(drop, "dropped", reason="The new theme covers it.")
    with at(16, "15:00"):
        step(shipped, "finished", note="Headers updated in every file.")
    with at(14, "16:00"):  # a release goes out only once what names it is done, signed by a project lead
        hub.move_record(hub.member(mid), old, "released",
                        signature="I release this version: nothing open is left in it")
    with at(13, "15:00"):
        step(tags, "finished", note="Every environment carries its team.")
        step(dash, "finished", note="The dashboard shows the last ten builds.")
    with at(8, "17:00"):
        sprint_step(sprint1, "completed", carry_to=sprint2)  # the alerts were not finished: they go on to Sprint 2
    with at(8, "17:30"):
        in_sprint(sprint2, create, tests, cert, quota)
    with at(7, "09:00"):
        sprint_step(sprint2, "started")
    with at(6):
        step(create, "started", assignee=who(1))
        step(quota, "started", assignee=who(1))

    # the private engagement (with a review): the work is done by one person and reviewed by another
    with at(6, "11:00"):
        lake_epic = issue("Epic", lake, "Migrate the reporting stack", priority="high", starts=earlier(5),
                          due=later(60), release=ref(phase1),
                          description="Move the nightly reports to the new data stack. Inventory the old jobs. Stand "
                                      "up the new pipeline in staging. Train the client's analysts.")
        lake_side.append(lake_epic)
        inventory = issue("ProjectTask", lake, "Inventory the old reporting jobs", component=ref(pipelines),
                          release=ref(phase1), assignee=p1, estimate="6.50", points=3)
        timeout = issue("Bug", lake, "Nightly export times out on large files", priority="high", assignee=p0,
                        component=ref(pipelines), points=2)
        staging = issue("Story", lake_epic, "Stand up the new pipeline in staging", priority="medium",
                        component=ref(pipelines), assignee=p1, points=5)
        issue("ProjectTask", lake, "Plan the analysts' training days", priority="medium", component=ref(training),
              due=later(20), assignee=p0)
        # a second story under the epic, still to do: an epic closes by itself once everything under it is done, and its
        # breakdown (drafted below) is only for an epic that is open
        issue("Story", lake_epic, "Run the training days for the client's analysts", priority="medium",
              component=ref(training), assignee=p0, points=3, 
              description="Two days with the client's analysts on the new data stack, once the pipeline runs in staging.")
        lake_sprint = make("Sprint", {"owned_by": ref(lake), "name": "Sprint 1",
                                      "goal": "Know what runs today and fix the export.",
                                      "starts": earlier(5), "ends": later(9)})
    with at(6, "16:00"):
        in_sprint(lake_sprint, inventory, timeout, staging, by=p0)
    with at(5, "09:00"):
        sprint_step(lake_sprint, "started", by=p0)
    with at(5):
        step(tests, "started", assignee=who(1))
        step(cert, "started", assignee=who(2))
    with at(4):
        step(inventory, "started", assignee=p1)
        step(timeout, "started", assignee=p0)
        step(staging, "started", assignee=p1)
        step(alerts, "started", assignee=who(2))
    with at(5):
        step(quick, "started", assignee=who(2))
    with at(3):
        step(fix_agent, "started", assignee=agent)
        step(quick, "finished", note="Both commands use the flag the tool has today.")
    with at(3, "14:00"):
        if p0 != p1:  # a review needs a second person
            step(timeout, "finished", review_by=p1, note="Exports are streamed in parts; the large file finished.")
            step(staging, "finished", review_by=p0, note="Staging runs the first three reports.")
    with at(2, "11:00"):
        if p0 != p1:
            step(staging, "approved", comment="Checked the three reports against last night's.")
    with at(2, "15:00"):
        step(alerts, "finished", note="The wording says what to do next.")
    with at(3, "16:00"):
        make("WorkLog", {"owned_by": ref(create), "hours": "3.50", "on": earlier(3), "who": who(1),
                         "note": "Sketched the template format"})
    with at(2, "16:00"):
        make("WorkLog", {"owned_by": ref(create), "hours": "2.25", "on": earlier(2), "who": who(1),
                         "note": "Built the first template"})
    with at(1, "16:00"):
        make("WorkLog", {"owned_by": ref(tests), "hours": "1.00", "on": earlier(1), "who": who(1), "note": "First tests"})
        make("WorkLog", {"owned_by": ref(cert), "hours": "0.75", "on": earlier(1), "who": who(2),
                         "note": "Found which certificate it was"})
        make("WorkLog", {"owned_by": ref(inventory), "hours": "2.00", "on": earlier(1), "who": p1,
                         "note": "Listed the first twelve jobs"})

    # the community release has its fixes in progress; a new issue waits for triage, and the assistant has work waiting
    with at(2):
        step(installer, "started", assignee=who(1))
        step(api_docs, "started", assignee=who(2))

    # the community release's guide: an epic with all but one of its stories done. Finishing the last one closes the epic
    # by itself (project-management-epic-close); the demo leaves that for whoever walks it
    with at(5, "10:00"):
        guide = issue("Epic", comm, "Finish the plugin guide", priority="medium", starts=earlier(5), due=later(10),
                      release=ref(new), assignee=who(2),
                      description="Everything a plugin author needs in one guide: what a plugin is, an example to copy "
                                  "and a read-through before it ships.")
        g_intro = issue("Story", guide, "Write the plugin guide's overview", points=3,
                        component=ref(docs), release=ref(new), assignee=who(2))
        g_example = issue("Story", guide, "Add an example plugin to the guide", points=3,
                          component=ref(docs), release=ref(new), assignee=who(1))
        g_read = issue("Story", guide, "Proofread the whole guide", points=2, component=ref(docs),
                       release=ref(new), assignee=who(2))
    with at(5, "11:00"):
        start_epic(guide, mid, who(2))
        step(g_intro, "started", assignee=who(2))
        step(g_example, "started", assignee=who(1))
    with at(3, "15:00"):
        step(g_intro, "finished", note="The overview says what a plugin is for and who writes one.")
    with at(2, "14:00"):
        step(g_example, "finished", note="A plugin that counts the words in a file, with its tests.")
        step(g_read, "started", assignee=who(2))   # the last story: still in progress

    # the community release's command line work: an epic of nine stories, the pull requests of which the GitHub connection
    # follows (the module's stand-in makes them: one of every kind, below)
    with at(4, "10:00"):
        cli = issue("Epic", comm, "Command line tool 4.0", priority="high", starts=earlier(4), due=later(25),
                    release=ref(new), assignee=mid,
                    description="A command line tool that is quieter, reads its settings from a file and says what is "
                                "wrong in plain words.")
        parts = [issue("Story", cli, title, priority=prio, points=pts, component=ref(core),
                       release=ref(new), description=text)
                 for title, prio, pts, text in (
                     ("Add a global --quiet flag", "medium", 2, "Every command is silent unless it fails."),
                     ("Colour the error messages", "low", 3, "Errors are red on a terminal and plain in a file."),
                     ("Read settings from a config file", "high", 5, "A file in the project folder sets the defaults."),
                     ("Complete flags in the shell", "medium", 3, "Tab finishes a flag in the common shells."),
                     ("Print the version in the help text", "low", 1, "The first line of the help names the version."),
                     ("Warn about deprecated flags", "medium", 2, "A flag that goes in the next release says so."),
                     ("Rewrite the parser by hand", "low", 5, "A different parser, tried and set aside: its pull request was closed "
                                                           "without merging, so the story stays To do and the project lead is told."),
                     ("Document every flag", "medium", 3, "Each flag has a line in the reference."),
                     ("Measure start-up time", "low", 2, "How long the tool takes to start, before and after."))]
    with at(4, "11:00"):
        start_epic(cli, mid, mid)
    with at(4, "12:00"):   # its documentation needed no pull request: a done story has none open, so none is made for it
        step(parts[7], "started", assignee=who(2))
    with at(3, "12:00"):
        step(parts[7], "finished", note="Every flag has its line.")
    # the pull requests agree with their stories (a done story's is merged, a story in progress has one open or a draft, a
    # story to do has none), with one case kept on purpose to show a notice: "Rewrite the parser by hand" is still To do and
    # its pull request was closed without merging, so the project lead is told it is not finished
    gh = _github_pulls(hub, comm_code="COMM", stories=parts[:7])

    hub.update_record(hub.member(boss), plat, {"triage": True})
    issue("Bug", plat, "Build logs vanish after a day", priority=None,
          description="The logs of a finished build are gone the next morning, so a failure cannot be looked at.")
    # the private engagement's epic has its stories drafted, and waits in Reviewing stories for its lead to make them
    step(lake_epic, None, by=assistant, stories=[
        "Cut the nightly reports over | 5 | Run the new pipeline beside the old one for a week, then switch the reports.",
        "Retire the old reporting jobs | 3 | Turn off each old job once its report is right on the new stack."])
    hub.engine.start(hub.member(mid), "project-management-release-notes", record=new)
    _count_open_work_from_now(hub)
    return {"comm": comm, "lead": mid, "boss": boss, "epics": {"cli": cli, "guide": guide}, "pulls": gh}


def _github_pulls(hub, comm_code: str, stories: list[str]) -> list[str]:
    """The pull requests of the practice's repository for ``comm_code``'s project, made by the github module's own
    stand-in (no network, no token; the module refuses it where the practice does not say ``stand_in = true``), one for
    each story in the order the module names them: a draft, one with review asked for, one with changes requested, an
    approved one, a merged one, one whose checks fail and one closed without merging (a shorter list makes fewer: the demo
    leaves out the late one for a story that is done, which would be open under a finished story). The stories move as
    they would on GitHub's word (a merged one is done). Nothing when the practice does not run
    the module, names no repository for the project, or does not use the stand-in."""
    if not _runs(hub, "github"):
        return []
    cfg = (hub.practice or {}).get("github") or {}
    rows = cfg.get("repo") or []
    row = next((r for r in rows if isinstance(r, dict) and str(r.get("project") or "").upper() == comm_code), None)
    module = next((m.module for m in hub.pack.modules if m.id == "github" and m.module is not None), None)
    if not (row and cfg.get("stand_in") is True and module is not None and hasattr(module, "demo_pulls")):
        return []
    keys = [hub.key_of(ref) for ref in stories]
    return module.demo_pulls(hub, row["name"], keys)


def _count_open_work_from_now(hub) -> None:
    """Work still open when the back-dated history ends is live: its time allowed counts from the install, so nothing
    is overdue the moment the demo is installed. What was done in the past keeps its dates."""
    from datetime import datetime, timezone

    from nova import clock
    zone, real = hub.engine.zone(), datetime.now(timezone.utc)
    for row in hub.db.items.find({"status": {"$in": ["open", "claimed"]}, "kind": {"$ne": "notice"},
                                  "due_at": {"$ne": None, "$lt": clock.stamp(real, zone)}}):
        began = datetime.fromisoformat((row.get("step_started_at") or row["created_at"]).replace("Z", "+00:00"))
        due = datetime.fromisoformat(row["due_at"].replace("Z", "+00:00"))
        hub.db.items.set(row["id"], {"due_at": clock.stamp(real + (due - began), zone), "escalated": 0,
                                     "escalate_next": None})
        hub.engine._hist_update(row["id"], row["step_id"], due_at=clock.stamp(real + (due - began), zone))


# ----------------------------------------------------------------------------------------- wiki, documents, contacts
def _wiki(hub, people, owners) -> None:
    _grant(hub, "wiki-owner", owners)
    _grant(hub, "wiki-editor", people)
    me = {"id": "pack:project-management", "kind": "automation", "name": "Demo", "status": "active"}
    owner = owners[0]["id"]

    handbook = hub.create_record(me, "WikiSpace", {"name": "Delivery", "description": "How we deliver, for everyone who works here."})

    def page(title, body, parent=None, status="published", labels=()):
        data = {"title": title, "body": body.strip(), "status": status, "keeper": owner, "labels": list(labels)}
        if parent:
            data["parent"] = {"reference": f"WikiPage/{parent['id']}"}   # the page it sits under owns it
        else:
            data["owned_by"] = {"reference": f"WikiSpace/{handbook['id']}"}
        return hub.create_record(me, "WikiPage", data)

    home = page("Delivery handbook", """
How we deliver, for everyone who works here. Start with [[Onboarding]] if you are new.

## In this space

- [[Onboarding]]: your first week
- [[Support rota]]: who answers client questions, and when
- [[Release checklist]]: what a release needs before it goes out
""", labels=["handbook"])
    page("Onboarding", """
Welcome. In your first week:

1. Get your account and sign in to Nova with your own name.
2. Read the open projects on the **Projects** page, and ask to join the ones you will work on.
3. Pair with a colleague on one issue from start to done.

## Who to ask

| About | Ask |
|---|---|
| Accounts and devices | the platform group |
| A client | its account manager |
| A project | its lead |
""", home, labels=["onboarding"])
    page("Support rota", """
## Weekdays

One engineer answers client questions from 09:00 to 17:00, and hands over at the end of the day with a note on what is
still open.

## Out of hours

Clients with an out-of-hours agreement have a number for the engineer on call. Write what you did on the issue, so the
next person starts from it.

> Never leave a client's question unanswered overnight without telling them when to expect a reply.
""", home, labels=["support"])
    release = page("Release checklist", """
Before a release goes out:

- [x] every issue that names it is done or closed as won't do
- [x] the release notes are read by the project lead
- [ ] the upgrade steps are tried on a clean environment

A release is signed by the project lead, once nothing in it is open.
""", home, labels=["release"])
    hub.update_record(me, f"WikiPage/{release['id']}", {"status": "needs-check"})  # a wiki owner checks it


def _wiki_helper(hub, owners) -> None:
    """A document agent over every wiki page, as a practice would make one: proposed by one policy owner and approved by
    another, each of whom reads every page (a person is asked to read what they approve), through the hub's own calls,
    so the track holds both and verifies. Anyone who works here may talk with it. With fewer than two policy owners who
    can read every page there is nobody to approve it, and the demo makes none."""
    from nova import sources
    from nova.hub import EVERYONE
    spec = [{"kind": "type", "type": "WikiPage"}]
    able = [m for m in owners if not sources.unreadable(hub, m, spec)]
    if len(able) < 2:
        return
    made = hub.propose_custom_agent(
        able[0], {"name": "Wiki helper", "title": "Answers questions from the delivery handbook and the wiki",
                  "instructions": "Answer questions about how we deliver: onboarding, the support rota and the release "
                                  "checklist, and anything else the wiki says. Use only what the wiki pages say, and "
                                  "say where in them you found it. When they do not cover the question, say so.",
                  "sources": spec, "talk_roles": [EVERYONE]},
        "Demo: an agent over every wiki page, for anyone who works here to ask")
    hub.approve_custom_agent(able[1], made["agent_id"], made["version"])
    try:
        sources.warm(hub, spec, budget=20.0)  # read once now, so the first question is not slow
    except Exception:  # noqa: BLE001 - it is read when first asked for
        pass


# ---------------------------------------------------------------------------------- from an idea to finished work
def _path(hub, owners, made) -> None:
    """The start of the path the practice's modules walk: a researcher's kept answer, a plan made with the researcher, an
    epic planned from it, and a question waiting for research, each only where the module that makes it is run. All
    draft wiki pages, made with no model and no network. The work that follows the epic (its stories, their pull requests, the epic one
    story from closing) is the projects demo's, above."""
    from nova import keep
    me = {"id": "pack:project-management", "kind": "automation", "name": "Demo", "status": "active"}
    pages = {p["title"]: p for p in hub.records.search("WikiPage", limit=None)}
    home = pages.get("Delivery handbook")
    lead = made.get("lead") or owners[0]["id"]
    keeper = hub.member(lead)   # a person who leads a project keeps the researcher's answer and plans with the researcher
    today = hub.engine.now().date().isoformat()

    def page(actor, title, body, **more):
        data = {"title": title, "status": "draft", "keeper": lead, **more}
        if body:
            data["body"] = body
        if home:
            data["parent"] = {"reference": f"WikiPage/{home['id']}"}   # the page it sits under owns it
        else:
            data["owned_by"] = {"reference": f"WikiSpace/{hub.records.search('WikiSpace', limit=1)[0]['id']}"}
        return hub.create_record(actor, "WikiPage", data)

    research = None
    if _runs(hub, "project-management"):
        # what the project researcher answered, as a person kept it ("Keep as a wiki page"): its note, the answer, the
        # sources the answer used, all built by the keep code, a draft until someone publishes it
        researcher = hub.db.members.get("projects-researcher")
        answer = """# How other libraries load plugins

Three ways are common. A library looks in a folder and loads every file it finds there. Or it reads a list of names
from its settings and loads those, in that order. Or the plugins announce themselves when they are installed, and the
library asks the packaging tools which are present.

Loading from a folder is the simplest and the slowest to start: every file is read to find out what it is. Announcing at
install time is the quickest to start, and the hardest for a person to see why a plugin did not load.

Most of the libraries read agree on two points: a plugin that fails to load is named in the error, and loads are in a
fixed order so two runs behave alike. None of the pages said how to load plugins in parallel safely, so that is not
settled here."""
        title, body = keep.compose(answer, agent_name=(researcher or {}).get("name") or "Project researcher",
                                   date=shift_date(today, "-", 3, "d"), outside=True,
                                   sources=["https://docs.example.org/plugins/loading-by-folder",
                                            "https://docs.example.org/plugins/entry-points",
                                            "https://notes.example.net/plugin-load-order"])
        with hub.as_of(3, "10:00"):
            research = page(keeper, title, body)
        # marked as the agent's kept words that read the web, as the plan page is: agents that read it are given it framed
        keep.mark_kept(hub, f"WikiPage/{research['id']}", by=(researcher or {}).get("id") or "projects-researcher",
                       outside=True)
        # a question for "Research this page": an empty draft page, titled as the question
        page(me, "Which licences do plugin authors usually choose?", "")

    if _runs(hub, "project-management") and made.get("comm"):
        # the plan a person made with the project researcher: its last answer is the whole page, and the person kept it
        # ("Keep as a wiki page"), built by the keep code as the chat's keep builds it, a draft in the person's name
        # marked as written after the researcher read the web (it reads the web, so it writes nothing itself). Where the
        # practice has no researcher, a person makes the page and says so
        found = hub.key_of(f"WikiPage/{research['id']}") if research else None
        entry_points = "https://docs.example.org/plugins/entry-points"   # a page the researcher read on the web
        sources = "\n".join([f"- [[{found}]]"] * bool(found) + [f"- {entry_points}"])
        plan = f"""# Plan: faster plugin loading

## Goal

Sandpiper starts quickly with ten plugins and slowly with fifty. Plugin authors and the people who run the library
should not wait on loading, and a plugin that fails to load should be named. This matters now because the next release
adds a dozen plugins.

## Design

Plugins are loaded from an ordered list of names in the settings, not found by looking through a folder. The loader reads
the list, loads each plugin in turn, times it, and says which one failed and why. Plugins that announce themselves at
install time start quickest but are the hardest to see why one did not load ({entry_points}), so the list is kept.

Decisions:

- The list in the settings is the one source of truth: a plugin that is installed and not in the list is not loaded.
- Loading stays one plugin after another: the order is fixed, so two runs behave alike.
- A plugin that fails to load stops the start and is named in the error.

## Stages

### Stage 1: Load plugins from the settings' list

- Builds the loader that reads the list of names in the settings and loads each plugin in that order.
- Checked by a test that loads three plugins and sees them in the order of the list.

### Stage 2: Name the plugin that failed to load

- Builds the error that names the plugin that failed and says why it failed.
- Checked by a test with one broken plugin: the error names it, and the ones before it are loaded.

### Stage 3: Show the load time of each plugin

- Builds a line in the start-up log for each plugin, with the time it took to load.
- Checked by a test that a slow plugin shows its time.

### Stage 4: Document the load order for plugin authors

- Builds a page for plugin authors on how the list is read and what the order means.
- Checked by following the page with a new plugin, from an empty settings file.

## Out of scope

- Loading plugins in parallel
- A plugin store

## Risks

- A plugin that depends on another may be loaded before it
- The settings' list can drift from what is installed

## Open questions

- Should a plugin that is installed and not in the list be loaded?
- How long is too long to load, for the people who run it?

## Verification

Start Sandpiper with fifty plugins: it starts in the time the settings allow, every plugin is in the log with its time,
and a plugin taken out of the list is not loaded.

## Sources

{sources}
"""
        keeper_agent = hub.db.members.get("projects-researcher")
        with hub.as_of(2, "11:00"):
            if keeper_agent and keeper_agent.get("status") == "active":
                title, body = keep.compose(plan, agent_name=keeper_agent.get("name") or "Project researcher",
                                           date=shift_date(today, "-", 2, "d"), outside=True, sources=[])
                plan_page = page(keeper, title, body)
                keep.mark_kept(hub, f"WikiPage/{plan_page['id']}", by=keeper_agent["id"], outside=True)
            else:
                title, _, rest = plan.strip().partition("\n")
                plan_page = page(keeper, title[2:], "> Written with a person's help, as the project researcher would.\n\n"
                                 + rest.strip())
        # an epic is planned only from a published page: the person who kept the plan, its owner, publishes it first
        hub.move_record(keeper, f"WikiPage/{plan_page['id']}", "published")
        # the lead makes an epic from it: the plan is the epic's source, and the assistant drafts the stories, which wait
        # for the lead to keep, change or drop them
        hub.engine.start(keeper, "project-management-epic-plan", record=f"WikiPage/{plan_page['id']}",
                         inputs={"project": made["comm"], "title": "Faster plugin loading",
                                 "goal": "Sandpiper loads its plugins quickly and says which one failed.",
                                 "stories": True})


# ----------------------------------------------------------------------------------------- documents
def _documents(hub, owners) -> None:
    _grant(hub, "document-controller", owners)
    _grant(hub, "document-author", owners)
    me = {"id": "pack:project-management", "kind": "automation", "name": "Demo", "status": "active"}
    for number, title, rev, body in (
            ("SOW-001", "Statement of work", 2,
             "What we will do, what the client provides, how often we report and how a change is agreed."),
            ("POL-001", "Handling client data", 1,
             "Client data stays in the client's own environment. Work on copies only with the client's written "
             "agreement, and remove them when the work ends.")):
        hub.create_record(me, "Document", {"title": title, "number": number, "revision": rev, "status": "released",
                                           "keeper": owners[0]["id"], "effective": "2026-09-01", "body": body})


def _contacts(hub, make, owners, keeper) -> None:
    _grant(hub, "relationship-manager", owners)
    me = {"id": "pack:project-management", "kind": "automation", "name": "Demo", "status": "active"}
    today = hub.engine.now().date().isoformat()

    def org(name, kind, status, **kw):
        return make("Organization", {"name": name, "kind": kind, "crm_status": status, "account_owner": keeper, **kw},
                    me)

    lake = org("Lakeshore Credit Union", "other", "active", city="Toronto", province="ON",
               email="info@lakeshore.example")
    org("Northern Libraries Network", "community-agency", "prospect", city="Sudbury", province="ON")
    org("Brightwater Systems", "partner", "active", city="Ottawa", province="ON")
    marie = make("Person", {"name": "Marie Dubois", "works_at": lake, "job_title": "Head of reporting",
                            "account_owner": keeper, "email": "marie.dubois@lakeshore.example", "consent": "express",
                            "consent_date": shift_date(today, "-", 30, "d"),
                            "consent_source": "Signed the statement of work"}, me)
    make("Interaction", {"with": lake, "kind": "meeting", "at": f"{shift_date(today, '-', 12, 'd')}T10:00:00",
                         "contact": marie, "summary": "Kick-off for the reporting migration: who runs what today.",
                         "follow_up": shift_date(today, "+", 3, "d"), "logged_by": keeper}, me)


# ------------------------------------------------------------------------------------------------------ upgrades
def upgrade_config_assistant(hub, actor):
    """3: the configuration assistant. Added where it is not here, doing nothing yet (no skill, drafts nothing); what
    makes it draft (its skill and ``drafts_config``) is proposed, for a policy owner other than whoever proposed it to
    approve. Sponsored by a director who is a policy owner."""
    if hub.db.members.get("config-assistant") is not None or hub.pack.skills.get("config-drafting") is None:
        return {"agents_added": 0}
    sponsor = next((m["id"] for m in hub.members("person") if m["status"] == "active" and hub.is_policy_owner(m)),
                   None)
    if sponsor is None:
        return {"agents_added": 0, "agent_kept_out": "no policy owner here to sponsor the configuration assistant"}
    hub._create_member(actor, {"id": "config-assistant", "kind": "agent", "name": "Configuration assistant",
                               "title": "Explains how the practice is set up and drafts changes to it",
                               "sponsor": sponsor, "roles": [], "profile": {"max_risk": "low", "skills": []}})
    hub.propose_agent_profile(actor, "config-assistant",
                              {"max_risk": "low", "skills": ["config-assistant", "config-drafting"], "drafts_config": True},
                              "Project-management 3: the configuration assistant explains how the practice is set up "
                              "and, in a chat with a policy owner or someone who manages members, drafts changes a "
                              "person files and another policy owner approves")
    return {"agents_added": 1, "profiles_proposed": 1}


UPGRADES = {"3-config-assistant": upgrade_config_assistant}
