from pathlib import Path
import argparse
import json
import math
import re


TOKEN = re.compile(r'\s*(\(|\)|"(?:\\.|[^"\\])*"|[^\s()]+)')


def parse_sexpr(text):
    tokens = TOKEN.findall(text)
    root = []
    stack = [root]
    for token in tokens:
        if token == "(":
            node = []
            stack[-1].append(node)
            stack.append(node)
        elif token == ")":
            if len(stack) == 1:
                raise ValueError("unbalanced closing parenthesis")
            stack.pop()
        elif token.startswith('"'):
            node = json.loads(token)
            stack[-1].append(node)
        else:
            stack[-1].append(token)
    if len(stack) != 1:
        raise ValueError("unbalanced opening parenthesis")
    return root


def child(node, key):
    return next((item for item in node if isinstance(item, list) and item and item[0] == key), None)


def children(node, key):
    return [item for item in node if isinstance(item, list) and item and item[0] == key]


def atom(node, key, default=None):
    item = child(node, key)
    return item[1] if item is not None and len(item) > 1 else default


def number(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def point(value):
    return number(value[1]), number(value[2])


def bbox_overlap(a, b, clearance=0.0):
    return (
        min(a["x"] + a["width"] / 2, b["x"] + b["width"] / 2)
        - max(a["x"] - a["width"] / 2, b["x"] - b["width"] / 2)
        > clearance
        and min(a["y"] + a["height"] / 2, b["y"] + b["height"] / 2)
        - max(a["y"] - a["height"] / 2, b["y"] - b["height"] / 2)
        > clearance
    )


def point_segment_distance(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    if length2 == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def segment_intersects_bbox(segment, box, margin=0.0):
    ax, ay = segment["start"]
    bx, by = segment["end"]
    xmin, xmax = box["x"] - box["width"] / 2 - margin, box["x"] + box["width"] / 2 + margin
    ymin, ymax = box["y"] - box["height"] / 2 - margin, box["y"] + box["height"] / 2 + margin
    dx, dy = bx - ax, by - ay
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, ax - xmin), (dx, xmax - ax), (-dy, ay - ymin), (dy, ymax - ay)):
        if p == 0:
            if q < 0:
                return False
            continue
        ratio = q / p
        if p < 0:
            t0 = max(t0, ratio)
        else:
            t1 = min(t1, ratio)
        if t0 > t1:
            return False
    return True


def cross(ax, ay, bx, by):
    return ax * by - ay * bx


def segments_intersect(a, b):
    ax, ay = a["start"]
    bx, by = a["end"]
    cx, cy = b["start"]
    dx, dy = b["end"]
    abx, aby = bx - ax, by - ay
    cdx, cdy = dx - cx, dy - cy
    denominator = cross(abx, aby, cdx, cdy)
    if abs(denominator) > 1e-12:
        acx, acy = cx - ax, cy - ay
        t = cross(acx, acy, cdx, cdy) / denominator
        u = cross(acx, acy, abx, aby) / denominator
        return 0 <= t <= 1 and 0 <= u <= 1
    return False


def segment_distance(a, b):
    if segments_intersect(a, b):
        return 0.0
    distances = []
    for px, py in (a["start"], a["end"]):
        distances.append(point_segment_distance(px, py, *b["start"], *b["end"]))
    for px, py in (b["start"], b["end"]):
        distances.append(point_segment_distance(px, py, *a["start"], *a["end"]))
    return min(distances)


def segment_rect_distance(segment, box):
    xmin = box["x"] - box["width"] / 2
    xmax = box["x"] + box["width"] / 2
    ymin = box["y"] - box["height"] / 2
    ymax = box["y"] + box["height"] / 2
    for x, y in (segment["start"], segment["end"]):
        if xmin <= x <= xmax and ymin <= y <= ymax:
            return 0.0
    corners = [(xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax)]
    edges = [
        {"start": corners[index], "end": corners[(index + 1) % 4]}
        for index in range(4)
    ]
    return min(segment_distance(segment, edge) for edge in edges)


