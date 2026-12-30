# circuit-agent 学习笔记

> 仓库：`C:\Users\qweQW\Desktop\工作台项目\eda-refs\circuit-agent`（mo9652962-ai/circuit-agent）
> 下文路径均相对仓库根目录。

## 一句话定位 + 许可证

- 定位：**确定性硬件合成引擎 + MCP Server**。把自然语言电路需求映射到"预验证电路积木"，产出结构化网表（JSON Schema 为唯一事实源），再经确定性 ERC 门禁与导出器生成 KiCad 网表 / JLCPCB BOM / CPL / Gerber 包。核心主张："模型只负责选积木，不负责画线"（`README.md:49-51`）。
- 许可证：`LICENSE` = **标准 MIT**（"Copyright (c) 2026 sora (mo9652962-ai)"），无附加条款。`pyproject.toml` 中 `license = MIT` 与此一致。

## 技术栈、目录结构、运行方式、依赖

- 技术栈：Python 3.10+，**`client/` 严格零运行时第三方依赖**（`pyproject.toml` 的 `dependencies = []`，`AGENTS.md` 硬约束 1）；MCP 协议纯 stdlib 手写（JSON-RPC 2.0 over stdio）。
- 开发/测试依赖（dev extra）：`pytest>=7`、`ruff>=0.6`、`jsonschema>=4`、`freeroute>=2026.7.14`、`mypy>=1.10`。测试命令 `pytest tests/ -q`，契约守卫 `pytest tests/test_contract_sync.py`。
- 目录：
  - `client/`：约 100 个纯 stdlib 模块（`mcp_server.py`、`mcp_protocol.py`、`mcp_schema.py`、`synthesizer.py`、`circuit_blocks.py`、`chip_rules.py`、`erc.py`、`export_engine.py`、`gerber_exporter.py`、`mfg_validator.py`、`router_engine.py`、`pcb_drc.py`、`structured_output.py`、`cli_erc_gate.py`、`lcsc_client.py`、`industrial_dfx.py` 及大量 IPC 计算/审查模块）
  - `specs/`：`netlist_schema.json`、`cpl_standard.md`、`jlcpcb_design_rules.json`
  - `examples/`：`stm32f103_example.json`、`esp32c3_example.json`、`rp2040_example.json`
  - `tests/`：约 70 个测试文件；`web/`：独立展示页；`docs/`、`community/`：文档与推广材料
- 运行方式：`python -m client.mcp_server` 或安装后的 `circuit-agent-mcp`（`pyproject.toml` 的 `[project.scripts]` → `client.mcp_server:run_stdio_server`）；也可直接 `from client.synthesizer import synthesize_from_prompt`；`python -m client.cli_erc_gate <netlist.json>` 作为 CI 门禁（`client/cli_erc_gate.py:1-119`）。
- 依赖：仅 `search_lcsc_parts` 联网（`https://easyeda.com/api/components/search`，免鉴权；`client/lcsc_client.py:21-27`：超时 10s、重试 3 次、退避基数 0.8、24h 磁盘缓存）。

## 核心模块与关键文件

