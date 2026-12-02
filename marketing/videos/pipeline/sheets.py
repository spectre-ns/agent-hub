"""Contact sheets: a scene's frames on one page, each labelled scene.sentence with its caption.

Each sentence has two tiles, side by side: the screen as the voice begins it, and as it ends. "Begins" is a beat in
(SETTLE, at most half the sentence): a step timed `at` the sentence fires as it starts and takes a moment to show, so
the exact start would show the sentence before's screen; its label keeps the sentence's start, as the timeline has
it. "Ends" is just before the next sentence starts (LAST before it), so a box that comes up late in the sentence and
its `after` steps are in it; the last sentence's is the scene's end (after its `end` steps). Used by rehearsals
(build.py --rehearse, from the recorded frames) and by the review kit (review_kit.py, from a final render). The page
is laid out in HTML and photographed in Chromium, so no imaging library is needed.
"""
from __future__ import annotations

import html
from dataclasses import dataclass
from pathlib import Path

PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;background:#0f172a;color:#e2e8f0;font-family:"Ubuntu Sans","Ubuntu","DejaVu Sans",sans-serif}
header{padding:18px 24px 6px;font-size:26px;font-weight:700}
header small{display:block;font-size:17px;font-weight:400;color:#94a3b8;margin-top:4px}
.grid{display:grid;grid-template-columns:repeat(2,912px);gap:16px 40px;padding:12px 24px 22px;align-items:start}
.pair{display:grid;grid-template-columns:repeat(2,452px);gap:8px;align-items:stretch}
.tile{background:#1e293b;border-radius:8px;overflow:hidden}
.tile.late{background:#172033}
.tile.bad{outline:4px solid #dc2626}
img{display:block;width:452px;height:254px;object-fit:contain;background:#000}
.cap{padding:7px 10px 10px;font-size:16px;line-height:1.3}
.cap b{display:inline-block;min-width:50px;margin-right:6px;padding:1px 7px;border-radius:5px;background:#334155;
  color:#fff;font-size:15px;text-align:center}
.late .cap b{background:none;box-shadow:inset 0 0 0 2px #334155;color:#cbd5e1}
.late .cap i{color:#94a3b8}
.cap .t{color:#94a3b8;font-size:14px;margin-left:4px}
.cap .note{display:block;color:#fca5a5;margin-top:4px}
</style></head><body><header>{title}<small>{sub}</small></header><div class="grid">{tiles}</div></body></html>"""


@dataclass
class Tile:
    image: str  # a frame (jpg or png)
    label: str  # "3.2": scene 3, sentence 2; "3.end"
    caption: str  # the sentence's written words
    at: float  # seconds into the scene (or the video)
    note: str = ""  # something wrong here (a target not found)
    late: bool = False  # the second of a sentence's two: as it ends (the caption says so)


def frame_at(frames: list[tuple[str, float]], t: float) -> str:
    """The frame on screen at `t`: the last painted at or before it."""
    best = None
    for path, ft in sorted(frames, key=lambda f: f[1]):
        if ft <= t + 1e-6 or best is None:
            best = path
        else:
            break
    return best


SETTLE = 1.0  # seconds into a sentence its first tile is taken (at most half the sentence): see above
LAST = 0.15  # seconds before the next sentence starts a sentence's second tile is taken: after its `after` steps,
#              which Recorder.scene ends at least GAP (0.25 s) before the next sentence


def beats(marks: list[float], seconds: float) -> list[float]:
    """When each sentence's first tile is taken: a beat after it starts (SETTLE, at most half the sentence)."""
    ends = list(marks[1:]) + [seconds]
    return [m + max(0.0, min(SETTLE, (e - m) / 2)) for m, e in zip(marks, ends)]


def lates(marks: list[float], seconds: float) -> list[float]:
    """When each sentence's second tile is taken: LAST before the next sentence starts, and never before its first.
    One fewer than the sentences: the last sentence's second tile is the scene's end."""
    return [max(b, nxt - LAST) for b, nxt in zip(beats(marks, seconds), marks[1:])]


def tiles_for(n: int, frames: list[tuple[str, float]], marks: list[float], texts: list[str], seconds: float,
              notes: dict | None = None) -> list[Tile]:
    """A scene's tiles, two a sentence: as it starts (a beat in) and as it ends (just before the next one; the last
    sentence's is the scene's end). notes: {sentence or "end": text}, on the sentence's first tile or the end's."""
    notes = notes or {}
    out, late = [], lates(marks, seconds)
    for k, (m, b) in enumerate(zip(marks, beats(marks, seconds)), 1):
        out.append(Tile(frame_at(frames, b), f"{n}.{k}", texts[k - 1] if k - 1 < len(texts) else "", m,
                        notes.get(k, "")))
        if k - 1 < len(late):
            out.append(Tile(frame_at(frames, late[k - 1]), f"{n}.{k}", "as it ends", late[k - 1], late=True))
    out.append(Tile(frame_at(frames, seconds), f"{n}.end", "as the scene ends", seconds, notes.get("end", ""),
                    late=True))
    return [t for t in out if t.image]


def render(browser, tiles: list[Tile], out: Path, title: str, sub: str = "") -> Path:
    """One sheet (PNG), as tall as it needs: two sentences a row, each a pair of tiles (as it starts, as it ends)."""
    pairs: list[list[str]] = []
    for t in tiles:
        note = f'<span class="note">{html.escape(t.note)}</span>' if t.note else ""
        words = f"<i>{html.escape(t.caption)}</i>" if t.late else html.escape(t.caption)
        cell = (f'<div class="tile{" late" if t.late else ""}{" bad" if t.note else ""}">'
                f'<img src="{Path(t.image).resolve().as_uri()}">'
                f'<div class="cap"><b>{html.escape(t.label)}</b>{words}<span class="t">{t.at:.1f}s</span>{note}'
                f'</div></div>')
        if t.late and pairs and len(pairs[-1]) == 1:
            pairs[-1].append(cell)
        else:  # a sentence's first tile, or a second without its first (a frame missing): a pair of its own
            pairs.append([cell])
    cells = [f'<div class="pair">{"".join(p)}</div>' for p in pairs]
    page = (PAGE.replace("{title}", html.escape(title)).replace("{sub}", html.escape(sub))
            .replace("{tiles}", "".join(cells)))
    out.parent.mkdir(parents=True, exist_ok=True)
    src = out.with_suffix(".html")
    src.write_text(page)
    ctx = browser.new_context(viewport={"width": 1920, "height": 400}, device_scale_factor=1)
    try:
        pg = ctx.new_page()
        pg.goto(src.as_uri())
        pg.wait_for_load_state("load")
        pg.screenshot(path=str(out), full_page=True)
    finally:
        ctx.close()
        src.unlink(missing_ok=True)
    return out
