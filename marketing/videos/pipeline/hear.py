"""A listener: a local Whisper model transcribes a clip, and the words it heard are compared with the caption.

A word the narrator swallows or garbles shows up here even when an ear would let it pass on one listen. Whisper is
not perfect either, so a difference is a sentence to listen to, not a verdict: a name spelt another way (Collab,
Colab) is not a fault.
"""
from __future__ import annotations

import difflib
import os
import re
import sys
from pathlib import Path

import soundfile as sf

from . import gpu as G
from . import narration as N

NUMBERS = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
           "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12", "thirteen": "13",
           "fourteen": "14", "fifteen": "15", "sixteen": "16", "seventeen": "17", "eighteen": "18",
           "nineteen": "19", "twenty": "20", "thirty": "30", "forty": "40", "fifty": "50", "sixty": "60",
           "seventy": "70", "eighty": "80", "ninety": "90", "first": "1st", "second": "2nd", "third": "3rd"}
# Spellings Whisper is free to choose: either side of each pair is the same word to a listener.
SAME = {"ann": "anne", "organization": "organisation", "organizations": "organisations",
        "okay": "ok", "per cent": "percent",
        "e-mail": "email",
        "signoff": "sign off", "sign-off": "sign off", "cannot": "can't",
        # words that sound alike: the voice said the right one, and the caption shows it
        "cue": "queue", "plane": "plain", "inquiry": "enquiry", "inquiries": "enquiries", "every one": "everyone",
        "won": "one",  # Whisper writes "marks it won" as "marks it 1"
        "qualities": "quality's", "pacs": "pack's",  # "the review is Quality's", "the pack's own"
        # CAPA is said "kappa" (lexicon.toml)
        "kappa": "capa", "kapa": "capa", "kappas": "capas", "kapas": "capas",
        "mm": "millimetres", "millimeters": "millimetres",
        # Collab, said CO-lab (lexicon.toml): Whisper writes that sound "Colab"
        "colab": "collab", "co-lab": "collab",
        # the product's name, as Whisper may write the same sound
        "spirolight": "spirolite", "spyro light": "spirolite", "spyro lite": "spirolite", "spiro light": "spirolite", "spyrolite": "spirolite",
        "spyro-lite": "spirolite", "spiro-lite": "spirolite"}


def words(text: str) -> list[str]:
    t = text.lower().replace("’", "'").replace("‘", "'").replace("“", " ").replace("”", " ")
    t = t.replace("...", " ").replace("…", " ").replace("%", " percent")
    t = re.sub(r"\b([a-z])\.\s?(?=[a-z]\b|[a-z]\.)", r"\1", t)  # I. S. O. -> iso
    t = re.sub(r"(?<=\d),(?=\d{3})", "", t)  # 13,485 -> 13485
    t = re.sub(r"(\d)\.(\d)", r"\1 point \2", t)  # 1.4 -> 1 point 4, as "one point four" is written
    for a, b in SAME.items():
        t = re.sub(rf"\b{re.escape(a)}\b", b, t)
    t = re.sub(r"[^a-z0-9' ]", " ", t.replace("-", " "))
    out = []
    for w in t.split():
        w = w.strip("'")
        if w.endswith("'s") and len(w) > 2:
            out += [w[:-2], "s"]
        elif w:
            out.append(NUMBERS.get(w, w))
    return numerals(out)


def _tens(ws: list[str], k: int) -> tuple[int | None, int]:
    """A number under a hundred at ws[k] ("20 5" is 25), and where it ends."""
    if k < len(ws) and ws[k].isdigit() and int(ws[k]) < 100:
        v = int(ws[k])
        if v >= 20 and v % 10 == 0 and k + 1 < len(ws) and ws[k + 1].isdigit() and 1 <= int(ws[k + 1]) <= 9:
            return v + int(ws[k + 1]), k + 2
        return v, k + 1
    return None, k


