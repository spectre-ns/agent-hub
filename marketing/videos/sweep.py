"""Speak the scripts in the narrator's voice, hear them back, and list what was heard wrong.

    <video-venv>/bin/python marketing/videos/sweep.py SCRIPT.md ...               # Kokoro: every scene, whole
    <video-venv>/bin/python marketing/videos/sweep.py --voice chatterbox SCRIPT.md  # a clip a sentence, re-takes on
    <video-venv>/bin/python marketing/videos/sweep.py --try "The complaint agent reads it first." \\
        --try "The complaint, agent reads it first." --ref "The complaint agent reads it first." --seeds 7,11

Kokoro (the narrator, af_heart at its own speed): each scene is spoken whole, in one generation, by
pipeline/kokoro_voice.py in its own CUDA venv (the model loaded once for the whole sweep), into out/tts-scenes: its
sound and its timings (each sentence's and each word's start and end, from Kokoro's token timestamps), which the
build's timeline reads (pipeline/pace.py). Whisper then hears each scene, compared word by word with its captions. A
scene already spoken is not spoken again. Kokoro says a text the same way every time, so there are no re-takes: a
word heard wrong goes in lexicon.toml under [say.kokoro] (the scenes it is in are spoken again on the next sweep). The
report is out/sweep-kokoro.json, kept across sweeps: a sweep replaces what it says of its own scripts' scenes and keeps
every other script's (sweeps run one at a time, under the GPU lock); a sentence spoken at an odd pace (syllables a
second) is listed too.

Chatterbox (--voice chatterbox, the pilot's voice): each sentence is spoken on its own, transcribed by a local
Whisper model, and compared word by word with its caption. The clips are the build's own cache (out/tts-cache), so a sweep also pre-speaks a video:
a build afterwards only speaks the sentences that changed.

A sentence heard wrong (or spoken at an odd pace: a long silence inside it, or a rush) is spoken again with another
seed, up to --retake times. The first take heard right is kept: takes.toml records its seed, and the build uses it.
If no take is heard right, the one heard best is kept and the sentence is listed. A word heard wrong on every take
is the voice's, not the take's: respell it in lexicon.toml under [say.<engine>] and sweep again (only the respelt
sentences are spoken again).

--try speaks each text exactly as given (no lexicon), with each of --seeds for Chatterbox, to compare respellings
before one goes in the lexicon. With Kokoro a try may end with the forms to give it, as [say.kokoro] would:
"TEXT|WORD=FORM|WORD=FORM" (inline phonemes, [Collab's](/kˈOlæbz/), go there: in the text itself a bracket is read
as a script's spoken form). The report is written to out/sweep-<engine>.json.
"""
import argparse
import copy
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pipeline import gpu as G  # noqa: E402
from pipeline import hear as H  # noqa: E402
from pipeline import narration as N  # noqa: E402
from pipeline import pace as P  # noqa: E402
from pipeline import script as S  # noqa: E402

SEEDS = [11, 23, 31, 47, 59, 67, 79, 83, 97, 101]  # the re-takes' seeds, in order
# syllables a second outside which a take is suspect (4 words or more): a long silence inside it, or a rush. Calm
# narration runs at about 4 to 5; syllables, not words, so a run of short words isn't taken for a rush.
SLOW, FAST = 2.2, 7.0


def syllables(text: str) -> int:
    """A rough count, from the vowel groups of what the voice was given: good enough to judge a pace."""
    n = 0
    for w in re.findall(r"[A-Za-z']+|\d", text):
        w = w.lower()
        k = 1 if w.isdigit() else len(re.findall(r"[aeiouy]+", w))
        if w.endswith("e") and not w.endswith(("le", "ee")) and k > 1:
            k -= 1
        n += max(1, k)
    return n


def odd_pace(s: N.Sentence) -> str:
    if s.words < 4 or not s.seconds:
        return ""
    rate = syllables(s.spoken) / s.seconds
    return f"pace {rate:.2f} syllables/s" if rate < SLOW or rate > FAST else ""


def check(ear, lex, s: N.Sentence) -> dict:
    heard = ear.hear(s.wav)
    rate, diffs = H.compare(H.expected(s.written, lex), heard)
    if diffs:  # heard as the voice was told to say it ("21 CFR 11 [twenty-one C-F-R part eleven]"): right too
        rate2, diffs2 = H.compare(s.spoken, heard)
        if not diffs2:
            rate, diffs = rate2, diffs2
    pace = odd_pace(s)
    return {"heard": heard, "wer": round(rate, 3), "diffs": diffs, "pace": pace, "ok": not diffs and not pace,
            "seconds": round(s.seconds, 2), "wav": s.wav, "seed": s.extra.get("seed")}


