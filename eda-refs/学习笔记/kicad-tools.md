# kicad-tools 学习笔记

> 源码版本：0.39.0（PyPI sdist `kicad_tools-0.39.0.tar.gz`，合并进 `eda-refs/kicad-tools`）；GitHub main 可能更新。引用路径均相对 `src/kicad_tools/`，行号以该 sdist 为准。

## 1. 一句话定位 + 许可证

- 一句话：面向 KiCad 的“Python 工具链 + 自动布线器 + 制造就绪检查”库和 `kct` CLI，把原理图/PCB 解析、纯 Python DRC、A* 自动布线、LVS、导出、JLCPCB 下单、LLM 布局推理封装成可脚本化的流水线，并附带一套给 AI 代理用的 `kct` 技能。
- 许可证：**MIT**（LICENSE 原文 “MIT License / Copyright (c) 2024 RJ Walters”），可集成/改写，需保留版权与许可声明。
- 第三方：`THIRD_PARTY_NOTICES.md` 记录 `dubins.hpp` 移植自 KiCadRoutingTools（MIT, © 2026 drandyhaas）与 `poly2tri`（BSD-3，位于 `router/cpp/third_party/poly2tri/`）；coupled pathfinder 声明为按 KRT 设计重写、未拷贝代码。
- KiCad 本体是 GPL：项目自身明确不移植 KiCad 代码（AGENTS.md 净室协议）；EasyEDA/LCSC 3D 模型从不打包。

## 2. 技术栈、目录结构、运行方式、依赖

- 构建：hatchling，`requires-python >= 3.10`，`pyproject.toml` name `kicad-tools`，version `0.39.0`。
- 核心依赖：`rich`、`pyyaml`、`numpy>=1.24`、`pydantic>=2.0`、`shapely>=2.0`（注释称是 zone-fill 清铜与 zone-vs-copper 间距 DRC 的“load-bearing”依赖，issue #3824）、`rtree>=1.0`（布线碰撞网格与增量 DRC 的核心依赖，issue #6198）；`tomli` 仅 py<3.11。
- 可选 extra：`parts`（requests）、`datasheet`（markitdown）等；缺依赖时有专门报错提示（`parts/lcsc.py:57-65`）。
- 原生扩展：C++ 路由器（`router/cpp_backend.py` 与 `router/cpp/`），`kct build-native` 构建，A* 循环快 10–100 倍，纯 Python 为回退。
- 入口脚本：`kct` / `kicad-tools` → `kicad_tools.cli:main`，另有 `kicad-symbols/nets/erc/drc/bom/pcb-query/...` 等兼容入口。
- 子包（约 50 个，按行数粗排）：`cli`(160k)、`validate`(58k)、`export`(36k)、`router`(220k)、`drc`(25k)、`schematic`(20k)、`pcb`(15k)、`optim`(15.5k)、`schema`(14k)、`manufacturers`(11.5k)、`placement`(11.5k)、`creepage`(11.7k)、`analysis`(17k)、`agent_skills`、`recipes`、`reasoning`、`lvs`、`parts`、`spec`、`manufacturers`、`core`、`sexp`、`intent`、`explain`、`recovery`、`transaction.py`、`pcb_prune.py` 等。
- 运行方式：`kct check <pcb>`（纯 Python DRC，无 kicad-cli）、`kct route`、`kct reason`、`kct validate --sync`、`kct export`、`kct readiness`、`kct submit-jlcpcb`、`kct tapeout-sign-off`、`kct skills install`（`cli/__init__.py:1-46` 列出约 40 个子命令）。
- **未发现 MCP 服务器**：0.39.0 源码中无 mcp 相关模块（仅有 `patterns/data/MCP1700-3302E.yaml` 器件数据）。

## 3. 核心模块与关键函数/类

### 3.1 S-expression 解析与文件 I/O（自研，无 KiCad 依赖）
- `sexp/parser.py`：`class SExp`（:67，`__slots__` 记录源码位置、原始引号形态）；`Parser.parse()`（:1287，解析期间关 gc，issue #5617）；`_parse_fast`（:1325）用正则单遍 + 显式栈，遇转义/不平衡括号回退到递归 `_parse_expr`（:1393）。保留 originally-quoted/bare 形态保证 round-trip 稳定。
- `core/sexp_file.py`：`load_schematic/save_schematic/load_pcb/save_pcb`（:15-169），`save_pcb(sexp, path, *, expected_sha256=None)` 带写后校验与 `WriteVerificationError`（:200-206）。
- `core/atomic_write.py`：写临时文件 → fsync → `os.replace`（:1-23 注释，明确非 AGPL 移植）；`SourceChangedError`（:41，“板子已不再包含被验证导出的字节”）；保留恢复副本的 `retained_copy_board`（:65）。
- `core/canonical_uuids.py`：`canonicalize_pcb_file_uuids`（:489）确定性 UUID 重映射，使输出字节可复现。

