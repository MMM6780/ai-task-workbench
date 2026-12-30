"""技能目录（Phase D，预留扩展）：skills/<skill-name>/SKILL.md + scripts/ references/ assets/。

参考 DSH / Cherry Studio / Qoder 的技能结构：SKILL.md 用 front-matter 写 name/description，正文是使用说明。
目前只做目录规范、列举与增删（可视化编辑暂不做），执行链路暂不消费技能。
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from ..util import now_iso

_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,39}$")


def _skills_dir(config) -> Path:
    return Path(config.skills_dir)


def parse_skill_md(text: str) -> dict:
    text = text.replace("\r\n", "\n")
    meta: dict = {}
    body = text
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            head = text[4:end]
            body = text[end + 4:].lstrip("\n")
            for line in head.split("\n"):
                if ":" not in line:
                    continue
                k, v = line.split(":", 1)
                v = v.strip()
                if v.startswith('"'):
                    try:
                        v = json.loads(v)
                    except Exception:
                        v = v.strip('"')
                meta[k.strip()] = v
    return {"name": meta.get("name") or "", "description": meta.get("description") or "", "body": body}


def render_skill_md(name: str, description: str = "") -> str:
    def scalar(s: str) -> str:
        return json.dumps(s, ensure_ascii=False) if any(c in s for c in ':#"\n') else s
    lines = ["---", f"name: {scalar(name)}", f"description: {scalar(description or '')}", "---", "", f"# {name}", "", description or "（在此编写技能说明）", ""]
    return "\n".join(lines)


def list_skills(config) -> list[dict]:
    root = _skills_dir(config)
    if not root.is_dir():
        return []
    out = []
    for d in sorted(root.iterdir()):
        if not d.is_dir():
            continue
        md = d / "SKILL.md"
        info = {"name": d.name, "description": "", "valid": md.exists(), "path": str(d),
                "has_scripts": (d / "scripts").is_dir(), "has_references": (d / "references").is_dir(),
                "has_assets": (d / "assets").is_dir(), "updated_at": ""}
        if md.exists():
            try:
                parsed = parse_skill_md(md.read_text(encoding="utf-8"))
                info["description"] = parsed["description"]
                info["updated_at"] = now_iso_from_mtime(md)
            except Exception:
                info["valid"] = False
        out.append(info)
    return out


def now_iso_from_mtime(path: Path) -> str:
    from datetime import datetime, timezone
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(timespec="seconds")


def create_skill(config, name: str, description: str = "") -> dict:
    name = (name or "").strip().lower()
    if not _NAME_RE.match(name):
        raise ValueError("技能名只能是小写字母/数字/-/_，2~40 位，且以字母或数字开头")
    root = _skills_dir(config)
    root.mkdir(parents=True, exist_ok=True)
    d = root / name
    if d.exists():
        raise ValueError("同名技能已存在")
    (d / "scripts").mkdir(parents=True)
    (d / "references").mkdir()
    (d / "assets").mkdir()
    (d / "SKILL.md").write_text(render_skill_md(name, description), encoding="utf-8")
    return {"name": name, "description": description, "path": str(d)}


def delete_skill(config, name: str) -> None:
    name = (name or "").strip()
    if not _NAME_RE.match(name):
        raise ValueError("技能名不合法")
    d = _skills_dir(config) / name
    if not d.is_dir():
        raise ValueError("技能不存在")
    shutil.rmtree(d)


def read_skill(config, name: str) -> dict:
    name = (name or "").strip()
    if not _NAME_RE.match(name):
        raise ValueError("技能名不合法")
    d = _skills_dir(config) / name
    md = d / "SKILL.md"
    if not md.is_file():
        raise ValueError("技能不存在")
    parsed = parse_skill_md(md.read_text(encoding="utf-8"))
    return {"name": name, "description": parsed["description"], "body": parsed["body"]}
