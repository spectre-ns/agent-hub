"""An inset: a file laid over the page for a few sentences, a picture of it (the directions' `inset` action).

    {at = 2, inset = {pdf = "exact=SOP-240 Line clearance.pdf"}}   # the PDF that link opens, fetched as the person
    {at = 2, inset = {pdf = "certificate.pdf", page = 2}}           # a PDF in the video's files folder
    {at = 2, inset = {file = "overlays/ironbound/pack.toml", lit = ["base =", "modules ="]}}  # a file of the repository
    {at = 4, inset = false}                                         # taken down (else it goes with its scene)

`pdf` is a target on the page (css=, row=, exact= or text=: the link it is or holds), a hub path (/records/...) or a
file in the video's files folder. One from the hub is fetched as the person signed in, as a click on its link would
open it, so the hub counts it as their view of the record. Its page (`page`, from 1; default 1) is drawn as the file
draws it (pypdfium2, in the video-venv: README.md, Setup), as tall as the screen allows between the stage strip and
the captions' room, with its words laid over it unseen: a callout boxes them by an inset= target
(`on = "inset=A printed copy is not controlled"`: a line, or the lines of one paragraph, holding the words). `file` is a
path in this repository: its lines in a window, the ones starting (after their indent) with a `lit` entry lit, the
window moved down to them when the file is longer than the screen. `side` puts it right (the default), left or
center; `title` names it in its title bar (default: the PDF's name, or the file's path).

The overlay draws it (overlay.js, __phv.inset), below the callouts and the cursor; the recorder keeps it on every
page until it is taken down (Recorder.inset). Nothing here changes the hub, except that fetching a file from it is a
view, as opening it is.
"""
from __future__ import annotations

import base64
import hashlib
import html
import re
import struct
import textwrap
import urllib.parse
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]  # the repository's root: a `file` inset's path is inside it
SIDES = ("right", "left", "center")
KEYS = {"pdf": {"pdf", "page", "side", "title"}, "file": {"file", "lit", "side", "title"}}
TARGETS = ("css=", "row=", "exact=", "text=")
WRAP = 78  # a file inset's comment lines are re-wrapped to this many characters (the window is about 80 wide)


class Unreadable(RuntimeError):
    """The bytes are not a PDF the inset can draw (or have no such page)."""


def pdf_from(v: str) -> str:
    """Where a `pdf` comes from: "target" (the link a target on the page is or holds), "url" (a hub path or an
    address) or "file" (the video's files folder)."""
    if v.startswith(TARGETS):
        return "target"
    if v.startswith(("/", "http://", "https://")):
        return "url"
    return "file"


def check(spec, where: str):
    """An inset step's value: false, or a table with pdf (page) or file (lit), and side and title. A mistake stops
    the build before the hub starts."""
    if spec is False:
        return
    if not isinstance(spec, dict) or len({"pdf", "file"} & set(spec)) != 1:
        raise SystemExit(f"{where}: inset = {spec!r}: a table with pdf = ... (a PDF) or file = ... (a text file), "
                         "or false to take it down")
    kind = "pdf" if "pdf" in spec else "file"
    if bad := sorted(set(spec) - KEYS[kind]):
        raise SystemExit(f"{where}: inset = {spec!r}: no key {', '.join(bad)} with {kind} (its keys: "
                         f"{', '.join(sorted(KEYS[kind]))})")
    v = spec[kind]
    if not isinstance(v, str) or not v.strip():
        raise SystemExit(f"{where}: inset = {spec!r}: {kind} names the file")
    if (kind == "file" or pdf_from(v) == "file") and (v.startswith(("~", "/")) or ".." in Path(v).parts):
        raise SystemExit(f"{where}: inset = {spec!r}: " + (
            "file is a path inside the repository" if kind == "file" else
            "pdf is a file in the video's files folder (out/v3/<slug>/files/), a hub path or a target on the page"))
    page = spec.get("page", 1)
    if not isinstance(page, int) or isinstance(page, bool) or page < 1:
        raise SystemExit(f"{where}: inset = {spec!r}: page is the PDF's page, from 1")
    lit = spec.get("lit", [])
    if not isinstance(lit, list) or not all(isinstance(x, str) and x.strip() for x in lit):
        raise SystemExit(f"{where}: inset = {spec!r}: lit is a list of how the lines to light start")
    if spec.get("side", "right") not in SIDES:
        raise SystemExit(f"{where}: inset = {spec!r}: side is {', '.join(SIDES[:-1])} or {SIDES[-1]}")
    if "title" in spec and (not isinstance(spec["title"], str) or not spec["title"].strip()):
        raise SystemExit(f"{where}: inset = {spec!r}: title is the words for its title bar")


