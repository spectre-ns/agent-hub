"""The review panel's kit for one video, made from its final render, in out/<slug>/review/.

    <video-venv>/bin/python marketing/videos/review_kit.py overview
    ... review_kit.py overview --scenes 4,5
    ... review_kit.py overview --video out/overview/overview-scenes-4-5.mp4 --out /some/folder

From out/<slug>/<slug>.mp4 (--video: another render) and the build's report beside it (<slug>.json), it writes:
- sceneNN.png: a contact sheet per scene, laid out as a rehearsal's (pipeline/sheets.py): two pictures a sentence,
  as it begins (a beat in: a second, or half the sentence if that's shorter) and as it ends (just before the next
  sentence: a box that comes up late in it, or an `after` step, shows there; the last sentence's is the scene's end),
  each labelled scene.sentence with the sentence's words and the second of the video it is taken at, to go straight
  to it;
- <slug>.srt: the captions the video carries;
- <slug>.json: the build's report: each scene's start and length, where each sentence fell, the voice, the loudness;
- timeline.json and timeline.md, when the video has them (cards.py): each scene's narration against its shots, as
  planned.
It needs no hub, no GPU and no lock: ffmpeg takes the frames and Chromium lays out the sheets. Its sheets are made
afresh each time; the folder's other files are left as they are.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

VIDEOS = Path(__file__).resolve().parent
sys.path.insert(0, str(VIDEOS))
from playwright.sync_api import sync_playwright  # noqa: E402
from pipeline import assemble as A  # noqa: E402
from pipeline import narration as N  # noqa: E402
from pipeline import sheets as SH  # noqa: E402
from pipeline.recorder import browser_env  # noqa: E402

END = 0.05  # the scene's end tile: this long before the next scene's first frame


def grab(video: Path, t: float, out: Path) -> str:
    """The frame of the video on screen at t seconds (seeking is exact: ffmpeg decodes up to it)."""
    subprocess.run([N.ffmpeg(), "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, t):.3f}", "-i", str(video),
                    "-frames:v", "1", "-q:v", "3", "-y", str(out)], check=True)
    if not out.is_file():
        raise SystemExit(f"ffmpeg gave no frame at {t:.2f}s of {video}")
    return str(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("slug", help="the video, e.g. overview (or its script, scripts/overview.md)")
    ap.add_argument("--video", help="the render to review (default: out/<slug>/<slug>.mp4); its report is beside it")
    ap.add_argument("--out", help="where the kit goes (default: out/<slug>/review)")
    ap.add_argument("--scenes", help="only these scenes' sheets, e.g. 4,5")
    a = ap.parse_args()
    slug = Path(a.slug).stem if a.slug.endswith(".md") else a.slug
    video = Path(a.video) if a.video else VIDEOS / "out" / slug / f"{slug}.mp4"
    report_file = video.with_suffix(".json")
    if not video.is_file():
        raise SystemExit(f"no final render at {video}: build it first (build.py), or give --video")
    if not report_file.is_file():
        raise SystemExit(f"no build report beside the render ({report_file}): the kit needs it for the scene times")
    report = json.loads(report_file.read_text())
    # a final's report carries its render's streams (build.py probes the file it made); a rehearsal's never does. Both
    # have a summary since the audio-first timeline, so that no longer tells them apart
    if "streams" not in report or not report.get("scenes") or any("start" not in s for s in report["scenes"]):
        raise SystemExit(f"{report_file} is not a final build's report (a rehearsal's? the kit is for final renders: "
                         "a rehearsal has its own sheets)")
    length = A.probe(video)["seconds"]
    if abs(length - report["seconds"]) > 0.5:
        raise SystemExit(f"{video} is {length:.2f}s and its report says {report['seconds']}s: the report is another "
                         "render's. Build again, or give the --video the report was written with")
    only = {int(x) for x in a.scenes.split(",")} if a.scenes else None
    scenes = [s for s in report["scenes"] if only is None or s["scene"] in only]
    if only and (lost := only - {s["scene"] for s in scenes}):
        raise SystemExit(f"the render has no scene {', '.join(map(str, sorted(lost)))}")
    out = Path(a.out) if a.out else video.parent / "review"
    out.mkdir(parents=True, exist_ok=True)
    frames_dir = out / ".frames"
    shutil.rmtree(frames_dir, ignore_errors=True)
    frames_dir.mkdir()
    if only is None:
        for old in out.glob("scene[0-9][0-9].png"):  # a kit made afresh: no sheet left from another render
            old.unlink()
    made = time.strftime("%Y-%m-%d %H:%M", time.localtime(video.stat().st_mtime))
    title = report.get("title") or slug
    wrote = []
    with sync_playwright() as p:
        browser = p.chromium.launch(env=browser_env())
        try:
            for s in scenes:
                n, start, seconds = s["scene"], s["start"], s["seconds"]
                sentences = s.get("sentences", [])
                marks = [x["at"] - start for x in sentences]
                ends = [min(seconds, length - start) - END]
                times = sorted(set(SH.beats(marks, seconds) + SH.lates(marks, seconds) + ends))
                frames = [(grab(video, start + t, frames_dir / f"s{n:02d}-{k:02d}.jpg"), t)
                          for k, t in enumerate(times, 1)]
                tiles = SH.tiles_for(n, frames, marks, [x["text"] for x in sentences], seconds)
                for t in tiles:  # the second of the video, not of the scene: where a reviewer goes to see it
                    t.at += start
                sub = (f"final render of {made}; {start:.1f}s to {start + seconds:.1f}s of {length:.1f}s "
                       f"({seconds:.1f}s), {len(sentences)} sentences, {s.get('words', 0)} words, "
                       f"{s.get('words_per_second', 0)} a second")
                path = SH.render(browser, tiles, out / f"scene{n:02d}.png", f"{title}: scene {n}, {s.get('name', '')}",
                                 sub)
                wrote.append(path.name)
                print(f"scene {n}: {path}")
        finally:
            browser.close()
            shutil.rmtree(frames_dir, ignore_errors=True)
    srt = video.with_suffix(".srt")
    for f in [srt, report_file, video.parent / "timeline.json", video.parent / "timeline.md"]:
        if f.is_file():
            shutil.copy2(f, out / f.name)
            wrote.append(f.name)
        elif f == srt:
            print(f"[warn] no captions beside the render ({srt})")
    print(f"review kit for {slug}: {out} ({', '.join(wrote)})")


if __name__ == "__main__":
    main()