| 文件 | 作用 |
|---|---|
| `client/circuit_blocks.py:1-1115` | `CircuitComponent` / `CircuitBlock` 数据类 + 24 个 `block_*` 积木工厂（`__all__` 列出 24 个；另有内部 `block_mounting_holes` L800、`block_screw_terminal_vmot` L1076） |
| `client/synthesizer.py:246-577` | `synthesize_from_prompt()`：确定性关键词 → 积木映射器（模块 docstring L5-7 明确"不是生成模型，同一 prompt 逐字节相同"） |
| `client/synthesizer.py:180-243` | `_add_missing_decoupling()`：按"每个有源器件一颗 100nF"补齐去耦，位号 `C_DEC_<ref>` 由所服务器件派生以保证可复现 |
| `client/synthesizer.py:380-489` | 电源链串联合成（VBUS → 防反接 → VIN → π 滤波 → VCC_CLEAN / LDO → +3.3V），按需添加并记录 `power_chain_added` |
| `client/chip_rules.py:15-87` | `ChipPinoutRule` 数据类：引脚、引脚号、`reserved_pins`、`conditional_pins`、`peripheral_routes`、`default_gpio_assignments`、`supply_pins`、`ground_pins`、`unsupported_signals` |
| `client/chip_rules.py:587-624` | `validate_pin_allocation()`：未知引脚 / 保留引脚 / 条件引脚 / 引脚冲突四类错误 |
| `client/chip_rules.py:627-828` | `apply_chip_pinout()`：绑定 MCU 引脚到已有网络；丢弃芯片不支持的信号；冲突时取"最大自洽子集"并记录 `unrouted_signals`；删除单端点死网；自动绑定电源/地 |
| `client/erc.py:1-69` | 规则头注：每条规则带出处（IPC/JEDEC 等）与 severity |
| `client/erc.py:198-1900` | `run_erc(modules, connections)`：**68 个规则码**（按 `_issue("CODE"` 统计），`SEVERITY_ORDER` 见 L80 |
| `client/erc.py:1902-1920` | `counts()` / `erc_allowed()` / `erc_gate()`：blocking 或 error 即不允许交付，返回 `{allowed, counts, worst, total}` |
| `client/structured_output.py:1-160` | MCP 双通道输出：`extract_structured_payload()`、`with_structured_content()`、`validate_against_schema()`（纯 stdlib 迷你 JSON Schema 校验器） |
| `client/cli_erc_gate.py:1-119` | CLI 门禁：`SEVERITY_WEIGHTS={info:0,warning:1,error:2,blocking:3,critical:3}`；输出 GitHub Actions 注解与 `erc-report.json`；失败 exit 1 |
| `client/mcp_protocol.py:42-67,187-200` | 协议版本 `2026-07-28`、兼容 `2025-11-25/2025-03-26/2024-11-05`；错误码 -32020/-32021/-32022；`DISCOVER_INSTRUCTIONS` 写给 LLM 的工作流指引 |
| `client/mcp_schema.py` | 声明式目录：`AVAILABLE_TOOLS`（**84 个工具**，按本次统计）、`AVAILABLE_RESOURCES`（8 个）、`AVAILABLE_PROMPTS`（4 个）；每个工具含 `inputSchema` 与四项 `annotations` 布尔提示 |
| `client/mcp_server.py:344-2045` | `handle_tool_call()` 分发；`synthesize_circuit` 附带 ERC 结果（L359-363 "合成即体检"） |
| `client/mcp_server.py:2231-2408` | `process_message()`：`server/discover`、版本校验、`initialize` 兼容、`tools/list`、`tools/call`、`resources/*`、`prompts/*` |
| `client/mcp_server.py:1396-1464` | `gate_production_readiness`：一句话需求 → 合成 → 布局 → 自动布线 → Gerber/BOM/CPL → 制造校验 → 单一 `production_ready` 判定 |
| `client/mfg_validator.py:148-329` | `validate_manufacturing_package()`：9 类必需交付件、SHA-256 账本、BOM↔modules 位号一致性、BOM↔CPL 位号一致性、阻焊桥下限 `MIN_MASK_DAM_MM=0.08` |
| `client/router_engine.py:211-320` | `autoroute_circuit()`：启发式布局 → Specctra DSN → 布线 → **物理 DRC 门控 + 多引擎回退**（`exact/room/grid`，按"先完整、再少错、再少告警"打分） |
| `client/export_engine.py:92-263` | `export_kicad_netlist()`、`export_jlcpcb_bom()`、`export_jlcpcb_cpl()`（含 `get_cpl_rotation_offset()` L80）、`render_ascii_topology()` |
| `client/pcb_drc.py:379` | `run_pcb_physical_drc()`：解析 SES 走线几何并做间距/交叉检查 |
| `client/lcsc_client.py:148` | `search_lcsc_parts()`：重试 + 缓存 + 防御式解析 |
| `specs/netlist_schema.json:1-218` | 网表 JSON Schema（draft-07），见下 |
| `specs/cpl_standard.md:1-35` | JLCPCB CPL 坐标与旋转补偿规则（Y 取反；QFN/LQFP/SOP +270°、SOT +180°、按键 +90°） |
| `tests/test_contract_sync.py:36-173` | 契约守卫：声明工具↔实际分发一致、annotations 完整、README 工具数/块数一致、版本号跨文件一致 |

