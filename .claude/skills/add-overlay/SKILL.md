---
name: add-overlay
description: Add a Nova overlay (<name>/pack.toml with base = "base" and requires = [...]), one client's practice on the base organization and the modules it requires, normally in the client's own repository, or change an existing one such as overlays/harbourview. Use it whenever someone wants a new clinic, office, firm, company or client org set up on Nova; wants to choose which modules one practice runs; wants to give one practice its own name, time zone, people, agents, portal, record keys or demo data; wants a kind of a module's type for one client (a Farmer under Individual); wants to attach a connector (GitHub); or wants one practice's own version of a workflow, skill, view or block. This applies even when they don't say "overlay" ("set up Northside with the clinic module", "a demo firm with crm and dms"). Not for changing a module for every practice, a new module (add-module), or a new connector.
---

# Add a Nova overlay

Nova is built in layers: the core (`nova/`), modules (`modules/<id>/`), connectors (`connectors/<id>/`), the base
organization (`base/`) and an overlay. There are no packs. An overlay is one practice: `base = "base"`, the modules it
`requires`, and its own members, agents, settings, subjects, portal and scripts. A kind of business is a module (the
accounting module, the clinic module, project-management); a practice is the overlay that requires it.

`overlays/harbourview` (a family clinic on `clinic`, `correspondence`, `dms`, `qms`, `wiki`, `wiki-sop`, `inventory`,
`project-management`), `overlays/tidewater` (an accounting firm on `accounting`, `crm`, `correspondence`) and
`overlays/openteams` (a software company on `wiki`, `contracts`, `project-management`, `dms`, `crm`, with the `github`
connector) are the shipped examples. A client's overlay normally lives in its own repository; `overlays/` in this
repository holds examples and demos only. Read these before writing anything:

- `docs/customizing.md` §2 (overlays), "A kind of another type", §8 (upgrades)
- `docs/overlays.md`: the `pack.toml` reference (`requires`, `[practice]`, `[[subjects]]`, roles, data classes, grants,
  members, `[types.X]`, `[role_words.X]`, `[connectors.X]`, `scripts/`, `replaces_types`)
- `nova/pack.py`: the module docstring, `_layers` (what is refused) and `_overlaid` (how the files merge);
  `nova/overlay_scripts.py` (what `scripts/` may declare); `nova/connectors.py`; `nova/defaults.py` (what the base
  organization generates)
- `base/base.toml`: what the base organization is (it brings no types, code or subjects)
- the closest example overlay's `pack.toml` and `scripts/demo.py`, top to bottom

## 1. Is it an overlay?

