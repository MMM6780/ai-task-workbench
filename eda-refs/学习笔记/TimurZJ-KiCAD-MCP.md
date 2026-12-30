# TimurZJ-KiCAD-MCP 学习笔记

> 基于仓库 `eda-refs/TimurZJ-KiCAD-MCP` 实际源码通读整理，未运行、未安装依赖。行号以当前检出为准。

## 1. 一句话定位与许可证

- **定位**：`mixelpixx/KiCAD-MCP-Server` 的 Python 化 fork——把 TS 前端整体翻译为纯 Python MCP 服务器（`python/mcp_server.py`），并在此基础上大幅扩充原理图/布线/变体/校验类工具（README 宣称 278 个工具、21 个分类）。
- **许可证**：**MIT License**（`LICENSE` 同时保留原版权 `Copyright (c) 2024 mixelpixx` 与 fork 版权 `Copyright (c) 2026 Zhoraev Timur Y`）。

## 2. 技术栈、目录结构、运行方式、依赖

- **语言**：Python 3.9+（`pyproject.toml: requires-python=">=3.9"`），前端用 `mcp>=2.0` 的低层 `mcp.server.lowlevel.Server` + `stdio_server`；`package.json` 仍保留 TS 构建脚本（v2.10.0），但 `src/` 下只剩 `component.txt`，TS 前端已归档到 `TsArchive/`。
- **依赖**（`requirements.txt`）：`mcp>=2.0`、`kicad-python>=0.5.0`、`sexpdata>=1.0.2`、`kipart>=2.0`（`create_symbol_from_csv` 按需导入）、`kicad-skip>=0.1.0`、`Pillow`、`pymupdf>=1.24`、`cairosvg>=2.7.0`、`colorlog`、`pydantic`、`requests`、`python-dotenv`。运行需 KiCad 9.0+ 的 `pcbnew`。
- **运行**：`python python/mcp_server.py`（stdio）；`python/kicad_interface.py` 仍保留旧的 JSON-RPC 行协议 `main()`（`kicad_interface.py:8574`），注释仍写 “TypeScript host”，与现行 Python 前端并存。
- **目录**：
  - `python/mcp_server.py`（784 行，MCP 前端）、`python/kicad_interface.py`（8803 行，命令引擎）、`python/operating_mode.py`、`python/parts_registry.py`、`python/mcp_resources.py`、`python/mcp_prompts.py`、`python/kicad_collision_mcp.py`（碰撞检测原型）
  - `python/commands/`：约 70 个模块，最大者 `schematic_handlers.py` 4981 行、`component.py` 3183、`routing.py` 3039、`freerouting.py` 2256、`schematic_batch.py` 2051、`wire_manager.py` 1579、`wire_connectivity.py` 1123、`design_rules.py` 1078、`export.py` 746、`collision_detect.py` 494、`variant_bom.py` 73 等
  - `python/kicad_api/`：`base.py`、`factory.py`、`ipc_backend.py`（2415 行）、`swig_backend.py`、`session_state.py`（272 行）、`process_probe.py`（258 行）
  - `python/utils/`：`feedback.py`（176 行，结构化错误）、`kicad_cli.py`、`kicad_roots.py`、`kicad_process.py`、`project_settings_guard.py`、`voltage_rules.py`、`sexpr_format.py`、`sheet_tree.py`、`subprocess_flags.py` 等 27 个模块
  - `python/schemas/`（`tool_schemas_mcp.json`、`tool_categories.json`）、`python/resources/`、`python/annotations/`、`python/templates/`
  - `gui_driver_plugin/`（`plugins/driver.py` 401 行、`plugins/listener.py` 471 行）、`scripts/`、`tests/`（260 个 `test_*.py`）、`TsArchive/`、`Utils/`
  - 注意：README 多处链接 `docs/*.md`，但仓库**没有 `docs/` 目录**。

## 3. 核心模块与关键函数/类