## 关键流程 / 契约设计（如实描述）

1. **积木是唯一"被验证过"的电路来源**：每个 `block_*` 返回 `CircuitBlock(name, description, components[], nets{net: [ref.pin,...]}, properties{})`；元件带 `kind/value/package/lcsc/pins`。示例 `client/circuit_blocks.py:68-115`（USB-C：双 5.1k CC 下拉，D+/D- 的 A/B 焊盘都列出，否则 DSN 成单端；无 USB 外设时 `with_data=False`）。测试 `tests/test_circuit_blocks.py` 强制：位号唯一、每元件有封装与料号、网络端点指向已声明元件、每积木接 `/GND`。
2. **确定性合成 + 两种"未命中"语义**（`client/synthesizer.py:22-28,562-572`）：
   - `unmatched` = 用户要了但 DSL 造不出（能力缺口，必须让 LLM 看到）；
   - `not_requested` = 可选积木未被提及（仅供参考）。
   输出字段：`chip_id / prompt / modules / netlist{connections, modules} / block_names / unmatched / not_requested`；绑定引脚后追加 `pin_allocations / unrouted_signals / mcu_family / supply_voltage`。
3. **网表契约（SSOT）**：`specs/netlist_schema.json` 用 `anyOf` 要求根有 `netlist` 或 `connections`；`chip_id` 枚举 5 种芯片；`modules` 每项要求 `kind/package`，`lcsc` 匹配 `^C[0-9]+$`；网络名 `^/[A-Za-z0-9_+.-]+$`，`class` 枚举 `POWER/GROUND/SIGNAL/USB_DIFF_90/CLOCK_HF/ANALOG`；端点 `^[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)?$`。示例契约见 `examples/esp32c3_example.json:1-40`。
4. **芯片引脚分配契约**（`client/chip_rules.py`）：`reserved_pins` 不可用；`conditional_pins` 只允许分配给指定信号（如 USB D-/D+）；`unsupported_signals` 从网表整体剔除该芯片端点；引脚冲突不抛异常，而是逐次移除冲突信号并输出 `unrouted_signals`（`chip_rules.py:678-706`）；只绑定设计中已存在的网络，避免凭空造出单点网（`chip_rules.py:726-748`）。
5. **ERC 门禁**（`client/erc.py`）：在网表契约上运行，每条发现含 `code/title/detail/severity/object_id/source`。基础规则如 `MISSING_GND(blocking)`、`EMPTY_NET(error)`、`FLOATING_NET(warning)`、`UNKNOWN_COMPONENT(error)`、`MISSING_POWER_NET`、`POWER_RAIL_WITHOUT_SOURCE(error)`、`MISSING_DECOUPLING`、`DECOUPLING_PER_IC_DEFICIT`、`MLCC_EFFECTIVE_CAPACITANCE_DEFICIT`、`COMPONENT_RATING_INSUFFICIENT`、`MISSING_BUS_TERMINATION`、`HIGH_SPEED_PAIR_UNBALANCED`、`PIN_TYPE_CONFLICT`、`FAB_CAPABILITY_LIMIT_EXCEEDED`、`CONDUCTOR_FUSING_BURNOUT_RISK` 等；规则头注明"无偏置数据就保持沉默，编造偏置比沉默更糟"（`erc.py:20-23`）。门禁判定：`erc_allowed()` = 无 blocking 且无 error。
6. **MCP 协议层**（`client/mcp_protocol.py`、`client/mcp_server.py:2231-2408`）：
   - `server/discover` 必选并作为 stdio 兼容性探测；`initialize` 仅为旧客户端保留；版本不匹配返回 -32022。
   - 工具调用结果双通道：`content`（给模型）+ `structuredContent`（给程序），由同一 JSON 文档派生保证语义等价（`structured_output.py`）；错误结果不带结构化负载。
   - `tools/list` / `resources/list` 带 `ttlMs`（目录 1 小时、资源 60 秒）与 `cacheScope`。
   - 每个工具必须声明 `readOnlyHint / destructiveHint / idempotentHint / openWorldHint`（`test_contract_sync.py:69-77`）。
