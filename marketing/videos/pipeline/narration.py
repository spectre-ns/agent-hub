"""Narration: from a scene's words to timed speech.

- The script's words are split into sentences. Each sentence is spoken on its own, so the voice starts every one
  fresh, and the gaps between them are ours to set: about 250 ms after a sentence, about 600 ms at an ellipsis or a
  paragraph break.
- The voice gets the spoken form (the lexicon, and any [spoken form] the script gives after a word); the captions get
  the written form.
- Each clip is trimmed of the engine's own leading and trailing silence, so the gaps are what we chose.
- Clips are cached by engine, voice, settings, seed, device, torch build and text: changing one sentence re-speaks
  only that sentence.
- Loudness is set at the end, on the whole track, with ffmpeg's loudnorm (two passes, about -16 LUFS).
"""
from __future__ import annotations

import atexit
import functools
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
VIDEOS = HERE.parent
TOOLS = Path.home() / ".cache" / "practicehub-video"  # the engines' venvs: big, so on disk, never in the repo or /tmp
RATE = 24000  # both engines speak at 24 kHz; the track is resampled to 48 kHz when it is muxed
PAUSE_SENTENCE = 0.25
PAUSE_LONG = 0.60
MAX_WPS = 2.5


@dataclass
class Sentence:
    written: str  # as captioned
    spoken: str  # as fed to the voice
    pause: float  # seconds of quiet after it
    words: int
    wav: str = ""
    seconds: float = 0.0
    extra: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------------------------- the lexicon
class Lexicon:
    def __init__(self, path: Path = VIDEOS / "lexicon.toml", engine: str = "kokoro"):
        data = tomllib.loads(path.read_text()) if path.exists() else {}
        say = {k: v for k, v in data.get("say", {}).items() if isinstance(v, str)}
        say.update(data.get("say", {}).get(engine, {}))
        for k, v in list(say.items()):  # "complaint agent" also respells "Complaint agent" at a sentence's start
            if k[:1].islower() and k[:1].upper() + k[1:] not in say:
                say[k[:1].upper() + k[1:]] = v[:1].upper() + v[1:]
        self.say = dict(sorted(say.items(), key=lambda kv: -len(kv[0])))
        self.patterns = [(re.compile(p), r) for p, r in data.get("patterns", {}).items()]
        self.engine = engine

    def learn(self, written: str, spoken: str):
        """A [spoken form] the script gave: used wherever the written form comes again, unless the lexicon has it."""
        if written not in self.say:
            self.say[written] = respell(spoken)
            self.say = dict(sorted(self.say.items(), key=lambda kv: -len(kv[0])))

    def speak(self, text: str) -> str:
        out, i = [], 0
        keys = list(self.say)
        if keys:
            rx = re.compile(r"(?<![\w-])(" + "|".join(re.escape(k) for k in keys) + r")(?![\w-])")
            for m in rx.finditer(text):
                out.append(text[i:m.start()])
                out.append(self.say[m.group(1)])
                i = m.end()
        out.append(text[i:])
        text = "".join(out)
        for rx, rep in self.patterns:
            text = rx.sub(rep, text)
        return text


def respell(spoken: str) -> str:
    """FORMAT.md's spoken notation for the voice: spelt letters (I-S-O) become "I. S. O.", syllables (KAP-uh) join."""
    def letters(m):
        return " ".join(ch + "." for ch in m.group(0).split("-"))
    s = re.sub(r"\b(?:[A-Z]-){1,}[A-Z]\b", letters, spoken)
    s = re.sub(r"\b([A-Z]{2,})-([a-z]+)\b", lambda m: (m.group(1) + m.group(2)).lower(), s)  # KAP-uh -> kapuh
    return s


BRACKET = re.compile(r"(\S+(?: \S+){0,2}?) \[([^\]\[]+)\]")