### 3.2 数据模型
- `schema/pcb.py`（10845 行）：`class PCB`（:3627），`PCB.load`（:3718）、`PCB.create`（:3732，含 Edge.Cuts 外框）、`add_footprint`（:7934）、`add_trace`（:8187）、`add_via`（:8351）、`save`（:9773，先 `_check_no_unpersisted_edits` 防直接改字段未同步到 SExp）、`export_gerbers`（:9807，走 kicad-cli，按厂商预设 jlcpcb/pcbway/oshpark）。
- `schema/schematic.py`（859 行）：`class Schematic`（:114），`add_symbol`（:378）、`add_wire`（:594）、`add_label`（:620）、`run_erc`（:944）。
- `schema/bom.py`（555 行）：`extract_bom`（:450）、`extract_bom_hierarchical`（:393）、`BOMItem`/`BOMGroup`。
- `core/project_file.py`：`.kicad_pro` 读写与 `apply_manufacturer_rules`（:88）、netclass 管理（:255-553）。
- `core/version.py`：KiCad 文件格式版本常量（board 20241229 等），并说明为何取保守下限。

### 3.3 DRC / 校验
- `validate/checker.py`（3026 行）：纯 Python `class DRCChecker`（:125），`check_all`（:1009），单项 `check_clearances`（:1181）、`check_connectivity`（:1308）、`check_dangling_copper`（:1330）、`check_diffpair_length_skew`（:1523）、`check_ampacity`（:1710）等；`is_advisory_rule`（:632）、`category_for_rule`（:923）。规则拆在 `validate/rules/` 约 60 个模块（clearance、courtyard、copper_sliver、impedance、thermal_asymmetry、via_in_pad、zone_fill、waivers…）。
- `drc/checker.py`（484 行）：把 DRC 违规对照厂商能力表判定；`check_manufacturer_rules`（:85）为每条违规给出 PASS/FAIL/WARNING/UNKNOWN 之一，UNKNOWN 不丢弃（issue #7170）。
- `drc/geometric.py`（592 行）：以 `kicad-cli pcb drc --refill-zones` 为权威引擎，与内部判定对账（issue #3803）；`KICAD_CLI_DRC_OK_EXIT_CODES={0,5}`（:53 附近），`FAILED_REASONS` 把“没跑出报告”当失败而非软跳过；`check_saved_fill` 对比已保存铺铜与重灌结果（issue #6078）。
- `cli/check_cmd.py`：`MetaCheckResult`（:294）、`run_meta_checks`（:1152，DRC+ERC+LVS+Manifest 四项元检查，issue #3750）；退出码 0/1/2，2 = 任一子检查 FAIL 或存在 NOT RUN（除非 `--allow-incomplete`）；缺原理图时显式 stderr 警告 ERC/LVS 被跳过（issue #4350）。

### 3.4 布线
- `router/core.py`（29079 行）：`class Autorouter`（:1797），构造参数含 `rules`、`net_class_map`、`layer_stack`、`force_python`、`strategy="grid"|"mesh"|"lattice"`、`adaptive_grid`、`per_net_iterations`、`max_search_iterations`（:1810-1827 附近）；`RoutingFailure`（:369）、`IterationMetrics`（:481）。同文件导入 `algorithms` 下的 `NegotiatedRouter`、`MSTRouter`、`TwoPhaseRouter`、`MonteCarloRouter`、拥塞调参/历史增量函数。
- `router/pathfinder.py`：纯 Python 回退 A*，`AStarNode`、`Router`（多层、拥塞感知、可插拔 `Heuristic`）。
- `router/cpp_backend.py`：C++ 后端与 Python 回退的切换，含 `REPEAT_FALLBACK_BUDGET_FRACTION=0.10` 等回退预算常量；goal-side 反向探测证明 `no_path`。

