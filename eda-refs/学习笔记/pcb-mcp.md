# pcb-mcp（kicad-mcp-server）源码学习笔记

## 1. 一句话定位与许可证

- 定位：基于 MCP（Model Context Protocol）stdio 的 KiCad 9 服务器，把 kicad-cli 与 pcbnew Python API 封装成 23 个工具（DRC/ERC、铺铜、FreeRouting 自动布线、Gerber/BOM/网表/3D/SVG/PDF/STEP/JLCPCB 交付包导出、板子信息、文件读取、异步任务管理）。
- 许可证：**以 `LICENSE` 文件为准为 MIT**（文件全文为 MIT License，"Copyright (c) 2025 MCP Contributors"）。
- 注意矛盾：`pyproject.toml` 的 classifier 写 GPLv3+，`README_CN.md` 徽章为 GPL v3，`CHANGELOG.md` v3.5.0 明确写 "License: Changed from MIT to GPL-3.0-or-later"。`LICENSE` 文件文本与这些声明不一致，且版权人写的是 "MCP Contributors"，明显是从 MCP registry 模板带过来的残留。**结论：按任务要求以 LICENSE 文件为准记为 MIT，但实际使用前必须向作者确认，不应把 GPL-3.0-or-later 声明当不存在。**

## 2. 技术栈、目录结构、运行方式、依赖

- 语言/版本：Python `>=3.10`，全量类型注解（含 `py.typed`），零运行时第三方依赖（`pyproject.toml` `dependencies = []`，纯标准库：`json`、`subprocess`、`pathlib`、`dataclasses`、`logging`、`base64` 等）。
- 可选外部依赖（`requirements.txt` 注释与 `scripts/install.sh`）：KiCad 9.x（`kicad-cli`）、`pcbnew` Python 模块（随 KiCad 安装）、Java 17 + FreeRouting 1.9.0 jar、`xvfb`（无显示环境渲染/布线）；开发依赖 pytest/pytest-cov/mypy/ruff。
- 入口：`pyproject.toml` 注册 `kicad-mcp-server = kicad_mcp_server.__main__:main`；`python -m kicad_mcp_server`；旧版 `kicad_mcp_server.py` 仍可运行。`server.json` 为 MCP Registry 发布元数据（PyPI 包 `kicad-mcp-server`，stdio 传输）。
- 目录结构：

```
kicad_mcp_server/
  __main__.py          stdio JSON-RPC 主循环、信号处理
  config.py            KICAD_MCP_* 环境变量配置（frozen dataclass + 单例）
  protocol.py          MCP 协议分发（initialize / tools/list / tools/call）
  pcbnew_api.py        可选导入 pcbnew
  tools/
    registry.py        23 个工具的 JSON Schema 注册表 + handler 映射
    checks.py          run_drc / run_erc（kicad-cli）
    operations.py      fill_zones / auto_route（pcbnew + FreeRouting）
    exports.py         Gerber/BOM/网表/3D/SVG/PDF/STEP/JLCPCB/一键全导出
    info.py            list_projects / get_board_info / get_output_files / get_version
    files.py           read_file（文本/二进制 base64）
    tasks.py           get_task_status / list_tasks / cleanup_tasks
  utils/
    paths.py           路径安全校验、项目名校验、输出目录创建
    subprocess.py      run_cmd（list 参数、超时、xvfb 包装、统一 CommandResult）
    tasks.py           TaskManager（文件系统落盘的任务/脚本/日志/状态）
    logging.py         stderr 结构化日志
tests/                 55 个 pytest 单元测试（config/paths/tasks/protocol/files）
scripts/               install.sh / pcb-sync.sh / update.sh（Linux 部署脚本）
examples/usb_nvme_adapter/  完整 AI 设计示例项目（bom.csv、3D png/glb/step、PDF/SVG）
```

- 运行方式：MCP 客户端以 stdio 拉起 `kicad-mcp-server`（`examples/claude_code_config.json` 演示经 SSH 调 VPS 上的服务器）；`scripts/install.sh` 面向 Ubuntu 22.04+/Debian 12，安装 KiCad 9、openjdk-17、xvfb、FreeRouting 到 `/opt/freerouting.jar`，建立 `/root/pcb/{mcp,projects,tasks}`。注意该脚本仍拷贝旧的单文件 `kicad_mcp_server.py`，与 v3.5.0 的模块化包结构不同步。

## 3. 核心模块与关键函数/类

