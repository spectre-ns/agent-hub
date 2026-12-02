"""Save a scratch hub as it stands, and put it back later: to film a scene again from the state before it.

    .venv/bin/python marketing/videos/tools/snapshot.py save    --db scratch_v3_overview --state STATE before-triage
    .venv/bin/python marketing/videos/tools/snapshot.py restore --db scratch_v3_overview --state STATE before-triage
    .venv/bin/python marketing/videos/tools/snapshot.py list    --db scratch_v3_overview
    .venv/bin/python marketing/videos/tools/snapshot.py drop    --db scratch_v3_overview --state STATE before-triage

STATE is the hub's state folder (its --state). A snapshot is the database copied whole, with its indexes, to
<db>_snap_<name>, and the state folder copied beside it to <state>.snap-<name>: the two go together, since the track's
anchors in the state folder must match the database, or the track no longer verifies. Stop the hub first: one that
runs keeps writing, and holds its anchors in memory (save and restore refuse while a hub runs on that state folder).

Only scratch_v3_*, scratch_rehearse_* and scratch_pipe_* databases are saved, restored or dropped. Run it with the
project's .venv (it has pymongo); the database is PRACTICEHUB_DATABASE's, or the local replica set.
"""
import argparse
import os
import re
import shutil
import sys
from pathlib import Path

from pymongo import MongoClient

ALLOWED = re.compile(r"(scratch_v3_|scratch_rehearse_|scratch_pipe_)[a-z0-9_]+")
URL = os.environ.get("PRACTICEHUB_DATABASE", "mongodb://127.0.0.1:27118/?replicaSet=rs0&directConnection=true")


def copy_db(c: MongoClient, src: str, dst: str) -> int:
    """dst becomes a copy of src: each collection with its options, indexes and documents (views as views)."""
    c.drop_database(dst)
    n = 0
    infos = list(c[src].list_collections())
    for info in sorted(infos, key=lambda i: i.get("type") == "view"):  # views after what they read
        name, opts = info["name"], dict(info.get("options") or {})
        if name.startswith("system."):
            continue
        if info.get("type") == "view":
            c[dst].command({"create": name, "viewOn": opts["viewOn"], "pipeline": opts.get("pipeline", [])})
            continue
        c[dst].command({"create": name, **opts})
        for ix, spec in c[src][name].index_information().items():
            if ix == "_id_":
                continue
            keys = spec.pop("key")
            for k in ("v", "ns"):
                spec.pop(k, None)
            c[dst][name].create_index(keys, name=ix, **spec)
        if c[src][name].estimated_document_count():
            c[src][name].aggregate([{"$match": {}}, {"$out": {"db": dst, "coll": name}}])
        n += 1
    return n


def running_on(state: Path) -> list[int]:
    """The processes started with this state folder (--state), from /proc: a hub that is serving it."""
    want, found = str(state.resolve()), []
    for p in Path("/proc").iterdir():
        if not p.name.isdigit() or int(p.name) == os.getpid():
            continue
        try:
            args = (p / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        for k, arg in enumerate(args[:-1]):
            if arg == b"--state" and str(Path(args[k + 1].decode(errors="replace")).resolve()) == want:
                found.append(int(p.name))
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("action", choices=["save", "restore", "list", "drop"])
    ap.add_argument("name", nargs="?", help="the snapshot's name (letters, digits, - and _)")
    ap.add_argument("--db", required=True)
    ap.add_argument("--state", help="the hub's state folder (save, restore and drop)")
    a = ap.parse_args()
    if not ALLOWED.fullmatch(a.db):
        raise SystemExit(f"refusing {a.db!r}: only scratch_v3_*, scratch_rehearse_* and scratch_pipe_* databases")
    c = MongoClient(URL)
    prefix = f"{a.db}_snap_"
    if a.action == "list":
        for name in sorted(n for n in c.list_database_names() if n.startswith(prefix)):
            print(name[len(prefix):])
        return
    if not a.name or not re.fullmatch(r"[A-Za-z0-9_-]{1,30}", a.name):
        raise SystemExit("give the snapshot a name: letters, digits, - and _, up to 30")
    if not a.state:
        raise SystemExit("give the hub's state folder with --state")
    snap_db = prefix + a.name.lower().replace("-", "_")
    state = Path(a.state).expanduser().resolve()
    snap_state = state.with_name(f"{state.name}.snap-{a.name}")
    if len(snap_db) > 63:
        raise SystemExit(f"{snap_db!r} is longer than a database name may be: a shorter name")
    if a.action in ("save", "restore"):
        pids = running_on(state)
        if pids:
            raise SystemExit(f"a hub is running on {state} (pid {', '.join(map(str, pids))}): stop it first")
    if a.action == "save":
        if not state.is_dir():
            raise SystemExit(f"no state folder at {state}")
        n = copy_db(c, a.db, snap_db)
        if snap_state.exists():
            shutil.rmtree(snap_state)
        shutil.copytree(state, snap_state)
        print(f"saved {a.db} ({n} collections) as {a.name!r}: {snap_db}, {snap_state}")
    elif a.action == "restore":
        if snap_db not in c.list_database_names() or not snap_state.is_dir():
            raise SystemExit(f"no snapshot {a.name!r} of {a.db} (see: list)")
        n = copy_db(c, snap_db, a.db)
        state.mkdir(parents=True, exist_ok=True)
        for f in state.iterdir():
            shutil.rmtree(f) if f.is_dir() and not f.is_symlink() else f.unlink()
        shutil.copytree(snap_state, state, dirs_exist_ok=True)
        print(f"restored {a.db} ({n} collections) and {state} from {a.name!r}; start the hub again")
    else:
        c.drop_database(snap_db)
        if snap_state.is_dir() and snap_state.name.endswith(f".snap-{a.name}"):
            shutil.rmtree(snap_state)
        print(f"dropped the snapshot {a.name!r} of {a.db}")


if __name__ == "__main__":
    sys.exit(main())
