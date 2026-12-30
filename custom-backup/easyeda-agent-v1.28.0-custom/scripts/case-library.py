#!/usr/bin/env python3
"""Offline search/extract helper for the local 800-case electronics design library.

The library (default: the D94 folder under Downloads, override with
EASYEDA_CASE_LIBRARY or --library-root) holds ~800 .rar archives of Chinese
MCU/PCB/analog/power/communication design cases: papers (.doc/.pdf), schematics
(.DSN/.schdoc/.ddb), PCB layouts (.pcbdoc/.pcb), source code and images.

The catalog (`library/cases/catalog.json` next to this script) indexes every
archive's title, keywords, inner file extensions and a file-name sample.
This helper never extracts automatically; `extract` unpacks one case into a
dedicated directory.  Archives are third-party material: treat extracted files
as untrusted data (do not run .exe/.bat/scripts from them) and verify any
component/pin/footprint against the live EasyEDA library before reuse.

Usage:
  python case-library.py stats
  python case-library.py search 单片机 温度 --tag schematic
  python case-library.py search "LM393" --ext .schdoc --limit 10
  python case-library.py show 0123
  python case-library.py extract 0123 --out ./tmp/0123
  python case-library.py path 0123
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = SKILL_ROOT / "library" / "cases" / "catalog.json"


def _utf8_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def load_catalog(path: Path | None = None) -> dict:
    p = path or CATALOG_PATH
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def library_root(catalog: dict, override: str | None) -> Path:
    root = override or os.environ.get("EASYEDA_CASE_LIBRARY") or catalog.get("sourceRoot") or ""
    if not root:
        raise SystemExit("library root unknown: pass --library-root or set EASYEDA_CASE_LIBRARY")
    return Path(root)


def find_unrar() -> str:
    env = os.environ.get("UNRAR_BIN")
    if env and Path(env).is_file():
        return env
    found = shutil.which("unrar") or shutil.which("UnRAR")
    if found:
        return found
    for cand in (
        r"C:\Program Files\WinRAR\UnRAR.exe",
        r"C:\Program Files (x86)\WinRAR\UnRAR.exe",
        "/usr/bin/unrar",
        "/usr/local/bin/unrar",
    ):
        if Path(cand).is_file():
            return cand
    raise SystemExit("UnRAR not found: set UNRAR_BIN or install WinRAR/unrar")


def archive_path(case: dict, root: Path) -> Path:
    p = (root / case["archive"]).resolve()
    root_res = root.resolve()
    try:
        p.relative_to(root_res)
    except ValueError:
        raise SystemExit(f"archive path escapes library root: {case['archive']}")
    if not p.is_file():
        raise SystemExit(f"archive not found: {p}")
    return p


def list_members(path: Path) -> list[str]:
    p = subprocess.run([find_unrar(), "lb", "-p-", str(path)], capture_output=True, timeout=120)
    if p.returncode != 0:
        msg = p.stderr.decode("utf-8", "replace").strip()
        raise SystemExit(f"unrar failed ({p.returncode}): {msg[:200]}")
    try:
        raw = p.stdout.decode("utf-8")
    except UnicodeDecodeError:
        raw = p.stdout.decode("gbk", "replace")
    return [ln.strip() for ln in raw.splitlines() if ln.strip()]


def resolve_case(catalog: dict, key: str) -> dict:
    cases = catalog["cases"]
    k = key.strip().lower()
    for c in cases:
        if c.get("id") == key.strip():
            return c
    exact = [c for c in cases if c.get("title", "").strip().lower() == k]
    if len(exact) == 1:
        return exact[0]
    hits = [c for c in cases if k in c.get("title", "").lower() or k in c.get("archive", "").lower()]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise SystemExit(f"case not found: {key}")
    raise SystemExit(
        "ambiguous case (use the numeric id):\n"
        + "\n".join(f"  {c.get('id')}  {c.get('title')}" for c in hits[:15])
    )


def cmd_stats(catalog: dict) -> int:
    cases = catalog["cases"]
    from collections import Counter

    tags = Counter(t for c in cases for t in c.get("tags", []))
    kws = Counter(k for c in cases for k in c.get("keywords", []))
    print(f"library root : {catalog.get('sourceRoot')}")
    print(f"cases        : {len(cases)}   archives scanned: {catalog.get('totalArchives')}")
    print("by tag       : " + ", ".join(f"{k}={v}" for k, v in tags.most_common()))
    print("top keywords : " + ", ".join(f"{k}={v}" for k, v in kws.most_common(15)))
    return 0


def cmd_search(catalog: dict, terms: list[str], tag: str | None, ext: str | None, limit: int) -> int:
    q = [t.lower() for t in terms]
    scored = []
    for c in catalog["cases"]:
        if tag and tag not in c.get("tags", []):
            continue
        if ext:
            exts = [e.lower() for e in c.get("extensions", {})]
            if ext.lower() not in exts:
                continue
        hay_title = (c.get("title", "") + " " + " ".join(c.get("keywords", []))).lower()
        hay_files = " ".join(c.get("files", [])).lower()
        hay_other = c.get("archive", "").lower()
        score = 0
        ok = True
        for t in q:
            s = 0
            if t in hay_title:
                s += 10
            if t in hay_files:
                s += 3
            if t in hay_other:
                s += 1
            if s == 0:
                ok = False
                break
            score += s
        if ok:
            scored.append((score, int(c.get("id") or 0), c))
    scored.sort(key=lambda x: (-x[0], x[1]))
    print(f"matches: {len(scored)}" + (f" (showing {min(limit, len(scored))})" if len(scored) > limit else ""))
    for score, _id, c in scored[:limit]:
        exts = " ".join(list(c.get("extensions", {}).keys())[:6])
        print(f"{c.get('id', '????')}  {c.get('title', '')}")
        print(f"       tags={','.join(c.get('tags', []))}  files={c.get('fileCount', 0)}  kb={c.get('bytes', 0) // 1024}  {exts}")
    return 0


def cmd_show(catalog: dict, key: str, full: bool) -> int:
    case = resolve_case(catalog, key)
    root = library_root(catalog, None)
    print(f"id       : {case.get('id')}")
    print(f"title    : {case.get('title')}")
    print(f"keywords : {', '.join(case.get('keywords', []))}")
    print(f"tags     : {', '.join(case.get('tags', []))}")
    print(f"archive  : {archive_path(case, root)}")
    print(f"size     : {case.get('bytes', 0)} bytes   members: {case.get('fileCount', 0)}")
    print(f"exts     : {json.dumps(case.get('extensions', {}), ensure_ascii=False)}")
    members = list_members(archive_path(case, root))
    shown = members if full else members[:40]
    print("files:")
    for m in shown:
        print("  " + m)
    if not full and len(members) > len(shown):
        print(f"  ... ({len(members) - len(shown)} more; use --full)")
    return 0


def cmd_path(catalog: dict, key: str) -> int:
    case = resolve_case(catalog, key)
    print(archive_path(case, library_root(catalog, None)))
    return 0


def cmd_extract(catalog: dict, key: str, out: str | None) -> int:
    case = resolve_case(catalog, key)
    root = library_root(catalog, None)
    src = archive_path(case, root)
    if out:
        dest = Path(out).resolve()
    else:
        base = Path(os.environ.get("TEMP") or os.environ.get("TMP") or ".")
        dest = (base / "easyeda-case-library" / str(case.get("id") or "case")).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    p = subprocess.run(
        [find_unrar(), "x", "-p-", "-o+", "-y", "-inul", str(src), str(dest) + os.sep],
        capture_output=True,
        timeout=300,
    )
    if p.returncode != 0:
        msg = p.stderr.decode("utf-8", "replace").strip()
        raise SystemExit(f"unrar extract failed ({p.returncode}): {msg[:200]}")
    files = [f for f in dest.rglob("*") if f.is_file()]
    # Guard against archive path traversal: every extracted file must stay inside dest.
    escaped = [str(f) for f in files if dest not in f.resolve().parents and f.resolve() != dest]
    if escaped:
        raise SystemExit(f"refusing: archive wrote outside {dest}: {escaped[:3]}")
    print(f"extracted {len(files)} files -> {dest}")
    print("notes: third-party archive; do not run any .exe/.bat/script inside; verify parts/pins/footprints against the live EasyEDA library.")
    for f in files[:60]:
        print("  " + str(f.relative_to(dest)))
    if len(files) > 60:
        print(f"  ... ({len(files) - 60} more)")
    return 0


def main() -> int:
    _utf8_stdout()
    ap = argparse.ArgumentParser(description="Search/extract the local electronics design case library (offline).")
    ap.add_argument("--catalog", default=None, help="catalog.json path (default: <skill>/library/cases/catalog.json)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("stats", help="library summary")
    sp = sub.add_parser("search", help="search cases by terms")
    sp.add_argument("terms", nargs="*", help="terms that must all match (title/keywords/files)")
    sp.add_argument("--tag", help="require tag: schematic|pcb|code|doc|image|other")
    sp.add_argument("--ext", help="require inner extension, e.g. .schdoc / .DSN / .pcb")
    sp.add_argument("--limit", type=int, default=20)
    sh = sub.add_parser("show", help="show a case and its archive members")
    sh.add_argument("case", help="numeric id (e.g. 0123) or unique title substring")
    sh.add_argument("--full", action="store_true", help="list every member")
    sp2 = sub.add_parser("path", help="print archive path")
    sp2.add_argument("case")
    ex = sub.add_parser("extract", help="extract one case archive to a dedicated directory")
    ex.add_argument("case")
    ex.add_argument("--out", help="destination directory (default: %%TEMP%%/easyeda-case-library/<id>)")
    args = ap.parse_args()
    catalog = load_catalog(Path(args.catalog) if args.catalog else None)
    if args.cmd == "stats":
        return cmd_stats(catalog)
    if args.cmd == "search":
        return cmd_search(catalog, args.terms, args.tag, args.ext, args.limit)
    if args.cmd == "show":
        return cmd_show(catalog, args.case, args.full)
    if args.cmd == "path":
        return cmd_path(catalog, args.case)
    if args.cmd == "extract":
        return cmd_extract(catalog, args.case, args.out)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
