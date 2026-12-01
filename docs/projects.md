# Projects: issues, workflows each project picks, releases

The projects module (`modules/projects`) keeps projects and the issues in them, the way an issue tracker does. An issue
goes from To do to Done on its own page, each move is validated and kept in its History, and the work in each state is
in its assignee's inbox. It installs alone (`requires = []`, core 1.3) and assumes no kind of practice: a clinic, a firm
and a workshop run the same module. This page says what it holds, how an issue is walked, and what is not built yet.

## What it holds

| Type | Key | What it is |
|---|---|---|
| Project | `PRJ` | A name, a **code** (`WEB`), a lead, the **workflow** its issues walk, dates, active or archived |
| Issue | the project's code | Abstract: it is never made, an epic, story, bug, task or subtask is |
| Epic, Story, Bug, Task, Subtask | (the issue's) | Under Issue. A story is part of an epic; a subtask is always part of a story, a bug or a task |
| Component | `COMP` | A part of a project that issues are sorted by, with a lead |
| Release | `RLS` | A project's release: unreleased, released, archived |
| Work log | `WLOG` | Hours on an issue, a day, who, a note. Part of the issue and shown on its page |

(Task is called Task on every page; its type is `ProjectTask`, since general practice has a `Task` of its own.)

An issue has a summary, a description (markdown), a project, a priority, an assignee, a reporter, labels, a component,
a release, a parent, a due date, story points, an estimate in hours and the hours logged (both exact, to the hundredth;
the log total is written only by a workflow). Its links (`blocks`, `relates-to`, `duplicates`) may name any record, so
an issue can point at an enquiry or a controlled document.

## Keys: WEB-1, OPS-1

A project's code starts the keys of its issues (`key = { from = "project.code" }`): the project coded `WEB` has `WEB-1`,
`WEB-2`, and `OPS` has `OPS-1`. Epics, stories, bugs, tasks and subtasks of one project share one count. The key opens
the issue (`/WEB-2`, the search box, `[[WEB-2]]`, `GET /api/keys/WEB-2`, the MCP tool `find_by_key`). A code is one to
eight capital letters and digits, starting with a letter; no two projects share one, and it changes only while no
issue is keyed by it.

An issue moved to another project (edit its Project) is keyed anew by that project's code in the same write
(`record.rekeyed` on the track), and its old key still finds it, as it does in Jira.

## The workflow each project picks

A project chooses `projects-simple` or `projects-review`; each of its issues is given that workflow when it is made and
keeps it (`workflow = { id, from = "project.workflow" }`).

| | States | Ends |
|---|---|---|
| `projects-simple` | To do, In progress | Done, Won't do |
| `projects-review` | To do, In progress, **In review** | Done, Won't do |

- **Moves are choices of the work in the state**, as buttons on the issue's page: Start progress, Stop progress (back to
  To do), Done (or Send for review), Won't do (which says why), and in review Done or Send back.
- **Starting asks who does it.** The answer that moves an issue from To do to In progress names the person (their
  field is required), and the edge writes it as the issue's Assignee. Only someone who holds the `project-member` role
  can be picked (a role only limits who can be picked). If the issue already has an assignee, they are the default.
- **The work in a state goes to the assignee** (`assign_to = "{{record.assignee}}"`, role `project-member`), so an issue
  is in its assignee's inbox.
- **A waiting state may hold work with nobody picked.** An issue raised with no assignee has its To do work open
  for anyone who holds `project-member`: `assign_to` that names nobody falls back to the role, as in plm's verification.
  Nothing is refused; the issue is simply nobody's yet, until someone starts it and names who does it.
- **In review is by someone else.** Sending an issue for review asks who reviews it, as every piece of work set going
  does: the picker offers the project members and leaves out whoever did the work (`not_by = ["work"]`: "whoever did
  'Do the work' does not also do this"). The reviewer approves it (Done) or sends it back to its assignee, In progress.
  Agents never review (`persons_only`).
- **Done and Won't do end the run.** There is no way back by hand: a reopened issue is a new issue (see below).

A project that switches workflow hands over the issues it holds: each one's old run stops (with the reason on the
track), and the new workflow starts where the issue is. It is refused, in words, for an issue whose state the new
workflow does not have (an issue In review cannot move to a project on `projects-simple`: move it on first).

## Releases

A release is released by the project lead's signed move (the signature "I release this version: nothing open is left in
it", held by `project-lead`, which also stamps who released it and when). It is refused while any issue that names it
is not done or won't do (`linked.Issue.release`), in these words: "to move a release to released: every issue that
names it is done or won't do first". A released release is locked; it can then be archived.

## Work logs and the due sweep

- **A work log adds its hours to its issue** (`projects-log-hours`: making a log increments the issue's Logged by its
  hours). This needs the core's decimal `increment`, which is not in contract 1.3: `record.update`'s `increment` takes
  only a float or an integer, so today the step fails ("the amount for logged is not a number"). The workflow is
  written as intended; `tests/test_projects.py` keeps the test as a strict `xfail`, so it fails loudly once the core can.
  The demo logs no hours for that reason.
- **A daily sweep** (`projects-due`, 07:00) marks an open issue whose due date has passed with Overdue since that date
  (`overdue_on`). It only marks: the issue never moves. A due date moved on leaves the mark behind and the issue stops
  showing it; the next date to pass is marked again.

## Who

| Role | Reads | Writes |
|---|---|---|
| everyone | projects and issues | |
| `project-member` | projects and issues | issues, work logs |
| `project-lead` | projects and issues | also projects, components and releases; signs a release |

An issue's assignee and a component's lead are `project-member`s; a project's lead is a `project-lead`. The assignee
field also lets an agent be chosen (`agents = true`), for the agents phase.

## Views

`projects-issues` (in the sidebar): how many issues are open and past due, a board of issues by status (open a card to move
it on: the move asks the question its work asks, such as who does it) and a table of those past due. `projects-releases`: releases still
to go out, and the open issues that name one.

## Not here yet

These wait for core that is not merged: a **board for one project** (a view of a record, `via`), **my work** (`me`),
**board columns and limits** (`wip`), an **epic's tree**, agents taking issues (`assign_to` naming an agent),
sprints and backlog, filters and following, a roadmap, and access scoped to a project's members. Reopening a done issue
is not built either (a run ends at Done); a reopened issue is raised again and linked. An issue's `parent` is a plain
reference, not the type's own tree (`parent = "parent"`): a tree is of one type, and a story's parent narrows to an
epic.

## Demo

`nova init --pack harbourview --demo` (or `nova module install --demo projects` on a hub that has it not) makes two
projects: Website refresh (`WEB`, `projects-simple`) and Operations (`OPS`, `projects-review`), with components, an epic
with stories and a subtask, a bug past its due date, and issues at every state: raised with nobody to do them, in
progress, in review, done and won't do, and three releases (one released, two to go). Every person is a project member,
and the policy owners are project leads.
