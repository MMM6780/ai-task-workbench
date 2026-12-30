#!/usr/bin/env python3
"""Read-only validator for company task evidence and W0-W12 state files."""

from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path, PurePosixPath
import sys


VALID_STATES = {
    "proposed",
    "approved",
    "ready",
    "running",
    "returned",
    "verifying",
    "accepted",
    "blocked",
    "rejected",
    "paused",
}
REQUIRED_GATES = [f"W{index}" for index in range(13)]
REQUIRED_RECORD_FIELDS = (
    "taskId",
    "owner",
    "input",
    "action",
    "output",
    "status",
    "blockers",
    "rollback",
    "generatedAt",
    "sourceSha256",
)


def safe_relative(name: str) -> bool:
    if not isinstance(name, str) or not name:
        return False
    path = PurePosixPath(name)
    return (
        not path.is_absolute()
        and ".." not in path.parts
        and "\\" not in name
        and ":" not in name
    )


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _valid_timestamp(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def validate_state(state: dict) -> list[str]:
    errors: list[str] = []
    if not isinstance(state, dict):
        return ["state must be a JSON object"]

    step_states = state.get("stepStates")
    if not isinstance(step_states, dict):
        return ["stepStates must be an object"]
    missing = [gate for gate in REQUIRED_GATES if gate not in step_states]
    if missing:
        errors.append(f"missing gates: {', '.join(missing)}")
    for gate, value in step_states.items():
        if gate not in REQUIRED_GATES:
            errors.append(f"unknown gate: {gate}")
        if value not in VALID_STATES:
            errors.append(f"invalid state for {gate}: {value!r}")

    current = state.get("currentStep")
    if current not in REQUIRED_GATES:
        errors.append(f"invalid currentStep: {current!r}")

    completed = state.get("completed")
    if not isinstance(completed, list):
        errors.append("completed must be an array")
        completed = []
    completed_ids = {
        item.get("id")
        for item in completed
        if isinstance(item, dict) and item.get("id")
    }
    for gate, value in step_states.items():
        if value == "accepted" and gate not in completed_ids:
            errors.append(f"accepted gate lacks completed evidence: {gate}")
    for item in completed:
        if not isinstance(item, dict):
            errors.append("completed entries must be objects")
            continue
        if item.get("state") == "accepted" and not item.get("evidence"):
            errors.append(f"accepted completed entry lacks evidence: {item.get('id')}")
    return errors


def validate_evidence(root: Path, record: dict) -> list[str]:
    errors: list[str] = []
    if not isinstance(record, dict):
        return ["evidence must be a JSON object"]
    root = root.resolve()

    for field in REQUIRED_RECORD_FIELDS:
        if field not in record:
            errors.append(f"missing field: {field}")
    if errors:
        return errors

    if not isinstance(record["taskId"], str) or not record["taskId"].strip():
        errors.append("taskId must be a nonempty string")
    if not isinstance(record["owner"], str) or not record["owner"].strip():
        errors.append("owner must be a nonempty string")
    if not isinstance(record["action"], str) or not record["action"].strip():
        errors.append("action must be a nonempty string")
    if not isinstance(record["rollback"], str) or not record["rollback"].strip():
        errors.append("rollback must be a nonempty string")
    if not _valid_timestamp(record["generatedAt"]):
        errors.append("generatedAt must be an ISO-8601 timestamp with timezone")

    for field in ("input", "output"):
        values = record[field]
        if not isinstance(values, list):
            errors.append(f"{field} must be an array")
            continue
        for name in values:
            if not safe_relative(name):
                errors.append(f"unsafe {field} path: {name!r}")
                continue
            path = (root / name).resolve()
            if path != root and not path.is_relative_to(root):
                errors.append(f"{field} path escapes root: {name}")
            elif field == "input" and not path.is_file():
                errors.append(f"input file missing: {name}")

    blockers = record["blockers"]
    if not isinstance(blockers, list):
        errors.append("blockers must be an array")
    elif record["status"] == "pass" and blockers:
        errors.append("pass evidence cannot contain blockers")

    bindings = record["sourceSha256"]
    if not isinstance(bindings, dict):
        errors.append("sourceSha256 must be an object")
        return errors
    for name, expected in bindings.items():
        if not safe_relative(name):
            errors.append(f"unsafe hash path: {name!r}")
            continue
        path = (root / name).resolve()
        if path != root and not path.is_relative_to(root):
            errors.append(f"hash path escapes root: {name}")
            continue
        if not path.is_file():
            errors.append(f"hash source missing: {name}")
            continue
        if not isinstance(expected, str) or len(expected) != 64:
            errors.append(f"invalid SHA-256 value: {name}")
            continue
        if sha256(path) != expected.lower():
            errors.append(f"SHA-256 mismatch: {name}")
    return errors


def _load_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return data


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Validate company state and evidence without modifying inputs.")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)

    try:
        state = _load_json(args.state)
        evidence = _load_json(args.evidence)
        errors = validate_state(state) + validate_evidence(args.root, evidence)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        errors = [str(exc)]

    report = {
        "status": "fail" if errors else "pass",
        "errorCount": len(errors),
        "errors": errors,
    }
    if args.output:
        if args.output.exists():
            report = {"status": "fail", "errorCount": 1, "errors": [f"output exists: {args.output}"]}
        else:
            args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
