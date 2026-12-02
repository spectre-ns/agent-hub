"""Fit a recorded scene to its timeline (pipeline/pace.py): the voice keeps its time, the picture is fitted to it.

The recording kept where each sentence's steps started (Shot.marks, R), where its `after` steps started (Shot.afters,
A) and what was up to read (Shot.protect). The timeline gives each sentence's start (Plan.starts, T) and its voice's
end (Plan.ends, V). The recording is cut into pieces at those marks, and each piece is fitted to its slot:

- the lead, [0, R0) into [0, T0);
- each sentence's stretch, [Rk, Rk+1) into [Tk, Tk+1), the last one to the scene's end; a sentence with `after`
  steps is two pieces, its steps and voice [Rk, Ak) into [Tk, Vk), then its after steps [Ak, Rk+1) into [Vk, Tk+1):
  they come after its voice, as the directions say.

A piece is made of spans: protected (words up within their reading time: played as recorded, never sped up or cut),
still (the screen didn't change for STILL or more: the screencast sends a frame only on a change) and moving. A piece
quicker than its slot plays as recorded and its last frame holds. One slower than its slot is fitted, in this order:

1. its stills shortened (no viewer can see that), down to KEEP each;
2. its moving spans sped up, to SOFT;
3. it runs over its slot by what the next piece can take in by shortening its own stills (at most LAG): the screen is
   then a moment behind the voice, which reads better than a hurried one;
4. its moving spans sped up, to MOST;
5. its largest free run (stills and moving spans between protected ones) cut in its middle, with a DISSOLVE.

A piece that cannot fit even so (its protected spans alone outlast its slot) runs over, and the next piece has that
much less; at the scene's end the overrun lengthens the scene (reported: a silence longer than the fixed gaps).
A scene can be protected whole (the close: its animation is never sped up or cut).
"""
from __future__ import annotations

import bisect
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import narration as N

STILL = 0.2  # seconds: the picture unchanged this long is still
KEEP = 0.12  # seconds: the least a still keeps when its piece is fitted
SOFT = 1.5  # speed: a moving span is sped up to this before its piece runs over its slot
LAG = 0.6  # seconds: the most a piece runs over its slot, and only when the next piece can take it in by its stills
MOST = 4.0  # speed: the fastest a moving span is played; past it, a cut
DISSOLVE = 0.3  # seconds: a cut's dissolve
EDGE = 0.1  # seconds of a cut run's own output kept at each side of its cut
NOTICE = 1.1  # a piece sped up past this counts as sped up in the report (below it, a frame or two)
FPS = 30
EPS = 1e-6


@dataclass
class Span:
    r0: float
    r1: float
    kind: str  # "p" protected, "s" still, "m" moving

    @property
    def len(self) -> float:
        return self.r1 - self.r0


@dataclass
class Seg:
    """A piece of the output: "play" the recording from r0 to r1 over `out` seconds; "hold" the frame showing just
    before r0 for `out`; "dissolve" from the frame showing at r0 into the one at r1, over `out`."""
    kind: str
    r0: float
    r1: float
    out: float


@dataclass
class Piece:
    name: str  # "lead", "3" (sentence 3, or its steps and voice when it has after steps), "3 after"
    r0: float  # the recording's stretch
    r1: float
    t0: float  # its slot on the timeline
    t1: float
    spans: list[Span] = field(default_factory=list)


@dataclass
class Fitted:
    frames: list[tuple[str, float]]  # (path, seconds into the scene as it plays)
    seconds: float  # the scene's length: its plan's, and any overrun at its end
    stats: dict
    pieces: list[dict]


def merged(intervals) -> list[list[float]]:
    out: list[list[float]] = []
    for a, b in sorted(intervals):
        if b - a <= EPS:
            continue
        if out and a <= out[-1][1] + EPS:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def free_spans(x: float, y: float, times: list[float]) -> list[Span]:
    """[x, y) split where the picture changed: still where it held STILL or more, else moving."""
    i, j = bisect.bisect_right(times, x), bisect.bisect_left(times, y)
    edges = [x] + times[i:j] + [y]
    out: list[Span] = []
    for u, w in zip(edges, edges[1:]):
        if w - u <= EPS:
            continue
        kind = "s" if w - u >= STILL else "m"
        if out and out[-1].kind == kind:
            out[-1].r1 = w
        else:
            out.append(Span(u, w, kind))
    return out


