# kistack 学习笔记

> 仓库：`C:\Users\qweQW\Desktop\工作台项目\eda-refs\kistack`（American-Embedded/kistack）
> 下文路径均相对仓库根目录。

## 一句话定位 + 许可证

- 定位：面向 AI agent 的 **人工编写的 KiCad 技能集**（SKILL.md 指令文档 + 少量 Python 辅助脚本），覆盖原理图、PCB 审查、选料/BOM、KiCad 导出与 Gerber 审查；强调"不直接改写 KiCad 文件，而是通过 KiCad 的 IPC API 在打开中的板子上原地编辑并回读验证"。
  - 依据：`README.md:8-16`（"A HUMAN WRITTEN set of skills to automate use of KiCad and validate schematics, layout (a bit), and even GERBERs (a bit)"，安装方式 `npx skills add American-Embedded/kistack`）。
- 许可证：`LICENSE:1-21` = **MIT**（Copyright 2026 American Embedded, LLC）+ 一条额外条款 `LICENSE:21`：American Embedded 的 logo 未经书面许可不得复制。→ 实质 MIT，代码/文档可自由复用，**唯一例外是 `img/american-embedded-logo.png` 不得使用**。

## 技术栈、目录结构、运行方式、依赖

- 技术栈：Markdown 技能文档（YAML frontmatter：`name` + `description`）；Python 脚本仅存在于 `skills/layout-placement/scripts/`（约 2000 行）和 `skills/export/scripts/convert_position.py`；测试用 pytest（`tests/layout-placement/test_layout_placement.py`）。
- 目录：
  - `skills/{schematic,pcb,layout,layout-placement,bom,footprint,symbol,export,gerbers,panelize,pcb-product-render}/SKILL.md`
  - `skills/export/references/`：约 40 篇 `kicad-cli` 各子命令的参数文档
  - `skills/layout-placement/scripts/`：`ipc_board.py`、`move.py`、`rules.py`、`sidecar.py`、`placement_audit.py`、`route_check.py`、`grid_router.py`、`local_search.py`、`group_search.py`、`pin_sides.py`、`run.sh`
  - `tests/layout-placement/`：`make_fixture.py` 合成板 + `test_layout_placement.py`
- 运行方式：`skills/layout-placement/scripts/run.sh <脚本> <参数>`（`skills/layout-placement/scripts/run.sh:1-55`）；白名单仅允许上述 8 个脚本；首次运行按 `requirements.txt` 的 sha256 前 16 位在 `~/.cache/kistack/layout-placement/<hash>/` 建 venv，优先 `uv`，否则 `python3>=3.12` + `pip --require-hashes`，并校验 `import kipy, shapely, numpy`。`LAYOUT_PLACEMENT_PYTHON` 可指定现成解释器。
- 依赖：`skills/layout-placement/requirements.txt`（固定版本：kicad-python 0.8.0 / kipy、shapely 2.2.0、numpy 2.5.4、protobuf 5.29.6）；`skills/export/scripts/convert_position.py` 仅用标准库；`gerbers` 技能提到 `pygerber`；`panelize` 技能依赖 KiKit；`pcb-product-render` 依赖 Blender。其余技能依赖 KiCad 自带 `kicad-cli` 与 KiCad 内置 IPC server。

## 核心模块与关键文件

