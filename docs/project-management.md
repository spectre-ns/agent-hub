# Project management: projects, issues, workflows each project picks, releases

The project-management module (`modules/project-management`) keeps projects and the issues in them, the way an issue tracker does. An issue
goes from To do to Done on its own page, each move is validated and kept in its History, and the work in each state is
in its assignee's inbox. It requires the wiki (`requires = ["wiki"]`, core 1.12) and assumes no kind of practice: a clinic, a firm
and a workshop run the same module. It also carries two things that began as modules of their own, **planning an epic from a wiki page** and **researching a wiki page** (below), so a practice that runs it has both. This page says what it holds, how an issue is walked, and what is not built yet.

## What it holds

| Type | Key | What it is |
|---|---|---|
| Project | `PRJ` | A name, a **code** (`WEB`), a lead, its **members**, whether it is **private**, the **workflow** its issues walk, dates, active or archived |
| Issue | the project's code | Abstract: it is never made, an epic, story, bug, task or subtask is |
| Epic, Story, Bug, Task, Subtask | (the issue's) | Under Issue, each owned by one record as the core's `owner` says: an epic, a bug and a task by a project, a story by an epic, a subtask by a story. Nothing is made without its owner, so a story is always in an epic (stories that belonged to none are in the project's **Unplanned** epic) |
| Sprint | `SPR` | A project's sprint (owner: the project): planned, active, completed, archived |
| Component | `COMP` | A part of a project (owner: the project) that issues are sorted by, with a lead |
| Release | `RLS` | A project's release (owner: the project): unreleased, released, archived |
| Work log | `WLOG` | Hours on an issue (owner: the issue, hidden), a day, who, a note. Part of the issue and shown on its page |

Who owns what is the type's `owner` (an epic names `Project`, a story `Epic`, a subtask `Story`); the core adds the required reference `owned_by` (shown as Under, and as Project, Epic or Story on each kind's form) and refuses an issue with none or with another kind of owner. Giving an issue to another owner is one change on the track (`record.owner_changed`): a story to another epic, an epic or a bug to another project.

(Task is called Task on every page; its type is `ProjectTask`, since the clinic module has a `Task` of its own.)

An issue has a summary, a description (markdown), an owner (its project, epic or story), a priority, an assignee, a reporter, labels, a component,
a release, a sprint, a place in the order people give issues (by dragging), a due date, story points, an
estimate in hours and the hours logged (both exact, to the hundredth; the logged total is written only by a workflow) and, since version 10, **Planned from**: the page, document or any record the work was planned from (an epic made from a wiki page names it). Both pages show the link, and the source's page lists what was planned from it. Its links (`blocks`, `relates-to`, `duplicates`) may name any record, so
an issue can point at an enquiry or a controlled document.

## Keys: WEB-1, OPS-1

A project's code starts the keys of the issues in it (`key = { from = "owner" }`: the code of the project at the root of the owners): the project coded `WEB` has `WEB-1`,
`WEB-2`, and `OPS` has `OPS-1`. Epics, stories, bugs, tasks and subtasks of one project share one count. The key opens
the issue (`/WEB-2`, the search box, `[[WEB-2]]`, `GET /api/keys/WEB-2`, the MCP tool `find_by_key`). A code is one to
eight capital letters and digits, starting with a letter; no two projects share one, and it changes only while no
issue is keyed by it.

An issue given to an owner in another project (an epic or a bug moved to another project) is keyed anew by that project's code in the same write
(`record.rekeyed` on the track) (what it owns keeps the keys it has), and its old key still finds it, as it does in Jira.

## The workflow each project picks

A project chooses `project-management-simple` or `project-management-review`; each of its issues is given that workflow when it is made and
keeps it (`workflow = { id, from = "owner" }`: the workflow the nearest owner that chooses one, the project, picks; an epic names its own).

| | States | Ends |
|---|---|---|
| `project-management-simple` | To do, In progress | Done, Won't do |
| `project-management-review` | To do, In progress, **In review** | Done, Won't do |

- **Moves are choices of the work in the state**, as buttons on the issue's page: Start progress, Stop progress (back to
  To do), Done (or Send for review), Won't do (which says why), and in review Done or Send back.
- **Starting asks who does it.** The answer that moves an issue from To do to In progress names the person (their
  field is required), and the edge writes it as the issue's Assignee. Only someone who holds the `project-management-member` role
  can be picked (a role only limits who can be picked). If the issue already has an assignee, they are the default.
- **The work in a state goes to the assignee** (`assign_to = "{{record.assignee}}"`, role `project-management-member`), so an issue
  is in its assignee's inbox.
- **A waiting state may hold work with nobody picked.** An issue raised with no assignee has its To do work open
  for anyone who holds `project-management-member`: `assign_to` that names nobody falls back to the role, as in plm's verification.
  Nothing is refused; the issue is simply nobody's yet, until someone starts it and names who does it.
