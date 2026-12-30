# KiCAD-MCP-Server 学习笔记

> 基于仓库 `eda-refs/KiCAD-MCP-Server` 实际源码通读整理，未运行、未安装依赖。行号以当前检出为准。

## 1. 一句话定位与许可证

- **定位**：TypeScript MCP 服务器 + Python/KiCAD 执行引擎，把 260+ 个 PCB/原理图/DRC/导出/Freerouting 操作暴露为 MCP 工具。
- **许可证**：**MIT License**，Copyright (c) 2024 mixelpixx（见 `LICENSE`）。

## 2. 技术栈、目录结构、运行方式、依赖

- **TS 层**：Node/TypeScript（`"type": "module"`），依赖 `@modelcontextprotocol/sdk ^1.32.1`、`zod ^3.25`、`dotenv ^17`、`express ^5.1.0`；dev 依赖 `typescript ^5.9.3`、`vitest`、`eslint`、`prettier`。`package.json` 版本 2.10.0（`pyproject.toml` 仍写 2.4.0，未同步）。
- **Python 层**：依赖 `kicad-python>=0.5.0`（kipy）、`sexpdata`、`kicad-skip`、`Pillow`、`pymupdf`、`cairosvg`、`colorlog`、`pydantic`、`requests`、`python-dotenv`。需要 KiCad 9/10 的 `pcbnew` Python 模块。
- **目录**：
  - `src/index.ts`（入口）、`src/config.ts`、`src/server.ts`、`src/kicad-server.ts`、`src/command-timeout.ts`、`src/python-env.ts`、`src/logger.ts`
  - `src/tools/`（`registry.ts`、`router.ts`、`toolboxes.ts`、`operating-mode.ts`、`export.ts`、`design-rules.ts`、`freerouting.ts`、`schematic.ts`、`board.ts`、`component.ts` 等 30+ 文件）
  - `src/prompts/`、`src/resources/`、`src/utils/`
  - `python/kicad_interface.py`（约 9227 行）、`python/commands/`（`export.py`、`design_rules.py`、`freerouting.py`、`routing.py`、`schematic_handlers.py`、`jlcpcb*.py` 等约 70 个模块）
  - `python/kicad_api/`（`base.py`、`factory.py`、`ipc_backend.py`、`swig_backend.py`）、`python/utils/`（`drc.py`、`kicad_cli.py`、`kicad_roots.py`、`ipc_snapshot.py` 等）
  - `python/schemas/tool_schemas.py`、`python/annotations/`、`python/templates/`、`gui_driver_plugin/`、`docs/`、`tests/`、`tests-ts/`
- **运行**：客户端以 stdio 启动 `node dist/index.js`；TS 侧再以常驻子进程方式启动 `python/kicad_interface.py`，按行 JSON 通信（`src/server.ts:916 callKicadScript`）。

## 3. 核心模块与关键函数/类

### 3.1 MCP 协议与进程管理（TS）
- `src/server.ts`：
  - `findPythonExecutable(scriptPath)`：依次尝试 venv/.venv → `KICAD_PYTHON` 环境变量 → Windows KiCad 内置 Python（`getWindowsKiCadPythonCandidates` 扫 `%LOCALAPPDATA%\Programs\KiCad`、`C:\Program Files\KiCad` 等，按版本自然排序降序）→ macOS `KiCad.app` → Homebrew → Linux → `python3` → 系统 python。
  - `callKicadScript(command, params)`（`:916`）：请求入队，带 `requestId` 与 `timeout`，串行写 JSON 到 Python stdin，默认超时 30000ms。
  - `handlePythonResponse`/`tryParseResponse`（`:954-1030`）：按换行切帧、跳过非 JSON 前导行、校验 `_requestId` 匹配否则丢弃（避免超时后响应错位）。
  - `restartPythonProcess`（`:766`）、`waitForReady`（`:825`）、`runWarmup`（`:848`）；`MAX_RESTARTS_PER_WINDOW = 3`、`RESTART_WINDOW_MS = 5*60_000` 崩溃重启预算。
  - `registerAll()`（`:347`）注册全部工具、resources、prompts，并调用 `flagBackendFailuresAsErrors`、`parseToolboxSetting`、`parseOperatingMode`。