| They want | Do this |
|---|---|
| A running practice to work differently (a step's role, a field, a view) | the Settings pages, under change control; no file |
| One practice with its own name, people, modules or definitions | **an overlay** |
| Every practice to get a change to a module's types, workflows or skills | change the module itself (`modules/<id>`), raising its `version` |
| A capability or a trade no module has | a module (`docs/customizing.md` §5, §6, or the `add-module` skill), then require it in the overlay |
| GitHub, mail, chat or an outside MCP server | a connector the overlay attaches (`connectors = [...]`); not a module |
| Code: a guard, an action, a stand-in, demo data | an overlay's `scripts/`, or a module's `pack.py` when every practice would want it |

Settle these with the user before writing, and ask only what the request and the examples don't answer: the directory
name (it becomes the practice's id), the practice's name and time zone, its modules, its people and agents, its
connectors, and which definitions differ. A client's modules always go in its overlay's `requires`, never into a module
that does not need them.

## 2. How an overlay merges

The loader reads the required modules (each after the ones it requires), then the base organization, then the
overlay last (`_layers`, `_overlaid` in `nova/pack.py`):

- **`[practice]` is merged key by key**, one level deep. Name only what differs. A nested table is one key:
  `[practice.outbox.fax]` replaces the whole `outbox` another layer set, not just its fax.
- **Every other top-level key replaces the base's whole**, with two exceptions: `[types.X]` and `[role_words.X]` are said
  a type and a role at a time. Today the base organization sets almost nothing (`base/base.toml` holds `requires_core`), so
  there is little to replace, but the rule is the trap if the base grows: copy the base's whole key into the overlay and
  edit the copy. What the overlay writes adds to what the modules bring: a `[grants.<module role>]` gives that role
  more on top of the module's own grants (the module's stay), `[[roles]]` and `[[data_classes]]` are the overlay's own
  (a role or class id a module already has is refused), and `[[members]]` is the practice's people. `[internet]`
  (with `[internet.only]` and `[[internet.mcp]]`), `[[models.hosted]]` and `[portal]` are the overlay's, written whole.
- **A definition replaces a module's or the base's by its id, as a whole file.** `workflows/<id>.toml`, `skills/`,
  `blocks/`, `types/` and `views/` files whose id matches one a required module (or the base) has are used in their
  place, not merged with it; a new id is added. Copy the module's file and change it rather than writing only the lines
  that differ. The module's later upgrades then leave it alone, and `nova overlay status` says it is overridden.
- **The overlay's code is `scripts/`.** An overlay has no `pack.py` or `lib/`; set neither. Do not set `version` unless the
  overlay ships versions.

The loader refuses, with a message that says why: a `pack.py` or `lib/` in the overlay; an overlay that names itself as its
base; a module whose requirement is not installed first ("module qms builds on dms: install it first"); a role or code id
that is already taken; a `[portal] member` that is not one of the members; a `[types.X]` for a type no required module
brings. Leaving the base's `timezone` alone is fine; blanking it is refused.

## 3. pack.toml

Follow the examples' headers: say what the practice is, that it is an overlay on the base organization and what it runs.
If its people and clients are made up, say so in the header.

```toml
# Northside Family Practice: a family clinic on the clinic module, with a wiki and the CRM. An overlay on the base
# organization. Fictional.
base = "base"
requires = ["clinic>=1", "correspondence>=1", "wiki>=14", "crm>=14"]   # id and least version; installed first

[practice]
id = "northside"                     # the directory's name when left out
name = "Northside Family Practice"
timezone = "America/Toronto"         # whose clock "today" follows (the base organization does not say)

[[subjects]]
type = "Patient"                     # what its work is about: a type the clinic module brings
```

The base organization brings no types, members or subjects, so the overlay writes its settings, people, agents and
portal in full: copy what the closest example says and change it.

Other `[practice]` keys an overlay often sets: `jurisdiction`, `data_residency`, `escalation_role`, `shortcuts`,
`agent_rules` (sentences said to every agent), `[practice.outbox.<channel>]`, and the tables a module reads under its own
id (`[practice.crm]`, `[practice.qms]`; `docs/customizing.md` §2).

### The practice's words for a module's types and roles

An overlay says its own words without replacing a module's type or role:

```toml
[types.ContractProposal]             # key, label, plural, summary, number: nothing else
key = "SBIR"                         # its records are SBIR-1, SBIR-2...: one to eight capitals and digits, first a letter
label = "SBIR proposal"
plural = "SBIR proposals"

[types.Client]
number = "TW-{seq:04}"               # the pattern of the module's number series (the module's own is CL-0001)

[role_words.contracts-lead]          # not [roles.x]: TOML would read that as part of a [[roles]]
name = "SBIR lead"
description = "Runs the monthly SBIR review."
```

Say keys and number patterns before the first record: a type keeps the key its records were given. `overlays/openteams`
(SBIR words for the contracts module's `ContractBatch` and `ContractProposal`, which are kinds of the core's `Page`
owned in the wiki) and `overlays/tidewater` (client and invoice numbers) show both; `docs/overlays.md`, "A practice's
words for a module's type", has the refusals. Words in a module's workflows, demo data and letters are the module's:
tell the user about them rather than changing the module as part of the overlay, because that reaches every practice and
takes a version of its own.

## 4. Modules and connectors

`requires = [...]` lists every module the practice runs (id and least version, `"dms>=11"`). List each module's own
requirements too, as harbourview does. See what each needs with:

```sh
grep -H '^requires' modules/*/module.toml     # qms: dms; wiki-sop: dms, wiki; contracts: wiki; project-management: wiki
```

A module that is only recommended (tidewater's `dms`) is left out and named in the header. On a Nova install already
running from the overlay, adding a module to `requires` does not install it: Nova reports it as required but not installed
until one policy owner runs `module review` and another runs `module install`. An overlay upgrade installs no module and
adds no member (`docs/customizing.md` §8 has the steps for a running install). A module's own settings sit under
`[practice.<module>]`, and an upgrade replaces the whole `[practice]` table, so taking one out stops it being read.

A **connector** comes from outside Nova and is not in `requires`. Attach it by name, with its settings beside `[practice]`:

```toml
connectors = ["github"]              # or, with settings:
[connectors.github]                  # the connector's code reads them
read_env = "GITHUB_READ_TOKEN"       # NAMES of environment variables, never a token
stand_in = true                      # only in a demo: no call is made to GitHub
[[connectors.github.repo]]
...
```

The overlay must require the modules the connector `needs` (`connectors/<id>/connector.toml`; github needs
`project-management`). Its token variables, and `NOVA_ALLOW_INTERNET`, must be set for every process that ticks or runs
agents (`deploy/env.example`). A connector the overlay names that a running hub lacks is installed by `nova overlay review`
then `nova overlay upgrade`.

## 5. Its own people

Writing `[[members]]` writes every member the practice has, so the overlay writes all of them:

- **Give every agent a sponsor** from your people: an active person who reaches whatever the agent's roles reach.
- **Keep two policy owners**: people holding a role whose `[grants.<role>]` has `policy_owner = true`. Every change is
  proposed by one and approved by another.
- **Keep the `[portal] member`** if the overlay has a `[portal]` (tidewater's `client-portal`); the loader refuses a portal
  without one.
- **Leave no role empty that the modules give work to.** Work an agent hands back, or a person's step, goes to people
  holding its role. If the practice has no one for a role, give that role to someone who does the work, or tell the user
  that work will wait with nobody to take it. Find the roles with
  `grep -ho 'role = "[^"]*"' modules/<each required module>/workflows/*.toml | sort | uniq -c`.
- **Name the agents the modules expect.** A module's skills and workflows name agent roles; an overlay's agents
  (`projects-researcher`, `documents-agent`) hold them, with the skills and a low `max_risk`.
- **Name only members that exist in the demo.** The overlay's `scripts/demo.py` makes records for its own members
  (`responsible = "anne"`); a module's generic demo, if not replaced (`DEMO_REPLACES`), may name members the module's own
  roles expect, so run the demo (§9).

Agents and profiles change afterwards only through reviewed records, never by editing files on a running Nova install.
An agent that names no `model` is given Nova's default; to run on a hosted model the overlay lists it in
`[[models.hosted]]` (the table names exactly the agents that use it).

**An agent that reads the web or text strangers wrote** is named in the overlay's `[internet] agents` (member ids), and the
server must allow it too (`NOVA_ALLOW_INTERNET=1`). `[internet.only]` gives one agent only the tools it names; an
`[[internet.mcp]]` server always lists its `tools` by name. Such an agent holds only roles that read and writes nothing in
Nova: read `overlays/openteams/pack.toml` and docs/customizing.md, "Internet access". A skill that says how an agent talks
in a chat says `chat = true`.

## 6. Its own definitions

**A kind of a module's type** (`types/<Type>.toml` with `extends`) is usually better than replacing the type. It inherits
everything, and only adds fields, checks and links or narrows an inherited field. It shares its parent's key and counter
unless it sets its own `key`, and counts wherever the parent is named: references, lists, search, views, grants and
workflow triggers. An overlay may take types only from modules it requires.

```toml
# types/Farmer.toml, in an overlay that requires the accounting module (Individual is crm's kind of Client)
id = "Farmer"
extends = "Individual"
label = "Farmer"
plural = "Farmers"

[[field]]
name = "farm_name"
label = "Farm"
type = "string"
```

A module's code sees the kind as its parent only where it asks by family (`is_a`); the accounting module's does
throughout. Before adding a kind under a type another module's code reads, grep that module's `pack.py` for the parent's
id to see whether it compares exact types.

**Replacing a workflow, skill, view or block** for this practice only: copy the module's file (or the base's) to the same
path in the overlay, keep its `id`, and change it. Workflows are states and edges (`docs/workflows.md`); the old
`[[steps]]` form is abandoned. A role on work only limits who may be picked; agents never sign (`signer = "person"`). A
view or screen of the base organization is replaced the same way, by id, one or all; the base generates a list, tree and
record screen for every type, so a view is written only where the generated one is not what the practice wants.

**Types may extend only the core's, a required module's, or the overlay's own.** An overlay may permit more links between
modules it uses (a proposal's `budget` to a `Document`) in `[[link]]` on its own type or on a replaced one.

## 7. scripts/

An overlay's code is `scripts/<name>.py` (a Python name, not starting with `_`), reviewed by digest as a module's code is:
a changed script is not run until a policy owner reviews it (`nova overlay review`) and another upgrades to it
(`nova overlay upgrade`).

- **`scripts/demo.py`**: `demo(hub)`, run by `nova init --overlay <name> --demo` after the modules' own demos, and
  `DEMO_REPLACES = ["crm", ...]`, the modules whose generic demos are not run because this demo makes their records itself
  with the practice's own data. Demo data is invented, with common Canadian names; mark invented clients "(invented)".
- **`scripts/upgrades.py`**: `UPGRADES = {"<overlay>-<id>": fn(hub, actor)}`, run once each when the overlay is upgraded;
  ids start with the overlay's name; idempotent. A newly installed overlay has nothing an older version left, so none run.
- **Hooks**: `ACTIONS`, `PROVIDERS`, `STANDINS`, `GUARDS`, `CHECKS`, `WRITES`, `TICKS`, `PANELS`, `PAGES`, with ids that start
  with the overlay's name. `OUTSIDE` and `UNREAD` are not for a script: they change what an agent may read unread and stay
  with modules.

## 8. Where it lives

- Normally in a repository of its own (a client's), set up with `nova init --overlay <path>`, or found by name when the
  directory holding it is in `NOVA_OVERLAYS` (a path list; set, it replaces `overlays/` here). Its modules are found in
  `modules/` (or `NOVA_MODULES`), its connectors in `connectors/` (or `NOVA_CONNECTORS`), the base in `base/`.
- In this repository, `overlays/<name>/`, only when it is an example or demo that ships. Give a client's overlay a name no
  shipped example has: a name found in two places is refused.
- A Nova install records the overlay's absolute directory when it is set up and reads it from there on every start; if
  that directory has gone it looks the overlay up again by name, and runs it only if its files are the ones put into force.
  Set it up from the path where the overlay will stay, not from a worktree or scratch copy you will delete.
- An overlay's digest covers the base organization's files and its own; a change to any of them shows in
  `nova overlay status` on a running Nova install, and takes `nova overlay review` by one policy owner and
  `nova overlay upgrade` by another.

## 9. Shipping it here, as an example or demo (`overlays/`)

- Docs: add a row to the overlay table in `docs/customizing.md` §2, and name it on the `overlays/` line under "## Layout" in
  `README.md`. If it is a demo people should run, add its line to "Try another practice" in `docs/getting-started.md`.
- Tests: every file under `overlays/*` is picked up by `tests/test_bpmn.py`, `tests/test_view_editor.py`,
  `tests/test_type_language.py` and the lifecycle test in `tests/test_rules.py`. If a test fails with "no key of its own",
  "extends: ... is neither one of the core's base types", or refuses a module the overlay names, it is reading the overlay
  without its modules: fix the test, not the overlay.
- If the overlay replaces a module's or the base's whole table or definition to change part of it, add a test that loads both
  and checks that the copy differs only where it means to. A later change to the module then fails the test instead of
  passing unnoticed.
- If the overlay brings types or replaced workflows, add a test like
  `test_an_overlay_s_own_kind_of_individual_is_filed_like_any_individual` (`tests/test_accounting_office.py`, on the
  Tidewater overlay) that walks its own definitions.

## 10. Verify before calling it done

Use a branch of its own (a worktree under `.claude/worktrees/<name>-overlay` with `.venv` symlinked to the main
checkout's). Never bind ports 8080, 9980 or 11434; Nova serves on 8200.

```sh
scripts/test-mongo.sh                                              # the test replica set on 127.0.0.1:27118
.claude/skills/add-overlay/scripts/check-overlay.sh <name or path>    # add --no-demo if the demo cannot run (§5)
```

The script reads the overlay as Nova will and says what it requires, attaches, adds and replaces. Check that list against
what you meant: an unexpected "replaces the base's whole 'x'" or "replaces by id" is the §2 trap. It then sets up a Nova install from the
overlay in a fresh database of its own (never `--force`, which drops whatever database `NOVA_DATABASE` names), runs the
agents once, verifies the track and drops the database. Run it from the checkout whose code you mean to test. The agents run
on Nova's default model, the local Ollama one, so read what they answered in its output; with `NOVA_DEFAULT_MODEL=standin`
it is a quicker check of the files alone.

If the overlay ships in `overlays/`, run the tests that read it (the files named in §9); a full run is for the owner to ask.

If the overlay changes agent work (agents, skills, workflows with agent steps), make sure that work ran on the local
Ollama default (client use of 11434 only) and read what it answered: stand-ins alone do not verify an agent path. Report
what passed and what did not, with the output.

Commit, merge and push as `AGENTS.md` and the user's standing instructions say.
