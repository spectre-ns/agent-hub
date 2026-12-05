# Overlays and modules: setting up a practice

Nova is built in layers. Each one is written on the ones before it:

```
core         nova/               record types Record and Page, workflows, the track, change control; knows no trade
modules      modules/<id>/       a domain or a capability: accounting, clinic, project-management, dms, qms, plm, wiki...
connectors   connectors/<id>/    what comes from outside Nova (GitHub), attached by an overlay
base         base/               the base organization: settings, roles, views and skills every practice starts from
overlay      <your repository>/  one client's practice: its name, people, agents, settings and its choice of modules
```

There are no packs. A kind of business is a **module** (the accounting module, the clinic module), and a practice is an
**overlay** that requires the modules it runs. One hub runs one practice: one overlay on the base organization with the
modules it requires, and every lookup spans all of them. Load order is the required modules (each after the ones it
requires), then the base organization, then the overlay last.

[Customizing Nova](customizing.md) says which to write: an overlay for your own practice, a module for a capability
any practice could install. `overlays/harbourview`, `overlays/tidewater` and `overlays/openteams` are the examples: a
clinic, an accounting office and a software company, each about a page of TOML and a demo script. The overlays shipped
here are examples. A real overlay lives in its client's own repository.

## An overlay

```
pack.toml          the practice: base, requires, settings, subjects, roles, data classes and grants, members, calendar
types/*.toml       its own record types (a kind of a module's type), or a module's type replaced by id
workflows/*.toml   its own workflows, or a module's replaced by id (the practice changes them through change control)
skills/*.toml      what its agents know how to do, or a module's skill replaced by id
blocks/*.toml      its own blocks, or a module's replaced by id
views/*.toml       its own screens and dashboards, or a module's or the base's replaced by id
scripts/*.py       its own code: actions, guards and checks, demo data, stored-data upgrades (below)
```

Only `pack.toml` is needed. (The file keeps the name it always had; an overlay is the only thing it describes.) An overlay
has no `pack.py` and no `lib/`: its code is `scripts/`, and everything else it runs is a module's, reviewed with that
module. Set one up with `nova init --overlay <path or example name>`; an example is looked up in `overlays/`, or in the
directories of `$NOVA_OVERLAYS` (a path list), and a name found in more than one place is refused. Add `--demo` for demo
records and open work.

What an overlay says:

- **`base = "base"`**: the base organization it stands on. The base brings no types; it adapts to whatever the modules
  bring, with a list view, a tree, a record screen and an "owned records" tab for every type, written against `Record`
  and `Page`, so a new type works before anyone writes a screen for it.
- **`requires = [...]`**: the modules it runs, each by id and least version (`"project-management>=15"`). They install
  first, in dependency order, and are not removed while the practice runs. An overlay does not carry a module's content
  itself; it requires the module.
- **Settings and people**: `[practice]`, `[[subjects]]`, roles, data classes, grants, members and agents, the calendar.
- **Words for a module**: `[types.<TypeId>]`, `[role_words.<role id>]` (below).
- **Connectors**: `connectors = ["github"]`, or `[connectors.github]` with the connector's settings (below).
- **Replacements by id**: a type, workflow, skill, block or view the overlay defines with the id of one a module or the
  base has, replaces it for this practice. The module's later upgrades then leave it alone and `nova overlay status`
  says it is overridden.

## pack.toml

```toml
base = "base"
requires = ["accounting>=1", "crm>=14", "correspondence>=1"]   # least versions; "dms" alone means any
# connectors = ["github"]

[practice]
id = "lighthouse"
kind = "accounting"
name = "Lighthouse Accounting"
jurisdiction = "Nova Scotia, Canada"
data_residency = "Canada"
escalation_role = "partner"          # who gets items no one else can take

[[subjects]]                         # who or what the work is about; one table each, the first is the main one
type = "Client"                      # the record type, from a module (crm's Client); a run's `record` points at one
label = "Client"
plural = "Clients"
path = "clients"                     # its web pages: /clients, /clients/<id>, and its parts under it
icon = "people"                      # its mark in the sidebar: people, records, list, board, team or module
registered_event = "client.signed-up"  # emitted when someone registers one (a workflow can listen for it); "" for none
register_label = "Start onboarding"  # the box on the register form that emits it
search_hint = "name or client number"  # what its list says it can be found by
# The register form is the type's own create form (types/Client.toml).
# A practice whose work is about more than one kind of thing adds a table for each:
#   [[subjects]]
#   type = "Matter"
#   path = "matters"
# Each has its own list, register form and file page, and its own entry in the sidebar. The top bar searches the
# first. A path may not be an address the hub serves itself (records, team, settings and so on).

[[roles]]
id = "preparer"
name = "Return preparer"

[[data_classes]]                     # permissions are per data class, never per record type
id = "tax"
name = "Tax documents and returns"
record_types = ["TaxSlip", "TaxReturn"]
# restricted = false                 # only for data anyone may see (opening hours): giving an agent or service a role
                                     # that reaches a restricted class waits for a second policy owner

[grants.preparer]
read = ["profile", "tax"]
# write = [...], policy_owner = true (approves workflow changes), member_admin = true (manages members)

[[members]]
id = "lee"
name = "Lee Marsh, CPA"
roles = ["partner"]
owner = true

[[members]]
id = "prep-agent"
kind = "agent"
name = "Preparation agent"
sponsor = "lee"                      # required: an active person
roles = ["preparer"]
profile = { model = "litellm/firm-local", max_risk = "medium", skills = ["return-prep"] }
```

A table the overlay says replaces the base's whole (`roles`, `members`...), except `[practice]`, which is said a key at a
time, and `[types.X]` and `[role_words.X]`, which are said a type or a role at a time.

A module or overlay names an event it declares (`[[events]]` with an `id`, a `label` and the `fields` it carries). The
track names the event by that label, so a module's own events (`github.stand_in.merge`: "GitHub stand-in: pull request
merged") read in plain words and not as their key; an event with no label is named from its key.

An agent that names no `model` is given Nova's default when it is installed: `NOVA_DEFAULT_MODEL`, else
`ollama/qwen3.5:4b`, a local model through Ollama (`OLLAMA_URL`). It is written into the agent's profile, so a
later change of the default moves no agent. `model = "standin"` answers from the `STANDINS` of the module or overlay
that brings the skill, with no model. `vision_model` names the model a picture is shown to, and `reading_model` the one
a picture is read with first ([workflows.md](workflows.md#context-what-work-reads)).

### Modules an overlay requires

Each module comes as it would from `nova module install`, including what it adds to types, views and workflows another
unit owns (its `extends/types`, `extends/views` and `extends/workflows`, additions only: a field, a widget, a state, an
edge): they are put in once every unit's own definitions are in, each module after the ones it `requires`.
`nova module plan <module>` on a new practice therefore shows nothing to change. Because the additions come after every
definition, a module's own types, workflows and views cannot use a field or widget that another module installed with it
adds; install such a module afterwards with `nova module install`.

A module may itself `requires` other modules (`requires = ["wiki>=14"]`), and its types may extend only the core's, its
own, and those of the modules it requires. A role or code id a module brings that already exists refuses the module, and
the practice stays unchanged.

Two shared modules: `correspondence` brings `Communication` (a message to or from the subject it is about, owned by
it: `owner = "Subject"`) and the data class `correspondence`, so a practice names the class once whatever its trade; a
trade adds fields to it in `extends/types/Communication.toml`, and what a type says about itself as a whole when the
type leaves it unset: under `[also]` a module may add `standard`, `active`, `date`, `workflow`, `lifecycle`, `flag`, `flag_tones`, `number`, `unique` or
`abstract` (never one the type already has; two modules never open the same table: the hub files each module's
`[also]` as `[also.<module id>]`). The clinic does this: it gives `Communication` a status, a handling lifecycle and
the `clinic-patient-question` workflow, and nothing replaces the module's type (a clinic message is not a FHIR
resource: it takes the shared shape, `direction`, `channel`, `subject` line, `body`, owned by the patient). `crm` brings `Client` (a core `Subject`) and `crm-client-setup`.

### Connectors (`connectors`, `[connectors.<id>]`)

GitHub, mail, chat and outside MCP servers come from outside Nova, so they are not in the module stack. A connector is a
directory (`connectors/<id>/connector.toml`, or in a path of `$NOVA_CONNECTORS`) laid out as a module is, and the overlay
attaches it by name. Its settings are the overlay's, read by the connector's code:

```toml
[connectors.github]                  # or just connectors = ["github"] for none
repos = ["owner/name"]
```

A connector `needs` modules the overlay requires (the github connector needs `project-management`), may add to those
modules' definitions only, its type ids start with its name (`GitHubPullRequest`), and it is refused when the overlay lacks
a module it needs. A connector may rename a type of its own the way a module does (below).

### Code of its own: `scripts/`

An overlay's `scripts/<name>.py` files are code, held to the same review as a module's: their bytes are in the overlay's
code hash and digest, a script that differs from the one reviewed is not run, and a policy owner reviews it
(`nova overlay review`) before another upgrades to it (`nova overlay upgrade`). Each runs in name order as a module of its
own. They may declare the same tables as a module's code file ([A module's code](#a-modules-code-packpy)), under ids that
start with the overlay's name (`openteams.sync`, `openteams-guard`), except `OUTSIDE` and `UNREAD`, which change what an
agent may read unread and stay with modules.

- **`scripts/demo.py`** defines `demo(hub)`, run by `nova init --overlay <name> --demo` after the modules' own demos, and
  `DEMO_REPLACES = ["inventory", ...]`: modules whose generic demos are not run, because this practice makes their records
  itself with its own data (an invented client, a project, a handbook).
- **`scripts/upgrades.py`** defines `UPGRADES = {"<overlay>-<id>": fn(hub, actor)}`: what a new version of the overlay does
  to the records an older one left (below).
- Any other script holds actions, guards, checks, stand-ins and helpers the overlay's workflows name.

### A practice's words for a module's type (`[types.<TypeId>]`)

A module's record types are general: their keys are neutral and their words are the module's own. A practice that
builds on the module chooses its own, in its overlay's pack.toml, without replacing the type:

```toml
[types.ContractProposal]
key = "SBIR"                     # the "ID": the prefix of its records' keys (SBIR-1, SBIR-2...)
label = "SBIR proposal"
plural = "SBIR proposals"
summary = "A proposal for one SBIR topic."
```

Only `key`, `label`, `plural`, `summary` and `number` may be said. The first four are the module's text with those
lines set, nothing else changes; `number` is different (below): the type's text is not replaced. The four are installed as the overlay's replacement of the module's type (the same machinery as a type of the
same id in the overlay's own `types/`): the type gets a version of the practice's own, the module's later upgrades
leave it alone and `nova overlay status` flags it as overridden ("the module has a newer version" when the module's
text moved on; the overlay's own upgrade then brings the module's new text in, with the words kept, because the
overlay's text is always the module's current one with its words). Refused in words: a type no module the practice
builds on brings (a near name is offered), a type the practice defines itself in `types/` (change it there), a word
other than those four, a key that is not one to eight capital letters and digits starting with a letter, and the same
key given to two types. The core refuses the rest when the type goes in, as for any type: a key another type family
has (or ever gave its records), the practice's own code, and a **change of key once records exist** (a type keeps the
key its records were given; it says which one to write). So a practice sets its key before its first record, and an
existing practice that adopts a module's renamed type writes the key its records already have.

The contracts module is the usual example: `ContractBatch` and `ContractProposal` are kinds of the core's `Page` (owned in the
wiki: a batch by a space or a page, a proposal by its batch), and an overlay of an SBIR company names its key
`[types.ContractProposal] key = "SBIR"`. They extend `Page` and not the wiki's `WikiPage`, so each keeps its own data class, states
and workflow while sharing the wiki's tree.

#### The pattern of a number series (`number`)

A type's number series (`[number]`, e.g. a client number or an invoice number) is the module's; its **pattern** is the
practice's to say:

```toml
[types.Client]
number = "TW-{seq:04}"                # the module's own is CL-0001: this firm's clients are TW-0001, TW-0002...

[types.Invoice]
number = "TW-{year}-{seq:04}"         # the module's own is INV-2026-0001
```

