#!/usr/bin/env python3
"""Audit EasyEDA Pro live silkscreen readback against PCB pad geometry.

Inputs are two JSON records exported from the native editor:
  1. pcb dump: components[].pads[] with absolute x/y/width/height/rotation/layer
     and outline.points polygon (EasyEDA dump units, 1 unit = 1 mil).
  2. pcb.silk.list response: result.texts[] with visible=true and bbox in mil.
Only geometry explicitly present in the inputs is evaluated. This is an
independent audit, not EasyEDA native DRC/DFM.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import sys


DEFAULT_HARD_MIL = 5.906
DEFAULT_TARGET_MIL = 9.843
DEFAULT_EDGE_MIN_MIL = 23.6
SILK_TOP = 3
SILK_BOTTOM = 4
COPPER_TOP = 1
COPPER_BOTTOM = 2
COPPER_MULTI = 12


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


def resolve_path(value: str, root: Path | None, base: Path | None = None) -> Path:
    path = Path(value)
    if root is not None:
        root = root.resolve()
        candidate = (root / path).resolve() if not path.is_absolute() else path.resolve()
        if candidate != root and not candidate.is_relative_to(root):
            raise ValueError(f"path escapes root: {value}")
        return candidate
    if base is not None and not path.is_absolute():
        return (base / path).resolve()
    return path


def check_sha256(path: Path, expected: str | None, label: str) -> str | None:
    if not expected:
        return None
    actual = sha256_file(path)
    if actual.lower() != expected.lower():
        return f"{label} SHA-256 mismatch: expected {expected.lower()}, got {actual}"
    return None


def pad_bbox(pad: dict) -> tuple[float, float, float, float] | None:
    try:
        x = float(pad["x"])
        y = float(pad["y"])
        width = abs(float(pad["width"]))
        height = abs(float(pad["height"]))
        rotation = float(pad.get("rotation") or 0.0)
    except (KeyError, TypeError, ValueError):
        return None
    if abs((rotation % 180.0) - 90.0) < 1e-6 or abs((rotation % 360.0) - 270.0) < 1e-6:
        width, height = height, width
    return (x - width / 2.0, y - height / 2.0, x + width / 2.0, y + height / 2.0)


def pad_matches_side(layer_value, side: int) -> bool:
    if side == COPPER_TOP:
        allowed = {COPPER_TOP, COPPER_MULTI}
    else:
        allowed = {COPPER_BOTTOM, COPPER_MULTI}
    if isinstance(layer_value, (list, tuple, set)):
        values = layer_value
    elif isinstance(layer_value, str):
        values = [part.strip() for part in layer_value.replace(";", ",").split(",")]
    else:
        values = [layer_value]
    for value in values:
        try:
            if int(value) in allowed:
                return True
        except (TypeError, ValueError):
            if str(value).upper() in {"TOP", "F.CU", "1"} and side == COPPER_TOP:
                return True
            if str(value).upper() in {"BOTTOM", "B.CU", "2"} and side == COPPER_BOTTOM:
                return True
            if str(value).upper() in {"MULTI", "ALL", "12"}:
                return True
    return False


def aabb_gap(a, b) -> float:
    dx = max(a[0] - b[2], b[0] - a[2], 0.0)
    dy = max(a[1] - b[3], b[1] - a[3], 0.0)
    if dx == 0.0 and dy == 0.0:
        return 0.0
    return math.hypot(dx, dy)


def point_segment_distance(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    vx = bx - ax
    vy = by - ay
    length_sq = vx * vx + vy * vy
    if length_sq == 0.0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / length_sq))
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


def point_in_polygon(x: float, y: float, points: list[tuple[float, float]]) -> bool:
    inside = False
    count = len(points)
    for index in range(count):
        x1, y1 = points[index]
        x2, y2 = points[(index + 1) % count]
        if (y1 > y) != (y2 > y):
            cross_x = (x2 - x1) * (y - y1) / (y2 - y1) + x1
            if x < cross_x:
                inside = not inside
    return inside


def segment_intersects_rect(ax, ay, bx, by, rect, eps=1e-9) -> bool:
    min_x, min_y, max_x, max_y = rect
    t0, t1 = 0.0, 1.0
    dx = bx - ax
    dy = by - ay
    for p, q in ((-dx, ax - min_x), (dx, max_x - ax), (-dy, ay - min_y), (dy, max_y - ay)):
        if abs(p) < eps:
            if q < 0.0:
                return False
            continue
        t = q / p
        if p < 0.0:
            if t > t1:
                return False
            if t > t0:
                t0 = t
        else:
            if t < t0:
                return False
            if t < t1:
                t1 = t
    return True


def rect_to_polygon_distance(rect, points: list[tuple[float, float]]) -> tuple[float, bool]:
    min_x, min_y, max_x, max_y = rect
    center_x = (min_x + max_x) / 2.0
    center_y = (min_y + max_y) / 2.0
    inside = point_in_polygon(center_x, center_y, points)
    corners = ((min_x, min_y), (min_x, max_y), (max_x, min_y), (max_x, max_y))
    best = math.inf
    count = len(points)
    for index in range(count):
        ax, ay = points[index]
        bx, by = points[(index + 1) % count]
        if segment_intersects_rect(ax, ay, bx, by, rect):
            return 0.0, inside
        for cx, cy in corners:
            best = min(best, point_segment_distance(cx, cy, ax, ay, bx, by))
    for vx, vy in points:
        dx = max(min_x - vx, 0.0, vx - max_x)
        dy = max(min_y - vy, 0.0, vy - max_y)
        best = min(best, math.hypot(dx, dy))
    return (best if inside else -best), inside


def bbox_from(item: dict) -> tuple[float, float, float, float] | None:
    bbox = item.get("bbox") or item.get("BBox")
    if not isinstance(bbox, dict):
        return None
    try:
        min_x = float(bbox["minX"])
        min_y = float(bbox["minY"])
        max_x = float(bbox["maxX"])
        max_y = float(bbox["maxY"])
    except (KeyError, TypeError, ValueError):
        return None
    if max_x <= min_x or max_y <= min_y:
        return None
    return (min_x, min_y, max_x, max_y)


def is_visible(item: dict) -> bool:
    if item.get("visible") is False:
        return False
    if item.get("kind") == "attribute":
        if item.get("key") == "Designator":
            return bool(item.get("valueVisible", item.get("visible", False)))
        return bool(item.get("valueVisible", False) or item.get("keyVisible", False))
    return item.get("visible", True) is not False


def item_label(item: dict, comp_names: dict[str, str], comp_boxes: list | None = None) -> str:
    text = str(item.get("text", "") or "")
    component_id = str(item.get("componentId") or "")
    if item.get("kind") == "attribute" and item.get("key") == "Designator":
        return f"{text} designator"
    if component_id and component_id in comp_names:
        return f"{text} ({comp_names[component_id]})"
    bbox = bbox_from(item)
    if bbox and comp_boxes:
        nearest = None
        for designator, comp_box in comp_boxes:
            gap = aabb_gap(bbox, comp_box)
            area = (comp_box[2] - comp_box[0]) * (comp_box[3] - comp_box[1])
            if nearest is None or (gap, area) < (nearest[0], nearest[1]):
                nearest = (gap, area, designator)
        if nearest is not None:
            return f"{text} (near {nearest[2]})"
    if bbox:
        return f"{text} @({(bbox[0] + bbox[2]) / 2:.1f},{(bbox[1] + bbox[3]) / 2:.1f})"
    return text


def audit(pcb_dump: dict, silk_data: dict, hard_mil: float, target_mil: float, edge_min_mil: float) -> dict:
    if isinstance(pcb_dump, dict) and isinstance(pcb_dump.get("result"), dict):
        pcb_dump = pcb_dump["result"]
    if not isinstance(pcb_dump, dict) or not isinstance(pcb_dump.get("components"), list):
        raise ValueError("pcb dump must contain components[]")
    components = pcb_dump["components"]
    comp_names: dict[str, str] = {}
    comp_boxes: list[tuple[str, tuple[float, float, float, float]]] = []
    pads: list[dict] = []
    for component in components:
        if not isinstance(component, dict):
            continue
        designator = str(component.get("designator") or "")
        for key in ("primitiveId", "uniqueId"):
            if component.get(key):
                comp_names[str(component[key])] = designator
        component_box = bbox_from(component)
        if component_box is not None:
            comp_boxes.append((designator, component_box))
        for pad in component.get("pads") or []:
            if not isinstance(pad, dict):
                continue
            box = pad_bbox(pad)
            if box is None:
                continue
            pads.append({
                "designator": designator,
                "padNumber": str(pad.get("padNumber", "") or ""),
                "layer": pad.get("layer"),
                "net": pad.get("net"),
                "bbox": box,
            })

    if isinstance(silk_data, dict):
        if isinstance(silk_data.get("result"), dict):
            silk_data = silk_data["result"]
        texts = silk_data.get("texts")
    else:
        texts = silk_data
    if not isinstance(texts, list):
        raise ValueError("silk readback must contain result.texts[] or a text list")

    outline_points: list[tuple[float, float]] = []
    outline = pcb_dump.get("outline") or {}
    raw_points = outline.get("points") if isinstance(outline, dict) else None
    if isinstance(raw_points, list):
        for point in raw_points:
            if isinstance(point, (list, tuple)) and len(point) >= 2:
                try:
                    outline_points.append((float(point[0]), float(point[1])))
                except (TypeError, ValueError):
                    pass
    if len(outline_points) < 3 and isinstance(outline, dict):
        bbox = outline.get("bbox")
        if isinstance(bbox, dict):
            try:
                min_x = float(bbox["minX"])
                min_y = float(bbox["minY"])
                max_x = float(bbox["maxX"])
                max_y = float(bbox["maxY"])
                outline_points = [(min_x, min_y), (max_x, min_y), (max_x, max_y), (min_x, max_y)]
            except (KeyError, TypeError, ValueError):
                outline_points = []

    visible_items = []
    skipped_visible = []
    for item in texts:
        if not isinstance(item, dict) or not is_visible(item):
            continue
        layer = item.get("layer")
        try:
            layer_int = int(layer)
        except (TypeError, ValueError):
            skipped_visible.append({"reason": "unsupported layer", "layer": layer, "text": item.get("text")})
            continue
        if layer_int not in (SILK_TOP, SILK_BOTTOM):
            skipped_visible.append({"reason": "not silkscreen layer", "layer": layer, "text": item.get("text")})
            continue
        bbox = bbox_from(item)
        if bbox is None:
            skipped_visible.append({"reason": "missing bbox", "layer": layer, "text": item.get("text")})
            continue
        visible_items.append({"item": item, "layer": layer_int, "bbox": bbox})

    side_pads = {
        COPPER_TOP: [pad for pad in pads if pad_matches_side(pad["layer"], COPPER_TOP)],
        COPPER_BOTTOM: [pad for pad in pads if pad_matches_side(pad["layer"], COPPER_BOTTOM)],
    }

    pairs_below_target = []
    overlaps = []
    min_pair = None
    min_refdes_pair = None
    per_item_min = []
    for entry in visible_items:
        item = entry["item"]
        layer = entry["layer"]
        side = COPPER_TOP if layer == SILK_TOP else COPPER_BOTTOM
        bbox = entry["bbox"]
        label = item_label(item, comp_names, comp_boxes)
        is_refdes = item.get("kind") == "attribute" and item.get("key") == "Designator"
        nearest = None
        for pad in side_pads[side]:
            gap = aabb_gap(bbox, pad["bbox"])
            pair = {
                "silk": label,
                "text": str(item.get("text", "") or ""),
                "kind": item.get("kind"),
                "silkLayer": layer,
                "pad": f"{pad['designator']}.{pad['padNumber']}",
                "padNet": pad["net"],
                "gapMil": round(gap, 4),
            }
            if gap <= 1e-6:
                overlaps.append(pair)
            if gap < hard_mil + 1e-9:
                pass
            if gap < target_mil - 1e-9:
                pairs_below_target.append(pair)
            if nearest is None or gap < nearest["gapMil"]:
                nearest = pair
            if min_pair is None or gap < min_pair["gapMil"]:
                min_pair = {**pair, "refdes": is_refdes}
            if is_refdes and (min_refdes_pair is None or gap < min_refdes_pair["gapMil"]):
                min_refdes_pair = pair
        if nearest is not None:
            per_item_min.append({**nearest, "refdes": is_refdes})

    pairs_below_target_sorted = sorted(pairs_below_target, key=lambda pair: (pair["gapMil"], pair["silk"], pair["pad"]))
    under_hard = [pair for pair in pairs_below_target_sorted if pair["gapMil"] < hard_mil - 1e-9]
    overlaps.sort(key=lambda pair: (pair["silk"], pair["pad"]))

    edge_findings = []
    min_edge = None
    if outline_points:
        for entry in visible_items:
            margin, inside = rect_to_polygon_distance(entry["bbox"], outline_points)
            label = item_label(entry["item"], comp_names, comp_boxes)
            finding = {"silk": label, "text": str(entry["item"].get("text", "") or ""), "marginMil": round(margin, 4), "inside": inside}
            if min_edge is None or abs(margin) < abs(min_edge["marginMil"]):
                min_edge = finding
            if not inside or margin < edge_min_mil - 1e-9:
                edge_findings.append(finding)

    refdes_count = sum(1 for entry in visible_items if entry["item"].get("kind") == "attribute" and entry["item"].get("key") == "Designator")
    strings_count = sum(1 for entry in visible_items if entry["item"].get("kind") == "string")
    other_count = len(visible_items) - refdes_count - strings_count

    return {
        "inputs": {
            "componentCount": len(components),
            "padCount": len(pads),
            "visibleSilkItems": len(visible_items),
            "visibleRefdes": refdes_count,
            "visibleStrings": strings_count,
            "visibleOther": other_count,
            "skippedVisible": skipped_visible[:50],
            "outlineVertexCount": len(outline_points),
        },
        "thresholdsMil": {
            "hard": hard_mil,
            "planningTarget": target_mil,
            "edgeMinimum": edge_min_mil,
            "note": "Hard threshold and planning target are separate; pairs between them are documented deviations, not hard failures.",
        },
        "counts": {
            "overlaps": len(overlaps),
            "pairsBelowHard": len(under_hard),
            "pairsBelowTarget": len(pairs_below_target_sorted),
            "edgeViolations": len(edge_findings),
        },
        "minSilkPadGapMil": min_pair["gapMil"] if min_pair else None,
        "minSilkPadGapPair": min_pair,
        "minRefdesPadGapMil": min_refdes_pair["gapMil"] if min_refdes_pair else None,
        "minRefdesPadGapPair": min_refdes_pair,
        "minEdgeMarginMil": min_edge["marginMil"] if min_edge else None,
        "minEdgeMarginItem": min_edge,
        "overlaps": overlaps,
        "pairsBelowHard": under_hard,
        "pairsBelowTarget": pairs_below_target_sorted,
        "edgeViolations": edge_findings,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Audit silkscreen geometry from EasyEDA live readback JSON.")
    parser.add_argument("--pcb-dump", required=True, help="PCB dump JSON with components/pads/outline")
    parser.add_argument("--silk", required=True, help="pcb.silk.list response JSON")
    parser.add_argument("--hard-mil", type=float, default=DEFAULT_HARD_MIL)
    parser.add_argument("--target-mil", type=float, default=DEFAULT_TARGET_MIL)
    parser.add_argument("--edge-min-mil", type=float, default=DEFAULT_EDGE_MIN_MIL)
    parser.add_argument("--fail-on-target", action="store_true", help="Also fail when pairs below planning target exist")
    parser.add_argument("--root", type=Path, help="Optional authorized root; all paths must stay inside it")
    parser.add_argument("--expect-source-sha256", help="Optional SHA-256 binding for the pcb dump")
    parser.add_argument("--expect-silk-sha256", help="Optional SHA-256 binding for the silk readback")
    parser.add_argument("--output", type=Path, help="Optional exclusive-create JSON report path")
    args = parser.parse_args(argv)

    root = args.root.resolve() if args.root else None
    try:
        if root is not None and not root.is_dir():
            raise ValueError(f"root is not a directory: {args.root}")
        pcb_path = resolve_path(args.pcb_dump, root)
        silk_path = resolve_path(args.silk, root)
        if not pcb_path.is_file():
            raise ValueError(f"pcb dump missing: {pcb_path}")
        if not silk_path.is_file():
            raise ValueError(f"silk readback missing: {silk_path}")
        output_path = resolve_path(str(args.output), root) if args.output else None
        if output_path is not None and output_path.exists():
            raise FileExistsError(f"output exists: {output_path}")
        errors = []
        for message in (
            check_sha256(pcb_path, args.expect_source_sha256, "pcb dump"),
            check_sha256(silk_path, args.expect_silk_sha256, "silk readback"),
        ):
            if message:
                errors.append(message)
        if args.hard_mil <= 0 or args.target_mil < args.hard_mil or args.edge_min_mil < 0:
            errors.append("invalid thresholds: require hard>0, target>=hard, edge>=0")
        if errors:
            raise ValueError("; ".join(errors))
        pcb_dump = load_json_loose(pcb_path)
        silk_data = load_json_loose(silk_path)
        report = audit(pcb_dump, silk_data, args.hard_mil, args.target_mil, args.edge_min_mil)
        report["inputs"]["pcbDump"] = {"path": str(pcb_path), "sha256": sha256_file(pcb_path)}
        report["inputs"]["silkReadback"] = {"path": str(silk_path), "sha256": sha256_file(silk_path)}
        counts = report["counts"]
        strict_fail = counts["overlaps"] > 0 or counts["pairsBelowHard"] > 0 or counts["edgeViolations"] > 0
        if args.fail_on_target and counts["pairsBelowTarget"] > 0:
            strict_fail = True
        report["status"] = "fail" if strict_fail else "pass"
        report["errors"] = []
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with output_path.open("x", encoding="utf-8") as stream:
                json.dump(report, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
        summary = {
            "status": report["status"],
            "counts": counts,
            "thresholdsMil": report["thresholdsMil"],
            "minSilkPadGapMil": report["minSilkPadGapMil"],
            "minSilkPadGapPair": report["minSilkPadGapPair"],
            "minRefdesPadGapMil": report["minRefdesPadGapMil"],
            "minRefdesPadGapPair": report["minRefdesPadGapPair"],
            "minEdgeMarginMil": report["minEdgeMarginMil"],
            "minEdgeMarginItem": report["minEdgeMarginItem"],
            "report": str(output_path) if output_path else None,
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if report["status"] == "pass" else 2
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "fail", "errors": [str(exc)]}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