def numerals(ws: list[str]) -> list[str]:
    """Numbers said in words, as Whisper writes them: "5 hundred" is 500, "hundred and 20" is 120, "20 5" is 25."""
    out, i = [], 0
    while i < len(ws):
        w = ws[i]
        val, j = None, i
        if w.isdigit() and int(w) < 100 and i + 1 < len(ws) and ws[i + 1] == "hundred":
            val, j = int(w) * 100, i + 2
        elif w == "hundred":
            val, j = 100, i + 1
        if val is not None:
            k = j + 1 if j < len(ws) and ws[j] == "and" else j
            more, end = _tens(ws, k)
            if more is not None:
                val, j = val + more, end
            out.append(str(val))
            i = j
            continue
        more, end = _tens(ws, i)
        if more is not None and end > i + 1:
            out.append(str(more))
            i = end
            continue
        out.append(w)
        i += 1
    return out


CUDA12 = N.TOOLS / "whisper-cuda12" / "nvidia"  # pip install --target: the CUDA 12 libraries CTranslate2 loads


def _gpu() -> str:
    """Why Whisper can't run on this machine's GPU, or "" when it can: CTranslate2 sees a CUDA device, and the
    CUDA 12 libraries it loads (cuBLAS, cuDNN) are in ~/.cache/practicehub-video/whisper-cuda12 or on the path."""
    import ctypes
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() < 1:
            return "CTranslate2 sees no CUDA device"
    except Exception as e:
        return f"CTranslate2: {e}"
    for lib in ("cuda_runtime/lib/libcudart.so.12", "cublas/lib/libcublasLt.so.12", "cublas/lib/libcublas.so.12",
                "cudnn/lib/libcudnn.so.9"):
        try:
            ctypes.CDLL(str(CUDA12 / lib) if (CUDA12 / lib).exists() else Path(lib).name, mode=ctypes.RTLD_GLOBAL)
        except OSError as e:
            return str(e)
    return ""


class Ear:
    def __init__(self, model: str = "small.en"):
        """VIDEO_WHISPER_DEVICE: cuda (the default: the series is heard on the GPU, and no fallback) or cpu. On the
        GPU, this run holds the GPU lock (pipeline/gpu.py) exclusively from here until it ends."""
        from faster_whisper import WhisperModel
        dev = os.environ.get("VIDEO_WHISPER_DEVICE", "cuda")
        if dev == "cuda" and (why := _gpu()):
            raise SystemExit(f"Whisper can't run on cuda: {why}")
        if dev == "cuda":
            G.take("exclusive", f"{Path(sys.argv[0]).name}: Whisper {model}")
        self.model = WhisperModel(model, device=dev, compute_type="float16" if dev == "cuda" else "int8")
        self.device = dev

    def hear(self, wav: str) -> str:
        audio, sr = sf.read(wav, dtype="float32", always_2d=True)
        audio = N.resample(audio.mean(axis=1), sr, 16000)  # Whisper hears 16 kHz
        segs, _ = self.model.transcribe(audio, beam_size=5, language="en", condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segs)


def expected(written: str, lex: N.Lexicon) -> str:
    """What a listener should write down: the caption, with the record keys as they are said (CMP-3 is "complaint
    3"); acronyms and names stay as written."""
    t = written
    for rx, rep in lex.patterns:
        t = rx.sub(rep, t)
    return t


def compare(ref: str, heard: str) -> tuple[float, list[tuple[str, str]]]:
    """Word error rate, and each stretch heard otherwise: (said, heard)."""
    r, h = words(ref), words(heard)
    sm = difflib.SequenceMatcher(a=r, b=h, autojunk=False)
    diffs, errors = [], 0
    for op, a0, a1, b0, b1 in sm.get_opcodes():
        if op == "equal":
            continue
        a, b = " ".join(r[a0:a1]), " ".join(h[b0:b1])
        if a.replace(" ", "") == b.replace(" ", ""):  # "sign off" / "signoff", "ISO" / "I S O"
            continue
        errors += max(a1 - a0, b1 - b0)
        diffs.append((a, b))
    return errors / max(1, len(r)), diffs
