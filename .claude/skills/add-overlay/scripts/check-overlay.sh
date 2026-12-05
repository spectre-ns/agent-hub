#!/usr/bin/env bash
# Check a custom overlay end to end, without touching any Nova install that is already set up.
#
#   .claude/skills/add-overlay/scripts/check-overlay.sh <overlay name or path> [--no-demo]
#
# 1. reads the overlay as Nova would (the modules it requires, the base organization, the overlay) and says what it
#    adds and replaces;
# 2. sets up a Nova install from it in a database of its own (a fresh name, never --force), with the demo unless --no-demo;
# 3. lets the agents work their inboxes once, and verifies the track;
# 4. drops that database and its state directory, whatever happened.
#
# The agents run on Nova's default model: the local Ollama one, unless NOVA_DEFAULT_MODEL names another
# (standin for a quick check of the files alone).
# The database server is $NOVA_DATABASE, else the test replica set scripts/test-mongo.sh starts
# (127.0.0.1:27118). Run it from anywhere in the repository or a worktree of it (with .venv linked).
set -euo pipefail

overlay="${1:?usage: check-overlay.sh <overlay name or path> [--no-demo]}"
demo="--demo"
[[ "${2:-}" == "--no-demo" ]] && demo=""

root="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
py="$root/.venv/bin/python"
[[ -x "$py" ]] || py=python3
cd "$root"

export NOVA_DATABASE="${NOVA_DATABASE:-mongodb://127.0.0.1:27118/?replicaSet=rs0&directConnection=true}"
export NOVA_DATABASE_NAME="overlay_check_$(date +%s)_$$"
state="$(mktemp -d -t overlay-check-XXXXXX)"

cleanup() {
    "$py" - <<'EOF' || echo "could not drop the scratch database $NOVA_DATABASE_NAME: drop it by hand" >&2
import os
from pymongo import MongoClient
MongoClient(os.environ["NOVA_DATABASE"], serverSelectionTimeoutMS=5000).drop_database(
    os.environ["NOVA_DATABASE_NAME"])
EOF
    rm -rf "$state"
}
trap cleanup EXIT

echo "== 1. reading $overlay"
OVERLAY="$overlay" "$py" - <<'EOF'
import os, tomllib
from nova import pack as packmod

ov = packmod.load(os.environ["OVERLAY"])
own = tomllib.loads((ov.dir / "pack.toml").read_text())
if own.get("base") != "base":
    raise SystemExit(f'{ov.dir}/pack.toml must say base = "base" (the base organization)')
base = tomllib.loads((packmod.find_base() / "base.toml").read_text())
print(f"practice: {ov.practice.get('name')} (id {ov.practice.get('id')}), version {ov.version}, on the base organization")
print(f"modules it requires, in install order: {', '.join(m.id for m in ov.modules) or 'none'}")
print(f"connectors it attaches: {', '.join(c.id for c in ov.connectors) or 'none'}")
for key in sorted(k for k in own if k not in ("base", "version", "requires", "practice", "connectors", "types", "role_words")):
    print(f"replaces the base's whole {key!r}" if key in base else f"sets {key!r}")
if own.get("practice"):
    print(f"[practice] keys it sets: {', '.join(sorted(own['practice']))}")
if ov.type_words or ov.type_numbers:
    print(f"words or numbers it sets on module types: {', '.join(sorted(set(ov.type_words) | set(ov.type_numbers)))}")
if ov.role_words:
    print(f"words it sets on module roles: {', '.join(sorted(ov.role_words))}")
for what, attr in (("type", "type_sources"), ("workflow", "workflow_sources"), ("skill", "skills"),
                   ("block", "block_sources"), ("view", "view_sources")):
    mine = set(getattr(ov, attr))
    theirs = set().union(*(getattr(m, attr) for m in ov.modules)) if ov.modules else set()
    added = sorted(mine - theirs)
    replaced = sorted(mine & theirs)
    if added:
        print(f"{what}s it adds: {', '.join(added)}")
    if replaced:
        print(f"{what}s it replaces by id (the whole file, not merged): {', '.join(replaced)}")
scripts = sorted(f.name for f in (ov.dir / "scripts").glob("*.py")) if (ov.dir / "scripts").is_dir() else []
print("scripts: " + (", ".join(scripts) or "none"))
EOF

echo "== 2. setting up a Nova install from it in the scratch database $NOVA_DATABASE_NAME"
"$py" -m nova.cli --state "$state" init --overlay "$overlay" $demo

echo "== 3. agents work their inboxes once; the track is verified"
"$py" -m nova.cli --state "$state" agents run --once
"$py" -m nova.cli --state "$state" verify

echo "== the overlay sets up${demo:+, its demo runs} and the track verifies"