- `src/index.ts`：解析 `--config` → `loadConfig` → `new KiCADMcpServer(kicadScriptPath, logLevel).start()`；处理 SIGINT/SIGTERM 优雅关闭。
- `src/config.ts`：zod 配置（pythonPath/kicadPath/logLevel/logDir），`KICAD_MCP_LOG_LEVEL` 覆盖。

### 3.2 工具注册与发现
- `src/tools/registry.ts`：`toolCategories` 按 board/component/export 等 21 类分组，`ToolDefinition` 含 zod `inputSchema`；仅作搜索目录，不做调用门禁。
- `src/tools/router.ts`：`registerRouterTools` 提供 `list_tool_categories`、`get_category_tools`、`search_tools`；注释明确早期 `execute_tool` 门控方案因模型幻觉 schema 已回滚（`router.ts:1-15`）。
- `src/tools/toolboxes.ts`：`KICAD_MCP_TOOLBOXES` 控制 `all` / `core` / 逗号列表；`ToolboxManager` 通过 SDK `RegisteredTool.enabled` 开关工具并发送 `notifications/tools/list_changed`；`parseToolboxSetting`、`resolveToolbox`。
- `src/tools/operating-mode.ts`：`KICAD_MCP_OPERATING_MODE` = `write`（默认）/`readonly`/`manufacturing`；`parseOperatingMode` 不识别值 fail-closed 到 `readonly`；`READ_ONLY_TOOLS` 为显式白名单（默认拒绝），不允许的工具被隐藏而非调用时报错。
- `src/tools/failure-as-error.ts`：`flagBackendFailuresAsErrors` 把 `success:false` 的回复标为 MCP `isError`，但 `reportsAppliedWork` 判定已有部分写入（`added/connected/updated/...` 计数>0）时不算错误，保证“isError 仅表示什么都没发生、可安全重试”。

### 3.3 Python 引擎 `python/kicad_interface.py`
- `class KiCADInterface(SchematicHandlersMixin)`（`:474`），`handle_command(command, params)`（`:1459`）：IPC_ONLY 检查、`_refuse_if_schematic_open`、`_live_board_access`、IPC_CAPABLE_COMMANDS 走 `_try_enable_ipc_backend()`，按 `session_backend` 选 IPC 或 SWIG。
- 状态管理：`_auto_save_board`（`:2430`）、`_dirty_state`（`:2359`）、`_is_board_healthy`（`:2584`）、`_safe_load_board`（`:2721`）、`_update_command_handlers`（`:2552`）。
- 导出处理器：`_handle_export_gerbers`（`:4145`）、`_handle_export_drill`（`:4253`）、`_handle_export_ipc2581`（`:4342`）、`_handle_export_odb`（`:4426`）、`_handle_export_pos`（`:4640`）、`_handle_export_3d_cli`（`:5257`）、`_handle_export_sch_bom`（`:5390`）、`_handle_export_sch_python_bom`（`:5898`）等。
- `main()`（`:8997`）：`_response_fd = os.dup(1)` 后 `os.dup2(2,1)`、`sys.stdout = sys.stderr`，把 pcbnew C++ 噪声挡在 JSON 通道之外；启动先发 `{"type":"ready"}`；逐行读 stdin，兼容 JSON-RPC 2.0（initialize 返回协议 2025-06-18、tools/list、tools/call、resources/list、resources/read）与旧格式 `{command,params,requestId}`；`_attach_internal_request_id` 回带 `_requestId`；单请求异常不杀进程（`:9185` 注释 #405）。
- `_write_response(response_fd, response)`（`:8986`）：`os.write` 写原 stdout fd。