### 3.1 协议与入口
- `main`（`kicad_mcp_server/__main__.py:46-111`）：stdin 逐行 `json.loads` → `handle_request` → stdout `print(json.dumps(response), flush=True)`；JSON 解析失败回 `-32700`；注册 SIGTERM/SIGINT/SIGHUP 优雅退出；stdout 只用于协议，日志走 stderr。
- `setup_logging`（`kicad_mcp_server/utils/logging.py:35-68`）：`MCPFormatter` 给每行加 `[MCP]`/`[MCP:WARN]`/`[MCP:ERROR]` 前缀，`StreamHandler(sys.stderr)`，`propagate=False`。
- `Config`（`kicad_mcp_server/config.py:14-81`）：`@dataclass(frozen=True)`，全部从 `os.environ` 读：`KICAD_MCP_PROJECTS_BASE`（默认 `/root/pcb/projects`）、`KICAD_MCP_TASKS_DIR`（`/root/pcb/tasks`）、`KICAD_MCP_KICAD_CLI`、`KICAD_MCP_FREEROUTING_JAR`（`/opt/freerouting.jar`）、`KICAD_MCP_JAVA_CMD`、`default_timeout=300`、`autoroute_sync_timeout=600`、`max_file_size=10MB`、渲染 1920x1080、`task_max_age_days=7`；`binary_extensions={.png,.jpg,.jpeg,.gif,.zip,.pdf,.step,.glb,.bmp,.ico}`；`output_subdirs=(output/gerber, output/bom, output/3d, output/reports, output/jlcpcb, output/docs, output/images, output/netlist, output/backup)`。`get_config/set_config/reset_config` 单例。
- `protocol.py`（`kicad_mcp_server/protocol.py:18` 起）：`PROTOCOL_VERSION="2024-11-05"`；`handle_request` 处理 `initialize`（`capabilities.tools={}`）、`notifications/initialized`（返回 None）、`tools/list`（由 `TOOLS` 生成 name/description/inputSchema）、`tools/call`（`get_tool_handler` → `handler(**arguments)` → `result.content=[{type:text, text:json.dumps(result, ensure_ascii=False, indent=2)}]`，异常回 error `-32000`，未知方法 `-32601`）。**未发现** resources/prompts 支持。

### 3.2 工具注册 `kicad_mcp_server/tools/registry.py`
- `TOOLS`（`tools/registry.py:32-254`）：23 个工具的完整 JSON Schema。清单：`list_projects`、`run_drc`、`run_erc`、`fill_zones`、`auto_route(project, max_passes=100, async_mode=True)`、`get_task_status`、`list_tasks`、`cleanup_tasks`、`get_board_info`、`export_gerber`、`export_bom`、`export_netlist(format enum kicadxml/spice/cadstar/orcadpcb2)`、`export_3d(view enum top/bottom/front/back/iso/iso_back/all)`、`export_svg`、`export_pdf`、`export_sch_pdf`、`export_sch_svg`、`export_step`、`export_jlcpcb`、`export_all`、`get_output_files`、`read_file`、`get_version`。
- `_HANDLERS`（`tools/registry.py:258-286`）：name → lambda 映射；`get_tool_handler`（`:289-299`）查表返回或抛错。

### 3.3 检查类工具 `kicad_mcp_server/tools/checks.py`
- `tool_run_drc`（`tools/checks.py:23-73`）：`validate_project_path` → `find_pcb_file` → `ensure_output_dirs` → `run_cmd([kicad_cli,"pcb","drc",pcb,"--severity-all","--format","json","--output", output/reports/drc_report.json])` → `json.load` → `violations=data.get("violations", [])` → 返回 `success`、violations 数、报告文件路径、`summary` 为前 10 条 `{type, desc}`（**丢弃 severity/坐标等字段**）。
- `tool_run_erc`（`tools/checks.py:76-128`）：同构，命令 `sch erc`，`violations=data.get("violations", data.get("errors", []))`。

