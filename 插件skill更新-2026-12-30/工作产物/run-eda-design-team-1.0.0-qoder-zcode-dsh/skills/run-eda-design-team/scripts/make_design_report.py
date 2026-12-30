#!/usr/bin/env python3
"""Generate a design report from generic JSON and relative image paths."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import sys

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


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


def _fitted_image(path: Path, max_width_mm: float, max_height_mm: float) -> Image:
    with PILImage.open(path) as image:
        width, height = image.size
    scale = min(max_width_mm / width, max_height_mm / height)
    return Image(str(path), width=width * scale * mm, height=height * scale * mm)


def build_report(data_path: Path, out_path: Path, overwrite: bool = False) -> dict:
    data = json.loads(data_path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or data.get("schemaVersion") != 1:
        raise ValueError("unsupported report data schema")
    if out_path.exists() and not overwrite:
        raise FileExistsError(out_path)
    root = (data_path.parent / data.get("root", ".")).resolve()
    if not root.is_dir():
        raise ValueError("report root is not a directory")

    styles = getSampleStyleSheet()
    title_style = styles["Title"]
    title_style.fontName = "Helvetica"
    heading_style = styles["Heading2"]
    body_style = styles["BodyText"]
    story = [Paragraph(str(data.get("title", "Design report")), title_style), Spacer(1, 8 * mm)]
    for section in data.get("sections", []):
        if not isinstance(section, dict):
            raise ValueError("section must be an object")
        if section.get("heading"):
            story.append(Paragraph(str(section["heading"]), heading_style))
        for paragraph in section.get("paragraphs", []):
            story.append(Paragraph(str(paragraph), body_style))
            story.append(Spacer(1, 2 * mm))
        table_data = section.get("table")
        if table_data:
            table = Table(table_data)
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF3")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#AAB6C0")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]))
            story.append(table)
            story.append(Spacer(1, 4 * mm))
        image_spec = section.get("image")
        if image_spec:
            name = image_spec.get("path", "")
            if not safe_relative(name):
                raise ValueError(f"unsafe image path: {name}")
            image_path = (root / name).resolve()
            if image_path != root and not image_path.is_relative_to(root):
                raise ValueError(f"image path escapes root: {name}")
            if not image_path.is_file():
                raise ValueError(f"image missing: {name}")
            max_width = float(image_spec.get("maxWidthMm", 166))
            max_height = float(image_spec.get("maxHeightMm", 104))
            if max_width <= 0 or max_height <= 0:
                raise ValueError("image dimensions must be positive")
            story.append(_fitted_image(image_path, max_width, max_height))
            story.append(Spacer(1, 4 * mm))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(out_path), pagesize=A4, rightMargin=16 * mm, leftMargin=16 * mm, topMargin=16 * mm, bottomMargin=16 * mm)
    doc.build(story)
    return {"output": str(out_path.resolve()), "sha256": sha256(out_path), "bytes": out_path.stat().st_size}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Generate a generic design report PDF.")
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = build_report(args.data, args.out, overwrite=args.overwrite)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print({"status": "fail", "error": str(exc)})
        return 2
    print({"status": "pass", **result})
    return 0


if __name__ == "__main__":
    sys.exit(main())
