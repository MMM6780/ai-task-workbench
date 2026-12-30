#!/usr/bin/env python3
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote

FORBIDDEN_DIRS = {".git", "__pycache__", "__MACOSX", ".pytest_cache", ".mypy_cache"}
FORBIDDEN_FILES = {".env", ".DS_Store", "credentials.json", "installed_plugins_v2.json", "settings.json"}
SECRET_PATTERNS = [
    re.compile(r"AKIA" + r"[0-9A-Z]{16}"),
    re.compile(r"sk-" + r"[A-Za-z0-9]{20,}"),
    re.compile(r"gh" + r"p_[A-Za-z0-9]{20,}"),
    re.compile(r"-----BEGIN " + r"(?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]
LINK_PATTERN = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
SEMVER_PATTERN = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


def fail(errors, message):
    errors.append(message)


def parse_frontmatter(text):
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("缺少 YAML frontmatter 起始标记")
    end = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            end = index
            break
    if end is None:
        raise ValueError("缺少 YAML frontmatter 结束标记")
    metadata = {}
    for line in lines[1:end]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" not in stripped:
            raise ValueError(f"frontmatter 行格式错误：{stripped}")
        key, value = stripped.split(":", 1)
        key = key.strip()
        if not key or key in metadata:
            raise ValueError(f"frontmatter 字段为空或重复：{key}")
        metadata[key] = value.strip().strip('"').strip("'")
    return metadata


def is_skippable_link(target):
    return target.startswith(("#", "http://", "https://", "mailto:", "tel:"))


def validate(root):
    errors = []
    root = root.resolve()
    if not root.is_dir():
        return [f"插件目录不存在：{root}"], 0

    manifest_path = root / ".qoder-plugin" / "plugin.json"
    if not manifest_path.is_file():
        fail(errors, "缺少 .qoder-plugin/plugin.json")
        manifest = {}
    else:
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            fail(errors, f"plugin.json 无法读取或解析：{exc}")
            manifest = {}
        if not isinstance(manifest, dict):
            fail(errors, "plugin.json 顶层必须是对象")
            manifest = {}

    name = manifest.get("name")
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
        fail(errors, "manifest.name 必须是 kebab-case 字符串")
    elif name != root.name and not (SEMVER_PATTERN.fullmatch(root.name) and name == root.parent.name):
        fail(errors, f"manifest.name={name!r} 与目录名 {root.name!r} 不一致")
    if not isinstance(manifest.get("displayName"), str) or not manifest["displayName"].strip():
        fail(errors, "manifest.displayName 必须是非空字符串")
    version = manifest.get("version")
    if not isinstance(version, str) or not SEMVER_PATTERN.fullmatch(version):
        fail(errors, "manifest.version 必须是 x.y.z 格式")
    if not isinstance(manifest.get("description"), str) or len(manifest["description"].strip()) < 10:
        fail(errors, "manifest.description 必须是至少 10 个字符的说明")
    keywords = manifest.get("keywords")
    if not isinstance(keywords, list) or not keywords or not all(isinstance(item, str) for item in keywords):
        fail(errors, "manifest.keywords 必须是非空字符串数组")

    declared = manifest.get("components")
    if declared is not None:
        if not isinstance(declared, dict):
            fail(errors, "manifest.components 必须是对象")
        else:
            for key, value in declared.items():
                candidates = value if isinstance(value, list) else [value]
                for item in candidates:
                    if isinstance(item, str) and not (root / item).exists():
                        fail(errors, f"manifest.components.{key} 指向不存在的路径：{item}")

    skill_paths = sorted(root.glob("skills/*/SKILL.md"))
    if not skill_paths:
        fail(errors, "未找到 skills/*/SKILL.md")
    for skill_path in skill_paths:
        relative = skill_path.relative_to(root).as_posix()
        try:
            metadata = parse_frontmatter(skill_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            fail(errors, f"{relative} frontmatter 无效：{exc}")
            continue
        if metadata.get("name") != skill_path.parent.name:
            fail(errors, f"{relative} 的 name 必须与目录 {skill_path.parent.name!r} 一致")
        if len(metadata.get("description", "").strip()) < 20:
            fail(errors, f"{relative} 的 description 过短或缺失")

    if not (root / "README.md").is_file():
        fail(errors, "缺少 README.md")

    markdown_paths = sorted(root.rglob("*.md"))
    link_count = 0
    for markdown_path in markdown_paths:
        try:
            text = markdown_path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            fail(errors, f"Markdown 文件无法读取：{markdown_path.relative_to(root)}：{exc}")
            continue
        for target in LINK_PATTERN.findall(text):
            target = target.strip()
            if is_skippable_link(target):
                continue
            link_count += 1
            path_part = unquote(target.split("#", 1)[0].split("?", 1)[0])
            if not path_part:
                continue
            if not (markdown_path.parent / path_part).resolve().exists():
                fail(errors, f"无效相对链接：{markdown_path.relative_to(root).as_posix()} -> {target}")

    file_count = 0
    for path in root.rglob("*"):
        relative = path.relative_to(root).as_posix()
        if any(part in FORBIDDEN_DIRS for part in path.relative_to(root).parts):
            fail(errors, f"包含禁止的缓存或状态目录：{relative}")
            continue
        if path.is_symlink():
            fail(errors, f"包含符号链接：{relative}")
            continue
        if not path.is_file():
            continue
        file_count += 1
        if path.name in FORBIDDEN_FILES or path.suffix == ".pyc":
            fail(errors, f"包含禁止的本地状态或缓存文件：{relative}")
            continue
        if path.stat().st_size > 2_000_000:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                fail(errors, f"发现疑似密钥格式：{relative}")
                break

    return errors, file_count


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
    errors, file_count = validate(root)
    if errors:
        print(f"验证失败：发现 {len(errors)} 个问题")
        for error in errors:
            print(f"- {error}")
        return 1
    skill_count = len(list(root.glob("skills/*/SKILL.md")))
    print(f"验证通过：{skill_count} 个 Skill，{file_count} 个文件，manifest、frontmatter、相对链接和敏感文件检查均通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
