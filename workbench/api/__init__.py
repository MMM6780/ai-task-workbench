"""接口层（HTTP API）。

目录约定——每个子模块负责一类资源的路由，互不依赖：

    http.py      路由表、请求上下文（Request）、统一响应（Response）与 ApiError
    router.py    把各资源模块的路由装配成一个 Router（build_router）
    tasks.py     任务：看板列表、详情、提交、四关审批动作（approve/reject/supplement/intervene/cancel）
    catalog.py   目录：团队、模型提供方、密钥
    system.py    系统：健康检查、设置、审计、统计、退出

新增接口的步骤：
    1. 在对应资源模块的 register(router, wb) 里加一条 router.get/post/delete；
    2. 处理函数接收 Request，返回 dict（200 JSON）或 Response(status, data)；
    3. 业务错误 raise ApiError("提示", 状态码)。
"""
from .http import ApiError, FileResponse, Request, Response, Router
from .router import build_router

__all__ = ["ApiError", "FileResponse", "Request", "Response", "Router", "build_router"]