### 3.1 MCP 前端 `python/mcp_server.py`
- 模块 docstring（`:2-33`）：工具定义来自 `python/schemas/tool_schemas_mcp.json`，分类来自 `python/schemas/tool_categories.json`；自己实现四个参数别名、discovery/toolbox 工具、parts_registry 三个工具，其余全部转给 `KiCADInterface.handle_command`。
- `_load_tool_definitions()`（`:94`）：读 JSON 成 `name -> def`；`_server_version()`（`:83`）读 `package.json` 的 version，可用 `KICAD_MCP_SERVER_VERSION` 覆盖。
- `_open_free_form_maps(schema)`（`:99`）：递归把 schema 值的 `additionalProperties` 改写为布尔 `true`。注释解释：部分 MCP 客户端会把自由 map 参数（如 `batch_connect` 的 `connections`）重写成闭合对象，导致参数到达时为空、报 `"connections must be a dict"`；布尔 `true` 会被原样保留。
- `class ToolboxManager`（`:139`）：`_parse`（`:154`）读 `KICAD_MCP_TOOLBOXES`（空/`all` → all 模式；`core` 及逗号列表 → toolboxes 模式）；`visible_names()`（`:180`）all 模式排除 `TOOLBOX_CONTROLS`，toolbox 模式 = `core ∪ {search_tools} ∪ TOOLBOX_CONTROLS ∪ 已开类别`，再经 `allowed()`（`:195`）按 operating mode 过滤；`change(names, opening)`（`:199`）返回 `changed/unchanged/unknown`。
- 参数翻译：`_MM_PER_UNIT`（`:238`）；`_add_zone_to_copper_pour`（`:245`，clearance/minWidth 按 unit 换算 mm）、`_position_file_to_export_pos`（`:266`，mil 不支持报错，side 映射 top/bottom/both → front/back/both，units inch→`in`）、`_vrml_to_export_3d_cli`（`:280`）、`_replace_component_to_edit_component`（`:299`，`newComponentId` 必须为 `Library:Footprint`）、`_add_schematic_component_params`（`:325`，把嵌套 `position` 拍平成引擎读取的 `params["component"]` 中的 `x/y`）；注册表 `ALIASES`（`:358`）、`PARAM_TRANSFORMS`（`:366`）。
- `class Engine`（`:376`）：持有单个 `KiCADInterface` + `threading.Lock`，`call(command, params)`（`:388`）加锁串行调用 `handle_command`。
- discovery：`_search_tools`（`:406`，query 子串匹配 name+description，评分 `name==query` 4 / `query in name` 3 / 词匹配 2 / 否则 1，默认 limit 25）、`_list_tool_categories`（`:453`）、`_get_category_tools`（`:467`）。
- `class KiCadMcpServer`（`:489`）：`__init__` 用 `server.add_request_handler(...)` 注册 `tools/list`、`tools/call`、`resources/list`、`resources/templates/list`、`resources/read`、`prompts/list`、`prompts/get`（`:504-520`）；`_list_tools`（`:524`）只返回 `visible_names()` 并做 free-form schema 改写；`_read_resource`（`:560`）用 `anyio.to_thread.run_sync` 调 `resources_module.read_resource`。
- `_call_tool`（`:626`）：先查 `toolboxes.allowed(name)`，不允许则返回 `"Tool {name} is not allowed in KICAD_MCP_OPERATING_MODE={mode}."`；可见或 toolbox 控制工具才 `_dispatch`；`failed = isinstance(result, dict) and result.get("success") is False` → `_result(result, failed)` 设置 `is_error`。
- `_dispatch`（`:664`）：本地处理 discovery/toolbox 工具与 `parts_registry.TOOL_NAMES`，其余经 `ALIASES`/`PARAM_TRANSFORMS` 后 `await anyio.to_thread.run_sync(self.engine.call, command, engine_params)`（`:687`）。
- `_change_toolboxes`（`:699`）：有变化时 `await session.send_tool_list_changed()`，异常仅 warning（best-effort）。
- `_result`（`:722`）：`json.dumps(result, indent=2, ensure_ascii=False, default=str)`；`run()`（`:738`）用 `stdio_server()` 并以 `NotificationOptions(prompts_changed=True, resources_changed=True, tools_changed=True)` 初始化；`main()`（`:755`）日志到 stderr，`KICAD_MCP_LOG_LEVEL` 默认 INFO。

### 3.2 运行模式 `python/operating_mode.py`（193 行）
- docstring 标注为 “Python port of the retired operating-mode.ts”。
- `parse_operating_mode(raw)`（`:31`）：`write`/`readonly`/`manufacturing`，忽略 `-`/`_`/空格/大小写，不识别值 fail-closed 到 `readonly`；`mode_from_env()`（`:43`）。
- `READ_ONLY_TOOLS` 显式白名单（含 `load_schematic`、`open_board`、`run_drc` 等）；`allowed_in_mode(name, mode)` 供前端 `ToolboxManager.allowed` 调用。