### 3.4 操作类工具 `kicad_mcp_server/tools/operations.py`
- `tool_fill_zones`（`tools/operations.py:26-68`）：需 `HAS_PCBNEW`；`pcbnew.LoadBoard` → `board.Zones()` → `pcbnew.ZONE_FILLER(board).Fill(board.Zones())` → `pcbnew.SaveBoard(pcb_file, board)`。
- `tool_auto_route`（`tools/operations.py:71-209`）：需 pcbnew + `freerouting.jar`；先 `shutil.copy` 备份到 `output/backup/before_autoroute_<ts>.kicad_pcb`；`pcbnew.ExportSpecctraDSN(board, output/temp_route.dsn)`；`async_mode` 时 `TaskManager().save_task(task_id=f"route_{project}_{ts}", {id,type,project,status,started_at,backup,pcb})` → `create_autoroute_script` → `start_background_task` → 返回 `task_id`；同步模式 `xvfb-run -a java -jar jar -de dsn -do ses -mp passes`，`subprocess.run(timeout=autoroute_sync_timeout)`，再 `ImportSpecctraSES` + `SaveBoard`，删临时文件。

### 3.5 导出类工具 `kicad_mcp_server/tools/exports.py`（580 行）
- `tool_export_gerber`（`tools/exports.py:25-68`）：`kicad-cli pcb export gerbers` + `drill` 到 `output/gerber`。
- `tool_export_bom`（`:71-111`）：`kicad-cli sch export bom --output output/bom/bom.csv`，回传前 5 行 preview。
- `tool_export_netlist`（`:114-152`）：`ext_map = kicadxml→xml, cadstar→cir, orcadpcb2→net, spice→cir`。
- `tool_export_3d`（`:155-236`）：视角表 `top/bottom/front/back/iso(rotate "30,0,-45")/iso_back(rotate "30,0,135")`，`kicad-cli pcb render --output --width --height --side --quality high --background opaque --perspective [--rotate]`，`run_cmd(use_xvfb=True)`。
- `tool_export_svg`（`:239-299`）：顶层图层 `F.Cu,F.SilkS,F.Mask,Edge.Cuts`，B 面加 `--mirror`。
- `tool_export_pdf`（`:302-345`）：`layer_sets top/bottom/all`；`tool_export_sch_pdf`（`:348-381`）；`tool_export_sch_svg`（`:384-418`）。
- `tool_export_step`（`:421-460`）：`kicad-cli pcb export step --subst-models` → `output/3d/pcb.step`。
- `tool_export_jlcpcb`（`:463-540`）：生成 `output/jlcpcb/` 下 gerbers + drill + `bom.csv` + `position.csv`（`kicad-cli pcb export pos --format csv --units mm --side both --smd-only`），返回 `results` 字典各步骤布尔值。
- `tool_export_all`（`:543-580`）：串行跑 drc/erc/gerber/bom/3d/svg/sch_pdf，并统计 `output` 下总文件数。

### 3.6 信息与文件工具
- `tools/info.py`：`tool_list_projects`（`:23-46`）扫 `projects_base` 子目录；`tool_get_board_info`（`:49-126`）用 pcbnew 取 `GetBoardEdgesBoundingBox` 宽高 `/1e6` 得 mm、`GetCopperLayerCount`、`GetFootprints` 按 `FP_SMD`/`FP_THROUGH_HOLE` 计数、`GetNetInfo().GetNetCount()`、Zones 数、`GetTracks` 中 `GetClass()=="PCB_VIA"` 计过孔；`tool_get_files`（`:129-161`）`os.walk(output)`；`tool_version`（`:164-188`）`kicad-cli --version` + `HAS_PCBNEW` + freerouting 是否存在 + features 列表。
- `tools/files.py:19-63` `tool_read_file`：`validate_file_path(must_exist=True)` → 大小上限 → 按扩展名判定 binary 则 base64，否则 utf-8 `errors=replace`。
- `tools/tasks.py:12-64`：`get_task_info` / `list_tasks` / `cleanup_old_tasks` 三个薄封装。