| 文件 | 作用 |
|---|---|
| `skills/layout-placement/SKILL.md`（349 行） | 全套里最重的一份：器件放置方法论 + 脚本用法 + 检查流程 |
| `skills/layout-placement/scripts/ipc_board.py:215` | `load()`：通过 KiCad IPC socket 打开板子并读回 Footprint/Pad/网络/铜层 |
| `skills/layout-placement/scripts/rules.py:98` | `derive()`：从 `.kicad_pro` 的 `board.design_settings.rules` + 有效 net class + 焊盘 `clearance` override 推导 track/clearance/via/edge 四个规则值 |
| `skills/layout-placement/scripts/rules.py:145` | `resolve()`：规则来源校验，见下文"契约设计" |
| `skills/layout-placement/scripts/move.py:46-307` | `parse()`（`REF=x,y,rot[,F\|B]` 语法）、`update()`、`flip()`、`wrong()` 读回校验、`restore()` 失败回滚、`main()` 支持 `--save` |
| `skills/layout-placement/scripts/sidecar.py:37-194` | 保留 `.kicad_pcb.backplane.json` companion 文件：`expected()`、`Snapshot.changed()`、`lost_extensions()`、`after_save()` 保存后校验并原子恢复被 KiCad 丢掉的扩展 |
| `skills/layout-placement/scripts/placement_audit.py:90` | 放置审计：via gap、courtyard 干涉、RF 链路 `--chain`（inline / no branch / OFF THE PATH）、`--tie`、`--rf-track` |
| `skills/layout-placement/scripts/route_check.py:41-134` | 用本地路由规划判断"本地连接/逃逸"是否可布通（只回答可布线性，不真正布线） |
| `skills/layout-placement/scripts/grid_router.py:18-23` | 0.05mm 网格 + A*（`VIA_COST=12.0`）的 `Witness` 类 |
| `skills/layout-placement/scripts/local_search.py:48`、`group_search.py:39` | 单器件/成组器件位置搜索（`group_search` 权重：L1 46@1、45@3） |
| `skills/export/scripts/convert_position.py:1-56` | KiCad `pos` → JLCPCB 5 列 `Designator, Mid X, Mid Y, Layer, Rotation` |
| `skills/schematic/SKILL.md:22-29` | 原理图硬性规则（禁 global_label 等） |
| `skills/export/SKILL.md:18-122` | `kicad-cli` 命令序列 + DRC/ERC 失败须用户回复 `OVERRIDE` |
| `skills/bom/SKILL.md:64-74` | JLCPCB BOM 预设 JSON 与列映射 |
| `skills/panelize/SKILL.md:26-41` | KiKit 拼版起始参数 JSON |
| `tests/layout-placement/make_fixture.py:51-126`、`test_layout_placement.py` | 自建合成板 + 启动 `kicad-cli api-server` 的集成测试 |

## 关键流程 / 契约设计（如实描述）