class UnionFind:
    def __init__(self):
        self.parent = {}

    def add(self, item):
        self.parent.setdefault(item, item)

    def find(self, item):
        self.add(item)
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def parse_pcb(path):
    tree = parse_sexpr(Path(path).read_text(encoding="utf-8"))
    if len(tree) == 1 and tree[0] and tree[0][0] == "kicad_pcb":
        tree = tree[0][1:]
    nets = {}
    modules = []
    tracks = []
    vias = []
    outline = []

    for node in tree:
        if not isinstance(node, list) or not node:
            continue
        kind = node[0]
        if kind == "net":
            net_id = int(number(node[1]))
            nets[net_id] = node[2] if len(node) > 2 else ""
        elif kind == "gr_line" and atom(node, "layer") == "Edge.Cuts":
            outline.append({"start": point(child(node, "start")), "end": point(child(node, "end"))})
        elif kind == "module":
            ref_node = next((item for item in children(node, "fp_text") if len(item) > 2 and item[1] == "reference"), None)
            reference = ref_node[2] if ref_node else ""
            at = child(node, "at")
            mx, my = point(at)
            module_rotation = number(at[3]) if len(at) > 3 else 0.0
            pads = []
            for pad in children(node, "pad"):
                pad_number = pad[1]
                pad_at = child(pad, "at")
                px, py = point(pad_at)
                pad_rotation = number(pad_at[3]) if len(pad_at) > 3 else 0.0
                angle = math.radians(module_rotation + pad_rotation)
                gx = mx + px * math.cos(angle) - py * math.sin(angle)
                gy = my + px * math.sin(angle) + py * math.cos(angle)
                size = child(pad, "size")
                sx = number(size[1]) if size else 0.0
                sy = number(size[2]) if size and len(size) > 2 else sx
                width = abs(sx * math.cos(angle)) + abs(sy * math.sin(angle))
                height = abs(sx * math.sin(angle)) + abs(sy * math.cos(angle))
                net_node = child(pad, "net")
                net_id = int(number(net_node[1])) if net_node and len(net_node) > 1 else 0
                net_name = net_node[2] if net_node and len(net_node) > 2 else ""
                layers_node = child(pad, "layers")
                layers = layers_node[1:] if layers_node else []
                drill_node = child(pad, "drill")
                drill = number(drill_node[1]) if drill_node else 0.0
                pads.append({
                    "number": str(pad_number), "x": gx, "y": gy,
                    "width": width, "height": height, "shape": pad[3] if len(pad) > 3 else pad[2],
                    "net_id": net_id, "net": net_name,
                    "layers": layers, "drill": drill,
                    "npth": pad[2] in ("np_thru_hole", "npth_mounting_hole"),
                })
            electrical = [pad for pad in pads if not pad["npth"] and pad["net_id"]]
            if electrical:
                bbox = [
                    min(pad["x"] - pad["width"] / 2 for pad in electrical),
                    min(pad["y"] - pad["height"] / 2 for pad in electrical),
                    max(pad["x"] + pad["width"] / 2 for pad in electrical),
                    max(pad["y"] + pad["height"] / 2 for pad in electrical),
                ]
            else:
                bbox = [mx, my, mx, my]
            modules.append({"ref": reference, "x": mx, "y": my, "rotation": module_rotation, "pads": pads, "bbox": bbox})
        elif kind == "segment":
            net_node = child(node, "net")
            if not net_node:
                continue
            width = number(atom(node, "width"))
            tracks.append({
                "start": point(child(node, "start")), "end": point(child(node, "end")),
                "width": width, "layer": atom(node, "layer"),
                "net_id": int(number(net_node[1])), "net": net_node[2],
            })
        elif kind == "via":
            net_node = child(node, "net")
            if not net_node:
                continue
            at = child(node, "at")
            vx, vy = point(at)
            size = child(node, "size")
            drill = child(node, "drill")
            vias.append({
                "x": vx, "y": vy,
                "width": number(size[1]) if size else 0.0,
                "height": number(size[2]) if size and len(size) > 2 else number(size[1]) if size else 0.0,
                "drill": number(drill[1]) if drill else 0.0,
                "net_id": int(number(net_node[1])), "net": net_node[2],
            })

    if outline:
        xs = [value for line in outline for value in (line["start"][0], line["end"][0])]
        ys = [value for line in outline for value in (line["start"][1], line["end"][1])]
        board_bbox = [min(xs), min(ys), max(xs), max(ys)]
    else:
        board_bbox = None
    return {"nets": nets, "modules": modules, "tracks": tracks, "vias": vias,
            "outline": outline, "board_bbox": board_bbox}