def split_forms(text: str, lex: Lexicon) -> tuple[str, str]:
    """(written, spoken) for one stretch of narration. "CAPA [KAP-uh]" is captioned CAPA and said KAP-uh."""
    spoken_parts, written_parts, i = [], [], 0
    for m in re.finditer(r"\[([^\]\[]+)\]", text):
        # the written form is the phrase the bracket follows: the longest of its last 1..4 words the lexicon knows,
        # otherwise the last word
        before = text[i:m.start()].rstrip()
        words = before.split(" ")
        cut = 1
        for n in range(min(4, len(words)), 0, -1):
            if " ".join(words[-n:]) in lex.say:
                cut = n
                break
        else:
            for n in range(min(4, len(words)), 0, -1):  # "21 CFR 820": digits and capitals belong together,
                phrase = words[-n:]  # but not a capitalised word ("Take REQ-2": only REQ-2)
                if all(re.fullmatch(r"[\dA-Z][\dA-Z./%-]*", w) for w in phrase):
                    cut = n
                    break
        head, phrase = " ".join(words[:-cut]), " ".join(words[-cut:])
        phrase = phrase.strip(".,;:")
        lex.learn(phrase, m.group(1))
        written_parts.append(before)
        # the lexicon's form is tuned for this voice; the script's bracket is the fallback for a word it lacks
        spoken_parts.append(lex.speak(head) + (" " if head else "") + lex.say.get(phrase, respell(m.group(1))))
        i = m.end()
    tail = text[i:]
    written_parts.append(tail)
    spoken_parts.append(lex.speak(tail))
    written = re.sub(r"\s+", " ", "".join(written_parts)).strip()
    spoken = re.sub(r"\s+", " ", "".join(spoken_parts)).strip()
    return written, spoken


# ---------------------------------------------------------------------------------------------- sentences
END = re.compile(r"(\.\.\.|…|[.!?])([\"'”’)]*)(\s+|$)")


def sentences(narration: str, lex: Lexicon) -> list[Sentence]:
    """Split narration into spoken sentences with the pause after each."""
    narration = narration.replace("…", "...").strip().strip('"“”').strip()
    out: list[Sentence] = []
    for para in [p for p in re.split(r"\n\s*\n|\n", narration) if p.strip()]:
        start = 0
        para = para.strip()
        pieces = []
        for m in END.finditer(para):
            end = m.end(2)
            if m.group(1) == "." and re.search(r"\b(?:[A-Z]|e\.g|i\.e|Mr|Ms|Dr|St|vs|No)$", para[start:m.start()]):
                continue  # an initial or an abbreviation, not a sentence end
            pieces.append((para[start:end].strip(), m.group(1) in ("...",)))
            start = m.end()
        if para[start:].strip():
            pieces.append((para[start:].strip(), False))
        for k, (text, ellipsis) in enumerate(pieces):
            if not text:
                continue
            if not re.search(r"\w", text):  # an ellipsis on its own, between sentences: a long pause, not a clip
                if out:
                    out[-1].pause = PAUSE_LONG
                continue
            written, spoken = split_forms(text, lex)
            last = k == len(pieces) - 1
            pause = PAUSE_LONG if (ellipsis or last) else PAUSE_SENTENCE
            out.append(Sentence(written=written, spoken=spoken, pause=pause, words=count_words(written)))
    if out:
        out[-1].pause = 0.0
    return out


def count_words(text: str) -> int:
    return len(re.findall(r"[\w'’%-]+", text.replace("...", " ")))


