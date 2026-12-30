"""路由装配：把各资源模块的路由合成一个 Router。"""
from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from . import backup, catalog, notifications, security, skills, system, tasks, usage, workspaces
from .http import Router

if TYPE_CHECKING:
    from ..services.engine import Workbench


def build_router(wb: "Workbench", on_shutdown: Callable[[], None] | None = None) -> Router:
    """创建包含全部 REST 接口的路由表。

    新增资源模块时，在这里加一行 register(router, wb)。
    """
    router = Router()
    tasks.register(router, wb)
    catalog.register(router, wb)
    notifications.register(router, wb)
    usage.register(router, wb)
    backup.register(router, wb)
    system.register(router, wb, on_shutdown=on_shutdown)
    security.register(router, wb)
    workspaces.register(router, wb)
    skills.register(router, wb)
    return router
