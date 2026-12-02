"""A hub page as the recording sees it (1920x1080, the overlay loaded): a screenshot, and what each target finds.

    <video-venv>/bin/python marketing/videos/tools/page_shot.py --port 8340 --as kayla /CMP-3 \\
        --find "row=Received on" --find "css=.rec-status" --box "css=details.ra-fold" --out out/cmp3.png

In order: sign in, open the page, do each --click (a page it loads or a dialog it opens is waited for), print what
each --find matches (or NOT FOUND), draw each --box as a callout (--kind agent, person, automation or rule) to see
where its label lands, and save the screen (--full: the whole page) to --out. A box's label keeps clear of the next
--box's target and of each --avoid, as a recording's keeps clear of what the scene does next; --place puts every
label on that side (a step's place). Each box prints the side its label took and anything it still covers.
--track "A,B,C" --stage B puts the stage strip up (--track-name Order: named at its left), with the page moved down
under it as a recording has it. --lower "words" puts a lower third up (--lower-at top, bottom or its foot's px up,
as lower_at), and --inset '{pdf = "row=File"}' lays an inset over the page (an inline table, as the directions'
inset; --files: the folder a pdf file comes from), both before the boxes, so their labels keep clear of them and a
--box can be an inset= target. Targets are written as in the directions (DIRECTIONS.md). The hub must be running:
in dev mode, people sign in by member id; for a hub served without --dev, put the person's passphrase in an
environment variable and give its name with --passphrase-env (the words are never printed).
"""
import argparse
import os
import re
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace

VIDEOS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(VIDEOS))
from pipeline import directions as D  # noqa: E402
from pipeline import inset as INS  # noqa: E402
from pipeline.recorder import Recorder  # noqa: E402

DESCRIBE = """t => { const e = __phv.el(t, false); if (!e) return null;
  return (Array.isArray(e) ? e : [e]).filter(Boolean).map(n => n.tagName.toLowerCase()
    + (typeof n.className === 'string' && n.className ? '.' + n.className.trim().split(/\\s+/).join('.') : '')
    + ' ' + JSON.stringify((n.innerText || n.value || '').replace(/\\s+/g, ' ').trim().slice(0, 80))).join(' + '); }"""
LOADED = "() => { const d = document.querySelector('dialog[open]'); return !d || !d.innerText.includes('Loading…'); }"


