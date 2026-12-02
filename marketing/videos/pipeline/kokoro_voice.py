"""Kokoro-82M on the GPU: a whole scene spoken in one generation, timed by Kokoro's own token timestamps.

Run by the Kokoro venv's Python (torch built for CUDA), never the video venv's:

    ~/.cache/practicehub-video/kokoro-cuda-venv/bin/python pipeline/kokoro_voice.py \\
        --text-file scene.txt --voice af_heart --speed 1.0 --out scene.wav --times scene.json
    ~/.cache/practicehub-video/kokoro-cuda-venv/bin/python pipeline/kokoro_voice.py --jobs jobs.json

- The text is a scene's narration as the script writes it, [spoken forms] included. It is split into sentences as
  tools/sentences.py counts them (narration.sentences), each given the lexicon's Kokoro form, and the sentences are
  spoken together in one generation, "..." kept as written (Kokoro pauses there).
- --out gets the sound (24 kHz mono WAV). --times (default: the out path plus ".json") gets what was asked and how: the
  text, the text spoken, voice, speed, seed, model revision, versions and `key`, a hash of all of them for a cache to
  key on. It also
  gets each sentence's start and end (n = 1, 2, ... as tools/sentences.py numbers them) and each word's, in seconds
  from the start of the sound, from Kokoro's token timestamps.
- --jobs takes a list of {"text" or "text_file", "voice", "speed", "out", "times"} (and optionally "seed", default
  0, and "lexicon") and loads the model once. Kokoro's decoder draws noise, so each generation is seeded: one key, one
  sound. A job whose sound and times already hold its key is skipped before the model loads.
- CUDA only: it stops if torch has no CUDA or the model is not on the GPU, and never falls back to the CPU.
- It holds the GPU lock exclusively until it ends, as a sweep does (pipeline/gpu.py), unless a process that started it
  holds it already. The model and voices come from the local Hugging Face cache (HF_HUB_OFFLINE=1): nothing is
  downloaded.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import warnings
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TQDM_DISABLE", "1")
warnings.filterwarnings("ignore", message=r".*(dropout option adds dropout|weight_norm|torch\.jit\.script).*")
VIDEOS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(VIDEOS))
from pipeline import gpu as G  # noqa: E402
from pipeline import narration as N  # noqa: E402

REPO = "hexgrad/Kokoro-82M"
RATE = 24000
WORD = re.compile(r"\w")


def fail(why: str):
    raise SystemExit(f"kokoro_voice: {why}")


def lock_held_above() -> bool:
    """True when a process that started this one holds the GPU lock exclusively (a sweep running this as a child)."""
    pid = os.getppid()
    while pid > 1:
        try:
            if "GPU exclusive" in (G.HOLDERS / str(pid)).read_text():
                return True
        except OSError:
            pass
        try:
            pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, IndexError, ValueError):
            return False
    return False


def settings(voice: str, speed: float, seed: int, _cache: dict = {}) -> dict:
    """What, besides the text, decides the sound: read without loading the model, so cached jobs cost nothing."""
    from importlib.metadata import version
    from huggingface_hub import hf_hub_download
    if voice not in _cache:
        _cache[voice] = {
            "engine": "kokoro", "model": REPO, "revision": Path(hf_hub_download(REPO, "config.json")).parent.name,
            "voice": voice,
            "voice_sha256": hashlib.sha256(Path(hf_hub_download(REPO, f"voices/{voice}.pt")).read_bytes()).hexdigest(),
            "kokoro": version("kokoro"), "misaki": version("misaki"), "torch": version("torch"), "device": "cuda",
            "split": "none (one generation)"}
    return {**_cache[voice], "speed": speed, "seed": seed}


class Voice:
    """The model, loaded once on the GPU, and a G2P pipeline for each language a voice needs."""

    def __init__(self, log=print):
        t = time.time()
        import torch
        if not torch.cuda.is_available():
            fail(f"torch {torch.__version__} in {sys.executable} has no CUDA: Kokoro runs on the GPU only, "
                 "never the CPU (use ~/.cache/practicehub-video/kokoro-cuda-venv)")
        from kokoro import KModel
        self.torch = torch
        self.model = KModel(repo_id=REPO).to("cuda").eval()
        where = self.model.device
        if where.type != "cuda":
            fail(f"the model is on {where}, not the GPU")
        torch.cuda.synchronize()
        self.load_seconds = time.time() - t
        self.gpu, self.cuda = torch.cuda.get_device_name(0), torch.version.cuda
        self.pipes: dict = {}
        log(f"[kokoro] on {where} ({self.gpu}), torch {torch.__version__}, model loaded in {self.load_seconds:.1f}s")

    def pipe(self, voice: str):
        """The G2P pipeline for the voice's language, made (spaCy, the voice, CUDA's first kernels) on first use and
        counted in load_seconds, so a job's gpu_seconds is its generation alone."""
        from kokoro import KPipeline
        lang = voice[0]
        if (lang, voice) not in self.pipes:
            t = time.time()
            if lang not in self.pipes:
                self.pipes[lang] = KPipeline(lang_code=lang, repo_id=REPO, model=self.model)
            for _ in self.pipes[lang]("Ready.", voice=voice):  # warm-up
                pass
            self.torch.cuda.synchronize()
            self.pipes[(lang, voice)] = True
            self.load_seconds += time.time() - t
        return self.pipes[lang]

    def say(self, spoken: str, voice: str, speed: float, seed: int):
        """[(start in the sound, KPipeline.Result)], the sound, and the GPU seconds it took. The decoder draws noise
        (its sine phases and breath), so the seed makes one key one sound."""
        import numpy as np
        pipe, torch = self.pipe(voice), self.torch
        torch.manual_seed(seed)
        torch.cuda.synchronize()
        t = time.time()
        pieces, at, audio = [], 0.0, []
        for r in pipe(spoken, voice=voice, speed=speed, split_pattern=None):  # one generation (Kokoro splits only
            if r.audio is None:                                                # past 510 phonemes, at punctuation)
                continue
            a = r.audio.detach().cpu().numpy().astype(np.float32)
            pieces.append((at, r))
            audio.append(a)
            at += len(a) / RATE
        torch.cuda.synchronize()
        return pieces, (np.concatenate(audio) if audio else np.zeros(0, np.float32)), time.time() - t