def wanted(directions: dict) -> list[dict]:
    """Every inset the directions show (prep, steps and cuts), for the checks made before the hub starts."""
    out = []

    def walk(acts):
        for act in acts or []:
            if isinstance(act, dict):
                if isinstance(act.get("inset"), dict):
                    out.append(act["inset"])
                if isinstance(act.get("cut"), list):
                    walk(act["cut"])
    for d in (directions.get("scene") or {}).values():
        if isinstance(d, dict):
            walk(d.get("prep"))
            walk(d.get("steps"))
    return out


def lit_lines(text: str, lit: list[str]) -> dict[str, int]:
    """How many of the file's lines (as the inset shows them: reflow) each `lit` entry lights (a line starting with
    it, after its indent)."""
    lines = [ln.lstrip() for ln in reflow(text)]
    return {x: sum(ln.startswith(x) for ln in lines) for x in lit}


def problems(specs: list[dict], files: Path, repo: Path = REPO) -> list[str]:
    """What the insets name that isn't there: a PDF the files folder doesn't have (or without that page), a file the
    repository doesn't have, a lit entry that lights no line."""
    out = []
    for spec in specs:
        if "file" in spec:
            path = repo / spec["file"]
            if not path.is_file():
                out.append(f"inset file {spec['file']!r}: the repository has no such file")
                continue
            for x, n in lit_lines(path.read_text(errors="replace"), spec.get("lit", [])).items():
                if not n:
                    out.append(f"inset file {spec['file']!r}: lit {x!r} starts none of its lines")
        else:
            if pdf_from(spec["pdf"]) != "file":
                continue  # fetched from the hub when the step runs
            path = files / spec["pdf"]
            if not path.is_file():
                out.append(f"inset pdf {spec['pdf']!r}: {files} has no such file")
                continue
            try:
                pages = page_count(path.read_bytes())
            except Unreadable as e:
                out.append(f"inset pdf {spec['pdf']!r}: {e}")
                continue
            if spec.get("page", 1) > pages:
                out.append(f"inset pdf {spec['pdf']!r}: page {spec.get('page', 1)}, but it has {pages}")
    return out


# ---------------------------------------------------------------------------------------------- a PDF's page
def _pdfium():
    try:
        import pypdfium2
    except ImportError:
        raise SystemExit("a PDF inset draws the page with pypdfium2: install it in the video-venv (README.md, "
                         "Setup)") from None
    return pypdfium2


def _open(data: bytes):
    if not data.startswith(b"%PDF"):
        raise Unreadable("not a PDF (" + (repr(data[:40]) if data else "nothing") + ")")
    try:
        return _pdfium().PdfDocument(data)
    except Exception as e:  # noqa: BLE001 (PdfiumError and the like: whatever it is, it can't be drawn)
        raise Unreadable(f"not a PDF this can read ({e})") from None


def page_count(data: bytes) -> int:
    return len(_open(data))


def png(rgb) -> bytes:
    """An RGB (h, w, 3) or grey (h, w) uint8 array as a PNG (no imaging library in the video-venv)."""
    import numpy as np
    a = np.ascontiguousarray(rgb)
    h, w = a.shape[:2]
    c = 1 if a.ndim == 2 else a.shape[2]
    rows = np.concatenate([np.zeros((h, 1), np.uint8), a.reshape(h, w * c)], axis=1)

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, {1: 0, 3: 2, 4: 6}[c], 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows.tobytes(), 9)) + chunk(b"IEND", b""))


def _lines(tp, page_h: float) -> list[tuple[float, float, float, float, str]]:
    """The page's lines of text, top first: (left, top, right, bottom) in points from the top left, and the words.
    PDFium gives runs of text; runs level with each other are one line."""
    runs = []
    for i in range(tp.count_rects()):
        left, bottom, right, top = tp.get_rect(i)
        runs.append([left, page_h - top, right, page_h - bottom])
    runs.sort(key=lambda r: (r[1], r[0]))
    lines: list[list[float]] = []
    for r in runs:
        ln = next((x for x in lines if min(x[3], r[3]) - max(x[1], r[1]) > 0.5 * min(x[3] - x[1], r[3] - r[1])), None)
        if ln:
            ln[:] = [min(ln[0], r[0]), min(ln[1], r[1]), max(ln[2], r[2]), max(ln[3], r[3])]
        else:
            lines.append(list(r))
    out = []
    for left, top, right, bottom in sorted(lines, key=lambda x: (x[1], x[0])):
        words = " ".join(tp.get_text_bounded(left, page_h - bottom, right, page_h - top).split())
        if words:
            out.append((left, top, right, bottom, words))
    return out


def _paragraphs(lines: list) -> list[list]:
    """Lines one after another, close together and the same size: the lines of a paragraph (a footer's two)."""
    out: list[list] = []
    for ln in lines:
        if out:
            prev = out[-1][-1]
            h0, h1 = prev[3] - prev[1], ln[3] - ln[1]
            if 0 <= ln[1] - prev[3] < 0.9 * min(h0, h1) and max(h0, h1) < 1.3 * min(h0, h1):
                out[-1].append(ln)
                continue
        out.append([ln])
    return out


