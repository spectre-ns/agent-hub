"""Stills (and a short clip) of the closing panel, pipeline/closing.py, before anything is recorded.

    <video-venv>/bin/python marketing/videos/closing_preview.py [--no-video] [--cta TEXT]

Writes to out/v3/cards-preview/: closing.html (the page), closing-t<seconds>.png at 0.5, 1.5, 3, 5 and 8 s with the
steps revealed in turn about a second apart, closing-all.png (a fresh page, everything shown at once, at 6 s),
closing-seam-*.png (each layer of swell alone, a loop apart: the pairs must be the same picture) and, unless
--no-video, closing.mp4: eight seconds at 30 frames a second.

The page's clock is held: every animation is paused and set to the time wanted before each still, and a step's
fades are timed from when reveal() was called on that clock. So a still is the frame the recording would hold at
that moment, whatever the machine's speed. Each still is measured with the page's audit(); a line marked [!] says
what to look at, and the exit status is then 1.

No hub, no GPU, nothing recorded.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

VIDEOS = Path(__file__).resolve().parent
sys.path.insert(0, str(VIDEOS))
from pipeline import closing as C  # noqa: E402

OUT = VIDEOS / "out" / "v3" / "cards-preview"
LIBS = Path.home() / ".cache" / "practicehub-video" / "chromelibs" / "lib"
STILLS = [0.5, 1.5, 3, 5, 8]
FPS, SECONDS = 30, 8

# The page's clock, held. Every animation the page has made is paused and set to `t`; one made by a reveal() is
# timed from the clock's time when that was called (__clock.at), the rest from the page's opening.
CLOCK = """
() => {
  window.__clock = {at: 0, from: new Map()};
  window.__seek = function (t) {
    var c = window.__clock;
    document.getAnimations().forEach(function (a) {
      if (!c.from.has(a)) c.from.set(a, a instanceof CSSTransition ? c.at : 0);
      a.pause();
      a.currentTime = Math.max(0, (t - c.from.get(a)) * 1000);
    });
  };
  window.__reveal = function (n, t) {
    window.__clock.at = t;
    var ms = window.reveal(n);
    window.__seek(t);
    return ms;
  };
  window.__seek(0);
}
"""


def reveals(steps: int) -> list[tuple[float, int]]:
    """(the clock's time, step): the steps in turn, a second or a little less apart, from 0.7 s."""
    return [(round(0.7 + 0.9 * (k - 1), 2), k) for k in range(1, steps + 1)]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--no-video", action="store_true", help="the stills only")
    ap.add_argument("--cta", default="", help="a call to action to show (none: its line is kept blank)")
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    from playwright.sync_api import sync_playwright

    spec = {"cta": a.cta} if a.cta else {}
    a.out.mkdir(parents=True, exist_ok=True)
    page_file = a.out / "closing.html"
    page_file.write_text(C.html(spec))
    marked = []

    env = None
    if LIBS.is_dir():
        have = os.environ.get("LD_LIBRARY_PATH", "")
        env = dict(os.environ, LD_LIBRARY_PATH=f"{LIBS}:{have}" if have else str(LIBS))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--hide-scrollbars", "--force-color-profile=srgb"], env=env)
        ctx = browser.new_context(viewport={"width": C.W, "height": C.H}, device_scale_factor=1,
                                  reduced_motion="no-preference")

        def opened():
            page = ctx.new_page()
            page.goto(page_file.as_uri())
            page.evaluate(CLOCK)
            return page

        def audit(page, when, t):
            m = page.evaluate("() => window.audit()")
            if m["smallest"] and m["smallest"] < C.SMALLEST:
                marked.append(f"{when}: type at {m['smallest']} px")
            outside = [w for w in m["outside"] if w != "the ship" or t >= C.SAIL_IN_S]   # it sails in from the edge
            if outside:
                marked.append(f"{when}: outside the margin: {'; '.join(outside)}")
            if m["lowest"] > C.CAPTIONS:
                marked.append(f"{when}: words down to y = {m['lowest']}")
            if m["ship"]["bottom"] > C.CAPTIONS:
                marked.append(f"{when}: the ship down to y = {m['ship']['bottom']}")
            return m

        def run(times, shoot):
            """The page from its opening, the steps revealed in turn, shoot(page, t) at each of `times`."""
            page = opened()
            steps = page.evaluate("() => window.STEPS")
            due = reveals(steps)
            for t in times:
                while due and due[0][0] <= t + 1e-9:
                    at, k = due.pop(0)
                    page.evaluate("([n, t]) => window.__reveal(n, t)", [k, at])
                    again = page.evaluate("([n, t]) => window.reveal(n) + window.reveal(n - 1) + window.reveal(0)",
                                          [k, at])
                    if again:
                        marked.append(f"step {k}: reveal() changed something when called again")
                page.evaluate("t => window.__seek(t)", t)
                shoot(page, t)
            page.close()
            return steps

        # the stills, the steps in turn
        def still(page, t):
            name = f"closing-t{t:g}.png"
            page.screenshot(path=str(a.out / name))
            m = audit(page, f"{t:g} s", t)
            print(f"{name}: step {m['step']} of {m['steps']}, ship x {m['ship']['left']}-{m['ship']['right']}, "
                  f"y {m['ship']['top']}-{m['ship']['bottom']}, words to y = {m['lowest']}")
        steps = run(STILLS, still)

        # everything at once, on a fresh page
        page = opened()
        page.evaluate("() => window.__reveal(1e9, 0)")
        page.evaluate("t => window.__seek(t)", 6)
        page.screenshot(path=str(a.out / "closing-all.png"))
        m = audit(page, "all", 6)
        print(f"closing-all.png: step {m['step']} of {m['steps']}, type from {m['smallest']} px, scale {m['scale']}")
        page.evaluate("t => window.__seek(t)", STILLS[-1])   # and at the last still's time: the same picture
        if page.screenshot() != (a.out / f"closing-t{STILLS[-1]:g}.png").read_bytes():
            marked.append(f"reveal(1e9) on a fresh page is not, at {STILLS[-1]:g} s, the steps' picture")
        page.close()

        # the seams: each layer of swell alone, at a time and one loop later
        for key, _, _, secs, _, _ in C.SEA:
            page = opened()
            page.add_style_tag(content=f".ship,.content,.sea:not(.{key}){{display:none}}")
            page.evaluate(CLOCK)
            shots = []
            for t in (1.25, 1.25 + secs):
                page.evaluate("t => window.__seek(t)", t)
                shots.append(page.screenshot(path=str(a.out / f"closing-seam-{key}-{t:g}.png")))
            print(f"seam, {key}: {secs:g} s apart, {'the same picture' if shots[0] == shots[1] else 'DIFFERENT'}")
            if shots[0] != shots[1]:
                marked.append(f"the {key} layer is not the same picture a loop apart")
            page.close()

        # the ship's ride, a period apart
        page = opened()
        page.add_style_tag(content=".sea,.content{display:none}")
        page.evaluate(CLOCK)
        period = C.loops()["ride (heave and pitch)"]
        shots = []
        for t in (3.0 + period, 3.0 + 2 * period):
            page.evaluate("t => window.__seek(t)", t)
            shots.append(page.screenshot())
        print(f"ride: {period:g} s apart, {'the same picture' if shots[0] == shots[1] else 'DIFFERENT'}")
        page.close()

        if not a.no_video:
            frames = Path(tempfile.mkdtemp(prefix="closing-frames-"))
            times = [i / FPS for i in range(FPS * SECONDS)]
            run(times, lambda page, t: page.screenshot(path=str(frames / f"{round(t * FPS):04d}.png")))
            import imageio_ffmpeg
            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
            video = a.out / "closing.mp4"
            subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-framerate", str(FPS), "-i",
                            str(frames / "%04d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16",
                            "-preset", "slow", str(video)], check=True)
            shutil.rmtree(frames)
            print(f"{video.name}: {SECONDS} s at {FPS} frames a second")
        browser.close()

    print(f"{steps} steps; plan for the spoken close (4 sentences): {C.plan(spec, 4)}")
    for what, secs in C.loops().items():
        print(f"loop, {what}: {secs:g} s")
    for note in dict.fromkeys(marked):
        print(f"[!] {note}")
    return 1 if marked else 0


if __name__ == "__main__":
    sys.exit(main())