### 3.7 安全与基础设施
- `utils/paths.py`：`is_safe_path`（`:24-50`）`realpath+abspath` 后加尾部分隔符做前缀比较；`validate_project_name`（`:53-74`）正则 `^[a-zA-Z0-9][a-zA-Z0-9_\-\.]*$` 且禁前导点/分隔符/`..`；`get_project_dir`（`:77-101`）；`validate_project_path`（`:104-122`）；`validate_file_path`（`:125-164`）仅允许 `projects_base` 与 `tasks_dir`；`find_pcb_file`（`:167-178`）glob `*.kicad_pcb`；`find_schematic_file`（`:181-192`）glob `*.kicad_sch`；`ensure_output_dirs`（`:195-206`）。
- `utils/subprocess.py`：`CommandResult(success, stdout, stderr, error, return_code)`（`:17-38`）；`run_cmd`（`:41-111`）list 形式传参（无 shell），`use_xvfb` 时前置 `["xvfb-run","-a"]`，`subprocess.run(capture_output, text, cwd, timeout)`，捕获 `TimeoutExpired/FileNotFoundError/PermissionError`。
- `utils/tasks.py`（388 行）：`TaskStatus` 枚举 pending/started/running/completed/failed/unknown；`TaskInfo`（`:34-68`）；`TaskManager`（`:71-388`）以**文件系统为任务存储**：`<tasks_dir>/<task_id>.json/.status/.log/.sh`；`save_task`（`:109`）、`load_task`（`:121`）、`get_status`（`:141`）、`get_log_tail`（`:170`，末 10 行）、`get_task_info`（`:192`）、`list_tasks`（`:229`）、`create_autoroute_script`（`:249-317`，生成 bash 脚本：`shlex.quote` 各路径，`xvfb-run -a java -jar ... > log 2>&1 || true`，若 `.ses` 存在则内嵌 python3 heredoc 调 pcbnew `LoadBoard/ImportSpecctraSES/SaveBoard` 并删临时文件后写 `completed`，否则写 `failed`）、`start_background_task`（`:319-331`，`subprocess.Popen(["nohup","bash",script], DEVNULL, start_new_session=True)`）、`cleanup_old_tasks`（`:333-388`，按 json mtime 超 `max_age_days` 且状态为 completed/failed 才删 4 个文件）。
- `pcbnew_api.py:11-42`：`try import pcbnew` 设 `HAS_PCBNEW`，`get_pcbnew()` 不可用时抛 `RuntimeError`。

## 4. 关键算法 / 数据流

1. 客户端 stdio 发 `tools/call` JSON 行 → `main` 读行 → `protocol.handle_request` 查 `TOOLS` 对应 handler → handler 执行 → 结果序列化进 `content[0].text`。
2. 短任务（检查/导出）：`validate_project_path` 保证项目在 `projects_base` 内 → 定位 `.kicad_pcb/.kicad_sch` → `run_cmd` 调 `kicad-cli` 子命令（可选 xvfb 包装）→ 读输出文件（如 DRC 的 JSON）→ 组装 dict 返回。
3. 长任务（自动布线）：pcbnew 导出 DSN → 备份原板 → 生成独立 bash 脚本（内含 FreeRouting 与 SES 回灌的 python3 片段）→ `nohup` 后台启动并把 pid/状态落盘 → 客户端轮询 `get_task_status`（读 `.status` 文本）与 `get_log_tail`。
4. 交付包：`export_jlcpcb` 把 gerber/drill/bom/position 四类产物集中到 `output/jlcpcb/`，`export_all` 串行汇总。

## 5. 对工作台的可吸收点

- **适配器层**：`tools/exports.py` 是一张现成的 `kicad-cli` 参数表（gerbers/drill/bom/netlist/pos/render/svg/pdf/step 的子命令与标志），可直接映射为工作台 easyeda CLI 适配器/KiCad 适配器的命令模板；`utils/subprocess.py` 的 `run_cmd`（list 参数、超时、统一 `CommandResult`、xvfb 可选）是标准的子进程封装范式；`config.py` 的"全部通过环境变量配置、frozen dataclass 单例"适合工作台的适配器配置层。
- **工具层**：`protocol.py` + `tools/registry.py` 的"Schema 表 + handler 表 + 统一分发"是极简 MCP/工具注册范式（纯标准库实现 JSON-RPC over stdio，可直接照此结构重写）；`tool_version` 的"探测外部工具是否存在并返回 features 列表"适合工作台启动自检；`tool_read_file` 的文本/base64 分流与大小限制、`tool_get_board_info` 的 pcbnew 统计指标可作为工作台工具层参考。
- **技能层**：`utils/tasks.py` 的"文件系统任务存储 + 日志尾部 + 状态轮询"模型可作为工作台长任务（布线/导出）技能说明的蓝本；`CHANGELOG.md` 记录的 v3.5.0 重构（987 行单文件 → 18 模块 + 55 测试 + 路径校验 + shlex.quote 防注入）本身就是"技能化工程规范"的案例。
- **方案契约与审批**：该仓库**未发现**方案契约、审批流或权限门禁；唯一的约束是路径安全（`utils/paths.py` 白名单）与 `export` 系列只写 `output/` 子目录。可吸收的是"所有写操作必须落在受控目录（projects_base/tasks_dir/output 子目录）"这一契约，工作台可在此之上加审批环节（例如自动布线前备份、导出前确认覆盖）。
- **制板交付包**：`export_jlcpcb`（`tools/exports.py:463-540`）给出 Gerber + drill + BOM + 坐标文件（pos）四件套的最小交付包骨架，`export_all` 汇总流程可直接参考；`output_subdirs` 约定（gerber/bom/3d/reports/jlcpcb/docs/images/netlist/backup）是清晰的交付包目录结构；`examples/usb_nvme_adapter/` 展示了含 3D 渲染图、PDF、SVG、BOM 的完整示例交付物。