def prepare(text: str, lexicon: str | None):
    """The sentences as tools/sentences.py counts them, the text Kokoro is given, and each sentence's span in it."""
    lex = N.Lexicon(path=Path(lexicon or N.VIDEOS / "lexicon.toml"), engine="kokoro")
    if lexicon == "none":  # the text exactly as written (pronunciation checks)
        lex.say, lex.patterns = {}, []
    items = N.sentences(text, lex)
    spans, parts, pos = [], [], 0
    for s in items:
        pos += 1 if parts else 0
        spans.append((pos, pos + len(s.spoken)))
        parts.append(s.spoken)
        pos += len(s.spoken)
    return items, " ".join(parts), spans


def timeline(pieces, spoken: str, spans):
    """Each word's times (Kokoro's token timestamps, offset by its piece's place in the sound) and its sentence."""
    words, cursor = [], 0
    for at, r in pieces:
        for tk in r.tokens or []:
            if not WORD.search(tk.text or ""):
                continue
            k = spoken.find(tk.text, cursor)
            if k >= 0:
                cursor = k + len(tk.text)
            n = next((i for i, (a, b) in enumerate(spans, 1) if a <= max(cursor - 1, 0) < b), len(spans))
            if tk.start_ts is None or tk.end_ts is None:
                continue
            words.append({"word": tk.text, "start": round(at + tk.start_ts, 3), "end": round(at + tk.end_ts, 3),
                          "sentence": n, "phonemes": tk.phonemes})
    return words