### 3.4 后端抽象 `python/kicad_api/`
- `factory.py:create_backend`：读 `KICAD_BACKEND`（ipc/swig/auto）；`_auto_detect_backend` 先 IPC（`kipy` 连接成功）再 SWIG（`pcbnew`）；`get_available_backends`；失败抛 `APINotAvailableError`。SWIG 已标注 deprecated，计划 KiCad 10.0 移除。
- `ipc_backend.py`（约 2415 行级）与 `swig_backend.py` 实现同一 `KiCADBackend` 接口。

### 3.5 导出命令 `python/commands/export.py`
- `ExportCommands.export_gerber`（`:42`）：用 `pcbnew.PLOT_CONTROLLER` 设 `PLOT_FORMAT_GERBER`、`SetUseGerberProtelExtensions`、`SetUseAuxOrigin`、`SetCreateGerberJobFile`、`SetSubtractMaskFromSilk(True)`；逐层 `OpenPlotfile` + `PlotLayer`；钻孔在 KiCad 9 改为调用 `kicad-cli pcb export drill`（`:113-130` 起），因为 `EXCELLON_WRITER.SetOptions` 签名变化。
- 其他：`export_pdf`（`:187`）、`export_svg`（`:316`）、`export_3d`（`:415`，含 IPC 路径）、`export_bom`（`:603`，支持 CSV/XML/HTML/JSON，`:719-789`）。
- `_find_kicad_cli`（`:790`）委托 `utils/kicad_cli.py`。

### 3.6 DRC 与设计规则
- `python/utils/drc.py`：`DrcRunner.run_file`（`:43`）：
  - 报告路径默认 `<board>_drc_violations.json`，`_report_destination` 拒绝符号链接、硬链接、`.kicad_*` 与 `fp-lib-table/sym-lib-table` 目标；
  - 超时 `timeoutSec` 夹在 [10,1800]，默认 600；
  - 调用 `kicad-cli pcb drc --format json --output ... --units mm`，`refillZones` 仅当 `_cli_supports_refill` 支持（KiCad 10+ 的 `--refill-zones`）才加，并明确提示“填充不落盘，导出前需先保存”；
  - `schematicParity` 检查 `.kicad_sch` 存在与输出中的失败提示；
  - 子进程使用 `windows_no_console_flags()` 避免弹窗。
- `python/commands/design_rules.py`：`DesignRuleCommands(DrcRunner)`（`:31`）；`set_design_rules`（`:38`）、`get_design_rules`（`:179`）、`set_layer_constraints`（`:228`）、`set_voltage_clearance_rules`（`:333`）、`assign_net_to_class`（`:460`）、`audit_via_nets`（`:571`）、`check_clearance`（`:609`，`_bbox_gap_nm` 用包围盒间隙）、`run_drc`（`:742`，校验 `drc_target_matches` 后才跑）、`get_drc_violations`（`:757`，读 JSON 报告并按 severity 过滤，注释说明 KiCad 9 已移除 `BOARD.GetDRCMarkers`）。
- `python/utils/kicad_cli.py:resolve_kicad_cli`（`:91`）：`KICAD_CLI`/`KICAD_CLI_PATH` 覆盖优先（覆盖无效时返回 None，不回退）→ 与解释器同目录 → PATH → 各 OS 已知安装位置（`kicad_roots.windows_kicad_roots` 等）；结果缓存，`force=True` 绕过。

### 3.7 自动布线 `python/commands/freerouting.py`
- `FreeroutingCommands.autoroute`（`:1512`）：单次流程 = 导出 Specctra DSN → 调 Freerouting CLI 得 SES → 导入 SES → 保存板；`attempts>1` 时为 best-of-N：同一 DSN 用 `passSchedule` 中不同 `--max-passes` 多次运行，按 `(nets_routed*1000)+segments` 加“目标网络全部布通 +50000”打分，取最高分 SES 导入（注释说明移植自 morningfire-pcb-automation）。
- `_autoroute_staged`（`:1670`）：先 `_apply_project_net_classes` 把网络类规则带进 DSN（#302）；`pcbnew.ExportSpecctraDSN` 后 `_append_missing_keepouts` 补回 DSN 丢失的 keepout 轮廓；`_apply_edge_clearance` 加板边间距；支持 `routeNets/excludeNets`（`filter_dsn_nets`）与 `signalLayers/layerTraceCosts`（`_signal_layer_rules`）。
- 运行方式：Java 21+ 直接跑 JAR，或 Docker/Podman 回退（`_resolve_execution_mode`、`_find_java`、`_docker_image`）；`check_freerouting`（`:2314`）探测可用性；`export_dsn`（`:2100`）/`import_ses`（`:2189`）提供手动工作流。