def pad_box(pad):
    return {"x": pad["x"], "y": pad["y"], "width": pad["width"], "height": pad["height"]}


def via_box(via):
    return {"x": via["x"], "y": via["y"], "width": via["width"], "height": via["height"]}


def module_box(module, clearance=0.0):
    x0, y0, x1, y1 = module["bbox"]
    return {"x": (x0 + x1) / 2, "y": (y0 + y1) / 2,
            "width": x1 - x0 + 2 * clearance, "height": y1 - y0 + 2 * clearance}


def net_pad_groups(layout, net):
    """Return pads of one net grouped by their copper-connected component."""
    union = UnionFind()
    pads = []
    for module in layout["modules"]:
        for pad in module["pads"]:
            if not pad["npth"] and pad["net"] == net:
                key = ("pad", module["ref"], pad["number"])
                union.add(key)
                pads.append((key, pad))
    tracks = [(index, track) for index, track in enumerate(layout["tracks"]) if track["net"] == net]
    vias = [(index, via) for index, via in enumerate(layout["vias"]) if via["net"] == net]
    for index, _ in tracks:
        union.add(("track", index))
    for index, _ in vias:
        union.add(("via", index))
    for key, pad in pads:
        for index, track in tracks:
            if point_segment_distance(pad["x"], pad["y"], *track["start"], *track["end"]) <= track["width"] / 2 + 0.02:
                union.union(key, ("track", index))
        for index, via in vias:
            if math.hypot(pad["x"] - via["x"], pad["y"] - via["y"]) <= via["width"] / 2 + 0.02:
                union.union(key, ("via", index))
    for i, (index_a, a) in enumerate(tracks):
        for index_b, b in tracks[i + 1:]:
            if a["layer"] != b["layer"]:
                continue
            if min(
                math.hypot(a["start"][0] - b["start"][0], a["start"][1] - b["start"][1]),
                math.hypot(a["start"][0] - b["end"][0], a["start"][1] - b["end"][1]),
                math.hypot(a["end"][0] - b["start"][0], a["end"][1] - b["start"][1]),
                math.hypot(a["end"][0] - b["end"][0], a["end"][1] - b["end"][1]),
            ) <= 0.02 or segments_intersect(a, b):
                union.union(("track", index_a), ("track", index_b))
    for index, via in vias:
        for track_index, track in tracks:
            if point_segment_distance(via["x"], via["y"], *track["start"], *track["end"]) <= via["width"] / 2 + track["width"] / 2:
                union.union(("via", index), ("track", track_index))
    for i, (index_a, a) in enumerate(vias):
        for index_b, b in vias[i + 1:]:
            if math.hypot(a["x"] - b["x"], a["y"] - b["y"]) <= 0.02:
                union.union(("via", index_a), ("via", index_b))
    groups = {}
    for key, pad in pads:
        groups.setdefault(union.find(key), []).append(pad)
    return list(groups.values())


