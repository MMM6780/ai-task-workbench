#!/usr/bin/env python3
"""Audit an EasyEDA Pro native BOM export and optionally cross-check a PCB dump.

Native BOM CSV is commonly UTF-16 with tab separators, one row per unique part,
and comma-separated designators. The report checks designator expansion,
Supplier Part coverage, duplicate designators, quantity consistency, and
(optional) designator/MPN parity against a live PCB dump. It never edits BOMs
or treats row count alone as BOM completeness.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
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


def load_json_loose(path: Path):
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    decoder = json.JSONDecoder()
    for index, char in enumerate(text):
        if char in "[{":
            try:
                value, _ = decoder.raw_decode(text[index:])
                return value
            except json.JSONDecodeError:
                continue
    raise ValueError(f"no JSON value found in {path}")


def resolve_path(value: str, root: Path | None) -> Path:
    path = Path(value)
    if root is None:
        return path
    root = root.resolve()
    candidate = (root / path).resolve() if not path.is_absolute() else path.resolve()
    if candidate != root and not candidate.is_relative_to(root):
        raise ValueError(f"path escapes root: {value}")
    return candidate


def decode_text(raw: bytes) -> tuple[str, str]:
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16"), "utf-16"
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig"), "utf-8-sig"
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("utf-16"), "utf-16-fallback"


def pick_column(fieldnames: list[str], *candidates: str) -> str | None:
    lower_map = {str(name).strip().lower(): name for name in fieldnames if name}
    for candidate in candidates:
        if candidate in lower_map:
            return lower_map[candidate]
    return None


def normalize_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def split_designators(value: str) -> list[str]:
    return [token for token in re.split(r"[,;\s]+", str(value or "").strip()) if token]


def load_pcb_components(path: Path) -> tuple[dict[str, str], int]:
    data = load_json_loose(path)
    if isinstance(data, dict) and isinstance(data.get("result"), dict):
        data = data["result"]
    if not isinstance(data, dict) or not isinstance(data.get("components"), list):
        raise ValueError("PCB dump must contain components[]")
    result = {}
    for component in data["components"]:
        if not isinstance(component, dict):
            continue
        designator = str(component.get("designator") or "").strip()
        if designator:
            result[designator] = str(component.get("device") or "").strip()
    return result, len(data["components"])


def audit_bom(raw: bytes, pcb_dump_path: Path | None = None, expect_component_count: int | None = None) -> dict:
    text, encoding = decode_text(raw)
    if "\t" in text.splitlines()[0] if text.splitlines() else False:
        delimiter = "\t"
    elif "," in (text.splitlines()[0] if text.splitlines() else ""):
        delimiter = ","
    else:
        delimiter = "\t"
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    fieldnames = [name for name in (reader.fieldnames or [])]
    if not fieldnames:
        raise ValueError("BOM has no header row")
    norm_to_raw = {normalize_key(name): name for name in fieldnames}
    des_col = pick_column(fieldnames, "designator", "designators") or norm_to_raw.get("designator")
    supplier_col = pick_column(fieldnames, "supplier part", "supplierpart", "lcsc part", "lcsc") or norm_to_raw.get("supplierpart")
    mpn_col = pick_column(fieldnames, "manufacturer part", "mpn", "manufacturerpart") or norm_to_raw.get("manufacturerpart")
    quantity_col = pick_column(fieldnames, "quantity", "qty") or norm_to_raw.get("quantity")
    if not des_col:
        raise ValueError("BOM header missing Designator column")
    if not supplier_col:
        raise ValueError("BOM header missing Supplier Part column")

    rows = []
    designator_owner: dict[str, int] = {}
    duplicate_designators: list[dict] = []
    missing_supplier_designators: list[str] = []
    quantity_mismatches: list[dict] = []
    component_count = 0
    covered_components = 0
    supplier_parts: list[str] = []

    for row_index, row in enumerate(reader, start=2):
        if row is None or not any(str(value or "").strip() for value in row.values()):
            continue
        designators = split_designators(row.get(des_col, ""))
        supplier_part = str(row.get(supplier_col, "") or "").strip()
        manufacturer_part = str(row.get(mpn_col, "") or "").strip() if mpn_col else ""
        quantity_raw = str(row.get(quantity_col, "") or "").strip() if quantity_col else ""
        quantity = None
        if re.fullmatch(r"\d+", quantity_raw):
            quantity = int(quantity_raw)
        component_count += len(designators)
        if supplier_part:
            supplier_parts.append(supplier_part)
            covered_components += len(designators)
        else:
            missing_supplier_designators.extend(designators or [f"<row {row_index}>"])
        if quantity is not None and quantity != len(designators):
            quantity_mismatches.append({
                "row": row_index,
                "quantity": quantity,
                "designatorCount": len(designators),
                "designators": designators,
            })
        for designator in designators:
            if designator in designator_owner:
                duplicate_designators.append({
                    "designator": designator,
                    "rows": [designator_owner[designator], row_index],
                })
            else:
                designator_owner[designator] = row_index
        rows.append({
            "row": row_index,
            "quantity": quantity,
            "designatorCount": len(designators),
            "designators": designators,
            "supplierPart": supplier_part,
            "manufacturerPart": manufacturer_part,
        })

    pcb_cross_check = None
    if pcb_dump_path is not None:
        pcb_components, raw_pcb_count = load_pcb_components(pcb_dump_path)
        bom_designators = set(designator_owner)
        pcb_designators = set(pcb_components)
        mpn_by_designator = {}
        for row in rows:
            for designator in row["designators"]:
                mpn_by_designator[designator] = row["manufacturerPart"]
        mpn_mismatches = []
        for designator in sorted(bom_designators & pcb_designators):
            bom_mpn = (mpn_by_designator.get(designator) or "").strip().lower()
            pcb_mpn = (pcb_components.get(designator) or "").strip().lower()
            if bom_mpn and pcb_mpn and bom_mpn != pcb_mpn:
                mpn_mismatches.append({
                    "designator": designator,
                    "bomManufacturerPart": mpn_by_designator.get(designator),
                    "pcbDevice": pcb_components.get(designator),
                })
        pcb_cross_check = {
            "pcbComponentCount": raw_pcb_count,
            "pcbDesignatorCount": len(pcb_components),
            "missingInBom": sorted(pcb_designators - bom_designators),
            "missingInPcb": sorted(bom_designators - pcb_designators),
            "mpnMismatchCount": len(mpn_mismatches),
            "mpnMismatches": mpn_mismatches,
        }

    findings: list[str] = []
    if missing_supplier_designators:
        findings.append(f"missing Supplier Part on {len(missing_supplier_designators)} designator(s)")
    if duplicate_designators:
        findings.append(f"duplicate designators: {len(duplicate_designators)}")
    if quantity_mismatches:
        findings.append(f"quantity/designator mismatches: {len(quantity_mismatches)}")
    if expect_component_count is not None and component_count != expect_component_count:
        findings.append(f"component count {component_count} != expected {expect_component_count}")
    if pcb_cross_check:
        if pcb_cross_check["missingInBom"]:
            findings.append(f"PCB designators missing in BOM: {len(pcb_cross_check['missingInBom'])}")
        if pcb_cross_check["missingInPcb"]:
            findings.append(f"BOM designators missing on PCB: {len(pcb_cross_check['missingInPcb'])}")
        if pcb_cross_check["mpnMismatches"]:
            findings.append(f"MPN mismatches vs PCB device field: {len(pcb_cross_check['mpnMismatches'])}")
        if raw_pcb_count != len(pcb_components):
            findings.append(f"PCB dump has {raw_pcb_count} components but {len(pcb_components)} unique designators")
        if raw_pcb_count != component_count:
            findings.append(f"component count {component_count} != PCB component count {raw_pcb_count}")

    return {
        "encoding": encoding,
        "delimiter": "TAB" if delimiter == "\t" else "COMMA",
        "columns": {"designator": des_col, "supplierPart": supplier_col, "manufacturerPart": mpn_col, "quantity": quantity_col},
        "rowCount": len(rows),
        "componentCount": component_count,
        "uniqueSupplierPartCount": len(set(supplier_parts)),
        "supplierPartCoveredComponents": covered_components,
        "missingSupplierPartDesignators": sorted(set(missing_supplier_designators)),
        "duplicateDesignators": duplicate_designators,
        "quantityMismatches": quantity_mismatches,
        "pcbCrossCheck": pcb_cross_check,
        "findings": findings,
        "status": "fail" if findings else "pass",
        "components": rows,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Audit an EasyEDA Pro native BOM export.")
    parser.add_argument("bom", type=Path, help="Native BOM CSV (UTF-16/TAB or UTF-8) or exported CSV")
    parser.add_argument("--pcb-dump", type=Path, help="Optional live PCB dump JSON for designator/MPN parity")
    parser.add_argument("--expect-component-count", type=int, help="Optional required expanded component count")
    parser.add_argument("--root", type=Path, help="Optional authorized root; all paths must stay inside it")
    parser.add_argument("--expect-source-sha256", help="Optional SHA-256 binding for the BOM file")
    parser.add_argument("--output", type=Path, help="Optional exclusive-create JSON report path")
    args = parser.parse_args(argv)

    root = args.root.resolve() if args.root else None
    try:
        if root is not None and not root.is_dir():
            raise ValueError(f"root is not a directory: {args.root}")
        bom_path = resolve_path(str(args.bom), root)
        if not bom_path.is_file():
            raise ValueError(f"BOM missing: {bom_path}")
        pcb_path = resolve_path(str(args.pcb_dump), root) if args.pcb_dump else None
        if pcb_path is not None and not pcb_path.is_file():
            raise ValueError(f"PCB dump missing: {pcb_path}")
        output_path = resolve_path(str(args.output), root) if args.output else None
        if output_path is not None and output_path.exists():
            raise FileExistsError(f"output exists: {output_path}")
        actual_sha = sha256_file(bom_path)
        if args.expect_source_sha256 and actual_sha.lower() != args.expect_source_sha256.lower():
            raise ValueError(f"source SHA-256 mismatch: expected {args.expect_source_sha256.lower()}, got {actual_sha}")
        if args.expect_component_count is not None and args.expect_component_count <= 0:
            raise ValueError("expect-component-count must be positive")
        report = audit_bom(bom_path.read_bytes(), pcb_path, args.expect_component_count)
        report["input"] = {
            "bom": {"path": str(bom_path), "sha256": actual_sha, "bytes": bom_path.stat().st_size},
            "pcbDump": {"path": str(pcb_path), "sha256": sha256_file(pcb_path)} if pcb_path else None,
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with output_path.open("x", encoding="utf-8") as stream:
                json.dump(report, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
        summary = {
            "status": report["status"],
            "encoding": report["encoding"],
            "delimiter": report["delimiter"],
            "rowCount": report["rowCount"],
            "componentCount": report["componentCount"],
            "uniqueSupplierPartCount": report["uniqueSupplierPartCount"],
            "supplierPartCoveredComponents": report["supplierPartCoveredComponents"],
            "missingSupplierPartCount": len(report["missingSupplierPartDesignators"]),
            "duplicateDesignatorCount": len(report["duplicateDesignators"]),
            "quantityMismatchCount": len(report["quantityMismatches"]),
            "pcbCrossCheck": report["pcbCrossCheck"],
            "findings": report["findings"],
            "report": str(output_path) if output_path else None,
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if report["status"] == "pass" else 2
    except (OSError, ValueError, UnicodeDecodeError, json.JSONDecodeError, csv.Error) as exc:
        print(json.dumps({"status": "fail", "errors": [str(exc)]}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
