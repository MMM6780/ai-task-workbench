#!/usr/bin/env python3
"""Audit exported PDF/JSON text for missing expected strings or garbling.

Works on real PDFs through PyMuPDF when installed, or on an offline
{"file.pdf": "text" | ["page text", ...]} JSON manifest. Pass the frozen
title-block strings through --expect-map so mojibake such as a corrupted
Chinese title block fails explicitly instead of relying on font appearance.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
from pathlib import Path
import re
import sys


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_path(value: str, root: Path | None) -> Path:
    path = Path(value)
    if root is None:
        return path
    root = root.resolve()
    candidate = (root / path).resolve() if not path.is_absolute() else path.resolve()
    if candidate != root and not candidate.is_relative_to(root):
        raise ValueError(f"path escapes root: {value}")
    return candidate


def extract_pdf_pages(path: Path) -> list[str]:
    try:
        import pymupdf
    except ImportError:
        try:
            import fitz as pymupdf
        except ImportError as exc:
            raise ValueError("PyMuPDF is not installed; use --text-json for offline text audit") from exc
    document = pymupdf.open(str(path))
    try:
        return [page.get_text("text") or "" for page in document]
    finally:
        document.close()


def normalize_text_pages(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return value
    raise ValueError("--text-json values must be a string or an array of page strings")


def load_text_json(path: Path) -> dict[str, list[str]]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not data:
        raise ValueError("--text-json must be a nonempty object mapping file name to text pages")
    return {str(name): normalize_text_pages(text) for name, text in data.items()}


def load_expect_map(path: Path | None, option: str) -> dict[str, list[str]]:
    if path is None:
        return {}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"{option} must be an object mapping file name/stem/* to string or array")
    result: dict[str, list[str]] = {}
    for key, value in data.items():
        if isinstance(value, str):
            result[str(key)] = [value]
        elif isinstance(value, list) and all(isinstance(item, str) for item in value):
            result[str(key)] = list(value)
        else:
            raise ValueError(f"{option} entry {key!r} must be a string or string array")
    return result


def match_map_entries(label: str, mapping: dict[str, list[str]]) -> tuple[list[str], list[str]]:
    path = Path(label)
    candidates = [label.replace("\\", "/"), path.name, path.stem]
    matched: list[str] = []
    values: list[str] = []
    for key, key_values in mapping.items():
        if any(fnmatch.fnmatchcase(candidate, key) for candidate in candidates):
            matched.append(key)
            values.extend(key_values)
    return matched, values


def audit_files(
    files: dict[str, list[str]],
    expect_map: dict[str, list[str]],
    forbid_map: dict[str, list[str]],
    ignore_case: bool = False,
    include_text: bool = False,
) -> dict:
    if not files:
        raise ValueError("no input files")
    file_results = []
    all_errors = []
    matched_expect_keys = set()
    matched_forbid_keys = set()

    compiled_forbid: dict[str, list[tuple[str, re.Pattern]]] = {}
    for key, patterns in forbid_map.items():
        compiled = []
        for pattern in patterns:
            try:
                compiled.append((pattern, re.compile(pattern, re.IGNORECASE if ignore_case else 0)))
            except re.error as exc:
                raise ValueError(f"invalid forbid regex {pattern!r}: {exc}") from exc
        compiled_forbid[key] = compiled

    for label, pages in files.items():
        if not pages or all(not page for page in pages):
            all_errors.append(f"{label}: no extractable text")
        expect_keys, expected = match_map_entries(label, expect_map)
        matched_expect_keys.update(expect_keys)
        forbid_keys, _ = match_map_entries(label, {key: [] for key in compiled_forbid})
        matched_forbid_keys.update(forbid_keys)
        forbid_patterns: list[tuple[str, re.Pattern]] = []
        for key in forbid_keys:
            forbid_patterns.extend(compiled_forbid.get(key, []))
        full_text = "\n".join(pages)
        haystack = full_text.lower() if ignore_case else full_text
        missing = []
        for needle in expected:
            target = needle.lower() if ignore_case else needle
            if target not in haystack:
                missing.append(needle)
        forbidden_hits = []
        for pattern_text, pattern in forbid_patterns:
            for match in pattern.finditer(full_text):
                forbidden_hits.append({"pattern": pattern_text, "match": match.group(0), "offset": match.start()})
        replacement_count = full_text.count("\ufffd")
        result = {
            "file": label,
            "pageCount": len(pages),
            "chars": len(full_text),
            "emptyPages": sum(1 for page in pages if not page.strip()),
            "missingExpectations": missing,
            "replacementChars": replacement_count,
            "forbiddenHits": forbidden_hits,
            "textSha256": hashlib.sha256(full_text.encode("utf-8")).hexdigest(),
            "status": "pass" if not missing and not forbidden_hits and replacement_count == 0 and full_text else "fail",
        }
        if include_text:
            result["pages"] = pages
        file_results.append(result)

    stale_expect = sorted(set(expect_map) - matched_expect_keys)
    stale_forbid = sorted(set(compiled_forbid) - matched_forbid_keys)
    for key in stale_expect:
        all_errors.append(f"expect-map key matched no input file: {key}")
    for key in stale_forbid:
        all_errors.append(f"forbid-map key matched no input file: {key}")
    for result in file_results:
        if result["status"] != "pass":
            all_errors.append(
                f"{result['file']}: missing={len(result['missingExpectations'])} "
                f"replacement={result['replacementChars']} forbidden={len(result['forbiddenHits'])}"
            )
    status = "pass" if not all_errors else "fail"
    return {"status": status, "fileCount": len(file_results), "files": file_results, "errors": all_errors}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Audit exported PDF/JSON text against expected strings.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--pdf", nargs="+", type=Path, help="One or more PDF files to extract")
    source.add_argument("--text-json", type=Path, help="Offline extracted-text JSON mapping file name to text pages")
    parser.add_argument("--expect-map", type=Path, help="JSON mapping file name/stem/* to required substrings")
    parser.add_argument("--forbid-map", type=Path, help="JSON mapping file name/stem/* to forbidden regex patterns")
    parser.add_argument("--ignore-case", action="store_true")
    parser.add_argument("--include-text", action="store_true", help="Include extracted page text in the report")
    parser.add_argument("--root", type=Path, help="Optional authorized root; all paths must stay inside it")
    parser.add_argument("--expect-source-sha256", help="Optional SHA-256 binding; allowed only with one PDF or text-json")
    parser.add_argument("--output", type=Path, help="Optional exclusive-create JSON report path")
    args = parser.parse_args(argv)

    root = args.root.resolve() if args.root else None
    try:
        if root is not None and not root.is_dir():
            raise ValueError(f"root is not a directory: {args.root}")
        output_path = resolve_path(str(args.output), root) if args.output else None
        if output_path is not None and output_path.exists():
            raise FileExistsError(f"output exists: {output_path}")
        expect_map = load_expect_map(resolve_path(str(args.expect_map), root) if args.expect_map else None, "expect-map")
        forbid_map = load_expect_map(resolve_path(str(args.forbid_map), root) if args.forbid_map else None, "forbid-map")

        inputs = []
        if args.pdf:
            pdf_paths = [resolve_path(str(path), root) for path in args.pdf]
            for path in pdf_paths:
                if not path.is_file():
                    raise ValueError(f"PDF missing: {path}")
            if args.expect_source_sha256 and len(pdf_paths) != 1:
                raise ValueError("--expect-source-sha256 requires exactly one PDF")
            actual_sha = sha256_file(pdf_paths[0]) if args.expect_source_sha256 else None
            if args.expect_source_sha256 and actual_sha.lower() != args.expect_source_sha256.lower():
                raise ValueError(f"source SHA-256 mismatch: expected {args.expect_source_sha256.lower()}, got {actual_sha}")
            files = {}
            for path in pdf_paths:
                label = path.name
                if label in files:
                    label = str(path)
                files[label] = extract_pdf_pages(path)
                inputs.append({"path": str(path), "sha256": sha256_file(path), "bytes": path.stat().st_size})
        else:
            text_path = resolve_path(str(args.text_json), root)
            if not text_path.is_file():
                raise ValueError(f"text JSON missing: {text_path}")
            actual_sha = sha256_file(text_path)
            if args.expect_source_sha256 and actual_sha.lower() != args.expect_source_sha256.lower():
                raise ValueError(f"source SHA-256 mismatch: expected {args.expect_source_sha256.lower()}, got {actual_sha}")
            files = load_text_json(text_path)
            inputs.append({"path": str(text_path), "sha256": actual_sha, "bytes": text_path.stat().st_size})

        report = audit_files(files, expect_map, forbid_map, args.ignore_case, args.include_text)
        report["inputs"] = inputs
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with output_path.open("x", encoding="utf-8") as stream:
                json.dump(report, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
        summary = {
            "status": report["status"],
            "fileCount": report["fileCount"],
            "files": [
                {
                    "file": item["file"],
                    "pageCount": item["pageCount"],
                    "chars": item["chars"],
                    "missingExpectations": item["missingExpectations"],
                    "replacementChars": item["replacementChars"],
                    "forbiddenHits": item["forbiddenHits"],
                    "status": item["status"],
                }
                for item in report["files"]
            ],
            "errors": report["errors"],
            "report": str(output_path) if output_path else None,
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if report["status"] == "pass" else 2
    except (OSError, ValueError, json.JSONDecodeError, RuntimeError) as exc:
        print(json.dumps({"status": "fail", "errors": [str(exc)]}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
