---
name: add-module
description: Add a new Nova module (modules/<id>/): a domain (accounting, a clinic, a law firm's matters) or a capability (documents, quality, stock) any practice can install; or give an existing module new types, workflows, views or skills. Use when asked to "add a module", "write a module for X", "make X installable", "add a kind of business", or to extend a module another one owns (extends/). Not for one practice's own choices (an overlay: add-overlay) or something that comes from outside Nova (a connector).
---

# Add a Nova module

A module adds record types, workflows, views, skills, blocks and roles to whatever practice installs it. It knows
nothing about any one practice: a module carries a domain (the accounting module, the clinic module) or a capability
(document control, a wiki), and a practice is an overlay that requires the modules it runs. There are no packs. Read these
before writing anything:

- `docs/customizing.md` §5 (modules), §4 (types, workflows, views), §8 (upgrades)
- `docs/overlays.md`: the layers, and the type language (keys, `[number]`, final/reverses, pins, periods, decimals,
  tables, checks, stamps, types under types, owners, permitted links), views, skills, a module's `pack.py`
- `docs/workflows.md`: states and edges, work, automations, "A module adding to another module's workflow"
- `nova/schema.py` docstring: the whole type language
- The closest shipped module: `modules/wiki-sop` (smallest: one workflow, one action), `modules/wiki` (a type, a
  workflow, a view), `modules/crm` (a skill, an agent, stand-ins), `modules/project-management` (types under an abstract type,
  a key from a scope record, a workflow each project picks, members and private scopes; `docs/project-management.md`),
  `modules/inventory` and `modules/plm` (full ones: `plm` builds on `inventory`, `dms` and `qms`;
  `docs/inventory.md`)

## 1. Is it a module?

| The capability | Write |
|---|---|
| A capability any kind of practice could use (documents, quality, stock, a wiki, a CRM, project management) | a module |
| A kind of business (anything clinical, a T1 return, a law firm's matters) | a module of its own (`modules/clinic`, `modules/accounting`) that carries the trade; the practice that runs it is an overlay |
| One client's choices of modules, people, agents and words | an overlay (the `add-overlay` skill; `base = "base"`, e.g. `overlays/harbourview`) |
| GitHub, mail, chat, an outside MCP server: it comes from outside Nova | a connector (`connectors/<id>/connector.toml`, `nova/connectors.py`), not a module: it `needs` modules, an overlay attaches it |
| Something the core cannot do yet | add it to the core as something any practice could use, then the module |

If the core needs a change, it must stay neutral: `tests/test_other_practice.py` fails if the core starts assuming patients (or any module's type),
`tests/test_core_is_neutral.py` if it uses one trade's words (a module with words of its own, as project-management has sprints
and epics, adds them to that test's list), and `test_the_mcp_core_names_no_module_or_practice` in `tests/test_mcp.py`
if it names a module.

Settle with the user before writing: the module's id, what it builds on (`requires`), its record types and their
states, who does what (roles), and what is signed. Ask only what the request and the shipped modules don't answer.

## 2. Layout

```
modules/<id>/
  module.toml         [module], roles, data classes, grants
  types/*.toml        record types
  workflows/*.toml    workflows, ids "<id>-..."
  views/*.toml        views, ids "<id>-..."
  skills/*.toml       skills, ids "<id>-..." (by convention)
  blocks/*.toml       blocks, ids "<id>-..."
  extends/{types,views,workflows}/<target>.toml   additions to what another unit owns (additions only)
  pack.py             optional: ACTIONS, PROVIDERS, GUARDS, CHECKS, WRITES, STANDINS, TICKS, OUTSIDE, UNREAD, UPGRADES, summarize, demo
  lib/*.py            optional, with pack.py: more of its code, one module a file
```

The module's code file is still called `pack.py`. The names it may hold, and `lib/`, are listed in `docs/overlays.md` under "A module's code (pack.py)".

Hard rules the loader enforces (`load`, `add_module` in `nova/pack.py`):

- The directory's name is the module's id (`[module] id`).
- Workflow, block and view ids start with `<id>-`.
- Roles, and the names in `ACTIONS`, `PROVIDERS`, `GUARDS`, `CHECKS`, `WRITES`, `STANDINS`, `TICKS`, `OUTSIDE` and
  `UNREAD`, that clash with the practice or another module are refused. A `TICKS` id starts with the module's id and a
  dot (`github.sync`), and `every` is 30 seconds or more.
- `requires = [...]` in `[module]` names the modules this one builds on (id, and `"inventory>=7"` for the least version);
  they are installed first and never removed under it. A module's types extend only the core's (`Record`, `Page`,
  `Subject`...), its own and those of the modules it requires, and its links point only at those too. A module a
  practice wants without it knowing the trade (a wiki under project-management) is required, never copied.
- `requires_core` is the least core contract the module needs, at most `CORE_CONTRACT` in `nova/contract.py`
  and of its major version (1.0 base, 1.1 decimals and tables, 1.2 types under types and abstract types, 1.3 a key from
  a scope record and a workflow it chooses, 1.4 a move that names code to write (`WRITES`), a trigger's `where` and `ends_when_not`, 1.5 access scoped
  to a record's members, 1.6 a type's `[keep]`, counts over a type's own tree (`via` its parent field covers every level),
  clock work (`TICKS`), `Hub.outside`, the action `record.advance`, and work for an agent that reads outside words: a step's
  `internet`, an automation's `unread`, and the literal `OUTSIDE` and `UNREAD` tables). Write the least version that has what
  the module uses.
- `everyone` is reserved: `[grants.everyone]` gives read only.
- `extends/` only adds lists of tables. It never changes or removes anything; a workflow extension adds states, edges,
  work on an existing state (`state = "<id>"`), or automations on an existing edge (`edge = "<id>"`); a type extension
  adds fields, checks, links and widgets (`extends/types/<Type>.toml`), a view extension widgets. To give a type of another module keys it leaves unset (`standard`, `active`,
  `date`, `workflow`, `lifecycle`, `flag`, `flag_tones`, `number`, `unique`, `abstract`), put them in an `[also]` table
  there: never one the type already says, and two modules never open the same one (accounting does it for crm's `Client`,
  the clinic for correspondence's `Communication`).
- A role or code id that already exists refuses the module, and the practice stays unchanged.
- `replaces_types = { NewId = "OldId" }` in `[module]` renames a type of the module in a later version and keeps the
  records, in place (`nova/retype.py`): each new id is a type of the module and each old id one it no longer ships.
  Write it in the version that renames, and say so in `changes`.

## 3. module.toml

Follow the shipped headers: a comment block saying what the module is, that it knows nothing about any one practice,
and what it must never hold (crm: "NO PERSONAL HEALTH INFORMATION"). Below it, one comment line per version saying
what changed.

```toml
[module]
requires_core = "1.0"                # the least it needs: 1.1 decimals and tables, 1.2 types under types, ... 1.5 access by members, 1.6 `[keep]`, `TICKS`, outside words
id = "<id>"
name = "<Name>"
version = "1"
changes = """What this version changed, for the policy owner who reviews it."""
summary = "One sentence: what it keeps and does."
requires = []                        # ["dms", "inventory>=7"]; installed first, and never removed under it
shortcuts = ["<Type>"]               # sidebar entries

[[roles]]
id = "<role>"
name = "<Role name>"
description = "What they do, and what they never do (an agent may hold it / never the one who wrote it)."

[[data_classes]]
id = "<class>"
name = "<Class name>"
description = "What it holds, and what it never holds."

[grants.everyone]                    # optional, read only
read = ["<class>"]

[grants.<role>]
read = ["<class>"]
write = ["<class>"]
```

Design the data classes first: permissions are per data class, never per type. Give each role the narrowest grants
that let it do its job. A role an agent may hold reads only what its work needs and usually writes nothing (crm's
`follow-up-drafter` reads what it drafts from and holds no write).

## 4. Types

- `key`: one to eight capitals and digits, starting with a letter, not taken by any other type in any module or connector
  (`grep -rh '^key' modules connectors tests/packs`). Once records carry it, it never changes. Keep keys and words neutral
  where an overlay may want its own (`CP`, "Contract proposal"): the overlay says `[types.X] key`, `label`, `plural`,
  `summary` and `number` without replacing the type.
- `data_class`: one of the module's own, or one of a required module's.
- Every type extends `Record`, directly or through another type. `extends` names a core base (`Record`, `Page`, `Subject`,
  `Booking`...), the module's own types, or those of modules it `requires`; at most eight deep, never in a loop. A type
  under another inherits everything and only adds or narrows. What is fixed by the parent (data class, lifecycle, number
  series, period, members, access) a child may not say otherwise; fields, checks, signatures, links and unique keys are
  added to; a field may be narrowed (required, fewer choices, tighter limits); workflow, key, title, layout and screens
  are its own, else the parent's. `abstract = true` types cannot be made. A type that belongs in the wiki's tree extends
  `Page` (the core's abstract tree of pages) and keeps its own class, states and workflow, as contracts' `ContractBatch`
  and `ContractProposal` do.
- A record belonging to another says so with `owner = "<Type>"` (a type or a list): each owned record has exactly one
  owner of a type its type names, the core refuses an orphan, and the key can come from the owner (`key = { from = "owner" }`)
  and the workflow from the owner too (`workflow = { id, from = "owner" }`). The base organization then shows the owner's
  records on its page with no screen written.
- A type lists the links it permits and their targets (`links.blocks = ["Story", "Bug"]`); the core refuses an
  unpermitted link and shows each on both records. Point only at the core's types, the module's own and its requirements'.
- Money and quantities are `decimal` with a `scale`, never `number`.
- A document number is `[number]`, never a field people type.
- A type that a person may make from a chat answer says `[keep]` (`text`, `title`, optionally `by`: the field the answer
  goes in, the one its first heading names, and the member field that is the person keeping it; see the wiki's `WikiPage`).
- What must never change once done is a `final` state, corrected by a record that `reverses` it.
- Rules every write keeps are `[[check]]`; rules on a move are `[[lifecycle.transition.check]]`; who moved it and when
  is `stamp`.
- A type walked by its workflow names it: `workflow = { id = "<id>-...", when = "..." }`. Every state of that
  workflow is a value of the type's state field, and every value the state field lists is reachable (the suite checks
  this for every shipped type).

## 5. Workflows: states and edges only

The old `[[steps]]` form is abandoned. Write every workflow as the record's states and the edges between them, with
`modules/wiki/workflows/wiki-check.toml` as the pattern:

- `[start]` is the edge in. `[[state]]` holds the work done while the record waits there (`[[state.work]]`: a person's
  `task` or `gate`, or an `automation` or `wait`, never both on one state). `[[edge]]` is a way out, carrying its
  automations (`[[edge.do]]`). People choose the edge, never the state.
- One item walks the run, reassigned at each state. Parallel people's work is child items (`for_each`).
- A role on work only limits who may be picked; the person is chosen when the record is moved.
- Follow-up work becomes its own record and the source closes; do not keep a record open waiting on it.
- A state that holds a gate needs at least two edges out. Every state of a type's own workflow is a value of the
  type's state field.
- The levers on work: `role`, `skill`, `risk`, `signer = "person"` (agents never sign), `persons_only`, `review_of`,
  `not_by` (separation of duties, e.g. `["record.editors"]`), `context` (all an agent reads), `due`.
- `[trigger]` says who may start it (`starters`), what event starts it, `one_open_per`.
- Work an agent does that reads the web or text a stranger wrote is outside work (docs/customizing.md, "Internet access"):
  a step names what it may read with `internet = ["search", "fetch", "mcp:<id>"]` (the overlay must also name the agent in
  `[internet] agents`, and the server allows it with `NOVA_ALLOW_INTERNET=1`), its answer is only a draft a person decides
  on, and no edge saves, sends or starts from it before then. The one exception is an automation that says `unread = true`
  on an action the module lists in `UNREAD`: it sends the agent's words as they are, at most one in a workflow, and its
  `on_fail` goes to a state for a person only.

## 6. Skills, agents and pack.py

- A skill's output fields are asked in order: put the field the model writes from first.
- A skill whose work is in no trade's words says `practice_rules = false`, so the practice's own rules for its
  agents (`[practice] agent_rules`, about its trade) are not put in front of it (project-management skills do).
- A skill that says how an agent talks with a person in a chat says `chat = true`: only those are said to an agent in a
  chat (a web agent with none is told all its skills).
- Every skill an agent may do needs a `STANDINS` entry: the suite and the demo's past run on stand-ins
  (`NOVA_DEFAULT_MODEL=standin`, no model server), and without one the agent's work goes to a person.
- A module ships no members (an overlay brings its people and agents). The demo's agent is made in `demo(hub)`, as crm does: a sponsor (an active person), the
  narrowest role, `max_risk = "low"`, its skills, and no `model` (it is given the hub's default, a local Ollama model,
  `NOVA_DEFAULT_MODEL`).
  Agents change afterwards only through reviewed profile changes, never by code that edits them.
- Clock work is a `TICKS = {"<id>.<verb>": {"every": seconds, "run": fn(hub, now)}}` entry, run outside any
  transaction; a call to an outside service goes through `hub.outside(...)` and nothing else, with the NAMES of the
  environment variables that hold its tokens (never a token). `OUTSIDE = {"<provider id>": "whose text it gives"}` names
  the providers whose text strangers wrote, and `UNREAD = {"<action id>": {"params": [...], "words": "..."}}` the
  actions that may send an agent's words unread. Write both as literal dicts in pack.py (a table built in code is
  refused), and say in `words` plainly what goes out: owners are shown them before they sign (`module plan`, `module
  review`, the module's page) and at install and upgrade.
- Name actions `"<id>.<verb>"` (`wiki-sop.file-page`). An action raises `ValueError` with a sentence a person can act
  on; it writes through `hub.create_record` / `hub.update_record` as its actor, with `run_id`.
- A guard holds a hard rule on an answer, whoever gives it, and reads only. A move's rule that is code is a `CHECKS`
  entry (`code = "<id>"` on a `[[lifecycle.transition.check]]`), and what a move writes as code a `WRITES` entry.
- `demo(hub)`: demo records and runs for `init --demo` / `module install --demo`. It must run safely on a practice
  that lacks what it looks for (return early).
- Keep `pack.py` small. Most of a module is TOML a manager can read and change under change control. A changed
  `pack.py` runs only after review, and every step its guards cover waits until then.

## 7. Changing a module that is already installed

Raise `version`, add its comment line, rewrite `changes`. A type that still has records, or a workflow with work
under way, cannot be removed by an upgrade. What the new version does to records the old one left is an `UPGRADES`
entry in `pack.py`. Workflow versions already running keep running as they were. An upgrade proposes the changes to what
was already installed; a module that builds on this one cannot be installed until a policy owner has approved them.

## 8. Wire it in

- To show it in a demo: add it to `requires = [...]` in the example overlay that suits (`overlays/harbourview/pack.toml`: id and
  least version, a module's requirements before it), and to the list `test_a_custom_overlay_is_the_base_organization_with_its_own_modules_and_changes` in
  `tests/test_rules.py` asserts for it. An overlay names every module it runs in `requires` (`tidewater` requires `accounting`, `crm` and `correspondence`).
  The module's own generic demo runs unless the overlay's `scripts/demo.py` lists it in `DEMO_REPLACES`.
- `README.md`: a bullet under "## Modules" (what it keeps, who does what, what is signed, what it needs) and its id
  on the `modules/` line under "## Layout". A module with much to say gets a page of its own, `docs/<id>.md`,
  linked from that bullet (`docs/project-management.md`, `docs/inventory.md`). `docs/customizing.md` §5 names the shipped
  modules only in passing, so it needs nothing.
- If the core changed: the rule's row in `AGENTS.md` "Where the rules live", and a test in `tests/test_rules.py`
  that states it.

## 9. Tests

Write `tests/test_<id>.py`, using `tests/test_crm.py` as the pattern: a fixture that builds a snapshot hub
(`snapshot_hub(key, PACK, build, modules=[...])`, or `snapshot_onto(hub, key, build, modules=[...])` as in
`tests/test_module_workflows.py`; both are in `tests/conftest.py`), installing required modules first. Install it in a practice that is not a clinic
(the test practice `tests/packs/accounting`, as `tests/test_projects.py` does) when it does not need one: that proves it assumes no
patients. Cover:

- each workflow walked from start to every end, and a returned or rejected pass walked again;
- who may and may not read, write, move and sign (grants, `not_by`, agents never signing);
- each check, guard and action's refusal, with its message;
- the demo installing cleanly;
- a test that it names no practice (as `test_it_holds_no_health_information_and_names_no_practice` in test_crm).

Every shipped workflow, view and type is also checked by `tests/test_bpmn.py`, `tests/test_view_editor.py`, `tests/test_type_language.py` and the shipped-type tests in `tests/test_rules.py` (a
key of its own, and a workflow that fits its type: `test_every_shipped_type_fits_its_workflow_and_lists_only_values_a_record_can_be_in`),
with nothing to add.

## 10. Verify before calling it done

Use a branch of its own, in a worktree under `.claude/worktrees/<id>-module` with `.venv` symlinked to the main
checkout's. Never bind ports 8080, 9980 or 11434; Nova serves on 8200.

```sh
scripts/test-mongo.sh                                          # the test replica set on 127.0.0.1:27118
.venv/bin/python -m pytest -q tests/test_<id>.py               # while working
NOVA_TEST_SLOTS=2 scripts/test-parallel.sh auto tests/test_<id>.py -k <words>   # a few tests in shards, sharing the machine
NOVA_TEST_MONGO_TMPFS=1 NOVA_TEST_SLOTS=1 scripts/test-parallel.sh   # the full suite, every core
```

Then install it for real, with two policy owners, on a scratch database: `init --force` drops whatever
database `NOVA_DATABASE` and `NOVA_DATABASE_NAME` name, whatever `--state` says, so never run it
against a dev hub's database.

```sh
export NOVA_DATABASE='mongodb://127.0.0.1:27118/?replicaSet=rs0&directConnection=true'
export NOVA_DATABASE_NAME=<id>_check
S=$(mktemp -d)
.venv/bin/python -m nova.cli --state $S init --overlay harbourview --demo --force
# a module it requires that harbourview lacks (harbourview runs dms, qms, wiki, wiki-sop, inventory and project-management): plan,
# review and install that one first, the same way. A module harbourview already names was installed by `init`:
# for a change to one of those, use `module plan`, `module review` and `module upgrade` (docs/customizing.md §8)
.venv/bin/python -m nova.cli --state $S module plan <id>
.venv/bin/python -m nova.cli --state $S module review --as rana <id>
.venv/bin/python -m nova.cli --state $S module install --as dr-amara <id> --demo
.venv/bin/python -m nova.cli --state $S agents run --once
.venv/bin/python -m nova.cli --state $S verify
# afterwards: drop the <id>_check database and remove $S
```

If the module has agent work, run it once against the local Ollama default (client use of 11434 only) and read what
it answered: stand-ins alone do not verify an agent path. Report what passed and what did not, with the output.

Commit, merge and push as `AGENTS.md` and the user's standing instructions say.
