#!/usr/bin/env python3
"""Manifest-driven, fail-closed release packaging."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import sys
import tempfile
import zipfile


MAX_ZIP_MEMBERS = 4096
MAX_ZIP_UNCOMPRESSED_BYTES = 512 * 1024 * 1024
MAX_ZIP_COMPRESSION_RATIO = 200


class ZipContents(dict):
    def __init__(self):
        super().__init__()
        self.errors: list[str] = []


def safe_relative(name: str) -> bool:
    if not isinstance(name, str) or not name:
        return False
    path = PurePosixPath(name)
    return not path.is_absolute() and ".." not in path.parts and "\\" not in name and ":" not in name


def safe_source_path(root: Path, name: str) -> bool:
    if not safe_relative(name):
        return False
    try:
        root = root.resolve()
        path = (root / name).resolve()
    except OSError:
        return False
    return path != root and path.is_relative_to(root)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inspect_zip(path: Path, expected_root: str | None = None) -> ZipContents:
    contents = ZipContents()
    if not path.is_file():
        contents.errors.append(f"ZIP missing: {path}")
        return contents
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ZIP_MEMBERS:
                contents.errors.append(f"member count exceeds {MAX_ZIP_MEMBERS}")
                return contents
            if sum(info.file_size for info in infos) > MAX_ZIP_UNCOMPRESSED_BYTES:
                contents.errors.append("uncompressed size exceeds limit")
                return contents
            names = [info.filename for info in infos if not info.is_dir()]
            if len(names) != len(set(names)):
                contents.errors.append("duplicate member names")
            for info in infos:
                name = info.filename
                if not safe_relative(name):
                    contents.errors.append(f"unsafe member path: {name}")
                    continue
                if expected_root and not name.startswith(expected_root):
                    contents.errors.append(f"wrong root: {name}")
                if stat.S_ISLNK(info.external_attr >> 16):
                    contents.errors.append(f"symlink member: {name}")
                    continue
                if info.is_dir():
                    continue
                if info.compress_size and info.file_size / info.compress_size > MAX_ZIP_COMPRESSION_RATIO:
                    contents.errors.append(f"compression ratio too high: {name}")
                    continue
                contents[name] = archive.read(info)
            bad = archive.testzip()
            if bad:
                contents.errors.append(f"CRC failure: {bad}")
    except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
        contents.errors.append(str(exc))
    return contents


def _load_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return data


def run_check(root: Path, manifest: dict) -> dict:
    root = root.resolve()
    errors: list[str] = []
    archive = root / manifest.get("archive", "")
    if not safe_relative(manifest.get("archive", "")):
        errors.append("archive name is unsafe")
    if archive.exists():
        errors.append(f"archive exists: {archive.name}")

    verification_name = manifest.get("verification", "")
    if not safe_relative(verification_name):
        errors.append("verification path is unsafe")
    else:
        verification_path = root / verification_name
        if not verification_path.is_file():
            errors.append("verification file missing")
        else:
            try:
                if _load_json(verification_path).get("status") != "pass":
                    errors.append("verification status is not pass")
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                errors.append(f"verification invalid: {exc}")

    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        errors.append("files must be a nonempty array")
        files = []
    for name in files:
        if not safe_source_path(root, name):
            errors.append(f"unsafe or missing source: {name}")
        elif not (root / name).is_file() or (root / name).stat().st_size == 0:
            errors.append(f"source missing or empty: {name}")

    downloads = manifest.get("downloads", {})
    if downloads.get("enabled"):
        directory = downloads.get("directory")
        if not safe_relative(directory):
            errors.append("Downloads directory is unsafe")
        else:
            for target in downloads.get("targets", []):
                destination = Path(target.get("destination", ""))
                if destination.parent != root / directory:
                    errors.append(f"Downloads target outside directory: {destination}")
                if destination.exists():
                    errors.append(f"Downloads target exists: {destination}")
    return {"status": "fail" if errors else "pass", "errors": errors}


def _generated_checklist(files: list[str], root: Path, self_name: str) -> bytes:
    lines = ["Release checklist"]
    for name in files:
        if name == self_name:
            continue
        path = root / name
        lines.append(f"{name}\t{path.stat().st_size}\t{sha256(path)}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def build(root: Path, manifest: dict) -> dict:
    root = root.resolve()
    archive_path = root / manifest["archive"]
    if archive_path.exists():
        raise FileExistsError(archive_path)
    check = run_check(root, manifest)
    if check["status"] != "pass":
        raise RuntimeError("; ".join(check["errors"]))

    root_name = manifest["rootDirectory"]
    if not root_name.endswith("/"):
        root_name += "/"
    files = list(manifest["files"])
    generated = list(manifest.get("generatedFiles", []))
    for name in generated:
        if not safe_relative(name) or name in files:
            raise ValueError(f"invalid generated file: {name}")

    with zipfile.ZipFile(archive_path, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in files:
            archive.write(root / name, root_name + name)
        for name in generated:
            archive.writestr(root_name + name, _generated_checklist(files, root, name))

    contents = inspect_zip(archive_path, root_name)
    expected = {root_name + name for name in files + generated}
    if set(contents) != expected:
        contents.errors.append("archive members differ from manifest")
    for name in files:
        if contents.get(root_name + name) != (root / name).read_bytes():
            contents.errors.append(f"member bytes differ: {name}")
    if contents.errors:
        raise RuntimeError("; ".join(contents.errors))

    deliveries = []
    downloads = manifest.get("downloads", {})
    if downloads.get("enabled"):
        for target in downloads.get("targets", []):
            source_name = target["source"]
            destination = Path(target["destination"])
            if destination.exists():
                raise FileExistsError(destination)
            if source_name in generated:
                data = _generated_checklist(files, root, source_name)
                digest = hashlib.sha256(data).hexdigest()
                with destination.open("xb") as stream:
                    stream.write(data)
            else:
                if not safe_source_path(root, source_name):
                    raise ValueError(f"unsafe Downloads source: {source_name}")
                source = archive_path if source_name == manifest["archive"] else root / source_name
                digest = sha256(source)
                with source.open("rb") as src, destination.open("xb") as dst:
                    for chunk in iter(lambda: src.read(1024 * 1024), b""):
                        dst.write(chunk)
            if sha256(destination) != digest:
                raise RuntimeError(f"Downloads hash mismatch: {destination}")
            deliveries.append({"destination": str(destination), "sha256": digest})
    return {
        "status": "pass",
        "archive": str(archive_path),
        "sha256": sha256(archive_path),
        "fileCount": len(contents),
        "downloads": deliveries,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Check or build a manifest-driven release package.")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--build", action="store_true")
    args = parser.parse_args(argv)
    try:
        manifest = _load_json(args.manifest)
        result = run_check(args.root, manifest) if args.check else build(args.root, manifest)
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile) as exc:
        result = {"status": "fail", "errors": [str(exc)]}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "pass" else 2


if __name__ == "__main__":
    sys.exit(main())
