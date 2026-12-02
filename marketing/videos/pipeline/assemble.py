"""From the recorded scenes and the spoken sentences to the finished files.

- <slug>.mp4: 1920x1080, H.264 (30 fps, constant), AAC 48 kHz, with the captions as a soft subtitle track (English).
- <slug>-captioned.mp4: the same, the captions burned into the picture (for players and feeds that show no subtitles).
- <slug>.srt: the captions, for an upload that takes them as a file.

The captions are the script's written words, sentence by sentence, at the time each was spoken; a long sentence is
split into cues of at most two lines of 42 characters.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

from . import narration as N

FPS = 30
CAPTION_STYLE = ("FontName=Ubuntu Sans,FontSize=13,PrimaryColour=&H00FFFFFF,BackColour=&H99101828,BorderStyle=3,"
                 "Outline=5,Shadow=0,MarginV=34,Alignment=2")


def run(args: list[str]):
    p = subprocess.run([N.ffmpeg(), "-hide_banner", "-nostats", "-loglevel", "error", "-y", *args],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.returncode:
        raise RuntimeError(f"ffmpeg {' '.join(args[:6])}... failed:\n{p.stderr[-3000:]}")


def listing(scenes: list, out: Path) -> tuple[Path, float]:
    """The frames as an ffconcat listing beside `out`, and their length. scenes: [(frames [(path, t)], seconds)],
    one after another; each frame is held until the next."""
    lines = ["ffconcat version 1.0"]
    last, total = None, 0.0
    for frames, seconds in scenes:
        frames = sorted((f for f in frames if f[1] < seconds), key=lambda f: f[1])
        for i, (path, t) in enumerate(frames):
            end = frames[i + 1][1] if i + 1 < len(frames) else seconds
            if end - t <= 0.0005:
                continue
            lines += [f"file '{path}'", f"duration {end - t:.4f}"]
            last, total = path, total + round(end - t, 4)
    # the demuxer's last entry, so the one before it keeps its duration; this ffmpeg then holds that frame for its
    # duration again, so the picture is cut at the frames' own length (-t)
    lines.append(f"file '{last}'")
    path = out.with_suffix(".ffconcat")
    path.write_text("\n".join(lines) + "\n")
    return path, total


def video(scenes: list, out: Path) -> Path:
    """scenes: [(frames [(path, t)], seconds)], one after another. Each frame is held until the next."""
    frames, total = listing(scenes, out)
    run(["-f", "concat", "-safe", "0", "-i", str(frames), "-t", f"{total:.4f}",
         "-vf", f"scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,"
                f"fps={FPS},format=yuv420p",
         "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-movflags", "+faststart", str(out)])
    return out


def _subtitles(captions: Path) -> str:
    sub = str(captions).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
    return f"subtitles='{sub}':force_style='{CAPTION_STYLE}'"


def rehearsal(scenes: list, captions: Path, out: Path) -> Path:
    """A rehearsal's picture, quickly: 1280x720, the captions burned in, no sound (nothing is spoken)."""
    frames, total = listing(scenes, out)
    run(["-f", "concat", "-safe", "0", "-i", str(frames), "-t", f"{total:.4f}",
         "-vf", f"scale=1280:720,fps={FPS},format=yuv420p,{_subtitles(captions)}",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-an", "-movflags", "+faststart", str(out)])
    frames.unlink()
    return out


def voiced(scenes: list, placed: list[tuple[str, float]], captions: Path, out: Path,
           tone_db: float | None = -64.0) -> dict:
    """A rehearsal with its voice (its clips already spoken): the picture at full size, the narration where the
    timeline put it, the captions burned in; encoded quickly. Its length is the final's. Returns the loudness."""
    frames, total = listing(scenes, out)
    sound = out.with_suffix(".voice.wav")
    loud = audio(placed, total, sound, tone_db)
    run(["-f", "concat", "-safe", "0", "-i", str(frames), "-i", str(sound), "-map", "0:v", "-map", "1:a",
         "-t", f"{total:.4f}",
         "-vf", f"scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,"
                f"fps={FPS},format=yuv420p,{_subtitles(captions)}",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
         "-movflags", "+faststart", str(out)])
    frames.unlink()
    sound.unlink()
    return loud


def audio(placed: list[tuple[str, float]], seconds: float, out: Path, tone_db: float | None = -64.0) -> dict:
    """Each sentence's clip at its time, room tone under all of it, normalised to -16 LUFS (48 kHz)."""
    track = np.zeros(int(seconds * N.RATE) + 1, np.float32)
    for wav, at in placed:
        clip = sf.read(wav, dtype="float32")[0]
        track = N.place(track, clip, at)
    track = track[:int(seconds * N.RATE) + 1]
    if tone_db is not None:
        track += N.room_tone(len(track) / N.RATE, tone_db, samples=len(track))
    fade = int(0.25 * N.RATE)
    track[:fade] *= np.linspace(0, 1, fade)
    track[-fade:] *= np.linspace(1, 0, fade)
    raw = out.with_suffix(".mix.wav")
    sf.write(raw, track, N.RATE)
    loud = N.loudnorm(str(raw), str(out))
    raw.unlink()
    return loud


def _wrap(text: str, width: int = 42) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return lines


def cues(text: str, start: float, end: float) -> list[tuple[float, float, str]]:
    """One sentence's caption cues: two lines at most each, the time shared by length."""
    lines = _wrap(text)
    if len(lines) > 2 and len(lines) % 2:  # balance: three lines are two cues of a line and a half each
        lines = _wrap(text, max(30, len(text) // ((len(lines) + 1) // 2 * 2) + 6))
    groups = ["\n".join(lines[i:i + 2]) for i in range(0, len(lines), 2)]
    total = sum(len(g) for g in groups) or 1
    out, t = [], start
    for g in groups:
        d = (end - start) * len(g) / total
        out.append((t, t + d, g))
        t += d
    return out


def srt(entries: list[tuple[float, float, str]], path: Path) -> Path:
    def ts(s: float) -> str:
        ms = int(round(s * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    blocks = [f"{i}\n{ts(a)} --> {ts(b)}\n{t}\n" for i, (a, b, t) in enumerate(entries, 1)]
    path.write_text("\n".join(blocks))
    return path


def mux(picture: Path, sound: Path, captions: Path, out: Path, burned: Path | None = None):
    run(["-i", str(picture), "-i", str(sound), "-i", str(captions), "-map", "0:v", "-map", "1:a", "-map", "2:s",
         "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-c:s", "mov_text",
         "-metadata:s:s:0", "language=eng", "-metadata:s:a:0", "language=eng", "-movflags", "+faststart", str(out)])
    if burned:
        run(["-i", str(picture), "-i", str(sound), "-map", "0:v", "-map", "1:a",
             "-vf", _subtitles(captions), "-c:v", "libx264", "-preset", "medium", "-crf", "18",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart",
             str(burned)])


def probe(path: Path) -> dict:
    p = subprocess.run([N.ffmpeg(), "-hide_banner", "-i", str(path)], stderr=subprocess.PIPE, text=True)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", p.stderr)
    secs = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0
    return {"seconds": round(secs, 2), "streams": re.findall(r"Stream #\S+: (\w+: [^,\n]+(?:, [^,\n]+){0,2})",
                                                              p.stderr)}
