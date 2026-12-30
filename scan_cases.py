# Scan the D94 electronics design case library (untrusted downloaded archives).
# Only lists archive members via UnRAR; never executes or extracts anything.
import json
import os
import re
import subprocess
import sys
from collections import Counter

ROOT = sys.argv[1]
OUT = sys.argv[2]
UNRAR = r"C:\Program Files\WinRAR\UnRAR.exe"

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
    "dsn.bak": "backup",
}


def classify(name):
    low = name.lower()
    ext = os.path.splitext(low)[1].lstrip(".")
    return EXT_TAG.get(ext, "other")


def list_archive(path):
    try:
        p = subprocess.run([UNRAR, "lb", "-p-", path], capture_output=True, timeout=60)
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)
    if p.returncode != 0:
        err = p.stderr.decode("utf-8", "replace").strip()[:200]
        return None, err or f"rc={p.returncode}"
    # UnRAR writes legacy archives in the console code page (GBK on zh-CN Windows).
    try:
        raw = p.stdout.decode("utf-8")
    except UnicodeDecodeError:
        raw = p.stdout.decode("gbk", "replace")
    names = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    return names, None


def main():
    root = os.path.abspath(ROOT)
    archives = []
    for cur, dirs, files in os.walk(root):
        rel_dir = os.path.relpath(cur, root)
        # Top-level batch archives duplicate the extracted per-case archives; skip them.
        if rel_dir == ".":
            continue
        for f in sorted(files):
            if f.lower().endswith((".rar", ".zip")):
                archives.append(os.path.join(cur, f))
    # Deduplicate by id when the same numbered case appears in multiple folders.
    cases = []
    id_seen = {}
    for path in archives:
        fn = os.path.basename(path)
        m = re.match(r"^(\d{3,4})[、._-]", fn)
        cid = m.group(1) if m else ""
        title = fn
        if m:
            title = fn[m.end():]
        title = re.sub(r"\.(rar|zip)$", "", title, flags=re.I)
        members, err = list_archive(path)
        exts = Counter()
        tags = Counter()
        sample = []
        if members:
            for n in members:
                if n.endswith(("/", "\\")):
                    continue
                ext = os.path.splitext(n.lower())[1]
                if ext:
                    exts[ext] += 1
                tags[classify(n)] += 1
                if len(sample) < 60:
                    sample.append(n)
        kws = [k for k in KEYWORDS if k.lower() in title.lower()]
        rec = {
            "id": cid,
            "title": title,
            "keywords": kws,
            "archive": os.path.relpath(path, root).replace("\\", "/"),
            "bytes": os.path.getsize(path),
            "tags": sorted(tags),
            "extensions": dict(exts.most_common(12)),
            "fileCount": len(members) if members else 0,
            "files": sample,
        }
        if err:
            rec["error"] = err
        cases.append(rec)
    # De-dup: keep first occurrence of each numeric id, note duplicate archives.
    uniq = []
    dups = []
    for rec in cases:
        cid = rec["id"]
        if cid and cid in id_seen:
            dups.append(rec["archive"])
            continue
        if cid:
            id_seen[cid] = rec["archive"]
        uniq.append(rec)
    catalog = {
        "schemaVersion": 1,
        "sourceRoot": root,
        "totalArchives": len(archives),
        "caseCount": len(uniq),
        "duplicates": dups,
        "cases": uniq,
    }
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(catalog, fh, ensure_ascii=False, indent=1)
    print(f"archives={len(archives)} unique={len(uniq)} dups={len(dups)} errors={sum(1 for c in uniq if c.get('error'))}")


if __name__ == "__main__":
    main()