def near(page, t: str):
    """A css= target found here (it may use Playwright's own selectors, as a recording's may), the first visible
    match; any other target goes to the overlay as it is written. None: a css= one the page doesn't have."""
    if not t.startswith("css="):
        return t
    try:
        return next((x for x in page.query_selector_all(t[4:]) if x.is_visible()), None)
    except Exception:  # noqa: BLE001 (a selector the page can't take)
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("path", help="the page, e.g. /CMP-3")
    ap.add_argument("--as", dest="member", required=True, help="who is signed in")
    ap.add_argument("--port", type=int, help="the hub's port on 127.0.0.1 (or --base)")
    ap.add_argument("--base", help="the hub's address, e.g. http://127.0.0.1:8340")
    ap.add_argument("--click", action="append", default=[], help="a target to click first (repeatable)")
    ap.add_argument("--find", action="append", default=[], help="a target to look for (repeatable)")
    ap.add_argument("--box", action="append", default=[], help="a target to draw a callout round (repeatable)")
    ap.add_argument("--kind", default="automation", choices=["agent", "person", "automation", "rule"])
    ap.add_argument("--label", default="Seven words or fewer, like this")
    ap.add_argument("--place", choices=["above", "below", "left", "right"], help="the side every label goes")
    ap.add_argument("--avoid", action="append", default=[], help="a target the labels keep clear of (repeatable)")
    ap.add_argument("--track", help="the stage strip's chips, comma-separated, as the directions' track gives them")
    ap.add_argument("--stage", help="with --track: the chip lit")
    ap.add_argument("--track-name", help="with --track: the strip's name, at its left")
    ap.add_argument("--lower", help="a lower third's words")
    ap.add_argument("--lower-at", default="bottom", help="where it goes: bottom (the default), top, or its foot's px up")
    ap.add_argument("--inset", help="an inset, as the directions write it: '{file = \"packs/x/pack.toml\", lit = "
                    "[\"base =\"]}' or '{pdf = \"row=File\"}'")
    ap.add_argument("--files", help="the folder an inset's pdf file is in (a recording's out/v3/<slug>/files)")
    ap.add_argument("--full", action="store_true", help="the whole page, not just the screen")
    ap.add_argument("--out", help="default: out/page-shots/<member><path>.png")
    ap.add_argument("--passphrase-env", help="the environment variable holding the person's passphrase (no --dev)")
    a = ap.parse_args()
    if not (a.port or a.base):
        ap.error("give --port or --base")
    base = (a.base or f"http://127.0.0.1:{a.port}").rstrip("/")
    words = os.environ.get(a.passphrase_env, "") if a.passphrase_env else None
    if a.passphrase_env and not words:
        raise SystemExit(f"${a.passphrase_env} is empty")
    track = [x.strip() for x in a.track.split(",") if x.strip()] if a.track else []
    if a.stage and a.stage not in track:
        ap.error(f"--stage {a.stage!r} is not on --track ({', '.join(track) or 'none given'})")
    if a.track_name and not track:
        ap.error("--track-name names the strip --track gives")
    lower_at = int(a.lower_at) if a.lower_at.isdigit() else a.lower_at
    D.lower_place(lower_at, "--lower-at")
    inset = None
    if a.inset:
        try:
            inset = tomllib.loads("inset = " + a.inset)["inset"]
        except tomllib.TOMLDecodeError as e:
            ap.error(f"--inset {a.inset!r}: not a TOML inline table ({e})")
        INS.check(inset, "--inset")
    out = Path(a.out) if a.out else VIDEOS / "out" / "page-shots" / (
        a.member + re.sub(r"[^A-Za-z0-9]+", "-", a.path).rstrip("-") + ".png")
    out.parent.mkdir(parents=True, exist_ok=True)
    rec = Recorder(base, out.parent / ".page-shot-frames", log=lambda *x: None,
                   passphrases={a.member: words} if words else {}, dev=words is None)
    try:
        if track:  # the strip on every page from here, as a recording has it
            rec.strip({"track": track, "stage": a.stage, "on": True, "name": a.track_name})
        rec.sign_in(a.member)
        page = rec.page
        page.goto(base + (a.path if a.path.startswith("/") else "/" + a.path))
        page.wait_for_load_state("networkidle")
        for t in a.click:
            h = page.wait_for_function("t => window.__phv && __phv.el(t, true)", arg=t, timeout=10000).as_element()
            url = page.url
            h.click()
            page.wait_for_timeout(400)
            page.wait_for_load_state("networkidle")
            page.wait_for_function(LOADED)
            print(f"clicked {t!r}" + (f": now {page.url}" if page.url != url else "")
                  + (": a dialog is open" if page.query_selector("dialog[open]") else ""))
        page.evaluate("() => window.__phv && __phv.raise()")
        rec.lower_at(lower_at)
        if a.lower:
            page.evaluate("t => __phv.lower(t)", a.lower)
        if inset is not None:  # as a recording's inset step does it (a pdf from the hub: fetched as this person)
            actor = D.Actor(rec, SimpleNamespace(base=base), SimpleNamespace(n=0, callouts=[]), {},
                            log=print, files=Path(a.files) if a.files else None)
            actor.run({"inset": inset})
        if a.lower or inset is not None:
            page.wait_for_timeout(500)
        for t in a.find:
            got = page.evaluate(DESCRIBE, t)
            print(f"  {'found    ' if got else 'NOT FOUND'} {t!r}" + (f" -> {got}" if got else ""))
        if a.box and not page.evaluate("t => __phv.inView(t)", a.box[0]):  # as a callout does: bring it into view
            page.evaluate("t => __phv.scrollTo(t)", a.box[0])
            page.wait_for_timeout(1000)
        for i, t in enumerate(a.box, 1):
            avoid = [near(page, x) for x in a.box[i:i + 1] + a.avoid]  # the next box's target, as in a recording
            opts = {"place": a.place, "avoid": [x for x in avoid if x is not None]}
            if not page.evaluate("([i, t, label, kind, opts]) => __phv.box(i, t, label, kind, opts)",
                                 [i, near(page, t) or t, a.label, a.kind, opts]):
                print(f"  box {i}: {t!r} NOT FOUND (its label is shown alone)")
                continue
            got = page.evaluate("i => __phv.label(i)", i) or {}
            print(f"  box {i}: its label goes {got.get('side', '?')}"
                  + (f", and covers {', '.join(got['covers'])}" if got.get("covers") else ", covering nothing"))
        page.evaluate("() => __phv.hideCursor(true)")
        page.wait_for_timeout(700 if a.box or a.lower else 100)
        page.screenshot(path=str(out), full_page=a.full)
        print(f"saved {out}")
    finally:
        rec.close()


if __name__ == "__main__":
    main()
