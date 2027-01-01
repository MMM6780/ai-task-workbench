#!/bin/sh
set -eu
src=$(CDPATH= cd -P "$(dirname "$0")" && pwd)
root="${CODEX_HOME:-$HOME/.codex}/skills"
for name in product-selector xianyu-scout shopping-cart skill-platform-builder skill-review precise-prompt chat-ime; do
    if [ ! -f "$src/$name/SKILL.md" ]; then
        echo "Please extract the entire ZIP first." >&2
        exit 1
    fi
done
mkdir -p "$root"
for name in product-selector xianyu-scout shopping-cart skill-platform-builder skill-review precise-prompt chat-ime; do
    dest="$root/$name"
    if [ -e "$dest" ] || [ -L "$dest" ]; then
        printf 'Skipped existing: %s\n' "$dest"
        continue
    fi
    mkdir "$dest"
    for item in "$src/$name/"*; do
        [ "$item" = "$src/$name/windows" ] && continue
        cp -R "$item" "$dest/"
    done
    printf 'Installed: %s\n' "$dest"
done
echo 'Restart Codex to load new skills.'
