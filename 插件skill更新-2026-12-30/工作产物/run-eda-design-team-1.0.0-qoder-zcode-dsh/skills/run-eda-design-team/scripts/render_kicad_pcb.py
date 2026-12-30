#!/usr/bin/env python3
"""Render a KiCad PCB to PNG using the generic checker parser."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.patches import Circle, Rectangle
from PIL import Image


_CHECKER_PATH = Path(__file__).with_name("check_kicad_pcb.py")
_SPEC = importlib.util.spec_from_file_location("check_kicad_pcb", _CHECKER_PATH)
checker = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(checker)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def render_pcb(pcb_path: Path, out_path: Path, dpi: int = 300, title: str | None = None, overwrite: bool = False) -> dict:
    pcb_path = Path(pcb_path)
    out_path = Path(out_path)
    if dpi <= 0:
        raise ValueError("dpi must be positive")
    if out_path.exists() and not overwrite:
        raise FileExistsError(out_path)
    layout = checker.parse_pcb(pcb_path)
    if not layout.get("board_bbox"):
        raise ValueError("board outline is missing")

    fig, ax = plt.subplots(figsize=(16, 10), dpi=dpi)
    ax.set_facecolor("#F7F8FA")
    x0, y0, x1, y1 = layout["board_bbox"]
    ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, edgecolor="#17212B", linewidth=1.4))
    for line in layout["outline"]:
        ax.plot(
            [line["start"][0], line["end"][0]],
            [line["start"][1], line["end"][1]],
            color="#17212B",
            linewidth=1.0,
        )

    net_names = sorted({pad["net"] for module in layout["modules"] for pad in module["pads"] if pad["net"]})
    colors = {name: plt.cm.tab20(index % 20) for index, name in enumerate(net_names)}
    for module in layout["modules"]:
        for pad in module["pads"]:
            if pad["npth"]:
                ax.add_patch(Circle((pad["x"], pad["y"]), pad["width"] / 2, fill=False, edgecolor="#7A8590", linewidth=0.8))
                continue
            if not pad["net_id"]:
                continue
            ax.add_patch(
                Rectangle(
                    (pad["x"] - pad["width"] / 2, pad["y"] - pad["height"] / 2),
                    pad["width"],
                    pad["height"],
                    facecolor=colors.get(pad["net"], "#888888"),
                    edgecolor="#263442",
                    linewidth=0.35,
                    alpha=0.95,
                )
            )
        if module["ref"] and not module["ref"].startswith("H"):
            ax.text(module["x"], module["y"] - 1.0, module["ref"], ha="center", va="bottom", fontsize=5.2, color="#17212B")

    for layer, color, alpha, linestyle in (("F.Cu", "#C94732", 0.72, "-"), ("B.Cu", "#2E6F9E", 0.62, "--")):
        segments = [[track["start"], track["end"]] for track in layout["tracks"] if track["layer"] == layer]
        if segments:
            ax.add_collection(LineCollection(segments, colors=color, linewidths=0.65, alpha=alpha, linestyles=linestyle))
    for via in layout["vias"]:
        ax.add_patch(Circle((via["x"], via["y"]), via["width"] / 2, facecolor="#FFF7ED", edgecolor="#8B5A2B", linewidth=0.35))
        ax.add_patch(Circle((via["x"], via["y"]), via["drill"] / 2, facecolor="#F7F8FA", edgecolor="none"))

    ax.set_aspect("equal", adjustable="box")
    ax.set_xlim(x0 - 2, x1 + 2)
    ax.set_ylim(y1 + 2, y0 - 2)
    ax.set_xlabel("X (mm)")
    ax.set_ylabel("Y (mm)")
    ax.grid(True, color="#DCE2E7", linewidth=0.35, alpha=0.7)
    ax.set_title(
        f"{title or 'KiCad PCB'} — {len(layout['tracks'])} tracks, {len(layout['vias'])} vias\n"
        "F.Cu solid red · B.Cu dashed blue",
        fontsize=12,
    )
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)
    with Image.open(out_path) as image:
        width, height = image.size
    return {
        "output": str(out_path.resolve()),
        "dpi": dpi,
        "dimensions": [width, height],
        "sha256": _sha256(out_path),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Render a KiCad PCB to PNG")
    parser.add_argument("--pcb", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--dpi", type=int, default=300)
    parser.add_argument("--title")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = render_pcb(args.pcb, args.out, dpi=args.dpi, title=args.title, overwrite=args.overwrite)
    except (OSError, ValueError) as exc:
        print({"status": "fail", "error": str(exc)})
        return 2
    print({"status": "pass", **result})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