7. **给 LLM 的约束写在 `DISCOVER_INSTRUCTIONS`**（`client/mcp_protocol.py:187-200`）：典型流程 `synthesize_circuit → run_erc → audit_industrial_dfx → validate_manufacturing_package → 导出`；`calculate_* / analyze_*` 是纯函数可放心调用；只有 `search_lcsc_parts` 联网；"Trust `run_erc` findings over your own reading of the netlist"。另有 4 个 MCP prompt 模板（`mcp_server.py:2151-2223`）：`design_hardware_project`、`audit_schematic_netlist`、`optimize_bom_cost`、`audit_industrial_compliance`，把"先查目录→合成→验阻抗→算 BOM→校验 schema"等步骤写死。**未发现**独立的 system prompt 文件或 LLM 输出解析器（仓库不调用 LLM）。
8. **制造交付包校验**（`client/mfg_validator.py:164-329`）：必需 9 件 `board-Edge_Cuts.gm1 / F_Cu.gtl / B_Cu.gbl / F_Mask.gts / B_Mask.gbs / F_Paste.gtp / board.drl / bom.csv / cpl.csv`；每件计算 SHA-256 写入 manifest；BOM 位号缺失、CPL 漏贴/孤儿位号、阻焊桥 < 0.08mm 均记入 errors；`is_package_complete = missing_cnt==0 and len(errors)==0`。
9. **一键门禁** `gate_production_readiness`（`mcp_server.py:1396-1464`）：`production_ready = report.is_package_complete and not blockers`；自动布线未收敛也计入 `blocking_defects`。
10. **契约漂移守卫**（`tests/test_contract_sync.py`）：声明工具必须都有 handler、live list 与声明一致、README 中英双语必须提到每个工具/资源且工具数、积木表行数、版本号与代码一致。另有 `verify_drc_tests.py` + `tests/test_drc_mutation_verification.py` 的 DRC 变异验证（重新引入历史缺陷，要求对应测试失败）。

## 对工作台的可吸收点

### 适配器层（easyeda CLI 适配器）
- **适配器只做"薄分发 + 输入校验"**：`handle_tool_call` 对缺参/错参返回带修复提示的 `isError`（如 `register_custom_chip` 的扁平字段提示 `mcp_server.py:393-414`、`validate_manufacturing_package` 的参数名别名纠错 `mcp_server.py:1470-1501`）。easyeda 适配器应同样在参数错误时给出"该怎么传"而非裸异常。
- **双通道输出**（`structured_output.py`）：CLI 适配器可同时给"人读文本"与"机器读 JSON"，并从同一文档派生。
- **版本探测 + 能力协商**：`process_message` 对版本做显式校验并回退兼容旧版；适配器可对 easyeda CLI 版本做同样协商。
- **LCSC 客户端模式**（`lcsc_client.py`）：超时/重试/退避/磁盘缓存/断网回落空列表的写法可直接用于 easyeda 器件查询。

