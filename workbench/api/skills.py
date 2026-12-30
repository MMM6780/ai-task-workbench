"""技能与插件目录接口（Phase D，预留扩展）。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from .http import ApiError, Request, Router
from ..services import skills as skills_mod

if TYPE_CHECKING:
    from ..services.engine import Workbench


def register(router: Router, wb: "Workbench") -> None:
    def list_skills(req: Request) -> dict:
        return {"ok": True, "skills": skills_mod.list_skills(wb.config), "dir": str(wb.config.skills_dir)}

    def create_skill(req: Request) -> dict:
        skill = skills_mod.create_skill(wb.config, req.body.get("name") or "", req.body.get("description") or "")
        return {"ok": True, "skill": skill}

    def get_skill(req: Request) -> dict:
        return {"ok": True, "skill": skills_mod.read_skill(wb.config, req.params["name"])}

    def delete_skill(req: Request) -> dict:
        skills_mod.delete_skill(wb.config, req.params["name"])
        return {"ok": True}

    def list_plugins(req: Request) -> dict:
        path = Path(wb.config.plugins_dir) / "installed.json"
        plugins: list = []
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                plugins = data if isinstance(data, list) else (data.get("plugins") or [])
            except Exception as exc:
                raise ApiError(f"installed.json 解析失败：{exc}", 500) from exc
        return {"ok": True, "plugins": plugins, "dir": str(wb.config.plugins_dir)}

    router.get("/api/skills", list_skills)
    router.post("/api/skills", create_skill)
    router.get("/api/skills/{name}", get_skill)
    router.delete("/api/skills/{name}", delete_skill)
    router.get("/api/plugins", list_plugins)