The pattern is a `[number]` pattern (`{seq}` once, `{year}` and `{month}` of the record's date if the series has one,
letters, digits and `- / . _` between, 40 characters at most). It is set whether the module declares the series in the
type itself (`[number]`) or adds it to another module's type (`[also.number]` in an extension, as accounting does for crm's
`Client`), and it is **not** a replacement of the type: nothing is flagged as overridden, and it holds through every
module upgrade, because it is applied each time the type is read (`schema._parse`). It is pinned with the practice's other
settings (`Hub.PACK_CONFIG`, `type_numbers`), so a change goes through `nova overlay review` and `nova overlay upgrade`
like the rest of the overlay. Refused in words: a type no module gives a number series (nothing to set the pattern of),
and a pattern that is not one. The core refuses the rest when the type goes in (a pattern naming `{year}` for a series
with no date field). Say it before the first record: records keep the number they were given, and a new pattern starts a
series of its own, from 1.

### A practice's words for a module's role (`[role_words.<role id>]`)

A module's roles have names a module chooses; the practice that builds on it says its own, in its overlay's pack.toml, without
replacing the role:

```toml
[role_words.contracts-lead]
name = "SBIR lead"                       # shown wherever the role's name is: the members page, a transition's picker of who
description = "Runs the monthly SBIR review."   # may take the work
```

Only `name` (one line) and `description` may be said. The role's id and what it is granted stay the module's: a grant is
the module's own, and the practice gives the role to people. The words are pinned with the rest of the overlay
(`nova overlay review`, then `nova overlay upgrade` by a second policy owner): a hub that already has the role gets its new
name then (`role.words_set` on the track, with what it was), and a module upgrade that brings a new role names it
with the words at once. Refused in words: a role no module (or connector) the practice builds on brings (a near id is
offered), a role the overlay defines itself in `[[roles]]` (change it there), and a word other than those two. The table
is `[role_words.<id>]` and not `[roles.<id>]` because TOML reads `[roles.x]` after a `[[roles]]` as part of that role: an overlay with roles of its own
(the openteams one has some) could not say both.

### A module renames one of its types (`replaces_types`)

A module (or a connector, in `[connector]`) may rename a record type in an upgrade, and keep the records:

```toml
[module]
version = "8"
replaces_types = { ContractProposal = "SbirProposal", ContractBatch = "SbirBatch" }   # the new id = the id it had
```

Each new id is a type of the module's own and each old id one it no longer ships (refused otherwise, in words). On upgrade
(`nova module upgrade`), every record of the old type becomes one of the new **in place**, whatever its state: the same
record id, key (and counter, and number), links, versions and track; a sealed record too (a retype is not an edit: nothing
it says changes, so nothing is signed again, and what a person signed on it still covers it). One `record.retyped` event
is written for each record, on its new ref, naming the one it had (`data.from`). The old type is retired at once (the module
change was reviewed by two people); what names it is rewritten where it stands now: the records that point at one, their links,
titles, mentions, follows and live editing sessions, runs (done ones too), work under way, a member's saved filters, a
numbering series. What is history stays as it was (the track's events, the earlier versions of the records that pointed at
them) and keeps resolving: a record read by the ref it had is found, `Hub.refs_of` lists the refs a record has had, the
track queries of a record's history ask for all of them, and a type id that no longer exists answers as the type it became
(the module's workflows, skills and views the version changed are proposed as any change is, for a second policy owner to
approve; until then the active versions, which name the old type, work for the records they name). The pairs are kept (the
setting `type_renames`), so a second rename of the same type finds its way.

The upgrade is refused while the old type belongs to another module, or there are records of the new type already. The
keys stay with the records: a practice that has `SBIR-1` says `[types.ContractProposal] key = "SBIR"` in its overlay (above),
and the new type takes the key its records were given (the type's own default, `CP`, is what a new hub's records get).
Reached through `nova overlay upgrade`: the retype happens when the module is upgraded, the overlay's words come with the
overlay's own upgrade, which a second policy owner approves.

### Models off the premises (`[[models.hosted]]`)

Some models send what they are given off the premises:

- Claude, through the Anthropic API (`anthropic/<model>`);
- an Ollama model whose name ends in `cloud`, or an Ollama server that is not on the premises;
- a LiteLLM route that does not go to a server on the premises. Nova asks the proxy's `/model/info` where each
  route goes; a route it cannot place counts as off the premises.

An agent uses one only when both of these hold:

1. Nova's server allows it: `NOVA_ALLOW_EXTERNAL_MODELS=1`.
2. The practice has approved it for that agent, in one of two ways. Its overlay lists it:
1. Nova's server allows it: `NOVA_ALLOW_EXTERNAL_MODELS=1`, and for Claude has `ANTHROPIC_API_KEY` in its environment. Without the
   flag the agent's chat says its model is not one the practice allows it; without the key it says its model is not set up on
   this server. Both name what to set, and nothing is sent.
2. The practice's overlay lists it for that agent:

```toml
[[models.hosted]]
provider = "Anthropic"
region = "outside Canada"              # where it works on the data, as the pages say it
models = ["anthropic/claude-opus-5-5"]
agents = ["tax-agent", "bookkeeping-agent"]
```

Or, for Claude only, a second policy owner approves the agent's profile with that model (see
[customizing.md](customizing.md)): the approval is the practice's decision, and it lists the model for that agent
beside the overlay's, as Anthropic in region `us` (the API does not say where it runs). The track records it
(`agent.hosted_listed`: the agent, the model, who asked and who approved; never a key). An overlay's own listing needs no
such approval and is never lost.

**A file stays on the premises.** What goes off the premises is a record's values, never a file. An agent answered by
a model off the premises:

- is given, for each file its step carries, what the file is (its name, type and size) and nothing it says: no
  bytes, no words, no picture, nothing read from it;
- reads no field filled from a file (`from_file`), on a record or in a step;
- is refused a file's bytes, through the API too (`access.denied` on the track), and a mention gives it no file's
  words.

A document is read here: an agent whose models are on the premises (its `reading_model`, then its `model`) reads it,
and writes what it read into the record's fields; the agent off the premises works from those values. So a vision or
reading model off the premises is refused, and so is a profile whose `model` is off the premises and that names a
vision or reading model: an overlay that does either does not load.

**Who can change the list.** The list is part of the overlay's pinned settings, so only a reviewed upgrade of the overlay
changes it.

**What is refused.** Each of these is refused, whoever asks:

- a profile naming a model off the premises for an agent the overlay does not list;
- an overlay whose own agents name an unlisted model.

A new agent added on a model off the premises starts on Nova's local default. The model it asked for is proposed,
for a second policy owner to approve, like the skills and risk it asked for.

**On the pages.** The agent's page under **Team** offers a listed model with where it goes ("leaves the premises:
Anthropic, outside Canada"). With the server's switch off:

- the listed model is not offered;
- a step for an agent on it goes to people, saying why;
- a chat with it says why it cannot answer.

**On the track.** Each call to a model off the premises is written down:

- For a step, the runner writes `item.model_used` before it gives its answer, through
  `POST /api/items/<item>/model` as the agent holding the item. The event holds:
  - the step;
  - the model asked and the model that served the call;
  - the provider and region the overlay gives for it;
  - the tokens used;
  - how the call ended.
- If that event cannot be written, the item goes to people.
- For a chat turn, the chat writes `chat.model_used`.

**The residency wording.** `data_residency` stays where the practice keeps its data. When the overlay lists a model off
the premises, the pages no longer say "Data stays in Canada":

