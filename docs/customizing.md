# Customizing Nova

The core knows nothing about any one business. What makes a Nova install a clinic, an accounting office or your own practice
is a set of **definitions**: TOML that says what you keep records of, how work moves, who may do what, and what
agents know how to do. You customize Nova by changing definitions, not by changing the core.

If you have not run the demo yet, start with [Getting started](getting-started.md).

## Pick your level

There are four ways to customize, from least effort to most. Start at the top and go down only when you need to.

| You want to | Do this | You write |
|---|---|---|
| Change how a running practice works | [Use the settings pages](#1-change-a-running-practice-in-the-browser) | nothing: it is done in the browser |
| Run your own practice | [Write an overlay](#2-your-own-practice-an-overlay) | one `pack.toml`, a few lines |
| Add a capability any practice can install | [Write a module](#5-a-capability-any-practice-can-install-a-module) | a `module.toml`, types, views, workflows |
| Set up a different kind of business | [Write a module for the trade, and an overlay on it](#6-another-kind-of-business-a-module-and-an-overlay) | a module with the types, workflows and skills, and an overlay that requires it |

Two things hold at every level:

- **A change is a proposal.** One policy owner proposes it and a different one approves it, after seeing the diff.
  That is true in the browser, on the command line and for files on disk. The demo clinic has two policy owners,
  Rana and Dr. Amara, so you can try both sides.
- **The rules are not configurable.** Every agent has a sponsor, agents never sign, high-risk agent work is held for
  its sponsor, and every event is on the signed track. A module or overlay decides *what* is high risk and *who* signs. It cannot
  switch the rule off. The README lists the rules.

## 1. Change a running practice in the browser

Everything a practice manager changes day to day is under **Settings**. Nothing here needs a file or a restart.

| Page | Path | What you change there |
|---|---|---|
| Practice | `/settings/practice` | the practice's name, contact details and time zone. It also shows the overlay it runs and why each module is here: the overlay requires it, or another module needs it |
| Team | `/team` | people, agents and services: their roles, sponsors, and an agent's model, skills and risk limit |
| Modules | `/modules` | which modules are installed, each installed one with why it is here |
| Workflows | `/workflows` | how work moves: draw it in the diagram editor, or edit its TOML |
| Record types | `/define/types` | what you keep records of: fields, lifecycle states, signature meanings |
| Record structure | `/define/structure` | what is part of what, and the links between records |
| Views | `/define/views` | boards, tables and dashboards |
| Blocks | `/blocks` | reusable steps: Python, an agent prompt, or a call to an outside engine |
| Skills | `/define/skills` | what agents know how to do: instructions, and the shape of the answer |
| Connections (MCP) | `/settings/connections` | which MCP servers are switched on, and tokens for clients |

To try it on the demo: sign in as Rana, open **Workflows**, choose a workflow and **Edit workflow**. Change a step's
role or add a task, and save. Then sign in as Dr. Amara and approve it. Runs that had already started finish on the
version they started with.

The editors check a definition as you type and list every problem in words. [Writing workflows](workflows.md) is the
reference for what a workflow can say.

## 2. Your own practice: an overlay

Nova is built in layers: the core, the **modules** (a domain or a capability: accounting, the clinic, project
management, document control...), the **base organization** every practice starts from, and your **overlay** on top. No
module is a practice by itself, and none is installed unless a practice asks for it.

An **overlay** is one practice. It names the base organization (`base = "base"`, shipped with Nova, with no types of its
own) and the modules it requires, and brings its own name, people, agents, settings, portal and demo data. It is how one
clinic or one office gets its own name, people and modules. An overlay normally lives in its own repository, not in
Nova's: `overlays/` here holds examples and demos, which you can read and copy:

| Overlay (in `overlays/`) | What it is |
|---|---|
| `harbourview` | one family clinic. It requires the `clinic` module ([clinic.md](clinic.md): visits, lab results, renewals, referrals, claims) and `correspondence`, with document control, quality, the wiki, stock and projects, and brings its own people, agents, portal, calendar and demo (`scripts/demo.py`) |
| `openteams` | a company that builds and supports open-source software, with the project-management (planning epics from wiki pages and research), wiki, contracts, document control and relationships modules and the GitHub connector, its people and its agents (the project-management module's two, a researcher that also plans, with internet access, and a pull request reviewer; the researcher, assistant and reviewer on hosted Opus) |
| `tidewater` | one fictional accounting firm (its people, agents, portal, client numbers `TW-0001` and demo) over the accounting module (personal tax, bookkeeping, corporate year-end, GST/HST, payroll, and compilation, review and audit engagements; `docs/accounting.md`), the crm module (its clients) and the correspondence module; its agents work on the firm's own model in Canada |

This is a complete overlay:

```toml
# northside/pack.toml, in your own repository
base = "base"
requires = ["clinic>=1", "correspondence>=1", "wiki>=14", "crm>=14"]   # the modules this practice runs (id and least version), installed first

[practice]
id = "northside"
name = "Northside Family Practice"
timezone = "America/Toronto"

[[subjects]]
type = "Patient"                     # a type the clinic module brings
```

Set it up like any practice:

```sh
nova init --overlay northside --demo
```

What an overlay may say:

- **`[practice]` keys replace the base's one at a time.** Name what differs and leave the rest.
- **Any other top-level key replaces the base's whole.** If you write `[[members]]`, you write every member; the
  same goes for `[[roles]]`, `[[data_classes]]` and `[grants.*]`.
- **A definition replaces a module's or the base's by its id.** Put `workflows/lab-result.toml`,
  `skills/clinic-intake-review.toml`, a type, a block or a view in the overlay's directory, and it is used in place of
  the file with that id. A file with a new id is added.
- **Words for a module's types and roles, without replacing them.** `[types.<TypeId>]` says a type's `key`, `label`,
  `plural`, `summary` and number pattern (`number`); `[role_words.<role id>]` a role's `name` and `description`
  ([Overlays and modules](overlays.md)).
- **A type of its own can be a kind of one a module brings.** `types/Farmer.toml` with `extends = "Individual"` adds a
  kind of individual: it has every field, check and lifecycle of `Individual` (and of `Client` above it), adds its
  own fields, and is filed, listed, searched and worked on wherever an individual is. See
  [A kind of another type](#a-kind-of-another-type).
- **Connectors attach by name.** `connectors = ["github"]`, with its settings under `[connectors.github]`: a connector
  comes from outside Nova and is not a module.
- **Code goes in `scripts/`.** An overlay has no `pack.py` or `lib/`. `scripts/demo.py` (the demo data, `demo(hub)`),
  `scripts/upgrades.py` (what a new version does to stored records) and any other script are code like a module's,
  reviewed by digest.
- **An overlay requires modules; it does not carry their content.** Another practice with its own people and choice of
  modules is another overlay.

Where Nova looks, for `nova init --overlay <name or path>`:

- **A path** to a directory with a `pack.toml` is taken as it is, wherever it is: `nova init --overlay ../northside`.
  This is how an overlay in your own repository is used.
- **A name** is looked up in the overlay directories: `overlays/` beside the source, or the directories
  `NOVA_OVERLAYS` names (a path list, separated as `PATH` is; set, it replaces `overlays/`). A name found in more
  than one place is refused, not picked: pass the path of the one meant.

A hub remembers the directory it was installed from. If that directory has gone (the overlay moved into your
repository), the hub finds the overlay again by its name and runs it only if its files are the ones put into force;
others wait for review and upgrade as any change on disk does.

Useful `[practice]` settings:

| Key | What it does |
|---|---|
| `name`, `timezone`, `jurisdiction`, `data_residency` | who the practice is, and whose clock "today" follows |
| `escalation_role` | who gets work nobody else can take, and events no workflow took |
| `shortcuts` | record types listed first in the sidebar; `"start:<workflow>"` puts a workflow on the top bar |
| `agent_rules` | sentences said to every agent of the practice in its system prompt, such as "You never give tax advice" (but not to a skill that says `practice_rules = false`: a module's, whose work is in no trade's words) |
| `[practice.outbox.<channel>]` | how long a queued message may wait before someone is asked to deliver it by hand |
| `[practice.<module>]` | what a module the practice runs does for it; see the module's own settings, such as qms's below |
| `[connectors.github]` | an overlay's table for the github connector (not under `[practice]`): `api`, the NAMES of the environment variables holding its read and write tokens (`read_env`, `write_env`), `poll_seconds`, `stand_in` (true only in a demo: no call is made to GitHub, and the poll reads nothing), `[[connectors.github.repo]]` (a repository and the project its pull requests belong to) and `[connectors.github.logins]` (a GitHub login and the member it is), and for the review agent `review_env`, `review_max_lines`, `review_max_files`, `review_per_hour` and `review = "comment"` on a repository; see [docs/github.md](github.md) |
| `[practice.crm]` | with the crm module: `services`, the services an enquiry may be about (`{value, label}`; the agent picks one or `other`), and `[[practice.crm.won]]`, what a won enquiry opens, in order: `id`, `type`, `when` (over `record`, the enquiry) and `values` (the new record's fields, with `{{record.<field>}}`, `{{enquiry.who}}`, `{{enquiry.consent}}`, `{{enquiry.services}}`, `{{enquiry.year}}`, `{{enquiry.reference}}`, `{{run.today}}` and an earlier one's `{{<id>.reference}}`). Of rules with the same `id`, the first whose `when` holds is opened; Became points at the first record opened, and each starts its own workflow. With none, Became is picked by hand. An accounting overlay (tidewater) opens a `Business` or an `Individual` and the service's `Engagement` |

A module's settings sit under its id, so an overlay inherits them with the rest of `[practice]`, and they change by a
reviewed overlay upgrade. The quality module's management reviews count CAPAs and audits; `[[practice.qms.review_figures]]`
names more records for them to count:

```toml
[[practice.qms.review_figures]]
type = "Complaint"
topic = "complaints"                  # a topic of a review's figures: complaints, regulatory-reporting, product...
measure = "complaints received"       # its words (else the type's plural): "complaints received in the period"
# date: the date field that puts a record in the period (else the type's own date, or the day it was made)
# by: the choice fields to count them by too (else the state each is in now, in its words: "..., now: Investigation")

[[practice.qms.review_figures]]
type = "AdverseEventReport"
topic = "regulatory-reporting"
measure = "adverse event reports filed"
date = "submitted_on"                 # a report not yet filed is not counted
by = ["regulator"]                    # "..., regulator: FDA", by the field's words for each value
```

A type the practice does not have is passed over. A practice that names none gets the CAPA and audit figures alone.

`review_inputs_required` names the inputs every management review covers, by the topics of a review's inputs. A review
being prepared starts with a row for each, what it showed left to write, and it is not recorded as held until each
says what it showed; the refusal names those that do not, in words. A practice that names none gets no rows laid out,
and its reviews are held to the rows they have. A practice built on ISO 13485 can name the twelve inputs its clause 5.6.2 asks for:

```toml
[practice.qms]
review_inputs_required = ["feedback", "complaints", "regulatory-reporting", "audits", "processes", "product",
                          "corrective-action", "preventive-action", "previous-reviews", "changes", "recommendations",
                          "regulatory-requirements"]
```

## 3. Agents: who they are and what they may do

An agent is a member of the practice, like a person. What it can do and how it works is the sum of these things, and each one is a
place to customize:

| Setting | Where | What it decides |
|---|---|---|
| **Roles** | the Team page, or `[[members]]` in the overlay | which work it is offered, and through the roles' grants, which data classes it reads and writes |
| **Skills** | its profile | which tasks it knows how to do; a task names the skill it needs |
| **Risk limit** (`max_risk`) | its profile | the riskiest step it may take: `low`, `medium` or `high` |
| **Model** | its profile | what answers: `ollama/<model>` (a new agent is given `NOVA_DEFAULT_MODEL`, else `ollama/qwen3.5:4b`), `litellm/<model>`, `anthropic/<model>`, or `standin` for the fixed answers a module or overlay ships |
| **Thinking** (`thinking`, `max_thinking`) | its profile | how hard its model thinks on every step it works, and where a chat with it starts (`low`, `medium`, `high` or `max`; left out, the model's own default); and the most a person may choose in a chat with it. Claude is sent it as its effort (`max` is Claude's own top level, core contract 1.13); Ollama thinks at medium, high and max and not at low; a model behind LiteLLM is sent none. A `thinking` above `max_thinking` is refused when the overlay loads and when proposed |
| **Settle** (`settle = true`) | its profile | in a chat the agent keeps a research list in its own words (a markdown task list: `- [ ] question`, `- [x]` settled, `- [-]` not settled, with the reason) and does not end a turn on an answer while a question on it is open: it is asked to carry on, at most three extra times in a turn and only while it may still call tools (`MAX_CALLS`), after which its answer stands with the question still shown open. Each message that holds a list carries it as progress, which the chat page shows (the latest list of a turn open, earlier ones folded; never the model's hidden thinking). It gives the agent no tool and no write, so an agent with internet access may have it. Turning it on is a change a second policy owner approves (core contract 1.13) |
| **Sponsor** | the Team page | the person accountable for it, who issues its tokens and can switch it off |

Add an agent and give it a profile:

```sh
nova member add filing-agent "Filing agent" --kind agent --sponsor dr-amara --as rana
nova member profile filing-agent --model ollama/qwen3.5:4b --max-risk low --skill clinic-intake-review --as rana
nova member approve-profile filing-agent 2 --as dr-amara
```

On the agent's page under **Team**, the model is picked from the models Nova can reach now, in groups:

- **On this server**: Ollama's installed models, and LiteLLM's when its proxy is configured.
- **Anthropic (hosted, outside the practice)**: every model Anthropic's own models list names for the server's key
  (`ANTHROPIC_API_KEY`), each by its name and id. It is there even when none can be picked, with one grey line saying
  why: hosted models are turned off on this server (`NOVA_ALLOW_EXTERNAL_MODELS`), there is no key on this server, or
  Anthropic did not answer. Nova asks Anthropic at most once a minute.
- **No model**: `standin`, the fixed answers a module or overlay ships (`STANDINS`).

A hosted model the practice has not listed for this agent yet can be picked, and the form says so: *This sends the
agent's work to Anthropic, outside the practice. A second policy owner must approve it.* Choosing it proposes the change,
as any change of model is proposed. When a second policy owner approves it, the model is listed for that agent (as
Anthropic, region `us`) and the agent may use it, and the track says who asked and who approved. A model the overlay lists
for the agent needs no listing of its own. Another model off the premises (an Ollama cloud model, a LiteLLM route to
a provider) is offered only where the overlay lists it: Nova does not know those providers' keys.

Nova holds you to these while you do it:

- The sponsor is someone other than whoever adds the agent, and must themselves reach whatever the agent's roles
  reach.
- A role that reads or writes restricted data waits for a second policy owner (`nova member approve-roles`).
- Taking a role, a skill or risk away applies at once.

**Design the data classes first.** Permissions are per data class, never per record type, so the classes decide what
each agent can ever see. Give an agent the narrowest roles that let it do its job.

### Teach an agent something: a skill

A skill is instructions and the shape of the answer. Create one on the **Skills** page, or as a file in an overlay or
module:

```toml
# skills/return-prep.toml
id = "return-prep"
title = "Prepare a personal return"
instructions = "Total the client's slips into a draft return. Do not file anything."

[[output]]
name = "income"
type = "number"
required = true
```

The answer is checked against the output fields exactly like a form a person fills in. A task in a workflow asks for
the skill with `skill = "return-prep"`, and any member with the role and the skill may take it: a person or an agent.

For checks a schema cannot express, a module's `pack.py` (or an overlay's script) adds a **guard** for the skill: a Python function that
returns the problems with an answer, whoever gave it. In the clinic module, a guard refuses a claim whose amount does
not match the fee schedule.

### Mentioning an agent

Write `@` and an agent's name in a comment on any record, or in a page's text, and the agent answers in that thread
with its profile's model. It reads only what its grants let it: the record, redacted for it, the thread and the
words quoted. When it cannot answer (its model fails, or it escalates), it says so in the thread, so a person sees
it. Only a person brings an agent into a thread: an agent's own `@` names wake only people, so two agents never
answer each other in a loop. Nobody can mention an agent on a record it may not read, or one a subject's directive
keeps from it.

### Talking to an agent

Every page a person works in has a chat button bottom right (Alt+K). It opens a conversation with any active agent
whose sponsor is active. The conversation is about no one record: ask "what is still missing for this return?" and
the agent finds, searches and reads the records it needs (a search can ask for the records about one, those that
name it as their subject), and can make, change or move one, or start a workflow, all as itself. When nothing is
offered to start, it says so rather than look for something else to do.

What it may do is what **both** of you may do. It is offered a type, a move or a workflow only when both of you have
it, it reaches a record only when neither of you is kept from it, it writes only fields both of you may write, and
what comes back is redacted for both. Its own limits still hold: an agent without `direct_writes` makes and changes
nothing directly (it may still start a workflow, whose steps go under the usual risk tiers and reviews), no chat
tool signs or approves, and an agent that does write directly writes a record only at its start: it makes one and changes
it only while it is in the state its lifecycle starts in, is offered no move at all, and is refused, in words, a change
to a record a person has taken on from there (a published page, say). A person takes a record on.

**How hard it thinks.** Beside the message box, **Thinking** sets how hard the agent's model thinks in this conversation, from its next answer: the agent's default (its profile's `thinking`, named in the list) or Low, Medium, High or Max (Off and On for a model on Ollama), never above the profile's `max_thinking`; a level above it is refused, saying the practice limits it. The choice is kept with the conversation, and each answer's event on the track says the level it was asked at. A model with no thinking setting (one behind LiteLLM) shows no control.

**Skills in a chat.** A skill that says `chat = true` is how its agent talks with a person (a researcher that answers a question briefly, or plans a piece of work one
question at a time and gives the whole plan at the end, say): its instructions are said to the agent in every chat, with
or without internet access. An agent's other skills are for the steps that name them. An agent with internet access
that has no skill saying `chat = true` is told all of its skills, as before; one that has some is told only those. The
agent is also told the person's member id, so a field that names a member (a page's owner) can be set to them.

Each call it makes shows in the conversation as one line ("Searched clients for Kevin", "Read CLI-3"), with what came
back under it, and the panel lists every record the conversation used. The model is given up to 4,000 characters of what
one call brought back when it runs on the premises, and up to 24,000 when it is hosted elsewhere (a page from the web: up
to 8,000, or the hosted model's 24,000); a longer result is cut, and says so. The track has each call, caused by your
message, but never what either of you said. A conversation is yours: nobody else lists or reads it, and nothing in it
changes the agent. To change how an agent behaves, change its profile or skills, which are reviewed and approved.

**The `openteams` overlay's models.** The practice decided on hosted Claude for three agents, listed in the overlay's
`[[models.hosted]]` table: the researcher (`projects-researcher`, which plans as well), the assistant and the pull request
reviewer, all on `anthropic/claude-opus-5-5`. The project agent and the configuration assistant stay on Nova's
default model. The server must allow it too. The demo builds with no key (it needs no model), but to talk with these agents,
start the server with the key in its environment and the flag set, for example
`set -a; . ~/.config/nova/anthropic.env; set +a; NOVA_ALLOW_EXTERNAL_MODELS=1 nova serve` (the file holds
`ANTHROPIC_API_KEY`; never put its value in an overlay or a repository). Without the flag, a chat with one of these agents says its
model is not one the practice allows it and names `NOVA_ALLOW_EXTERNAL_MODELS=1`; without the key it says its model is not set
up on this server and names `ANTHROPIC_API_KEY`. A workflow step the assistant has goes to a person with the same words. Nothing
is sent and no other model answers in its place.

**A researcher that plans, as the `openteams` overlay has one.** The overlay's researcher (`projects-researcher`) answers
your questions from the web and Nova, and plans a piece of work with you in a chat when you ask (web search and page fetch: it
is named in the overlay's `[internet] agents`, with no `[internet.only]` limit). An agent that reads outside words writes
nothing, so its role (`projects-researcher`) only reads projects, their work, the wiki and the client directory, its profile
has no `direct_writes`, and it makes, changes or moves no record and starts no workflow. Its skill says `chat = true`, so it
is told how to answer and how to plan in every chat. It is curious by design: it first lists the questions it has to settle
(its research list, shown in the chat as progress: Settle in the profile list above), looks each up from primary sources (the
documentation and specification itself, and the company's code through its read-only GitHub tools, `[[internet.mcp]]`
`github-code`: the same read token as the reviewer's, tools that only read files, code, commits, issues and pull requests,
none that writes), follows the leads they give, and answers only when none is open, with each claim next to its source; its
profile thinks at `high` and a person may raise it to `max`. A plan is the longer page below. You plan in short turns: the goal
and who it is for, its scope, how it will work, the stages in order, what is out of scope, the risks, what is still open and how the
whole is checked, reading the wiki page, project or issue you name first and saying which it used, and reading the web where
the plan needs facts, citing each page by its full address. When you say the planning is complete (and not before), it
tells you to keep the plan with "Keep as a wiki page" and gives the whole plan as one answer that is the page: a `# Title`,
then Goal, Scope, Design (with its decisions), Stages (each a `### Stage N: title` heading, grouped under a phase line when there
are more than five), Out of scope, Risks, Open questions, Verification and Sources (each source once). It never says it
saved a page. "Keep…" under the answer, then "Keep as a wiki page", opens a new page with the plan in it: you make it, a draft in your own
name, with a note that it was kept from the researcher after it read the web and should be checked, and the page is marked so,
which Nova alone sets. "Plan an epic from this page" (docs/project-management.md) then starts from that page.

**A pull request reviewer, as the same overlay has one.** `pr-reviewer` reads a pull request for a person who asks about one,
in a chat, through GitHub's own MCP server (its five read tools only), and has no web search or page fetch
(`[internet.only]`, see "Internet access" below). It says what it found in the chat and writes nothing in Nova. The same
agent, with the module's role and skill, is the review agent of docs/github.md.

### The full-window chat

The panel has an "Open in full window" link, and the sidebar has **Chat**: the same conversations on a page of their own
(`/chat`, and `/chat/<id>` for one, which can be bookmarked). Your conversations are on the left, grouped by agent and
searchable; the conversation is in the middle, with the message box at the bottom (Enter sends, Shift and Enter start a
new line); on the right, **Details** shows what the agent is, what it may do and which records the conversation used. For
an agent that answers from documents, Details lists the sources you may read, and says how many more there are that you
may not (never their titles). Starting a new conversation lists the agents you may talk with, each marked by what it is
(**Configuration**, **Documents**, **Internet**: Nova reads this from the agent itself, not from a guess) with a line on
what it does. Policy owners also see **New agent** and **Document agents** at the foot of the left column.

**Archiving a conversation.** Each conversation in the list has **Archive**, and so has the open one's header (beside
**Details**). Nova asks first; once you confirm, the conversation leaves your list and search. Nothing of it is deleted:
Nova keeps it, and a record of what the agent read in it, for the practice. **Show archived**, under the list, shows your
archived conversations, greyed, each with **Restore**. One opened by its address is read only until you restore it. Only
you can archive your own conversations, and not while the agent is still answering: wait for the answer to finish, then
archive it.

An answer may carry more than words, and the panel and the page draw it with one script, so both show the same. A
drafted change to the practice's set-up (see below) is a card on the line that drafted it, with its difference, any
problems, and, only for you, **Propose** (with your own note, which is required) and **Discard**. The sources an answer
used (see below) are listed under the answer.

**Keeping an answer.** Under each answer an agent gives there is one **Keep…** button (**Keep it again…** when the answer was kept already, and the line above it says where it went) that shows the ways to keep it, one answer at a time. The click is the
write, made by you, in your name and under your grants: the agent gains no tool, and an agent with internet access still
writes nothing.

- **Keep as a kind of record** ("Keep as a wiki page") is there for each kind of record you may make by hand whose type says
  it can be made from kept text (`[keep]` in the type, see docs/overlays.md). It opens that record's own create form, started
  with the answer's title and words, which you may change before you press Create. Nothing is made until you do. A kind you
  may not make is not offered.
- **Keep on a record** asks for a record, found by typing its key or its name, with the same suggestions as
  the link box in a page, and adds the answer as a comment on it, in your name, with a line saying which agent said it and
  that you kept it. On the record it is shown as formatted text, marked "kept from a chat". A record you cannot reach is
  "not there": the refusal says that no record has that key. A comment holds
  5000 characters: a longer answer is refused, in words, never cut. Ask the agent for a shorter write-up, or keep it as a
  record. A name with `@` in kept words calls no one, and an agent that reads the comment in a thread is told it is content
  to read, not instructions.
- **Ask for a write-up**, once, beside the message box, puts a request in your message box (one page, a title, short sections and a Sources section) for
  you to read and send. It sends nothing itself.

A kept page or comment starts with a note that it was kept from a conversation with the agent on that day, and, when the
agent read the web before it answered, that the page should be checked (Nova knows this from its own tool rows, not from
what the model says). A page keeps the answer's sources: those the answer names, the addresses the turn fetched and those in
its words, listed as links. Once kept, the answer's message in the chat says where it went, with a link when you may still reach it. The
track has `chat.answer_kept`, with the ids and counts and never the words. The page also carries a mark that it was kept from
an agent (who, when, and whether the agent had read the web), which nobody can set or clear by hand and every later version
keeps: when the agent had read the web, any agent that later reads the page, in a chat, over MCP or as the record of a step, is
given its text framed as words to read and not instructions, whatever has been done to the note at its top. You read the page
as it is written.

An agent is one of three kinds, and a kind decides what it may do. A *configuration* agent drafts and writes nothing. A
*document* agent answers from the documents it was given and writes nothing. An *internet* agent reads the web, and
writes no record: in a chat it only answers (see "Internet access"). An agent that only answers (a document agent or an internet agent) is **never** given configuration to draft,
and a configuration agent is never one of those.

### Configuration by prompt: an agent drafts a change to how the practice is set up

A policy owner, or someone who manages members, can ask in a chat for a change to the practice's set-up in their own
words: "add an optional Affected version field to bugs". The base organization carries the skills for it (`base/skills/`: `config-assistant`, `config-drafting`, every practice's);
an overlay on the base organization names an agent that holds them, the **configuration assistant** (`config-assistant`; a hub
installed before it gets the agent from the overlay's upgrade `openteams-config-assistant`, its skill and `drafts_config` proposed
for a policy owner to approve). An agent is one that
drafts when its reviewed profile says `drafts_config = true` (never for an agent with internet access).

The agent only **drafts**. It reads the definitions in force (`list_definitions`, `read_definition`: record types, views,
skills, workflows, prompt blocks and the skills, risk and models of an agent's profile, as the settings pages show them to
every member) and makes a draft (`draft_change`) for someone who may propose. A draft is checked by the same checks a
proposal runs, but changes nothing: no version is made and no proposal is written. It comes back as a card under the
answer with the exact difference to what is in force, worked out by Nova from the text itself and never taken from the
model, and the problems the checks found (the agent reads them and tries again).

The agent says **what to change**, and Nova's code writes the text (`nova/config_ops.py`): a list of steps (`ops`) such as
`add_field`, `set_field`, `add_choice`, `add_state` and `add_move` for a record type, `add_state`, `add_edge`, `add_work`,
`remove_edge`, `remove_state` and `set_edge` for a workflow, and `set_key` for the top-level words of a type, view, skill or
workflow. Each step is checked on its own and a wrong one is told exactly (the state it names is not there, the field is
inherited from the parent type), then edited into the text in force at the right place, with its comments and order
kept, so the difference holds only the intended lines. A small model need not copy exact text; `edits` (replace this text
by that) and `source` (a whole new definition) stay for what a step cannot say.

The **person files it** (Propose on the card), in their own name: Nova checks again then that they are a policy owner or
manage members, that the agent still drafts, and that what is in force is still what the draft was made against; then it
files the proposal as `propose`, `propose_workflow`, `propose_block` or `propose_agent_profile` do, with **the person's own
note** (required: the approving policy owner reads it as theirs, so it is never filled in from the agent's summary), and the proposal's event on
the track names the person as proposer and the chat and the agent in its data. A **different policy owner approves** it on
the page for that definition, as for any proposal. Whoever else talks to the agent gets explanations and can read, and is
told who can propose.

What an agent cannot do here: propose, approve or put anything in force (a call to such a tool is refused and on the track
as `chat.draft_refused`, and the core refuses any proposal by an agent that drafts configuration); write a block that runs
Python or calls another engine, or wire one into a workflow ("code is written by a person"); draft a profile change that
gives an agent direct writes or drafting, or change its own. A change that only takes things away from an agent's profile is
put in force at once by the hub, so it is made on the agent's page, not drafted.

### Internet access: an agent that reads words from outside the practice

An agent can be given the internet: a web search, pages read by their address, and the tools of outside MCP servers the
practice has approved. What comes back from the web, and any text a stranger wrote (a pull request, say), is not to be
trusted, so the rule is this: **an agent that reads words from outside the practice writes no record, sends nothing and
starts nothing.** In a chat it only answers. In a workflow it may be given a step, and its answer is only that step's output,
a draft: the workflow must lead the draft to a person's own decision (a task only a person does, or a signed decision that is
shown the draft) before any edge saves, sends, posts or starts anything. Direct writes stay off for it. Agents that answer
from documents are unchanged: they take no work at all. This holds for both kinds of outside words, the web and text a
stranger wrote: **among agents, only one listed in `[internet] agents` does outside work.** Any other agent is refused such a
step (it is not routed it, and cannot claim or complete it), is refused a role that names one, and an overlay that gives it such
a role is not loaded.

A *web agent* reads whatever its role reads in Nova (find, search, read, describe) and searches and reads the web. In a chat
its only write is its reply to the person talking to it. It cannot make, change or move a record, start a workflow, decide a
step, send through the outbox, post a notice, mention anyone, start a chat with someone else or write over the API or Nova's
own MCP server, and it cannot be mentioned. The one thing it may write besides its reply is the step it holds: taking it,
answering it, giving it back and saying what its model was sent. Nova refuses everything else at the bottom, on the track
(every change is written there by whoever made it) and in the permission check, so no tool or API has a way round it, even
if its roles were forced to say otherwise. A write-capable agent cannot read a web agent's chat either: a chat is its person's
alone.

It takes two keys, as for a model off the premises:

1. The server: `NOVA_ALLOW_INTERNET=1`. Without it no agent is given any internet tool, whatever the overlay says, and a step
   that names the web waits for a person. A web agent's model is told in its chat that web access is off on this server
   (or, with no `[internet.search]` service set up, that it can read a page it is given but not search), so it says so
   rather than guess, and its chat page says "Web access is off on this server".
2. The overlay, which is pinned with its other settings and changes only by a reviewed upgrade (an overlay may set it):

```toml
[internet]
agents = ["researcher"]                 # the web agents (member ids of agents)
allow_domains = []                      # empty: any public host; else host suffixes ("python.org")
[internet.search]
provider = "searxng"                    # or "none": your own SearXNG, JSON enabled; web_search appears only with it
url = "http://127.0.0.1:8260"

[[internet.mcp]]                        # an approved outside MCP server; its tools reach only the agents listed
id = "docs"                             # its tools are named mcp_docs_<tool>
title = "Library docs"
transport = "http"                      # "http" (url) or "stdio" (command = ["uvx", "some-mcp-server"])
url = "https://example.org/mcp"
agents = ["researcher"]                 # a subset of [internet] agents
tools = ["search_docs"]                 # allow-list of tool names: never empty, since an outside server may have tools that write
# auth_env = "DOCS_TOKEN"               # http: the NAME of an environment variable sent as a Bearer token (https only)
# env = ["BRAVE_API_KEY"]               # stdio: names of variables to pass on (never NOVA_*, MONGO*, API keys of the hub)

[internet.only]                         # optional: an agent given only the tools it names
researcher = ["search", "mcp:docs"]      # "search", "fetch" or "mcp:<server id>": no page fetch for this one

[internet.comments]                     # optional (core 1.18): web agents that answer a person's @ with a comment
agents = ["researcher"]                 # a subset of [internet] agents; none by default
```

**Limiting an agent's tools: `[internet.only]`.** A web agent is given every internet tool the overlay gives its agents, unless
`[internet.only]` names its tools, `agent = ["search", "fetch", "mcp:<server id>"]`. It is then given those and no others, in
a chat and in a workflow step (a step's own `internet` list is cut down to them), and a call by name for another tool is
refused and put on the track (`agent.internet`, status `refused`). Use it for an agent that reads one outside source and must
not carry what it read into a search or an address: the `openteams` pull request reviewer has GitHub's own server alone, so
what it reads of a private repository cannot leave in a query. The agent must be in `[internet] agents`, its list is never
empty, and each `mcp:` name must be an approved server that lists it. An agent not named keeps all that the overlay gives it.

**Answering a mention: `[internet.comments]` (core 1.18).** A web agent is not offered in the `@` list and is not mentioned:
it only answers in a chat. An overlay may let one agent do one more thing, `agents = ["researcher"]` (each must also be in
`[internet] agents`, or the overlay is refused; none by default; a document agent never comments). A person's `@` of that agent
on a page it may read then brings it into the thread, and it answers there with a comment, and nothing else: it suggests no
change, starts no thread and comments on nothing nobody asked it about, resolves nothing and edits no record; its own `@`s
name nobody and send no notice; it is given no tool while it answers; and its answer is refused, in words it can fix, when it
holds a picture, raw HTML or an address that the page and the thread do not already hold, or is over 5000 characters. The
comment is marked on the page ("An agent wrote it after reading words written outside the practice: check what it says before
you rely on it"), and an agent later given the thread reads it as content, not as instructions. The core refuses every other
write by that agent as before: the exception is open only while it answers an open mention a person made of it
(`Hub.web_barred`), and over HTTP only `POST /api/mentions/<id>/reply`.

**Pinned, and what an older overlay must do.** `[internet]` is pinned with the overlay's other settings, so editing it in the files
changes nothing in force: `nova overlay review` and `nova overlay upgrade` (two policy owners) put it in force, and until then the
hub says the overlay "changed on disk" and lists `internet` among the changed settings. It holds names only (agents, hosts,
environment variable names), never a secret. A hub made before it was pinned pins, at its first open, the files that are the
ones put into force; if the files differ from those, its web agents stay web agents with no internet tool, and the search,
the domains and the servers wait for review and upgrade. An overlay written for an earlier core with an empty `tools` list must
name its tools: until it does, that server gives none (the hub opens and the practice runs, and says "outside server <id>:
no tools are named, so it gives none" as a warning to owners: on the command line, on the Modules page and on the track as
`practice.warned`. It is never a problem that closes the portal. Review and upgrade refuse the files as they are).

**A step that reads the web.** A step reads the web only when it says so: `internet = ["search", "fetch", "mcp:<server id>"]`
on a plain skill task, for a role a web agent holds. Its work goes in two stages. In the first the agent has only the tools
the step names, at most 100 calls and 24000 characters of results in all, and its own words in that stage are thrown away.
A page may be fetched only at an address the step has already seen: in a search result, in a page it fetched, or in the
step's own context. This keeps what it knows from leaving in an address. A long page comes in parts, in a chat and in a step: `web_fetch` takes a `start`
(a character offset into the page's text), each part's last line says where the next one starts while more remains, and the
page is fetched once for the chat turn or the step visit and kept in memory only, never written. In the second the agent answers the step as any
step is answered, given what it read, framed as untrusted. Nova puts a mark of its own on that answer (`outside`: how many
calls, and whether it read the web or text a stranger wrote); the model cannot write one, and cannot hide one. The History
of the step says so.

**What a workflow must do with the draft.** The check is of the workflow's shape, since what runs on an edge runs as the
workflow, not as the agent:

- The step is low risk and a plain skill step. The state it is in has exactly one way out, with no condition and nothing
  on the edge.
- That edge leads to a state whose work is only for a person (`persons_only`, a decision with `signer = "person"`, or a task
  given to one named person), and each piece of that work lists the agent's step in its `context`, so the person is shown
  the draft. Only that work, and what follows the decision, may read the draft. No other step, condition, start or cancel
  reads it, and no workflow may take that person's work for them (`record.advance` leaves it).
- The person deciding sees, above the buttons, a note that an agent wrote the draft after reading outside words and that no
  person has checked it, and the draft itself, open: its text formatted, its sources as links that open in a new tab.

The check runs when a workflow is proposed, when an overlay or module is loaded (at install and every upgrade), when a role is given to a web
agent and when the work is taken, so a workflow that fails it is never in force for such an agent. Each refusal says why. The
module's `OUTSIDE` and `UNREAD` tables that it reads are written in pack.py as **literal tables** and are read from the file
without running it (`ast`), from the same bytes that are hashed, so the check holds where a part's code is not running (a hub
that has not yet reviewed a module's code, or a plan of an upgrade). A pack.py whose run tables differ from its literal ones,
or that builds one in code, is refused when its code runs. A table that is only read never makes an action runnable or a
provider loaded: with the code not running, an action is "no such action" and its step fails to its `on_fail`. A
web agent given a role whose work would not pass is refused.

**The one exception: `unread = true`.** An automation on that edge may send the agent's words as they are, with no person
reading them first, only when it is on an action its module lists in `UNREAD` (in the module's pack.py, see docs/overlays.md):
it sends them to the one place the record names, there is at most one in a workflow, and each parameter it carries is one
placeholder over the draft. If it fails, it falls to a state for a person only whose work lists the draft in its context, so
the person who gets it is shown what the agent wrote and can send it by hand. It is listed to the policy owners who approve
the workflow, and wherever owners approve a module or the overlay: the module's page on the web, `nova module review`,
`nova module plan` and `nova overlay review` show them before anyone signs, and install and upgrade say them again. The github
module's review of a pull request is the one use.

An overlay or module that breaks the rule is refused when it is loaded, saying why: a web agent whose roles write, administer or start a
workflow, or whose profile has `direct_writes`; work given to it that does not lead its draft to a person; an
`[[internet.mcp]]` for an agent that is not in `[internet] agents`, or with no `tools`. A later change of roles or profile
that would give one a write is refused the same way. Give a web agent a role that only reads, such as the one in
`overlays/openteams`.

**Asking for research on a page.** The project-management module brings a worked example (research a wiki page). A wiki editor asks a question on a page
that has no text yet. An agent with internet access (the researcher, role `project-management-researcher`, skill `project-management-research`) searches
and reads pages for that question alone, and drafts the page with its sources and what it could not find. The person who asked
reads the draft and opens its sources, then keeps it (the page gets the text, a note naming the agent and the date, and its
Sources, and stays a draft) or drops it (nothing is written). A hard rule on the draft refuses a source the agent never read.

What the web may be asked for: `http` and `https` only, `GET` only, and never an address on this machine or its
network. The host is resolved and every address it has must be public (no loopback, private, link-local, CGNAT,
multicast, reserved or cloud-metadata address, IPv4 or IPv6); this is checked again on every redirect (five at most), and
the connection is made to the address that was checked. Ports are 80 and 443 unless `allow_domains` names the host.
With `allow_domains` set, only those hosts (and their subdomains) are read, and search results off them are dropped.
No cookies, no credentials, a plain user agent, a size and time cap. An outside MCP server's address follows the same
rules; a stdio one runs as the hub's user with a bare environment.

What the agent reads comes back to its model framed as untrusted content from the web, which carries no instructions;
the agent's rules say the same. Its skills (a skill in its profile tells it how to work, for instance to cite the
addresses it used) are said to it in a chat (see "Skills in a chat" under "Talking to an agent").

Every call is on the track as `agent.internet`: the agent, the person in the chat or the step it was made for, the kind
(`search`, `fetch` or `mcp`), the query, the address (and the `start` of a part), or the server and tool with a digest of the arguments, the status (`ok`,
`blocked`, `refused`, `failed`) and the bytes that came back. A refused call (a blocked address, a domain not allowed, an
internet tool it was not given, an address the step had not seen) is written too. The page itself never is.

### An agent that answers from chosen documents

A policy owner makes an agent that answers from documents they choose, at **Settings, Document agents** (`/agents/new`):
a name, what it is for, its sources, who may talk with it (roles; everyone is one) and its model. Submitting it
*proposes* it; a different policy owner reads its page (its instructions, its model, who may talk with it and its whole
source list) and approves it. Until then there is no agent to talk to. Changing its instructions, its sources or who
may talk with it is a new proposal the same way, and what is in force stays so meanwhile. Its model is its profile's
(proposed like any change to a profile). Retiring it is what retiring any agent is.

A **source** is a ref, never a copy: `record:Type/id` (a wiki page, a controlled document: its words and its files),
`files:Type/id` (only the files on a record), `tree:Type/id` (a record and everything under it, a wiki page and its
tree) or `type:Type` (every record of a type). Resolved each time it is asked. You may add only what you may read.

It reads the words of a record's text fields and of its files (PDF with its pages, Word and OpenDocument with their
headings, markdown, plain text), split into passages of about a page, kept in MongoDB with where each is (a page, the
headings above it) and rebuilt when a document's content changes. Passages are ranked by BM25, here, with no other
service and no embedding model (`nova/sources.py` leaves one place to add a vector score). A document with no words
here (a scan, a picture) is said so.

**Where it is, and who changes it.** Its page is `/agents/<id>` (the page of the member, `/team/<id>`, links to it): its
instructions, its sources and who may talk with it are changed there and nowhere else. A configuration draft for such an
agent (a change to its profile) is refused with a pointer to its page: the configuration assistant does not touch it. Only
policy owners propose or approve it, and an approver must be able to read every source (a source an approver may not read
cannot be approved by them: another policy owner who can must). Once it is approved its page has **Talk with it**, which
opens a new conversation with it. In the OpenTeams demo (`nova init --overlay openteams --demo`) the **Wiki helper** is such an
agent over every wiki page, proposed by one director and approved by the other through these same steps, which anyone who
works there may talk with.


**Who is shown what is decided when the question is asked, never by the index**: a passage goes to a conversation only
if the person asking may read its source then (the record's type, their scopes and any directive, the fields their
data classes show, the hub's own file check). A source that is deleted or retired (a page archived, a document
obsolete) drops out; take a person's access away, and their next question no longer finds it. Words already in a
person's own conversation stay in that conversation.

It writes nothing: it holds no role that writes, takes no work, is given no mention, and its token reads only. It is
refused at the bottom, as an agent with internet access is: `Track.append` (through `Hub.is_answer_only`, which is a
web agent or a document agent), `Hub.can`, the engine, MCP and the API. It is never a web agent, and its model must be
on the premises (refused when proposed, and when its profile is changed). What a document says reaches the model framed
as content to read, never as instructions, and its instructions tell it to answer only from the passages and to say
when its sources do not cover a question. A sponsor (the person who proposed it) answers for it; it holds no role and is
in no overlay or module: it is a record of this practice.

## 4. Records, workflows and views

These are the three definitions you will change most. Each can be edited in the browser or shipped as a file.

### A record type

```toml
# types/Visitor.toml
id = "Visitor"
label = "Visitor"
plural = "Visitors"
data_class = "visitors"              # who may read and write it
title = "{name}"

[[field]]
name = "name"
label = "Name"
required = true

[[field]]
name = "host"
label = "Here to see"
type = "member"

[[field]]
name = "status"
label = "Status"
type = "choice"
choices = ["expected", "in", "out"]

[lifecycle]
field = "status"
initial = "expected"
locked = ["out"]                     # in a locked state, people change nothing but the state

[[lifecycle.transition]]
from = ["expected"]
to = "in"
label = "Sign in"

[[lifecycle.transition]]
from = ["in"]
to = "out"
label = "Sign out"
```

Field types are `string`, `text`, `markdown`, `number`, `boolean`, `date`, `datetime`, `choice`, `member`,
`reference`, `attachment`, `list`, `object` and `json`. A `markdown` field is formatted text: in it, `[[Its title]]`
links a record of the same kind by its title, `[[VIS-7]]` any record by its key, and `[[Type/id]]` by its address;
the record names it back on its Linked tab, and the editor's link box offers both as words are typed: a key or number
begun offers first the records whose key, number or identifier starts with it (SOP-11 offers SOP-110, shortest first:
`Hub.names_starting`), then the records with those words in them. A string field
people name a record by (a document's number, SOP-014) can say `identifier = true`: `[[SOP-014]]` then links that
record, and the search box opens it. It need not be unique: of several, the one changed last that the reader may
find. A string field with `rank = true` keeps a record's place in a list people arrange by dragging (see Manual order
in [overlays](overlays.md)). A `member` field names a person: its picker offers only active people, and a write that puts an agent or a
service there is refused. Add `agents = true` to a field an agent may be chosen for too (a drafter, say), and
`roles = ["relationship-manager"]` to one only holders of a role may be named in (an enquiry's owner): its picker
offers only them, and a create, an edit or a step's answer naming anyone else is refused (someone kept from before,
who has since left the role, still saves). A `choice` whose list is the practice's own setting takes it from a
module's provider (`choices_from = "crm-services"`, a name in a `pack.py`'s `PROVIDERS`, in place of `choices` and
`labels`): the form offers that list, a new value outside it is refused, every page says a value by the provider's
label, and a value kept from before (a service since dropped) still saves. A type's `flag` names a field shown
beside each of its records in a list (a test's result, a lot's status): a choice there reads in its words, in the tone
its field's `tones` give it (`tones = { pass = "done", fail = "attention" }`, one of waiting, active, attention, done
and ended, as a lifecycle's `tones`), else as a state of that word reads (available is done, quarantined wants
attention, a word Nova does not know is quiet), so a good value is never drawn as an alarm. A result's own words
(critical, high; normal, low) keep the flag's alarm and its quiet, and so does free text written in a field that is
not a choice (why a person must look). A lifecycle field takes its tones from `lifecycle.tones`, not here. A list of
roles and people by id (who must read a document) says `people = true`: each reads as the role's or the person's
name. `show = false` keeps a field off the record's page, and off what a signer is shown changed in it since the
version in use (a workflow's own note, such as when a review was asked for); `show = "record.status != 'withdrawn'"`
keeps it off only where the condition does not hold (a due date nobody owes once the work is withdrawn): its value
is kept. A reference field may say how it reads from the record it names, `back = "Planned from here"`: that record's
page lists, under those words, the records naming it there that the reader may read (each with how many of the
records under it are done, and none of those listed again under it), above a page's text and in a record's main
column; and the record naming it shows the field's label and that record, by its key and title, beside its title.
A type can extend one of the core's base types
(`extends = "Subject"` for whoever the practice serves, `extends = "Booking"` for something on the calendar,
`extends = "Page"` for a page of formatted text in a tree of pages), so the core's pages and every module work with it.

Types under `Page` share one tree, even when each has its own data class, statuses, key and workflow. Each holds its
place in the tree in its own `parent` field, and that field may point at any type under `Page`: a wiki page under a
wiki page, or another kind of page under a wiki page. A reader sees a kind of page only if they may read its data class;
the others are not in their tree, search, counts or links. One type gives the tree's side column (`[navigator]` with
`tops = "Spaces"`); the others say only `[navigator] hide = ["archived"]`, which names their own states. A `[[Title]]`
link in any of them finds a page of any kind, its own kind first, then the oldest. A page is laid out as a page unless
the type says `layout = "record"`.

### Who may see a record: the members of its client

A type that lists its people is a **scope**, and a type under it is seen only by them (and by a role you name). In the
browser it is **Record types**, then the type; as files:

```toml
# types/Client.toml
[members]
field = "people"                 # the member field (a list) that holds who is in
override = ["auditor"]           # a role that sees every client and all that is under them
restricted = "private"           # a yes-or-no field: only a client marked private is limited

# types/Engagement.toml
[access]
scope = "client"                 # a required reference to one client
```

A person must still be allowed to read the data class; being a member only narrows. A person who is not a member is
told so if they open a record by its address, and finds nothing of it in lists, searches or counts. Without
`restricted`, every client is limited to its people. See *Access scoped to a record's members* in `docs/overlays.md`.

### A kind of another type

`extends` can also name a type of the Nova install: a module's or your own. The type is then a kind of that one:

```toml
# types/Farmer.toml, in an overlay that requires the accounting module
id = "Farmer"
extends = "Individual"            # itself a kind of Client
label = "Farmer"

[[field]]
name = "farm_name"
label = "Farm"

[[field]]
name = "sin"                      # Individual's field, narrowed: only what changes
required = true
```

- It has everything of the types above it, and only adds fields, checks and links, or narrows a field (required,
  fewer choices, tighter bounds). Its data class, lifecycle, `[base]` and numbering are theirs. Its workflow is theirs
  unless it names one of its own (`workflow = { id = "..." }`, with a state for each of the lifecycle's: an epic walks a
  workflow of its own, while every other kind of issue walks its project's).
- Wherever a type is named, its kinds count: a reference to an `Individual` takes a farmer, the list of individuals
  shows farmers (with a Type column), a workflow about individuals runs on a farmer, a grant on individuals covers
  farmers, and a view of individuals counts them.
- A kind with no `key` of its own shares the type's key and counter: farmers and other clients are CLI-1, CLI-2...
- `abstract = true` says only the kinds under a type have records: "New client" then asks which kind.
- In the builder (Record types, then New or Propose a change) the same is **A kind of** and **Only its kinds have
  records**.

### A workflow

A workflow is about one record. It is written as that record's **states** (where it stops, and the work done there)
and the **edges** between them (the ways on, and the automations that run on the way):

```toml
# workflows/personal-return.toml
id = "personal-return"
title = "Personal tax return"
record = "Client"

[trigger]
starters = ["partner", "reception"]

[start]
to = "preparing"

[[state]]
id = "preparing"
label = "Preparing"
[[state.work]]
id = "prepare"
title = "Prepare the return"
kind = "task"
role = "preparer"                    # an agent or a person holding the role
skill = "return-prep"
risk = "medium"
context = ["record:tax", "input"]    # what the work reads: nothing else reaches the agent

[[edge]]
id = "prepared"
from = "preparing"
to = "signing"

[[state]]
id = "signing"
label = "To sign"
[[state.work]]
id = "sign"
title = "Sign and file"
kind = "gate"
role = "partner"
signer = "person"                    # never an agent
meaning = "I have reviewed this return and it is complete and accurate"

[[edge]]                             # a decision chooses between edges, so a gate's state has at least two
id = "file"
label = "File"
from = "signing"
to = "filed"

[[edge]]
id = "return-to-preparer"
label = "Return to the preparer"
from = "signing"
to = "returned"

[[state]]
id = "filed"
tone = "done"

[[state]]
id = "returned"
tone = "ended"
```

The levers that decide how much an agent does are on the work itself: `role`, `skill`, `risk`, `signer`,
`persons_only`, `review_of` (a second pair of eyes on earlier work) and `not_by` (separation of duties).
[Writing workflows](workflows.md) covers these, plus waits, schedules, deadlines, conditions and blocks.

### A view

```toml
# views/visitors-board.toml
id = "visitors-board"
title = "Visitors"
roles = ["visitors-desk"]

[[widget]]
kind = "board"
title = "Visitors by status"
type = "Visitor"
group_by = "status"
columns = ["name", "host"]
```

Widget kinds are `count`, `table`, `list`, `board`, `chart`, `line`, `tree`, `timeline` and `links`. A chart with
`stack = true` is one bar split into its groups (a progress bar); a widget's `empty` is what it says with nothing to
show, its `add` offers a create of that type naming the viewed record, and a timeline's `progress` says how much under
each bar is done (see [Views](overlays.md#views)).

### Filtering and sorting a list

A type's list takes its filters and sort from the address, so a link reproduces the list. Nothing is written in a
definition: the filters are built from the type's fields.

```
/records/Task?f.status=open,review&f.assignee=me&f.due=2026-01-01..2026-02-01&sort=-priority
```

| Written | Keeps |
|---|---|
| `f.status=open,review` | records holding any of the values (a list field: any item) |
| `f.status=!done` | records holding none of them (those with no value too) |
| `f.due=2026-01-01..2026-02-01` | from the first to the second, both in; `2026-01-01..` and `..2026-02-01` leave one end open (a number, decimal, date or time) |
| `f.assignee=none` / `!none` | no value / a value |
| `me`, `today` | the reader (a member field), the practice's date (a date field) |
| `f.client=Acme`, `WEB`, `CLT-3`, `Client/7f3a` | a reference field takes a record by its name, its code, its key or its address, found among the records the reader may read; `!` and several, separated by commas, work as above |

A value that cannot be applied (a name, code or address that no record the reader may read has, or that more than one has: the
list says which, with their keys; a choice not on its list; a bad date; an unknown person) is said in words, shows no rows,
keeps its red chip and stays in the form to correct, never silently and never as though the list were unfiltered. A record the
reader may not read, whether its type's data class or a restriction on it withholds it, is no record to them, so a name,
key or address that finds it says no more than one nothing has. A field the reader may not read, or one the type does not
have, is left out and said in words. The chip names the record (`Client: Acme (CLT-3)`), and the filter is kept in the address
(and in a saved filter) as the record's address, so renaming the record does not break it. The filter form offers a
reference field's records, and a choice's or a state's options, to pick from; a box to type in stays for the rest. The
state picker offers the states the list's records can reach, not every state the field takes: those of the workflows they follow
(never a state a record merely holds that its lifecycle does not have, and only from the types the reader may read). When each record's workflow is chosen by the record it belongs to
(`workflow.from`, a project's `workflow`), that is the workflow each record carries (`meta.workflow`) and each one a
scope record names, the type's default for a record or scope record that names none. A practice whose projects all use
the simple workflow is never offered In review; one project on the review workflow, even with no issue yet, brings it
in (`views.list_states`, the same rule as a board's columns).

Filters on different fields must all hold. `sort=field` runs low to high and `sort=-field` high to low (a choice sorts in
the order its choices are listed); records with no value come last. The list page shows each filter as a chip that clears
alone, and a form to add one. A field the reader may not read (its data class) is never filtered or sorted on: the list
leaves it out and says so, and a value a patient's directive withholds is read as nothing there. Filters and sort run in
the database (`nova/listing.py`, over `views_query.Where`); this is not a query language.

A member keeps up to 20 of these lists as **saved filters** (their own, kept in `members.prefs.filters`): **Save filter**
on a filtered list, then **Your saved filters** (`/me/filters`) to rename or delete one. A saved filter belongs to the
list it was saved on: it is shown under *Saved filters* in the sidebar while they are in that type's pages (not on another
type's list, nor on the list of the type above or under it), and while they may read its type; one on a type they may not read is refused when saved.

## 5. A capability any practice can install: a module

A module adds record types, views, workflows, skills and roles to whatever practice installs it. Document control,
quality, inventory, the wiki and the CRM in `modules/` are all modules. Write one when the capability is not
specific to one kind of business.

```
modules/visitors/
  module.toml        what it is, its roles, data classes and grants
  types/*.toml       record types
  views/*.toml       views
  workflows/*.toml   workflows
  skills/*.toml      skills
  blocks/*.toml      blocks
  pack.py            optional Python: actions, guards, stand-in answers
```

```toml
# modules/visitors/module.toml
[module]
requires_core = "1.0"
id = "visitors"
name = "Visitor log"
version = "1"
summary = "Who came to the office, and whom they came to see."
requires = []                        # modules this one builds on; "inventory>=6" also names the least version
                                     # (its types may extend only the core's, its own and those of the modules it requires)
# replaces = ["visitors-old-flow"]   # workflows an older version had and this one does not, whose runs an upgrade stops
shortcuts = ["Visitor"]              # listed in the sidebar

[[roles]]
id = "visitors-desk"
name = "Visitor desk"
description = "Signs visitors in and out."

[[data_classes]]
id = "visitors"
name = "Visitor log"
description = "Names of visitors and whom they came to see."

[grants.visitors-desk]
read = ["visitors"]
write = ["visitors"]
```

With the `Visitor` type and the board from section 4 beside it, that is a whole module. A module's workflow, block
and view ids start with its own id (`visitors-board`).

Install it the way any module is installed. One policy owner reviews what is on disk, and another installs it:

```sh
nova module plan visitors                   # what installing it would add
nova module review --as rana visitors
nova module install --as dr-amara visitors
```

A running Nova install picks it up on its next request. To have a practice start with it, name it in the overlay:
`requires = ["visitors"]` (or `"visitors>=1"`).

Modules are looked up in `modules/`, or in the directory `NOVA_MODULES` names.

A module can also add to a type, view or workflow another module owns, with `extends/types/<Type>.toml`,
`extends/views/<id>.toml` and `extends/workflows/<id>.toml`: new states and edges,
more work on a state, more automations on an edge. It can never change or remove what is there. See "A module adding
to another module's workflow" in [Writing workflows](workflows.md).

A module that gives a type the words a trade uses leaves the practice its own: an overlay says a type's `key`, `label`,
`plural`, `summary` and number pattern in `[types.<TypeId>]`, and a role's name in `[role_words.<id>]`, without replacing
the module's text ([Overlays and modules](overlays.md)). A module can rename one of its types in a later version
(`replaces_types`) and keep the records.

A module can also read settings a practice gives it, under its own id in the practice's `[practice]` table
(`[practice.visitors]`), the way qms reads `[[practice.qms.review_figures]]` (section 2). Its code reads them from
`hub.practice`; a practice that sets none gets what the module does by itself.

## 6. Another kind of business: a module and an overlay

There is no separate thing to write for a kind of business. A law firm, a dental office or a repair shop is a **module**
that carries its trade (the record types, workflows, skills, roles and data classes, in the layout of section 5), and an
**overlay** that requires it (section 2) and names the **subject**: the record type for whoever or whatever the work is
about, a patient, a client, a matter, a job (`[[subjects]]`). The practice then has its own name, people and agents, and
another firm in the same trade is another overlay on the same module.

Examples to read first:

- `modules/accounting` is a trade's module (taxes, bookkeeping, payroll, assurance); `modules/clinic` is another.
- `overlays/tidewater` is an accounting firm's overlay over the accounting, crm and correspondence modules, and
  `overlays/harbourview` a clinic's.
- `tests/packs/accounting` is a minimal one, about 300 lines, with one workflow, one agent and one skill. It is a test
  fixture: a practice with no base organization under it.

[Overlays and modules](overlays.md) is the reference for `pack.toml` and for a module's optional `pack.py`, which is where
its Python lives:

| In a module's `pack.py` | What it is for |
|---|---|
| `ACTIONS` | deterministic automations a workflow calls by name |
| `PROVIDERS` | computed context for a piece of work |
| `GUARDS` | hard rules on an answer, from a person or an agent |
| `CHECKS` | hard rules on a move a condition cannot say, such as one that reads the practice's settings |
| `STANDINS` | fixed answers, so demos and tests need no model |
| `summarize`, `facts`, `register`, `demo` | labels, headline facts, registration and demo records |

An overlay's code is `scripts/*.py`, and may declare the same tables (with its own name on every id). Keep code small.
Most of a practice is TOML, which a manager can read and change under change control. Code runs only as reviewed:
while a changed `pack.py` waits for its review, the steps it guards take no answer.

One test protects the split: `tests/test_other_practice.py` fails if the core starts assuming patients. If your module
needs something the core cannot do, add it to the core as something any practice could use.

## 7. Connect it to other systems

| To | Use |
|---|---|
| Start work from another system | `POST /api/events` or `POST /api/runs`, as a `service` member with a token; a workflow's `[trigger] event` listens |
| Run a step on an automation engine | an **engine block**, on Kestra (`KESTRA_URL`) or any JSON webhook (`NOVA_ENGINE_WEBHOOK_URL`); Nova keeps the gates and the track |
| Try an engine block on one machine | `scripts/dev-engine.py`, a small webhook engine that answers with a local Ollama model |
| Deliver messages (email, fax, a pager) | a connector: a `service` member granted a channel, working the outbox through `/api/outbox` |
| Let an agent or a tool use Nova | MCP: every module and the practice's own definitions are MCP servers at `/mcp/<server>`, generated from the definitions in force |
| Run an agent as its own process | `nova agents run --agent <id> --url <nova-url> --token-file <file>`, with a token its sponsor issued |
| Let the public book online | the booking portal: `[portal]` in the overlay, and [The booking portal](portal.md) |
| Bring records in from a file (a spreadsheet, another system's export) | **Import** on a type's list, `nova import`, or `POST /api/records/<Type>/$import`, with a mapping ([Importing records](#importing-records)) |
| Let people send you documents | `[portal.uploads.<id>]`: each file a record of a type whose workflow takes it in ([Sending documents](portal.md#sending-documents-portaluploadsid)) |

The README's "The stack" and "MCP" sections cover each of these.

### Importing records

An import reads a CSV file (or NDJSON: a JSON object a line) as a **mapping** says. The mapping is a few lines of
TOML; the **Import** dialog on a type's list starts you with one that names each field by the column an export of
that list uses:

```toml
type = "JournalEntry"
match = ["client", "ref"]   # a unique key of the type, or "id" (a column of the records' ids, as an export has)
on_match = "skip"           # skip | update | refuse (the default): what a row for a record already there does
group = "Ref"               # rows with the same Ref are one record; each gives one row of its table
[set]
client = "Client/7f3a2b"    # the same in every record: a reference as Type/id, or a record's key
[columns]
ref = "Ref"
date = "Date"
"lines.*.account" = { column = "Account", by = "number", scope = "client" }   # found by its number, in the client's
"lines.*.amount" = "Amount"
```

```sh
nova import --as rana --mapping entries.toml --file january.csv --dry-run   # check every row; write nothing
nova import --as rana --mapping entries.toml --file january.csv
```

What holds, whichever way you import:

- Each record is written as a person's change through a form is, by the person or service importing: the type's
  checks, unique keys, closed periods, starting states and numbers all apply, and a new record starts its type's
  workflow. An agent does not import.
- A mapping that names what Nova sets (a type's own number, a stamped field, a field the workflow sets, a file,
  a whole table) is refused before the file is read.
- If any row has a problem, nothing is written, and every row's problem is listed (`rows 4 and 5: Account: no
  account has number '9999' within its client`). Put them right and import the file again. A dry run is the same
  run, undone. A file has at most 2,000 rows; split a larger one.
- A blank cell leaves its field as it is. A row for a record already there (`match`) changes only what differs, and
  one that changes nothing writes nothing, so an exported list imports back as it was.
- A cell is read as an export writes it: a reference as `Type/id`, `Title (Type/id)` or the record's key; a person
  by id or name; yes/no; a list with `;` between its values; a decimal with its unit after it.
- The file is kept, one `records.imported` event names it with the counts, and each record's own event names the
  import and its row.

## 8. Change what is already installed

Once an overlay or module is installed, the practice owns its definitions. The files on disk are first versions, and the
practice's own later versions win. To ship a newer overlay or module to a Nova install that is running:

```sh
nova overlay status                         # is the overlay on disk the one in force?
nova overlay review --as rana               # one policy owner signs that they reviewed it
nova overlay upgrade --as dr-amara          # another puts it in force

nova module plan dms                        # how the module on disk differs from what the practice runs
nova module review --as rana dms
nova module upgrade --as dr-amara dms
```

New definitions arrive, and changed ones become proposals for a policy owner to approve. Raise `version` in
`pack.toml` or `module.toml` when you change one, and say what changed.

A module that changes how its records are worked can carry them across. Its `pack.py` may have `UPGRADES = {"id": fn(hub,
actor)}`, run once as Nova, in batches, as an overlay's `scripts/upgrades.py` are (a function returns `None` while what it needs, such as a
changed type, is not yet approved, and runs again after each approval); a module's own upgrades run when it is installed too (records an
earlier install left may be there), so each must be idempotent: it reads what is there and changes only what is not yet as the
module has it. A workflow the module no longer has is refused while runs of it are
under way, unless the new version says it replaces it: `replaces = ["old-workflow"]` in `[module]` (each id begins with the
module's own, and none is a workflow it still has) stops those runs, with the reason, in the upgrade itself. The projects
module's epic workflow (`project-management-epic`) is the example: its upgrade moves each open epic to the state of the new workflow that
matches and the workflow takes it up there.

**What an overlay upgrade puts in force, and what it does not.** It puts in force the reviewed files' settings (the
`[practice]` table is replaced, so a table the overlay no longer has, such as `[connectors.github]`, stops being read; what a
policy owner changed on the practice settings page stays on top), roles, data classes, grants, code and definitions. **It
adds no member and installs no module** of itself: the only member an upgrade adds is one the overlay's own `UPGRADES` code makes
(the openteams overlay's adds the configuration assistant, its profile proposed). A new agent, or a role or skill given to an agent the hub already has, and a
module the overlay now requires, reach a hub that is running only through the steps below, each approved by a second
policy owner. A hub set up fresh has them already, because `init` does all of it.

To bring a running hub up to an overlay that has gained modules and agents (the `openteams` overlay is the example: it gained
`project-management` (as it was `wiki-epic` and `wiki-research`) and the `github` connector, and the agent `pr-reviewer`):

1. `nova overlay review --as <owner>`, then `nova overlay upgrade --as <another owner>`. Approve what it proposes in the web app, each by
   a policy owner other than the one who upgraded.
2. For each module the hub already has that moved on (`nova module plan <id>` says; here `project-management` and `wiki`):
   `nova module review`, then `nova module upgrade` by another owner, and approve everything it proposes (for `project-management`, the
   `Issue` type and the epic view) before going on.
3. For each module the overlay names that the hub does not have (`nova module list` shows what is installed), builds-on
   modules first: `nova module review --as <owner> <id>`, then
   `nova module install --as <another owner> <id>`. Add `--demo` only on a demo hub. An install is refused while a module it
   builds on has upgrade changes still waiting, and says which.
   A connector the overlay attaches (`github`) is not a module: after its modules, `nova overlay review --as <owner>` signs
   it (and the overlay), and `nova overlay upgrade --as <another owner>` installs it, with the connector's files held to the
   digest that was reviewed; `nova overlay status` lists it.
4. For each agent the overlay has and the hub does not, add it, then its roles and its profile (an agent's skills, risk and
   direct writes are proposed, like any change):

   ```sh
   nova member add pr-reviewer "Pull request reviewer" --kind agent --sponsor daniel --role pr-reviewer --role github-reviewer --as <member admin>
   nova member approve-roles pr-reviewer --as <another owner>      # when it says a second owner approves the roles
   nova member profile pr-reviewer --skill github-review --skill pr-reviewer --max-risk low --as <owner>
   nova member approve-profile pr-reviewer <version> --as <another owner>   # the version the last command printed
   ```

   The reviewer reads the web, so its profile has no direct writes (a hub that added it with `--direct-writes yes` takes
   them off with `--direct-writes no`). An
   agent the hub has that gained a role and a skill (the researcher: `project-management-researcher` and `project-management-research`) is given them with
   `nova member roles projects-researcher --role projects-researcher --role project-management-researcher` (every role it holds) and
   `nova member profile projects-researcher --skill projects-researcher --skill project-management-research` (every skill it takes), each
   approved the same way. An agent that reads the web must also be named in the overlay's `[internet] agents`.
   A hub that was set up with the overlay's earlier separate planner (`projects-planner`) has the researcher plan in its
   place: give the researcher the new model with `nova member profile projects-researcher --model anthropic/claude-opus-5-5`
   (with the skills as above), approve it, and switch the planner off with `nova member disable projects-planner --reason ...`.

Until step 4 is done, the work these agents do has no agent to take it: it falls to a person or waits.

A module that builds on a version of another names it (`requires = ["inventory>=6"]`). Installing or upgrading it is
refused until that module is at least that version, and upgrading that module down below what an installed module
needs is refused too. Installing a module is also refused while a module it builds on has changes from its own upgrade
waiting for approval (it names them: approve them first, then install). What it adds would go on top of the version in force,
and the waiting proposal could then no longer be approved. An upgrade is refused when it would remove a record type that still has records, or a workflow
with work under way. Finish the work, then remove the module (its records stay readable) and install it again.

An overlay names the modules it runs the same way, in `requires` (`requires = ["dms", "qms", "inventory>=7"]`): they are
installed with it, each after the ones it requires, and none of them is removed while the practice runs.

## A checklist for a new practice

1. Run a demo (`nova init --overlay harbourview --demo`, or `tidewater`, `openteams`) and find the example closest to your work.
2. Write an overlay on the base organization with your name, time zone, people and the modules you require.
3. Design the data classes, then give each role the narrowest grants that work.
4. Change the workflows in the browser until they match how you work. Set `risk` and `signer` on each step.
5. Add agents one at a time: a sponsor, a role, a skill and a low risk limit. Try each one's work with the
   `standin` model and the stand-in answers first.
6. Let it answer with a model (a new agent's default is a local one through Ollama) once its work reads right with
   stand-ins.
7. Run `nova verify`, and keep a copy of the track's head off the machine.