### 3.3 命令引擎 `python/kicad_interface.py`
- `class KiCADInterface(SchematicHandlersMixin)`（`:529`）；`handle_command`（`:1343`）：docstring 说明先经 `_clean_null_sentinels`（`:100`）把字符串化的 JSON null 哨兵归一化并记录，再调 `_handle_command_inner`，失败时 `enrich_failure`（`utils/feedback.py`）补结构化 `error` 块与 `hint`。
- `_handle_command_inner`（`:1361`）：`_refuse_if_schematic_open` → `_kicad_session(force=command in self._BOARD_MUTATING_COMMANDS)`（`:1151`）探测运行中的 KiCad 进程与打开的板 → `_live_board_access=="edit"` 则 `_live_board_refusal` → IPC 命令且会话允许时 `_try_enable_ipc_backend`，若钉在 IPC 的会话已死则 `_downgrade_session_to_swig`（`:1220`）→ 计算 `ipc_can_serve` → 调 IPC handler；若结果 `_no_open_document` 且命令在 `FILE_ANSWERABLE_READS` 则回退 SWIG；结果 `_backend=="swig"` 时 `_realtime=False`（`:1438-1440`，注释 #553）。
- `add_copper_keepout` 无 IPC 时直接失败：`"A live KiCad PCB editor with IPC is required for copper keepouts; no file fallback was attempted"`（`:1405-1409`）。
- 会话/状态：`_pin_session_backend`（`:1096`）、`_session_allows_ipc`（`:1123`）、`_ipc_owns_live_board`（`:1127`）、`_ipc_session_alive`（`:1145`）、`_backend_status`（`:1299`）、`_dirty_state`（`:2314`）、`_auto_save_board`（`:2385`）、`_prune_auto_save_backups`（`:2372`）、`_safe_load_board`（`:2678`）。
- 导出处理器：`_handle_export_netlist`（`:4167`）、`_handle_export_gerbers`（`:4235`）、`_handle_export_drill`（`:4343`）、`_handle_export_ipc2581`（`:4432`）、`_handle_export_odb`（`:4516`）、`_handle_export_ipcd356`（`:4591`）、`_handle_export_gencad`（`:4653`）、`_handle_export_pos`（`:4730`）、`_handle_export_pcb_pdf/svg/dxf`（`:4816/:4928/:5039`）、`_handle_export_3d_cli`（`:5257`）、`_handle_export_sch_bom`（`:5390`）、`_handle_export_sch_python_bom`（`:5915`）、`_handle_generate_netlist`（`:5975`）。
- 校验类：`_handle_check_schematic_legibility`（`:6072`）、`_handle_find_overlapping_elements`（`:6094`）、`_handle_sch_detect_collisions`（`:6120`）、`_handle_sch_run_erc`（`:6134`）、`_handle_sch_audit_schematic`（`:6148`）。
- 项目/快照：`_handle_snapshot_project`（`:6251`）、`_handle_open_board`（`:2800`）、`_handle_save_board`（`:2843`）、`_handle_close_project`（`:3229`）、`_handle_autoplace_from_schematic`（`:2996`）、`_handle_create_board_from_schematic`（`:3100`）。
- `_handle_export_gerbers`（`:4235-4341`）源码要点：注释写明“Reads the board from disk, so it reflects the last *saved* state of the .kicad_pcb”；`board_path = params.get("boardPath") or self._current_board_path()`；命令 `[kicad_cli, "pcb", "export", "gerbers", "--output", output_dir]`，支持 `--layers`、`--common-layers`（list 或逗号串）、`--drawing-sheet`、`--define-var`、`--precision`；`flag_map` 把 `excludeRefdes→--exclude-refdes`、`excludeValue→--exclude-value`、`includeBorderTitle`、`sketchPadsOnFabLayers`、`hideDnpFootprintsOnFabLayers→--hide-DNP-footprints-on-fab-layers`、`sketchDnpFootprintsOnFabLayers`、`crossoutDnpFootprintsOnFabLayers`、`noX2→--no-x2`、`noNetlist→--no-netlist`、`subtractSoldermask→--subtract-soldermask`、`disableApertureMacros`、`useDrillFileOrigin→--use-drill-file-origin`、`noProtelExt→--no-protel-ext`、`boardPlotParams→--board-plot-params`；`subprocess.run(..., timeout=180, stdin=DEVNULL, creationflags=windows_no_console_flags())`；失败返回 `"kicad-cli failed (exit N): {stderr}"`，超时返回 `"kicad-cli timed out after 180 seconds"`；成功返回 `{"success":True,"outputDir":...,"files":[...]}`。
- `_write_response`（`:8563`）与 `main`（`:8574`）：沿用 fd 重定向（`os.dup(1)` → `os.dup2(2,1)` → `sys.stdout=sys.stderr`）与行协议，保留旧 JSON-RPC worker 兼容。