## 4. 关键算法/数据流（据代码）

1. **调用链**：MCP client → TS `server.tool()` 处理器 → `callKicadScript(command, params)` → 队列串行 → Python stdin 一行 JSON → `handle_command` → 具体 `_handle_*` → 写回一行 JSON（`_requestId` 校验）→ TS 解析 → MCP 文本结果（`isError` 由失败包装器决定）。
2. **工具可见性**：注册时全部存在；`operating-mode` 先按白名单过滤，`toolboxes` 再按开启类别过滤，可见集合 = `visible_names()`；`tools/list` 只返回可见项。
3. **DRC 数据流**：`run_drc` → `DrcRunner.run_file` → 临时目录跑 `kicad-cli` → 解析 JSON → 写 `<board>_drc_violations.json` → `get_drc_violations` 读取并过滤。
4. **导出流**：Gerber 用 `pcbnew.PLOT_CONTROLLER` 逐层绘图，钻孔委托 `kicad-cli`；BOM 支持多格式序列化；3D 通过 `kicad-cli export` 或 IPC。
5. **自动布线**：DSN（含网络类、keepout、板边间距）→ 外部 Freerouting → SES → 解析评分 → 导入并保存；IPC 与 SWIG 的板状态由 `session_backend` 钉住，避免 GUI 陈旧副本互相覆盖。

## 5. 对工作台的可吸收点

- **适配器层**：
  - `utils/kicad_cli.py:resolve_kicad_cli` 的“覆盖优先且覆盖无效不回退 + 缓存 + 多 OS 候选路径”探测链，是工作台 easyeda CLI 适配器可直接照搬的模式；
  - `kicad_api/factory.py` 的 `auto` 探测 + 后端抽象（IPC/SWIG 统一接口），对应工作台“easyeda CLI / 离线导出 / 模拟后端”的可插拔适配器；
  - `drc.py` 对报告路径的安全校验（拒绝符号链接、硬链接、工程文件覆盖）值得在交付包写出时复用。
- **工具层**：
  - `operating-mode.ts` 的显式只读白名单 + fail-closed，以及 `toolboxes.ts` 的按类别开关 + `list_changed` 通知，可直接用于工作台工具注册表（三代理流水线中按代理角色限制可见工具）；
  - `failure-as-error.ts` 的“部分成功不算错误、isError 仅表示无副作用”语义，适合工作台工具返回值规范；
  - 工具响应统一 `{success, message, errorDetails}` 与结构化错误。
- **技能层**：
  - DRC 封装参数（`--severity-all --exit-code-violations --schematic-parity --refill-zones`）与 `refillZones` 不落盘的提示文本，可作为工作台技能文档中的“DRC 检查前后须知”；
  - Freerouting 最佳 N 次打分思路（`nets_routed*1000 + segments` + 全布通加分）可作为“布线尝试策略”技能。
- **方案契约与审批**：
  - `KICAD_MCP_OPERATING_MODE=manufacturing` 的“只读 + 导出”模式，正好对应工作台“审批通过后才进入制板交付”的阶段门禁；
  - `schematicParity` 的检查结果与 `drc_target_matches` 的“只能对当前板做 DRC”约束，可写入方案契约的验证前置条件。
- **制板交付包**：`export_gerber`（Protel 扩展名、AuxOrigin、`.gbrjob`、钻孔）、`export_bom`（CSV/XML/HTML/JSON）、`export_pos`、`export_ipc2581/odb/ipcd356/gencad` 等工具名与参数，可直接映射为工作台交付包导出清单；`generateDrillFiles/includeDrillFiles` 的别名兼容处理提示了参数命名需兼容多套 schema。