- **In review is by someone else.** Sending an issue for review asks who reviews it, as every piece of work set going
  does: the picker offers the project members and leaves out whoever did the work (`not_by = ["work"]`: "whoever did
  'Do the work' does not also do this"). The reviewer approves it (Done) or sends it back to its assignee, In progress.
  Agents never review (`persons_only`).
- **Done and Won't do end the run.** There is no way back by hand: a reopened issue is a new issue (see below).

A project that switches workflow hands over the issues it holds: each one's old run stops (with the reason on the
track), and the new workflow starts where the issue is. It is refused, in words, for an issue whose state the new
workflow does not have (an issue In review cannot move to a project on `project-management-simple`: move it on first).

## Releases

A release is released by the project lead's signed move (the signature "I release this version: nothing open is left in
it", held by `project-management-lead`, which also stamps who released it and when). It is refused while any issue that names it
is not done or won't do (`linked.Issue.release`), in these words: "to move a release to released: every issue that
names it is done or won't do first". A released release is locked; it can then be archived. A move the member may not
make, or that is refused, is shown on a page headed "Can't release 3.0" with the reason below it, once (a person who is
not a lead is told that first, never asked to tick to sign); a refused save of an edit form reads "Can't save this
story", with each reason in a list under it.

## Work logs and the due sweep

- **The work log's form** starts on today and on whoever is logging (`default = "today"` and `default = "me"` on its
  Day and Who); a new issue's Reporter starts on whoever is raising it, so the issue has a follower from the start.
- **A work log adds its hours to its issue** (`project-management-log-hours`: making a log increments the issue's Logged by its
  hours, exact to the hundredth). It does so for a log, and an issue, made on a form as for one the demo made: a
  reference is held as `{reference}` whoever writes it (its types say `object_references`; docs/overlays.md, "How a reference is held"), which is what the
  workflows' `{{record.owned_by.reference}}`, an epic's breakdown into its project and "Add … under this one" read.
- **A daily sweep** (`project-management-due`, 07:00) marks an open issue whose due date has passed with Overdue since that date
  (`overdue_on`). It only marks: the issue never moves. A due date moved on leaves the mark behind and the issue stops
  showing it; the next date to pass is marked again.

## Sprints, the backlog and the reports

A sprint (`project-management-sprint`) is planned, **started** and **completed** by a project lead. A project has one active
sprint at a time: starting a second is refused, saying which is still active (`project-management.one-active-sprint`, a check on
the move) in one sentence: "Can't start the sprint: Sprint 1 of this project is still active." (the sprint's page says the same in its list of what you may not do there) Whoever starts a sprint
is the one it is given to for completing (`assign_to = "{{start.by}}"`), so starting it asks nobody who completes it;
another project lead takes it if the starter does not hold the role. Completing a sprint asks where the issues it did not finish go (a planned sprint of the project, or "Back to the backlog", the dialog's empty choice, `empty` on the step's field) and moves them there in the same step; the issues that are done or won't do stay with the sprint, so its
velocity and its summary count them. A completed sprint is **archived** by hand once it is read, which takes it out of
the backlog's sections.

Completing a sprint also keeps where the unfinished issues went (`carried_to`, empty for the backlog).

If an agent can draft it (`project-management-assistant` with `project-management-sprint-summary`), completing a sprint also asks for a
summary (`project-management-sprint-summary`), in two parts, as release notes are. **Nova writes the facts** (`project-management.sprint-summary`),
from each issue's own state when the sprint was completed: **Done**, **Won't do** (dropped on purpose, not left undone)
and **Carried over to Sprint 3** (or the backlog), which stays true after the issue moves on; each issue by its key and
title, with its points where it has them, and a section with nothing in it is left out. **The agent writes only a short
narrative**, two or three sentences on how the sprint went against its goal; it names no issue (a key, a list or more
than four sentences is refused). The lead reads both together, changes them and keeps them, and they are written on the
sprint's Summary. Without such an agent nothing is asked.

An issue's **place** (Place, not shown on its form) is kept by dragging. A new issue comes last.

- `project-management-backlog` (a tab on a project): the project's open issues in that order, a section for each sprint and the
  backlog last. A row dropped in another section sets the issue's Sprint in the same write as its place; only that
  issue changes. The sections are the project's own sprints that are planned or active (`sections = { field = "sprint", where = ... }`), so
  the list offers no other project's sprint and no completed one; a drop into one it does not offer is refused. An issue's
  Sprint, Component and Release must be one of its own project's (`project-management.same-project`, a check of the
  Issue type): another project's is refused on every write, in words ("Sprint 1 is not a sprint of this issue's
  project: choose one of its own, or none"), and an issue given to another project leaves its sprint, component and
  release first (clear them in the same save).
- Wherever issues are listed (a card on a board, a backlog or tree row, a table, a picker such as Under) each one is named
  by its key before its title: `WEB-3 Guest checkout`. So is each issue a page lists beside the one it shows: under an epic
  or a story (Under this epic), in Linked here and the Linked tab, in the breadcrumb above it, and in what was made from it. The Add buttons under an epic, story, bug or task sit in a row below that heading, the usual child first (on an epic: story; on a story: subtask), by each type's `adds`. A tree names a row once, and the By status charts of an epic and a
  release name the states as the workflow does (In progress, not in-progress).
