---
name: add-pack
description: Add a practice pack to Nova (packs/<kind>), a kind of business no shipped pack fits. Covers choosing between an overlay, a module and a full pack; writing pack.toml, types, workflows, skills and pack.py; installing it into a scratch database; running its agents; verifying the track; testing it; and updating the docs. Use when asked to add, create or scaffold a pack or a new kind of business (a law firm, a dental office, a repair shop) on Nova. For one clinic, office or firm on a pack that already ships (a custom overlay), use add-overlay instead.
---

# Adding a pack to Nova

A pack makes a Nova install one kind of practice. The core knows nothing about any one practice, so a new domain goes into
its pack, never into `nova/`. This skill is the order of work. The reference is the docs, which change
often, so read them each time instead of trusting a summary here:

- `docs/packs.md`: `pack.toml`, record types, views, skills, `pack.py`
- `docs/customizing.md`: section 2 (overlays), section 5 (modules), section 6 (packs)
- `docs/workflows.md`: workflows as states and edges, work, risk, context, change control
- the docstring of `nova/schema.py`: the whole type language
- `tests/packs/accounting`: the smallest pack that works (about 300 lines)
- `packs/accounting-office`: a thin root over the accounting module (a full pack's practice part: members, portal, demo); `overlays/harbourview`: an overlay (overlays are not kept in `packs/`; `find` refuses a pack that names a `base` there)

## 1. Decide what it is

| The ask | Write | Where |
|---|---|---|
| One clinic or office on a pack that already ships (its name, people, modules, a few types or workflows of its own) | an **overlay**: the `add-overlay` skill | `overlays/<client>/pack.toml` with `base = "<pack>"` (normally the client's own repository) |
| A capability any kind of practice could install (a visitor log, stock, document control) | a **module**, not a pack | `modules/<id>/module.toml` (customizing.md section 5) |
| A kind of business no shipped pack fits (a law firm, a dental office, a repair shop) | a **pack** | `packs/<kind>/pack.toml`, types, workflows, skills, `pack.py` |

Overlays are the most common case. A client's choices go in that client's overlay, never in the shared pack: the
shared packs name no modules, and each overlay names the modules its practice runs. If the ask could be read more
than one way, ask the user which it is before writing anything.

## 2. Work on a branch

Make a worktree and branch, and use the main checkout's virtualenv:

```sh
git worktree add .claude/worktrees/<name> -b <name> main
ln -s "$(git rev-parse --show-toplevel)/.venv" .claude/worktrees/<name>/.venv
```

Do all the work there. Other sessions may be working in the main checkout.

## 3a. An overlay

The `add-overlay` skill covers overlays in full: what replaces the base's whole, an overlay with people of its own,
a kind of a base type, and a script that checks one end to end. In short:

```toml
# overlays/<client>/pack.toml (or in the client's own repository)
# <Client name>: the <base> pack with ... (say what this practice is and what it changes). Fictional.
base = "accounting-office"
modules = ["crm", "dms"]                 # the modules this practice runs, installed with it

[practice]
id = "<client>"
name = "<Client name>"
timezone = "America/Halifax"
```

How the loader merges it (`_layers` and `_overlaid` in `nova/pack.py`):

- `[practice]` keys replace the base's one at a time. Write only what differs.
- Any other top-level key replaces the base's whole. If you write `[[members]]`, you write every member. The same
  goes for `[[roles]]`, `[[data_classes]]` and `[grants]`: one `[grants.staff]` replaces every role's grants, not only
  staff's.
- A file in `types/`, `workflows/`, `skills/`, `blocks/` or `views/` replaces the base's file with the same `id`. A
  new id is added.
- A new type may be a kind of one of the base's types (`extends = "Individual"`). It only adds or narrows.
- An overlay has no `pack.py`. Loading fails if one is there, because only the base's reviewed code runs.
- The base must be a full pack, not another overlay.

## 3b. A full pack

Copy `tests/packs/accounting` to `packs/<kind>/`, delete its `__pycache__`, and rewrite it in this order:

1. **`[practice]`**: `requires_core`, `id`, `kind`, `name`, `jurisdiction`, `data_residency`, `timezone` and
   `escalation_role`. Put `version` at the top of the file. `timezone` is required. The pack's id is its `kind`
   (else its directory's name), so make the directory name and `kind` the same. Match `requires_core` to
   `CORE_CONTRACT` in `nova/contract.py`.
2. **`[[subjects]]`**: who or what the work is about, one table each (the first is the main one, which the top bar
   searches; a path, label and icon give each its own pages). Each is a record type that `extends = "Subject"`.
3. **Data classes, then grants.** Permissions are per data class, never per record type. Design the classes
   first, then give each role the narrowest grants that let it do its job. Give two people `policy_owner = true`,
   because every change needs one policy owner to propose it and a second to approve it.
4. **Members.** One person has `owner = true`. Every agent has a `sponsor` who is an active person, a `roles` list
   and a `profile` with `max_risk` and `skills`. Leave out `model`: the agent then gets Nova's default (a local
   Ollama model). Do not ship `model = "standin"`; the tests set stand-ins themselves.
5. **`types/*.toml`**: extend a core base type where one fits (`Subject`, `Booking` and the rest in
   `nova/base/`) so the core's pages and every module work with it. Set `key` and `data_class`. Use
   `decimal` with `scale` for money, `[number]` for document numbers, `final` and `reverses` for sign-off that
   holds, and `[[check]]` for rules every write must keep.
6. **`workflows/*.toml`**: write each workflow as the record's states and the edges between them. Do not use the
   old step form. Put `role`, `skill`, `risk` and `context` on each piece of work. A gate is signed by a person
   (`signer = "person"`), never an agent. A state that holds a gate needs at least two edges out. Every state of a
   type's own workflow must be a value of that type's state field.
7. **`skills/*.toml`**: list the output fields in the order the model should write them. A skill that says how an agent
   talks with a person in a chat says `chat = true`. A model writes the
   required fields first, and a small model may stop there.
8. **`pack.py`**, kept small. Its names are listed in docs/packs.md under "pack.py" (`ACTIONS`, `PROVIDERS`, `GUARDS`,
   `CHECKS`, `WRITES`, `STANDINS`, `TICKS` for clock work, `OUTSIDE` and `UNREAD` for outside words, `UPGRADES`, `demo`). Write
   `OUTSIDE` and `UNREAD` as literal dicts, say in their `words` what goes out, and note that `TICKS`, `OUTSIDE` and `UNREAD` are
   names Nova reserves (core 1.6). Write a `STANDINS` entry
   for every skill so the demo and the tests run without a model. Put hard rules in `GUARDS`. `demo(hub)` makes the
   demo records. The runtime is the standard library, pymongo and pypdf only. Never `eval` or `exec` model output;
   conditions use `nova/expr.py`.

A pack whose agents read the web or text strangers wrote names them in `[internet] agents`, may limit one to chosen tools
with `[internet.only]` and approves each outside MCP server in `[[internet.mcp]]` (its `tools` always listed); the server
must also allow it (`NOVA_ALLOW_INTERNET=1`). Such an agent writes nothing in Nova (docs/customizing.md, "Internet
access"). A type a person may make from a chat answer says `[keep]`. Settings for a module the pack's practice runs sit
under `[practice.<module>]`, and the names of the environment variables that hold its tokens, never the tokens.

Seed members, firms, clients and demo records are fictional. Say so in the header comment of `pack.toml`.

If the pack needs something the core cannot do, add it to the core as something any practice could use, with a
rule test (see AGENTS.md, "Where the rules live"). The new domain's words and types stay out of `nova/`.
Two tests guard this: `tests/test_core_is_neutral.py` and `test_the_core_names_no_pack_type` in
`tests/test_other_practice.py`. When the new trade has whole words of its own, add them to the list in the first
test, so the core stays free of them too.

## 4. Load it, install it, verify it

Load it first. This shows the first problem quickly, by file and key:

```sh
.venv/bin/python -c "from nova import pack; p = pack.load('packs/<name>'); print(p.id, p.version, sorted(p.skills))"
```

Then install it with its demo into a **scratch database**. `init --force` drops the database that
`NOVA_DATABASE` and `NOVA_DATABASE_NAME` name, whatever `--state` says. Never point it at a dev
install's database:

```sh
scripts/test-mongo.sh   # the one-node replica set on 127.0.0.1:27118
export NOVA_DATABASE="mongodb://127.0.0.1:27118/?replicaSet=rs0&directConnection=true"
export NOVA_DATABASE_NAME=scratch_<name> NOVA_DEFAULT_MODEL=standin
PH=".venv/bin/python -m nova.cli --state <scratchpad>/state-<name>"
$PH init --pack packs/<name> --demo --force && $PH agents run --once && $PH verify
```

`--pack` also takes a path, so an overlay can be tried from outside `packs/` before it is added there. Installing an
overlay on `accounting-office` takes about a minute. When you are done, drop the scratch database and delete the
state directory:

```sh
.venv/bin/python -c "import pymongo; pymongo.MongoClient('$NOVA_DATABASE').drop_database('scratch_<name>')"
```

Then run the agents on a real local model before calling the pack verified. Run
`unset NOVA_DEFAULT_MODEL`, install again so the agents get the default Ollama model, and run
`$PH agents run --once`. Check that their answers pass the guards. To look at the pages, run
`$PH serve --dev --port <free port>` and sign in as each role. Never use ports 8080, 9980 or 11434.

## 5. Test it

A full pack gets `tests/test_<kind>.py`. It builds its practice once with `snapshot_hub`, as
`tests/test_other_practice.py` and `tests/test_accounting_office.py` do:

```python
import pytest

from conftest import quiet, snapshot_hub
from nova.agents.runner import run_all_local
from nova.hub import Denied

PACK = "<kind>"

@pytest.fixture
def practice(monkeypatch):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    return snapshot_hub("<kind>", PACK, lambda h: h.install(PACK))
```

Test what the practice relies on. A main workflow runs end to end on stand-ins (`run_all_local`). A role cannot
read a class it is not granted (`Denied`). An agent is not eligible for a gate. Each guard refuses what it should.
The track verifies (`hub.track.verify()["ok"]`). An overlay usually needs no test file of its own, unless it adds
types or workflows.

These tests already cover every pack under `packs/` and every module, so run them too:

- `test_every_shipped_type_fits_its_workflow_and_lists_only_values_a_record_can_be_in` in `tests/test_rules.py`
- `tests/test_core_is_neutral.py` and `tests/test_other_practice.py`

```sh
.venv/bin/python -m pytest -q tests/test_<kind>.py tests/test_core_is_neutral.py tests/test_other_practice.py
NOVA_TEST_MONGO_TMPFS=1 NOVA_TEST_SLOTS=1 scripts/test-parallel.sh   # the whole suite, all cores, before you finish
```

## 6. Update the docs

- `docs/customizing.md`, section 2: the table of packs that ship in `packs/`, and the count above it.
- `README.md`: the `packs/` line in the layout near the end.
- `docs/getting-started.md`, "Try another practice": a line to install it, if people should try its demo.
- The `pack.toml` header: what the pack is and how its work is split between agents and people. After the
  first release, raise `version` with each change and add a line saying what changed (as `accounting-office` does).
  A running Nova install takes a new version through `pack review` and `pack upgrade` by two policy owners. An
  upgrade replaces the whole `[practice]` table and adds no member and installs no module (docs/customizing.md §8).

## 7. Finish

Run AGENTS.md's "Checks before you finish" with the scratch database from step 4, not the default one. Commit,
merge and push as AGENTS.md and the user's standing instructions say. Remove the worktree when the branch is
merged.