def net_components(layout):
    union = UnionFind()
    pads_by_net = {}
    for module in layout["modules"]:
        for pad in module["pads"]:
            if pad["npth"] or not pad["net_id"]:
                continue
            key = ("pad", module["ref"], pad["number"])
            union.add(key)
            pads_by_net.setdefault(pad["net"], []).append((key, pad))
    for index, track in enumerate(layout["tracks"]):
        union.add(("track", index))
    for index, via in enumerate(layout["vias"]):
        union.add(("via", index))

    for net, pads in pads_by_net.items():
        net_tracks = [(index, track) for index, track in enumerate(layout["tracks"]) if track["net"] == net]
        net_vias = [(index, via) for index, via in enumerate(layout["vias"]) if via["net"] == net]
        for key, pad in pads:
            for index, track in net_tracks:
                if point_segment_distance(pad["x"], pad["y"], *track["start"], *track["end"]) <= track["width"] / 2 + 0.02:
                    union.union(key, ("track", index))
            for index, via in net_vias:
                if math.hypot(pad["x"] - via["x"], pad["y"] - via["y"]) <= via["width"] / 2 + 0.02:
                    union.union(key, ("via", index))
        for i, (index_a, a) in enumerate(net_tracks):
            for index_b, b in net_tracks[i + 1:]:
                if a["layer"] != b["layer"]:
                    continue
                if min(
                    math.hypot(a["start"][0] - b["start"][0], a["start"][1] - b["start"][1]),
                    math.hypot(a["start"][0] - b["end"][0], a["start"][1] - b["end"][1]),
                    math.hypot(a["end"][0] - b["start"][0], a["end"][1] - b["start"][1]),
                    math.hypot(a["end"][0] - b["end"][0], a["end"][1] - b["end"][1]),
                ) <= 0.02 or segments_intersect(a, b):
                    union.union(("track", index_a), ("track", index_b))
        for index, via in net_vias:
            for track_index, track in net_tracks:
                if point_segment_distance(via["x"], via["y"], *track["start"], *track["end"]) <= via["width"] / 2 + track["width"] / 2:
                    union.union(("via", index), ("track", track_index))
        for i, (index_a, a) in enumerate(net_vias):
            for index_b, b in net_vias[i + 1:]:
                if math.hypot(a["x"] - b["x"], a["y"] - b["y"]) <= 0.02:
                    union.union(("via", index_a), ("via", index_b))

    results = {}
    for net, pads in pads_by_net.items():
        roots = {union.find(key) for key, _ in pads}
        results[net] = {
            "pads": len(pads),
            "components": len(roots),
            "connected": len(roots) == 1,
            "tracks": sum(1 for track in layout["tracks"] if track["net"] == net),
            "vias": sum(1 for via in layout["vias"] if via["net"] == net),
        }
    return results


DEFAULT_RULES = {
    "clearance": 0.1524,
    "edge_clearance": 0.5,
    "courtyard_clearance": 0.25,
    "min_track_width": 0.2,
    "min_hole_clearance": 0.3,
}


def analyze_layout(path, rules=None):
    values = DEFAULT_RULES.copy()
    if rules:
        unknown = set(rules) - set(values)
        if unknown:
            raise ValueError(f"unknown rules: {', '.join(sorted(unknown))}")
        values.update(rules)
    try:
        return _analyze_layout(path, **values)
    except (OSError, ValueError) as exc:
        return {
            "source": str(Path(path).resolve()),
            "board_bbox": None,
            "rules": values,
            "counts": {"modules": 0, "pads": 0, "nets": 0, "tracks": 0, "vias": 0},
            "violations": [{"kind": "input_error", "a": str(path), "detail": str(exc)}],
            "nets": {},
        }


