"""Who may use the GPU, so narration runs on it alone: ~/.cache/practicehub-video/gpu.lock.

- A run that loads Chatterbox or Whisper (sweep.py; cards.py or ab.py when they have a sentence to speak) holds the
  lock exclusively until it ends.
- A final build holds it shared. It loads neither model (every sentence is spoken before it starts), but its agents
  use Ollama on the same GPU: builds may share it with each other, never with narration.
- At most NOVA_BUILD_SLOTS final builds run at once (4 when it is not set): build-slot-1.lock to build-slot-N.lock
  beside it. A build waits while that many are running, counting any started with a higher setting, so lowering it
  takes effect as soon as the builds already running have dropped below it.
- Rehearsals take no lock: they use neither the GPU nor the real model.

Narration goes first: while a run waits for the lock exclusively, a final build that has not started yet waits too
(gpu-waiting/<pid>), so a stream of builds can't keep a sweep off the GPU.

A run that has to wait says what it waits for: each holder leaves a line in gpu-holders/<pid> while it runs. The locks
are flock(2) locks, so a run that dies lets go of its own.
"""
from __future__ import annotations

import atexit
import fcntl
import os
import time
from pathlib import Path

CACHE = Path.home() / ".cache" / "practicehub-video"
LOCK = CACHE / "gpu.lock"
HOLDERS = CACHE / "gpu-holders"
WAITING = CACHE / "gpu-waiting"  # runs waiting for the lock exclusively: new shared holders let them go first
SLOTS = 4  # final builds at once, when NOVA_BUILD_SLOTS is not set (slots())
_held: dict[str, tuple[int, str]] = {}  # what this process holds: {"gpu" or "slot-N": (fd, mode)}
_said: list[str] = []


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def holders(where: Path | None = None) -> list[str]:
    """What the other running holders (or, given WAITING, waiters) said they are."""
    out, where = [], where or HOLDERS
    for f in sorted(where.glob("*")) if where.exists() else []:
        if f.name.isdigit() and int(f.name) != os.getpid() and _alive(int(f.name)):
            try:
                out.append(f"pid {f.name}: {f.read_text().strip()}")
            except OSError:
                pass
    return out


def _say(what: str):
    me = HOLDERS / str(os.getpid())
    if not _said:
        HOLDERS.mkdir(parents=True, exist_ok=True)
        atexit.register(me.unlink, missing_ok=True)
    if what not in _said:
        _said.append(what)
    me.write_text("; ".join(_said) + "\n")


def _flock(name: str, path: Path, mode: str, what: str, log, poll: float, wait: bool = True) -> bool:
    flag = fcntl.LOCK_EX if mode == "exclusive" else fcntl.LOCK_SH
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)  # not inherited: a child left running holds nothing
    told, t = False, time.time()
    queued = WAITING / str(os.getpid()) if name == "gpu" and mode == "exclusive" else None
    try:
        while True:
            try:
                fcntl.flock(fd, flag | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if not wait:
                    os.close(fd)
                    return False
                if not told:
                    log(f"[gpu] waiting for {path.name} ({mode}), held by: {'; '.join(holders()) or 'another run'}")
                    told = True
                    if queued:  # builds not yet started wait behind this
                        WAITING.mkdir(parents=True, exist_ok=True)
                        queued.write_text(what + "\n")
                time.sleep(poll)
    finally:
        if queued:
            queued.unlink(missing_ok=True)
    if told:
        log(f"[gpu] {path.name} taken after {time.time() - t:.0f}s")
    _held[name] = (fd, mode)
    _say(what)
    return True


def take(mode: str, what: str, log=print, poll: float = 5.0):
    """Hold the GPU lock, "exclusive" (Chatterbox, Whisper) or "shared" (a final build), until this process ends.
    Waits, saying for whom, while another run holds it the other way. Taken already: nothing more to do."""
    if mode not in ("exclusive", "shared"):
        raise ValueError(mode)
    if "gpu" in _held:
        if _held["gpu"][1] == "shared" and mode == "exclusive":
            raise RuntimeError(f"{what}: a final build loads no model on the GPU (run sweep.py first)")
        return
    if mode == "shared":  # narration first: wait while a run waits to speak or hear
        told, t = False, time.time()
        while ahead := holders(WAITING):
            if not told:
                log(f"[gpu] narration goes first; waiting behind: {'; '.join(ahead)}")
                told = True
            time.sleep(poll)
        if told:
            log(f"[gpu] went on after {time.time() - t:.0f}s")
    _flock("gpu", LOCK, mode, f"{what}, the GPU {mode}", log, poll)


def slots() -> int:
    """How many final builds may run at once: NOVA_BUILD_SLOTS, or SLOTS when it is not set. Read when a build asks
    for its slot, so a sweep never trips over it."""
    raw = os.environ.get("NOVA_BUILD_SLOTS", "").strip()
    if not raw:
        return SLOTS
    if not raw.isdigit() or int(raw) < 1:
        raise SystemExit(f"NOVA_BUILD_SLOTS={raw!r}: the number of final builds that may run at once, 1 or more")
    return int(raw)


def slots_held() -> list[int]:
    """The build slots held now, by any run (this one's own included), whatever setting each was started with."""
    out = []
    for f in CACHE.glob("build-slot-*.lock"):
        n = f.stem.rsplit("-", 1)[1]
        if not n.isdigit():
            continue
        try:
            fd = os.open(f, os.O_RDWR)
        except OSError:
            continue
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)  # free: let go at once
            fcntl.flock(fd, fcntl.LOCK_UN)
        except BlockingIOError:
            out.append(int(n))
        finally:
            os.close(fd)
    return sorted(out)


def build_slot(what: str, log=print, poll: float = 5.0) -> int:
    """One of the slots() final-build slots (the first free one), held until this process ends; waits while slots()
    builds are running, counting builds started with a higher NOVA_BUILD_SLOTS."""
    for name in _held:
        if name.startswith("slot-"):
            return int(name.split("-")[1])
    cap, told = slots(), False
    while True:
        if len(slots_held()) < cap:
            for n in range(1, cap + 1):
                if _flock(f"slot-{n}", CACHE / f"build-slot-{n}.lock", "exclusive", f"{what}, build slot {n}", log,
                          poll, wait=False):
                    if told:
                        log(f"[gpu] build slot {n} taken")
                    return n
        if not told:
            log(f"[gpu] waiting for a build slot: {cap} final builds at once (NOVA_BUILD_SLOTS), held: "
                f"{'; '.join(holders()) or 'by other runs'}")
            told = True
        time.sleep(poll)