def spans_of(r0: float, r1: float, protect: list, times: list[float], protect_all: bool = False) -> list[Span]:
    if r1 - r0 <= EPS:
        return []
    if protect_all:
        return [Span(r0, r1, "p")]
    out, x = [], r0
    for a, b in protect:
        if b <= r0 or a >= r1:
            continue
        a, b = max(a, r0), min(b, r1)
        if a > x + EPS:
            out += free_spans(x, a, times)
        out.append(Span(max(a, x), b, "p"))
        x = b
    if r1 > x + EPS:
        out += free_spans(x, r1, times)
    return out


def least(s: Span, most: float) -> float:
    """A free span's least output: a still KEEP (or less, if it is shorter), a moving span at `most`."""
    return min(s.len, KEEP) if s.kind == "s" else s.len / most


def runs_of(spans: list[Span]) -> list[list[Span]]:
    runs, cur = [], []
    for s in spans:
        if s.kind == "p":
            if cur:
                runs.append(cur)
            cur = []
        else:
            cur.append(s)
    if cur:
        runs.append(cur)
    return runs


def at_least(run: list[Span], g: float, most: float) -> float:
    """The recording's time at `g` seconds into a run played at its least."""
    for s in run:
        q = least(s, most)
        if g <= q + EPS:
            return s.r0 + (s.len * min(1.0, g / q) if q > EPS else 0.0)
        g -= q
    return run[-1].r1


def slack(spans: list[Span], slot: float) -> float:
    """What a piece can take in from the one before by shortening its stills alone."""
    nat = sum(s.len for s in spans)
    stills = sum(s.len - min(s.len, KEEP) for s in spans if s.kind == "s")
    return max(0.0, slot - (nat - stills))


