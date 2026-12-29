"""打包专用入口：双击 exe 时启动本地服务并自动打开浏览器。

与 `python -m workbench`（不带子命令）等价：
- 双击即用，不需要任何参数；
- 无控制台模式下如果启动出错，会弹中文提示框而不是静默闪退。
"""
from __future__ import annotations

import sys
import traceback


def _fatal(message: str) -> None:
    print(message)
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, message, "AI 任务工作台", 0x10)
        except Exception:
            pass


def main() -> int:
    try:
        from workbench.__main__ import main as cli_main
        return cli_main(sys.argv[1:])
    except SystemExit as exc:
        return int(exc.code or 0)
    except BaseException:
        _fatal("AI 任务工作台启动失败：\n\n" + traceback.format_exc())
        return 1


if __name__ == "__main__":
    sys.exit(main())
