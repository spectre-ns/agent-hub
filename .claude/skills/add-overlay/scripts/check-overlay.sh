#!/usr/bin/env bash
# Check a custom overlay end to end, without touching any hub that is already set up.
#
#   .claude/skills/add-overlay/scripts/check-overlay.sh <overlay name or path> [--no-demo]
#
# 1. reads the overlay as the hub would (base + overlay) and says what it adds and replaces;
# 2. sets up a hub from it in a database of its own (a fresh name, never --force), with the demo unless --no-demo;
# 3. lets the agents work their inboxes once, and verifies the track;
# 4. drops that database and its state directory, whatever happened.
#
# The agents run on the hub's default model: the local Ollama one, unless PRACTICEHUB_DEFAULT_MODEL names another
# (standin for a quick check of the files alone).
# The database server is $PRACTICEHUB_DATABASE, else the test replica set scripts/test-mongo.sh starts
# (127.0.0.1:27118). Run it from anywhere in the repository or a worktree of it (with .venv linked).
set -euo pipefail

overlay="${1:?usage: check-overlay.sh <overlay name or path> [--no-demo]}"
demo="--demo"
[[ "${2:-}" == "--no-demo" ]] && demo=""

root="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
py="$root/.venv/bin/python"
[[ -x "$py" ]] || py=python3
cd "$root"

export PRACTICEHUB_DATABASE="${PRACTICEHUB_DATABASE:-mongodb://127.0.0.1:27118/?replicaSet=rs0&directConnection=true}"
export PRACTICEHUB_DATABASE_NAME="overlay_check_$(date +%s)_$$"
state="$(mktemp -d -t overlay-check-XXXXXX)"

cleanup() {
    "$py" - <<'EOF' || echo "could not drop the scratch database $PRACTICEHUB_DATABASE_NAME: drop it by hand" >&2
import os
from pymongo import MongoClient
MongoClient(os.environ["PRACTICEHUB_DATABASE"], serverSelectionTimeoutMS=5000).drop_database(
    os.environ["PRACTICEHUB_DATABASE_NAME"])
EOF
    rm -rf "$state"
}
trap cleanup EXIT

echo "== 1. reading $overlay"
OVERLAY="$overlay" "$py" - <<'EOF'
import os, tomllib
from practicehub import pack as packmod

ov = packmod.load(os.environ["OVERLAY"])
own = tomllib.loads((ov.dir / "pack.toml").read_text())
if not own.get("base"):
    raise SystemExit(f"{ov.dir}/pack.toml names no base: it is a pack, not an overlay")
base = packmod.load(own["base"])
print(f"practice: {ov.practice.get('name')} (id {ov.practice.get('id')}), on {own['base']} {base.version} "
      f"(pack id {ov.id}, version {ov.version}: both the base's)")
print(f"modules installed with it: {', '.join(m.id for m in ov.modules) or 'none'}")
for key in sorted(k for k in own if k not in ("base", "practice")):
    print(f"replaces the base's whole {key!r}" if key in tomllib.loads((base.dir / "pack.toml").read_text())
          else f"adds {key!r}")
if own.get("practice"):
    print(f"[practice] keys it sets: {', '.join(sorted(own['practice']))}")
for what, attr in (("type", "type_sources"), ("workflow", "workflow_sources"), ("skill", "skills"),
                   ("block", "block_sources"), ("view", "view_sources")):
    mine, theirs = getattr(ov, attr), getattr(base, attr)
    added = sorted(set(mine) - set(theirs))
    replaced = sorted(i for i in set(mine) & set(theirs) if mine[i] != theirs[i])
    if added:
        print(f"{what}s it adds: {', '.join(added)}")
    if replaced:
        print(f"{what}s it replaces by id (the whole file, not merged): {', '.join(replaced)}")
EOF

echo "== 2. setting up a hub from it in the scratch database $PRACTICEHUB_DATABASE_NAME"
"$py" -m practicehub.cli --state "$state" init --pack "$overlay" $demo

echo "== 3. agents work their inboxes once; the track is verified"
"$py" -m practicehub.cli --state "$state" agents run --once
"$py" -m practicehub.cli --state "$state" verify

echo "== the overlay sets up${demo:+, its demo runs} and the track verifies"
