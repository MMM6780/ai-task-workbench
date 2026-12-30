# EDA 开源项目代码学习总览（PCB 设计工作台）

> 2026-12-30。基于 `工作台项目\eda-refs\` 下各开源仓库源码通读整理，逐仓细节见同目录 `<仓库>.md`。
> 定位：本平台面向 **PCB 设计**（需求 → 方案 → 选型 → 原理图 → PCB → 评审 → 交付），以下结论均按此场景取舍。
> 状态：**11 个仓库全部读完并成笔记**（`kicad-tools` 的 GitHub zip 截断导致 `src/docs/tests` 缺失，已用 PyPI 官方 sdist 0.39.0 补齐 `src/kicad_tools` 1144 个 .py + docs/tests/scripts 后完成源码级通读）。

## 一、许可证速查（决定"能抄代码"还是"只能借思路"）

| 仓库 | 许可证 | 工作台可用方式 |
|---|---|---|
| circuit-agent | MIT | 可直接复用 `client/` 纯标准库代码，保留版权行 |
| kicad-tools | MIT（THIRD_PARTY：dubins.hpp MIT、poly2tri BSD-3） | 可集成/改写，保留声明；核心依赖 numpy/shapely/rtree/pydantic，布线需 C++ 扩展；0.39.0 无 MCP/EasyEDA 集成 |
| kistack | MIT（仅 logo 图片例外） | 可复用思路/文档；不要用 `img/american-embedded-logo.png` |
| KiKit | MIT | 可参考/移植，保留声明；运行依赖 KiCad `pcbnew`/`shapely` |
| KiCAD-MCP-Server | MIT | 可参考/移植（TS+Python 双进程，需改写） |
| TimurZJ-KiCAD-MCP | MIT（保留上游 mixelpixx + fork 双版权） | 可参考/移植；纯 Python 化 fork，与工作台技术栈最接近 |
| skidl | MIT | 可参考/移植（ERC 规则框架、网名合并、确定性 uuid） |
| atopile | MIT（第三方依赖另核） | 可借架构（DAG 步骤、frozen 契约、报错定位）；核心为 Zig 扩展，不能直接跑 |
| tscircuit | MIT（伞形包） | 核心在外部 npm 包，许可证未核；只借 `circuit-json` 中间表示思路 |
| pcb-mcp | **LICENSE 写 MIT，但 pyproject/README/CHANGELOG 写 GPL-3.0-or-later（矛盾）** | 稳妥只借架构，不整段拷代码；用前向作者确认 |
| easyeda2kicad | **AGPL-3.0** | 不可拷代码；只能作为独立 CLI 子进程外部调用（`easyeda2kicad --full --lcsc_id=... --output ...`） |

## 二、逐仓核心收获（按 PCB 场景）

### 1. circuit-agent（MIT，零第三方依赖，最贴合工作台）
- 确定性合成：`synthesizer.py:246-577` 关键词 → 预验证电路积木（同 prompt 逐字节相同）；区分 `unmatched`（没听懂/造不出）与 `not_requested`（不需要），正好对应三代理"能力缺口上报"。
- 契约即唯一事实源：`specs/netlist_schema.json` + `tests/test_contract_sync.py` 锁死"工具声明 ↔ handler ↔ README ↔ 版本号"一致。
- 分级门禁：`erc.py` 68 条规则码（blocking/error/warning）+ `erc_gate()`；`cli_erc_gate.py` 可直接照搬为 CI/交付前闸门 CLI；`gate_production_readiness` 输出单一 `production_ready` 布尔 + `blocking_defects`。
- 交付包校验器：`mfg_validator.py:148-329` 9 类必需交付件、SHA-256 账本、BOM↔位号一致、BOM↔CPL 一致、阻焊桥 0.08mm 下限。
- 布线必须过物理 DRC：`router_engine.py:211-320` 多引擎回退，注释记录"grid 引擎曾 100% 完成但留 28–36 处短路"——**布线完成 ≠ 可制造**的直接证据。
- 可复用纯 stdlib 模块：`structured_output.py`、`cli_erc_gate.py`、`mcp_protocol.py`、`export_engine.py`（BOM/CPL 旋转补偿表）。

### 1b. kicad-tools（MIT，源码版本 0.39.0 PyPI sdist）
- 定位：KiCad 的"Python 工具链 + 自动布线器 + 制造就绪检查"库与 `kct` CLI，约 50 个子包，含 S-expr 解析、纯 Python DRC、A* 布线、LVS、导出、JLCPCB 下单、LLM 布局推理。
- 写文件可靠性：`sexp/parser.py` 保留源码位置与引号形态；`core/atomic_write.py:1-23` 临时文件→fsync→`os.replace`；`save_pcb` 带 `expected_sha256` 写后校验（`core/sexp_file.py:169-206`）；`canonical_uuids` 确定性 UUID 重映射。
- 双层 DRC 对账：`drc/geometric.py` 以 `kicad-cli --refill-zones` 为权威 + 内部规则族补充，`FAILED_REASONS` 把无报告/崩溃判失败；`recipes/gate.py:208-337` 的 `evaluate_pipeline_gate` 用 `route_allowance` 判完成率、`require_drc` 要求实跑、`saved_fill_ok` 查已保存铺铜连接性，退出码供流水线裁决。
- 元检查退出码契约：`cli/check_cmd.py:1152` 的 `run_meta_checks` 把 DRC/ERC/LVS/Manifest 分别给 PASS/FAIL/NOT RUN，`--allow-incomplete`/`--strict`；缺原理图必须 stderr 显式警告 ERC/LVS 被跳过；NOT RUN 在退出码上算失败。
- 方案契约与证据绑定：`spec/parser.py` 的 `.kct` YAML → `ProjectSpec` + 决策记录；`export/manufacturing.py` 的 manifest SHA256 与 `verify_manifest`、`purchasing.json`/`harness.json` 跨次摘要比对；`lvs/board_lvs.py:65-86` 占位网名分区比较与空网表防假通过。
- 技能与推理：`agent_skills/__init__.py` 技能文档作为包数据单一真相 + 安装到不同代理目录并做漂移测试；`reasoning/agent.py:94-125` 的 `get_prompt→llm_generate_command(外部)→execute→diagnosis→save` 循环，LLM 客户端在外部。
- 风险：核心依赖 numpy+shapely+rtree+pydantic；布线 10–100x 靠 C++ 扩展 `kct build-native`；0.39.0 未发现 MCP 服务器与 EasyEDA 集成；GitHub main 可能更新。

### 2. kistack（MIT）
- 技能 = 可执行工作流（pipeline + gates）：`SKILL.md` 是带 `gate` 的阶段序列，每段写"要回答什么、什么算通过、不通过回哪一步"。
- 脚本返回语义化 JSON：`{ok, summary, violations[], next_actions}`，gate 靠解析结果判定。
- 不直接改 `.kicad_pcb`：走 KiCad IPC 原地编辑 + 回读验证 + 失败回滚（`move.py:83-180`、`sidecar.py:37-194`）——与工作台"回读验证"原则一致。
- 规则取最严：`rules.py:98-189` 更松必须显式 `--rules-override`，否则报错。
- DRC/ERC 失败默认阻断，需用户回复 `OVERRIDE` 才继续（`export/SKILL.md:122`）。
- 可直接改造成 JLCPCB 5 列坐标转换：`convert_position.py`（纯标准库 56 行）。

### 3. KiKit（MIT）
- 拼板（panelize）几何 + 厂商规则：邮票孔/VCut/工艺边/基准点/拼板框。
- 制板交付包：`fab/jlcpcb.py` 的 BOM 分桶（每 100 位号一行）、跳过 PWR/FL、DNP 排除、缺 LCSC 号按 `--missingError/--missingWarn` 处理；`posDataToFile` 固定表头 `Designator,Mid X,Mid Y,Layer,Rotation`。
- 坐标补偿：`collectPosData` 支持 BOM 字段 `X;Y;ROT` 补偿与 CSV 正则补偿；底层 `MirrorBottom` 时 Y 取反、角度 `180-rot`。
- DRC 硬闸门：`ensurePassingDrc` 失败即 `sys.exit(1)`；`drc.py` 用 `kicad-cli pcb drc --format json` 并支持项目 DRC 排除项过滤。
- CLI 探测链：`findKicadCli` 环境变量 → PATH → 与 pcbnew 版本一致 → 安装目录推断。

### 4. KiCAD-MCP-Server（MIT，TS + Python）
- 工具层治理：`operating-mode.ts` 显式只读白名单 + fail-closed（无法识别的模式落到 readonly）；`toolboxes.ts` 按类别开关 + `list_changed` 通知。
- 失败语义：`failure-as-error.ts` —— 部分成功不算错误，`isError` 仅表示"什么都没发生、可安全重试"。
- 进程隔离：Python 侧 `os.dup(1)` 后 `dup2(2,1)` 把 pcbnew 噪声挡在 JSON 通道外；逐行 JSON + `_requestId` 匹配防超时错位；崩溃重启预算 3 次/5 分钟。
- DRC/导出：`DrcRunner` 报告路径安全校验（拒绝符号链接/硬链接/工程文件覆盖）；`--severity-all --exit-code-violations --schematic-parity`；`refillZones` 不落盘的提示。
- 自动布线：Freerouting best-of-N 打分（布通网络数×1000 + 线段数，全布通 +50000）；DSN 前补 keepout 与板边间距。

### 4b. TimurZJ-KiCAD-MCP（MIT，KiCAD-MCP-Server 的纯 Python 化 fork）
- 纯 Python `ToolboxManager`/`operating_mode` 可见性校验（`python/mcp_server.py`），与工作台技术栈一致。
- 结构化错误协议：`python/utils/feedback.py` 的 `error{code,summary,detail,fix,received}+hint` 及 `_KNOWN` 注册表（missing_moves、null_sentinel、board_open_in_kicad 等 10 类）。
- `_open_free_form_maps` 对自由 map 参数的 schema 兼容处理（客户端把 additionalProperties 闭合导致 `connections must be a dict` 的实战修复）。
- 进程/会话探测：`process_probe.py` + `session_state.py` 探测运行中 KiCad 进程/打开的工程，防 GUI 状态冲突；IPC/SWIG 降级链且"钉在 SWIG 的会话绝不走 IPC"。
- 其他：`collision_detect.py` 只报电气/机械有意义重叠；`variant_bom.py` 变体校验与防 `-` 选项注入；`tests/` 下 10 余个 `test_autoroute_*.py`（上游没有）。
- 风险：README 链接的 `docs/*.md` 不存在；`kicad_interface.py` 8803 行、`commands/` 约 70 个模块维护成本高；`Engine` 单锁串行会阻塞长任务。

### 5. easyeda2kicad（AGPL-3.0）
- 分层管线：API → Importer（Ee 数据类）→ Exporter（KiCad S-expr），纯标准库。
- HTTP + 磁盘缓存 + gzip 魔数解压 + SSL 证书 + 成功标志判定；`search_jlcpcb_components` 归一化选型字段。
- 坐标换算：`10mil→mm` 系数 `10*0.0254`、bbox 吸附 5px（1.27mm）、Y 翻转、SVG 弧端点→圆心、VRML 顶点 /2.54。
- 符号库自适应已有 `(version N)`；内置属性 id 0–9 保留，自定义字段从 10 起；多 unit 合并；不覆盖已有库除非 `--overwrite`。
- 3D 同时出 `.wrl` + `.step`，封装内嵌相对路径（`--project-relative` 用 `${KIPRJMOD}`）；符号写 LCSC/Manufacturer/MPN 便于 BOM 追溯。
- 局限：无审批/契约；未发现制造交付物；STEP 未烘焙 offset（代码内 TODO）；EasyEDA Pro v2 接口大多未封装。

### 6. pcb-mcp（许可证矛盾，按 MIT 记但只借架构）
- 纯标准库 MCP over stdio（`initialize`/`tools/list`/`tools/call`）+ TOOLS schema 表与 `_HANDLERS` 映射分离。
- `kicad-cli` 子命令参数表（drc/erc/gerbers/drill/bom/netlist/pos/render/svg/pdf/step）可直接映射为适配器命令模板。
- 路径安全：realpath 前缀校验、项目名正则、`read_file` 限 projects/tasks、`shlex.quote`。
- 长任务文件落盘模型：`.json/.status/.log/.sh` + 后台执行 + 轮询 `get_task_status/get_log_tail`（Linux 绑定，Windows 需换 `subprocess`）。
- `export_jlcpcb` 四件套（gerber+drill+bom+pos）与 output 子目录约定（gerber/bom/3d/reports/jlcpcb/docs/images/netlist/backup）。
- 局限：DRC/ERC 只留前 10 条 type/desc 丢 severity/坐标；无审批门禁。

### 7. skidl（MIT）
- ERC 规则框架：每 part/net 有 `ERC()`，引脚冲突矩阵 `[erc_result, erc_msg]`，`drive/min_rcv` 驱动能力检查，`add_erc_assertion` 断言 → 可做工作台独立静态检查器。
- 网名合并优先级：`select_name/merge_names`（fixed > 具名 > 隐式）。
- 确定性 uuid：`uuid5(namespace_uuid, hiername)` 生成 tstamp，可复现。
- 工具分发：`tool_modules[tool].gen_*` 可作 easyeda 适配器接口模板。
- 局限：原理图/SVG 生成委托外部 schematizer 且随机不可复现；强依赖 KiCad 符号库；ERC 仅 4 类检查，无 DRC/几何。

### 8. atopile（MIT）
- 轻量 DAG 步骤注册：`Muster/MusterTarget`（`@muster.register(..., dependencies=[...])`）+ 阶段计时 + SQLite 阶段状态；四个 CheckStage（INSTANTIATION/SETUP/DESIGN/POST_SOLVE）与 `exclude_checks` → 直接映射三代理流水线阶段编排与校验闸门。
- frozen 模式（`build_steps.py:718-770`）：布局变化即抛错并输出 `.original/.updated` 供比对 → 方案契约冻结/审批。
- DSL 报错定位：`DslRichException + DSLTracebackStack` + rich 源码行高亮 → 报错定位范本。
- 依赖语法 `DependencySpec.from_str`：`file://`、`git://repo.git[#ref][:path]`、`registry://id[@release]`。
- 器件建模：`library/Resistor.py`（节点+引脚+带单位参数+`is_pickable_by_type` trait+usage_example）；求解器集合语义参数系统与约束表达。
- 交付物封装：`export_gerber`（gerber+excellon+map+zip）、`export_pick_and_place(exclude_dnp)`。
- 局限：需 Python 3.14 + Zig 扩展，不能直接跑；solver 仅实现阶段 1–3；KiCad 强绑定；代码体量巨大。

### 9. tscircuit（MIT，伞形聚合包）
- 本仓仅 46 文件，核心 DSL/布局/布线/DRC/器件库/导出都在外部 npm 包（`@tscircuit/core`、`@tscircuit/eval` 等），许可证未在本仓核验。
- 值得借：`circuit-json` 扁平元素数组中间表示（`source_component / cad_component / pcb_board / system_block_component`，可 filter、可 diff）→ 工作台统一 JSON 契约。
- 转换器菜单：circuit-json-to-gerber / -pnp-csv / -bom-csv / -step / -kicad / -altium、kicad-to-circuit-json、readable-netlist。
- 验收范式：`npm pack → install --ignore-scripts → 断言 lockfile 无 CDN 依赖`。
- 局限：约 60 个直接依赖、大量 `^0.0.x`；依赖 Bun/React 19/WASM，与 Python 桌面栈不兼容；自动布局/自动布线仍在演进。

## 三、横向共性结论（10 个仓库都在做的事）

1. **外部 EDA 工具走 CLI/子进程，不直接改工程文件**：`kicad-cli`（DRC/ERC/Gerber/钻孔/BOM/坐标/3D/渲染）、`easyeda2kicad` CLI；改板走 IPC + 回读验证 + 失败回滚。
2. **门禁分级**：ERC/DRC 分级（blocking/error/warning），blocking 阻断交付；更松规则需显式 override；交付前 `production_ready` 单布尔 + 缺陷清单。
3. **交付包规格化**：Gerber + 钻孔 + BOM + 坐标（CPL/POS）+ `.gbrjob`/钻孔报告 + zip；BOM/CPL 位号一致校验；SHA-256 账本。
4. **坐标与旋转补偿是重灾区**：底层 Y 取反、`180-rot`、各封装旋转补偿表（QFN/LQFP/SOP +270°、SOT +180°、按键 +90° 等）——必须做成可配置表并回读验证。
5. **契约/唯一事实源 + 漂移守卫**：JSON Schema + 测试锁死工具声明/实现/文档/版本一致；工具带 `readOnlyHint/destructiveHint/idempotentHint`。
6. **安全与隔离**：只读白名单 fail-closed、路径 realpath 前缀校验、子进程超时、JSON 通道与噪声隔离、请求 ID 匹配。
7. **"完成 ≠ 正确"**：布线完成但 DRC 短路、符号/封装引脚数据未逐项核验数据手册——所有产出必须过独立验证，不能只看代理自述。

## 四、对工作台的落地建议（按优先级）

### P0（先做，纯标准库可落）
1. **适配器层**：新增 `adapters/eda_cli.py`——外部工具探测链（环境变量 → PATH → 安装目录）、版本校验、子进程超时、结构化错误；先接 `easyeda2kicad` CLI（AGPL，只做子进程调用）与未来 `kicad-cli` 模板。
2. **统一 JSON 契约**：参考 `circuit-json` 与 `netlist_schema.json`，为"方案/网表/BOM/坐标/交付清单"定义扁平元素数组 + JSON Schema，并加契约漂移测试。
3. **分级门禁与交付前校验**：把 ERC/DRC 规则码分级（blocking/error/warning）+ `cli_erc_gate` 思路做成工作台"交付前检查"模块；交付包校验 9 类必需件 + 位号一致 + SHA-256 账本。
4. **工具治理**：三代理按角色限制可见工具（只读白名单 fail-closed）；工具返回 `{success, message, errorDetails, appliedWork}`，部分成功不算错误。

### P1（借架构，改写后落地）
5. **阶段编排与契约冻结**：借 atopile `Muster` 的 DAG 注册 + 阶段检查点；把"方案契约冻结/审批"做成 frozen 快照（`.original/.updated` 比对）。
6. **技能即工作流**：借 kistack `SKILL.md` 的"阶段 + gate + 失败回哪一步"模板，重写工作台内置技能（PCB 布局、BOM、导出、拼板、DRC 评审）。
7. **回读验证与回滚**：所有写操作后回读校验；失败回滚；写入走白名单/路径安全。
8. **交付包规则表**：把 KiKit 的 JLCPCB/PCBWay 规则（BOM 分桶、DNP 排除、缺料策略、坐标表头）整理成数据表，不硬编码。

### P2（后续）
9. **确定性合成**：需求关键词 → 预验证电路积木；区分 `unmatched` 与 `not_requested`。
10. **布线策略**：best-of-N 打分 + 物理 DRC 门控（记住"完成 ≠ 无短路"）。
11. **拼板几何**：邮票孔/VCut/工艺边算法思路（依赖 shapely，标准库需重写）。
12. **报错定位**：DSL 源码行高亮 + traceback 栈（借 atopile 思路）。

## 五、风险提示
- **许可证**：easyeda2kicad 是 AGPL，绝不能拷代码；pcb-mcp 许可证声明矛盾，只借架构；atopile 第三方依赖、tscircuit 核心 npm 包许可证未核，引用前单独确认。
- **KiCad 强绑定**：多数仓库依赖 `pcbnew`/`kicad-cli`/`kipy`；工作台走"标准库 + PySide6 + CLI 子进程"路线时，只借规则与协议，不整体移植。
- **版本漂移**：`kicad-cli` 参数随 KiCad 版本变化（`--refill-zones` 等）；`KiCAD-MCP-Server` 自身版本号不同步。
- **未核验项**：各仓库的器件库数据未逐项对照数据手册；自动布线/自动布局均非"开箱即用"。

## 六、完成情况
- 11 个仓库全部完成：`学习笔记\` 下有 11 份仓库笔记 + 本总览。
- `kicad-tools` 的 GitHub zip 在 `boards/07-matchgroup-test/.../evidence.tar.gz` 处截断且缺 `src/docs/tests`，已从 PyPI 官方 sdist `kicad_tools-0.39.0.tar.gz` 补齐并合并进 `eda-refs\kicad-tools`（`src/kicad_tools` 1144 个 .py、`docs/`、`tests/`、`scripts/`、`pyproject.toml`）；笔记基于 0.39.0 源码，GitHub main 可能略新。
