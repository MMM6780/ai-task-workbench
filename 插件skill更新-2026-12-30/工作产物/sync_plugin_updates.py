# Sync updated plugin skill files into qoder and zcode installed plugin caches.
from pathlib import Path
import json
import zipfile

BASE = Path(__file__).resolve().parent
ZIPDIR = Path(r"C:\Users\qweQW\Downloads\新建文件夹 (3)")

PLUGINS = [
    {
        "dir": "analog-pcb-workbench-0.1.0-qoder-zcode-dsh",
        "zip": "analog-pcb-workbench-0.1.0-qoder-zcode-dsh.zip",
        "qoder": r"C:\Users\qweQW\.qoder-cn\plugins\cache\local\analog-pcb-workbench\0.1.0",
        "zcode": r"C:\Users\qweQW\.zcode\cli\plugins\cache\pcb-analog-local\pcb-analog\0.1.0",
        "subs": [("analog-pcb-delivery", "pcb-analog")],
    },
    {
        "dir": "run-eda-design-team-1.0.0-qoder-zcode-dsh",
        "zip": "run-eda-design-team-1.0.0-qoder-zcode-dsh.zip",
        "qoder": r"C:\Users\qweQW\.qoder-cn\plugins\cache\local\run-eda-design-team\1.0.0",
        "zcode": r"C:\Users\qweQW\.zcode\cli\plugins\cache\pcb-eda-local\pcb-eda\1.0.0",
        "subs": [("run-eda-design-team", "pcb-eda"), ("run-engineering-company", "pcb-company")],
    },
    {
        "dir": "run-engineering-company-1.0.0-qoder-zcode-dsh",
        "zip": "run-engineering-company-1.0.0-qoder-zcode-dsh.zip",
        "qoder": r"C:\Users\qweQW\.qoder-cn\plugins\cache\local\run-engineering-company\1.0.0",
        "zcode": r"C:\Users\qweQW\.zcode\cli\plugins\cache\pcb-company-local\pcb-company\1.0.0",
        "subs": [("run-engineering-company", "pcb-company"), ("run-eda-design-team", "pcb-eda")],
    },
]

zmap = {p["dir"]: p for p in PLUGINS}

for p in PLUGINS:
    src = BASE / p["dir"]
    zf = zipfile.ZipFile(ZIPDIR / p["zip"])
    changed = []
    for f in src.rglob("*"):
        if not f.is_file():
            continue
        rel = f.relative_to(src).as_posix()
        try:
            orig = zf.read(rel)
        except KeyError:
            changed.append(rel)
            continue
        if f.read_bytes() != orig:
            changed.append(rel)

    # qoder installed: same relative paths, copy changed files that already exist there
    qroot = Path(p["qoder"])
    qcopied, qskipped = [], []
    for rel in changed:
        dst = qroot / rel
        if dst.exists() or rel.startswith("skills/"):
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes((src / rel).read_bytes())
            qcopied.append(rel)
        else:
            qskipped.append(rel)
    print(p["dir"], "changed=", len(changed))
    print("  qoder copied:", qcopied)
    print("  qoder skipped (not present in installed):", qskipped)

    # zcode installed: skill files mapped with renamed skill dirs + name substitution
    zroot = Path(p["zcode"])
    zcopied, zskipped = [], []
    for rel in changed:
        content = (src / rel).read_bytes()
        if rel.startswith("skills/"):
            parts = rel.split("/", 2)  # skills / oldskill / rest
            oldskill = parts[1]
            newskill = oldskill
            for a, b in p["subs"]:
                if oldskill == a:
                    newskill = b
            mapped = f"skills/{newskill}/" + parts[2] if len(parts) > 2 else f"skills/{newskill}"
            dst = zroot / mapped
            if not dst.exists():
                zskipped.append(mapped)
                continue
            text = content.decode("utf-8")
            for a, b in p["subs"]:
                text = text.replace(a, b)
            dst.write_text(text, encoding="utf-8", newline="")
            zcopied.append(mapped)
        else:
            # keep zcode-specific plugin metadata; descriptions updated separately below
            zskipped.append(rel)
    print("  zcode copied:", zcopied)
    print("  zcode skipped:", zskipped)

# Update zcode plugin metadata descriptions (zcode-specific old strings)
zcode_desc_updates = [
    (
        r"C:\Users\qweQW\.zcode\cli\plugins\cache\pcb-analog-local\pcb-analog\0.1.0",
        "把低压模拟电路与效果器创意推进为可检查的 PCB、洞洞板、面板接线和交付资料，覆盖 EasyEDA Pro 原生 MCP 闭环、丝印/BOM/导出/交付审计与真实优惠券下单闸门。",
        "把低压模拟/效果器与通用电子设计（单片机、电源、通信、传感器等）创意推进为可检查的 PCB、洞洞板、面板接线和交付资料，覆盖 easyeda-agent 通用案例库检索、EasyEDA Pro 原生 MCP 闭环、丝印/BOM/导出/交付审计与真实优惠券下单闸门。",
    ),
    (
        r"C:\Users\qweQW\.zcode\cli\plugins\cache\pcb-eda-local\pcb-eda\1.0.0",
        "Electronics and PCB team workflow with circuit reasoning, typed EDA actions, native DRC/BOM/silkscreen/export/bundle audits, independent DFM, coupon/order gates, and release tools.",
        "Electronics and PCB team workflow for general electronics (analog, audio, power, MCU, communications, sensors; not only effects pedals) with circuit reasoning, easyeda-agent case-library reference retrieval, typed EDA actions, native DRC/BOM/silkscreen/export/bundle audits, independent DFM, coupon/order gates, and release tools.",
    ),
    (
        r"C:\Users\qweQW\.zcode\cli\plugins\cache\pcb-company-local\pcb-company\1.0.0",
        "Stage-gated company workflow for multi-agent engineering delivery, evidence, review, rollback, and release.",
        "Stage-gated company workflow for multi-agent engineering delivery, evidence, review, rollback, and release; EDA projects pair with the easyeda-agent general-electronics skill and its offline 802-case reference library.",
    ),
]
for root, old, new in zcode_desc_updates:
    for p in Path(root).rglob("*.json"):
        s = p.read_text(encoding="utf-8")
        if old in s:
            t = s.replace(old, new).replace('"effects-pedal"', '"effects-pedal", "general-electronics", "mcu"')
            json.loads(t)
            p.write_text(t, encoding="utf-8", newline="")
            print("zcode meta updated:", p.relative_to(root))