def say_diffs(r: dict) -> str:
    return "; ".join([f"{x!r} -> {y!r}" for x, y in r["diffs"]] + ([r["pace"]] if r["pace"] else []))


def plain(spoken: str) -> str:
    """What the voice was told to say, its inline phonemes out ([Collab](/kˈOlæb/) says Collab)."""
    return P._MARKUP.sub(r"\1", spoken)


def kokoro_say(jobs: list[dict], voice: N.Voice, log):
    """Speak the jobs (pipeline/kokoro_voice.py --jobs, in the Kokoro venv, on the GPU only): the model is loaded
    once. This run holds the GPU lock, so the module runs under it."""
    if not jobs:
        return
    P.SCENES.mkdir(parents=True, exist_ok=True)
    listing = P.SCENES / f"jobs-{os.getpid()}.json"
    listing.write_text(json.dumps(jobs, ensure_ascii=False, indent=1))
    t = time.time()
    try:
        run = subprocess.run([voice.python(), str(N.VIDEOS / "pipeline" / "kokoro_voice.py"), "--jobs", str(listing)])
    finally:
        listing.unlink(missing_ok=True)
    if run.returncode:
        raise SystemExit(f"pipeline/kokoro_voice.py stopped (exit {run.returncode}): nothing is spoken on the CPU")
    log(f"[kokoro] {len(jobs)} scene(s) spoken in {time.time() - t:.0f}s")


def hear_scene(ear, lex: N.Lexicon, items: list[N.Sentence], wav: Path, doc: dict) -> dict:
    """A scene heard whole and compared with its captions; each sentence's pace from its timings."""
    heard = ear.hear(str(wav))
    rate, diffs = H.compare(" ".join(H.expected(x.written, lex) for x in items), heard)
    if diffs:  # heard as the voice was told to say it: right too
        rate2, diffs2 = H.compare(" ".join(plain(x.spoken) for x in items), heard)
        if not diffs2:
            rate, diffs = rate2, diffs2
    starts, ends = P.timings(items, doc)
    paces = []
    for k, (x, a, b) in enumerate(zip(items, starts, ends), 1):
        if x.words >= 4 and b > a:
            r = syllables(plain(x.spoken)) / (b - a)
            if r < SLOW or r > FAST:
                paces.append(f"sentence {k}: {r:.2f} syllables/s")
    differs = doc.get("spoken") not in (None, P.scene_text(items))
    return {"heard": heard, "wer": round(rate, 3), "diffs": diffs, "pace": "; ".join(paces), "ok": not diffs,
            "seconds": doc.get("seconds"), "sentences": [{"n": k, "start": round(a, 2), "end": round(b, 2)}
                                                         for k, (a, b) in enumerate(zip(starts, ends), 1)],
            "spoken_otherwise": differs, "wav": str(wav)}


def kept_report(out: Path, report: list[dict], slugs: set[str]) -> list[dict]:
    """The sweep report kept across sweeps: this sweep's rows replace what an earlier one said of the same scripts'
    scenes; rows of other scripts stay (each video's sweep is its own, one at a time under the GPU lock). A scene two
    scripts share is one row, its `where` naming both."""
    try:
        old = json.loads(out.read_text())
    except (OSError, ValueError):
        old = []
    rows: dict[str, dict] = {}
    for r in old if isinstance(old, list) else []:
        where = [w for w in r.get("where", []) if w.rsplit(" ", 1)[0] not in slugs]
        if where and r.get("wav"):
            rows[r["wav"]] = {**r, "where": where}
    for r in report:
        before = rows.get(r["wav"], {}).get("where", [])
        rows[r["wav"]] = {**r, "where": r["where"] + [w for w in before if w not in r["where"]]}
    return list(rows.values())


