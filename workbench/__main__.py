"""命令行入口：``python -m workbench [serve|demo|stats]``。

子命令：
  serve   启动本地服务并打开界面窗口（默认；不写子命令等同 serve）
  demo    在命令行跑通一遍「提交 → 四级审批 → 执行 → 交付」闭环（用本地兜底引擎）
  stats   打印当前数据统计（JSON）

通用参数：
  --data-dir  数据目录，默认 ``%LOCALAPPDATA%\\AITaskWorkbench``
  --host      监听地址，默认 127.0.0.1
  --port      监听端口，默认 8765（被占用时自动顺延）
  --no-browser  serve 时只起服务、不打开界面窗口（脚本/调试用）
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import DEFAULT_HOST, DEFAULT_PORT, AppConfig, _default_data_dir
from .services.engine import Workbench


def _demo(wb: Workbench) -> int:
    """跑一遍完整审批闭环演示。"""
    task = wb.submit(
        "给老板写一份竞品调研纪要",
        "调研三款同类产品的价格与功能，交付一份不超过 800 字的纪要。不要编造数据，来源要标注。",
        team_id=None,
    )
    print(f"[1/4] 意图理解完成，待提交确认：{task['spec']['restatement'][:60]}...")
    task = wb.approve(task["id"], "复述准确")
    print(f"[2/4] 方案审批：{task['plan']['summary']}")
    for s in wb.subtasks(task["id"]):
        print(f"      - {s['title']}（{s['assigned_role']}）")
    task = wb.approve(task["id"], "方案可行")
    plan = task["exec_plan"]
    print(f"[3/4] 执行前确认：预估 {plan['total_est_cost']} 元，{len(plan['items'])} 个子任务")
    task = wb.approve(task["id"], "预算确认")
    print(f"[4/4] 结果验收：{task['stage_label']} / {task['status_label']}")
    task = wb.approve(task["id"], "验收通过")
    print(f"完成：{task['stage_label']}，报告共 {len(task['report']['subtasks'])} 项")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """构建命令行参数解析器。"""
    parser = argparse.ArgumentParser(prog="workbench", description="AI 任务工作台")
    parser.add_argument("--data-dir", default=None,
                        help=f"数据目录（默认 {_default_data_dir()}）")
    parser.add_argument("--host", default=None, help=f"监听地址（默认 {DEFAULT_HOST}）")
    parser.add_argument("--port", type=int, default=None, help=f"监听端口（默认 {DEFAULT_PORT}）")
    parser.add_argument("--no-browser", action="store_true", help="启动服务后不打开界面窗口")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("serve", help="启动本地服务并打开界面窗口（默认）")
    sub.add_parser("demo", help="跑一遍审批闭环演示")
    sub.add_parser("stats", help="打印数据统计")
    return parser


def config_from_args(args: argparse.Namespace) -> AppConfig:
    """把命令行参数合并进默认配置。"""
    config = AppConfig()
    if args.data_dir:
        config.data_dir = Path(args.data_dir)
    if args.host:
        config.host = args.host
    if args.port:
        config.port = args.port
    return config


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = config_from_args(args)

    if args.cmd == "demo":
        return _demo(Workbench(config))
    if args.cmd == "stats":
        print(json.dumps(Workbench(config).stats(), ensure_ascii=False, indent=2))
        return 0

    from .server import run

    run(config, open_browser=False if args.no_browser else None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