1. **原地编辑 + 回读验证契约**（`skills/layout-placement/SKILL.md:23-25`、`skills/schematic/SKILL.md:42-44`）：禁止直接重写 `.kicad_pcb/.kicad_sch/.kicad_pro/.kicad_dru`；通过 KiCad IPC 编辑打开中的板子；规则走 IPC `EditCustomRules`；保存用 `SaveDocument` / `--save` 到 `.backplane.json` 指向的 canonical 文件并**回读验证**；不要求用户关闭 KiCad。
2. **companion 文件与保存后修复**（`sidecar.py:37-194`）：`.kicad_pcb.backplane.json` 保存 backplane 工具的自定义扩展（`FORMAT="backplane-kicad-metadata"`、`NATIVE=("custom_properties","start_ending","end_ending","footprint")`）；`Snapshot.changed()` 比较板文件与 companion 的 sha/bytes，`backup()` 到 `~/.cache/kistack/layout-placement/backups`；`after_save(snap)` 检查 KiCad 保存时是否丢掉扩展，若丢失则用 `os.replace` 原子恢复，否则抛错。
3. **规则推导与"更松必须显式覆盖"**（`rules.py:98-189`）：四个值取 `.kicad_pro` 板级最小规则与各 net class 中最严者；若 `.kicad_pro` 缺失、存在 `.kicad_dru` 自定义规则、或取不到值 → 强制要求 `--track --clear --via --edge` 四参数；若命令行给的规则比板子松 → 报错退出，除非 `--rules-override`，并在 stderr 打印 `LOOSER THAN THE BOARD`；规则来源打印到 stderr。
4. **一次提交、失败回滚**（`move.py:83-180`、`SKILL.md:334-349`）：`move.py` 接受多个 `REF=x,y,rot[,F|B]` 一次性提交；`wrong()` 读回校验（位置/旋转/面），不符则 `restore()` 回滚；拒绝带 custom properties 的 footprint；翻转用 KiCad `FlipItems`。
5. **"先固定件、再 IC 朝向、再按距离容忍度排序"的放置流程**（`SKILL.md:96-146`）：固定件与 IC 四旋转打分 → 按距离容忍度排序放（RF/电源环 → 去耦 → 时钟 → bulk → 其余）→ `local_search.py --conflicts` / `group_search.py` 调整。器件放置要求见 `SKILL.md:69-79` 表格；失败案例（相邻引脚双件、开关/稳压脚相邻、RF 匹配网络串联同轴、两脚件跨两 IC 脚等距、走线走廊）见 `SKILL.md:148-198`。
6. **检查门禁**（`SKILL.md:224-272`）：`kicad-cli pcb drc`；`placement_audit.py <board> --ic <IC>`（`--chain/--tie/--rf-track`）；`route_check.py <board> --ic <IC>` 对本地连接做两种顺序的路由检查 + 逃逸检查。脚本假设见 `SKILL.md:274-296`：一次一个 IC、≤4 焊盘算本地件、仅 F.Cu 本地链路、两层铜。
7. **原理图规则**（`skills/schematic/SKILL.md:22-29`）：禁用 `global_label`，单页内直连 + 本地 label；跨页用 hierarchical sheet + hierarchical_label；必须用 `power:` 符号（正向上/GND 向下）；无源件用 `Device:*_Small_US`；必须先清 `kicad_edit` 的 overlap/bounds 警告与 `schematic_lint` 再进 PCB；禁止脚本/S-expr 直接写 `.kicad_sch/.kicad_pcb/.kicad_pro`。
8. **导出与放行**（`skills/export/SKILL.md:18-122`）：`sch erc --exit-code-violations`、`pcb drc --refill-zones --schematic-parity --exit-code-violations`、`sch export bom --preset JLCPCB`、`pcb export gerbers/drill/pos/step/pdf/render` 的完整参数；`SKILL.md:122`：DRC/ERC 错误默认 FAILURE 阻止导出，需用户回复 `OVERRIDE` 才继续。
9. **BOM 字段映射**（`skills/bom/SKILL.md:64-74`）：JLCPCB 预设 JSON（`exclude_dnp:false, group_symbols:true, include_excluded_from_bom:true, sort_asc:true, sort_field:"Value"`）；绝不直接改 BOM 文件，改料号须改原理图 Value。
10. **拼版与渲染**（`panelize/SKILL.md:26-93`、`pcb-product-render/SKILL.md:1-55`）：KiKit 严格 JSON、输出到 build 子目录、`-d resolved.json` 导出合并配置；Blender 渲染要求先跑 DRC（有违规须用户授权并记录报告路径与计数）、`kicad-cli pcb export glb --no-dnp --subst-models`、至少四视图目检。

## 对工作台的可吸收点

### 适配器层（easyeda CLI 适配器）
- **"不直接重写工程文件，走官方接口原地编辑 + 回读验证 + 失败回滚"** 的整套模式（`SKILL.md:23-25`、`move.py:83-180`）。easyeda CLI 适配器应照搬：每个写操作 = 校验输入 → 提交 → 读回比对 → 不符回滚 → 输出结构化结果。
- **规则推导优先级与"更松必须显式覆盖"**（`rules.py:98-189`）：适配器从工程文件/板厂规则读出线宽、间距、过孔、铜边距的最严值；CLI 参数更松时默认拒绝并在 stderr 打印来源，需 `--rules-override`。这直接可用于 easyeda 适配器的规则检查。
- **companion 文件 + 保存后修复**（`sidecar.py:37-194`）：若 easyeda 工程在保存时会丢失工作台附加的元数据（自定义属性、注释），用同样的 sidecar + sha 校验 + 备份 + 原子恢复机制。
- **外部工具版本探测**：`export/SKILL.md` 先 `kicad-cli version`、`panelize/SKILL.md` 先 `kikit --version`；适配器应先探测 easyeda CLI 版本再决定能力。