def kokoro_sweep(a, voice: N.Voice, log):
    """Every scene of the scripts spoken whole (those not spoken yet), then heard (see the docstring)."""
    scenes: dict[str, dict] = {}
    slugs: set[str] = set()
    for p in a.scripts:
        sc = S.parse(p)
        slugs.add(sc.slug)
        lex = N.Lexicon(engine=voice.engine)
        for scene in sc.scenes:
            items = P.scene_sentences(scene.narration, voice, lex)
            if not items:
                continue
            wav, js = P.scene_files(items, voice)
            r = scenes.setdefault(str(wav), {"where": [], "items": items, "wav": wav, "json": js,
                                             "text": scene.narration})
            r["where"].append(f"{sc.slug} {scene.n}")
    jobs = [{"text": r["text"], "voice": voice.voice, "speed": voice.speed, "seed": voice.seed, "out": str(r["wav"]),
             "times": str(r["json"])} for r in scenes.values() if not (r["wav"].exists() and r["json"].exists())]
    log(f"{len(scenes)} scenes: {len(scenes) - len(jobs)} spoken already, {len(jobs)} to speak "
        f"(kokoro {voice.voice}, speed {voice.speed:g})")
    G.take("exclusive", f"sweep.py: Kokoro {voice.voice}, then Whisper {a.whisper}", log=log)
    kokoro_say(jobs, voice, log)
    ear = H.Ear(a.whisper)
    log(f"[ear] whisper {a.whisper} on {ear.device}")
    lex = N.Lexicon(engine=voice.engine)
    report, left, odd = [], [], []
    for r in scenes.values():
        got = hear_scene(ear, lex, r["items"], r["wav"], json.loads(r["json"].read_text()))
        report.append({"where": r["where"], "written": [x.written for x in r["items"]],
                       "spoken": P.scene_text(r["items"]), **got})
        if not got["ok"]:
            left.append(report[-1])
        if got["pace"]:
            odd.append(report[-1])
        if got["spoken_otherwise"]:
            log(f"{', '.join(r['where'])}: the module spoke this scene otherwise than the build parses it "
                "(see pace.scene_sentences)")
    out = N.VIDEOS / "out" / f"sweep-{voice.tag}.json"
    tmp = out.with_name(f".{out.name}.{os.getpid()}")
    tmp.write_text(json.dumps(kept_report(out, report, slugs), indent=2, ensure_ascii=False))
    tmp.replace(out)
    log(f"{len(report)} scenes: {len(left)} heard wrong, {len(odd)} with a sentence at an odd pace; report {out} "
        f"(other scripts' rows kept)")
    for r in left:
        log(f"{', '.join(r['where'])}: heard: {r['heard']}\n   {say_diffs(r)}")
    for r in odd:
        log(f"{', '.join(r['where'])}: {r['pace']}")


