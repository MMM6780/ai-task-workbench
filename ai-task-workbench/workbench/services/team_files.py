"""团队模板文件夹（Phase D）：把团队落盘为 teams/<folder>/team.json + roles/<role-key>.md，并支持从文件夹导入。

文件夹是团队模板的可读、可版本管理的投影；唯一事实源仍是数据库（teams / team_roles）。
导出覆盖同名文件夹；导入创建新的自定义团队（内置团队不可被文件夹覆盖）。
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from ..util import now_iso

_ROLE_LIST_KEYS = ("tools", "input_artifacts", "output_artifacts")


def _slug(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_-]+", "-", (text or "").strip()).strip("-").lower()
    return s


def team_folder_name(team: dict) -> str:
    """团队目录名：名称的 ASCII slug；中文等无 ASCII 时用 team-<id>。"""
    base = _slug(team.get("name") or "")
    return base or f"team-{team.get('id')}"


def _role_file_name(role: dict) -> str:
    key = _slug(role.get("role_key") or "")
    return f"{key or 'role-' + str(role.get('id') or 0)}.md"


def _yaml_scalar(value: str) -> str:
    """front-matter 单行标量：含冒号/引号/换行时用 JSON 字符串（JSON 是 YAML 的子集）。"""
    text = "" if value is None else str(value)
    if text == "" or any(ch in text for ch in ':#"\'{}[]\n') or text != text.strip():
        return json.dumps(text, ensure_ascii=False)
    return text


def _parse_scalar(text: str) -> str:
    text = text.strip()
    if text.startswith('"'):
        try:
            return json.loads(text)
        except Exception:
            return text.strip('"')
    return text


def render_role_md(role: dict) -> str:
    lines = ["---"]
    lines.append(f"role_key: {_yaml_scalar(role.get('role_key') or '')}")
    lines.append(f"name: {_yaml_scalar(role.get('name') or '')}")
    lines.append(f"duty: {_yaml_scalar(role.get('duty') or '')}")
    lines.append(f"capability: {_yaml_scalar(role.get('capability') or 'text')}")
    for key in _ROLE_LIST_KEYS:
        items = role.get(key) or []
        if not isinstance(items, list):
            items = [str(items)]
        lines.append(f"{key}: {json.dumps([str(x) for x in items], ensure_ascii=False)}")
    lines.append("---")
    lines.append("")
    lines.append(role.get("prompt") or "")
    lines.append("")
    return "\n".join(lines)


def parse_role_md(text: str) -> dict:
    """解析 roles/*.md：简单 front-matter（key: value，列表用 JSON/方括号）+ 正文作为 prompt。"""
    text = text.replace("\r\n", "\n")
    meta: dict = {}
    body = text
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            head = text[4:end]
            body = text[end + 4:]
            if body.startswith("\n"):
                body = body[1:]
            for line in head.split("\n"):
                if ":" not in line:
                    continue
                k, v = line.split(":", 1)
                k = k.strip()
                v = v.strip()
                if k in _ROLE_LIST_KEYS:
                    try:
                        parsed = json.loads(v)
                        if not isinstance(parsed, list):
                            parsed = [str(parsed)]
                    except Exception:
                        inner = v.strip("[]")
                        parsed = [p.strip().strip('"\'') for p in inner.split(",") if p.strip()]
                    meta[k] = [str(x) for x in parsed]
                else:
                    meta[k] = _parse_scalar(v)
    role = {
        "role_key": meta.get("role_key") or "",
        "name": meta.get("name") or "",
        "duty": meta.get("duty") or "",
        "capability": meta.get("capability") or "text",
        "prompt": body.strip("\n"),
    }
    for key in _ROLE_LIST_KEYS:
        role[key] = meta.get(key) or []
    return role


def _write_team_folder(teams_dir: Path, team: dict, folder: str | None = None) -> Path:
    teams_dir.mkdir(parents=True, exist_ok=True)
    folder = folder or team_folder_name(team)
    target = teams_dir / folder
    # 清理旧的同名投影目录（按 team.json 中的 team_id 识别），避免改名后残留
    for other in teams_dir.iterdir():
        if not other.is_dir() or other == target:
            continue
        meta_path = other / "team.json"
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if meta.get("team_id") == team.get("id"):
                shutil.rmtree(other, ignore_errors=True)
    if target.exists():
        shutil.rmtree(target)
    roles_dir = target / "roles"
    roles_dir.mkdir(parents=True, exist_ok=True)
    roles = team.get("roles") or []
    manifest_roles = []
    for i, role in enumerate(roles):
        fname = _role_file_name(role)
        # 同 role_key 去重
        if any(r.get("file") == f"roles/{fname}" for r in manifest_roles):
            fname = f"{Path(fname).stem}-{i}.md"
        (roles_dir / fname).write_text(render_role_md(role), encoding="utf-8")
        manifest_roles.append({
            "role_key": role.get("role_key") or "",
            "name": role.get("name") or "",
            "file": f"roles/{fname}",
        })
    manifest = {
        "team_id": team.get("id"),
        "name": team.get("name") or "",
        "description": team.get("description") or "",
        "is_builtin": bool(team.get("is_builtin")),
        "exported_at": now_iso(),
        "roles": manifest_roles,
    }
    (target / "team.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def export_team(config, team: dict) -> str:
    """把团队导出为文件夹，返回文件夹路径。"""
    target = _write_team_folder(Path(config.teams_dir), team)
    return str(target)


def export_all(config, teams: list[dict]) -> list[str]:
    return [export_team(config, t) for t in teams]


def remove_team_folder(config, team: dict) -> None:
    """删除某团队对应的文件夹投影（按 team.json 的 team_id 识别）。"""
    teams_dir = Path(config.teams_dir)
    if not teams_dir.is_dir():
        return
    for other in teams_dir.iterdir():
        if not other.is_dir():
            continue
        meta_path = other / "team.json"
        if not meta_path.exists():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if meta.get("team_id") == team.get("id"):
            shutil.rmtree(other, ignore_errors=True)


def read_team_folder(config, folder: str) -> dict:
    """读取 teams/<folder>/ 的团队定义（不写库）。"""
    teams_dir = Path(config.teams_dir)
    safe = _slug(folder)
    if not safe or safe != folder:
        raise ValueError("团队文件夹名不合法")
    target = teams_dir / safe
    manifest_path = target / "team.json"
    if not manifest_path.exists():
        raise ValueError("团队文件夹不存在或缺少 team.json")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError(f"team.json 解析失败：{exc}") from exc
    roles = []
    listed = manifest.get("roles") if isinstance(manifest.get("roles"), list) else None
    if listed:
        files = []
        for entry in listed:
            rel = (entry or {}).get("file") if isinstance(entry, dict) else None
            if not rel:
                continue
            p = target / rel
            if not p.is_file():
                raise ValueError(f"角色文件不存在：{rel}")
            files.append(p)
    else:
        files = sorted((target / "roles").glob("*.md")) if (target / "roles").is_dir() else []
    for p in files:
        role = parse_role_md(p.read_text(encoding="utf-8"))
        if not role.get("name"):
            role["name"] = p.stem
        if not role.get("role_key"):
            role["role_key"] = p.stem
        roles.append(role)
    return {
        "folder": safe,
        "name": (manifest.get("name") or "").strip() or safe,
        "description": manifest.get("description") or "",
        "roles": roles,
    }


def import_team_folder(wb, folder: str, name: str | None = None) -> int:
    """从 teams/<folder>/ 导入为新的自定义团队，返回新团队 id。"""
    data = read_team_folder(wb.config, folder)
    team_name = (name or "").strip() or data["name"]
    try:
        return wb.create_team(team_name, data["description"], data["roles"])
    except ValueError as exc:
        if "同名团队已存在" in str(exc):
            base = team_name
            i = 2
            while wb.db.query_one("SELECT id FROM teams WHERE name = ?", (f"{base}（导入{i}）",)):
                i += 1
            return wb.create_team(f"{base}（导入{i}）", data["description"], data["roles"])
        raise


def list_team_folders(config) -> list[dict]:
    """列出 teams/ 下可导入的文件夹投影。"""
    teams_dir = Path(config.teams_dir)
    if not teams_dir.is_dir():
        return []
    out = []
    for d in sorted(teams_dir.iterdir()):
        if not d.is_dir() or not (d / "team.json").exists():
            continue
        try:
            meta = json.loads((d / "team.json").read_text(encoding="utf-8"))
        except Exception:
            continue
        out.append({
            "folder": d.name,
            "team_id": meta.get("team_id"),
            "name": meta.get("name") or d.name,
            "description": meta.get("description") or "",
            "is_builtin": bool(meta.get("is_builtin")),
            "roles": len(meta.get("roles") or []),
            "exported_at": meta.get("exported_at") or "",
        })
    return out