- The practice's facts say **Data is kept in** Canada and **Worked on off the premises by** Anthropic, outside
  Canada (a record's values, never a file).
- The sidebar says "data is kept in Canada; some values are worked on by Anthropic, outside Canada".

A client hears it on the portal through its privacy text and an upload's `notice` ([portal.md](portal.md)).

**Design the data classes first.** They decide what each agent can ever see. Give every agent the narrowest grants
that let it do its job. A scheduling agent needs demographics and appointments, nothing else.

## Record types

`types/*.toml` holds the first version of each record type: its fields, lifecycle, screens and signatures. The whole
language is in the docstring of `nova/schema.py`. A type's records are keyed in it:

```toml
id = "T1Return"
label = "T1 return"
key = "T1"            # its records are T1-1, T1-2...: one to eight capital letters and digits, starting with a letter
```

The key is given when a record is made, counted per type, and never changes. Work on the record shows it. A type
that sets no key takes one from its label (`Engagement`: `ENG`). Once records carry a key, the type keeps it: a
change, another type taking it (even after this one is retired), or the practice's code as a key is refused. The
key opens the record (`/T1-12`, the search box, `GET /api/keys/T1-12`, the MCP tool `find_by_key`).

A record may be keyed by the record it belongs to instead. The type names a required reference to one type and the
field of that type that holds the code:

```toml
# Engagement.toml                      # Client.toml
key = { from = "client.code" }         [[field]]
[[field]]                              name = "code"
name = "client"                        required = true
type = "reference"                     key_code = true
target = "Client"
required = true
```

A client coded `WEB` then has engagements keyed `WEB-1`, `WEB-2`, and one coded `OPS` has `OPS-1`: counted for each
code, never reused. Every use of a key works as before (`/WEB-2`, the search box, `[[WEB-2]]`, `find_by_key`, lists,
exports, the track). A code is one to eight capital letters and digits, starting with a letter. No two records share
one, and it is never a key a type has (or had) or the practice's code; writing one claims it at once, so no type is
given it later. A code may change only while no record is keyed by it (`WEB-1`); then it stays. A record that is
moved to another client is keyed anew in that write (`OPS-2`; `record.rekeyed` on the track names both), and its old
key still finds it. The types under such a type share its key (they set none of their own), so an audit and a review of
one client are `WEB-1` and `WEB-2`; a record converted within the family keeps its key unless it also moves to another
client. A type with no `from` is keyed exactly as above. A store of its own (a FHIR
server) keys nothing from a record.

A type whose records need a number of their own, in a series with no gaps (a document number), says so:

```toml
[number]
field = "number"                # a string field, not required: Nova writes it, and nobody else does
pattern = "INV-{year}-{seq:04}" # {seq} once ({seq:04}: at least four digits); {year}, {month}; letters, digits, - / . _
date = "issued_on"              # the date it reads (default: the type's date); needed when the pattern names one
when = ["sent"]                 # given by the move into one of these states (default: when the record is made)
scope = "account"               # optional: a required reference to one type; each record it names counts from 1
```

The number is the next in its series (each year or month the pattern names starts again at 1), taken in the write
that numbers the record, so a write that fails gives it back. It never changes, a record numbered by its date keeps
that date, and a numbered record is never converted into another type: no number is skipped or given twice. A series
goes on after the highest number its records already carry. Numbers are unique within the type, and find the record
as its key does (not in the address). Only Nova's own record store numbers records.

With `scope`, each record the scope names has a series of its own: an account's entries are numbered E-2026-0001
on, and so are another account's. A numbered record keeps its scope. A number is then unique only within its scope,
so it does not find a record alone; the record's key does.

### What a tree's page offers to add

A record of a tree type (one with a `parent`) lists what is under it, with an "Add a ... under this one" button for each
kind that may sit there, in a row under the heading. They come in the order of `adds`, a list of type ids the type puts
first (`adds = ["Page", "Procedure", "Note"]`); a kind it does not name follows, by label. Without `adds`, all
follow by label. A name that is no kind of the tree is skipped. `adds_when` is a condition over the record
(`adds_when = "record.status != 'done' and record.status != 'wont-do'"`): the buttons are offered only while it holds, so a closed record
is not offered new work under it (the rule that refuses it is a check).

### Following a record

A person follows a record with the Follow button on its page (and stops with Unfollow), and whoever comments on a
record follows it, unless they chose already. A type says whose records people follow without asking:

```toml
followers = ["reporter", "assignee"]   # member fields: the people in them follow its records
```

Each entry is a member field (one person or a list). A type under another inherits it. Whoever is named follows until
they press Unfollow; an agent never follows, even when a field names one.

A move, a comment or a change by someone else tells each follower, once: a notice in their inbox, naming the record by
its key (`REQ-12: 1 change`). A notice not yet acknowledged counts what happened since (`REQ-12: 3 changes`) instead of
a new one each time; acknowledging it starts afresh. It never says what changed: not the values, the comment or the
state moved to; whoever opens the record sees what they may read of it. Nobody is told of their own change, and
whoever may no longer read the record is told nothing more. Nova sends no email for this: a connector that delivers the
outbox is how email gets out.

### A type that a chat answer can be kept as: `[keep]`

A person may keep one answer an agent gave them in a chat as a record. The type says it can be made that way:

```toml
[keep]
text = "body"      # the markdown or text field the answer goes in
title = "title"    # the string field its first heading goes in
by = "owner"       # optional: the member field that says who kept it
```

Each is a field of one value that whoever may make the record may write (not one only a workflow or a move gives), and the
type is one a person makes by hand: not abstract, and not one a check makes a workflow's. A type under it inherits `[keep]`
and may say its own. The wiki's `WikiPage` says it.

Nothing is made for the agent. In the chat, under the agent's answer, each person who may make a record of the type is offered
"Keep as a wiki page" (the type's label). It opens the type's own create form, started with the answer: the title is its first
`# Heading` line (taken out of the text, with a short lead-in before it that is the agent talking to the person, such as "Here is
the plan:" or "I did not search Nova for this", which opens like a chat and is one or two short paragraphs; anything else before
it stays), else what the person asked just before the answer (its first sentence, or the question cut at a word, at most 80
characters, no trailing stop; never the answer's own first words, which are often chat filler); the text starts with a note that it was
kept from a conversation with the agent on that day, with a warning to check it when the agent read the web, and ends with a
Sources section for the addresses the text does not hold, each web address (http or https only) a link. `by` is the person. They change any word, and the record is made
when they press Create, by the same write as any record is, under their grants. The track has `chat.answer_kept` (ids and
counts, never words). See docs/customizing.md, "Talking to an agent".

### A file edited in the office suite

An attachment field that says `office = true` holds a file edited in the browser, together, in the office suite
(Collabora Online, over WOPI): an OpenDocument file (`.odt`, `.ods`, `.odp`). The capability is the field's, not the
type's (a core type names no module):

```toml
[[field]]
name = "file"
type = "attachment"
office = true
```

A person who may write the record, while its lifecycle does not lock it, sees **Edit together** beside the file and
**New document** (a blank text document, spreadsheet or presentation) in the field; a file saved in the editor is a new
blob, so each save is a new version of the record (its signatures, which cover the file, then no longer hold). A file in
an attachment field without `office` still opens to be read in the suite, never edited. `office` is for an attachment
field only. A type with a lifecycle `locked` state (a document in review or released) opens its file read-only.

### Words read from a file

A text field may hold the words of an attachment field's file, read by Nova when the file is attached:

```toml
[[field]]
name = "file"
type = "attachment"
[[field]]
name = "text"
type = "text"
from_file = "file"      # an attachment field of this type: one file, not a list
```

When a write names a new file in `file`, `text` is set to its words: a PDF's text layer, an OpenDocument or Word
file's text, or a plain text file (cut to the field's `max_length`). A write that also sets `text` itself keeps what
it says. A file with no words here (a scan, a photo) leaves `text` as it is: a step can show the picture to an agent
whose profile names a model that can see (`file:<field>` in its context, see the workflows guide), or a person
types what it says.

### Types under types

A type may extend another: one of the core's base types (`Record`, `Page`, `Subject`, `Booking`...), a module's type, or
an overlay's own. Every type is a `Record` at the top of its chain; `Page` is an abstract record that puts every type under
it in one tree. It is its parent and more, and a chain runs from a core base through as many as eight types, never in a loop:

```toml
id = "Party"            # the parent: no record is ever only a Party
abstract = true
extends = "Subject"
data_class = "contacts"
key = "PTY"
[base]
name = "name"
[[field]]
name = "name"
required = true
[[field]]
name = "email"

# types/Person.toml
id = "Person"
extends = "Party"
[[field]]
name = "birth_date"      # its own
type = "date"
[[field]]
name = "email"           # its parent's, narrowed
required = true
```

- **It inherits everything.** The parent's fields come first, then its own; its checks, signatures, links, unique keys
  and screens are added to the parent's (a screen of the same id replaces the parent's; a parent's screen it keeps
  gets a last tab, named by its label, of the fields it adds, so its own fields are on every form). Its id, label,
  plural, slug and `abstract` are its own.
- **It never changes what is its parent's.** Its data class, `[base]`, lifecycle, `[number]`, `reverses`,
  `covers`, `[period]`, `[closing]`, `[members]`, `[access]`, `part_of`, `hidden`, `parent`, `[consent]`, `[booking]`, `standard`, `strict`,
  `subject`, `active`, `date`, `flag` and `version` are the parent's; saying another is refused. A signature or link meaning what
  one of the parent's means is refused.
- **Its owner is inherited and may be narrowed.** `owner = "..."` (a type or a list) is its parent's unless it names some of
  the parent's owners (a subset), never others; its `owned_by` reference narrows with it.
  A family may make its owners its tree (`parent = "owned_by"` on the type that every kind of the family extends): an epic's stories and
  their subtasks are then one tree, the types of the family walk it together, and a widget's `via = "owned_by"` reads every record below
  the one it is of. The owner's scope (`[access]`, `[members]`) reaches every record it owns, listed or hidden, to any depth.
- **An owned record in a tree is owned by what it sits under.** A type with an `owner` that may be a record of its own tree
  (`owner = ["WikiSpace", "WikiPage"]` and a `parent` that targets pages) has its owner and its parent as one record when it
  sits under a page: naming the page as the parent makes it the owner (and the owner, the parent); a record moved to an owner
  outside the tree (a space) sits at the top. Both given and different is the type's own check's to refuse (the wiki's
  `wiki.page-tree`). The tree's navigator lists the records outside it that own its pages (the wiki's spaces), in place of its top
  pages. A type under another keeps the parent's data class, lifecycle and parent field, so a kind of page with a class and states
  of its own (the contracts module's SBIR batch) extends `Page` and says the same owners itself.
- **Links are permitted by the type.** A type lists the link kinds it permits and the types each may point at:
  `[links]` with `links.blocks = ["Story", "Bug"]` (or `links.blocks = { to = [...], many = false, back = "Blocked by" }`),
  or `[[link]]` with `rel`, `to`, `many`, `label`, `help`, `back`; both are one list. A type under another has its
  parent's links, adds its own, and may name a parent's rel again to narrow it: to some of its targets (or types under
  them), or to a single one; never to more. The core checks each link when it is made and refuses an unpermitted one;
  making or removing one is written on the track of both records, and each shows it (a backlink). A module's type
  points only at the core's types (`Record` for any record), its own module's and those of the modules it requires;
  `to = ["*"]` is for a practice's own types. A module's `extends/types/<Type>.toml` may add `[links]` or `[[link]]`
  to a type another module owns, reaching as far as the adding module does.
- **Its workflow is its own when it names one** (`workflow = { id = "..." }`), else its parent's: a kind of record that walks
  a workflow of its own (an epic among issues) names it, over the same lifecycle states, and neither its parent's workflow
  nor the scope record's choice of one (`workflow.from`) applies to it. The workflow must be about it (`record`), and its
  states are states of the lifecycle it shares.
- **A field named again is narrowed.** It gives only what it changes: it may make the field required, give fewer
  choices (not of the lifecycle's field), tighten `min`, `max`, `max_length` or a table's rows, let fewer roles be
  picked, point at types under the parent's target, and say its own label, help or default. Its type, path, list-ness,
  data class, `by`, `pin`, scale and unit stay. A field of the core base the parent did not write is the base's.
- **Its key is its parent's** unless it sets its own: a family shares one count (`PTY-1` a person, `PTY-2` another).
- **Any type may be abstract** (`abstract = true`): nothing creates a record of it, whoever asks (a person, an agent, a
  workflow, a conversion). Its records are of the types under it, and a reference to it takes any of them. A type
  that had records before it became abstract keeps them: they are read and found as before, and change only by
  moving each to a type under it (the approval note counts them).
- **A parent's change holds for its family.** A new version is checked with every type under it read again under it,
  and refused if one would no longer hold ("Person would no longer hold: ..."). A type with types under it is not
  retired. A chain has no loops.
- A module's type extends only the core's types, its own and those of the modules it `requires`. A Nova install on the Medplum
  store reads a type under a core base only.

**Naming a type takes in its family**, the type and every type under it, wherever it is named:

| Where it is named | What counts |
|---|---|
| a reference's `target`, a `[[link]]`'s `to`, `parent`, `part_of`, `covers` | a record of any type in the family |
| its list, search and search words; an export of its list | the family's records, each saying its own type |
| a view's `type` (and a reference a view follows) | the family's records, read by the named type's fields |
| a workflow's `record`, its `record.<change>:<Type>` trigger, `for_each` | a record of any type in the family: an event about a record is about its own type and each type above it |
| a data class's types, a grant, a directive's withheld `types` | the family's records |
| its MCP tools | `search_` and `read_` find the family's; `read_party` with a person's id reads the person |

A reference that names a type above a record's own (`Party/7f3a` for a person) finds it. A record is stored, and its
page is, as its own type. An abstract type has no `create_` tool, and a workflow whose `record` is abstract works only
on records that exist (`new_record` is refused). A type that names a workflow about an abstract type above it
(`workflow = "<id>"`, the workflow's `record` the abstract type) walks its own records with it: the workflow starts
on each record of each type under that one, and gives each its moves.

**A family shares what makes a record one of a kind.**

- **Its key and counter**, for the types that set no key of their own (one keyed `from` a record shares that, and
  keeps each code's counter, whichever type of the family a record is).
- **Its number.** `[number]` is the top type's, so its series is too: a person and an organisation under `Party` take
  `P-001`, `P-002` from one count, and no two records of the family have the same number.
- **Each unique key**, across the family of the type that set it: `unique = ["code"]` on `Party` holds between a
  person and an organisation; `unique = ["email"]` on `Org` only between organisations.
- **Its ids.** No two records of the family share an id, so `Party/7f3a` names one record. Duplicates at registration,
  and a `[[title]]` in formatted text, are looked for across the family.

**A record moved within its family is the same record.** Converting it into another type of the family (a party filed
as the person it is) keeps its id, its key (when the new type has the same) and its number. Into a type of the family
with a key of its own, it is given that key, and its old key still finds it. Into another family, it is given its new
type's key, and a numbered record is not moved.

### A workflow chosen by a scope record

A type's workflow need not be one for all its records. `workflow = { id = "<default>", from = "<reference field>.<choice
field>" }` leaves the choice to the record the reference names, its **scope** (a client, a team, a ledger): that
record's choice field lists the workflows its records may follow, and the one it holds is theirs.

```toml
# types/Engagement.toml (abstract: the types under it share the rule)
workflow = { id = "engagement-simple", from = "client.workflow" }   # the id is the default
[[field]]
name = "client"
type = "reference"
target = "Client"

# types/Client.toml
[[field]]
name = "workflow"
type = "choice"
choices = ["engagement-simple", "engagement-review"]   # each an approved workflow, with its own version
```

The same scope may also key its records (`key = { from = "client.code" }`, above): the client's code and its choice of
workflow are two fields of one record, and a record moved to another client takes both in the one write.

- **What each choice must be.** The default and every choice is an approved workflow about the type (or one above
  it), written as states and edges, using only values of the type's state field, starting where the type starts and
  fitting it (`catalog.lifecycle_fit`, as for a type's own workflow). A state two of them share has the same label
  and tone in both, so labels, lists and history stay the type's. A scope type's change, or a workflow's, that breaks
  any of this is refused in words, as is a type's own.
- **A record keeps the workflow it was given** (`records.workflow`, also in its `meta.workflow`): its scope's choice
  when it was made, else the default. `Hub.type_for(type, record)` is the type as that record has it, with the moves of
  its workflow; every page, tool and check that has the record at hand reads it so. A type with no `from` is its own
  `type_for`, and nothing about it changes. A record made before its type had `from` follows the default until its
  scope's choice is applied when its type's workflows are next walked.
- **A hand-over** happens when a scope's choice changes (each record pointing at it that follows another workflow),
  or a record's reference moves it to a scope that chooses another (where that scope also has another code, the record
  is keyed anew in the same write and transaction: both or neither). The old workflow's open run stops, saying why
  (`run.stopped`); the record follows the new workflow (no new version, `record.handed_over` on the track); and the
  new workflow starts where the record is, with the work of the state it is in. A record in a final state keeps its
  workflow. A new workflow with no state for where a record is refuses the change, naming the state: move the record
  to a state both have first.
- **A run started because of a condition ends when the record no longer meets it.** An event workflow about a record
  may say `trigger.where` (over `record`, and `scope`: the record its type is keyed from) and `trigger.ends_when_not =
  true`: it starts only for a record the condition holds for, and on each save of the record a run nobody has begun
  (no work of it claimed and kept, held, taken over, passed on, answered or decided: a claim given back, or an agent's escalated to people, is not a beginning) whose record no longer meets the condition is
  withdrawn (`run.stopped`, "withdrawn: the record no longer meets its start condition"). So a companion started for a
  record in a scope that asks for it (`scope.<flag> == true`) is withdrawn when the record moves to a scope that does not;
  once its work is begun it is left to the people on it.
- **A workflow a scope lists, or a record follows, is not retired.**
- It is for the hub's own store; a FHIR server keeps no scope's choice.

### Access scoped to a record's members

Reading a type is all-or-nothing by data class. A second question is often "is this *your* client?". A type that lists
its **members** is a **scope**; a type under it (and its parts) is seen only by those members. It is the inverse of a
subject's directive (who is kept out): here the record names who is let in. It only narrows: reading still needs the
data class, and membership grants nothing by itself.

```toml
# types/Client.toml, the scope                 # types/Engagement.toml (abstract: the types under it share the rule)
[members]                                      [access]
field = "people"        # a member field,      scope = "client"    # a required reference to one scope record
                        #   list = true
override = ["auditor"]  # roles that reach every record of this type
restricted = "private"  # optional boolean field: only a record with it true is limited
```

- **Who sees what.** A record under a scope is seen by the members its scope record lists (people and agents, one
  list) and by whoever holds one of the scope type's `override` roles (a person or an agent: a role is a role). The scope
  record itself is seen by the same. A record with an `owner` (a part, or a record listed in its own right, as an issue is under its epic and its project) takes its owner's scope with no `[access]` of its own, to any depth; the owner records are followed when it moves.
  A type under a scope type is a scope too (`[members]` is its parent's, as `[access]` is); a record of a scoped type
  that names no scope (made before the field was required) is open to its readers.
- **Nothing hides on upgrade.** With a `restricted` field only a scope that has it true is limited, the others stay open
  to every reader of the data class; make them limited one by one, or by an import, under the track. With none, every
  scope is limited and an empty list means only the override roles (a type is not accepted while a record lists nobody).
  A type's change reports in its impact who would lose sight, and gives every record its scope column in the approval.
- **What a person who is out of reach gets.** By address (a link, the API) a refusal in words: "You are not a member of
  this client, so you may not open this audit. Ask someone on the client to add you." (the scope's name is never given),
  recorded as `access.denied` with the record and the scope's **type**. Everywhere else the record is a stub
  (`meta.withheld = {whole, scope}`: type and id only, no key, no title fields, no scope), named "Audit in a client you
  are not in"; a list, a search and a count leave it out.
- **Writing.** A person changes only a record they reach ("<Name> may not change this audit: not a member of the
  client."), adds to a scope they are in ("...may not add an audit to a client they are not a member of."), and moves a
  record to another scope only with reach to both ("...may not move this audit to another client: not a member of
  it."). The hub's own automation (a workflow step, an import, an overlay or module upgrade) is not limited. A member field on a
  record whose scope lists its members, limited or open (a reviewer, an issue's assignee), offers and names only those
  members and holders of the override role: a form's picker leaves the others out, and a save that adds anyone else, by
  hand or over the API, is refused ("Reviewer: Dr. Liam Fraser is not a member of this client, so cannot be picked");
  whoever the field already names stays and is shown, so saving the other fields is never blocked. A member field
  that starts as the person making the record (`default = "me"`, who raised it) is not limited to the listed members,
  but under a scope that limits who may read it still offers and accepts only people who can read the scope. Taking the last member
  off a limited scope is refused ("a client needs at least one member") unless the writer holds an override role.
- **Kept in the database.** Each record of a scoped type has `scope` (its scope record; a part: its owner's, which
  follows the owner when it moves, in the same write; a scope record: itself) and a scope record has `scope_members` and
  `scope_closed`, written with it: a change of members is one write and no record under it is touched. `Hub.reach(member)`
  is built for one request (nothing is kept between requests, so a removal takes effect on the next one), and
  `.filter()` is the database condition for a query. `verify` fails if a column disagrees with its record
  (`LocalRecordStore.give_scopes` writes them anew).
- **Refused in words.** Both only in Nova's own store (a FHIR server cannot be filtered in the query); `field` is a
  member field that holds a list; `override` names real roles; `[access] scope` is a required reference of one value that
  points at scope types and nothing else; one hop only (a scope is never under a scope, an owned record has no `[access]`); and no
  portal kind, upload or checklist is about a record in a scope (a person on the portal is no member).
- **What it is not.** No team or role in the list (people and agents), no levels of membership (what a person may do is
  roles and fields), no implicit reach for a policy owner or admin (name the role), no default reach for agents. The
  track page is the auditor's and is not limited by it.

### Sign-off that holds

A state can be **final**: once a record is in it, nothing changes it, not a person, its workflow, an overlay or module upgrade or a
signature's move, and no move leaves it (`from = ["*"]` does not match it). A final state is locked too. A record in
one is corrected by another record of its type that reverses it:

```toml
reverses = "reversal_of"        # a reference field to this same type, not required
[lifecycle]
final = ["posted"]
```

The reversing record reverses one that is final, that no other record reverses, and which one it reverses never
changes. The record page offers "Reverse it": the new record's form holds a copy of the final one's values. What the
reversal changes (a sign, say) is the module's or overlay's to say, in its form or its workflow; the core copies. The copy leaves
out a unique key's fields that are not required (a key given by another system, say), since the whole key copied
would be refused as the record it reverses.

A reference can **pin** what it refers to: it keeps the record's version and hash as they were when it was given.

```toml
[[field]]
name = "counted"
type = "reference"
target = ["Slip"]
list = true
pin = true                      # one field (list = true for several), not a path through a list
```

The page names the version a pin keeps as its readers know it: where the pinned type names the field it numbers its
versions by (`version = "revision"`, a document's revision), by that field as the version held it ("revision 4");
else by Nova's count of the record's writes ("version 1"). A later write keeps the pin whatever it says; only
"Use revision 5" ("Use version M"; "Use it as it is now" where the number is the same) on the record page
(`Hub.repin`) moves it on. A signature on the record covers what it pins, and the parts its type **covers**
(`covers = ["Line"]`, part types whose `part_of` points here): a change to either leaves the signature not current. A
pinned record is covered where it was in its lifecycle too, so moving it (a document sent back to be read again) is
such a change. The record is not signed while a pin is behind. While the record is locked people do not add or
change the parts it covers (its workflow still does); while it is final no one does. A type with no pins and no
`covers` is signed exactly as before.

What a workflow writes on a record as its **note** (`note = true`, on a field `by = "workflow"`: the verification
that traces a requirement and its result, a part's stock on hand, a document's next review date) is not what the
record says, so a signature does not cover it: the trace written on an approved requirement leaves its approval on
this version. Neither does where the record is in its lifecycle: a signed decision covers the record as its own run
left it carrying the decision out, whatever moved it or noted on it since. A real change (the requirement revised
under a change order, by its own run as well once anything else has written) leaves it on an earlier version; one
changed back is covered again, as for a plain signature, which compares what the record says. A note is one field, not a
pin, a stamp or a path through a list, and a type under another keeps its parent's. A table's column only a workflow
writes may be a note too (below): a signature covers each row without it.

```toml
[[field]]
name = "verification"
type = "reference"
target = ["Verification"]
by = "workflow"
note = true
```

A **closed period** keeps everything dated in it as it was. One type says what closes it, another closes it:

```toml
# on the dated type
[period]
closed_by = "PeriodClose"       # a type with [closing]
date = "posted_on"              # a required date or datetime (default: the type's date)
scope = "book"                  # optional: a reference; a close reaches only records with its own

# on the closing type
[closing]
through = "through"             # its required date: the last day it closes
states = ["closed"]             # it closes while in these
scope = "book"                  # names the same type as the period's scope
```

While a close is in one of its closing states, nothing dated on or before its `through` is written, moved into the
period or out of it, by anyone. A closing state is locked, nothing changes a close in it, and every transition out
of one carries `sign`: only a signed move reopens a period.

### Exact numbers

A `decimal` field keeps an exact number with a set number of places, as a `number` field keeps a float:

```toml
[[field]]
name = "amount"
type = "decimal"
scale = 2                       # places, a whole number from 0 to 10 (required)
unit = "CAD"                    # optional, at most 20 characters, shown beside the value (also on a number field)
min = 0                         # bounds are exact too
```

A value is rounded half up (away from zero) to its places when it is written, whoever writes it: 12.345 is 12.35,
-2.345 is -2.35, "1,234.5" is 1234.50, and -0.00 is 0.00. True or false, NaN, infinity, words and more than 15
digits are refused, saying how to write one. It is stored exact (MongoDB's Decimal128), so it reads back with its
places, 12.30 and not 12.3; writing the same number again (12.3 over 12.30) changes nothing, so a signature over it
stays current. JSON (the API, MCP, exports, a backup) carries it as its exact text, `"12.30"`; FHIR, whose decimal is
a JSON number, gets a number. A condition compares it as a number (a stored 0.10 is 0.1), and Python block code is
given it as a `Decimal`. There is no currency key: a module that keeps one says so with a field and a check.

### Tables

A `table` field holds rows (line items), each the same few columns:

```toml
[[field]]
name = "lines"
type = "table"
min_rows = 1                    # optional
max_rows = 200                  # optional, at most 1000 (the default)
[[field.column]]                # a field without a path: string, text, number, decimal, boolean, date, datetime,
name = "item"                   # choice, member or reference; never another table
type = "reference"
target = ["Item"]
[[field.column]]
name = "amount"
type = "decimal"
scale = 2
required = true                 # in every row
```

Every row is checked against its columns ("Lines, row 2: What is required"); a cell that is no column is refused, and
decimal cells are rounded in every row. A column is read at `lines.*.amount`, so a reference column links its record
(by the column's name) as a reference field does. The form shows a grid, a row left blank being dropped, each row with a
Remove button (it clears the row, which is then dropped when the form is saved); a column that says `row_key = true` is the
one a row cannot do without, so a row left without it is dropped as a blank one is (the draft stories of an epic: blank the
story's title to take the row out), where a column that is only `required` refuses the row. The record
page shows a table; a list, CSV or spreadsheet shows "2 rows" in its cell.

A column may say `by = "workflow"` (what came in against an order's line): only a workflow writes it. The form's grid
and the MCP tools' inputs leave it out, the record page shows it, and a person's write that sets or changes it is
refused ("Lines: Received and Accepted change only through a workflow"). People still add rows and take them out: a
row taken out takes its values with it, and each row kept keeps its own, in its order (the form keeps them for it; a
tool's rows, which cannot say them, replace the table's). Otherwise a column takes its table's `by`.

Such a column (or any column of a table that says `by = "workflow"`) may also say `note = true`, as a field may: it is
the workflow's note on each row, not what the row says, so a signature covers every row without it. The receipts
against an approved order count `received` and `accepted` on its lines (and `open_lines`, a note field), and its
approval stays on this version through to complete; a line's part, quantity or price changed after it leaves the
approval on an earlier version, as before. A column a person writes is not a note ("note is for a field only a
workflow writes").

### A field that starts a new record's form

A date, member or yes-or-no field may say what a new record's form starts it with:

```toml
[[field]]
name = "on"
type = "date"
default = "today"         # the practice's today

[[field]]
name = "who"
type = "member"
default = "me"            # whoever is making the record, when a person

[[field]]
name = "private"
type = "boolean"
default = true            # the form starts at Yes (true or false)
```

It is the form only: a record made another way (the API, a workflow, an agent) takes what it is given, an edit shows what
the record holds, and a form shown again after a refusal keeps what was typed. A value in the address (`?who=lee`) wins.
Anything else, or a field of another type, is refused: "default is for a date field (default = "today") or a member field
(default = "me", ...) or a yes-or-no field (default = true or false)".

### A field only some people change (`change_by`)

A field may say who changes it once its record exists:

```toml
[[field]]
name = "sharers"
type = "member"
list = true
change_by = { fields = ["owner"], roles = ["physician"] }
```

A write that changes the field is refused ("Sharers: only the owner or a physician may change it") unless its writer is
named in one of those fields **as the record stood before the write** (so a write cannot name its writer the owner and
change the field at once) or holds one of the roles. `fields` are member fields of the record of one value. Whoever may
write the record still changes everything else on it. A record is made with the field as its maker gives it; Nova's own
automation, a workflow's write and an upgrade are not limited. A role it names must exist.

### Naming what leaving a choice empty means (`empty`)

An optional choice's form offers an empty option, which says "None" (or "Not set" where one of the choices is itself
None). A field says what leaving it empty means in its own words with `empty`, at most 60 characters, on a type's field
and on a step's field in a workflow alike; the stored value stays empty:

```toml
[[state.work.fields]]
name = "move_to"
type = "choice"
choices_from = "provider_batches"
empty = "Left unplaced"         # the option that picks none of them, in the dialog's own words
```

On a step's field `empty` is for a choice (anything else is refused: "empty is a few words (at most 60) for what leaving a
choice empty means").

A list of a type's records shows no column for the field its title is wholly made of (`title = "{name}"`: the title column
shows it), and, for a type keyed from another record (`key = { from = "client.code" }`), names that record first.

### A reference that shares a scope

A reference field may say that the record it names has the same value of another field as this record:

```toml
[[field]]
name = "site"
type = "reference"
target = ["Site"]

[[field]]
name = "crate"
type = "reference"
target = ["Crate"]
same = "site"             # a Crate of the same site: its own `site` is this record's
```

The named field is one value of this type, and each type the reference may point at has a field of that name and kind.
Every write keeps it, whoever writes it, when it adds the reference or changes the field it shares (an upgrade, and a
record kept as it was, do not run it): "Crate: Crate 3 is not of the same site as this parcel: choose a crate of its own
site". When the write changed the field they share and kept the reference, it says what to do about it: "Crate: Crate 3
is not of the same site as this parcel: clear crate or choose a crate of its own site" (the record's form clears the
reference and changes the field in one save). A `[[check]]` reads only its own record, so it cannot say this.

The other way round, a record that others name through a `same` reference does not change the field it shares while any
of them is left at the old value: a bin moved to another depot with cartons still naming it is refused, naming the first
few ("Depot: CAR-1 a, CAR-2 b have this bin as their bin, in its old depot: clear bin on them first"). Nothing is moved
for them: they are cleared first, or moved to the same depot, in their own saves.

### How a reference is held

A reference field holds `{ reference = "Type/id" }` (with `display`, `version` and `sha256` beside it when it has
them) or the plain text `"Type/id"`: a form sends the text, a workflow step, an import and most demos the
object. A type that says `object_references = true` holds the object whoever wrote it: a write that gives the text is
held as the object, for a field, each item of a list of references and a table's column alike, and the type's records
under it (`extends`) do the same. What reads such a type's references (`{{record.client.reference}}`, a link
pre-filled on a form, a comparison) reads one shape. A type that does not say it keeps a reference as it was given, so a
code that reads the text keeps working (the inventory module's, say).

Either shape reads through `.reference` in a placeholder or a condition: a record that holds the text answers
`{{record.client.reference}}` with the same `Type/id`. A record written before a type said `object_references` is held
as the object the next time it is saved.

### Checks

A type's `[[check]]` is a rule every write of its records keeps, whoever writes (a person, the API, MCP, a workflow,
Nova itself); an upgrade does not run it, as it does not run `unique`:

```toml
[[check]]
when = "count(record.lines.*) > 0"                    # optional: the check applies while this holds
must = "record.amount == sum(record.lines.*.amount)"
message = "the amount is the sum of its lines"         # the refusal, in the module's words
```

A check may instead name code, for a rule a condition cannot say, such as one that reads another record
(`code = "project-management.parent-is-open"`: a `CHECKS` function of the module's `pack.py` (or an overlay script), given the record as it would
be written and, as `before`, as it was, none for a new one). It says what does not hold itself, so it has no `must` or
`message`.

A check reads the record's fields by name (`record.<field>`, wherever its path puts it) and `today`. A check that
reads only fields a person never gives (`by = "workflow"` or `"move"`, a stamp, the number) and does not hold without
them makes the type a workflow's to make: no page offers anyone New or Create for it, nor MCP a create tool, and its
create form's address says who makes one, in the check's words (dms's training record, which document control makes,
is one). A move can have checks of its own, kept by whoever makes the move, a person's step that would make it
included (the step is not finished):

```toml
[[lifecycle.transition]]
from = ["in-review"]
to = "approved"
[[lifecycle.transition.check]]
must = "count(parts.Point.*, it.record.status != 'closed') == 0"
message = "every review point is closed"
[[lifecycle.transition.check]]
must = "count(parts.Point.*, 'I checked it' in it.signed) == count(parts.Point.*)"
message = "every review point is signed"
```

Only a move's check reads its record's parts, `parts.<part type>.*` (a type whose `part_of` points here), each with
its `record` and `signed` (the meanings of its current signatures). It can also read the records that point at it,
`linked.<type>.<reference field>.*`: the records of that type (its family) whose field names this one, one reference
or an item of a list (`list.*`), each with its `record` and `signed` the same way. A project waits for its
requirements (plm's), and a requirement for a verification that passed and was reviewed:

```toml
[[lifecycle.transition.check]]
must = "count(linked.Requirement.of.*, it.record.status != 'verified' and it.record.status != 'obsolete') == 0"
message = "every requirement of it is verified"

[[lifecycle.transition.check]]   # on the Requirement's move to verified
must = "count(linked.Verification.requirement.*, 'I confirm this verification passed' in it.signed) > 0"
message = "a verification of it has passed and been reviewed"
```

The field must be a reference that can point at this type. Both are read for Nova, whatever the mover may see;
the mover is told only the message. A record's own `[[check]]` reads neither: a part, or a record pointing at it, is
written apart from it. A workflow's edge into the state keeps the same checks.

A rule a condition cannot say, such as one that reads the practice's settings, is a move's check that names code: a
function in the `pack.py` of the module (or the overlay script) that brings it (`CHECKS`, below). It says itself what does not hold, so
it has no `must` or `message`; `when` still limits it. qms holds a management review to the inputs the practice names
(`[practice.qms] review_inputs_required`) this way:

```toml
[[lifecycle.transition.check]]
code = "qms.review-inputs"        # "to move a management review to approval: ... (not yet: Feedback, Audits)"
```

A check that is not loaded (its code waits for review, or nothing brings it) refuses the move: it is never made
unchecked. Only a move's check names code.

A move can also record who made it and when (`stamp`):

```toml
[[lifecycle.transition]]
from = ["in-review"]
to = "approved"
stamp = ["reviewed_by", "reviewed_on"]   # a member field, a date or a time
[[lifecycle.transition.check]]
must = "record.reviewed_by != record.prepared_by"
message = "whoever prepared it does not approve it"
```

The move sets each stamped field in its own write: a member field to whoever made the move (for a move a workflow's
step makes, whoever did the step; none, for an automation of its own), a date to the practice's today, a time to now.
A signature that makes the move covers what it stamps. Nothing else writes a stamped field, not a person, a workflow
or a tool (only an import that brings a record in as it was), so it always names who made the move; it is off every
form, it is not asked for, and it is one value (not a list, not the state). The move's checks read the record as
stamped, so a check can keep two moves apart, as above.

A move can say who makes it (`only_by`): `only_by = { fields = ["owner"], roles = ["wiki-owner"] }` on a transition lets
only a member named in one of those fields **as the record stands before the move**, or one holding one of the roles,
make it by hand; anyone else is refused in words that name who may ("only the owner or the wiki owner role may move it to
published (Publish)"), and the record's page does not offer the move to them (it lists it under what they may not do, with
why). `fields` are member fields of the record of one value; a role it names must exist. A workflow's own move, Nova's
automation and an upgrade are not limited. The wiki uses it for Publish: a draft page is published by its owner or a
wiki owner.

A move can have code work out fields it writes (`writes`): `WRITES` in a module's pack.py or an overlay's script, `fn(record, ...)`,
given the record as it would be once moved (by its field names, as stored) and `hub`, `ref`, `today` and `record_type`
when it takes them. It returns `{field: value}`, which the move writes in its own write, so a signature that makes it
covers them (the project-management module composes a release's kept notes again from its issues as the release is moved to
released). It reads and never writes elsewhere; it runs for a move made by hand; a field that is not the type's, or is
its state, is refused; code that is not loaded refuses the move.

```toml
[[lifecycle.transition]]
from = ["unreleased"]
to = "released"
writes = "project-management.release-notes"
```

A date the mover gives, but that is most often today, starts there on the move's screen (`today`): each is a date the
move asks for, and it starts at the practice's today while the record holds none. The mover may change it; nothing is
written until the move is made. qms records a management review as held this way:

```toml
[[lifecycle.transition]]
from = ["preparing"]
to = "held"
asks = ["held_on", "attendees"]
today = ["held_on"]               # "Held on" starts at today; a review held last week says so
```

A field a later step decides is given by the move that asks for it, never at create or in a plain edit (`by =
"move"`):

```toml
[[field]]
name = "us_report"
label = "Report to the FDA"
type = "choice"
choices = ["none", "fda-30", "fda-5"]
by = "move"                     # asked by "Decide reportability", which is signed

[[lifecycle.transition]]
from = ["reportability"]
to = "investigation"
asks = ["us_report"]
sign = "Reportability decided"
```

Such a field is not on the create or the edit form (nor on a create or edit screen), and a new record or a plain edit
that changes it is refused: only a move that asks for it (its `asks`, `requires` or screen) writes it, in that move's
own write, so what a signed move decided stays as it was signed. A workflow step and an import may write it too. A
move must ask for it, and it is not required. A field inside one a workflow writes (`reports.*` of a `by =
"workflow"` list) is the workflow's: off every form as well.

A signature may say who does not give it (`not_by`), by the record's own people: `record.editors` (whoever wrote the
record as it stands), `record.<reference field>.editors` (whoever wrote a record it names) and `record.<member
field>` (whoever that field names, one or a list):

```toml
[[signature]]
meaning = "Reviewed"
roles = ["manager", "partner"]
not_by = ["record.editors", "record.prepared_by", "record.team"]
```

It holds wherever the signature is given: signing on the record page or the API, and a move that is signed with that
meaning. The sign tab leaves out a meaning it keeps you from, and says why. A workflow step's `not_by` takes the same
names.

Conditions, here and everywhere, add, subtract, multiply and divide exactly (`0.1 + 0.2 == 0.3`), in brackets too;
anything over a missing value or text is null, as is dividing by zero. `sum`, `min`, `max` and `count` read every
item of a list (`sum(record.lines.*.amount)`), or a value or condition over each, `it` being the item
(`sum(record.lines.*, it.qty * it.price)`); a sum of nothing is 0, and min or max of nothing is null. A list read
any other way is refused. `round(x, 2)` rounds half up. A date is written in quotes (`'2025-01-31'`); `today + 30d`
still moves one.

## Views

A view (`views/<id>.toml`) is a page of widgets on a 12-column grid. Whoever opens it sees only what they may see.

```toml
id = "orders"
title = "Orders"
nav = true                    # in the sidebar (the default; nav = false keeps it off the sidebar)
roles = ["manager"]           # who sees it and may open it, by its address too; none: everyone (a policy owner always)

[[widget]]
kind = "line"                 # count, table, list, board, chart, line, history, tree, timeline, links
type = "Order"
measure = "sum(total)"        # sum, avg, min or max of a number; none: how many
x = "placed_on:month"         # a date, by day, week, month, quarter or year
series = "customer.owner"     # a line for each (at most 8; the rest are Other)
where = "record.status != 'void'"
grid = { x = 0, y = 0, w = 12, h = 4 }
```

| Key | Means |
|---|---|
| `kind` | `count` a number; `table`, `list`; `board` a column per value; `chart` a bar per value; `line` a number over time; `history` a count or total on each day of a window; `tree` an outline of a type with a parent; `timeline` records as bars over time; `links` places to go |
| `source` | `records` (the default), `items`, `runs` or `signatures` |
| `type` | the record type (for records: required; for sign-offs: those on that type, else on every type the reader may read) |
| `where` | a condition over `record` (records) or `row` (the rest) |
| `columns`, `sort`, `descending`, `limit` | a table's or list's columns, its order, and at most how many rows (25, up to 1000) |
| `group_by` | a board's columns, a chart's bars, a timeline's bands |
| `lanes` | a board only: a row of columns for each value of this field (as it is, not a date by month), the ones with no value last as "None" ("Unassigned" for a person field). A row is titled as a card shows the field: a person by name, a reference by its record's key and title, a choice by its label; the rows are in the order of those titles. A card is dragged to the columns of its own row; the field is not the one that makes the columns |
| `order` | `"rank"`, for a list or board of records: the order people gave them by dragging (see Manual order, below) |
| `sections`, `unsectioned` | a list in manual order, split by a reference field, and the words for the last section (the rows that point at none) |
| `start`, `end` | a timeline's two date fields (dates or times of the type): a bar runs from one to the other, both days included |
| `measure` | `sum(path)`, `avg(path)`, `min(path)` or `max(path)` (min and max also of a date); on a number, a chart or a line; `sum(a - b)` a net of two |
| `rows` | a table of the type (`"lines"`): a number, a chart or a line of records counts each of its rows once |
| `x`, `series` | a line's date and what it draws a line for |
| `days`, `window`, `kept`, `stack`, `guide` | a history chart's days: the last `days` (up to 366), or `window = { from, to }` (each end a day, `today`, or `of.<field>`, or a list of them: the first set); `kept` with `via` keeps counting what left the viewed record; `group_by` with `stack = true` piles its values up; `guide = true` draws a line from the total as the window opened to zero |
| `workflow`, `role`, `status` | for work items and runs (work items are work: a notice, such as the one telling someone their work was moved, is listed only when `where` names `row.kind`) |
| `links` | `[{ label, href }]` for `links` |
| `grid` | `{ x, y, w, h }`; no two widgets overlap. It places the widget among the others: its card is as tall as what it shows, never taller for a larger `h`, and not stretched to the card beside it |
| `column` | a board's own columns, `[[widget.column]]` with `label`, `states` (a list) and `wip` (see below); on a stacked bar chart, its parts (`label` and `states`, no `wip`) |
| `quick` | `[[widget.quick]]`, each a `label` and a `where`: a board's quick filters (see below) |
| `stack` | on a `chart`: `stack = true` draws one bar split into its groups, each as wide as its share, with each group's words and number under it (see below) |
| `add` | a record type: a widget of records with `via` offers "Add a …" (that type's create screen, its `via` field naming the viewed record; the person makes it, as any create), to whoever may create one |
| `empty` | what the widget says when it has nothing to show (left out: "Nothing yet.") |
| `progress` | on a timeline: `{ type, via, done, where }`, how much of what is under each bar is done (see below) |

An unknown key is refused, with the nearest key it may mean.

A board of a lifecycle has a column for each state its cards can be in: the states of the workflow each card follows
(a type whose workflow its scope record chooses has several), those a person moves a record to by hand and the ones the cards are in (not every value the type's state field takes).
`[[widget.column]]` names the columns instead:

```toml
[[widget]]
kind = "board"
type = "Order"
group_by = "status"
[[widget.column]]
label = "To do"
states = ["new"]
[[widget.column]]
label = "Doing"
states = ["packing", "shipping"]   # a column may hold several states; a card dropped on it goes to the first it may move to
wip = 3                            # the most cards it should hold: a positive whole number
```

A card in a state no column names is under a last column, "Other" (not a place to drop a card on). A state is in one
column, and a board grouped by a lifecycle or a choice names only states or values it has; any other board's columns
are whatever its records hold. With `wip`, a column's header says how many of how many ("2 of 3"); over the limit it
says "4 of 3" and "Over the limit", and the column is marked. The limit is said, never enforced: a card is still
dragged into a full column. On a board with `lanes`, the columns are the same in every row, and a column's limit counts
its cards over all the rows: it is said once, in a head above the rows ("5 of 3"), and each row says only how many it holds.

A board whose records follow a lifecycle draws only the columns its cards can reach: a column it names (`[[widget.column]]`)
none of whose states a card is in or can be moved to (`views.card_states`, of the workflow each card follows) is left out,
and one with a card in it is always kept. A board of the records of the one a view is of, by the field that chooses their
workflow (`via`), counts that record's choice too, so a board with no card yet has the columns of the workflow its cards
will follow. A board fits the page: its columns share the width (at least 184 px each) and, with more than fit, it scrolls
sideways in its own box, never past the page.

**Manual order.** A string field with `rank = true` keeps a record's place in an order people arrange by dragging (a
type has one; it is not required, and a record made without a place comes last; `show = false` keeps it off the
pages). A list or board of records with `order = "rank"` shows its records in that order (those with no place last;
`order` and `sort` are not both given), and whoever may edit the type drags a row, or a board's card within its
column, to a place, or presses Alt with the up or down arrow on it. The drag posts to
`POST /records/<Type>/<id>/place` (`after` and `before`: the records it was dropped between, by id; `rank`: the field;
`_version`), which gives it a rank halfway between theirs, so only the dragged record changes, in one version that its
History folds and words as "Placed". It is refused, in words, to someone who may not edit the type, for a type with no
rank field, for neighbours that are no longer in that order, and when the version drawn is no longer the record's.
A list of a type with kinds under it (the backlog of `Issue`: stories, bugs) holds records of those kinds, and each row
is placed by its own type (`/records/Story/<id>/place`); a record named by the type above its own (`/records/Issue/<id>/place`)
is placed as the record of that id, as its page opens it. A record is placed beside any record whose type keeps its place
in the same field, and a new record comes last among all of them.

`sections = "<field>"` (with `order = "rank"`, on a list) splits the list by a reference field: a section for each
record the field may point at that the reader may read (one in a final state only while it has rows), then a last
section for the rows that point at none, called what `unsectioned` says (the module's word: `"Backlog"`). Dropping a
row in another section sends `sections` (the field) and `section` (the record, or empty for the last section) with its
place, and the field is set in the same write.

A list can offer only some of those records as sections: `sections = { field = "crate", where = "record.owner == of and
record.status != 'closed'" }`. The `where` is read as a widget's `where` is, over each record the field may point at
(`record` is that record; `of` the record the view is of, `me` and `period` as there; `record.owner == of` is true of a
record whose `owner` reference names the viewed one). A record that does not hold it is no section (one the rows still
name is drawn with them, but takes no drop). The page sends the list it was drawn for (`view`, `widget` its place in the
view from 1, `of`) with a drop into another section, and the place is refused in words when the record is not one the
list offers: "<title> is not one of the sections this list offers, so a row is not dropped into it". A request that does
not say which list is checked by the field's own rules alone (`same`, below), which are the lasting ones. A view whose `order` names a type with no rank field, or whose
`sections` field is not a reference to one record, is refused when it is saved, naming the type and the field.

A path is a field's name or path. A computed widget may follow one reference to a field of the record it names
(`customer.owner`, when `customer` is one reference to one type), and may group a date by `:day`, `:week` (from its
Monday), `:month`, `:quarter` or `:year` (in Nova's time zone). A board groups by its records' own fields, unbucketed.

A timeline (`kind = "timeline"`, `type`, `start`, `end`, optionally `group_by`, `where`, `limit` up to 500 by default) draws
each record as a bar from its `start` date to its `end` date, in a band for each value of `group_by` (none: one band), with a
line across for today, and each bar opens its record. A record with only one of the two dates is drawn as a point; a record
with neither is not drawn, and a line under the chart counts them. It only shows: nothing on it moves a record. `start` and
`end` must be date or time fields of the type, and `group_by` a field of its own records (not a date by month, nor one a
reference reaches). In a view `of` a type it draws that record's related records, as every widget does.

A timeline's `progress = { type = "Issue", via = "parent", done = "record.status == 'done'", where = "record.status !=
'wont-do'" }` says, on each bar, how much of what is under its record is done: the records of `type` whose `via` field
names it (its whole subtree when `via` is that type's own tree field, as a widget's `via` reads it) that hold `where`,
and of those, the ones that hold `done`. The bar is drawn faint with its done share solid from its start, and "4 of 9
done" is in its name, its tooltip and the table of dates. Only what the reader may read is counted. `via` must point at
the timeline's type and the conditions name fields `type` has, or the view is refused.

A bar chart with `stack = true` is one bar split into its groups, each as wide as its share of the total, then each
group's words and number (a measure's total for a chart with one). A chart of a lifecycle's states lists them in the
lifecycle's order, stacked or not. Its own parts are `[[widget.column]]` (`label`, `states`), as a board's columns are:
each part holds its states (in its order; the groups none names follow as "Other"), and a part of a lifecycle's states
takes its first state's tone (done green, in progress blue). An epic's progress, by issue and by points:

```toml
[[widget]]
kind = "chart"
title = "Progress"
type = "Issue"
via = "parent"
group_by = "status"
stack = true
[[widget.column]]
label = "Done"
states = ["done"]
[[widget.column]]
label = "In progress"
states = ["in-progress", "in-review"]
[[widget.column]]
label = "To do"
states = ["todo"]
```

A tree with `columns` lines them up on the right of each row under their names, a state as its lozenge; a column that
only says the row's name again is left out.

A number or a chart with a measure, a chart grouped by a date's day, week, month, quarter or year or by a field a reference
reaches, every line, and every chart of sign-offs are worked out in the database, not counted from the rows a table
would list: the numbers cover every record the reader may read, not the first thousand. A sum, minimum or maximum of a decimal is exact (three 0.10s are 0.30); an average is rounded to the
field's places. A table's column (`lines.*.amount`) is summed in each record, then over the records; its average is
refused (of the lines, or of the totals?). A line fills a month with nothing in it with 0 for a count or a sum, and
leaves it empty for the others. A value its subject withheld from the reader is not added up, and a path the reader
may not see (a hidden field, a type they may not read) shows "needs access to …" in place of a number. A Nova install whose
records are kept in another store shows a note in place of these widgets.

A widget with `rows = "lines"` counts each row of that table once, not each record; each row carries its record's
fields. Its `group_by`, `x` and `series` may name a column of the table (`lines.*.account`) or a field one reference
column reaches (`lines.*.account.group`), as well as the record's own fields, and its measure is a column of the
rows: a field of the record is in each of its rows, so it is refused. `sum(lines.*.amount_in - lines.*.amount_out)`
adds up the one less the other in each row, a missing side as 0 (two decimals or two numbers, in the same unit); a net
of two fields of the record (`sum(paid - refunded)`) is summed the same way, and a net of a table's columns needs
`rows`. In its `where`, `it` is the row and `record` the record it is in (`it.amount_out > 0 and record.on >=
'2026-01-01'`). A record withheld from the reader as a whole adds none of its rows, and the widget says how many
records it left out. One widget so gives the totals of an entry's lines by what each line names:

```toml
[[widget]]
kind = "chart"
type = "Entry"
rows = "lines"
group_by = "lines.*.account"
measure = "sum(lines.*.amount_in - lines.*.amount_out)"
```

Sign-offs (`source = "signatures"`) list each signature on a record and each signed gate or hold decision: `at`,
`by` (the person), `meaning`, `record`, `type`, `title`, `version`, `comment`, and, in a table or list, `current`
(whether it still covers the record as it is now; not filtered or charted on). One that no longer does says which
version was signed and what changed after it, as the record's Signatures tab does ("No: signed version 3, before
Lines changed"; `Hub.signed_covers`). A chart or line of sign-offs counts
them (`group_by = "by"`, `x = "at:month"`). The newest 5000 are read, and a record withheld from the reader as a
whole is left out, with a note saying how many.

### A history chart

A `history` widget shows how many records, or the sum of a measure, stood under a condition on each day of a window.
On a day, a record is as its latest version at or before the end of that day (in Nova's time zone) left it, so a
record that moved on, or was edited, counts as it was; the `where` is read of each record so (`today` is still now).

```toml
[[widget]]
kind = "history"
title = "Left to deliver"
type = "Parcel"
where = "record.status != 'delivered'"
measure = "sum(weight)"       # sum of a number or decimal field, exact; left out: how many records
window = { from = "of.starts", to = "of.ends" }   # in a view of a Shipment: the days its own dates give
guide = true                  # a dashed line from the total as the window opened to zero on its last day

[[widget]]
kind = "history"
title = "Where the parcels were"
type = "Parcel"
group_by = "status"           # a line per value (8 at most, the rest Other); a lifecycle's in its order
stack = true                  # piled up, the last state at the bottom: a cumulative flow
days = 30                     # the last 30 days, ending today
```

The window is `days = N` (1 to 366, ending today) or `window = { from, to }`, each a day (`2026-03-01`), `today`, or
`of.<field>` (`record.<field>` says the same): a date or time field of the record a view is of, so a view of a
Shipment draws the days from its `starts` to its `ends`. An end may be a list, `from = ["of.started", "of.starts"]`: the
first that the record has set is the day (a Shipment that records the day it really began is drawn from then, and from
its plan when it does not). A day after today is left empty: a line stops, a guide goes on.
The guide starts at the total that stood as the window opened (when nothing stood then, at the total of the first day with anything). The badge beside a chart with a `measure` is that measure's total on the last day drawn, in the field's own unit, not a count of records. In a view of one record, a record counts on the days it
is about that one (it leaves the chart on the day it is moved to another). With `via = "<field>"` (a reference of the
records' type that points at the viewed type: a record of any type, not only a subject) it counts on the days that field,
as that version of the record had it, named the viewed record; a record moved from one to another counts for each on
its own days. `kept = "<field>"` (with `via`) names a list of references on the viewed record that says which records
left it (a shipment's `returned`): each goes on counting, as it stood when it left, for the rest of the window, so the
chart reads as things stood when the window ended, not as the move after it left them; a record not in the list counts
only on its own days. A reader who may not read that field is told what they need. The reader sees what they may read: a field
or a type they may not read says "needs access to …" in place of a chart, a value withheld is not added up, and a
record withheld as a whole is left out, the widget saying how many.

It reads at most 5,000 records and 50,000 changes of them (counting only the records the reader reaches under scopes), and covers at most 366 days; past any, it draws nothing and
says so ("a history chart covers at most 366 days; this window is 1402", "a history chart reads at most 5,000 records,
and 6,200 are about this one"). A view with no `of` refuses a window that reads `of.<field>`; a record with no such date
says "the window needs this shipment's ends, and it has none". Its measure is `sum(field)` of the record's own
number or decimal field. The graphical editor does not offer it in its palette: it is written in the view's text.
### Quick filters on a board

A board may offer quick filters: a chip above it for each, switched on and off with a click.

```toml
[[widget]]
kind = "board"
type = "Request"
group_by = "status"

[[widget.quick]]
label = "Due this week"
where = "record.due <= today + 7d"

[[widget.quick]]
label = "Urgent"
where = "record.priority == 'urgent'"
```

A chip's `where` is a condition as a widget's own is (over `record`, `row` and `today`, and `me`: the reader's own id, so
`record.assignee == me` is a "Mine" chip that is each reader's own). The chips switched on combine
with AND, and with the widget's own `where`: the board shows the records every one of them holds for. Which are on is
in the page's address (`/views/requests?quick1=0,1`: `quick` and the board's place among the view's widgets from 1,
then the chips' places from 0), so a filtered board can be bookmarked and sent; the chips are plain links. A board has
at most 8, each with a label of its own, and a condition naming a field its type does not have is refused when the view
is proposed. What the reader may read does not change with a chip: a chip only keeps some of the records they already see.

### A view of one record, over a period

A view may be of one record (`of`), a type work is about (a subject type), and may ask for a period (`period`):

```toml
id = "client-books"
title = "Books"
of = "Client"                 # a tab on each client's page; not in the sidebar
period = true                 # From and Through to choose (left out: the year so far)
lead = true                   # the page opens on this tab, first of its tabs; Details is the next (left out: opens on Details)

[[widget]]
kind = "chart"
type = "Entry"
rows = "lines"
group_by = "lines.*.account"
measure = "sum(lines.*.amount_in - lines.*.amount_out)"
where = "record.on <= period.through"
```

It is a tab on the page of each record of that type, or a type under it, and its own page (`/views/client-books`)
asks which one, the address naming it (`?of=Client/…&from=2026-01-01&through=2026-03-31`). Its widgets count only
records about that one: those that name it (by its own type or one above it) in their `rel = "subject"` reference;
its sign-offs are those on such records. In a `where`, `of` is the record as the reader may read it (`of.name`), and
`period.from`, `period.through` and `period.before` (the day before it starts) are its days, as text compared with a
date field. A view of one record shows records and sign-offs, not work items or runs, and it is in no sidebar
(`nav = true` is refused). Opened for no record, each widget says to open it from one. Its tool (MCP) takes the
record (`of`) and the days (`from`, `through`).

### A view of a record of any type: `via`

A view may be of a record of any type, not only one work is about. A widget of records says which field of them points
at the viewed record (`via`), and lists the records whose reference field names it, read from the links index (by the
record's own type or one above it):

```toml
id = "client-work"
title = "Client work"
of = "Client"                 # any type: a tab on each client's page

[[widget]]
kind = "board"                # every kind of records widget may say via: a board, a table, a count, a chart
type = "Engagement"
via = "client"                # a reference field of Engagement that points at a Client
group_by = "status"
```

A widget without `via` still counts records about the viewed one (their `rel = "subject"` reference), so a view of a
type work is about may mix the two; a view of any other type says `via` in every widget of records, and has no
sign-offs to show. It is refused when `via` is on a widget of work items or runs, or in a view of no record; when the
type has no such field; when the field is not a reference; and when the field does not point at the type the view is
of. A field the reader may not read is not listed through: the widget says what it needs.

A widget of records whose `via` is its type's own tree field (the type's `parent`, `via = "parent"`) is the exception: of
any kind (a tree, a list, a count, a chart, a measure), it reads the viewed record's whole subtree, every level below it, not
only the records directly under it, so an epic's counts, its chart, its points and its outline agree. It follows the type's
tree (`Hub.tree_types`, so across the types that share it), and reads none of the records outside the viewed one's subtree.
A tree shows it nested as the widget nests a type's tree, and stops at its `limit` (500 unless it says otherwise), saying in
words that there are more; the other kinds read all of it. A record the reader may not read is left out, as in any tree, and
the records below it are still found (a tree shows them at the top of the outline). `via` on any other field lists one level
as before.

Since core 1.6 a count or chart over a type's own parent field covers every level; before, only the first. A view written
before, on a type such as a wiki page, location, requirement or issue, shows different figures once the core is upgraded, before
any module upgrade is approved.

### `me` in a view's condition

In a view's `where`, `me` is the member looking at it, as their id, so one view is each reader's own:
`where = "record.assignee == me"` (a view with `nav = true` is in each reader's sidebar). A member field holds that
id. `me` has no fields (`me.name` is refused). A type's `[[check]]` and a workflow's conditions are refused if they
say `me`: they are the same for whoever writes the record or whatever starts the run, so no one is reading.

A reference in a condition (`record.client == 'Client/7f3a'`) is the record it names, however it is written: plainly,
or with its display, in a list widget and in a number worked out in the database alike.

## Skills

The base organization (`base/skills/`) carries skills every practice has (the configuration assistant's, `config-assistant`
and `config-drafting`): a practice on the base has them as its first layer, and an overlay is given
them under its own (a skill of the same id in the overlay replaces the base's).

```toml
id = "return-prep"
title = "Prepare a personal return"
instructions = "Total the client's slips into a draft return. Do not file anything."

[[output]]
name = "income"
type = "number"
required = true
```

A skill that says `practice_rules = false` is not told the practice's `agent_rules` (a trade's rules, which a
module's work outside any trade has no use for, and a small model repeats into its notes).

A skill that says `chat = true` (default false; anything but true or false is refused) is how its agent talks with a
person: its instructions are said to the agent in every chat, whether or not the agent has internet access. Without
the key a skill is for the steps that name it (and, for an agent with internet access that has no skill saying
`chat = true`, for its chat as well, as before).

The instructions go to the model with the step's context, marked as data. The output fields become a JSON schema
for structured output, and the answer is validated against them. The model is asked for every field, in the order
the skill lists them, and answers null for one it leaves empty: a field it may leave out is still asked, in its
place. Claude is sent the same asked answer in the form its structured output takes (a field it may leave empty is
"its values, or null"; one with no values to choose from yet is only null; past 16 such fields the rest may be left out),
and what comes back is checked against the field rules like any other. So a skill that has the model write something down before reading from it (a document's words, then what
they say) lists that field first.

A skill whose step carries a picture can say how it is read first, by the agent's `reading_model`
([workflows.md](workflows.md#context-what-work-reads)):

```toml
[reading]
words = "text"            # the text output field its words go in, as read: the answering model is not asked it

[[reading.form]]          # a kind of document, and the fields read from a picture of one
says = ["Statement of Remuneration Paid", "T4"]   # known by any of these words, whole, in any case
fields = ["year", "box_14_employment_income", "box_16_cpp", "box_22_income_tax_deducted"]   # named for what they hold
always = ["year", "box_14_employment_income"]    # every such document has these: one left out is asked again, alone

[reading.form.answer]     # output fields filled as read: the answering model is not asked them
amount = "box_14_employment_income"              # takes that field's value
boxes = { "16" = "box_16_cpp", "22" = "box_22_income_tax_deducted" }   # a text field: a line, 16: 3629.50, each read
```

The reading model is asked for each field by its key, so a key says what it holds; it reads best the fields it is
asked first. A key that names the box's printed number (`box_14_...`) lets Nova check where a value was read
from: the number written before a value is dropped, and a value that starts with another box's number is not taken
([workflows.md](workflows.md#context-what-work-reads)). A picture whose words are no form's is answered from its words
alone. What the form's `answer` names goes
in the answer as read, whatever the answering model would have written, so a small model cannot copy a value into
the wrong field; one the step requires that was not read sends the step to a person, unasked. The skill's
instructions tell the answering model it answers the rest from the file's `reading` (`words`, `fields`), and a guard
holds the answer against the words, which the answering model did not write.

## A module's code (pack.py)

A module's code file is its `pack.py` (the name is kept; an overlay's code is `scripts/*.py`, which may declare the tables marked
below and none other). Everything is optional. These module-level names are picked up:

| Name | What it is |
|---|---|
| `summarize(rec) -> str` | a one-line label for a record |
| `register(form) -> dict` | the subject record built from the registration form |
| `facts(rec) -> dict` | the headline facts on a subject's page; a value `"member:<id>"` shows that member's name. A module's `facts` is asked as well (each module's, then the practice's): return `None` for a subject that is not yours, and the first answer that is not `None` is the one shown |
| `ACTIONS = {"name": fn(engine, run, step, params, actor)}` | deterministic actions for automation steps. What one returns is its output: `summary`, a sentence saying what it did ("Asked 2 people to read it."), is what the record's page and a task reading it say of it (a record in it written as its reference, so each reader sees it named as far as they may read it); it is never data the action carries, which goes under its own key (crm's `interaction_summary`), and each record it made and names there (as a reference or a list of them, under any key) is listed under it, linked |
| `PROVIDERS = {"name": fn(engine, run, step, member)}` | computed context (`provider:<name>`). A module's are loaded with its code, however the hub is made (an overlay that lists the module, `module install`, `serve`, `agents`, the command line). A module whose files changed after it was reviewed does not run, so its providers are not loaded: a step that reads one is refused in words ("data provider 'x' is not loaded: the m module is not running (...)"), its record page still opens and says so, and every command that opens the hub prints a warning naming the module (`nova module review`, then `module upgrade`) |
| `GUARDS = {"skill-id": fn(values, ctxview) -> [problems]}` | extra checks on any answer for that skill, from a person or an agent. `ctxview` is what the answerer was shown (`context`, `run`, `step`, `item`), and `by`: who answers (`id`, and `kind`, `person` or `agent`), for a rule that holds an agent only. A guard that takes `hub` is given the `Hub`, to check against what the practice has on file (its rates, its settings); it reads, never writes. A prompt block is guarded by `"block:<id>"`, or by its `extends` skill's guard |
| `TICKS = {"<module>.<verb>": {"every": seconds, "run": fn(hub, now), "name": "words"}}` | clock work a module brings (the optional `name`, 60 characters or fewer, is what a person reads where this work acted, "GitHub sync"; without it they read "Scheduled work (<module>)", never the id): `run(hub, now)` is called from the engine's tick, each at most once in `every` seconds (30 or more; a module's ids start with its own id and a dot; the last run of each is claimed with one atomic compare-and-set on its stamp, so two tickers, a served hub and a cron `nova tick`, never both run it in one period), outside any database transaction, so it may reach an outside service first (`hub.outside(...)`, below) and write through the hub after. `now` is the tick's time, an aware UTC datetime. A function that raises stops nothing: the track has `tick.failed` once for each different thing it says (its exception's words must hold no secret), and the third failure in a row gives the practice's escalation role one notice, which the next success closes. Code that is not running runs none. A `trigger.schedule` cannot go below 15 minutes and starts a run each time, which is why this exists |
| `PANELS = {"<module>.<name>": {"of": "Type", "show": fn(hub, member, ref, record)}}` | side panels a module brings to the page of a record of that type (or one under it), drawn near the top of the side column. `show` returns `None` (no panel) or `{"title", "tags": [{"text", "tone"}], "lines": [text], "link": {"href", "text"}, "rows": [{"ref", "text", "tags", "detail", "link"}], "copy": [{"label", "text"}], "note": text or [text]}`. It is called for the person looking and must read only as they may (`hub.linked`, `hub.read_record`, `hub.may_read`); it writes nothing. Every word is escaped, a row's `ref` becomes a link to that record, a `link` is shown only when it is an `http` or `https` address with a host and opens in a new tab, and a `copy` is a button that copies its text (nothing is written). A function that raises is logged and shows no panel; the page is drawn without it. Code that is not running shows none |
| `PAGES = {"<module>.<name>": {"title", "show": fn(hub, member, query), "act": fn(hub, member, verb, fields), "exists": fn(hub), "may": fn(hub, member), "list_of": "Type"}}` | a page of the module's own at `/pages/<module>/<name>` (core 1.10). `show` returns `{"intro", "lines", "forms", "sections": [{"title", "lines", "forms", "rows": [{"text", "ref", "tags", "detail", "lines", "forms"}]}]}`; a form is `{"label", "verb", "hidden", "submit", "tone", "open", "help", "fields": [{"name", "label", "kind": text, select, textarea or check, "value", "options", "suggest", "help", "required"}]}` (one with no field is a button), and every word is escaped. `exists(hub)` false makes the page a 404 and `may(hub, member)` false refuses the person in words (left out, it lets any person in and no agent: a module that wants an agent on its page says so in its own `may`); a link to it appears on the list page of `list_of` and in a side panel that gives `"page": "<module>.<name>"`, only for who may use it. A change is a POST that carries a verb: `act` runs it and returns the words that say it was done (shown once, in green, on the person's next load of the page: kept by Nova, never in the address, so no link can put words there), or raises `Invalid`, which shows the page again with what was typed. It must change only what the module owns |
| `OUTSIDE = {"provider id": "words"}` | the providers whose text strangers wrote (a pull request's title, an email): a step an agent does that reads one is outside work, so its answer is only a draft a person decides on (docs/customizing.md, "Internet access"; docs/workflows.md). The words are shown to the owners before they sign (the module's page, `nova module review`, `nova module plan`, `nova overlay review`) and said again at install and upgrade. Written as a literal table in pack.py (see below) |
| `UNREAD = {"action id": {"params": ["text"], "words": "..."}}` | the actions an automation may use with `unread = true`: they send an agent's words as they are, to the one place the record names, with no person reading them first. `params` are the only parameters the action takes there, `words` what it does, in a sentence. Listed to the owners who approve a workflow that uses one, to those who review a module that has one before they sign, and at install and upgrade. Written as a literal table in pack.py (see below). A module's code only: an overlay's scripts bring none |
| `WRITES = {"id": fn(record) -> {field: value}}` | what a move writes besides the fields it asks for, as code (`writes = "<id>"` on a `[[lifecycle.transition]]`): given the record as it would be once moved, it returns the fields to write in the move's own write. It takes `hub`, `ref`, `today` and `record_type` when it names them; not loaded, it refuses the move |
| `CHECKS = {"id": fn(record) -> [problems]}` | a move's check that is code (`[[lifecycle.transition.check]] code = "<id>"`): given the record as it would be once moved (its fields, by name), it says in words what does not hold. One that takes `hub` is given the `Hub`, to read the practice's settings and what it has on file (it reads, never writes); `today`, the practice's date; `record_type`, the record's type. One not loaded refuses the move |
| `STANDINS = {"skill-id": fn(ctx) -> {answer, escalate, reason}}` | deterministic answers, so tests and a demo's past need no model (`ModelGateway(hub, scripted=True)`). `"block:<id>"` answers a prompt block, `"research:<skill id>"` scripts what a step that names `internet` searches and reads before it answers (`fn(ctx) -> {text, calls}`), `"mention"` an agent's reply where it is mentioned (`fn(ctx) -> {body}`; `ctx` is what it was given there: `mention`, `record`, `thread`), and `"chat"` an agent's next move in a chat (`fn(ctx) -> {text, calls: [{name, args}]}`; `ctx` has the chat's `messages`, the `tools` by name and the `system` prompt) |
| `demo(hub)` | demo records and runs, for `init --demo`. `with hub.as_of(12, "14:30"):` sets the clock back to that time on the day 12 days ago (the practice's own), so what is written there (versions, track events, work items) is dated then and goes on from there; a demo that walks its records through the past in order makes charts that read history (history charts, ages) look real, and the track still verifies. Never nested; not forward |
| `DEMO_REPLACES = ["inventory", ...]` | modules whose own demos (written for any practice) are not run beside the practice's: its `demo` makes their records itself, as that practice keeps them |
| `UPGRADES = {"id": fn(hub, actor) -> dict \| None}` | what a new version does to what an older one left, each once, in batches (`Hub.run_pack_upgrades`). It runs as Nova (the `hub` actor), and may also propose a change to an agent's profile (`hub.propose_agent_profile`): a policy owner approves it as any other, so an upgrade never puts more in an agent's hands by itself |

**An overlay's stored-data upgrades** live in `scripts/upgrades.py` (an overlay has no pack.py): `UPGRADES = {"<overlay>-<id>": fn(hub, actor)}`, the same functions and rules as the row above, with ids that start with the overlay's name (`openteams-config-assistant`). The file is code like the rest of `scripts/`: it is in the overlay's code hash and digest, so a changed one is not run until a policy owner reviews it (`nova overlay review`) and another upgrades to it (`nova overlay upgrade`). Each upgrade then runs once, when Nova next starts after `nova overlay upgrade` (the ids done are kept, on the track as `practice.upgrade_applied`), as Nova, in batches if it returns `{"more": True}`; it returns None while what it needs is not in force yet, and runs again at the next approval or start. An overlay installed afresh has nothing an older version left, so none of its upgrades run there. Write each to be safe to run again on records it already made.

**`hub.outside(service_id, base=..., read_env=..., write_env=..., actor=...)`** is how module code (an action, a tick, a
provider) calls an outside service's JSON API with a credential, and nothing else in Nova does. It gives a client with `get(path,
params, etag)` and `post(path, body, only=<pattern>)`. https only, and public addresses only; the request goes to `base`'s host
alone, with no redirect followed; the bearer is the value of the environment variable `read_env` NAMES for a GET and `write_env` for
a POST, never the other (an unset or unnamed one is said in words and nothing is sent); JSON only, 2 MB, one 15 second deadline;
`only` is a pattern the post's path must match in full, checked before anything is sent. Each call is on the track as
`outside.called` (the service, the method, the path without its query, the status), never a header, a token or a body. An agent
that only answers is refused it, and no chat tool or MCP call reaches it.

A service with no key (a public JSON API, core contract 1.14) is `hub.outside("sbir-gov", base="https://api.www.sbir.gov/public/api", public=True)`: no variable is named
(naming one with `public=True` is refused), a GET sends no `Authorization` header, a POST is refused (a public service is read only), and every other rule above
still holds.

**`OUTSIDE` and `UNREAD` are literal tables.** Write each out as a dict in pack.py (a table built in code is refused):

```python
OUTSIDE = {"github-pr": "the title, description and changes of a pull request, written by whoever opened it"}
UNREAD = {"github.post-review": {"params": ["text", "verdict"], "words": "posts the review agent's findings as a comment"}}
```

Nova reads them with `ast`, without running the file, from the same bytes that are hashed, because the checks on workflows
and what owners are shown have to hold where the code is not running (a module whose code has not been reviewed, a plan of an
upgrade). When the code does run, the tables it runs with must be the literal ones, or the pack.py is refused. A table that is
only read never makes an action runnable or a provider loaded. `UNREAD` lists only actions the same pack.py gives in its
`ACTIONS`: never one of Nova's own (`message.send`) or another module's, which the pack.py is refused for.

**Names a module's pack.py reserves (core 1.6).** `TICKS`, `PANELS`, `OUTSIDE` and `UNREAD` mean something to Nova now. A pack.py written for
an earlier core that already uses one of these names for something of its own, outside this repository, fails to load until the
name is changed: `TICKS` must be a table of clock work (above), `PANELS` a table of side panels, and `OUTSIDE` and `UNREAD` literal tables that are what runs.

`summarize`, `facts` and a stand-in may take more arguments by name, and are given those they name:

- `today`: the practice's date (`facts` only).
- `is_a`: Nova's `is_a(type, base)`. With it, the code treats a record by its type's family and not its exact type,
  so a type under one of the module's types counts as its parent. In the accounting module, `facts(rec, is_a=None)`
  gives an age to any `Individual`, an overlay's `Farmer` under it included. Without it, the code sees only
  `rec["resourceType"]`.

A module whose code outgrows one file puts more of it in `lib/<name>.py`, a module a file. Each runs first, in name
order, as a module of its own, and sees `pack` (pack.py's module, for its helpers, at call time) and `lib`. pack.py
runs last and reaches them as `lib.<name>`, so its `ACTIONS`, `GUARDS` and `CHECKS` may name their functions
(`"ledger.post": lib.ledger.post`). One hash covers pack.py and every `lib/` file. Only the bytes that were hashed
run, and a change to any of them is reviewed as a change to pack.py is. An overlay brings neither: its code is `scripts/`.

Guards are where a practice's hard rules live. A guard is code, and a module's code runs only as reviewed: while a
changed `pack.py` (or a `lib/` file) waits for its review and upgrade, Nova runs none of it, and every step whose skill or block came
with that module takes no answer until it does (its guard cannot run, so the answer is not taken unchecked).
An agent's answer a guard (or the step's fields, or a check) refuses is on the track as `item.answer_refused`, with
the step, which answer it was and Nova's reasons, never the answer itself; Nova writes it, so an agent on a
remote runner has it too, and the record's History says "Nova refused … first answer: …" above the answer taken.
In the clinic module:

- a claim's amount must match the fee schedule;
- lab triage never downgrades the lab's own abnormal flag;
- a draft note may not claim to be signed.