### 3.5 导出与预检
- `export/manufacturing.py`（5816 行）：`ManufacturingConfig(AssemblyConfig)`（:80，含 `include_manifest`、`strict_preflight`、`manifest_name="manifest.json"`）；`ManufacturingResult`（:228）；`verify_manifest`（:668，逐文件 SHA256 校验）；`_create_project_zip`（:1014）；`_build_manifest`（:1223）；`_purchasing_document`（:1337）与 `purchasing.json`（:67）。
- `export/preflight.py`（7659 行）：`PreflightChecker(pcb_path, schematic_path, manufacturer).run_all()`，每条结果 OK/WARN/FAIL，**任一 FAIL 阻断导出**；`PreflightResult`（:75）带 `data` 机器可读字段供 `--verify` 重算。

### 3.6 布局推理 / LLM 模块
- `reasoning/agent.py`（556 行）：`class PCBReasoningAgent`（:94），`from_pcb("board.kicad_pcb")`；循环 `prompt = agent.get_prompt()` → `llm_generate_command(prompt)` → `result, diagnosis = agent.execute(command)` → `agent.save(...)`。`__init__`（:118）接收 `pcb_path, state, drc_report, config: InterpreterConfig, regions`。依赖 `CommandInterpreter`、`DiagnosisEngine`、`PCBState`、`vocabulary`（`NetType`/`SpatialRegion`/`create_hat_regions`）。**LLM 调用本身在外部**，本文件不含 API 客户端；`PCBReasoningAgent` 在包 `__init__.py:167-177` 惰性导入（导入耗时约 4.5s）。

### 3.7 制造就绪闸门 / 规格 / LVS / 器件
- `recipes/gate.py`（418 行）：`evaluate_pipeline_gate`（:208）与 `PipelineGateResult`（:82）；注释（:1-30 附近）记录动机：board-06 曾丢 DRC 腿、board-05 曾 81% 布线仍 exit 0。`DEFAULT_ADVISORY_DRC_TYPES={"unconnected_items"}`（:78），`shorting_items` 永远阻断；`require_drc=False` 只用于无 KiCad 环境。函数体（:208-337）：`shortfall = nets_total - nets_routed; route_ok_final = shortfall <= route_allowance`；kicad-cli 未完成即 `geometric_ok=False`（“kicad-cli did not complete, so the board was not checked”）。
- `spec/parser.py`（920 行）：`.kct` 项目规格 YAML → `ProjectSpec`（pydantic，`spec/schema.py` 3030 行）；`load_spec`（:53）、`validate_spec`、`append_decision`。
- `lvs/board_lvs.py`（925 行）：`(ref,pad) → net` 两侧字典求差；占位网名（`Net-(...)`）改用“感应焊盘分区”比较（issue #4615）；`NETLIST_VACUOUS_NET` 防 PCB 侧零网络绑定的假通过（issue #4681）；`_MAX_SHEET_VISITS=10_000`。
- `parts/lcsc.py`（1236 行）：LCSC/JLCPCB 器件客户端，带限流与退避；`LCSCUnavailableError`（:76，“没有权威答案，不等于目录里没有”）；`parts/jlcparts_catalog.py` 离线目录，`parts/jlcpcb_api.py`（551 行）。
- `manufacturers/jlcpcb.py`：设计规则/DFM 阈值/贴片旋转修正从 YAML 加载，注释区分 Economic 与 Standard PCBA 能力表。

### 3.8 代理技能
- `agent_skills/__init__.py`：`kct` 技能以包数据 `kct/*.md` 为单一真相；仓库 `.claude/commands/kct/` 是安装产物，`kct skills install --harness claude-code --prune` 再生成；`tests/test_agent_skills_package.py` 检查漂移；支持 claude-code / codex / opencode 三种布局；`locate_skills`（issue #11790）。

## 4. 关键算法 / 数据流（如实描述）