### 工具层
- `convert_position.py`（标准库，56 行）可直接改造为"任意 EDA 位置文件 → JLCPCB 5 列"的转换工具。
- `placement_audit.py` / `route_check.py` / `grid_router.py` 的"可布线性 witness"思路：用轻量几何检查回答"这个摆放能不能布通"，作为工作台独立静态检查的一个工具（需要 shapely + numpy，不是纯标准库，需评估打包）。
- `run.sh` 的**按 requirements 哈希建隔离 venv** 模式，适合工作台把"可选的重依赖工具"（布局脚本）与主程序解耦。
- `export/references/` 的"每个外部命令一篇参数文档"组织方式，可直接作为 easyeda CLI 子命令文档的模板。

### 技能层
- **SKILL.md 的结构模板**：YAML frontmatter（`name`、`description`）+ 硬性规则 → 工作流程（带脚本命令）→ 常见失败案例 → 检查清单 → 脚本假设 → 工作方式。`schematic/SKILL.md`、`layout-placement/SKILL.md` 是最完整的两份范本。
- **把"失败案例库"写进技能**（`SKILL.md:148-198`）：明确列出"什么摆放是错的、为什么"，比只写"应该怎么做"更能约束 agent。
- **技能间互相引用**（layout 引用 layout-placement，export 引用 references/）：工作台三代理流水线的技能可按阶段拆分并互相链接。
- **禁止脚本直接写工程文件**的纪律、以及"每轮必须 SVG→图片目检 + 网表确定性校验，3–5 轮"的验证节奏（`schematic/SKILL.md:104-106`）。

### 方案契约与审批
- **`OVERRIDE` 显式覆盖机制**（`export/SKILL.md:122`）：门禁失败默认阻断，只有用户明确回复 `OVERRIDE` 才放行。工作台"方案契约与审批"可照搬：审批记录里必须留下谁在什么条件下覆盖了哪条规则。
- **规则来源可追溯**（`rules.py:145-189`）：每条规则都带 `source` 并在 stderr 打印；审批单上应能看到"规则来自工程文件 / net class / 命令行覆盖"。
- **"实验性/未签核"声明**（`SKILL.md:17-21`）：技能自述局限（"not qualified for electrical, RF or manufacturing sign-off"），与工作台的交付边界声明一致。
- **工具前的用户确认点**：双面板先问工程师、板框圆角确认、BOM 料号变更让用户确认、DRC 违规渲染需用户授权并记录报告路径与计数（`pcb/SKILL.md`、`bom/SKILL.md`、`pcb-product-render/SKILL.md`）。

### 制板交付包
- **DRC/ERC 门禁阻止导出**（`export/SKILL.md:122`）。
- **JLCPCB 位置文件转换 + BOM 预设**（`convert_position.py`、`bom/SKILL.md:64-74`）。
- **拼版参数起始值**（`panelize/SKILL.md:26-41`）与 KiKit 行为坑（tabs 对称不可单侧、cuts 打断 rails、tooling/fiducial 重叠等，`L43-65`）。
- **Gerber 渲染目检**（`gerbers/SKILL.md`：`pygerber gerber convert png ... -d 600` 后检查意外短路/过孔相交）。
- **渲染前的 DRC 授权与报告留痕**（`pcb-product-render/SKILL.md`）。

## 可直接复用的代码、技能模板或思路（许可证兼容性）