## 6. 可直接复用的代码或思路（许可证兼容性）

- **许可证：`LICENSE` 文件为 MIT**（若按 `pyproject.toml`/`CHANGELOG` 的 GPL-3.0-or-later 声明，则复制源码会使工作台受 GPL 约束）。鉴于声明冲突，**稳妥做法是只借鉴架构与思路、不整段拷贝**；若确认作者意图为 MIT，则可保留版权与许可声明后复用 `utils/subprocess.py`、`utils/paths.py`、`protocol.py` 等模块。
- 思路级可复用：JSON-RPC stdio 主循环 + 工具注册表；`kicad-cli` 子命令参数表；`TaskManager` 的文件落盘任务模型；JLC 交付包四件套；环境变量驱动的 `Config`；日志前缀格式化。
- 代码级（仅在 MIT 确认后）：`run_cmd` 的错误分类、`is_safe_path` 的 `realpath` 前缀校验、`validate_project_name` 正则、`MCPFormatter`。

## 7. 风险与局限

- 平台绑定：`utils/tasks.py` 与 `operations.py` 硬编码 `xvfb-run`、`nohup`、bash 脚本和 `/root/pcb/*` 默认路径，**Windows 桌面 exe 上不可直接运行**，需替换为 `subprocess`/`QProcess` 与 Windows 路径；`scripts/install.sh` 仅支持 Ubuntu/Debian。
- 外部依赖版本敏感：依赖 KiCad 9 的 `kicad-cli` 子命令与 `pcbnew` Python API，升级 KiCad 可能导致参数或 API 变化；FreeRouting 通过 `java -jar` 调用并依赖 Xvfb。
- DRC/ERC 结果被裁剪：只保留 `type`/`desc` 前 10 条，丢 severity、坐标、规则名，不足以做自动修复或审批判定；**未发现**结构化错误定位或重跑修复逻辑。
- 安全：路径校验覆盖项目名与文件读取，但 `auto_route` 的备份/临时文件与 FreeRouting 脚本的路径转义依赖 `shlex.quote`；`read_file` 无内容敏感度分级。
- 工程卫生：`README.md` 实际是 MCP Registry 模板内容（0 处 KiCad 提及），真正文档在 `README_CN.md`；仓库内含 `mcp-publisher` 二进制与 `.mcpregistry_*token` 文件（未见内容）；`LICENSE` 与 `pyproject.toml`/`CHANGELOG` 许可证声明矛盾；`run.sh` 是作者发布脚本而非运行脚本。
- 未验证项：本次按要求未安装依赖、未运行测试，`tests/` 55 个用例未执行；`README_CN.md` 未逐行通读（仅据其结构了解）。

## 8. 实际读过的文件清单

- `README.md`（实际为 MCP Registry 内容）、`README_CN.md`（结构与要点）、`LICENSE`、`CHANGELOG.md`、`pyproject.toml`、`requirements.txt`、`server.json`、`run.sh`
- `kicad_mcp_server/__main__.py`、`config.py`、`protocol.py`、`pcbnew_api.py`
- `kicad_mcp_server/tools/registry.py`、`checks.py`、`operations.py`、`exports.py`、`info.py`、`files.py`、`tasks.py`
- `kicad_mcp_server/utils/paths.py`、`subprocess.py`、`tasks.py`、`logging.py`
- `scripts/install.sh`（Linux 部署）、`scripts/pcb-sync.sh`（ssh+rsync 在本地与 VPS 间 push/pull 项目，默认远端 `/root/pcb/projects`）、`scripts/update.sh`（同样仍拷贝旧单文件）
- `examples/README.md`、`examples/usb_nvme_adapter/` 文件清单（bom.csv、3d/、docs/、images/）
- `tests/` 目录清单（test_config.py、test_files.py、test_paths.py、test_protocol.py、test_tasks.py）
