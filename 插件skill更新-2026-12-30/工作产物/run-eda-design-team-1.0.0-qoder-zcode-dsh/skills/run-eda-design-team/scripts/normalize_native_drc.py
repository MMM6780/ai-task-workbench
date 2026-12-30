#!/usr/bin/env python3
"""Normalize an EasyEDA Pro native DRC response or CLI log into a compact report.

The raw payload may contain log text before/after the JSON object and may nest
violation details under result.nativeResult. Simplified result.violations and
detailed nativeResult leaves are de-duplicated by preferring result.violations.
This parser never runs DRC and never proves manufacturing compliance.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json_loose(path: Path):
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    decoder = json.JSONDecoder()
    last_error = None
    for index, char in enumerate(text):
        if char in "[{":
            try:
                value, _ = decoder.raw_decode(text[index:])
                return value
            except json.JSONDecodeError as exc:
                last_error = exc
    raise ValueError(f"no JSON value found in {path}: {last_error}")


def resolve_path(value: str, root: Path | None) -> Path:
    path = Path(value)
    if root is None:
        return path
    root = root.resolve()
    candidate = (root / path).resolve() if not path.is_absolute() else path.resolve()
    if candidate != root and not candidate.is_relative_to(root):
        raise ValueError(f"path escapes root: {value}")
    return candidate


def walk_error_leaves(node, output: list[dict]) -> None:
    if isinstance(node, list):
        for item in node:
            walk_error_leaves(item, output)
    elif isinstance(node, dict):
        if "errorObjType" in node or "explanation" in node:
            output.append(node)
        else:
            for value in node.values():
                walk_error_leaves(value, output)


def to_mil(value):
    if isinstance(value, (int, float)):
        return round(value / 10.0, 3)
    return None


def normalize_simplified(item: dict) -> dict:
    x = item.get("x")
    y = item.get("y")
    return {
        "rule": item.get("rule"),
        "ruleName": item.get("ruleName"),
        "objType": item.get("objType"),
        "net": item.get("net"),
        "message": item.get("message"),
        "objs": item.get("objs") if isinstance(item.get("objs"), list) else [],
        "globalIndex": item.get("globalIndex"),
        "xRaw": x,
        "yRaw": y,
        "xMil": to_mil(x),
        "yMil": to_mil(y),
        "source": "result.violations",
    }


def normalize_native_leaf(leaf: dict) -> dict:
    explanation = leaf.get("explanation") or {}
    if not isinstance(explanation, dict):
        explanation = {}
    data = explanation.get("errData") or leaf.get("errData") or {}
    if not isinstance(data, dict):
        data = {}
    position = data.get("position") or leaf.get("position") or {}
    if not isinstance(position, dict):
        position = {}
    x = position.get("x", data.get("x"))
    y = position.get("y", data.get("y"))
    return {
        "rule": data.get("rule") or data.get("ruleName") or leaf.get("rule"),
        "ruleName": data.get("ruleName"),
        "objType": leaf.get("errorObjType") or data.get("obj1Type"),
        "net": data.get("net"),
        "message": explanation.get("message") or leaf.get("message"),
        "objs": [value for value in (data.get("obj1"), data.get("obj2")) if value],
        "obj1Suffix": data.get("obj1Suffix"),
        "globalIndex": leaf.get("globalIndex"),
        "xRaw": x,
        "yRaw": y,
        "xMil": to_mil(x),
        "yMil": to_mil(y),
        "source": "nativeResult.violations",
    }


def normalize(payload) -> dict:
    if isinstance(payload, dict) and isinstance(payload.get("result"), dict):
        root = payload["result"]
    elif isinstance(payload, dict):
        root = payload
    else:
        raise ValueError("DRC payload must be a JSON object")
    native = root.get("nativeResult") if isinstance(root.get("nativeResult"), dict) else {}

    tool_errors = []
    for holder, label in ((root, "result"), (native, "nativeResult"), (payload if isinstance(payload, dict) else {}, "top")):
        for key in ("error", "errorMessage", "INTERNAL_ERROR"):
            value = holder.get(key) if isinstance(holder, dict) else None
            if value:
                tool_errors.append(f"{label}.{key}: {value}")
        message = holder.get("message") if isinstance(holder, dict) else None
        if isinstance(message, str) and any(token in message.upper() for token in ("INTERNAL_ERROR", "FAILED", "EXCEPTION", "TIMEOUT")):
            tool_errors.append(f"{label}.message: {message}")

    simplified_raw = root.get("violations")
    if not isinstance(simplified_raw, list):
        simplified_raw = []
    simplified = [normalize_simplified(item) for item in simplified_raw if isinstance(item, dict)]

    leaves: list[dict] = []
    if not simplified:
        walk_error_leaves(native.get("violations"), leaves)
    detailed = [normalize_native_leaf(leaf) for leaf in leaves]

    violations = simplified or detailed
    counts = root.get("counts") if isinstance(root.get("counts"), dict) else {}
    if not counts and violations:
        derived = {}
        for item in violations:
            key = str(item.get("rule") or item.get("objType") or "unknown")
            derived[key] = derived.get(key, 0) + 1
        counts = derived

    passed_value = root.get("passed")
    if passed_value is None and native:
        passed_value = native.get("passed")
    total_value = root.get("total")
    if total_value is None and native:
        total_value = native.get("total")
    if total_value is None:
        total_value = len(violations)

    passed = (
        passed_value is True
        and len(violations) == 0
        and total_value == 0
        and not tool_errors
    )
    if tool_errors:
        outcome = "error"
    elif passed:
        outcome = "pass"
    else:
        outcome = "fail"
    return {
        "status": outcome,
        "passed": passed,
        "reportedPassed": passed_value,
        "total": total_value,
        "counts": counts,
        "violations": violations,
        "violationCount": len(violations),
        "source": "result.violations" if simplified else ("nativeResult.violations" if detailed else "none"),
        "toolErrors": tool_errors,
        "coordinateNote": "xMil/yMil divide raw coordinates by 10 (observed EasyEDA Pro internal scale); raw values are preserved.",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Normalize an EasyEDA native DRC JSON/log response.")
    parser.add_argument("input", type=Path, help="Raw DRC response, log, or CLI output file")
    parser.add_argument("--max-violations", type=int, default=100, help="Cap violations printed in stdout summary (report has all)")
    parser.add_argument("--root", type=Path, help="Optional authorized root; all paths must stay inside it")
    parser.add_argument("--expect-source-sha256", help="Optional SHA-256 binding for the input file")
    parser.add_argument("--output", type=Path, help="Optional exclusive-create JSON report path")
    args = parser.parse_args(argv)

    root = args.root.resolve() if args.root else None
    try:
        if root is not None and not root.is_dir():
            raise ValueError(f"root is not a directory: {args.root}")
        input_path = resolve_path(str(args.input), root)
        if not input_path.is_file():
            raise ValueError(f"input missing: {input_path}")
        output_path = resolve_path(str(args.output), root) if args.output else None
        if output_path is not None and output_path.exists():
            raise FileExistsError(f"output exists: {output_path}")
        actual_sha = sha256_file(input_path)
        if args.expect_source_sha256 and actual_sha.lower() != args.expect_source_sha256.lower():
            raise ValueError(f"source SHA-256 mismatch: expected {args.expect_source_sha256.lower()}, got {actual_sha}")
        payload = load_json_loose(input_path)
        report = normalize(payload)
        report["input"] = {"path": str(input_path), "sha256": actual_sha, "bytes": input_path.stat().st_size}
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with output_path.open("x", encoding="utf-8") as stream:
                json.dump(report, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
        limit = max(0, args.max_violations)
        summary = {
            "status": report["status"],
            "passed": report["passed"],
            "reportedPassed": report["reportedPassed"],
            "total": report["total"],
            "counts": report["counts"],
            "violationCount": report["violationCount"],
            "source": report["source"],
            "toolErrors": report["toolErrors"],
            "firstViolations": report["violations"][:limit],
            "report": str(output_path) if output_path else None,
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if report["status"] == "pass" else 2
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "fail", "errors": [str(exc)]}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
