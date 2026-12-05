---
name: add-overlay
description: Add a Nova custom overlay (<name>/pack.toml with base = "base" (the base organization) or a pack, normally in the client's own repository), one client's practice on the modules it requires, or change an existing one such as overlays/harbourview. Use it whenever someone wants a new clinic, office, firm or client org set up on the clinic module, the accounting-office pack or any modules; wants to choose which modules one practice runs; wants to give one practice its own name, time zone, people, agents or portal; wants a kind of a pack's type for one client (a Farmer under Individual); or wants one practice's own version of a workflow, skill, view or block. This applies even when they don't say "overlay" ("set up Northside on the clinic pack", "a demo firm with crm and dms"). Not for changing a shared pack for every practice, a new module, or a new kind of business (add-pack).
---

# Add a Nova custom overlay

An overlay is one practice: it names its `base` (the base organization, `base = "base"`, or a pack) and the modules it
`requires`. It is how one clinic or office gets its own name, people, modules and definitions. `overlays/harbourview` is
the shipped example of an overlay on the base organization: a family clinic on the `clinic` and `correspondence`
modules, with its own people, agents, portal, calendar and demo (`scripts/demo.py`). A client's overlay normally lives in its own repository, not here; `overlays/` in this repository
holds the examples and demos. Read these before writing anything:

- `docs/customizing.md` §2 (overlays), "A kind of another type", §8 (upgrades)
- `docs/packs.md`: the `pack.toml` reference (practice, subjects, roles, data classes, grants, members, portal)
- `nova/pack.py`: the module docstring, `_layers` (what is refused) and `_overlaid` (how the files merge)
- the base's `pack.toml`, top to bottom: its header says what it is, and every key you replace is there
- `tests/test_rules.py::test_a_custom_overlay_is_the_base_organization_with_its_own_modules_and_changes`, the mechanism's test

## 1. Is it an overlay?

| They want | Do this |
|---|---|
| A running practice to work differently (a step's role, a field, a view) | the Settings pages, under change control; no file |
| One practice on a shipped pack, with its own name, people or modules | **an overlay** |
| Every practice on that pack to change | change the pack itself (`packs/<pack>`), raising its `version` |
| A capability any practice could install | a module (`docs/customizing.md` §5, or the `add-module` skill), then name it in the overlay |
| A different kind of business | a new pack: the `add-pack` skill (`docs/customizing.md` §6) |
| Code: a guard, an action, a stand-in | not an overlay, which brings no `pack.py`; put it in the base (written generically) or in a module |

Settle these with the user before writing, and ask only what the request and the base don't answer: the base, the
directory name (it becomes the practice's id), the practice's name and time zone, its modules, whether it has its own
people, and which definitions differ. Shared packs stay module-free (the tests install modules themselves), so a
client's modules always go in its overlay, never in the shared pack.

## 2. How an overlay merges

The loader reads the base, then puts the overlay on top (`_overlaid` in `nova/pack.py`):

- **`[practice]` is merged key by key**, one level deep. Name only what differs. A nested table is one key:
  `[practice.outbox.fax]` replaces the base's whole `outbox`, not just its fax.
- **Every other top-level key replaces the base's whole.** This is the trap. A single `[grants.partner]` drops every
  other role's grants; a single `[portal.wording]` drops the rest of `[portal]`; one `[[roles]]` means you write every
  role. The same holds for `modules`, `members`, `data_classes`, `subjects`, `calendar`, `events`, `record_labels`,
  `models` and `internet` (`[internet]`, with its `[internet.only]` and `[[internet.mcp]]`). To change part of one, copy the base's whole key into the overlay and edit the copy.
- **A definition replaces the base's by its id, as a whole file.** `workflows/<id>.toml`, `skills/`, `blocks/`,
  `types/`, `views/` and `extends/` files whose id matches the base's are used in its place, not merged with it; a new
  id is added. Copy the base's file and change it, rather than writing only the lines that differ.
- **The code is the base's, and so are the pack id and version.** Do not set `version` or `[practice] kind`: Nova
  still calls the practice by its base's pack id, and an upgrade of the base is what ships new versions to it.

The loader refuses, with a message that says why: a `pack.py` in the overlay; a base that is itself an overlay (build
on the pack it is built on); a base that names itself; a module whose requirement is not listed with it ("module qms
builds on dms: install it first"); a `[portal] member` that is not one of the members. Leaving the base's
`timezone` alone is fine; blanking it is refused.

## 3. pack.toml

Follow harbourview's header: say what the practice is, that it is a custom overlay (on the base organization) and what
it runs. If its people and clients are made up, say so in the header, as the shipped
packs do.

```toml
# Northside Family Practice: a family clinic on the clinic module, with a wiki and the CRM. A custom overlay on the
# base organization.
base = "base"
requires = ["clinic>=1", "correspondence>=1", "wiki>=14", "crm>=14"]   # id and least version; installed first

[practice]
id = "northside"                     # the directory's name when left out
name = "Northside Family Practice"
timezone = "America/Toronto"         # whose clock "today" follows (the base organization does not say)

[[subjects]]
type = "Patient"                     # what its work is about: a type the clinic module brings
```

An overlay on the base organization has its settings, people, agents and portal written out in full (copy what
`overlays/harbourview/pack.toml` says and change it): the base organization brings no types, members or subjects.

Other `[practice]` keys an overlay often sets: `jurisdiction`, `data_residency`, `escalation_role`, `shortcuts`,
`agent_rules` (sentences said to every agent), `[practice.outbox.<channel>]` (see `docs/customizing.md` §2).

The base names its own practice in more places than `[practice] name`. Grep its `pack.toml` for the name (the
accounting office's "Tidewater", the clinic's "Harbourview"). The `[portal]` title, privacy line and contact lines are
there, so a practice that wants its own name on the portal copies the whole `[portal]` and its sub-tables (§2) and
changes the strings. Record numbers are a `pattern` on a module's types (the accounting module's Client `CL-0001` and
Invoice `INV-2026-0001`). An overlay says its own without copying the type: `[types.Client] number = "TW-{seq:04}"` and
`[types.Invoice] number = "TW-{year}-{seq:04}"` in its pack.toml, next to the `key`, `label`, `plural` and `summary` it
may say the same way (`docs/packs.md`, "A practice's words for a module's type"; `overlays/tidewater` does it). Give a
Nova install its numbers before it makes any records: a number once given is kept. Names in the base's workflows, demo data and `pack.py` (a letter's sign-off) are the shared pack's. Tell the
user about them rather than changing the shared pack or the core as part of the overlay: that change reaches every
practice on the pack and takes a version of its own, so it is the user's to decide.

## 4. Modules

`requires = [...]` lists every module the practice runs (id and least version, `"dms>=11"`), installed with it. List each
module's requirements too, as harbourview does (`["clinic>=1", "correspondence>=1", "dms>=11", "qms>=10", ...]`).
See what each one needs with:

```sh
grep -H '^requires' modules/*/module.toml     # qms: dms; wiki-sop: dms, wiki; plm: dms, qms, inventory>=7
```

On a Nova install already running from the overlay, adding a module to the list does not install it. Nova reports it as
named but never installed until one policy owner runs `module review` and another runs `module install`. A pack upgrade
installs no module and adds no member (docs/customizing.md §8 has the steps for a running install). A module's own
settings sit under `[practice.<module>]`, and an upgrade replaces the whole `[practice]` table, so taking one out stops it
being read. The github connector's `[connectors.github]` (an overlay table beside `[practice]`) names the environment variables that hold its tokens (`read_env`,
`write_env`, `review_env`), never a token; set `stand_in = true` only in a demo (no call is made to GitHub). Those
variables, and `NOVA_ALLOW_INTERNET`, must be set for every process that ticks or runs agents (`deploy/env.example`).

## 5. Its own people

Writing `[[members]]` replaces the base's whole list, so the overlay writes every member:

- **Keep the agents and services the base relies on**, or the work they do goes to people and the portal stops.
  Find them with `grep -B3 'kind = "\(agent\|service\)"' packs/<base>/pack.toml`. Give each a sponsor from your
  people: the sponsor must be an active person who reaches whatever the agent's roles reach.
- **Keep the `[portal] member`** (the tidewater overlay: `client-portal`); the loader refuses an overlay without it.
- **Keep two policy owners**: people holding a role whose `[grants.<role>]` has `policy_owner = true` (the accounting
  office's `accounting-partner` and `accounting-manager`, from the accounting module). Every change is proposed by one and approved by another.
- **Leave no role empty that the base gives work to.** Work an agent hands back, or a person's step, goes to people
  holding its role. If the practice has no one for a role (no staff accountant, no payroll administrator), give that
  role to someone who does the work, or tell the user that work will wait with nobody to take it. Find the roles
  with `grep -ho 'role = "[^"]*"' packs/<base>/workflows/*.toml modules/<each required module>/workflows/*.toml | sort | uniq -c`
  (a base that is a thin root over modules keeps its workflows, roles and grants in them).
- **The base's code names the base's people.** `pack.py`'s `demo()` and its stand-ins are the base's code. The
  Tidewater demo (an overlay's `scripts/demo.py`) makes clients with `responsible = "anne"`, so an overlay without `anne` fails
  `init --demo` ("Account manager: there is no member 'anne'"). List the member ids the base's code names:

  ```sh
  b=packs/<base>; for id in $(grep -A1 '^\[\[members\]\]' $b/pack.toml | grep -o '^id = "[^"]*"' | cut -d'"' -f2)
  do grep -q "\"$id\"" $b/pack.py && printf '%s ' "$id"; done; echo
  # overlays/tidewater's own demo: anne rob priya sophie documents-agent tax-agent bookkeeping-agent client-portal
  # overlays/harbourview's own demo: rana dr-amara dr-liam jo portal lab-feed
  ```

  Keep those ids (a member's `name` and `title` can be your own), or set the overlay up without `--demo`.

Agents and profiles change afterwards only through reviewed records, never by editing files on a running Nova install.

**An agent that reads the web or text strangers wrote** is named in the overlay's `[internet] agents` (member ids), and the
server must allow it too (`NOVA_ALLOW_INTERNET=1`). `[internet.only]` gives one agent only the tools it names
(`pr-reviewer = ["mcp:github"]`: no search or fetch beside a private repository); an `[[internet.mcp]]` server always lists
its `tools` by name (an empty list is refused). Such an agent holds only roles that read, and writes nothing in Nova:
read `overlays/openteams/pack.toml` and docs/customizing.md, "Internet access". A skill that says how an agent talks in a
chat says `chat = true`.

## 6. Its own definitions

**A kind of one of the base's types** (`types/<Type>.toml` with `extends`) is usually better than replacing the
type. It inherits everything, and only adds fields, checks and links or narrows an inherited field. It shares its
parent's key and counter unless it sets its own `key`, and counts wherever the parent is named: references, lists,
search, views, grants and workflow triggers.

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

The base's code sees the kind as its parent only where it asks by family (`is_a`). The accounting office's code does
throughout. Before adding a kind under a type another base's code reads, grep that `pack.py` for the parent's id to
see whether it compares exact types.

**Replacing a workflow, skill, view or block** for this practice only: copy the base's file to the same path in the
overlay, keep its `id`, and change it. Workflows are states and edges (`docs/workflows.md`); the old `[[steps]]` form
is abandoned. A role on work only limits who may be picked; agents never sign (`signer = "person"`).

## 7. Where it lives

- Normally in a repository of its own (a client's), set up with `--pack <path>`, or found by name when the directory
  holding it is in `NOVA_OVERLAYS` (a path list; set, it replaces `overlays/` here). Its `base` is still found in
  `packs/`. Avoid pointing `NOVA_PACKS` at the overlay's directory: it replaces `packs/` for the base's lookup too, so
  the base is not found ("no practice pack at general-practice") unless it is there as well.
- In this repository, `overlays/<name>/`, only when it is an example or demo that ships. Never in `packs/`: a pack
  that names a `base` is refused there, and one without a `base` is refused in an overlay directory. A name found in
  both places is refused too, so give a client's overlay a name no shipped pack or example has.
- A Nova install records the overlay's absolute directory when it is set up and reads it from there on every start;
  if that directory has gone it looks the overlay up again by name (`NOVA_OVERLAYS`), and runs it only if its files are
  the ones put into force. Set it up from the path where the overlay will stay, not from a worktree or scratch copy
  you will delete.
- An overlay's digest covers its base's files too. A change to either one shows in `pack status` on a running Nova install,
  and takes `pack review` by one policy owner and `pack upgrade` by another.

## 8. Shipping it here, as an example or demo (`overlays/`)

- Docs: add a row to the overlay table in `docs/customizing.md` §2, and name it on the `overlays/` line under "## Layout" in
  `README.md`. If it is a demo people should run, add its line to "Try another practice" in
  `docs/getting-started.md`.
- Tests: every file under `packs/*` and `overlays/*` is picked up by `tests/test_bpmn.py`, `tests/test_view_editor.py`,
  `tests/test_type_language.py` and the lifecycle test in `tests/test_rules.py`. The two shipped-type tests
  (`test_every_shipped_type_has_a_key_no_other_shipped_type_has` and
  `test_every_shipped_type_fits_its_workflow_and_lists_only_values_a_record_can_be_in`) read an overlay with its base,
  so a kind of a base type needs no key of its own to pass them, and the CRM's "no shared pack installs it" test
  skips overlays. If a test fails with "no key of its own", "extends: ... is neither one of the core's base types", or
  refuses a module the overlay names, it is reading the overlay without its base or as a shared pack: fix the test,
  not the overlay.
- If the overlay copies a whole table from its base to change part of it (`[grants]`, `[portal]`), add a test that
  loads both packs and checks that the copy differs from the base only where it means to. A later change to the
  base's table then fails the test instead of passing unnoticed.
- If the overlay brings types or replaced workflows, add a test like
  `test_an_overlay_s_own_kind_of_individual_is_filed_like_any_individual` (`tests/test_accounting_office.py`, on the Tidewater overlay) that
  walks its own definitions.

## 9. Verify before calling it done

Use a branch of its own (a worktree under `.claude/worktrees/<name>-overlay` with `.venv` symlinked to the main
checkout's). Never bind ports 8080, 9980 or 11434; Nova serves on 8200.

```sh
scripts/test-mongo.sh                                              # the test replica set on 127.0.0.1:27118
.claude/skills/add-overlay/scripts/check-overlay.sh <name or path>    # add --no-demo if the demo cannot run (§5)
```

The script reads the overlay as Nova will and says what it adds and replaces. Check that list against what you
meant: an unexpected "replaces the base's whole 'grants'" is the §2 trap. It then sets up a Nova install from the overlay in a
fresh database of its own (never `--force`, which drops whatever database `NOVA_DATABASE` names), runs the
agents once, verifies the track and drops the database. Run it from the checkout whose code you mean to test. The
agents run on Nova's default model, the local Ollama one, so read what they answered in its output; with
`NOVA_DEFAULT_MODEL=standin` it is a quicker check of the files alone.

If the overlay ships in `overlays/`, also run the full suite, since the shipped-files tests read it:

```sh
NOVA_TEST_MONGO_TMPFS=1 NOVA_TEST_SLOTS=1 scripts/test-parallel.sh
```

If the overlay changes agent work (agents, skills, workflows with agent steps), make sure that work ran on the local
Ollama default (client use of 11434 only) and read what it answered: stand-ins alone do not verify an agent path.
Report what passed and what did not, with the output.

Commit, merge and push as `AGENTS.md` and the user's standing instructions say.