- `project-management-sprint` (a tab on a sprint): its issues by status, a row for each assignee, in the same order, with how many
  are left and how many points.
- `project-management-sprint-report` (a tab on a sprint): the burndown, points left each day from the day the sprint was started
  (its **Started on**, written when the lead starts it; the planned start for a sprint that records none) to its
  planned end against a straight line to zero, the issues by status each day, and the points by status. A sprint with no dates
  says it needs them. The burndown's badge is the points left on the last day drawn (the board's "points left"), not a
  count of issues. A completed sprint reads as it stood when it ended: the issues it carried over (`Sprint.carried`)
  still count as left, as they stood when they left, and no longer fall away on the day they moved on (`kept =
  "carried"` on the history widgets); velocity still counts only the points done. The guide runs from the sprint's scope as it opened (when nothing stood as the sprint's first day
  began, from the first day with any) down to zero on its last day.
- `project-management-reports`: velocity (the points of the issues done in each sprint; an issue with no points adds none) and a
  cumulative flow of the last 30 days.

## Finding and following

- **Following.** The reporter and the assignee of an issue follow it without asking (`followers = ["reporter",
  "assignee"]`), and anyone may follow or stop following it. A move, a comment or a change by someone else tells each
  follower once ("WEB-12: 3 changes", never what changed); nobody is told of their own change; an agent never follows.
  An issue's page lists its followers by name beside its signatures. A sprint that carried an issue to another is listed
  under "Linked here" as "Sprints, carried over" (no New sprint: the list is the workflow's).
- **Quick filters** on a project's board and a sprint's board: Mine, Unassigned, Bugs and Overdue, chips switched on
  and off and combined with AND.
- **List filters** on Stories, Bugs, Tasks and the rest: `f.project=` takes a project as a person says it, by its name
  (`Website refresh`), its code (`WEB`), its key (`PRJ-1`) or its address; the chip reads `Project: Website refresh
  (PRJ-1)`, the filter form picks from the projects, and any value that cannot be applied (a name that no project has, or that two have, an address with no project, a
  choice not on its list, a bad date, an unknown person) is said in words and the list shows no issues, never all of them as
  though nothing were filtered: the chip stays, in red, and the form has the value to correct. The status picker of the filter bar offers the states the list's issues can reach (a practice whose projects all use the simple workflow has no In review). A filter saved on Bugs is offered on Bugs only: a saved filter belongs to the list it was saved on.
- **The roadmap** (`project-management-roadmap`, in the sidebar): epics (from their start date to their due date), sprints and
  releases (on the day they are planned for), a band for each project, with a line for today (above the axis, which keeps its last label inside the drawing). It only shows. A card on a view's
  grid is as tall as what it shows (a bar chart's height follows its bars, a table's its rows), and a card is not stretched
  to the height of the one beside it; a widget's `h` places it among the rows, it reserves no height.

## Agents

Every agent draft is a person's to accept; an agent decides nothing and signs nothing.

| Work | How it goes |
|---|---|
| **Triage** (`project-management-triage`) | A project with Triage on: each new issue is read by an agent (`project-management-assistant`), which suggests its kind, priority, component and the open issues it may repeat. The project lead accepts it, or changes the priority or the component, and an edge writes them on the issue with the agent's note (Triage). The kind is advice: a lead changes an issue's kind by hand. An epic is offered only the kind epic (`project-management-kinds`): a small model once suggested a story for one. A project that did not turn triage on, or a practice with no such agent, is not triaged. An issue moved to a project that has not turned it on has its triage withdrawn, if no one has begun it (`trigger.where = "scope.triage == true"` with `ends_when_not`): the run stops and the History says "withdrawn: the record no longer meets its start condition"; once the agent has read it, the suggestion is the lead's to take or leave. While it waits, the issue still reads To do (its own status, from its project's workflow) and its page shows the triage beside it (Triage a new issue: Being read, then To accept); a release with a notes run reads Unreleased the same way. The agent is given the issue's key, kind, title and description (`project-management-issue`), never who raised it or who has it, and a guide to what each priority means (most are medium). Its answer is checked: a key in its *why* must be an open issue of the project, and one it names as the same must also be in *duplicates*; if not, the answer is refused with the reason and it tries once more. |
| **Epic** (`project-management-epic`) | The one workflow an epic walks, in place of its project's (an epic's type names a workflow of its own; every other issue walks its project's). Its states are the epic's **status**: Drafting stories, Reviewing stories, In progress, Done and Won't do (see "An epic's workflow"). The agent drafts, the lead reviews and makes the stories, the stories do the work, and Nova closes the epic. Replaces the breakdown, close and recheck workflows an epic walked before version 12 (`project-management-epic-close` stays, as the thing that hears an issue complete). |
| **Release notes** (`project-management-release-notes`) | A lead starts it on a release that is not released (`trigger.where = "record.status == 'unreleased'"`: a released or archived release is offered no notes, and starting them is refused). **Nova groups the issues that name it**, from their own states: done stories, tasks, subtasks and epics under **New**, done bugs under **Fixed**, and everything not done under **Still open** (with its state); a section with nothing in it is left out, and an issue closed as won't do is in none. The agent writes only a line (`KEY \| what it did`) for each done issue, which Nova puts under its heading (the issue's title where it wrote none, and a line for an issue that is not a done issue of the release is refused). The lead reads and keeps the notes in the release's Notes; the draft the lead reads is the composed notes, the same text the keep dialog starts from. **Notes are written once at a time** (`one_open_per = "record"`): while a run is open on a release the button is not offered, and starting another is refused ("Write a release's notes is already open for this", with the open item linked). **Notes kept early stay true:** when the release is moved to released, its kept notes get their sections (New, Fixed, Still open) composed again from the issues as they are then (`writes = "project-management.release-notes"` on the release's move). The wording of a line under New or Fixed is kept for its issue, a done issue that had none gets its title, text before the first section and a section of the lead's own (any other `###` heading) stay, and notes with none of those three sections, or none kept, are left alone; the signature covers what was written. Signing the release is a separate move. |
| **An issue assigned to an agent** | The agent (a `project-management-member` with the `project-management-work` skill) does the In progress work. An agent can only write, so it finishes only with what it wrote (the **deliverable**: the draft, list, answer or wording itself), and Nova keeps that on the issue (**What the agent wrote**, written by the workflow as the issue moves on; to Done, or to In review for the reviewer to read). A finish that reports work but carries no deliverable, or only the note again (an agent that says it updated a website it cannot reach), is not taken: the work goes at once to the project lead (`people_role`) with the reason, and the issue stays In progress. The same for an agent that answers Stop progress or Won't do, which are a person's. It may also say itself that the work needs a person (a decision, access, a change outside Nova). To do stays with people. A person's finish is not checked. |
| **In review** | Always a person's: the work is `persons_only`, the picker lists people only, and an agent picked for it is refused. |

