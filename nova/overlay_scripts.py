"""An overlay's ``scripts/``: Python automation scripts and a demo script, reviewed by digest like a module's code.

``scripts/<name>.py`` files (a Python name, not starting with ``_``) belong to a custom overlay. They are code, so they
are held to the same review as ``pack.py``: their bytes are folded into the overlay's code hash (``module_sha256``, in
force on the track at install and upgrade) and, like every file, into its digest. A script that differs from the one
reviewed and put into force is not run (the overlay's ``pack_problem``), until a policy owner reviews and another
upgrades to it (``Hub.review_pack`` / ``Hub.upgrade_pack``). They run in the core's process with the same freedom as
module code, no more: nothing is run before its bytes were hashed, and only the bytes that were hashed run.

Each script runs in name order as a module of its own that sees ``pack`` (the base's pack.py module, or None) and
``scripts`` (every script by name). What plugs in is the same tables a module's pack.py declares, under ids that start
with the overlay's name (``<overlay>.<verb>``, or ``<overlay>-<name>`` as a module's providers and guards are named; TICKS, PANELS and
PAGES are ``<overlay>.<verb>``):

    ACTIONS, PROVIDERS, STANDINS, GUARDS, CHECKS, WRITES, TICKS, PANELS, PAGES, UPGRADES

``UPGRADES = {"<overlay>-<id>": fn(hub, actor)}`` (by convention in ``scripts/upgrades.py``) is the overlay's own home
for what a newer version does to records an older one left, as a module's pack.py has: each runs once, when the overlay
is upgraded (``nova overlay upgrade``, then the restart) or the hub opens with it in force (``Hub.run_pack_upgrades``; done ids are kept,
so none runs twice, and an overlay installed afresh has none to run). The functions are code under the same review as
the rest of the scripts. ``OUTSIDE`` and ``UNREAD`` are not for a script (they change what an agent may read
unread): they stay with the pack and its modules. ``scripts/demo.py`` may define ``demo(hub)``, run by
``Hub.install(..., demo=True)`` after the base's and the modules' demos, and ``DEMO_REPLACES`` (module ids whose own
demos it replaces). A script that defines none of these simply has helpers.
"""

from __future__ import annotations

import hashlib
import importlib.util
import types
from pathlib import Path

TABLES = ("ACTIONS", "PROVIDERS", "STANDINS", "GUARDS", "CHECKS", "WRITES", "TICKS", "PANELS", "PAGES", "UPGRADES")
NOT_FOR_SCRIPTS = ("OUTSIDE", "UNREAD")


def files(overlay_dir: Path) -> dict[str, bytes] | None:
    """The scripts of an overlay as bytes by path (``scripts/<name>.py``), None without a ``scripts/`` folder."""
    d = Path(overlay_dir) / "scripts"
    if not d.is_dir():
        return None
    out = {}
    for p in sorted(d.iterdir()):
        if p.name == "__pycache__" or p.suffix == ".pyc":
            continue
        if p.is_dir():
            raise ValueError(f"{overlay_dir.name}: scripts/{p.name} is a folder: scripts/ holds <name>.py files only")
        if p.suffix != ".py":
            continue  # a note beside the scripts: in the digest, never run
        if not p.stem.isidentifier() or p.stem.startswith("_"):
            raise ValueError(f"{overlay_dir.name}: scripts/{p.name}: a script's name is a Python name, not starting "
                             f"with _")
        out[f"scripts/{p.name}"] = p.read_bytes()
    return out or None


def sha256(base_sha: str, scripts: dict[str, bytes] | None) -> str:
    """The overlay's code hash: the base's own (pack.py and lib/) when there are no scripts, so an overlay without
    them keeps the hash it was installed with; else one hash over that and every script's path and bytes."""
    if not scripts:
        return base_sha
    h = hashlib.sha256()
    h.update(b"base\0" + base_sha.encode() + b"\0")
    for path in sorted(scripts):
        h.update(path.encode() + b"\0" + scripts[path] + b"\0")
    return h.hexdigest()


def run(overlay_dir: Path, overlay_id: str, scripts: dict[str, bytes], base_module=None) -> types.SimpleNamespace:
    """Run the scripts (the bytes that were hashed), each as a module of its own, in name order. Returns a namespace
    of them by name (``ns.demo`` is scripts/demo.py)."""
    ns = types.SimpleNamespace()
    prefix = f"nova_overlay_{overlay_id.replace('-', '_')}"
    for path in sorted(scripts):
        stem = path[len("scripts/"):-len(".py")]
        part = importlib.util.module_from_spec(importlib.util.spec_from_file_location(f"{prefix}_{stem}",
                                                                                     Path(overlay_dir) / path))
        part.__dict__.update(pack=base_module, scripts=ns)
        setattr(ns, stem, part)
        exec(compile(scripts[path], str(Path(overlay_dir) / path), "exec"), part.__dict__)
    return ns