- **解析**：`load_pcb` → `Parser.parse`（快路径正则+栈，失败回退递归）→ `SExp` 树保留源码位置与引号形态 → `PCB.load` 建对象模型；保存时 `save_pcb` 序列化并做写后校验/哈希比对，失败抛 `WriteVerificationError`。
- **布线**：`Autorouter` 默认 NumPy 网格；有 C++ 扩展时走 `cpp_backend`，否则纯 Python A*（`pathfinder.py`）。多策略：grid/mesh/lattice；`NegotiatedRouter` 为协商式（拆线重布）路由，`MST`/`TwoPhase`/`MonteCarlo` 为候选算法；`per_net_iterations` 给单网确定性上限。
- **DRC 双层**：`kct check` 纯 Python `DRCChecker` 规则族（可用于无 KiCad 环境）+ `kct drc` 用 kicad-cli；`recipes/gate.py` 要求 kicad-cli 几何 DRC 必须真正跑完才算干净，再叠加内部规则族（差分对/等长 skew 等 kicad-cli 表达不了的）；`saved_fill_ok` 额外核对已保存铺铜连接性。
- **制造包**：`PreflightChecker.run_all()` → 有 FAIL 则阻断 → 生成 Gerber/BOM/CPL/工程 ZIP/manifest → `verify_manifest` 按 SHA256 复核；`purchasing.json` 与 `harness.json` 记录采购与审查状态，支持跨次导出比对摘要。
- **LVS**：原理图整层级展开得每脚网络，PCB 解析焊盘网络，逐 `(ref,pad)` 比对；不匹配由配方脚本决定是否失败（`BoardNetlistMismatch`）。
- **推理循环**：状态提取 → 生成 prompt → 外部 LLM 给命令 → `CommandInterpreter` 执行 → `DiagnosisEngine` 诊断反馈 → 保存；与 `state.py`、`interpreter.py`、`commands.py`、`diagnosis.py`、`strategy.py`、`vocabulary.py`、`suggestion_engine.py` 配合。
- **分析**：`analysis/` 29 个模块（拥塞、串扰/信号完整性、热、走线长度、回路电感、驱动/电阻/保险丝额定、复杂度、布局质量等），`optim/` 31 个模块提供优化建议（`optim/suggestions.py:523` 的 `explain_placement`）。

## 5. 对工作台的可吸收点

| 工作台层 | 可吸收点 | 依据 |
|---|---|---|
| 适配器层 | 把 EDA 文件读写做成“解析成树 + 保留源码位置/原始引号形态 + 写后校验”的适配器；写文件一律临时文件→fsync→replace，并检测“源文件已被改” | `sexp/parser.py:67`、`core/atomic_write.py:1-23,41`、`core/sexp_file.py:169-206` |
| 适配器层 | 厂商能力表用 YAML 数据驱动（规则/DFM 阈值/旋转修正），适配器只做加载与映射；C++ 扩展缺失时自动回退纯 Python | `manufacturers/jlcpcb.py`、`router/cpp_backend.py`、`router/pathfinder.py` |
| 工具层 | `kct check` 的元检查模式：DRC/ERC/LVS/Manifest 四项分别给 PASS/FAIL/NOT RUN，整体有 `--allow-incomplete`、`--strict`；缺原理图必须显式警告而不是静默跳过 | `cli/check_cmd.py:1152`、`:294`、`cli/__init__.py:5-46` |
| 工具层 | 规则族插件化：每条规则一个模块 + `is_advisory_rule`/`category_for_rule` 元数据，便于三代理流水线按类别归属到不同代理 | `validate/checker.py:632,923`、`validate/rules/` |
| 工具层 | 用外部权威引擎（kicad-cli）与内部规则对账，并把“引擎没跑完”判为失败而非通过；对已保存铺铜做额外连接性检查 | `drc/geometric.py`、`recipes/gate.py:208-337` |
| 技能层 | 技能文档作为包数据单一真相，`install --harness` 渲染到不同代理目录并做漂移测试；技能里写清 Scope/只读/输出模板/依据等级 | `agent_skills/__init__.py` |
| 技能层 | LLM 只给命令、程序负责解释执行与诊断闭环（`get_prompt → llm_generate_command → execute → diagnosis → save`），可迁移为三代理里的“布局/推理代理”接口 | `reasoning/agent.py:94-125` |
| 方案契约与审批 | `.kct` 规格 + 决策记录（`ProjectSpec`、`Decision`、`append_decision`），决策未定则闸门不放行；配 `purchasing.json`/`harness.json` 承载审批与采购状态 | `spec/parser.py:53`、`spec/schema.py`、`export/manufacturing.py:1337,1427` |
| 方案契约与审批 | 交付闸门以“路由完成率差额 ≤ 允许值、DRC 必须实跑、LVS 可显式豁免但需理由”的形式写死退出码，供流水线裁决 | `recipes/gate.py:82-226` |
| 制板交付包 | 导出前预检（FAIL 阻断）+ manifest SHA256 + `verify_manifest` 复核 + 跨次导出摘要比对；LVS 的占位网名与空网表防假通过 | `export/preflight.py:75`、`export/manufacturing.py:668,1223`、`lvs/board_lvs.py:65-86` |