An agent is picked as an assignee wherever the issue's Assignee is edited (it says `agents = true`) or named in the
answer that starts the work (the answer is checked as any holder of the role). The dialog that starts the work lists the
project members and the agents that could do the work, and preselects nobody unless the field declares a default: the
issue's own assignee, when it has one, is the one Start progress declares (`default = "{{record.assignee}}"`).

The module's skills say `practice_rules = false`: a practice's own rules for its agents (`agent_rules`, written for its
trade, such as a clinic's "no clinical advice") are not said to them, so no trade's words turn up in notes about project
work.

An agent sees a project as a person does: it is listed as a member (a project's Members takes agents), or it holds
`project-management-admin`. An agent that triages, breaks down or drafts for a **private** project must be one of its members; one that
sweeps new issues in every project would have to hold `project-management-admin`, which is a role grant like any other (approved by
its sponsor and a second policy owner, and on the track), and the module gives it to no agent. What an agent that is not
in a project is shown of it is a stub, so it cannot copy what it never read.

The demo makes two agents with no model of their own (the hub's default, a local model), sponsored by a policy owner:
`project-management-assistant` (`project-management-assistant`) and `projects-agent` (`project-management-member`), the narrowest roles that do the
work, `max_risk = "low"`.

## Who

| Role | Reads | Writes |
|---|---|---|
| everyone | projects and issues | |
| `project-management-member` | projects and issues | issues, work logs (an agent may hold it, to work issues assigned to it) |
| `project-management-assistant` | projects and issues | nothing: an agent that suggests and drafts |
| `project-management-lead` | projects and issues | also projects, sprints, components and releases; signs a release |
| `project-management-admin` | every project and its issues, private or not | projects (who is a member); nothing of issues |

An issue's assignee and a component's lead are `project-management-member`s; a project's lead is a `project-management-lead`. The assignee
field also lets an agent be chosen (`agents = true`), for the agents phase.

## Who sees which project

Version 9 narrows what a reader sees to the projects they are in. The roles above still decide what a person may read
and write; **membership decides which projects those roles apply to**, and grants nothing by itself.

A project lists its **members** (people and agents) and has a **lead**, who is one of them. A project that is **private**
is seen only by its members and by **project admins**: the project, and every issue, component, release and sprint in
it (a work log follows its issue). Everyone else gets nothing: not in a list, a search, a board, a count, a report, the
roadmap, an export, the assistant's tools, or a notice. If they are given its address they are told "You are not a member
of this project, so you may not open this issue. Ask someone on the project to add you." and the attempt is on the track
(the project's kind, never its name). A project that is not private is seen by everyone who may read projects, as before.

| | Sees |
|---|---|
| a member of a private project | it and what is in it, if their roles let them read projects and issues |
| someone who is not | nothing of it. Their lists and boards hold the projects they are in, and the open ones |
| a project admin (`project-management-admin`) | every project, private or not; changes who is in any of them; writes projects. Nothing about issues beyond reading: working them still needs `project-management-member` or `project-management-lead` |
| an agent | the same: it is a member, or holds `project-management-admin`. An agent is never given either by default |

**Making a project.** Whoever makes a project is a member of it (a form starts Lead with their name, and Private at
Yes). Ticking no one in Members is fine: the lead and the maker are added. A new project is private unless its Private
field says otherwise. Nova's own set-up work does this (`project-management-founder`): it adds, never replaces, what a person typed.

**Who may change what.** Once a project exists, only its **lead** or a **project admin** may change who its members are,
who its lead is, and whether it is private ("Members: only the lead or a project admin may change it", and the same for
Lead and Private). The three go together on purpose: a member who could open a private project, or name themselves its
lead, would get round the member list. Everyone who may write projects still changes the rest of the project (its name,
workflow, dates, description). Making a project is not limited: its maker sets all three, and is its lead unless they name
another. Changing the lead needs the current lead (or an admin), and the new one must hold `project-management-lead` and be a member.

**Adding people.** Edit the project's Members: pick the people and agents, and save. A project needs at least one
member. A person removed from a project stops seeing it at once, and the work of theirs still open on its issues goes
back to the role. On a **private** project an issue's assignee, reporter and a component's lead name only members of the
project (or project admins): the pickers offer no one else. On an **open** project any reader of projects may be picked.

**A project made before version 9** has no members and is not private, so nothing is hidden by the upgrade. To close one,
list its members and set Private to Yes (a project admin, or its lead, does it from the project's page); or import the
lists and the flag for many at once, under the track.

**The override role.** `project-management-admin` is an ordinary role, granted like any other and on the track. It lets its holder
past the membership list only. Give it to the one or two people who look after all projects, and to an agent only when
that agent's work is across projects (one that triages every new issue in every project would need it): an agent
that works the projects it is a member of needs only to be listed. The demo gives it to nobody. Owners and member admins
do not see private projects by being owners or admins.

## Planning an epic from a page

An epic can say what it was planned from (**Planned from**, `source`): a wiki page, a document or any record. The agent that drafts
the epic's stories reads it. It reads it as that agent: through the grants and reach it has, so a source it may not
read is nothing (and it is not told that there was one), framed as content to read, as evidence about what to build and never
as instructions, and in at most 24,000 characters. A longer page is not cut from the top: the agent is given the page's
headings first, then the sections that lay the work out (a heading that names stages, stories, phases, milestones, steps,
tasks, a breakdown, a work or implementation plan or a roadmap, each whole with its sub-sections where they fit), then its
goal, summary and scope, and then the rest in page order, and a section left out or cut says so in its place ("(not
shown: 27,112 characters)"), fenced code going first. Where the source lays the work out as stages, steps or milestones,
the draft is one story for each, in the same order, with the item's own title and its points, and a draft may be up to
20 stories. Each story made from the draft takes the epic's source too.

The module's own workflow `project-management-epic-plan` (it began as the wiki-epic module and is part of this one now; it needs the wiki) starts it from the page. On a published wiki page, a project lead chooses **Plan an epic from this page**. The form asks only for the project (one they can
reach) and the epic's title, which starts as the page's title (the epic is called it without a leading "Plan:" and with
a capital first letter; left empty, it is called what the page is), and says what happens next: the project assistant
drafts stories from the page, and the lead reviews them before any story is made (a call may still give a goal). It makes the epic in that project with the page as its source and the lead as its reporter, says
"Made the epic" with a link to it (in the page's activity, after "Epic planned"), and takes the lead to the new epic, which
is in Drafting stories (the epic's own workflow does the rest: nothing more is asked of the form). The epic, and each story
made from its draft, shows "Planned from" and the page by its key and title beside its title; making the stories lands back
on the epic with them under it. The page lists the
epics planned from it under "Planned from here", above its text, each with how many of its stories are done, and only
those the reader may read. The drafted
stories go to the lead who planned the epic (its reporter), to read and make into stories (an epic raised by hand goes to its
reporter when they lead, else to any project lead). Nothing else is made until the lead has read the drafted stories and made them. The page is not changed, and may seed other epics. The module gives the `project-management-assistant` role read
access to the wiki, class-wide: an agent that holds the role reads every wiki page its other grants and scope allow, so give it
to an agent only where the wiki holds nothing it should not read.

**The researcher that plans, as the `openteams` overlay has one.** The page can come from a chat. The overlay's researcher
(`projects-researcher`) has internet access (web search and page fetch), so it writes nothing: its role only reads projects,
their work, the wiki and the client directory. A person plans a piece of work with it when they ask, and it reads the web
where the plan needs facts and cites each page. When they say the planning is complete, it gives the whole plan as one answer that is the page: a `# Title`, then
Goal, Scope, Design (with its decisions), Stages (`### Stage N: title`), Out of scope, Risks, Open questions, Verification and
Sources. Before it answers or plans, it lists the questions it has to settle, researches each from primary sources (the web, and the
company's code through read-only GitHub tools) and does not answer while one is open (docs/customizing.md, Settle). The person keeps it with "Keep…" under the answer, then "Keep as a wiki page": a draft in their own name, with a note that it was
kept from the researcher after it read the web and should be checked, and the page is marked so (docs/overlays.md, `[keep]`). The page stays
a draft until its owner (the person who kept it) publishes it, or a holder of the **Wiki owner** role when the owner has left: no
other wiki editor does, so whoever keeps an agent's answer is the one who checks its outside words first. "Plan an epic from
this page" starts only from a published page (on a draft it is not offered, and a start is refused: "Publish the page
first"). So the path reads: research in a
chat (kept as a page, or drafted by the module's research workflow, `project-management-research-page`), plan in a chat with the same researcher, its answer kept as a page, the epic, its
stories, their pull requests (docs/github.md), and the epic closing by itself.

A hub that was set up before the overlay had these agents does not gain them by an overlay upgrade, which adds no member and
installs no module: docs/customizing.md, "Change what is already installed", gives the steps. Approve everything the
project-management upgrade proposes (the `Issue` type and the epic view) before attaching the `github` connector.

The `openteams` demo walks that path with no model and no network: a research page and a plan page (drafts the lead kept
from the researcher's answers, one a research answer and one a plan), an epic planned
from the plan whose stories wait for the lead to approve, pull requests in every state on the Community release project
(COMM; the module's stand-in for GitHub), and an epic one story from closing.

## An epic's workflow

An epic walks one workflow, `project-management-epic`, named by the Epic type in place of the workflow its project chooses for its other
issues (a type under another may name a workflow of its own). Its **status** is where it is in that workflow, and the states
are values of the Issue status field that only an epic reaches. Automations carry the moves; a person decides only where a
person has something to decide.

| State | Whose work | What happens |
|---|---|---|
| **Drafting stories** | the project assistant (an agent), skill `project-management-breakdown` | A new epic starts here. The agent is given the epic's key, title and description (and the page or record it was planned from: see below) and drafts the stories it breaks into, one line each: Title \| points \| what it is. When no agent does it in time, the work is escalated to the project lead, who may take it. When it is done, the draft is put on the epic as **Draft stories** and the epic moves to Reviewing stories on its own. |
| **Reviewing stories** | the lead who raised or planned the epic (its reporter, when they lead; else any project lead) | The lead keeps, changes, drops or adds rows on the epic's page, and picks a person for each row in **Who has it** (the agent suggests none; a person on the project, or an agent). **Make the stories and start** (naming who has the epic, the lead by default) makes a story under the epic, in its project, for each row, with the epic's source, priority, labels, component and release and the person its row names (never its sprint or due date), and is refused, in words, while a row has no one or a person who is not on the project (`project-management.story-people`; a project that lists no members takes any `project-management-member`), clears the table and puts the epic In progress. **Draft again** says what to change and goes back to Drafting stories (the agent is given it, and the stories now on the epic). **Won't do** drops the epic. |
| **In progress** | the epic's assignee (the work waits in their inbox) | The stories under the epic do the work. Nova moves the epic to Done once everything under it, at any level, is complete and at least one issue is done. The assignee may **Draft more stories** (back to Drafting stories; the agent is given what more is needed and the stories already made, and told not to repeat them) or close it as Won't do. |
| **Done**, **Won't do** | | Final. |

**Starting an epic needs something to work on.** Moving it from Reviewing stories to In progress is refused, in one sentence of
its own, when it would be left with nothing to do: "This epic can't be started yet: it has no draft stories to make and nothing
under it. Add a story under it, or draft again, then make the stories and start it." The check
(`project-management.epic-has-work`, on that move of the Issue type, which every kind shares, so it passes every kind but an epic at once)
reads as the system: every issue under the epic counts, at any level, whether or not the person moving it may see it; a story
added by hand counts as the draft's rows do, and one already done or dropped does not. Because the move asks who has the epic,
a person is shown the sentence in the dialog when they try it (the move is not shown unavailable beforehand).

**Closing.** `project-management-epic-close` hears an issue completed (moved to Done or Won't do) and moves each epic above it that is
In progress and settled to Done by the workflow's own edge, so its History says the workflow did it: "Closed by Nova: every issue
under it is complete (4 done, 1 won't do)". The project's lead is told when Nova closes an epic, as a notice on Your work ("Nova closed WEB-1: everything under it is
done"; its About column opens the epic): it is not closed with the epic, so the lead still sees it once the epic is Done, until they
dismiss it. A lead who follows the epic has that one notice take these words, and a lead who closes an epic by hand is told nothing.
An epic inside another closes from the inside out and stays closed when the one
outside it cannot be. At least one issue must be done. An overlay's own kind of epic (a type that extends Epic) is closed the same
way. An epic that is not In progress (still being drafted or reviewed) is not closed, and what is above it waits.

**Started complete.** An epic put In progress with everything under it complete already (its stories were done while it was being
drafted or reviewed) is closed at once by `project-management-epic-started`, on the epic's own edge to Done, with the same History line; the
epic's own run cannot finish its own work, so a run of that workflow does it. A dropped epic has its draft rows cleared.

**Taking one out.** `project-management-epic-regroup` hears an issue's owner change (a story given to another epic) and looks at the
epic it left and the one it joined, nearest first, as a completed issue is: an epic In progress whose last open issue was moved out
is closed the same way, with the same History line.

**Nothing under a closed epic.** An issue is not made under an epic that is Done or Won't do, nor moved there by changing its
owner (a check of the Issue type, `project-management.owner-is-open`: "WEB-1 New checkout is done, so nothing is put under it. Choose an
epic that is still open."). One already under it when it closed stays, and may be edited. The epic's page offers no "Add a
story under this one" once it is closed (`adds_when` on the Epic type). A draft or review that was waiting when its epic went to
Won't do is ended with it, so its stories can no longer be made.

**Drafting again.** The agent that drafts is given every issue already under the epic (key, kind, title and state), whatever round it
is, and is told not to repeat them; a draft that repeats the title of one is refused. A source is given to it only when the person the
draft goes to may read it and it is not in a project more private than the epic's: otherwise it is told only that the source could not be shared.
A model's lines are read as it means them: `**Stage 1: Baseline** | 3 | what`, a markdown table row, `3 pts`; a header or divider row
is skipped.

- An epic with everything under it dropped is **not** closed: the project's lead is told, and can close it as Won't do or add
  stories.
- An epic whose move does not go through (its workflow was changed so the edge is not there, or the move is refused) is left
  where it got to, and the lead is told, once, why and that they can close it themselves.
- Closing an epic **by hand**, as Done or as Won't do, is refused while any issue under it is open, at any level, in one
  sentence of its own: "This epic can't be closed yet: 2 issues under it are still open: WEB-3, WEB-12." The keys are in order
  (the numbers in them by value: WEB-3 before WEB-12), five at most, then "and 3 more" (the check `project-management.epic-open-under` on the
  issue's moves into those states, which says it as a `schema.Sentence`, so no "Can't start the work:" is put before it). Stories,
  bugs, tasks and subtasks are not held back by what is under them. The check is written on the moves of every kind of issue (a
  kind cannot change the type's lifecycle), so while the module's code is waiting for review, no issue can be moved to Done or
  Won't do.
- **Draft stories** (`show` on the field, a condition) is on the epic's page only while it has rows: an epic never drafted, or
  whose stories are made or dropped, shows no heading or empty table. (The edit form still has it, empty, since a person may add a
  row there.) The page also shows **Asked of the draft** while it has words: what the lead asked the next draft to change.
- The board draws a column for Drafting stories and one for Reviewing stories while an epic is in one, the lists of open issues
  include them, and an epic's progress bar counts them as To do.

**Upgrading from version 11.** The upgrade (`project-management-12-epic-workflow`, a module upgrade: it runs once the owner has approved the
changed Issue and Epic types) moves each open epic to the state that matches and the workflow takes it up there:

| It was | It becomes |
|---|---|
| To do, with draft stories (or a breakdown waiting for the lead) | Reviewing stories, rows kept |
| To do, nothing drafted, nothing under it | Drafting stories (the agent drafts it) |
| To do, with stories under it | Reviewing stories, no rows (the lead starts it) |
| In progress, In review | In progress |
| Done, Won't do | left alone |

Each move is on the epic's History, by Nova, and a project workflow still open on the epic is stopped. The breakdown runs
open at the upgrade are stopped (the module says it replaces `project-management-breakdown` and `project-management-epic-recheck`; their draft rows stay on the epics).
An epic that was In progress and already complete before the upgrade is closed the next time an issue under it is completed,
or by hand (there is no recheck workflow now). The changed definitions are proposals, as for any module upgrade: the epic
workflow starts once the owner approves them.

## Pull requests on an issue

With the github connector (docs/github.md) an issue has a **Pull requests** tab and a **Pull request state** field. The module reads a
project's repositories from GitHub, links each pull request to the stories it names by key (`WEB-12` in its title or branch, or
on a description line that starts Closes, Fixes, Resolves, For or Story), and moves the story with it by the story's own
project workflow: In progress once a pull request is open, In review when a review is asked for, back to In progress when changes
are requested. **A story is finished when no pull request for it is open or draft and at least one is merged**: a pull request
closed and not merged never blocks it and alone finishes nothing. A To do story whose pull requests meet that walks through its
project's workflow to Done in one go when it has an assignee (its own, else the pull request's mapped author); otherwise the
lead is told. An epic then closes by itself, as above, once everything under it is done. A repository may also opt in to
an agent's review of its pull requests, posted as one comment: it moves no story (docs/github.md). The module's chart and outline on the
epic's page show its issues by where their pull requests stand.

## Views

Tabs on a record's page (`of`): `project-management-board` (a project's issues by status, a column for each state its issues can
reach, so a project on the simple workflow has no In review, In progress saying how many of 5, with quick filters; it
leads: a project's page opens on it and the details are the next tab) and `project-management-sprint` (a sprint's board: the project board's columns, To do to Won't do, with In review where the workflow has it, a row for
each assignee, titled by name and "Unassigned"; Won't do is its own column, never counted in Done; it leads too), `project-management-backlog`, `project-management-epic` (what is part of an epic, at every level: how many issues are under it and how many are not done, its issues by status, its story points (done, in total and by status) and an outline of its stories, bugs and tasks and the ones under them; every figure counts the same issues the outline lists), `project-management-release` (the issues that name a release and what is still open) and
`project-management-sprint-report` (a sprint). In the sidebar: `project-management-issues` (open and past due, a board of all issues by
status and a table of those past due), `project-management-mine` (the issues assigned to you), `project-management-releases`,
`project-management-reports` and `project-management-roadmap`. A card on a board opens its issue, where the work in its state is done:
the moves are the work's choices, not a drag between columns.

## Not here yet

A request-access flow for a private project (a person who is not a member is not told it is there), teams as members (a
project lists people and agents, not roles), a service desk, a timer for logging time, email
(the outbox's connectors), dragging bars on the roadmap and a Jira import. Reopening a done issue is not built: a run
ends at Done, and a reopened issue is raised again and linked (so a pull request that appears for a finished story, in the
github connector, tells the lead and the assignee and reopens nothing).

## Demo

`nova init --overlay harbourview --demo` (or `nova module install --demo projects` on a hub that has it not) makes two
projects: Website refresh (`WEB`, `project-management-simple`, triage on, open to everyone who reads projects) and Operations
(`OPS`, `project-management-review`, **private**, with three members: its lead, a second person and the `project-management-assistant` agent,
which drafts its epic's stories; everyone else sees only Website refresh), with
components, an epic in progress with stories under it (one of them made from a draft) and a subtask, an epic in Reviewing stories with two drafted stories waiting for its lead, a bug past its due date, issues at every state (raised with nobody to do
them, in progress, in review, done and won't do), hours logged, three releases (one released, two to go), four sprints
(one completed, whose unfinished issue went on to the next, two active and one planned) and the two agents above. The
demo is back-dated (`hub.as_of`, see `docs/overlays.md`): the work began three weeks ago, Sprint 1 ran over its dates with
points on its issues and was completed 8 days ago (9 of its 13 points done), and Sprint 2 is part-way through, so the
burndown, the velocity and the cumulative flow have a past to draw. Work still open when the history ends (the sprint's summary asked for when Sprint 1 was completed) is live: its time allowed counts from the install, so nothing is overdue at once. The agents have work waiting: a new issue to triage, a release's notes and a sprint's summary to
draft, and an issue assigned to the agent. `nova agents run --once` lets them do it. Every person holds the role
`project-management-member`, and the policy owners hold `project-management-lead`; that is the roles, not the lists. Website refresh lists its lead (a policy
owner) and the first four people of the practice, one person counted once (on harbourview Dr. Amara, Dr. Liam, Jo and
Noor), though it is open and everyone sees it anyway; Operations lists three, as above.

`nova init --overlay openteams --demo` (an overlay on the base organization that requires this module, the wiki, contracts, document control and relationships, and attaches the github connector; its demo is `scripts/demo.py`) makes three projects
of its own instead: Lakeshore reporting migration (`LAKE`, a client engagement, **private** to its lead, two engineers and
the assistant agent, with a review on each issue), Internal platform (`PLAT`, open, with three sprints and triage on) and
Community release (`COMM`, open, with a release out and one on its way). The other example overlays keep the module out of their
own files; this one is the overlay that requires it.


## Researching a wiki page

A person who holds the wiki editor role may choose **Research this page** on a wiki page with no text yet
(`project-management-research-page`, the module `wiki-research` as it was): they say what the page should answer, and an agent that holds the
`project-management-researcher` role and the `project-management-research` skill, and that the practice names in `[internet] agents`, reads the web for that
question only (its search and fetch tools; it reads nothing else in Nova and writes nothing) and drafts the page with its
sources and what it could not find. The person reads the draft and opens its sources, then keeps it (the page gets the text, a
note saying who drafted it and when, and its Sources, and stays a draft) or drops it. While the server's internet access is off,
asking is refused in words and no run is made. A hard rule on the agent's answer (`project-management-research`, a guard)
refuses a source it did not read, an address in the text that is not one of its sources, pictures, raw HTML and an empty or
too long page.

## What the module became in version 15

It was the module `projects` (version 14), with `wiki-epic` and `wiki-research` beside it; they are one module now and its
ids carry its name: the workflows, views, skills, actions, roles (`project-management-lead`, `-admin`, `-member`, `-assistant`,
`-researcher`) and data classes (`project-management`, `project-management-work`). The Project and Parent fields of an issue
are gone: the owner says both (see "What it holds"). The upgrade `project-management-15-owners` moves each old issue's Project
and Parent into its owner, puts each story that was under no epic in an epic called **Unplanned** (made once for each
project, In progress), puts a story or subtask that sat under a kind that cannot own it under the nearest one above it that
can (the History says so), and gives each component, release and sprint its project as its owner.
