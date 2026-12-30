#!/usr/bin/env python3
"""Read-only validation of EDA tool contracts and acceptance records."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys


TOOL_FIELDS = (
    "name", "version", "purpose", "inputs", "outputs", "readOnlyDefault",
    "mutations", "allowedRoots", "hashBindings", "atomicWritePolicy",
    "exitCodes", "tests", "limitations",
)
ACCEPTANCE_FIELDS = (
    "schemaVersion", "designIntent", "sourceSha256", "nativeDrc",
    "independentStatic", "netlist", "derivedArtifacts", "deviations", "tests",
)
DEVIATION_FIELDS = (
    "findingId", "technicalBasis", "residualRisk", "closureCondition",
    "owner", "status", "reopenTrigger",
)
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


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


def validate_contract(contract: dict) -> list[str]:
    errors: list[str] = []
    if not isinstance(contract, dict):
        return ["tool contract must be an object"]
    for field in TOOL_FIELDS:
        if field not in contract:
            errors.append(f"missing tool field: {field}")
    if errors:
        return errors

    if not isinstance(contract["name"], str) or not re.fullmatch(r"[a-z0-9-]+", contract["name"]):
        errors.append("tool name must be lowercase hyphen-case")
    if not isinstance(contract["version"], str) or not SEMVER.fullmatch(contract["version"]):
        errors.append("tool version must be semantic version x.y.z")
    if not isinstance(contract["purpose"], str) or not contract["purpose"].strip():
        errors.append("purpose must be nonempty")
    for field in ("inputs", "outputs", "mutations", "allowedRoots", "hashBindings", "tests", "limitations"):
        if not isinstance(contract[field], list):
            errors.append(f"{field} must be an array")
    if not isinstance(contract["readOnlyDefault"], bool):
        errors.append("readOnlyDefault must be boolean")
    elif contract["readOnlyDefault"] is False and not contract["mutations"]:
        errors.append("mutating tool must declare mutations")
    elif contract["readOnlyDefault"] is True and contract["mutations"]:
        errors.append("read-only default cannot declare mutations")
    if not isinstance(contract["atomicWritePolicy"], str) or not contract["atomicWritePolicy"].strip():
        errors.append("atomicWritePolicy must be nonempty")
    if not isinstance(contract["exitCodes"], dict) or not contract["exitCodes"]:
        errors.append("exitCodes must be a nonempty object")
    for name in contract["allowedRoots"] + contract["hashBindings"]:
        if not safe_relative(name):
            errors.append(f"unsafe tool path: {name!r}")
    required_tests = {"success", "invalid input", "hash mismatch", "path escape", "overwrite refusal"}
    missing_tests = required_tests - set(contract["tests"])
    if missing_tests:
        errors.append(f"missing required test classes: {', '.join(sorted(missing_tests))}")
    return errors


def validate_acceptance(root: Path, acceptance: dict) -> list[str]:
    errors: list[str] = []
    if not isinstance(acceptance, dict):
        return ["acceptance must be an object"]
    for field in ACCEPTANCE_FIELDS:
        if field not in acceptance:
            errors.append(f"missing acceptance field: {field}")
    if errors:
        return errors
    root = root.resolve()

    if acceptance.get("schemaVersion") != 1:
        errors.append("unsupported acceptance schemaVersion")
    if not safe_relative(acceptance.get("designIntent", "")):
        errors.append("designIntent path is unsafe")

    native = acceptance["nativeDrc"]
    if not isinstance(native, dict):
        errors.append("nativeDrc must be an object")
    else:
        if native.get("executed") is not True:
            errors.append("nativeDrc.executed must be true for acceptance")
        if native.get("passed") is not True:
            errors.append("nativeDrc.passed must be true")
        if native.get("violations") != 0:
            errors.append("nativeDrc.violations must be 0")

    static = acceptance["independentStatic"]
    if not isinstance(static, dict) or static.get("executed") is not True:
        errors.append("independentStatic must be executed")
    elif static.get("violations") != 0:
        errors.append("independentStatic.violations must be 0")

    netlist = acceptance["netlist"]
    if not isinstance(netlist, dict):
        errors.append("netlist must be an object")
    else:
        expected = netlist.get("expectedPads")
        matched = netlist.get("matchedPads")
        if type(expected) is not int or type(matched) is not int:
            errors.append("netlist pad counts must be integers")
        elif expected != matched:
            errors.append("netlist matchedPads must equal expectedPads")
        if type(netlist.get("connectedNets")) is not int or netlist.get("connectedNets", -1) < 0:
            errors.append("connectedNets must be a nonnegative integer")

    tests = acceptance["tests"]
    if not isinstance(tests, dict):
        errors.append("tests must be an object")
    else:
        if type(tests.get("run")) is not int or tests.get("run", 0) <= 0:
            errors.append("tests.run must be positive")
        if tests.get("failures") != 0 or tests.get("errors") != 0:
            errors.append("tests must have zero failures and errors")

    deviations = acceptance["deviations"]
    if not isinstance(deviations, list):
        errors.append("deviations must be an array")
    else:
        for index, deviation in enumerate(deviations):
            if not isinstance(deviation, dict):
                errors.append(f"deviation {index} must be an object")
                continue
            for field in DEVIATION_FIELDS:
                if not deviation.get(field):
                    errors.append(f"deviation {index} missing {field}")

    artifacts = acceptance["derivedArtifacts"]
    if not isinstance(artifacts, list):
        errors.append("derivedArtifacts must be an array")
    else:
        for name in artifacts:
            if not safe_relative(name):
                errors.append(f"unsafe derived artifact path: {name!r}")

    bindings = acceptance["sourceSha256"]
    if not isinstance(bindings, dict):
        errors.append("sourceSha256 must be an object")
    else:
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
            if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
                errors.append(f"invalid SHA-256: {name}")
            elif sha256(path) != expected:
                errors.append(f"SHA-256 mismatch: {name}")
    return errors


def _load_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return data


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Validate EDA tool and acceptance contracts.")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--contract", type=Path)
    parser.add_argument("--acceptance", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)

    errors: list[str] = []
    try:
        if args.contract:
            errors.extend(validate_contract(_load_json(args.contract)))
        if args.acceptance:
            errors.extend(validate_acceptance(args.root, _load_json(args.acceptance)))
        if not args.contract and not args.acceptance:
            errors.append("at least one of --contract or --acceptance is required")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        errors.append(str(exc))

    report = {"status": "fail" if errors else "pass", "errorCount": len(errors), "errors": errors}
    if args.output:
        if args.output.exists():
            report = {"status": "fail", "errorCount": 1, "errors": [f"output exists: {args.output}"]}
        else:
            args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
