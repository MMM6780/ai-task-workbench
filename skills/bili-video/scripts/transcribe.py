#!/usr/bin/env python
"""Local ASR for DSH: transcribe audio/video to text with sherpa-onnx + SenseVoice.

Usage:
    python transcribe.py <media> [--lang zh|en|auto] [--timestamps] [--out file]

Accepts any media ffmpeg can read (mp4/m4a/mp3/wav/webm...).
Default output is readable paragraphs; --timestamps gives one line per segment.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave

import numpy as np
import sherpa_onnx

try:  # ensure UTF-8 output even on a GBK console
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

MODEL_DIR = os.path.expanduser(os.environ.get("SENSEVOICE_MODEL_DIR", "~/.local/asr/sensevoice"))
BIN_DIR = os.path.expanduser("~/.local/bin")
SAMPLE_RATE = 16000

_END = re.compile(r"(?<=[。！？!?；;…])")
_NOISE = {"", "。", "，", "、", "嗯", "啊", "哦"}


def find_ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    for name in ("ffmpeg.exe", "ffmpeg"):
        p = os.path.join(BIN_DIR, name)
        if os.path.exists(p):
            return p
    sys.exit("ffmpeg not found (looked in PATH and %s)" % BIN_DIR)


def find_model():
    for name in ("model.int8.onnx", "model.onnx"):
        p = os.path.join(MODEL_DIR, name)
        if os.path.exists(p):
            return p
    sys.exit("SenseVoice model not found in %s" % MODEL_DIR)


def decode_to_mono16k(src, ffmpeg):
    fd, tmp = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-i", src, "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE),
        "-f", "wav", tmp,
    ]
    try:
        subprocess.run(cmd, check=True)
        with wave.open(tmp, "rb") as w:
            raw = w.readframes(w.getnframes())
        return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def split_on_silence(samples, max_sec=25.0, min_sec=4.0, frame_ms=25, threshold_db=-38.0):
    """Split long audio at low-energy points so SenseVoice sees short utterances."""
    hop = int(SAMPLE_RATE * frame_ms / 1000)
    if len(samples) <= hop:
        return [samples]
    n_frames = len(samples) // hop
    frames = samples[: n_frames * hop].reshape(n_frames, hop)
    rms = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
    db = 20 * np.log10(rms + 1e-12)
    thr = max(threshold_db, float(np.percentile(db, 95)) - 30.0)
    quiet = db < thr

    segs = []
    start = 0
    max_frames = int(max_sec * 1000 / frame_ms)
    min_frames = int(min_sec * 1000 / frame_ms)
    while n_frames - start > max_frames:
        window = np.arange(start + min_frames, min(start + max_frames, n_frames - min_frames))
        if window.size == 0:
            break
        silent = window[quiet[window]]
        # Take the LAST quiet frame: cuts land in a real pause near the end of
        # the window instead of clipping a phrase right after it starts.
        cut = int(silent[-1]) if silent.size else int(window[np.argmin(db[window])])
        segs.append(samples[start * hop: cut * hop])
        start = cut
    segs.append(samples[start * hop:])
    return [s for s in segs if s.size > SAMPLE_RATE * 0.2]


def paragraphs(sentences, target=220):
    """Group sentences into readable paragraphs."""
    out, buf = [], ""
    for s in sentences:
        s = s.strip()
        if not s or s in _NOISE:
            continue
        buf += s
        if len(buf) >= target:
            out.append(buf)
            buf = ""
    if buf:
        out.append(buf)
    return out


def sentences_of(text):
    return [p for p in _END.split(text.replace("\n", " ")) if p.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("media")
    ap.add_argument("--lang", default="auto", choices=["auto", "zh", "en", "ja", "ko", "yue"])
    ap.add_argument("--timestamps", action="store_true")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--out", help="write result to this file instead of stdout")
    ap.add_argument("--map", default="", help="comma separated old=new fixes, e.g. 拍档=Python")
    args = ap.parse_args()

    recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=find_model(),
        tokens=os.path.join(MODEL_DIR, "tokens.txt"),
        num_threads=args.threads,
        use_itn=True,
        language=args.lang,
        debug=False,
    )

    if not os.path.isfile(args.media):
        ap.error("Expected a local media file")
    samples = decode_to_mono16k(os.path.abspath(args.media), find_ffmpeg())
    segs = split_on_silence(samples)

    offset, timed, all_text = 0.0, [], []
    for seg in segs:
        # A silent segment can produce invented speech. Preserve its duration.
        if not np.any(seg):
            offset += seg.size / SAMPLE_RATE
            continue
        stream = recognizer.create_stream()
        stream.accept_waveform(SAMPLE_RATE, seg)
        recognizer.decode_stream(stream)
        text = (stream.result.text or "").strip()
        dur = seg.size / SAMPLE_RATE
        if text and text not in _NOISE:
            timed.append((offset, offset + dur, text))
            all_text.append(text)
        offset += dur

    if args.timestamps:
        body = "\n".join("[%d-%d] %s" % (round(s), round(e), t) for s, e, t in timed)
    else:
        body = "\n\n".join(paragraphs(sentences_of("".join(all_text))))

    for pair in filter(None, (p.strip() for p in args.map.split(","))):
        if "=" in pair:
            old, new = pair.split("=", 1)
            body = body.replace(old.strip(), new.strip())

    if args.out:
        with open(args.out, "x", encoding="utf-8") as f:
            f.write(body + "\n")
        sys.stderr.write("wrote %s (%d chars)\n" % (args.out, len(body)))
    else:
        print(body)


if __name__ == "__main__":
    main()