# ---------------------------------------------------------------------------------------------- the voice
@dataclass
class Voice:
    engine: str = "kokoro"  # kokoro | chatterbox
    voice: str = "af_heart"  # a Kokoro voice, or for Chatterbox "default" or a reference clip
    speed: float = 1.0
    exaggeration: float = 0.5  # Chatterbox only: how expressive
    cfg: float = 0.5  # Chatterbox only: pacing guidance; lower is slower and calmer
    seed: int = 7
    # Chatterbox speaks on the GPU only: a worker that can't use it stops, with no CPU fallback. A take on another
    # device is not the same take (the random streams differ), so the device stays in a clip's key.
    device: str = "cuda"

    @property
    def tag(self) -> str:
        """The clips' prefix in the cache, and the voice's table in takes.toml: chatterbox-cuda, kokoro."""
        return f"{self.engine}-{self.device}" if self.engine == "chatterbox" else self.engine

    @classmethod
    def parse(cls, spec: str) -> "Voice":
        """"chatterbox", "kokoro:af_heart", "chatterbox:default:0.45:0.3" (engine, voice, exaggeration, cfg)."""
        if not spec:
            return NARRATOR
        engine, *rest = spec.split(":")
        if engine == "kokoro":
            return cls("kokoro", rest[0] if rest else NARRATOR.voice, speed=NARRATOR.speed, seed=NARRATOR.seed)
        base = next((v for v in (NARRATOR, CALM) if v.engine == engine), cls(engine, "default"))
        return cls(engine, rest[0] if rest else base.voice,
                   exaggeration=float(rest[1]) if len(rest) > 1 else base.exaggeration,
                   cfg=float(rest[2]) if len(rest) > 2 else base.cfg)

    def key(self, text: str, seed: int | None = None) -> str:
        seed = self.seed if seed is None else seed
        parts = [self.engine, self.voice, self.speed, self.exaggeration, self.cfg, seed, text]
        if self.engine == "chatterbox":
            parts += [self.device, self.build]
        blob = json.dumps(parts)
        return hashlib.sha256(blob.encode()).hexdigest()[:20]

    @property
    def build(self) -> str:
        """Chatterbox: the torch its venv runs (2.15.0+cu132). Another torch is another take, so it is in the key."""
        return torch_build(self.python()) if self.engine == "chatterbox" else ""

    def python(self) -> str:
        """The engine's own venv, each with a torch for CUDA (narration is spoken on the GPU only):
        VIDEO_KOKORO_PYTHON or VIDEO_CHATTERBOX_PYTHON, else ~/.cache/practicehub-video/kokoro-cuda-venv or
        chatterbox-cuda-venv. README.md has the recipe."""
        env = {"kokoro": "VIDEO_KOKORO_PYTHON", "chatterbox": "VIDEO_CHATTERBOX_PYTHON"}[self.engine]
        if os.environ.get(env):
            return os.environ[env]
        venv = TOOLS / f"{self.engine}-cuda-venv"
        if (venv / "bin" / "python").exists():
            return str(venv / "bin" / "python")
        raise SystemExit(f"no {self.engine} venv at {venv}: see marketing/videos/README.md")


@functools.cache
def torch_build(python: str) -> str:
    """The torch version a venv's python runs, read from its files (no import: that takes seconds)."""
    venv = Path(python).parent.parent
    for f in sorted(venv.glob("lib/python*/site-packages/torch/version.py")):
        if m := re.search(r"__version__\s*=\s*['\"]([^'\"]+)", f.read_text()):
            return m.group(1)
    return "unknown"


# The series' narrator, chosen by ear from the voice lab (out/voice-lab, sample D-kokoro-af_heart): Kokoro-82M's
# af_heart at its own speed, a whole scene in one generation (pace.py, pipeline/kokoro_voice.py), seeded as that
# module seeds by default (0: its decoder draws noise, so one seed makes one sound). Kokoro and its voices are
# Apache-2.0.
NARRATOR = Voice("kokoro", "af_heart", speed=1.0, seed=0)
# The pilot's voice, sentence by sentence (--live, and --voice chatterbox): Chatterbox's own voice, a little calmer
# than its default (exaggeration 0.45) and slower-paced (cfg 0.3). Chatterbox is MIT-licensed; every clip it makes
# carries Resemble AI's inaudible Perth watermark.
CALM = Voice("chatterbox", "default", exaggeration=0.45, cfg=0.3)


TAKES = VIDEOS / "takes.toml"


