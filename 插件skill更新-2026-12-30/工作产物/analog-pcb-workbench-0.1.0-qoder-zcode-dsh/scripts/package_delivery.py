#!/usr/bin/env python3
from datetime import date
from pathlib import Path
import argparse
import hashlib
import json
import re
import zipfile

EXCLUDED_DIRS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".venv", "node_modules"}


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_root_name(root_name):
    if not root_name or root_name in {".", ".."} or re.search(r'[<>:"/\\|?*\x00-\x1f]', root_name):
        raise ValueError("root_name must be a single safe directory name")
    return root_name


def collect_files(source_dir, output, checklist):
    excluded = {output.resolve(), checklist.resolve()}
    files = []
    for path in sorted(source_dir.rglob("*")):
        relative = path.relative_to(source_dir)
        if any(part in EXCLUDED_DIRS for part in relative.parts):
            continue
        if any(part.startswith(".") for part in relative.parts):
            continue
        if path.is_symlink():
            raise ValueError(f"symbolic links are not allowed in delivery packages: {relative.as_posix()}")
        if not path.is_file() or path.resolve() in excluded:
            continue
        files.append((path, relative.as_posix()))
    if not files:
        raise ValueError("source directory contains no deliverable files")
    return files


def verify_package(output, expected_sha256=None):
    output = Path(output)
    actual_hash = sha256_file(output)
    if expected_sha256 and actual_hash != expected_sha256:
        raise ValueError("archive SHA-256 does not match the expected value")
    try:
        with zipfile.ZipFile(output) as archive:
            bad_member = archive.testzip()
            if bad_member is not None:
                raise ValueError(f"archive CRC check failed: {bad_member}")
            entries = [item for item in archive.infolist() if not item.is_dir()]
            if any(item.filename.startswith("/") or ".." in Path(item.filename).parts for item in entries):
                raise ValueError("archive contains an unsafe member path")
            return {
                "file_count": len(entries),
                "unpacked_bytes": sum(item.file_size for item in entries),
                "package_bytes": output.stat().st_size,
                "sha256": actual_hash,
                "crc_ok": True,
                "files": [{"name": item.filename, "bytes": item.file_size} for item in entries],
            }
    except zipfile.BadZipFile as exc:
        raise ValueError(f"invalid ZIP archive: {exc}") from exc


def build_package(source_dir, output, checklist, root_name="project-delivery"):
    source_dir = Path(source_dir).resolve()
    output = Path(output).resolve()
    checklist = Path(checklist).resolve()
    if not source_dir.is_dir():
        raise ValueError(f"source directory does not exist: {source_dir}")
    if output.suffix.lower() != ".zip":
        raise ValueError("output archive must use the .zip extension")
    if output == checklist:
        raise ValueError("output archive and checklist must be different files")
    root_name = validate_root_name(root_name)
    output.parent.mkdir(parents=True, exist_ok=True)
    checklist.parent.mkdir(parents=True, exist_ok=True)
    files = collect_files(source_dir, output, checklist)
    temporary = output.with_name(output.name + ".tmp")
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path, relative in files:
                archive.write(path, f"{root_name}/{relative}")
        summary = verify_package(temporary)
        temporary.replace(output)
    finally:
        if temporary.exists():
            temporary.unlink()
    summary["sha256"] = sha256_file(output)
    lines = [
        "项目交付校验清单",
        f"日期：{date.today().isoformat()}",
        "",
        f"压缩包：{output.name}",
        f"包内根目录：{root_name}/",
        f"文件数：{summary['file_count']}",
        f"解压后总大小：{summary['unpacked_bytes']} 字节",
        f"压缩包大小：{summary['package_bytes']} 字节",
        f"压缩包 SHA-256：{summary['sha256']}",
        "CRC 校验：通过",
        "",
        "边界：此清单只证明打包内容与压缩包完整，不证明电路正确、原生 DRC 通过、DFM 通过或实物测试完成。",
        "",
        "文件清单：",
    ]
    lines.extend(f"{item['name']}\t{item['bytes']} 字节" for item in summary["files"])
    checklist.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description="Build and verify a portable project delivery ZIP")
    parser.add_argument("source_dir")
    parser.add_argument("output")
    parser.add_argument("checklist")
    parser.add_argument("--root-name", default="project-delivery")
    args = parser.parse_args()
    try:
        summary = build_package(args.source_dir, args.output, args.checklist, args.root_name)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps({key: value for key, value in summary.items() if key != "files"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