def plan(job: dict) -> dict | None:
    """The job made ready to speak, with its key; None when its sound and times hold that key already."""
    text = job["text"] if "text" in job else Path(job["text_file"]).read_text()
    out = job["out"]
    times = job.get("times") or out + ".json"
    items, spoken, spans = prepare(text, job.get("lexicon"))
    if not items:
        fail(f"{out}: no sentence to speak")
    asked = {"text": text, "spoken": spoken,
             **settings(job.get("voice", "af_heart"), float(job.get("speed", 1.0)), int(job.get("seed", 0)))}
    key = hashlib.sha256(json.dumps(asked, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if os.path.exists(out) and os.path.exists(times):
        try:
            if json.loads(Path(times).read_text()).get("key") == key:
                return None
        except (OSError, ValueError):
            pass
    return {"out": out, "times": times, "items": items, "spans": spans, "asked": asked, "key": key}


def speak(v: Voice, p: dict, log=print):
    asked = p["asked"]
    pieces, audio, took = v.say(asked["spoken"], asked["voice"], asked["speed"], asked["seed"])
    words = timeline(pieces, asked["spoken"], p["spans"])
    sents = []
    for n, s in enumerate(p["items"], 1):
        mine = [w for w in words if w["sentence"] == n]
        sents.append({"n": n, "written": s.written, "spoken": s.spoken, "words": s.words,
                      "start": mine[0]["start"] if mine else None, "end": mine[-1]["end"] if mine else None})
    seconds = len(audio) / RATE
    doc = {"key": p["key"], **asked, "gpu": v.gpu, "cuda": v.cuda, "seconds": round(seconds, 3), "rate": RATE,
           "gpu_seconds": round(took, 3), "load_seconds": round(v.load_seconds, 3),
           "pieces": [{"start": round(at, 3), "text": r.graphemes, "phonemes": r.phonemes} for at, r in pieces],
           "sentences": sents, "words": words}
    import soundfile as sf
    out, times = p["out"], p["times"]
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    sf.write(out + ".part.wav", audio, RATE)
    os.replace(out + ".part.wav", out)
    Path(times).parent.mkdir(parents=True, exist_ok=True)
    Path(times + ".part").write_text(json.dumps(doc, indent=1, ensure_ascii=False))
    os.replace(times + ".part", times)
    missing = [s["n"] for s in sents if s["start"] is None]
    log(f"[kokoro] {out}: {seconds:.1f}s in {took:.2f}s on the GPU, {len(sents)} sentence(s), "
        f"{len(pieces)} piece(s)" + (f"; no timestamps for sentence(s) {missing}" if missing else ""))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    how = ap.add_mutually_exclusive_group(required=True)
    how.add_argument("--text-file", help="a scene's narration, as the script writes it")
    how.add_argument("--jobs", help='a JSON list of {"text" or "text_file", "voice", "speed", "out", "times"}, '
                     'each optionally with "seed" and "lexicon"')
    ap.add_argument("--voice", default="af_heart")
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--seed", type=int, default=0, help="the decoder's noise (default 0)")
    ap.add_argument("--out", help="the sound (with --text-file)")
    ap.add_argument("--times", help="the times and what was asked (default: <out>.json)")
    ap.add_argument("--lexicon", help='default: lexicon.toml beside the scripts; "none" for the text as written')
    a = ap.parse_args()
    if a.text_file:
        if not a.out:
            ap.error("--text-file needs --out")
        jobs = [{"text_file": a.text_file, "voice": a.voice, "speed": a.speed, "seed": a.seed, "out": a.out,
                 "times": a.times, "lexicon": a.lexicon}]
    else:
        jobs = json.loads(Path(a.jobs).read_text())
    todo = [p for p in map(plan, jobs) if p]
    print(f"[kokoro] {len(jobs)} job(s), {len(jobs) - len(todo)} spoken already", flush=True)
    if not todo:
        return
    if not lock_held_above():
        G.take("exclusive", f"kokoro_voice ({len(todo)} job(s))")
    v = Voice()
    for i, p in enumerate(todo, 1):
        print(f"[kokoro] {i}/{len(todo)}", end=" ", flush=True)
        speak(v, p)


if __name__ == "__main__":
    sys.exit(main())