## 6. 可直接复用的代码或思路（许可证兼容性）

- **MIT 许可**，与宽松许可的工作台兼容，可复用代码但须保留版权声明。
- 适合直接参考/移植（需去 TS 化或保留 Node 侧）：
  - `operating-mode.ts` 的只读白名单与 fail-closed 解析（纯逻辑，易用 Python 重写）；
  - `toolboxes.ts` 的类别开关模型与 `parseToolboxSetting`；
  - `failure-as-error.ts` 的 `APPLIED_WORK_FIELDS` 判定；
  - `python/utils/kicad_cli.py` 的 `resolve_kicad_cli`、`python/utils/drc.py` 的 `DrcRunner` 与 `_report_destination`；
  - `python/commands/export.py:export_gerber` 的 PlotOptions 设置顺序；
  - `python/kicad_interface.py:main` 的 fd 重定向 + 行协议 + `_requestId` 匹配（TS 与 Python 两侧配合逻辑）。
- 注意：部分思路（如 best-of-N 布线）注释说明源自第三方仓库 `morningfire-pcb-automation`，若直接移植该算法需另行核对其许可证（本次未核验）。

## 7. 风险与局限

- **环境重**：同时要求 Node 18+/TS 构建链与 KiCad 自带 Python + `pcbnew`/`kipy`，Windows 下依赖 KiCad 安装路径探测；工作台若坚持 Python 标准库，只能借其协议与规则，不能直接复用引擎。
- **SWIG 后端已标记弃用**，计划 KiCad 10 移除；IPC 后端仍为实验性，代码中大量 `_session_allows_ipc`/降级逻辑说明存在 IPC 与文件状态不一致的坑。
- **超时处理**：`callKicadScript` 超时后直接 `restartPythonProcess`，注释承认“超时命令可能卡在原生代码里”，长时间 DRC/布线任务需按 `timeoutSec`/命令超时表单独设置。
- **版本漂移**：`pyproject.toml` 版本（2.4.0）与 `package.json`（2.10.0）不一致；`kicad-cli` 参数（如 `--refill-zones`）随版本变化，代码只能探测降级。
- **未发现**：未发现自动放置（placement）之外的完整布局算法；未发现对 EasyEDA 的支持；`docs/` 中提到的一些状态文档本次未逐篇读取。
- **单进程串行**：所有命令在 Python 侧串行执行，长任务会阻塞后续工具调用。

## 8. 对工作台的整体结论

该仓库最值得吸收的是“**MCP 工具层治理**”：显式只读白名单与 fail-closed、按类别 toolbox、部分成功不算错误的语义、结构化错误与请求 ID 校验；其次是 DRC/Gerber 的 CLI 封装与安全校验。其 TS+Python 双进程架构与工作台“标准库 + PySide6 + 三代理”路线不同，建议借鉴协议与规则，而非整体移植。

## 9. 实际读过的文件清单

- `LICENSE`、`package.json`、`requirements.txt`、`docs/ARCHITECTURE.md`（要点）
- `src/index.ts`、`src/config.ts`、`src/server.ts`、`src/tools/registry.ts`、`src/tools/router.ts`、`src/tools/toolboxes.ts`、`src/tools/operating-mode.ts`、`src/tools/export.ts`（头部与注册段）、`src/tools/failure-as-error.ts`
- `python/kicad_interface.py`（`handle_command`、`_write_response`、`main` 等关键段）、`python/kicad_api/factory.py`
- `python/commands/export.py`（`export_gerber` 等）、`python/commands/design_rules.py`（函数索引与 `run_drc/get_drc_violations`）、`python/commands/freerouting.py`（`autoroute`、`_autoroute_staged` 及函数索引）
- `python/utils/drc.py`、`python/utils/kicad_cli.py`
- 目录清单：`src/tools/`、`python/`、`python/commands/`、`docs/`