def kokoro_tries(a, voice: N.Voice, log):
    """--try with Kokoro: each text spoken exactly as written (no lexicon), heard, and compared with --ref. A try may
    end with spoken forms to give it, as lexicon.toml's [say.kokoro] would: "TEXT|WORD=FORM|WORD=FORM" (the inline
    phonemes, [Collab's](/kˈOlæbz/), go there: in the text itself they are read as a script's brackets)."""
    rows = []
    P.SCENES.joinpath("try").mkdir(parents=True, exist_ok=True)
    for i, t in enumerate(a.tries, 1):
        text, *says = t.split("|")
        stem = P.SCENES / "try" / f"{voice.tag}-{voice.key(t)}"
        lexicon = "none"
        if says:
            lexicon = f"{stem}.toml"
            Path(lexicon).write_text("[say.kokoro]\n" + "".join(
                f"{json.dumps(k.strip(), ensure_ascii=False)} = {json.dumps(v.strip(), ensure_ascii=False)}\n"
                for k, v in (x.split("=", 1) for x in says)))
        rows.append((i, t, text, lexicon, Path(f"{stem}.wav"), Path(f"{stem}.json")))
    G.take("exclusive", f"sweep.py --try: Kokoro {voice.voice}, then Whisper {a.whisper}", log=log)
    kokoro_say([{"text": text, "voice": voice.voice, "speed": voice.speed, "seed": voice.seed, "out": str(w),
                 "times": str(j), "lexicon": lx} for _, _, text, lx, w, j in rows if not (w.exists() and j.exists())],
               voice, log)
    ear = H.Ear(a.whisper)
    for i, t, text, _, w, j in rows:
        heard = ear.hear(str(w))
        rate, diffs = H.compare(a.ref or plain(text), heard)
        verdict = "ok" if not diffs else "; ".join(f"{x!r} -> {y!r}" for x, y in diffs)
        print(f"try {i} {t!r}: {verdict}: {heard} ({json.loads(j.read_text()).get('seconds')}s)", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scripts", nargs="*")
    ap.add_argument("--voice", default="", help="engine[:voice[:exaggeration[:cfg]]]; default: the narrator "
                    "(kokoro:af_heart)")
    ap.add_argument("--try", dest="tries", action="append", default=[])
    ap.add_argument("--ref", default="")
    ap.add_argument("--seeds", default="", help="--try only: the seeds to speak each try with")
    ap.add_argument("--retake", type=int, default=6, help="re-takes for a sentence heard wrong (0: none)")
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--whisper", default="medium.en")
    a = ap.parse_args()
    voice = N.Voice.parse(a.voice)
    lex = N.Lexicon(engine=voice.engine)
    cache = N.VIDEOS / "out" / "tts-cache"
    log = lambda m: print(m, flush=True)  # noqa: E731

    if voice.engine == "kokoro":
        return kokoro_tries(a, voice, log) if a.tries else kokoro_sweep(a, voice, log)
    if a.tries:
        seeds = [int(x) for x in a.seeds.split(",")] if a.seeds else [voice.seed]
        rows = [(f"try {i} seed {sd} {t!r}", sd, N.Sentence(written=a.ref or t, spoken=t, pause=0,
                                                             words=N.count_words(a.ref or t)))
                for i, t in enumerate(a.tries, 1) for sd in seeds]
        for _, sd, s in rows:
            s.extra["take"] = sd
        N.synthesize([s for _, _, s in rows], voice, cache, log=log, workers=a.workers)
        ear = H.Ear(a.whisper)
        for where, _, s in rows:
            r = check(ear, lex, s)
            print(f"{where}: {'ok' if r['ok'] else say_diffs(r)}: {r['heard']} ({r['seconds']}s)", flush=True)
        return

    rows = {}  # spoken -> {"where": [...], "sentence": Sentence}
    for p in a.scripts:
        sc = S.parse(p)
        for scene in sc.scenes:
            for k, s in enumerate(N.sentences(scene.narration, lex), 1):
                rows.setdefault(s.spoken, {"where": [], "sentence": s})["where"].append(f"{sc.slug} {scene.n}.{k}")
    items = [r["sentence"] for r in rows.values()]
    t = time.time()
    N.synthesize(items, voice, cache, log=log, workers=a.workers)
    log(f"{len(items)} sentences spoken (or cached) in {time.time() - t:.0f}s")
    ear = H.Ear(a.whisper)
    log(f"[ear] whisper {a.whisper} on {ear.device}")
    for r in rows.values():
        r["first"] = r["best"] = check(ear, lex, r["sentence"])
        r["tried"] = [r["first"]["seed"]]
    for rnd, seed in enumerate(SEEDS[:a.retake], 1):
        bad = [r for r in rows.values() if not r["best"]["ok"]]
        if not bad:
            break
        log(f"re-take {rnd}: {len(bad)} sentence(s), seed {seed}")
        again = []
        for r in bad:
            s = copy.deepcopy(r["sentence"])
            s.extra = {}
            again.append((r, s))
        tried = {s.spoken: seed for _, s in again}
        N.synthesize([s for _, s in again], voice, cache, log=log, workers=a.workers, seeds=tried)
        for r, s in again:
            got = check(ear, lex, s)
            r["tried"].append(seed)
            if got["ok"] or (got["wer"], bool(got["pace"])) < (r["best"]["wer"], bool(r["best"]["pace"])):
                r["best"] = got
                r["sentence"] = s
            log(f"   {r['where'][0]} seed {seed}: {'ok' if got['ok'] else say_diffs(got)}")
    kept = N.takes(voice.tag)
    for spoken, r in rows.items():
        seed = r["best"]["seed"]
        if voice.engine == "chatterbox" and seed != voice.seed and kept.get(spoken) != seed:
            N.keep_take(voice.tag, spoken, seed)
    report, left = [], []
    for spoken, r in rows.items():
        s = r["sentence"]
        report.append({"where": r["where"], "written": s.written, "spoken": spoken, "first": r["first"],
                       "kept": r["best"], "tried": r["tried"]})
        if not r["best"]["ok"]:
            left.append(r)
    out = N.VIDEOS / "out" / f"sweep-{voice.tag}.json"
    out.write_text(json.dumps(report, indent=2))
    first_bad = sum(1 for r in rows.values() if not r["first"]["ok"])
    log(f"{len(rows)} sentences: {first_bad} heard wrong on the first take, {len(left)} still after re-takes; "
        f"report {out}")
    for r in left:
        log(f"{', '.join(r['where'])}: {r['sentence'].written}\n   heard: {r['best']['heard']}\n   {say_diffs(r['best'])}")


if __name__ == "__main__":
    main()