def tables(ns: types.SimpleNamespace, overlay_id: str, where: str) -> dict[str, dict]:
    """What the scripts declare, checked in words: ``{"actions": {...}, "ticks": {...}, ...}`` keyed as the Pack's
    own tables. Every id starts with ``<overlay id>.``; one id is declared by one script only."""
    from .pack import _pages, _panels, _ticks
    out: dict[str, dict] = {t.lower(): {} for t in TABLES}
    # as modules name theirs: actions, checks and writes "<id>.<verb>"; providers, guards and stand-ins "<id>-<name>"
    # (a skill's or a block's id: "block:<id>-<name>" too)
    prefixes = (overlay_id + ".", overlay_id + "-", "block:" + overlay_id + "-")
    for stem, part in vars(ns).items():
        bad = [t for t in NOT_FOR_SCRIPTS if getattr(part, t, None)]
        if bad:
            raise ValueError(f"{where}: scripts/{stem}.py declares {', '.join(bad)}: a script may not (it is for a "
                             f"pack's or a module's code)")
        for t in TABLES:
            table = getattr(part, t, None)
            if table is None:
                continue
            if not isinstance(table, dict):
                raise ValueError(f"{where}: scripts/{stem}.py: {t} is a table of \"{overlay_id}.<verb>\" = ...")
            if t in ("TICKS", "PANELS", "PAGES"):
                table = {"TICKS": _ticks, "PANELS": _panels, "PAGES": _pages}[t](table, overlay_id, f"{where}: "
                                                                                 f"scripts/{stem}.py")
            else:
                for k, v in table.items():
                    if not isinstance(k, str) or not k.startswith(prefixes):
                        raise ValueError(f"{where}: scripts/{stem}.py: {t} {k!r} must start with the overlay's name "
                                         f"and a dot or a dash ({overlay_id}. or {overlay_id}-)")
                    if not callable(v) and t != "STANDINS":
                        raise ValueError(f"{where}: scripts/{stem}.py: {t} {k} is a function")
            dup = sorted(set(table) & set(out[t.lower()]))
            if dup:
                raise ValueError(f"{where}: {t} {', '.join(dup)} is declared by more than one script")
            out[t.lower()].update(table)
    return out


def merge(pack, ns: types.SimpleNamespace, overlay_id: str, where: str) -> None:
    """Add the scripts' tables to the practice's. A script may not replace what the pack (or its code) defines."""
    new = tables(ns, overlay_id, where)
    for what, table in new.items():
        have = getattr(pack, what)
        clash = sorted(k for k in table if k in have)
        if clash:
            raise ValueError(f"{where}: {what} {', '.join(clash)} already exist in the pack this overlay builds on")
    for what, table in new.items():
        getattr(pack, what).update(table)


def demo_of(pack):
    """The demo(hub) function of scripts/demo.py, or None."""
    ns = getattr(pack, "scripts", None)
    fn = getattr(getattr(ns, "demo", None), "demo", None)
    return fn if callable(fn) else None


def demo_replaces(pack) -> set[str]:
    """Modules whose own demos scripts/demo.py replaces (its ``DEMO_REPLACES``)."""
    ns = getattr(pack, "scripts", None)
    return set(getattr(getattr(ns, "demo", None), "DEMO_REPLACES", ()) or ())


def run_demo(pack, hub) -> bool:
    """Run the overlay's demo script on the hub; whether there was one."""
    fn = demo_of(pack)
    if fn is None:
        return False
    fn(hub)
    return True


def status(overlay_dir: Path, in_force_sha: str | None = None, base_sha: str = "") -> dict:
    """For ``nova overlay status``: the scripts on disk (``files``: path -> sha256 of its bytes), the one hash over
    them with the base's code (``sha256``), the hash in force if given, and whether the scripts wait for review."""
    scripts = files(overlay_dir) or {}
    now = sha256(base_sha, scripts)
    return {"files": {p: hashlib.sha256(b).hexdigest() for p, b in scripts.items()}, "sha256": now,
            "demo": "scripts/demo.py" in scripts,
            "in_force": in_force_sha, "changed": in_force_sha is not None and in_force_sha != now}