### 3.4 后端与会话探测 `python/kicad_api/`
- `session_state.py`：`class KiCadSessionTracker`（`:147`）`observe`（`:199`）/`read`/`write`/`summary`，`list_kicad_pids`（`:98`），记录进程启动时间戳以识别重启。
- `process_probe.py`：`class KiCadProcess`（`:46`）、`list_kicad_processes`（`:97`）、`resolve_active_project_dir`（`:149`）、`_locks_are_live`（`:166`）、`scan_project_dir`（`:171`）、`detect_open_documents`（`:219`）——判断运行中 KiCad 打开的是哪个工程/板，避免与 GUI 状态冲突。
- `ipc_backend.py`（2415 行）与 `swig_backend.py` 实现统一后端接口；README 称 IPC 支持 21 个命令并自动 SWIG 回退。

### 3.5 结构化错误 `python/utils/feedback.py`（176 行）
- 失败回复在 `success:false/message/errorDetails` 之外追加机器可读 `"error": {code, command, summary, detail, fix, received}` 与顶层 `hint = error.fix`。
- `_KNOWN` 注册表按文本匹配分类：`missing_moves`、`null_sentinel`、`board_not_open`、`board_open_in_kicad`、`component_not_found`、`bad_extension`、`schematic_open`、`unknown_command`、`symbol_not_found`、`library_not_found`；未命中则退化为原 `message`。
- `classify(command, message, detail="")` 返回稳定错误码；`sentinel_warnings(notes)` 报告被重解释的哨兵参数。

### 3.6 自动布线 `python/commands/freerouting.py`（2256 行）
- 与上游同构：`class FreeroutingCommands`（`:1271`）、`autoroute`（`:1397`）、`_autoroute_staged`（`:1555`）、`export_dsn`（`:1985`）、`import_ses`（`:2069`）、`check_freerouting`（`:2194`）。
- 辅助：`_score_ses`（`:1127`）、`_reconcile_ses_net_names`（`:1170`）、`_missing_keepout_lines`（`:1199`）、`_append_missing_keepouts`（`:1255`）、`_apply_project_net_classes`（`:1303`）、`_apply_edge_clearance`（`:1349`）、`_resolve_execution_mode`（`:1367`）、`_router_time_budget`（`:841`）、`_router_setting_args`（`:898`）、`_build_freerouting_cmd`（`:970`）、`_describe_exit`（`:1076`）、`_trim_shared_freerouting_log`（`:1110`，5MB 上限）。
- 语义同上游：DSN → Freerouting → SES 导入；`attempts>1` 为 best-of-N（评分 `nets_routed*1000 + segments`，`targetNets` 全布通 +50000）；Java 21+ 或 Docker/Podman。
- `tests/` 有 10 余个 `test_autoroute_*.py`（best_of_n、score、net_selection、signal_layers、keepout_outlines、router_settings、kicad_rules、job_timeout 等），是上游没有的测试覆盖。

### 3.7 其他 fork 新增模块
- `python/commands/collision_detect.py`（494 行）：docstring 说明只报电气/机械上有意义的重叠——symbol body vs body、body vs net label（吸附在自身引脚上的 label 不算）、net label vs net label（含同点两个 global label）、pin vs pin 同坐标短路、wire/bus 穿过无关 symbol body；忽略 Reference/Value/Footprint 与自由文本；注明 “Adapted from the standalone kicad_collision_mcp.py prototype”。
- `python/commands/variant_bom.py`（73 行）：用 KiCad 原生 BOM 引擎导出已注册装配变体；校验 variant 非空且在 `registered_names(projectPath)` 中、拒绝以 `-` 开头的变体名（防 kicad-cli 选项注入）、`excludeDnp` 必须 bool。配套 `variant_components.py`、`variant_registry.py`。
- 原理图类：`schematic_lint.py`、`schematic_legibility.py`、`schematic_declutter.py`、`schematic_field_layout.py`、`wire_manager.py`、`wire_connectivity.py`、`pin_locator.py`、`dynamic_symbol_loader.py`、`schematic_analysis.py`、`schematic_audit.py`、`validate_kicad_files.py`。
- 布局类：`placement_optimizer.py`（837 行）、`hierarchical_place.py`、`_hierplace.py`、`analysis_geom.py`。
- `gui_driver_plugin/`：KiCad 侧 GUI 驱动插件（`driver.py` 401 行、`listener.py` 471 行），README 称需 `install_gui_driver` 且 `KICAD_GUI_DRIVER_ENABLE=1`，走 token 保护的 localhost helper。
- `.env.example`：`JLCPCB_APP_ID/JLCPCB_API_KEY/JLCPCB_API_SECRET`、`DIGIKEY_CLIENT_ID/DIGIKEY_CLIENT_SECRET`，注释明确凭证只读环境变量、不接受工具参数（避免进聊天记录/日志）。

