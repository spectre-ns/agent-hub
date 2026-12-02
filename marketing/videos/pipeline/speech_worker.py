"""Synthesize sentences with one local TTS engine, each to its own WAV file.

Run with the Python of the venv that holds the engine (Kokoro and Chatterbox pin different torch versions, so each
has its own venv):

    <engine venv>/bin/python speech_worker.py --engine kokoro --voice af_heart --jobs jobs.json

jobs.json is a list of {"text": ..., "out": ..., "seed": ...} (seed optional). A job whose "out" exists already is
skipped. Nothing is sent anywhere: both engines run on this machine, from weights downloaded once from Hugging Face.
Chatterbox runs on the GPU (cuda) or stops: it never falls back to the CPU.

With --serve instead of --jobs, the model is loaded once and kept: each line on stdin names such a jobs file, spoken
in turn, and "[done] N" says the batch is written. It stops at the end of its input (narration.Speaker runs it this
way, so a sweep loads the model once for its first pass and every re-take round).
"""
import argparse
import json
import os
import sys
import time

os.environ.setdefault("TQDM_DISABLE", "1")  # the samplers' progress bars, one line per step


def kokoro_engine(voice: str, speed: float):
    from kokoro import KPipeline
    import numpy as np
    pipe = KPipeline(lang_code=voice[0], repo_id="hexgrad/Kokoro-82M")

    def say(text: str, seed: int):  # Kokoro is deterministic: no seed
        chunks = [audio for _, _, audio in pipe(text, voice=voice, speed=speed)]
        return np.concatenate([c.numpy() if hasattr(c, "numpy") else c for c in chunks]), 24000
    return say


def chatterbox_engine(voice: str, speed: float, exaggeration: float, cfg: float, seed: int, dev: str):
    import torch
    torch.set_num_threads(int(os.environ.get("VIDEO_TTS_THREADS", "8")))
    if dev == "cuda" and not torch.cuda.is_available():  # no fallback: a CPU take is another take
        raise SystemExit(f"cuda asked for, but torch {torch.__version__} can't use a GPU here")
    from chatterbox.tts import ChatterboxTTS
    model = ChatterboxTTS.from_pretrained(device=dev)
    prompt = None if voice in ("", "default") else voice  # a reference clip path, or the model's own voice
    where = next(model.t3.parameters()).device
    gpu = f" ({torch.cuda.get_device_name(0)})" if where.type == "cuda" else ""
    print(f"[tts] chatterbox on {where}{gpu}, torch {torch.__version__}", flush=True)
    if where.type != dev:
        raise SystemExit(f"the model is on {where}, not {dev}")

    def say(text: str, seed: int = seed):
        torch.manual_seed(seed)
        if dev == "cuda":
            torch.cuda.manual_seed_all(seed)
        wav = model.generate(text, audio_prompt_path=prompt, exaggeration=exaggeration, cfg_weight=cfg)
        return wav.squeeze(0).cpu().numpy(), model.sr
    return say


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", choices=["kokoro", "chatterbox"], required=True)
    ap.add_argument("--voice", default="")
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--exaggeration", type=float, default=0.5)
    ap.add_argument("--cfg", type=float, default=0.5)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--device", default="cuda", choices=["cuda"])
    how = ap.add_mutually_exclusive_group(required=True)
    how.add_argument("--jobs")
    how.add_argument("--serve", action="store_true", help="keep the model; read a jobs file's path a line from stdin")
    a = ap.parse_args()
    jobs = [] if a.serve else [j for j in json.load(open(a.jobs)) if not os.path.exists(j["out"])]
    if not jobs and not a.serve:
        return
    t = time.time()
    if a.engine == "kokoro":
        say = kokoro_engine(a.voice or "af_heart", a.speed)
    else:
        say = chatterbox_engine(a.voice, a.speed, a.exaggeration, a.cfg, a.seed, a.device)
    if not a.serve:
        print(f"[tts] {a.engine} loaded in {time.time() - t:.1f}s; {len(jobs)} sentence(s)", flush=True)
        speak(say, jobs, a.seed)
        return
    print(f"[tts] {a.engine} loaded in {time.time() - t:.1f}s; kept for every batch", flush=True)
    for line in sys.stdin:
        if line.strip():
            batch = [j for j in json.load(open(line.strip())) if not os.path.exists(j["out"])]
            speak(say, batch, a.seed)
            print(f"[done] {len(batch)}", flush=True)


def speak(say, jobs: list, seed: int):
    import soundfile as sf
    for i, job in enumerate(jobs, 1):
        t = time.time()
        audio, sr = say(job["text"], job.get("seed", seed))
        tmp = job["out"] + ".part.wav"
        sf.write(tmp, audio, sr)
        os.replace(tmp, job["out"])
        took = time.time() - t
        print(f"[tts] {i}/{len(jobs)} {len(audio) / sr:.1f}s in {took:.1f}s ({len(audio) / sr / took:.2f}x): "
              f"{job['text'][:60]}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