def _analyze_layout(path, clearance=0.2, edge_clearance=0.5, courtyard_clearance=0.25,
                    min_track_width=0.2, min_hole_clearance=0.3):
    layout = parse_pcb(path)
    violations = []

    def add(kind, a, b=None, detail=None, net=None):
        item = {"kind": kind, "a": a}
        if b is not None:
            item["b"] = b
        if detail is not None:
            item["detail"] = detail
        if net is not None:
            item["net"] = net
        violations.append(item)

    pads = []
    mounting_holes = []
    for module in layout["modules"]:
        for pad in module["pads"]:
            name = f'{module["ref"]}.{pad["number"]}'
            if pad["npth"]:
                mounting_holes.append((name, pad))
                continue
            pads.append((name, pad, module["ref"]))
            if layout["board_bbox"]:
                x0, y0, x1, y1 = layout["board_bbox"]
                box = pad_box(pad)
                if (
                    box["x"] - box["width"] / 2 < x0 + edge_clearance
                    or box["y"] - box["height"] / 2 < y0 + edge_clearance
                    or box["x"] + box["width"] / 2 > x1 - edge_clearance
                    or box["y"] + box["height"] / 2 > y1 - edge_clearance
                ):
                    add("board_clearance", name, detail="pad closer than edge clearance", net=pad["net"])
            if pad["net_id"] and pad["drill"] and pad["width"] - pad["drill"] < 0.3:
                add("annular_ring", name, detail="annular ring below 0.3 mm", net=pad["net"])

    for i, (name_a, a, ref_a) in enumerate(pads):
        for name_b, b, ref_b in pads[i + 1:]:
            if bbox_overlap(pad_box(a), pad_box(b)):
                add("pad_overlap", name_a, name_b, net=a["net"] if a["net"] == b["net"] else None)
            elif a["net"] != b["net"] and bbox_overlap(pad_box(a), pad_box(b), clearance):
                add("pad_clearance", name_a, name_b, detail=f"clearance below {clearance:.2f} mm")

    modules = layout["modules"]
    for i, a in enumerate(modules):
        for b in modules[i + 1:]:
            if a["ref"] == b["ref"]:
                continue
            if bbox_overlap(module_box(a, courtyard_clearance), module_box(b, courtyard_clearance)):
                add("courtyard_overlap", a["ref"], b["ref"])

    for index, track in enumerate(layout["tracks"]):
        name = f"track[{index}]"
        if track["width"] < min_track_width:
            add("track_width", name, detail=f'{track["width"]:.3f} mm below {min_track_width:.3f} mm', net=track["net"])
        for pad_name, pad, _ in pads:
            if pad["net"] == track["net"]:
                continue
            shares_layer = track["layer"] in pad["layers"] or "*.Cu" in pad["layers"]
            if shares_layer:
                if pad.get("shape") == "circle":
                    edge_distance = point_segment_distance(
                        pad["x"], pad["y"], *track["start"], *track["end"]
                    ) - min(pad["width"], pad["height"]) / 2
                    if edge_distance < clearance + track["width"] / 2:
                        add("track_pad_clearance", name, pad_name, detail=f'clearance below {clearance:.2f} mm', net=track["net"])
                elif pad.get("shape") == "rect":
                    edge_distance = segment_rect_distance(track, pad_box(pad))
                    if edge_distance < clearance + track["width"] / 2:
                        add("track_pad_clearance", name, pad_name, detail=f'clearance below {clearance:.2f} mm', net=track["net"])
                elif segment_intersects_bbox(track, pad_box(pad), clearance + track["width"] / 2):
                    add("track_pad_clearance", name, pad_name, detail=f'clearance below {clearance:.2f} mm', net=track["net"])
        for via_index, via in enumerate(layout["vias"]):
            if via["net"] == track["net"]:
                continue
            distance = point_segment_distance(
                via["x"], via["y"], *track["start"], *track["end"]
            )
            if distance < clearance + track["width"] / 2 + via["width"] / 2:
                add("track_via_clearance", name, f"via[{via_index}]", detail=f'clearance below {clearance:.2f} mm', net=track["net"])
        for hole_name, hole in mounting_holes:
            if segment_intersects_bbox(track, pad_box(hole), clearance + track["width"] / 2):
                add("track_hole_clearance", name, hole_name, detail=f'clearance below {clearance:.2f} mm', net=track["net"])

    for via_index, via in enumerate(layout["vias"]):
        for pad_name, pad, _ in pads:
            if pad["drill"] > 0:
                hole_edge = math.hypot(via["x"] - pad["x"], via["y"] - pad["y"]) - (via["drill"] + pad["drill"]) / 2
                if hole_edge < min_hole_clearance:
                    add("via_pad_hole_clearance", f"via[{via_index}]", pad_name,
                        detail=f"hole edge clearance {hole_edge:.3f} mm below {min_hole_clearance:.3f} mm",
                        net=via["net"])
            if pad["net"] == via["net"]:
                continue
            if bbox_overlap(via_box(via), pad_box(pad), clearance):
                add("via_pad_clearance", f"via[{via_index}]", pad_name,
                    detail=f'clearance below {clearance:.2f} mm', net=via["net"])
        for hole_name, hole in mounting_holes:
            hole_edge = math.hypot(via["x"] - hole["x"], via["y"] - hole["y"]) - (via["drill"] + hole["drill"]) / 2
            if hole_edge < min_hole_clearance:
                add("via_hole_clearance", f"via[{via_index}]", hole_name,
                    detail=f"hole edge clearance {hole_edge:.3f} mm below {min_hole_clearance:.3f} mm",
                    net=via["net"])
            if bbox_overlap(via_box(via), pad_box(hole), clearance):
                add("via_hole_clearance", f"via[{via_index}]", hole_name,
                    detail=f'clearance below {clearance:.2f} mm', net=via["net"])
        for other_index, other in enumerate(layout["vias"][:via_index]):
            hole_edge = math.hypot(via["x"] - other["x"], via["y"] - other["y"]) - (via["drill"] + other["drill"]) / 2
            if hole_edge < min_hole_clearance:
                add("via_via_hole_clearance", f"via[{via_index}]", f"via[{other_index}]",
                    detail=f"hole edge clearance {hole_edge:.3f} mm below {min_hole_clearance:.3f} mm",
                    net=via["net"])
            if via["net"] == other["net"]:
                continue
            if math.hypot(via["x"] - other["x"], via["y"] - other["y"]) < clearance + (via["width"] + other["width"]) / 2:
                add("via_clearance", f"via[{via_index}]", f"via[{other_index}]",
                    detail=f'clearance below {clearance:.2f} mm', net=via["net"])

    for i, a in enumerate(layout["tracks"]):
        for j, b in enumerate(layout["tracks"][i + 1:], i + 1):
            if a["net"] == b["net"] or a["layer"] != b["layer"]:
                continue
            if segment_distance(a, b) < clearance + a["width"] / 2 + b["width"] / 2:
                add("track_clearance", f"track[{i}]", f"track[{j}]", detail=f'clearance below {clearance:.2f} mm', net=a["net"])

    components = net_components(layout)
    for net, result in components.items():
        if result["pads"] >= 2 and not result["connected"]:
            add("unconnected_net", net, detail=f'{result["pads"]} pads in {result["components"]} components', net=net)

    report = {
        "source": str(Path(path).resolve()),
        "board_bbox": layout["board_bbox"],
        "rules": {
            "clearance": clearance,
            "edge_clearance": edge_clearance,
            "courtyard_clearance": courtyard_clearance,
            "min_track_width": min_track_width,
            "min_hole_clearance": min_hole_clearance,
        },
        "counts": {
            "modules": len(modules), "pads": len(pads),
            "nets": len(components), "tracks": len(layout["tracks"]), "vias": len(layout["vias"]),
        },
        "violations": violations,
        "nets": components,
    }
    return report