## 6. 可直接复用的代码或思路（许可证兼容性）

- MIT 可集成：`sexp/parser.py`、`core/atomic_write.py`、`core/canonical_uuids.py`、`recipes/gate.py`、`drc/geometric.py` 的思路（注意其调用 kicad-cli，工作台无 KiCad 时只能借结构）、`validate/rules/` 的规则划分方式、`agent_skills` 的包数据渲染方式、`export/manufacturing.py` 的 manifest 校验逻辑。
- 可复用思路而非直接拷贝：`lvs/board_lvs.py` 的占位网名与空网表守卫、`recipes/gate.py` 的退出码语义、`parts/lcsc.py` 的“不可用 ≠ 不存在”错误语义。
- 需保留声明：`dubins.hpp`（MIT，© 2026 drandyhaas）、`poly2tri`（BSD-3）；若工作台复用路由器 C++ 代码须同时保留这两份声明。
- KiCad 本体 GPL：不移植其代码；本项目净室协议可作为工作台自研 EDA 算法时的参考做法。

## 7. 风险与局限

- 依赖重：核心 `numpy`、`shapely`、`rtree`、`pydantic`、`pyyaml`；与工作台“Python 3 标准库 + PySide6 + Windows exe”约束差距大，`sexp` 与部分规则可独立摘用，其余需重写。
- 布线性能依赖 C++ 扩展（`kct build-native`），未构建时纯 Python 多分钟级；测试套件 0.39.0 要求该后端。`shapely`/`rtree` 缺一不可（zone-fill 与碰撞网格）。
- 版本差异：本笔记基于 PyPI 0.39.0；GitHub main 可能已更新，行号会漂移。
- 依赖外部工具：`kct drc`、`export_gerbers`、`drc/geometric.py` 需 kicad-cli；`kct reason` 需外部 LLM；`parts` 需 `requests` 与网络；离线目录需预先同步。
- 未发现：0.39.0 无 MCP 服务器；`reasoning/agent.py` 无内置 LLM 客户端；`kct submit-jlcpcb` 的真实结账路径与站点兼容性未在本次静态阅读中验证；EasyEDA 适配器（未发现任何 EasyEDA 集成代码）。
- `schema/pcb.py`、`router/core.py` 等单文件上万行，维护复杂，学习成本高。

## 8. 实际读过的文件清单

- 顶层：`LICENSE`、`README.md`、`ROADMAP.md`、`AGENTS.md`、`CLAUDE.md`、`THIRD_PARTY_NOTICES.md`、`pyproject.toml`（前 120 行）、`.claude/commands/kct/*.md`（9 个技能文档）。
- 源码：`src/kicad_tools/__init__.py`、`core/version.py`、`sexp/parser.py`、`core/sexp_file.py`、`core/atomic_write.py`、`core/canonical_uuids.py`、`core/project_file.py`、`schema/pcb.py`（头部与签名）、`schema/schematic.py`（头部与签名）、`schema/bom.py`（头部与签名）、`validate/checker.py`（类与方法签名）、`validate/rules/` 目录清单、`drc/checker.py`（类/常量/函数签名）、`drc/geometric.py`（模块注释与常量）、`router/core.py`（导入与类/方法签名）、`router/pathfinder.py`（头部）、`router/cpp_backend.py`（头部与常量）、`export/manufacturing.py`（类/常量/函数签名）、`export/preflight.py`（头部与 `PreflightResult`）、`spec/parser.py`（头部与导出）、`lvs/board_lvs.py`（头部注释与常量）、`parts/lcsc.py`（头部与异常类）、`parts/` 目录清单、`manufacturers/jlcpcb.py`（头部）、`reasoning/agent.py`（头部、类与 `__init__`）、`recipes/gate.py`（头部、`PipelineGateResult`、`evaluate_pipeline_gate` 函数体 :208-337）、`cli/__init__.py`（命令表）、`cli/check_cmd.py`（头部、`MetaCheckResult`、`run_meta_checks` 函数体）、`agent_skills/__init__.py`（头部说明）、`analysis/` 目录清单、`router/` 目录清单。
- 脚本/配方（来自 GitHub zip 的 boards/ 目录，仅用于理解技能层）：`boards/00-simple-led/generate_design.py`、`boards/05-bldc-motor-controller/redesign/package.py`、`boards/02-charlieplex-led/design_spec.py`、`benchmarks/external/tscircuit/referee.py` 等；具体行号引用见第 5 节与前述 README/技能文档。