- **MIT（`LICENSE:1-21`），可商用、可修改、可再发布**，只需保留版权与许可声明；**不得复制 `img/american-embedded-logo.png`**。
- 可直接复用（需保留 MIT 声明）：
  - `skills/export/scripts/convert_position.py`（纯标准库，56 行）。
  - `skills/layout-placement/scripts/rules.py`、`sidecar.py`、`move.py` 的规则推导 / sidecar 修复 / 读回回滚逻辑（移植时需保留版权头）。
  - `skills/layout-placement/scripts/run.sh` 的哈希 venv 逻辑。
  - 全部 `SKILL.md` 文本可作为技能模板改写。
- 移植注意：layout-placement 脚本依赖 `kipy`（KiCad IPC）与 `shapely/numpy`，不是标准库；工作台主程序若坚持纯标准库，只能把它们作为可选外部工具调用，或只借鉴思路重写。
- `PROVENANCE.md:1-195` 说明 layout-placement 源自 Nordic 的 PCB placement skill lab（v18→v19→v20），本仓库副本已做修改；移植时保留该来源说明。

## 风险与局限

- **技能自述实验性**：`layout-placement/SKILL.md:17-21` 明确 "not qualified for electrical, RF or manufacturing sign-off"；放置脚本只做本地链路（≤4 焊盘、仅 F.Cu、两层铜、一次一个 IC），不能替代完整布局布线。
- **强依赖 KiCad**：IPC 编辑、`kicad-cli` 导出、KiKit 拼版、Blender 渲染都是 KiCad 生态；easyeda 适配器只能借鉴"流程与契约"，不能直接调用这些脚本。
- **脚本范围有限**：`route_check.py`/`grid_router.py` 只回答可布线性，不实际布线；`placement_audit.py` 的 RF 链路检查需要显式 `--rf-track`。
- **外部依赖与联网**：`bom/SKILL.md` 依赖第三方 MCP（pcbparts.dev / api.zenode.ai）；`gerbers` 需要安装 `pygerber`；`panelize` 需要 KiKit；这些在工作台离线环境中不一定可用。
- **未发现**：没有 Python 单元测试覆盖 SKILL.md 文本本身（测试只覆盖 layout-placement 脚本）；没有统一的脚本入口（只有 `run.sh` 白名单）；没有许可证之外的贡献指南/变更日志。
- **平台**：`run.sh` 是 bash 脚本，Windows 原生环境需经 Git Bash/WSL 或改写；工作台是 Windows 桌面 exe，需自行适配。
- **引用行号**：`SKILL.md` 的章节行号取自本次阅读时的文件；若上游更新需重新核对。

## 我实际读过的文件清单

- `README.md`、`LICENSE`、`.gitignore`
- `skills/layout-placement/SKILL.md`、`PROVENANCE.md`、`requirements.in`、`requirements.txt`
- `skills/layout-placement/scripts/`：`run.sh`、`rules.py`、`sidecar.py`、`move.py`、`ipc_board.py`、`placement_audit.py`、`route_check.py`、`grid_router.py`、`local_search.py`、`group_search.py`、`pin_sides.py`（函数定义与关键实现）
- `skills/schematic/SKILL.md`、`skills/pcb/SKILL.md`、`skills/bom/SKILL.md`、`skills/export/SKILL.md`、`skills/export/scripts/convert_position.py`、`skills/layout/SKILL.md`、`skills/panelize/SKILL.md`、`skills/gerbers/SKILL.md`、`skills/pcb-product-render/SKILL.md`、`skills/footprint/SKILL.md`、`skills/symbol/SKILL.md`
- `tests/layout-placement/test_layout_placement.py`（测试结构）、`tests/layout-placement/make_fixture.py`（合成板）
- 目录结构：全部文件列表（含 `skills/export/references/` 下约 40 篇 `kicad-cli` 命令文档的文件名与大小；未逐篇精读）
