#!/usr/bin/env python3
"""Manifest-driven, read-only EDA evidence aggregation."""

from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path, PurePosixPath
import sys


def safe_relative(name: str) -> bool:
    if not isinstance(name, str) or not name:
        return False
    path = PurePosixPath(name)
    return not path.is_absolute() and ".." not in path.parts and "\\" not in name and ":" not in name


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return data


def collect_source_hashes(root: Path, names: list[str]) -> dict[str, str]:
    root = root.resolve()
    result: dict[str, str] = {}
    for name in names:
        if not safe_relative(name):
            raise ValueError(f"unsafe source path: {name}")
        path = (root / name).resolve()
        if path == root or not path.is_relative_to(root) or not path.is_file():
            raise ValueError(f"source missing or outside root: {name}")
        result[name] = sha256(path)
    return result


def _parse_time(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("generatedAt must be an ISO-8601 string")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("generatedAt must include timezone")
    return parsed


def validate_bindings(root: Path, evidence: dict, source_hashes: dict[str, str]) -> list[str]:
    errors: list[str] = []
    bindings = evidence.get("sourceSha256", {})
    if not isinstance(bindings, dict):
        return ["sourceSha256 must be an object"]
    for name, expected in bindings.items():
        if not safe_relative(name):
            errors.append(f"unsafe hash path: {name}")
        elif name not in source_hashes:
            errors.append(f"undeclared hash source: {name}")
        elif source_hashes[name] != expected:
            errors.append(f"source SHA-256 mismatch: {name}")
    return errors


def build_report(root: Path, manifest: dict) -> dict:
    errors: list[str] = []
    root = root.resolve()
    try:
        generated_at = _parse_time(manifest.get("generatedAt"))
    except ValueError as exc:
        generated_at = None
        errors.append(str(exc))

    sources = manifest.get("sources")
    evidence_names = manifest.get("evidence")
    required_gates = manifest.get("requiredGates")
    required_metrics = manifest.get("requiredMetrics", {})
    if not isinstance(sources, list) or not sources:
        errors.append("sources must be a nonempty array")
        sources = []
    if not isinstance(evidence_names, list) or not evidence_names:
        errors.append("evidence must be a nonempty array")
        evidence_names = []
    if not isinstance(required_gates, list):
        errors.append("requiredGates must be an array")
        required_gates = []
    if not isinstance(required_metrics, dict):
        errors.append("requiredMetrics must be an object")
        required_metrics = {}

    try:
        source_hashes = collect_source_hashes(root, sources)
    except ValueError as exc:
        source_hashes = {}
        errors.append(str(exc))

    gates: dict[str, dict] = {}
    evidence_payloads: list[dict] = []
    for name in evidence_names:
        if not safe_relative(name):
            errors.append(f"unsafe evidence path: {name}")
            continue
        path = (root / name).resolve()
        if path == root or not path.is_relative_to(root) or not path.is_file():
            errors.append(f"evidence missing or outside root: {name}")
            continue
        if generated_at and path.stat().st_mtime > generated_at.timestamp():
            errors.append(f"evidence newer than generatedAt: {name}")
        try:
            payload = load_json(path)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"invalid evidence {name}: {exc}")
            continue
        evidence_payloads.append(payload)
        errors.extend(validate_bindings(root, payload, source_hashes))
        for gate in payload.get("gates", []):
            if not isinstance(gate, dict) or not gate.get("id"):
                errors.append(f"invalid gate in {name}")
                continue
            gate_id = gate["id"]
            if gate_id in gates:
                errors.append(f"duplicate gate: {gate_id}")
                continue
            gates[gate_id] = gate
            if gate.get("status") != "pass":
                errors.append(f"gate not pass: {gate_id}")
            for evidence_path in gate.get("evidence", []):
                if not safe_relative(evidence_path):
                    errors.append(f"unsafe gate evidence path: {gate_id}/{evidence_path}")
                    continue
                gate_path = (root / evidence_path).resolve()
                if gate_path == root or not gate_path.is_relative_to(root) or not gate_path.is_file():
                    errors.append(f"gate evidence missing: {gate_id}/{evidence_path}")
                elif generated_at and gate_path.stat().st_mtime > generated_at.timestamp():
                    errors.append(f"gate evidence newer than generatedAt: {gate_id}/{evidence_path}")

    for gate_id in required_gates:
        if gate_id not in gates:
            errors.append(f"required gate missing: {gate_id}")
            continue
        metrics = gates[gate_id].get("metrics", {})
        for metric, expected in required_metrics.get(gate_id, {}).items():
            if metrics.get(metric) != expected:
                errors.append(f"metric mismatch: {gate_id}/{metric}")

    if generated_at:
        for name in sources:
            path = root / name
            if path.is_file() and path.stat().st_mtime > generated_at.timestamp():
                errors.append(f"source newer than generatedAt: {name}")

    return {
        "schema": "jpop-eda-evidence-summary.v1",
        "generatedAt": manifest.get("generatedAt"),
        "status": "fail" if errors else "pass",
        "sourceSha256": source_hashes,
        "evidenceFiles": evidence_names,
        "gates": list(gates.values()),
        "errorCount": len(errors),
        "errors": errors,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Aggregate EDA evidence without running EDA tools.")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = build_report(args.root, load_json(args.manifest))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        report = {"status": "fail", "errorCount": 1, "errors": [str(exc)]}
    if args.output.exists() and not args.overwrite:
        report = {"status": "fail", "errorCount": 1, "errors": [f"output exists: {args.output}"]}
    else:
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
