"""Voice A/B: the same paragraph of narration in each candidate voice, for a person to choose by ear.

    <video-venv>/bin/python marketing/videos/ab.py [--out DIR]

Each take is spoken sentence by sentence with the pipeline's pauses, given the same light room tone, and normalised to
-16 LUFS, exactly as a video's narration is. Each take is then transcribed by a local Whisper model and compared with
the script: a voice that skips or garbles words shows up as a word error rate, which an ear can miss on one listen.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pipeline import narration as N  # noqa: E402

# From the overview video, scene 5 (scripts/overview.md): the first time an agent acts.
PARAGRAPH = ("Here's where an agent comes in... The complaint agent reads it first. It sorts out the harm and the "
             "malfunction, and it flags that this may be reportable... But it doesn't decide that. Omar does. "
             "And he signs it, with his own passphrase.")

TAKES = {
    "A1-kokoro-af_heart": N.Voice("kokoro", "af_heart"),
    "A2-kokoro-af_bella": N.Voice("kokoro", "af_bella"),
    "B1-chatterbox-default": N.Voice("chatterbox", "default", exaggeration=0.5, cfg=0.5),
    "B2-chatterbox-calm": N.Voice("chatterbox", "default", exaggeration=0.45, cfg=0.3),
    "B3-chatterbox-warm": N.Voice("chatterbox", "default", exaggeration=0.65, cfg=0.3),
}


def wer(ref: str, hyp: str) -> float:
    norm = lambda s: re.sub(r"[^a-z0-9' ]", " ", s.lower().replace("’", "'")).split()  # noqa: E731
    r, h = norm(ref), norm(hyp)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev, d[j] = d[j], cur
    return d[len(h)] / max(1, len(r))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(N.VIDEOS / "out" / "ab"))
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cache = N.VIDEOS / "out" / "tts-cache"
    old = out / "ab.json"
    report = {}
    for name, voice in TAKES.items():
        if a.only and name not in a.only:
            continue
        wav = out / f"{name}.wav"
        print(f"== {name}", flush=True)
        report[name] = N.render_paragraph(PARAGRAPH, voice, str(wav), cache)
        report[name]["file"] = str(wav)
    from pipeline import hear as H  # Whisper, on the GPU like the voice
    ear = H.Ear("small.en")
    ref = PARAGRAPH.replace("...", ".")
    for name, r in report.items():
        text = ear.hear(r["file"])
        r["heard"], r["word_error_rate"] = text, round(wer(ref, text), 3)
    kept = json.loads(old.read_text()) if old.exists() else {}
    (out / "ab.json").write_text(json.dumps({**kept, **report}, indent=2))
    for name, r in report.items():
        print(f"{name}: {r['seconds']} s, {r['words_per_second']} words/s while speaking, "
              f"{r['loudness']['output_i']} LUFS, WER {r.get('word_error_rate')}\n   heard: {r.get('heard')}")


if __name__ == "__main__":
    main()
