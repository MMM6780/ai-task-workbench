#!/data/data/com.termux/files/usr/bin/bash
# EDA 项目手机一键下载（Termux 脚本）
# 用法：把本文件放到手机，在 Termux 里执行：bash download-eda-termux.sh
set -u
OUT="${HOME}/eda-refs"
mkdir -p "$OUT"
cd "$OUT" || exit 1

URLS=(
  "kicad-tools.zip|https://codeload.github.com/rjwalters/kicad-tools/zip/refs/heads/main"
  "skidl.zip|https://codeload.github.com/devbisme/skidl/zip/refs/heads/master"
  "TimurZJ-KiCAD-MCP.zip|https://codeload.github.com/TimurZJ/KiCAD-MCP/zip/refs/heads/main"
  "bunnyf-pcb-mcp.zip|https://codeload.github.com/bunnyf/pcb-mcp/zip/refs/heads/main"
  "atopile.zip|https://codeload.github.com/atopile/atopile/zip/refs/heads/main"
  "tscircuit.zip|https://codeload.github.com/tscircuit/tscircuit/zip/refs/heads/main"
  "OpenROAD.zip|https://codeload.github.com/The-OpenROAD-Project/OpenROAD/zip/refs/heads/master"
)

echo "下载目录：$OUT"
i=0
for item in "${URLS[@]}"; do
  i=$((i + 1))
  name="${item%%|*}"
  url="${item#*|}"
  echo "[$i/${#URLS[@]}] 下载 $name ..."
  curl -L --retry 3 --retry-delay 2 -C - -o "$name" "$url" || echo "  失败：$name（可重跑本脚本续传）"
done
echo "全部下载结束，文件在：$OUT"
ls -lh "$OUT"
