#!/usr/bin/env python3
"""Verify a delivered directory manifest, release ZIP, optional copy, and outer manifest.

Checks:
- SHA256SUMS.txt entries are safe relative paths, unique, exist, and match bytes.
- Every regular file in the delivered directory is listed (strict whitelist).
- Release ZIP has safe unique members, passes CRC, contains a single root, and
  every member matches the corresponding source file byte-for-byte.
- The ZIP copy of SHA256SUMS.txt is internally consistent with archive members.
- Optional --copy file has the same SHA-256 as the archive.
- Optional --release-manifest JSON matches common releaseZip/checks fields.
This proves bundle integrity and parity only, never electrical or manufacturing correctness.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import zipfile


MAX_ZIP_MEMBERS = 4096
MAX_ZIP_UNCOMPRESSED_BYTES = 512 * 1024 * 1024
MAX_ZIP_COMPRESSION_RATIO = 200
HASH_LINE = re.compile(r"^([0-9a-fA-F]{64}) [ *](.+)$")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_relative(name: str) -> bool:
    if not isinstance(name, str) or not name:
        return False
    path = PurePosixPath(name)
    return not path.is_absolute() and ".." not in path.parts and "\\" not in name and ":" not in name


def resolve_path(value: str, root: Path | None) -> Path:
    path = Path(value)
    if root is None:
        return path
    root = root.resolve()
    candidate = (root / path).resolve() if not path.is_absolute() else path.resolve()
    if candidate != root and not candidate.is_relative_to(root):
        raise ValueError(f"path escapes root: {value}")
    return candidate


def parse_manifest_text(text: str) -> tuple[dict[str, str], list[str]]:
    entries: dict[str, str] = {}
    errors: list[str] = []
    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.rstrip("\r")
        if not line.strip():
            continue
        match = HASH_LINE.match(line)
        if not match:
            errors.append(f"malformed manifest line {line_number}: {line[:80]}")
            continue
        digest, name = match.group(1).lower(), match.group(2)
        if not safe_relative(name):
            errors.append(f"unsafe manifest path line {line_number}: {name}")
            continue
        normalized = PurePosixPath(name).as_posix()
        if normalized in entries:
            errors.append(f"duplicate manifest path: {normalized}")
            continue
        entries[normalized] = digest
    return entries, errors


def verify_source(source_dir: Path, manifest_name: str) -> tuple[dict[str, str], dict]:
    errors: list[str] = []
    manifest_path = source_dir / manifest_name
    if not manifest_path.is_file():
        raise ValueError(f"manifest missing: {manifest_path}")
    entries, manifest_errors = parse_manifest_text(manifest_path.read_text(encoding="utf-8-sig"))
    errors.extend(manifest_errors)
    if not entries:
        errors.append("manifest has no valid entries")

    hash_results = []
    for name, expected in sorted(entries.items()):
        path = source_dir / name
        if not path.is_file():
            errors.append(f"listed file missing: {name}")
            continue
        actual = sha256_file(path)
        ok = actual == expected
        if not ok:
            errors.append(f"source hash mismatch: {name}")
        hash_results.append({"path": name, "expectedSha256": expected, "actualSha256": actual, "ok": ok})

    actual_files = []
    for path in sorted(source_dir.rglob("*")):
        if path.is_symlink():
            errors.append(f"symlink in source: {path.relative_to(source_dir).as_posix()}")
            continue
        if path.is_file():
            actual_files.append(path.relative_to(source_dir).as_posix())
    unlisted = sorted(name for name in actual_files if name not in entries and name != manifest_name)
    if unlisted:
        errors.extend(f"unlisted source file: {name}" for name in unlisted)

    report = {
        "directory": str(source_dir),
        "manifest": {"name": manifest_name, "sha256": sha256_file(manifest_path), "entryCount": len(entries)},
        "listedFileCount": len(entries),
        "actualFileCount": len(actual_files),
        "unlistedFiles": unlisted,
        "hashResults": hash_results,
        "errors": errors,
        "status": "pass" if not errors else "fail",
    }
    return entries, report


def inspect_archive(archive_path: Path) -> tuple[dict[str, bytes], list[zipfile.ZipInfo], list[str]]:
    errors: list[str] = []
    members: dict[str, bytes] = {}
    infos: list[zipfile.ZipInfo] = []
    try:
        with zipfile.ZipFile(archive_path) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ZIP_MEMBERS:
                return members, infos, [f"ZIP member count exceeds {MAX_ZIP_MEMBERS}"]
            if sum(info.file_size for info in infos) > MAX_ZIP_UNCOMPRESSED_BYTES:
                return members, infos, ["ZIP uncompressed size exceeds limit"]
            names = [info.filename for info in infos if not info.is_dir()]
            if len(names) != len(set(names)):
                errors.append("ZIP contains duplicate member names")
            for info in infos:
                name = info.filename
                if not safe_relative(name):
                    errors.append(f"unsafe ZIP member path: {name}")
                    continue
                if stat.S_ISLNK(info.external_attr >> 16):
                    errors.append(f"symlink ZIP member: {name}")
                    continue
                if info.is_dir():
                    continue
                if info.compress_size and info.file_size / info.compress_size > MAX_ZIP_COMPRESSION_RATIO:
                    errors.append(f"ZIP compression ratio too high: {name}")
                    continue
                try:
                    members[name] = archive.read(info)
                except (RuntimeError, zipfile.BadZipFile) as exc:
                    errors.append(f"ZIP member read failure {name}: {exc}")
            bad = archive.testzip()
            if bad:
                errors.append(f"ZIP CRC failure: {bad}")
    except (OSError, zipfile.BadZipFile) as exc:
        errors.append(f"ZIP unreadable: {exc}")
    return members, infos, errors


def infer_zip_root(members: dict[str, bytes]) -> str:
    if not members:
        return ""
    roots = set()
    for name in members:
        if "/" not in name:
            return ""
        roots.add(name.split("/", 1)[0])
    if len(roots) != 1:
        return ""
    return next(iter(roots)) + "/"


def verify_archive(
    archive_path: Path,
    source_dir: Path,
    source_entries: dict[str, str],
    manifest_name: str,
    zip_root: str | None = None,
) -> dict:
    errors: list[str] = []
    members, _, archive_errors = inspect_archive(archive_path)
    errors.extend(archive_errors)
    root = (zip_root.rstrip("/") + "/") if zip_root else infer_zip_root(members)
    if not root:
        errors.append("cannot infer a single ZIP root; pass --zip-root")
    if root and any(not name.startswith(root) for name in members):
        errors.append(f"ZIP member outside root {root!r}")
    relative_members = {
        name[len(root):]: data for name, data in members.items() if name.startswith(root)
    } if root else {}

    inner_manifest_name = root + manifest_name
    inner_manifest_present = inner_manifest_name in members
    if not inner_manifest_present:
        errors.append(f"ZIP missing inner manifest: {manifest_name}")
    inner_entries: dict[str, str] = {}
    inner_hash_results = []
    if inner_manifest_present:
        inner_text = members[inner_manifest_name].decode("utf-8-sig", errors="replace")
        inner_entries, inner_errors = parse_manifest_text(inner_text)
        errors.extend(f"inner manifest: {message}" for message in inner_errors)
        if inner_manifest_name != f"{root}{manifest_name}":
            errors.append("inner manifest path mismatch")
        for name, expected in sorted(inner_entries.items()):
            payload = relative_members.get(name)
            if payload is None:
                errors.append(f"inner manifest file missing from ZIP: {name}")
                continue
            actual = sha256_bytes(payload)
            ok = actual == expected
            if not ok:
                errors.append(f"inner manifest hash mismatch: {name}")
            inner_hash_results.append({"path": name, "expectedSha256": expected, "actualSha256": actual, "ok": ok})
        extra_inner = sorted(name for name in relative_members if name not in inner_entries and name != manifest_name)
        if extra_inner:
            errors.extend(f"ZIP member not in inner manifest: {name}" for name in extra_inner)

    parity_results = []
    source_names = set(source_entries)
    member_names = {name for name in relative_members if name != manifest_name}
    for name in sorted(source_names | member_names):
        source_payload = (source_dir / name).read_bytes() if (source_dir / name).is_file() else None
        member_payload = relative_members.get(name)
        ok = source_payload is not None and member_payload is not None and source_payload == member_payload
        if source_payload is None:
            errors.append(f"ZIP member has no source file: {name}")
        elif member_payload is None:
            errors.append(f"source file missing from ZIP: {name}")
        elif not ok:
            errors.append(f"ZIP member differs from source: {name}")
        parity_results.append({
            "path": name,
            "sourceSha256": sha256_bytes(source_payload) if source_payload is not None else None,
            "zipSha256": sha256_bytes(member_payload) if member_payload is not None else None,
            "ok": ok,
        })
    inner_matches_source = (
        inner_manifest_name in members
        and (source_dir / manifest_name).is_file()
        and members[inner_manifest_name] == (source_dir / manifest_name).read_bytes()
    )
    if inner_manifest_present and not inner_matches_source:
        errors.append("inner manifest bytes differ from source manifest")

    return {
        "archive": str(archive_path),
        "archiveSha256": sha256_file(archive_path) if archive_path.is_file() else None,
        "archiveBytes": archive_path.stat().st_size if archive_path.is_file() else None,
        "zipEntryCount": len(members),
        "zipRoot": root,
        "crcOk": not any("CRC" in message for message in archive_errors),
        "innerManifestVerified": sum(1 for item in inner_hash_results if item["ok"]),
        "innerManifestLines": len(inner_entries),
        "innerManifestMatchesSource": inner_matches_source,
        "innerHashResults": inner_hash_results,
        "parityResults": parity_results,
        "errors": errors,
        "status": "pass" if not errors else "fail",
    }


def verify_release_manifest(path: Path, archive_report: dict, manifest_name: str) -> dict:
    errors: list[str] = []
    try:
        manifest = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        return {"path": str(path), "errors": [f"release manifest unreadable: {exc}"], "status": "fail"}
    if not isinstance(manifest, dict):
        return {"path": str(path), "errors": ["release manifest must be a JSON object"], "status": "fail"}
    release = manifest.get("releaseZip")
    if not isinstance(release, dict):
        errors.append("release manifest missing releaseZip object")
    else:
        archive_name = Path(str(release.get("file", ""))).name
        if archive_name and archive_name != Path(str(archive_report.get("archive", ""))).name:
            errors.append(f"release manifest file {archive_name} != archive {Path(str(archive_report.get('archive', ''))).name}")
        if release.get("sha256") and str(release["sha256"]).lower() != str(archive_report.get("archiveSha256") or "").lower():
            errors.append("release manifest sha256 mismatch")
        if release.get("bytes") is not None and release.get("bytes") != archive_report.get("archiveBytes"):
            errors.append("release manifest bytes mismatch")
        if release.get("zipEntries") is not None and release.get("zipEntries") != archive_report.get("zipEntryCount"):
            errors.append("release manifest zipEntries mismatch")
        if release.get("innerManifestLines") is not None and release.get("innerManifestLines") != archive_report.get("innerManifestLines"):
            errors.append("release manifest innerManifestLines mismatch")
        if release.get("innerManifestVerified") is not None and release.get("innerManifestVerified") != archive_report.get("innerManifestVerified"):
            errors.append("release manifest innerManifestVerified mismatch")
        if release.get("innerManifestAllOk") is False:
            errors.append("release manifest innerManifestAllOk is false")
        entries = release.get("entries")
        if isinstance(entries, list):
            expected_prefix = archive_report.get("zipRoot") or ""
            manifest_entries = set(str(item) for item in entries)
            # The archive report exposes relative names through parity/inner results; rebuild from them.
            archive_entries = set()
            for item in archive_report.get("innerHashResults", []):
                archive_entries.add(expected_prefix + item["path"])
            archive_entries.add(expected_prefix + manifest_name)
            if manifest_entries != archive_entries:
                errors.append("release manifest entries differ from ZIP members")
        elif entries is not None:
            errors.append("release manifest entries must be an array")
    checks = manifest.get("checks")
    if isinstance(checks, dict):
        for key, value in checks.items():
            if value is not True:
                errors.append(f"release manifest check {key} is not true")
    elif checks is not None:
        errors.append("release manifest checks must be an object")
    return {"path": str(path), "errors": errors, "status": "pass" if not errors else "fail"}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Verify delivered source manifest, release ZIP, copy and manifest parity.")
    parser.add_argument("--source", type=Path, required=True, help="Delivered source directory")
    parser.add_argument("--manifest-name", default="SHA256SUMS.txt")
    parser.add_argument("--archive", type=Path, help="Release ZIP to verify against source")
    parser.add_argument("--zip-root", help="Required root prefix inside ZIP (default: infer single root)")
    parser.add_argument("--copy", type=Path, help="Optional copied archive (e.g. Downloads) to compare by SHA-256")
    parser.add_argument("--release-manifest", type=Path, help="Optional outer release manifest JSON to cross-check")
    parser.add_argument("--expect-archive-sha256", help="Optional expected SHA-256 for the archive")
    parser.add_argument("--root", type=Path, help="Optional authorized root; all paths must stay inside it")
    parser.add_argument("--output", type=Path, help="Optional exclusive-create JSON report path")
    args = parser.parse_args(argv)

    root = args.root.resolve() if args.root else None
    try:
        if root is not None and not root.is_dir():
            raise ValueError(f"root is not a directory: {args.root}")
        source_dir = resolve_path(str(args.source), root)
        if not source_dir.is_dir():
            raise ValueError(f"source directory missing: {source_dir}")
        archive_path = resolve_path(str(args.archive), root) if args.archive else None
        copy_path = resolve_path(str(args.copy), root) if args.copy else None
        release_manifest_path = resolve_path(str(args.release_manifest), root) if args.release_manifest else None
        output_path = resolve_path(str(args.output), root) if args.output else None
        if output_path is not None and output_path.exists():
            raise FileExistsError(f"output exists: {output_path}")
        if not safe_relative(args.manifest_name):
            raise ValueError(f"unsafe manifest name: {args.manifest_name}")
        if archive_path is not None and not archive_path.is_file():
            raise ValueError(f"archive missing: {archive_path}")
        if copy_path is not None and not copy_path.is_file():
            raise ValueError(f"copy missing: {copy_path}")
        if release_manifest_path is not None and not release_manifest_path.is_file():
            raise ValueError(f"release manifest missing: {release_manifest_path}")

        entries, source_report = verify_source(source_dir, args.manifest_name)
        report = {"source": source_report, "archive": None, "copy": None, "releaseManifest": None, "errors": []}
        report["errors"].extend(source_report["errors"])
        if archive_path is not None:
            archive_report = verify_archive(archive_path, source_dir, entries, args.manifest_name, args.zip_root)
            report["archive"] = archive_report
            report["errors"].extend(archive_report["errors"])
            if args.expect_archive_sha256 and (archive_report["archiveSha256"] or "").lower() != args.expect_archive_sha256.lower():
                report["errors"].append(
                    f"archive SHA-256 mismatch: expected {args.expect_archive_sha256.lower()}, got {archive_report['archiveSha256']}"
                )
            if release_manifest_path is not None:
                manifest_report = verify_release_manifest(release_manifest_path, archive_report, args.manifest_name)
                report["releaseManifest"] = manifest_report
                report["errors"].extend(manifest_report["errors"])
        elif release_manifest_path is not None:
            report["errors"].append("--release-manifest requires --archive")
        if copy_path is not None:
            if archive_path is None:
                report["errors"].append("--copy requires --archive")
            else:
                copy_sha = sha256_file(copy_path)
                archive_sha = report["archive"]["archiveSha256"]
                copy_ok = copy_sha == archive_sha
                report["copy"] = {
                    "path": str(copy_path),
                    "sha256": copy_sha,
                    "archiveSha256": archive_sha,
                    "bytes": copy_path.stat().st_size,
                    "ok": copy_ok,
                }
                if not copy_ok:
                    report["errors"].append("copy SHA-256 differs from archive")
        report["status"] = "pass" if not report["errors"] else "fail"
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with output_path.open("x", encoding="utf-8") as stream:
                json.dump(report, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
        archive_summary = None
        if report["archive"]:
            archive_summary = {
                key: report["archive"][key]
                for key in (
                    "archiveSha256", "archiveBytes", "zipEntryCount", "zipRoot", "crcOk",
                    "innerManifestVerified", "innerManifestLines", "innerManifestMatchesSource", "status",
                )
            }
        summary = {
            "status": report["status"],
            "source": {
                "listedFileCount": report["source"]["listedFileCount"],
                "actualFileCount": report["source"]["actualFileCount"],
                "manifestEntryCount": report["source"]["manifest"]["entryCount"],
                "unlistedFiles": report["source"]["unlistedFiles"],
                "hashOk": sum(1 for item in report["source"]["hashResults"] if item["ok"]),
                "status": report["source"]["status"],
            },
            "archive": archive_summary,
            "copy": report["copy"],
            "releaseManifest": report["releaseManifest"] and {
                "status": report["releaseManifest"]["status"],
                "errors": report["releaseManifest"]["errors"],
            },
            "errors": report["errors"],
            "report": str(output_path) if output_path else None,
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if report["status"] == "pass" else 2
    except (OSError, ValueError, zipfile.BadZipFile, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "fail", "errors": [str(exc)]}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
