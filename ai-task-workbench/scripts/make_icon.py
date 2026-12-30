"""生成应用图标 workbench/ui/icon.ico（开发期一次性脚本，运行需要 Pillow，打包产物不依赖）。

用法：python scripts/make_icon.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "workbench" / "ui" / "icon.ico"
SIZE = 256


def build() -> Image.Image:
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # 深蓝圆角底板
    d.rounded_rectangle((10, 10, SIZE - 10, SIZE - 10), radius=48, fill=(24, 52, 92, 255))
    # 电路走线（金色）
    gold = (240, 185, 70, 255)
    trace = (86, 148, 224, 255)
    for y in (78, 128, 178):
        d.line((44, y, 118, y), fill=trace, width=10)
        d.ellipse((112, y - 12, 136, y + 12), fill=gold)
    d.line((168, 60, 168, 196), fill=trace, width=10)
    d.line((168, 128, 212, 128), fill=trace, width=10)
    d.ellipse((156, 48, 180, 72), fill=gold)
    d.ellipse((156, 184, 180, 208), fill=gold)
    d.ellipse((200, 116, 224, 140), fill=gold)
    # 中央芯片方块
    d.rounded_rectangle((96, 92, 168, 164), radius=14, fill=(250, 252, 255, 255))
    d.rounded_rectangle((114, 110, 150, 146), radius=8, fill=(24, 52, 92, 255))
    return img


def main() -> None:
    img = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(f"已生成 {OUT}（{OUT.stat().st_size} 字节）")


if __name__ == "__main__":
    main()
