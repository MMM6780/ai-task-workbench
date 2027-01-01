#!/usr/bin/env python
"""bili_watch: turn a Bilibili video into a readable transcript (Markdown).

Pipeline: yt-dlp (audio only) -> ffmpeg (16k mono) -> sherpa-onnx SenseVoice.

Usage:
    python bili_watch.py <bilibili URL or BV id> [--out DIR] [--lang zh] [--keep]

Writes <DIR>/<title>.md and prints its path. Requires yt-dlp + ffmpeg on PATH or in
~/.local/bin and the SenseVoice model in ~/.local/asr/sensevoice.
"""
import argparse
import glob
import shutil
from urllib.parse import urlsplit, parse_qs
import json
import os
import re
import subprocess
import sys
import tempfile

BIN = os.path.expanduser("~/.local/bin")
HERE = os.path.dirname(os.path.abspath(__file__))
YTDLP = shutil.which("yt-dlp") or os.path.join(BIN, "yt-dlp.exe" if os.name == "nt" else "yt-dlp")


def norm_target(target):
    if re.fullmatch(r"BV[0-9A-Za-z]+", target):
        return "https://www.bilibili.com/video/" + target
    u = urlsplit(target)
    if (u.scheme != "https" or u.netloc.lower() not in ("www.bilibili.com", "bilibili.com", "m.bilibili.com")
            or not re.fullmatch(r"/video/(BV[A-Za-z0-9]+|av[0-9]+)/?", u.path)):
        raise ValueError("Provide a BV id or an authorized Bilibili video URL")
    part = parse_qs(u.query).get("p", [""])[0]
    return "https://www.bilibili.com" + u.path + ("?p=" + part if re.fullmatch("[0-9]+", part) else "")


def safe_name(name):
    name = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", name).strip(" .")
    return name[:80].rstrip(" .") or "bili"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target")
    ap.add_argument("--out", default=os.path.join(os.getcwd(), "bili-notes"))
    ap.add_argument("--lang", default="zh")
    ap.add_argument("--keep", action="store_true", help="keep the downloaded audio")
    args = ap.parse_args()

    url = norm_target(args.target)
    os.makedirs(args.out, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="bili-watch-") as work:
        process(args, work, url)


def process(args, work, url):

    cmd = [
        YTDLP, "--ignore-config", "--no-playlist", "--no-warnings",
        "--ffmpeg-location", shutil.which("ffmpeg") or BIN,
        "-f", "ba/b", "--write-info-json",
        "-o", os.path.join(work, "audio.%(ext)s"),
        "--", url,
    ]
    sys.stderr.write("downloading audio...\n")
    subprocess.run(cmd, check=True, cwd=work)

    infos = glob.glob(os.path.join(work, "audio.info.json"))
    meta = {}
    if infos:
        with open(infos[0], encoding="utf-8") as f:
            meta = json.load(f)

    audio = None
    for ext in ("m4a", "mp3", "webm", "aac", "flac", "wav", "opus"):
        cand = glob.glob(os.path.join(work, "audio.%s" % ext))
        if cand:
            audio = cand[0]
            break
    if not audio:
        sys.exit("no audio file produced; check yt-dlp output")

    title = meta.get("title") or "bilibili"
    part = meta.get("part") or ""
    up = meta.get("uploader") or ""
    dur = meta.get("duration") or 0

    sys.stderr.write("transcribing %.0fs of audio...\n" % dur)
    cmd = [sys.executable, os.path.join(HERE, "transcribe.py"), audio, "--lang", args.lang]
    proc = subprocess.run(
        cmd,
        capture_output=True, text=True, encoding="utf-8",
        env=dict(os.environ, PYTHONIOENCODING="utf-8"),
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr)
        sys.exit("transcription failed")
    body = proc.stdout.strip()

    md = ["# %s%s" % (title, (" · " + part) if part and part != title else ""), ""]
    if up:
        md.append("- UP 主：%s" % up)
    md.append("- 时长：%d:%02d" % (dur // 60, dur % 60))
    md.append("- 来源：%s" % url)
    md += ["", "## 口播转写", "", body, ""]

    path = os.path.join(args.out, safe_name(title) + ".md")
    with open(path, "x", encoding="utf-8") as f:
        f.write("\n".join(md))
    print(path)

    if args.keep:
        with open(audio, "rb") as source, open(os.path.splitext(path)[0] + os.path.splitext(audio)[1], "xb") as target:
            shutil.copyfileobj(source, target)


if __name__ == "__main__":
    main()