def format_report(report):
    lines = [
        "PCB layout static check",
        f'Modules: {report["counts"]["modules"]}; pads: {report["counts"]["pads"]}; nets: {report["counts"]["nets"]}; tracks: {report["counts"]["tracks"]}; vias: {report["counts"]["vias"]}',
        f'Violations: {len(report["violations"])}',
    ]
    for item in report["violations"]:
        target = f' <-> {item["b"]}' if "b" in item else ""
        detail = f' | {item["detail"]}' if item.get("detail") else ""
        lines.append(f'- {item["kind"]}: {item["a"]}{target}{detail}')
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Static geometry and connectivity checks for a KiCad PCB file")
    parser.add_argument("--pcb", required=True)
    parser.add_argument("--rules", type=Path)
    parser.add_argument("--json", action="store_true", dest="json_stdout")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)

    rules = None
    if args.rules:
        rules = json.loads(args.rules.read_text(encoding="utf-8-sig"))
        if not isinstance(rules, dict):
            raise ValueError("rules JSON root must be an object")
    try:
        report = analyze_layout(args.pcb, rules=rules)
    except ValueError as exc:
        report = {
            "source": str(Path(args.pcb).resolve()),
            "board_bbox": None,
            "rules": rules or DEFAULT_RULES,
            "counts": {"modules": 0, "pads": 0, "nets": 0, "tracks": 0, "vias": 0},
            "violations": [{"kind": "input_error", "a": str(args.pcb), "detail": str(exc)}],
            "nets": {},
        }
    if args.output:
        if args.output.exists():
            raise FileExistsError(args.output)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.json_stdout:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_report(report))
    return 2 if args.strict and report["violations"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