### 工具层
- **纯函数计算器与"会改状态的导出器"分离**：`calculate_* / analyze_*` 无网络无状态，`export_*` 只接收已合成对象。工作台工具层可按此分类并标注 `readOnlyHint/destructiveHint`。
- **`validate_against_schema`（`structured_output.py:1-160`）**：纯 stdlib 迷你 JSON Schema 校验器（type/properties/required/items/enum），可直接复用为工作台的方案契约校验，无需 `jsonschema`。
- **`export_engine.py` 的 BOM/CPL 导出**与 `specs/cpl_standard.md` 的旋转补偿表：可直接作为工作台制板交付包导出器的参考实现（注意 `jsonschema` 仅在 `validate_netlist` 中可选导入，无则降级手写校验，`mcp_server.py:436-459`）。
- **`cli_erc_gate.py`**：可作为"独立静态检查"命令行工具的模板（阈值参数、CI 注解、报告文件、退出码语义）。

### 技能层
- **把方法论写成给 LLM 的 instructions + prompt 模板**：`DISCOVER_INSTRUCTIONS` 与 4 个 prompt 的"分步工作流 + 角色设定 + 明确门禁顺序"结构，可直接改写为工作台三代理流水线中每个代理的技能说明。
- **"能力缺口要显式上报"**：`unmatched` / `unrouted_signals` 字段的设计，值得工作台技能层照搬——让代理能区分"没听懂"和"不需要"。
- **`AGENTS.md` 的硬约束写法**（零依赖、契约同步、不存凭据、本地确定性），可作为工作台给代理的项目约束模板。

### 方案契约与审批
- **SSOT schema + 契约漂移测试**（`specs/netlist_schema.json` + `tests/test_contract_sync.py`）：工作台方案契约应有一个声明式文件，并用测试锁死"文档/工具目录/代码"三者一致。
- **分级 severity 与门禁**（`SEVERITY_ORDER`、`erc_gate`）：blocking/error 阻断交付，warning 允许但需人工豁免——与工作台"审批"环节天然对应。
- **一键门禁返回单一判定**（`gate_production_readiness` 的 `production_ready` + `blocking_defects`）：审批页只需展示一个布尔值加阻断清单。
- **门禁阈值可配**（`cli_erc_gate.py --severity-threshold`）。

### 制板交付包
- **必需交付件清单 + SHA-256 账本 + BOM↔CPL 位号一致性 + 阻焊桥检查**（`mfg_validator.py`）：可直接作为工作台制板交付包校验器的规格。
- **Gerber 包 + 钢网层 + Excellon + IPC-2581/D-356/装配图**（`export_gerber_bundle`、`export_excellon_drill`、`export_ipc2581`、`export_ipc_d356`、`export_assembly_drawing_svg`）：工具清单可作为交付包功能对照表。
- **布线结果必须过物理 DRC**（`router_engine.py:253-318`）：布线引擎"100% 完成"不等于可制造，工作台若接入布线必须加同样的 DRC 门控与回退。

## 可直接复用的代码、技能模板或思路（许可证兼容性）

- **MIT（`LICENSE`），可自由复用、修改、商用**，保留版权与许可声明即可；仓库无 logo 例外条款。
- 推荐直接复用（纯标准库，无第三方依赖）：
  - `client/structured_output.py`（双通道 + 迷你 schema 校验）
  - `client/cli_erc_gate.py`（CI 门禁）
  - `client/erc.py`（规则集与 `erc_gate`，约 1900 行；可按需裁剪规则）
  - `client/mcp_protocol.py` 的版本协商/缓存字段封装
  - `client/circuit_blocks.py` 的积木定义格式与 `specs/netlist_schema.json`
  - `client/export_engine.py` 的 BOM/CPL 导出与 `specs/cpl_standard.md`
  - `client/mfg_validator.py` 的交付包校验
- 依赖非标准库（`jsonschema`、`freeroute`、`ruff`、`mypy`）的仅为可选路径或开发工具；`client/` 本体可直接拷入 Python 3 标准库项目。
- 若整体复用 `client/` 并分发，需在副本中保留 MIT 声明与版权行。

## 风险与局限