def takes(engine: str, path: Path = TAKES) -> dict[str, int]:
    """The sentences spoken again because a take was heard wrong: {spoken text: the seed of the take kept}."""
    if not path.exists():
        return {}
    return {k: int(v) for k, v in tomllib.loads(path.read_text()).get(engine, {}).items()}


def keep_take(engine: str, spoken: str, seed: int, path: Path = TAKES) -> None:
    """Record the take kept for a sentence (the file is rewritten whole, sorted, so it diffs cleanly)."""
    data = tomllib.loads(path.read_text()) if path.exists() else {}
    data.setdefault(engine, {})[spoken] = seed
    head = ("# Sentences the narrator says on another take: the first was heard wrong (sweep.py), so the voice says it\n"
            "# again with another seed. Keyed by the text fed to the voice. A sentence not here is the voice's first\n"
            "# take (its seed is the voice's, narration.CALM's for Chatterbox).\n")
    body = ""
    for eng in sorted(data):
        body += f"\n[{eng}]\n" + "".join(f"{json.dumps(k, ensure_ascii=False)} = {v}\n"
                                         for k, v in sorted(data[eng].items()))
    path.write_text(head + body)


def clip_path(s: Sentence, voice: Voice, cache: Path, kept: dict[str, int], seeds: dict[str, int] | None = None) -> str:
    """Where a sentence's clip is cached. Its seed: its own extra["take"], else `seeds`, else takes.toml (`kept`),
    else the voice's."""
    seed = s.extra.get("take", (seeds or {}).get(s.spoken, kept.get(s.spoken, voice.seed)))
    s.extra["seed"] = seed
    return str(cache / f"{voice.tag}-{voice.key(s.spoken, seed)}.wav")


def guess_seconds(s: Sentence) -> float:
    """A sentence not yet spoken, timed for a rehearsal: its words at MAX_WPS, and a little for the voice's start."""
    return s.words / MAX_WPS + 0.3


def lengths(items: list[Sentence], voice: Voice, cache: Path, seeds: dict[str, int] | None = None) -> list[Sentence]:
    """Each sentence as the cache has it, without speaking (no engine, no GPU): a cached one gets its .wav and its
    clip's .seconds; one not cached gets no .wav and guess_seconds(). Returns the ones not cached."""
    kept = takes(voice.tag) if voice.engine == "chatterbox" else {}
    missing = []
    for s in items:
        path = clip_path(s, voice, cache, kept, seeds)
        if os.path.exists(path):
            s.wav, s.seconds = path, sf.info(path).duration
        else:
            s.wav, s.seconds = "", guess_seconds(s)
            missing.append(s)
    return missing


class Speaker:
    """One engine process kept alive (speech_worker.py --serve): the model loads once, then speaks each batch it is
    sent. synthesize() keeps its speakers for the life of the process, so a sweep loads Chatterbox once for its first
    pass, every re-take round and every script on its command line."""

    def __init__(self, voice: Voice, threads: int):
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
        env.setdefault("HF_HUB_OFFLINE", "1")  # weights are downloaded once; a render never reaches the network
        env["VIDEO_TTS_THREADS"] = str(threads)
        cmd = [voice.python(), str(HERE / "speech_worker.py"), "--engine", voice.engine, "--voice", voice.voice,
               "--speed", str(voice.speed), "--exaggeration", str(voice.exaggeration), "--cfg", str(voice.cfg),
               "--seed", str(voice.seed), "--device", voice.device, "--serve"]
        self.tail: list[str] = []  # its last lines, for the error when it stops
        self.p = subprocess.Popen(cmd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, bufsize=1)

    def alive(self) -> bool:
        return self.p.poll() is None

    def speak(self, jobs: list[dict], jobfile: Path, log=print, name: str = "") -> None:
        """Speak these jobs; back when every clip is written. They go by file (a line on its input names it), and its
        output is read as it comes, so neither pipe fills."""
        jobfile.write_text(json.dumps(jobs))
        try:
            self.p.stdin.write(f"{jobfile}\n")
            self.p.stdin.flush()
            for line in self.p.stdout:
                self.tail = (self.tail + [line])[-40:]
                if line.startswith("[done]"):
                    return
                if line.startswith("[tts]"):
                    log(f"{name}{line.rstrip()}")
        except BrokenPipeError:
            pass
        finally:
            jobfile.unlink(missing_ok=True)
        raise RuntimeError(f"speech worker stopped (exit {self.p.wait()}):\n" + "".join(self.tail)[-3000:])

    def close(self) -> None:
        if self.alive():
            self.p.stdin.close()  # the end of its input: it stops by itself
            try:
                self.p.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.p.kill()