## 4. 关键算法/数据流（据代码）

1. **调用链**：MCP client → `stdio_server` → `KiCadMcpServer._call_tool` → operating mode 检查 → 可见性/toolbox 检查 → `_dispatch` → 别名/参数转换 → `Engine.call`（加锁）→ `KiCADInterface.handle_command` → `_handle_command_inner`（会话探测 → IPC/SWIG 选择）→ 处理器 → 失败时 `enrich_failure` 补 `error/hint` → `_result` 设 `is_error`。
2. **工具可见性**：`visible_names()` 先按 toolbox 模式求集合，再按 `READ_ONLY_TOOLS` 白名单过滤；`tools/list` 与 `tools/call` 使用同一判断，保证“看不到即调不到”。
3. **板状态一致性**：每命令前 `_kicad_session(force=...)` 重新观测运行中 KiCad；钉在 SWIG 的会话不走 IPC（注释 #223：GUI 可能持有陈旧副本覆盖编辑）；IPC 会话死亡时降级到 SWIG 的磁盘状态。
4. **导出流**：`export_gerbers` 直接调 `kicad-cli pcb export gerbers` 并暴露完整 Plot 对话框选项；从磁盘读取板文件，因此只反映已保存状态。
5. **错误语义**：`success:false` 映射为 MCP `is_error`；结构化 `error.code/fix` 让调用方可直接自我修正（如 `missing_moves` 提示改传 `moves` 或 `placements`）。

## 5. 对工作台的可吸收点

- **适配器层**：`kicad_api/process_probe.py` + `session_state.py` 的“探测运行中 GUI 进程、记录 PID/启动时间戳、判断当前打开的工程”模式，可直接迁移为工作台 easyeda CLI 适配器的“守护进程/已开工程探测”，避免与用户在 GUI 中的未保存修改互相覆盖；`Engine.call` 的单锁串行化适合作为 CLI 适配器的互斥调用模型。
- **工具层**：
  - 纯 Python 实现的 `ToolboxManager` + `operating_mode` + `_call_tool` 可见性校验，比 TS 版更贴近工作台 Python 技术栈，可整体作为工具注册表/权限层蓝本；
  - `_open_free_form_maps` 对自由 map 参数的 schema 兼容处理，是对接不同 LLM 客户端时的实战经验；
  - `feedback.py` 的 `error{code,summary,detail,fix,received}+hint` 结构化失败协议，适合三代理流水线里让下游代理自我纠错；
  - `_handle_export_gerbers` 的 `flag_map`（参数名 ↔ kicad-cli 标志）可作为 easyeda CLI 参数映射表的写法参考。
- **技能层**：`collision_detect.py` 的“只报电气/机械有意义重叠、忽略文本”判据，以及 `variant_bom.py` 的变体/DNP 规则，可直接写成工作台的原理图审查与装配变体技能；README 的 autoplacement、batch、create_symbol_from_csv 流程可作为技能步骤模板。
- **方案契约与审批**：`KICAD_MCP_OPERATING_MODE=manufacturing`（只读 + 导出）与 `allowed_in_mode` 默认拒绝，正好对应工作台“审批通过后才允许制板导出”的阶段门禁；`variant_bom.py` 拒绝 `-` 开头变体名（防选项注入）体现的“外部命令参数白名单”应写入契约。
- **制板交付包**：`export_gerbers`/`export_drill`/`export_ipc2581`/`export_odb`/`export_ipcd356`/`export_gencad`/`export_pos`/`export_sch_bom` 的工具清单与选项，可直接映射为交付包导出项；导出前“必须已保存到磁盘”的约束应写入交付契约（先 `save_board` 再导出）。