- **README 自述与代码存在张力**：`README.md:379-385` 声明不含多层板物理布局布线求解，但代码已有 `autoroute_pcb` / `run_pcb_drc` / `gate_production_readiness`；`mcp_server.py:8` 文档字符串写"58 tools"而 schema 实为 84 个（README 数字由 `test_contract_sync.py` 守卫，docstring 不在守卫范围）。
- **自动布线质量**：`router_engine.py:228-235` 自述 `grid` 引擎 8 邻域曾"100% 完成但留下 28–36 处真实短路"，默认引擎因此改为 `exact`；工作台若用其布线结果必须跑物理 DRC。
- **"确定性"依赖关键词表**：`synthesizer.py:87-136` 是硬编码中英文 token 表，未提及的意图落入 `unmatched`；新增积木/芯片需同步改 token、`KNOWN_CHIPS`、schema 枚举与测试。
- **积木数据正确性未对数据手册逐项核验**：`README.md:183-185` 自述"引脚号/LCSC/封装冻结前须对照数据手册与立创核验"；LCSC 缓存 24h，料号可能过期。
- **ERC 规则数量大但多为网表级启发式**：部分规则只在器件带有额外属性（如 `rated_v/applied_v`、`voltage_v`）时才复算，缺数据时保持沉默；`FLOATING_NET` 等为 warning 不阻断。
- **制造校验是"包完整性"而非"设计正确性"**：`mfg_validator.py` 只检查文件存在/非空/位号一致/阻焊桥，不验证 Gerber 几何是否正确。
- **MCP 2026-07-28 是较新的协议版本**：`server/discover`、双通道输出等依赖客户端支持；旧客户端走 `initialize` 回退，但结构化输出对旧客户端不可见。
- **未发现**：独立 LLM prompt 文件、自然语言→积木之外的生成式能力、带审批/签核流程的用户交互（门禁是程序化的，没有"人工豁免"记录结构）。
- **测试规模**：README 徽章称 809 collected，`AGENTS.md` 写 240+，需以实际 `pytest --collect-only` 为准（本次未运行，未安装依赖）。

## 我实际读过的文件清单

- `LICENSE`、`pyproject.toml`、`requirements.txt`、`AGENTS.md`、`README.md`（含积木清单、MCP 工具/资源/契约、支持芯片表、范围声明）、`CHANGELOG.md`（0.26.0 段）
- `specs/netlist_schema.json`、`specs/cpl_standard.md`、`examples/esp32c3_example.json`
- `client/circuit_blocks.py`（文件头、`CircuitComponent`/`CircuitBlock`、`block_usb_c_power`、`block_power_ldo_3v3`、`block_crystal_clock`、`block_button` 及全部 block 函数行号）
- `client/synthesizer.py`（全文 589 行）
- `client/chip_rules.py`（1-120、545-828，及全部 def/class 行号）
- `client/erc.py`（1-300、文件尾 40 行、全部规则码与函数行号）
- `client/structured_output.py`（全文 160 行）、`client/cli_erc_gate.py`（全文 119 行）
- `client/mcp_protocol.py`（常量与 `DISCOVER_INSTRUCTIONS`）、`client/mcp_schema.py`（`AVAILABLE_TOOLS` 全部 84 个工具名、`synthesize_circuit`/`run_erc` 的 schema 片段）、`client/mcp_server.py`（1-160、344-568、1396-1545、2046-2437）
- `client/mfg_validator.py`（145-329 及函数行号）、`client/router_engine.py`（205-320 及函数行号）、`client/pcb_drc.py`（函数行号）、`client/export_engine.py`（函数行号）、`client/lcsc_client.py`（常量与函数行号）、`client/__init__.py`（1-80）
- `tests/test_contract_sync.py`（全文 173 行）
- 目录结构：全部文件列表（含 `tests/` 约 70 个测试文件名、`client/` 全部模块名与大小）；未逐行阅读其余 IPC 计算类模块与测试文件