_SPEAKERS: dict[tuple, list[Speaker]] = {}  # each voice's engine processes, kept until this process ends


def speakers(voice: Voice, n: int) -> list[Speaker]:
    """`n` live speakers for this voice, started if they aren't running yet, each with its share of
    VIDEO_TTS_THREADS."""
    key = (voice.python(), voice.engine, voice.voice, voice.speed, voice.exaggeration, voice.cfg, voice.seed,
           voice.device)
    if not _SPEAKERS:
        atexit.register(close_speakers)
    pool = _SPEAKERS.setdefault(key, [])
    pool[:] = [s for s in pool if s.alive()]
    threads = int(os.environ.get("VIDEO_TTS_THREADS", str(max(2, (os.cpu_count() or 4) - 2))))
    while len(pool) < n:
        pool.append(Speaker(voice, max(1, threads // n)))
    return pool[:n]


def close_speakers() -> None:
    for pool in _SPEAKERS.values():
        for s in pool:
            s.close()
    _SPEAKERS.clear()


def synthesize(items: list[Sentence], voice: Voice, cache: Path, log=print, workers: int | None = None,
               seeds: dict[str, int] | None = None) -> None:
    """Speak each sentence (cached), trim it, and set .wav and .seconds. Sentences not yet cached are shared among
    `workers` engine processes (VIDEO_TTS_WORKERS, default 1), kept alive for the next call (Speaker). A sentence
    takes its seed from its own extra["take"], else `seeds`, else takes.toml, else the voice. Chatterbox holds the GPU
    lock (pipeline/gpu.py) exclusively from its first sentence until this process ends."""
    if voice.engine == "kokoro":
        raise SystemExit("Kokoro speaks a scene whole, on the GPU: sweep.py (pipeline/kokoro_voice.py), not a "
                         "sentence at a time")
    cache.mkdir(parents=True, exist_ok=True)
    kept = takes(voice.tag) if voice.engine == "chatterbox" else {}
    jobs, seen = [], set()
    for s in items:
        s.wav = clip_path(s, voice, cache, kept, seeds)
        if not os.path.exists(s.wav) and s.wav not in seen:
            seen.add(s.wav)
            jobs.append({"text": s.spoken, "out": s.wav + ".raw.wav", "seed": s.extra["seed"]})
    todo = [j for j in jobs if not os.path.exists(j["out"])]  # a raw clip left by a stopped run is kept
    if todo:
        if voice.engine == "chatterbox":
            from . import gpu
            gpu.take("exclusive", f"{Path(sys.argv[0]).name}: Chatterbox", log=log)
        workers = max(1, min(len(todo), workers or int(os.environ.get("VIDEO_TTS_WORKERS", "1"))))
        pool = speakers(voice, workers)
        failed = []

        def run(w: int):
            try:
                pool[w].speak(todo[w::workers], cache / f"jobs-{os.getpid()}-{w}.json", log,
                              f"[w{w}] " if workers > 1 else "")
            except Exception as e:  # noqa: BLE001 (each worker's failure is reported, after all have finished)
                failed.append(str(e))
        threads = [threading.Thread(target=run, args=(w,), daemon=True) for w in range(workers)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        if failed:
            raise RuntimeError("\n".join(failed))
    for j in jobs:
        audio, sr = sf.read(j["out"], dtype="float32", always_2d=True)
        audio = trim(resample(audio.mean(axis=1), sr, RATE))
        final = j["out"][:-len(".raw.wav")]
        sf.write(final, audio, RATE)
        os.unlink(j["out"])
    for s in items:
        s.seconds = sf.info(s.wav).duration


def resample(x: np.ndarray, sr: int, to: int) -> np.ndarray:
    if sr == to:
        return x
    n = int(round(len(x) * to / sr))
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


def trim(x: np.ndarray, floor_db: float = -42.0, pad: float = 0.04) -> np.ndarray:
    """Cut the engine's own silence at each end, keeping a short pad so a breath or a soft consonant survives."""
    if not len(x):
        return x
    win = int(RATE * 0.01)
    frames = np.sqrt(np.convolve(x ** 2, np.ones(win) / win, mode="same"))
    thr = frames.max() * (10 ** (floor_db / 20))
    loud = np.nonzero(frames > thr)[0]
    if not len(loud):
        return x
    a = max(0, loud[0] - int(pad * RATE))
    b = min(len(x), loud[-1] + int(pad * RATE * 2))
    out = x[a:b].copy()
    fade = min(int(0.01 * RATE), len(out) // 4)
    if fade:
        out[:fade] *= np.linspace(0, 1, fade)
        out[-fade:] *= np.linspace(1, 0, fade)
    return out


# ---------------------------------------------------------------------------------------------- layout and pacing
def plan(items: list[Sentence], min_seconds: float = 0.0) -> list[float]:
    """Start times for the sentences of one stretch, spoken back to back with their pauses. If that is quicker than
    MAX_WPS words a second (or than min_seconds), the extra time goes into the pauses, never into the voice."""
    words = sum(s.words for s in items)
    natural = sum(s.seconds + s.pause for s in items)
    need = max(min_seconds, words / MAX_WPS)
    spread = max(0.0, need - natural)
    gaps = [s.pause for s in items[:-1]]
    weights = [g for g in gaps] or [1.0]
    total = sum(weights) or 1.0
    starts, t = [], 0.0
    for k, s in enumerate(items):
        starts.append(t)
        extra = spread * (weights[k] / total) if k < len(items) - 1 and gaps else 0.0
        t += s.seconds + s.pause + extra
    return starts


def place(track: np.ndarray, clip: np.ndarray, at: float) -> np.ndarray:
    i = int(round(at * RATE))
    if i < 0:  # a clip that starts before the track (a scene's sound, placed by its first word): its lead-in is cut
        clip, i = clip[-i:], 0
    if len(track) < i + len(clip):
        track = np.concatenate([track, np.zeros(i + len(clip) - len(track), np.float32)])
    track[i:i + len(clip)] += clip
    return track


def room_tone(seconds: float, level_db: float = -64.0, seed: int = 3, samples: int | None = None) -> np.ndarray:
    """Very quiet pink-ish noise under the voice, so the gaps are a room, not dead air. level_db=None: none.
    samples: exactly this many (a track's own length; seconds * RATE can round one short)."""
    n = samples or max(1, int(seconds * RATE))
    rng = np.random.default_rng(seed)
    spec = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / RATE)
    shape = 1 / np.sqrt(np.maximum(f, 40.0))  # pink (1/f power) above 40 Hz
    shape[f > 9000] *= np.exp(-(f[f > 9000] - 9000) / 3000)  # a soft top: a room, not hiss
    out = np.fft.irfft(spec * shape, n).astype(np.float32)
    rms = float(np.sqrt(np.mean(out ** 2))) or 1.0
    return out * (10 ** (level_db / 20) / rms)


# ---------------------------------------------------------------------------------------------- loudness
def ffmpeg() -> str:
    if os.environ.get("VIDEO_FFMPEG"):
        return os.environ["VIDEO_FFMPEG"]
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return "ffmpeg"


def _measure(src: str, pre: str, target: float) -> dict:
    ff = ffmpeg()
    af = (pre + "," if pre else "") + f"loudnorm=I={target}:TP=-1.5:LRA=11:print_format=json"
    err = subprocess.run([ff, "-hide_banner", "-nostats", "-i", src, "-af", af, "-f", "null", "-"],
                         stderr=subprocess.PIPE, text=True, check=True).stderr
    return json.loads(err[err.rindex("{"):err.rindex("}") + 1])


def loudnorm(src: str, dst: str, target: float = -16.0, rate: int = 48000) -> dict:
    """EBU R128 normalisation to `target` LUFS, true peak -1.5 dBTP, as one fixed gain (linear), never as loudnorm's
    dynamic mode, which rides the gain sentence by sentence and makes a voice pump.

    Speech has peaks well above its loudness: lifting a quiet take by 10 dB would push them over -1.5 dBTP, and
    loudnorm then falls back to dynamic. So a take that needs it is first given that gain with a peak limiter
    after it (a few peaks shaved by a dB or two, inaudible on speech), and loudnorm then makes the last small
    correction linearly. Returns the measured input and output."""
    ff = ffmpeg()
    m = _measure(src, "", target)
    pre = ""
    gain = target - float(m["input_i"])
    if float(m["input_tp"]) + gain > -2.0:
        pre = f"volume={gain:.2f}dB,alimiter=limit={10 ** (-2.5 / 20):.4f}:attack=2:release=60:level=false"
        m2 = _measure(src, pre, target)
    else:
        m2 = m
    af = ((pre + ",") if pre else "") + (
        f"loudnorm=I={target}:TP=-1.5:LRA=11:measured_I={m2['input_i']}:measured_TP={m2['input_tp']}:"
        f"measured_LRA={m2['input_lra']}:measured_thresh={m2['input_thresh']}:offset={m2['target_offset']}:"
        f"linear=true:print_format=json")
    err = subprocess.run([ff, "-hide_banner", "-nostats", "-y", "-i", src, "-af", af, "-ar", str(rate), dst],
                         stderr=subprocess.PIPE, text=True, check=True).stderr
    out = json.loads(err[err.rindex("{"):err.rindex("}") + 1])
    return {"input_i": m["input_i"], "output_i": out["output_i"], "output_tp": out["output_tp"],
            "type": out.get("normalization_type"), "limited": bool(pre)}


def render_paragraph(text: str, voice: Voice, out_wav: str, cache: Path, lex: Lexicon | None = None,
                     tone_db: float | None = -64.0, log=print) -> dict:
    """One paragraph, spoken, paused, room-toned and normalised: used for the voice A/B."""
    lex = lex or Lexicon(engine=voice.engine)
    items = sentences(text, lex)
    synthesize(items, voice, cache, log=log)
    starts = plan(items)
    end = starts[-1] + items[-1].seconds + 0.5
    track = np.zeros(int(end * RATE), np.float32)
    for s, t in zip(items, starts):
        track = place(track, sf.read(s.wav, dtype="float32")[0], t + 0.3)
    if tone_db is not None:
        track += room_tone(len(track) / RATE, tone_db, samples=len(track))
    raw = out_wav + ".mix.wav"
    sf.write(raw, track, RATE)
    loud = loudnorm(raw, out_wav)
    os.unlink(raw)
    words = sum(s.words for s in items)
    return {"seconds": round(len(track) / RATE, 2), "words": words,
            "words_per_second": round(words / (starts[-1] + items[-1].seconds), 2), "loudness": loud,
            "sentences": [{"written": s.written, "spoken": s.spoken, "seconds": round(s.seconds, 2),
                           "pause": s.pause} for s in items]}


if __name__ == "__main__":  # quick look at how a line will be split and said
    lx = Lexicon(engine=sys.argv[2] if len(sys.argv) > 2 else "kokoro")
    for s in sentences(sys.argv[1], lx):
        print(f"{s.pause:.2f}s  {s.words:2d}w  {s.written!r}\n          -> {s.spoken!r}")