def fit(spans: list[Span], end_r: float, budget: float, absorb: float, most: float = MOST,
        dz: float = DISSOLVE) -> tuple[list[Seg], float, dict]:
    """One piece into `budget` seconds: (its output, its length, what was done). absorb: what the next piece can take
    in (slack())."""
    p = sum(s.len for s in spans if s.kind == "p")
    s_tot = sum(s.len for s in spans if s.kind == "s")
    s_min = sum(min(s.len, KEEP) for s in spans if s.kind == "s")
    m = sum(s.len for s in spans if s.kind == "m")
    nat = p + s_tot + m
    info: dict = {"recorded": round(nat, 3), "slot": round(budget, 3)}

    def keep(s: Span) -> float:
        return min(s.len, KEEP)

    def at(v: float, still=keep) -> list[Seg]:  # protected as recorded, stills at still(s), moving at speed v
        return [Seg("play", s.r0, s.r1, s.len if s.kind == "p" else still(s) if s.kind == "s" else s.len / v)
                for s in spans]

    if nat <= budget + EPS:  # 1. as recorded, its last frame held
        segs = [Seg("play", s.r0, s.r1, s.len) for s in spans]
        if budget - nat > EPS:
            segs.append(Seg("hold", end_r, end_r, budget - nat))
            info["held"] = round(budget - nat, 3)
        return segs, max(nat, budget), info
    if p + s_min + m <= budget + EPS:  # 1. the stills shortened, alike
        lam = (budget - p - m - s_min) / (s_tot - s_min) if s_tot - s_min > EPS else 0.0
        info["stills"] = round(nat - budget, 3)
        return at(1.0, lambda s: keep(s) + (s.len - keep(s)) * lam), budget, info
    info["stills"] = round(s_tot - s_min, 3)
    if m > EPS and p + s_min + m / SOFT <= budget + EPS:  # 2. sped up a little
        v = m / max(budget - p - s_min, m / SOFT)
        info["speed"] = round(v, 2)
        return at(v), budget, info
    room = budget + min(absorb, LAG)
    soft = min(SOFT, max(1.0, m / max(room - p - s_min, EPS))) if m > EPS else 1.0
    if p + s_min + m / SOFT <= room + EPS:  # 3. over its slot by what the next piece takes in
        v = max(1.0, m / (room - p - s_min)) if m > EPS and room - p - s_min > EPS else 1.0
        v = min(v, soft)
        out = p + s_min + (m / v if m > EPS else 0.0)
        if v > 1.0 + EPS:
            info["speed"] = round(v, 2)
        info["over"] = round(out - budget, 3)
        return at(v), out, info
    if m > EPS and p + s_min + m / most <= room + EPS:  # 4. sped up, to MOST
        v = m / max(room - p - s_min, m / most)
        info["speed"] = round(v, 2)
        if room - budget > EPS:
            info["over"] = round(room - budget, 3)
        return at(v), room, info

    # 5. cut: the largest free runs, in their middles
    runs = runs_of(spans)
    G = [sum(least(s, most) for s in r) for r in runs]
    base = p + sum(G)
    order = sorted(range(len(runs)), key=lambda i: -G[i])
    take: dict[int, float] = {}
    for c in range(1, len(runs) + 1):
        top = order[:c]
        need = base + c * dz - room
        can = [max(0.0, G[i] - 2 * EDGE) for i in top]
        if need <= sum(can) + EPS and all(x > EPS for x in can):
            total = sum(can)
            take = {i: need * x / total for i, x in zip(top, can)}
            break
    if not take:  # it cannot fit: every run worth cutting cut to its edges, and the rest runs over
        take = {i: G[i] - 2 * EDGE for i in range(len(runs)) if G[i] - 2 * EDGE > dz}
    segs, out, removed, k = [], 0.0, 0.0, 0
    run_of = {id(s): i for i, r in enumerate(runs) for s in r}
    done: set[int] = set()
    for s in spans:
        if s.kind == "p":
            segs.append(Seg("play", s.r0, s.r1, s.len))
            out += s.len
            continue
        i = run_of[id(s)]
        if i in done:
            continue
        done.add(i)
        run = runs[i]
        x = take.get(i, 0.0)
        if x <= EPS:
            for q in run:
                segs.append(Seg("play", q.r0, q.r1, least(q, most)))
                out += least(q, most)
            continue
        g0 = (G[i] - x) / 2
        c0, c1 = at_least(run, g0, most), at_least(run, g0 + x, most)
        for q in run:  # before the cut, the dissolve, after it
            if q.r0 < c0 - EPS:
                b = min(q.r1, c0)
                o = least(q, most) * (b - q.r0) / q.len
                segs.append(Seg("play", q.r0, b, o))
                out += o
        segs.append(Seg("dissolve", c0, c1, dz))
        out += dz
        for q in run:
            if q.r1 > c1 + EPS:
                a = max(q.r0, c1)
                o = least(q, most) * (q.r1 - a) / q.len
                segs.append(Seg("play", a, q.r1, o))
                out += o
        removed += c1 - c0
        k += 1
    if m > EPS:
        info["speed"] = most
    info["cuts"], info["cut"] = k, round(removed, 3)
    if out - budget > EPS:
        info["over"] = round(out - budget, 3)
    if out < budget - EPS:  # cut a little more than it had to: held to its slot
        segs.append(Seg("hold", end_r, end_r, budget - out))
        out = budget
    return segs, out, info