def _title_bar(title: str, note: str = "") -> str:
    return (f'<div class="phv-in-title"><i></i><i></i><i></i><b>{html.escape(title)}</b>'
            + (f"<em>{html.escape(note)}</em>" if note else "") + "</div>")


def pdf_state(data: bytes, page: int, title: str, side: str, height: int) -> dict:
    """The overlay's inset for one page of a PDF, drawn `height` pixels tall (the room the overlay has for it)."""
    doc = _open(data)
    if not 1 <= page <= len(doc):
        raise Unreadable(f"it has no page {page} (it has {len(doc)})")
    pg = doc[page - 1]
    pw, ph = pg.get_size()
    scale = max(0.2, height / ph)
    img = pg.render(scale=scale, rev_byteorder=True).to_numpy()  # RGB
    h, w = img.shape[:2]
    spans = []

    def span(left, top, right, bottom, words):
        pct = (100 * left / pw, 100 * top / ph, 100 * (right - left) / pw, 100 * (bottom - top) / ph)
        spans.append('<span style="left:{:.3f}%;top:{:.3f}%;width:{:.3f}%;height:{:.3f}%">'.format(*pct)
                     + html.escape(words) + "</span>")
    lines = _lines(pg.get_textpage(), ph)
    for ln in lines:
        span(*ln)
    for par in _paragraphs(lines):  # a paragraph's words, across its lines, are found too
        if len(par) > 1:
            span(min(x[0] for x in par), par[0][1], max(x[2] for x in par), par[-1][3], " ".join(x[4] for x in par))
    note = f"page {page} of {len(doc)}"
    src = "data:image/png;base64," + base64.b64encode(png(img)).decode()
    body = f'<div class="phv-in-page"><img alt="" src="{src}">{"".join(spans)}</div>'
    return state("pdf", _title_bar(title, note) + body, side, w=w, h=h)


def pdf_name(disposition: str | None, fallback: str) -> str:
    """The file's name from a Content-Disposition header (filename*=UTF-8''..., else filename="..."), else the
    fallback."""
    d = disposition or ""
    m = re.search(r"filename\*=UTF-8''([^;]+)", d, re.I)
    if m:
        return urllib.parse.unquote(m.group(1).strip())
    m = re.search(r'filename="([^"]+)"', d, re.I)
    return m.group(1) if m else fallback


# ---------------------------------------------------------------------------------------------- a text file
def reflow(text: str, width: int = WRAP) -> list[str]:
    """The file's lines, each run of comment lines re-wrapped to the window's width (the words as they are)."""
    out, run, indent = [], [], ""
    for ln in text.rstrip("\n").splitlines() + [""]:
        bare = ln.lstrip()
        if bare.startswith("#"):
            if not run:
                indent = ln[:len(ln) - len(bare)]
            run.append(bare[1:].strip())
            continue
        if run:
            out += [f"{indent}# {x}" for x in textwrap.wrap(" ".join(run), width - 2 - len(indent))]
            run = []
        out.append(ln)
    return out[:-1]


def _toml(ln: str) -> str:
    """One TOML line, coloured: a table's header, a key and its value's strings."""
    bare = ln.lstrip()
    if not bare or bare.startswith("#"):
        return html.escape(ln) or " "
    if bare.startswith("["):
        return f'<span class="phv-h">{html.escape(ln)}</span>'
    key, eq, val = ln.partition("=")
    if not eq:
        return html.escape(ln)
    val = re.sub(r"(&quot;.*?&quot;)", r'<span class="phv-s">\1</span>', html.escape(val))
    return f'<span class="phv-k">{html.escape(key)}</span>={val}'


def file_state(path: Path, name: str, lit: list[str], side: str, title: str | None = None) -> dict:
    """The overlay's inset for a text file: its lines, the ones starting with a `lit` entry lit."""
    text = path.read_text(errors="replace")
    toml = path.suffix == ".toml"
    rows = []
    for ln in reflow(text):
        bare = ln.lstrip()
        cls = "lit" if any(bare.startswith(x) for x in lit) else ("c" if bare.startswith("#") else "")
        rows.append(f'<span class="phv-ln {cls}">' + (_toml(ln) if toml else html.escape(ln) or " ") + "</span>")
    body = f'<div class="phv-in-body"><div class="phv-in-lines">{"".join(rows)}</div></div>'
    return state("file", _title_bar(title or name) + body, side)


def state(kind: str, body: str, side: str, **size) -> dict:
    """What the overlay draws (__phv.inset): its kind, its HTML, its side, a key that changes with it, and a PDF
    page's size in pixels."""
    return {"key": hashlib.sha1(f"{kind}|{side}|{body}".encode()).hexdigest()[:16], "kind": kind, "side": side,
            "html": body, **size}