## 6. 可直接复用的代码或思路（许可证兼容性）

- **MIT**，与宽松许可工作台兼容；但 fork 保留上游版权，再分发须同时保留 `mixelpixx` 与 `Zhoraev Timur Y` 两段版权声明。
- 纯 Python 且适合直接参考/移植：
  - `python/mcp_server.py` 的 `ToolboxManager`、`_search_tools`、`_open_free_form_maps`、`_result`（仅依赖 `mcp` 包，若工作台不用 MCP SDK，可只取逻辑）；
  - `python/operating_mode.py` 的 `parse_operating_mode`/`READ_ONLY_TOOLS`（纯逻辑，无第三方依赖）；
  - `python/utils/feedback.py` 的 `_KNOWN` 注册表与 `classify`（纯 Python）；
  - `python/kicad_api/process_probe.py` 的进程探测思路（依赖 `psutil` 或平台 API 的部分需改写）。
- 需注意：`freerouting.py` 的 best-of-N 评分同样源自上游移植（morningfire-pcb-automation），复用前需核对其许可证（本次未核验）；`kicad-python`/`kicad-skip` 为第三方依赖，各自许可证未在本仓库中核验。

## 7. 风险与局限

- **文档缺失**：README 链接的 `docs/*.md`（DESIGN_VARIANTS、FREEROUTING_GUIDE、WINDOWS_TROUBLESHOOTING、ROADMAP 等）在仓库中不存在；架构章节仍描述已退役的 TS `src/`，与实际（纯 Python 前端）不一致。
- **规模与维护**：单个 `kicad_interface.py` 8803 行、`commands/` 约 70 个模块且多为数千行，理解与升级成本高；`python/` 与 `TsArchive/` 并存，入口有两条（`mcp_server.py` 与旧 `kicad_interface.py main()`），易混淆。
- **环境依赖重**：需 KiCad 9+ 的 `pcbnew`、`kicad-python`、`kicad-skip`、`mupdf/cairosvg` 等；Windows 虽有支持但 README 标注 Linux 为全测主平台、macOS 实验性。
- **工具数不一致**：README 不同段落写 278 / 276 / 263 / 244（索引数），版本段落写 “Current Version: 0.1”，实际 `package.json` 为 2.10.0。
- **IPC 实验性**：依赖运行中的 KiCad GUI，代码中大量降级/拒绝逻辑说明 IPC 与文件状态一致性仍是难点；`add_copper_keepout` 无 IPC 直接失败。
- **性能**：`Engine` 单锁串行，长任务（Freerouting、DRC、原理图批处理）会阻塞后续工具调用；`export_gerbers` 固定 180 秒超时。
- **未发现**：未发现自动布线之外的布局自动优化求解器；未发现 EasyEDA 相关支持；未发现 `docs/` 目录内容。

## 8. 对工作台的整体结论

该 fork 的最大价值是把 MCP 工具层与 KiCad 引擎全部变成 **Python**，与工作台技术栈一致：`operating_mode` 白名单、`ToolboxManager` 可见性、`feedback.py` 结构化错误、`process_probe/session_state` 的 GUI 进程探测，以及 `kicad-cli` 导出参数映射，都是可低成本吸收的设计；原理图碰撞/可读性/变体 BOM 工具则提供了现成的“技能规则”素材。代价是代码量大、文档缺失、依赖 KiCad 原生模块，不适合整体移植。

## 9. 实际读过的文件清单

- `LICENSE`、`pyproject.toml`、`package.json`、`requirements.txt`、`.env.example`、`README.md`（头部、工具清单、架构、Freerouting、Project Status、License 段）
- `python/mcp_server.py`（全文）、`python/operating_mode.py`（前 80 行与函数索引）
- `python/kicad_interface.py`（`handle_command`/`_handle_command_inner`、`_handle_export_gerbers`、`_write_response`/`main` 及全文件函数索引）
- `python/utils/feedback.py`（前 90 行与 `_KNOWN` 表）
- `python/kicad_api/session_state.py`、`python/kicad_api/process_probe.py`（函数索引）
- `python/commands/collision_detect.py`（头部 docstring）、`python/commands/variant_bom.py`（头部）、`python/commands/freerouting.py`（函数索引）
- 目录清单：`python/`、`python/commands/`、`python/kicad_api/`、`python/utils/`、`src/`、`scripts/`、`tests/`、`TsArchive/`、`Utils/`、`gui_driver_plugin/`
