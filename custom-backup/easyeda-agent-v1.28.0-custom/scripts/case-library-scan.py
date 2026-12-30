#!/usr/bin/env python3
"""Regenerate library/cases/catalog.json by listing every .rar/.zip case archive.

Scans only archive member names with UnRAR (no extraction, nothing executed).
The source library is third-party downloaded material: keep this script outside
it and pass the library root as an argument.

Usage:
  python scripts/case-library-scan.py "<library root>" library/cases/catalog.json
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections import Counter

UNRAR = os.environ.get("UNRAR_BIN") or r"C:\Program Files\WinRAR\UnRAR.exe"

KEYWORDS = [
    "单片机", "51", "AT89", "STC", "STM32", "AVR", "ATMEGA", "PIC", "ARM", "DSP", "FPGA", "CPLD",
    "USB", "RS232", "RS485", "CAN", "以太网", "蓝牙", "WiFi", "ZigBee", "无线", "红外", "射频",
    "LCD", "LED", "数码管", "显示", "触摸", "键盘", "矩阵键盘",
    "电机", "步进", "直流电机", "伺服", "PWM", "调速", "变频",
    "电源", "开关电源", "稳压", "DC/DC", "DC-DC", "充电", "电池", "锂电池", "逆变", "UPS",
    "功放", "音频", "音响", "语音", "效果器", "混响", "喇叭", "话筒",
    "温度", "湿度", "温控", "PID", "传感器", "测量", "检测", "报警", "火灾", "烟雾",
    "IC卡", "RFID", "门禁", "智能家居", "窗帘", "交通灯", "电梯", "PLC", "工业", "工控",
    "Proteus", "仿真", "DXP", "Protel", "Altium", "Keil", "程序", "源码", "电路图", "PCB",
    "继电器", "运放", "LM393", "NE555", "555", "AD", "DA", "采样", "示波器", "信号", "滤波",
]

EXT_TAG = {
    "sch": "schematic", "schdoc": "schematic", "dsn": "schematic", "pdsprj": "schematic",
    "ddb": "schematic", "prjpcb": "schematic", "epro": "schematic", "eprj2": "schematic",
    "pcb": "pcb", "pcbdoc": "pcb", "brd": "pcb", "lay": "pcb", "gbr": "pcb", "ger": "pcb",
    "pdf": "doc", "doc": "doc", "docx": "doc", "caj": "doc", "ppt": "doc", "pptx": "doc",
    "txt": "doc", "md": "doc", "xls": "doc", "xlsx": "doc",
    "c": "code", "h": "code", "cpp": "code", "asm": "code", "a51": "code", "hex": "code",
    "bin": "code", "vhdl": "code", "vhd": "code", "v": "code", "ino": "code", "py": "code",
    "bas": "code", "pas": "code", "plc": "code", "lst": "code",
    "png": "image", "jpg": "image", "jpeg": "image", "gif": "image", "bmp": "image",
}


def classify(name: str) -> str:
    ext = os.path.splitext(name.lower())[1].lstrip(".")
    return EXT_TAG.get(ext, "other")


def decode_listing(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("gbk", "replace")


def list_archive(path: str):
    try:
        p = subprocess.run([UNRAR, "lb", "-p-", path], capture_output=True, timeout=60)
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)
    if p.returncode != 0:
        err = decode_listing(p.stderr).strip()[:200]
        return None, err or f"rc={p.returncode}"
    names = [ln.strip() for ln in decode_listing(p.stdout).splitlines() if ln.strip()]
    return names, None


def main() -> int:
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    root = os.path.abspath(sys.argv[1])
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "library", "cases", "catalog.json")
    archives = []
    for cur, _dirs, files in os.walk(root):
        if os.path.relpath(cur, root) == ".":
            continue  # top-level batch archives duplicate the extracted per-case archives
        for f in sorted(files):
            if f.lower().endswith((".rar", ".zip")):
                archives.append(os.path.join(cur, f))
    cases, id_seen, dups = [], {}, []
    for path in archives:
        fn = os.path.basename(path)
        m = re.match(r"^(\d{3,4})[、._-]", fn)
        cid = m.group(1) if m else ""
        if cid and cid in id_seen:
            dups.append(os.path.relpath(path, root).replace("\\", "/"))
            continue
        if cid:
            id_seen[cid] = path
        title = fn[m.end():] if m else fn
        title = re.sub(r"\.(rar|zip)$", "", title, flags=re.I)
        members, err = list_archive(path)
        exts, tags, sample = Counter(), Counter(), []
        for n in members or []:
            if n.endswith(("/", "\\")):
                continue
            ext = os.path.splitext(n.lower())[1]
            if ext:
                exts[ext] += 1
            tags[classify(n)] += 1
            if len(sample) < 60:
                sample.append(n)
        rec = {
            "id": cid,
            "title": title,
            "keywords": [k for k in KEYWORDS if k.lower() in title.lower()],
            "archive": os.path.relpath(path, root).replace("\\", "/"),
            "bytes": os.path.getsize(path),
            "tags": sorted(tags),
            "extensions": dict(exts.most_common(12)),
            "fileCount": len(members or []),
            "files": sample,
        }
        if err:
            rec["error"] = err
        cases.append(rec)
    catalog = {
        "schemaVersion": 1,
        "sourceRoot": root,
        "totalArchives": len(archives),
        "caseCount": len(cases),
        "duplicates": dups,
        "cases": cases,
    }
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(catalog, fh, ensure_ascii=False, indent=1)
    print(f"cases={len(cases)} archives={len(archives)} dups={len(dups)} errors={sum(1 for c in cases if c.get('error'))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
