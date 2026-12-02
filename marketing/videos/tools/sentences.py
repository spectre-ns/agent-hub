"""A script's sentences as the build counts them (what `at = k` in the directions means), on the video's timeline.

    <video-venv>/bin/python marketing/videos/tools/sentences.py marketing/videos/scripts/overview.md [4 7 ...]

Each line is scene.sentence, when the sentence starts in its scene, how long its voice is, and its words as
captioned. A length with a * is not spoken yet: it is timed as the narrator speaks (Kokoro af_heart, about 215 words a
minute inside a sentence), so it moves a little once sweep.py has spoken the scene. Every ".", "?", "!" and "..."
ends a sentence (not an initial or "e.g."), and so does a line break: "First stop, triage... and the first reader is
an agent." is two. Each scene ends with its length on the timeline (pipeline/pace.py): its lead, its voice with the
director's holds, its tail, at the video's pace. That is the length the final will have. No hub, no GPU.
"""
import argparse
import sys
from pathlib import Path

VIDEOS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(VIDEOS))
from cards import pace_of, scene_plan, story_card  # noqa: E402
from pipeline import directions as D  # noqa: E402
from pipeline import narration as N  # noqa: E402
from pipeline import pace as P  # noqa: E402
from pipeline import script as S  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("script")
    ap.add_argument("scenes", nargs="*", type=int, help="only these scenes")
    ap.add_argument("--directions", help="default: directions/<slug>.toml (each scene's holds, the video's pace)")
    ap.add_argument("--pace", type=float, help=f"default: the directions' `pace`, else {P.PACE}")
    ap.add_argument("--voice", default="", help="default: the narrator (kokoro:af_heart); chatterbox: the pilot's")
    a = ap.parse_args()
    sc = S.parse(a.script)
    directions = D.load(Path(a.directions) if a.directions else VIDEOS / "directions" / f"{sc.slug}.toml")
    voice = N.Voice.parse(a.voice) if a.voice else N.NARRATOR
    pace = pace_of(directions, a.pace)
    lex = N.Lexicon(engine=voice.engine)
    said = {s.n: P.scene_sentences(s.narration, voice, lex) for s in sc.scenes}
    if voice.engine == "kokoro":
        unspoken = set(P.spoken_scenes({n: v for n, v in said.items() if v}, voice))
    else:
        N.lengths([x for v in said.values() for x in v], voice, VIDEOS / "out" / "tts-cache")
        unspoken = {n for n, v in said.items() if any(not x.wav for x in v)}
    total = 0.0
    for s in sc.scenes:
        items = said[s.n]
        card = s.member is None and not s.portal
        p = scene_plan(s, items, directions, pace, voice, spec=story_card(directions, s)) if items else None
        seconds = p.seconds if p else 0.0
        total += seconds
        if a.scenes and s.n not in a.scenes:
            continue
        print(f"scene {s.n}: {s.name} ({'card' if card else 'as ' + str(s.member or 'nobody: the portal')})")
        for k, x in enumerate(items):
            mark = "*" if s.n in unspoken else " "
            print(f"  {s.n}.{k + 1:<3} at {p.starts[k]:5.1f}s  {p.spoken(k):4.1f}s{mark} {x.written}")
        held = ", ".join(f"{v:.1f}s after {k}" if k != "end" else f"{v:.1f}s at the end" for k, v in p.holds.items()) \
            if p else ""
        print(f"  on the timeline: {seconds:.1f}s" + (f" (held: {held})" if held else "")
              + (f" (the close's floor, {P.CLOSE_LEAST:g}s: the picture runs on)" if p and p.least else ""))
    print(f"the whole script: {total:.0f}s on the timeline at pace {pace:g}, scenes back to back"
          + (f" (* not spoken yet: run sweep.py {a.script})" if unspoken else ""))


if __name__ == "__main__":
    main()