def blend(a: str, b: str, k: int, stem: str) -> list[str]:
    """k frames from a into b (neither itself): one ffmpeg call."""
    expr = f"A*(1-(N+1)/{k + 1})+B*((N+1)/{k + 1})"
    p = subprocess.run([N.ffmpeg(), "-hide_banner", "-nostats", "-loglevel", "error", "-y",
                        "-loop", "1", "-framerate", str(FPS), "-i", a, "-loop", "1", "-framerate", str(FPS), "-i", b,
                        "-filter_complex", "[0:v]scale=1920:1080,format=yuv444p[x];[1:v]scale=1920:1080,"
                        f"format=yuv444p[y];[x][y]blend=all_expr='{expr}',format=yuvj420p",
                        "-frames:v", str(k), "-q:v", "2", f"{stem}_%03d.jpg"],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.returncode:
        raise RuntimeError(f"the dissolve's frames: {p.stderr[-1500:]}")
    return [f"{stem}_{i:03d}.jpg" for i in range(1, k + 1)]


def render(segs: list[Seg], frames: list[tuple[str, float]], stem: str) -> list[tuple[str, float]]:
    """The output's frames, (path, seconds into the scene as it plays)."""
    times = [t for _, t in frames]
    out: list[tuple[str, float]] = []
    o, cuts = 0.0, 0

    def showing(r: float, strictly: bool = False) -> str:  # the frame on screen at r (just before r, strictly)
        i = (bisect.bisect_left(times, r) if strictly else bisect.bisect_right(times, r)) - 1
        return frames[max(0, i)][0]
    for g in segs:
        if g.out <= EPS:
            continue
        if g.kind == "play":
            i = max(0, bisect.bisect_right(times, g.r0) - 1)
            out.append((frames[i][0], o))
            rate = g.out / (g.r1 - g.r0) if g.r1 - g.r0 > EPS else 0.0
            j = i + 1
            while j < len(frames) and times[j] < g.r1:
                if times[j] > g.r0:
                    out.append((frames[j][0], o + (times[j] - g.r0) * rate))
                j += 1
        elif g.kind == "hold":
            out.append((showing(g.r0, strictly=True), o))
        else:
            a, b = showing(g.r0, strictly=True), showing(g.r1)
            k = max(2, round(g.out * FPS))
            if a == b:
                out.append((a, o))
            else:
                cuts += 1
                for q, path in enumerate(blend(a, b, k, f"{stem}-cut{cuts:02d}")):
                    out.append((path, o + q * g.out / k))
        o += g.out
    return out


def conform(shot, plan, protect_all: bool = False, most: float = MOST, dz: float = DISSOLVE) -> Fitted:
    """A recorded scene (recorder.Shot, recorded by Recorder.timed) fitted to its plan (pace.Plan). A scene stopped
    part way (a rehearsal's failed scene) is fitted as far as it went."""
    frames = sorted(((p, max(0.0, t)) for p, t in shot.frames), key=lambda f: f[1])
    if not frames:
        return Fitted([], 0.0, {}, [])
    times = [t for _, t in frames]
    protect = merged(shot.protect)
    R, T = list(shot.marks), list(plan.starts)
    n = min(len(R), len(T))
    pieces: list[Piece] = []
    if n == 0:
        pieces.append(Piece("all", 0.0, shot.seconds, 0.0, plan.seconds if len(T) == 0 else T[0]))
    else:
        pieces.append(Piece("lead", 0.0, R[0], 0.0, T[0]))
        for k in range(n):
            r_end = R[k + 1] if k + 1 < n else shot.seconds
            t_end = T[k + 1] if k + 1 < len(T) else plan.seconds
            a = shot.afters[k] if k < len(shot.afters) else None
            if a is not None and R[k] + EPS < a < r_end - EPS:
                pieces += [Piece(str(k + 1), R[k], a, T[k], plan.ends[k]),
                           Piece(f"{k + 1} after", a, r_end, plan.ends[k], t_end)]
            else:
                pieces.append(Piece(str(k + 1), R[k], r_end, T[k], t_end))
    for pc in pieces:
        pc.spans = spans_of(pc.r0, pc.r1, protect, times, protect_all)
    segs: list[Seg] = []
    rows: list[dict] = []
    o = 0.0
    for i, pc in enumerate(pieces):
        nxt = pieces[i + 1] if i + 1 < len(pieces) else None
        absorb = slack(nxt.spans, nxt.t1 - nxt.t0) if nxt and not protect_all else 0.0
        got, out, info = fit(pc.spans, pc.r1, pc.t1 - o, absorb, most, dz)
        segs += got
        rows.append({"piece": pc.name, "at": round(o, 3), "from": round(pc.r0, 3), "to": round(pc.r1, 3),
                     "read": round(sum(s.len for s in pc.spans if s.kind == "p"), 3), **info})
        o += out
    stem = str(Path(frames[0][0]).parent / "conform")
    sped = [r for r in rows if r.get("speed", 1.0) > NOTICE and not r.get("cuts")]
    cut = [r for r in rows if r.get("cuts")]
    over = [r for r in rows if r.get("over", 0) > 0.05]
    stats = {
        "recorded": round(shot.seconds, 2), "seconds": round(o, 2), "plan": round(plan.seconds, 2),
        "sped_up": len(sped), "fastest": max((r["speed"] for r in sped), default=1.0),
        "sped_up_seconds": round(sum(r["recorded"] - r["slot"] for r in sped if r["slot"] > 0), 2),
        "cuts": sum(r["cuts"] for r in cut), "cut_seconds": round(sum(r["cut"] for r in cut), 2),
        "stills_trimmed": round(sum(r.get("stills", 0) for r in rows), 2),
        "held": round(sum(r.get("held", 0) for r in rows), 2),
        "behind": [{"piece": r["piece"], "seconds": r["over"]} for r in over],
        "end_over": round(max(0.0, o - plan.seconds), 2)}
    return Fitted(render(segs, frames, stem), o, stats, rows)
