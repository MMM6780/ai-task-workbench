# atopile 源码学习笔记

> 仓库：`C:\Users\qweQW\Desktop\工作台项目\eda-refs\atopile`（atopile/atopile，含 `src/faebryk` 子包）

## 1. 一句话定位 + 许可证

atopile 是"声明式电路设计语言 `.ato` + 编译器 + 参数约束求解器 + KiCad 布局同步 + 制造数据导出"的完整工具链：把电路写成带单位/容差的参数化模块，用约束求解和自动选件得到具体器件，再同步到 PCB。它比 SKiDL 多出的是**参数系统、符号求解、选件与构建流水线**。

- **许可证：MIT**（`LICENSE`：`MIT License / Copyright (c) 2024 atopile`，整仓单一 LICENSE；`src/faebryk` 各文件头为 `SPDX-License-Identifier: MIT`，说明 faebryk 核心随本仓一并 MIT，不存在"核心包另许可"的情况）。
- 注意：`atopile` 依赖的第三方包（`atopile-easyeda2kicad`、`atopile-kicad-python`、`kicadcliwrapper`、`fastapi`、`mcp` 等）各有许可证，本仓库 LICENSE 只覆盖本仓源码。

## 2. 技术栈、目录结构、运行方式、依赖

- 语言分层（`CLAUDE.md`）：`zig`（`src/faebryk/core/zig/`，编译为 `pyzig` 扩展）→ `graph` → `faebryk` → `fabll`（`src/faebryk/core/node.py`）→ domain-layer（`src/faebryk/exporters` + `src/atopile`）→ build-server（FastAPI）→ frontend（`vscode-atopile` + `ui-server`，React+Vite）。
- 运行方式：`ato` CLI（`atopile.cli.cli:main`，Typer）；测试 `pytest -q` 或 `ato dev test`；`faebryk` 包也有入口 `faebryk.tools.main`。
- 依赖（`pyproject.toml`）：`requires-python = ">=3.14,<3.15"`（**非常严格**）；构建用 `hatchling` + `scikit-build-core(fork)` + `nanobind` + `ziglang==0.15.1`；运行时：`antlr4-python3-runtime==4.13.2`、`atopile-easyeda2kicad>=0.9.7`、`atopile-kicad-python>=0.5.1`、`kicadcliwrapper>=1.1.1`、`fastapi`、`mcp[cli]`、`openai`、`posthog`、`pygls`、`typer`、`shapely`、`sexpdata`、`zstd` 等。
- 目录：
  - `src/atopile/`：`compiler/`（ANTLR 前端 + AST + typegraph + 链接）、`cli/`、`kicad_plugin/`、`layout_server/`、`lsp/`、`mcp/`、`model/`（SQLite 构建历史）、`server/`、`templates/`、`visualizer/`，以及 `build_steps.py`、`buildutil.py`、`config.py`、`layout.py`、`errors.py`、`address.py`。
  - `src/faebryk/`：`core/`（`node.py` 116KB、`faebrykpy.py`、`graph.py`、`graph_export.py`、`graph_render.py`、`solver/`、`zig/` 88 文件）、`exporters/`（bom、documentation、parameters、pcb、power_tree）、`library/`（102 个文件，器件/接口模型）、`libs/`、`tools/`。
  - `examples/`：`quickstart`、`auto-picking`、`equations`、`esp32_minimal`、`fabll_minimal`、`i2c`、`layout_reuse`、`led_badge`。
  - `.claude/skills/`：compiler / fabll / faebryk / graph / library / solver / ato-language 等模块说明文档（很好的内部文档）。
- 运行示例（`examples/quickstart/quickstart.ato`）：
  ```ato
  import Resistor
  module App:
      r1 = new Resistor
      r1.resistance = 50 kohm +/- 10%
  ```

## 3. 核心模块与关键函数/类

### 3.1 编译器（`src/atopile/compiler/`）

阶段划分见 `compiler/README.md`（54 行）：

1. **ANTLR4 词法/语法**（`parser/`）→ 2. **`antlr_visitor.py`**（41KB）生成 faebryk graph AST → 3. **`ast_visitor.py`**（92KB，2038 行）+ **`gentypegraph.py`**（565 行）生成初步 type-graph → 4. **`build.py` 的 `Linker`** 解析 import 并链接 → 5. **`deferred_executor.py`** 执行延迟操作。

关键符号：

- `compiler/README.md:33-53` 给出完整用法示例：`GraphView.create()` → `fbrk.TypeGraph.create(graph=g)` → `Linker(config, StdlibRegistry(typegraph), typegraph)` → `build_file(...)` → `linker.link_imports(...)` → `DeferredExecutor(...).execute()` → `typegraph.instantiate_node(type_node=type_roots["ENTRYPOINT"])` → `fabll.Node.bind_instance`。
- `compiler/build.py`：`StdlibRegistry :43`、`SearchPathResolver :186`、`Linker :310`、`build_file :727`、`build_source :745`、`build_stage_2 :768`；异常 `UnresolvedTypeReferencesError :164`、`ImportPathNotFoundError :174`、`UndefinedSymbolError :178`、`CircularImportError :182`。
  - `Linker._discover_stdlib_ato_files :327`：把 `src/faebryk/library/*.ato` 当标准库；`Linker.resolve :336` 实现 `FileImportLookup` 协议（stdlib / 文件 / `.py` 的 fabll 类型三类解析）；`_build_imported_file :367` 递归构建导入文件并带 `DslRichException` 源位置。
- `compiler/gentypegraph.py`：`ImportRef :37`、`Symbol :47`、`FieldPath :67`（`parent_segments/root/leaf/is_singleton/identifiers/to_ref_path`）、`ActionsFactory :168`（`trait_from_field :210`、`pin_child_field :242`、`module_child_field :339`、`new_child_action :420`、`new_child_array_actions :443`、`parameter_actions :513`、`deferred_expression_action :580`）、`AddMakeChildAction :592`、`AddMakeLinkAction :620`、`PendingInheritance :633`、`PendingRetype :644`、`DeferredForLoop :663`。这是"把 AST 声明翻译成图操作"的工厂层。
- `compiler/deferred_executor.py`：`DeferredExecutor :42`，`execute :73` 依次 `_resolve_inheritance()`（`:81`，用 `DAG.topologically_sorted()` 拓扑排序处理继承，循环继承抛 `DslRichException("Circular inheritance detected")`，然后 `self._tg.merge_types(target=derived, source=parent)`）→ `_execute_retypes()`（`:152`，按 `source_order` 重放 `target -> NewType`）→ `_visitor._execute_for_loops()` → 对每个 type_root `mark_constructable`。
- `compiler/__init__.py`（313 行）：异常体系 `DslException` 及子类（Syntax/Key/Type/Value/Import/NotImplemented/FeatureNotEnabled/UndefinedSymbol）；`DslRichException :97` 带 `traceback`（`DSLTracebackStack` 去重）、`source_node`、`file_path`，`_render_ast_source :136` 用 `rich.Syntax` 高亮出错源码行，`add_import_frame :130` 跨文件加帧，`title` 取原类名去掉 `Dsl` 前缀；`format_message :280` 格式化 `TypeGraphInstantiationError`。**这是错误报告的好范本**。
- `atopile/compiler/parser/` 由 `AtoLexer.g4`/`AtoParser.g4` 生成，重新生成方式见其 README（未展开读）。

### 3.2 faebryk 核心图与参数求解（`src/faebryk/core/`）

- `core/core.py`（27 行）：`FaebrykLibObject.builder(op)`；`Namespace` 标记类。
- `core/graph.py`：仅 re-export 自 Zig 扩展 `faebryk.core.zig.gen.graph.graph` 的 `GraphView`、`BoundNode`、`BoundEdge`、`BFSPath`、`NodeReference`、`EdgeReference`；另含一个 `@pytest.mark.skip("flaky, doesn't work on macos")` 的内存泄漏测试 `test_graph_garbage_collection(n=10**5)`。
- `core/node.py`（116KB，fabll）：`Node`、`Traits`、`_ChildField`、`MakeChild`、`MakeEdge`、`RefPath`、`bind_instance`、`bind_typegraph`、`create_instance` 等（未逐行读，按 `Resistor.py` 与编译器用法确认其 API 形态）。
- `core/solver/README.md`（430 行，**已通读**）：
  - 参数是"集合"语义：数值（`Quantity_Interval_Disjoint`、`Range.from_center_rel`）、布尔（`BoolSet`）、枚举（`EnumSet`）；`100kOhm +/- 10%` 即区间集合。
  - 区间算术：`Range(a,b)*2 → Range(2a,2b)`；`Range(10,20)-Range(10,20) → Range(-10,10)`；但 `Single(10)-Single(10) → Single(0)`，因为"Singleton sets are self-correlated，其他集合与自身不相关"；除零得 `inf`。
  - 符号：`Parameter`、`Expression`（`A+B → Add(A,B)`）、`ConstrainableExpressions`：`(A >= B).assert_()`、`constrain_ge/constrain_le/constrain_subset/constrain_superset`、`alias_is → Is`（建立完全相关，慎用于字面量）；`assert within` 对应 `constrain_subset`。
  - 图结构：`GraphInterface` 顶点 + `Link` 边 + `Node`；表达式是带 `operates_on`/`operated_on` 的节点；图 **append-only**，改写需 `Mutator` 生成新图（旧对象不变）。
  - 规范化规则：`A-B → A+(B*-1)`、`A/B → A*(B^-1)`、`A∧B → ¬(¬A∨¬B)`；规范算子集合 `Add|Multiply|Power|Round|Abs|Sin|Log`、`Or|Not`、`Intersection|Union|SymmetricDifference`、`GreaterOrEqual|IsSubset|Is|GreaterThan`。
  - **选件流程**：Solver 符号化简 → 为相关参数生成上界 → picker 后端按边界查候选 → Solver 验证候选组合满足全部约束。降复杂度策略：先算参数边界；先验证单候选模块；先尝试全部首候选同时选；失败再顺序选。
  - **求解阶段**：1 非终止规范化、2 非终止符号求解、3 终止符号求解、4 终止符号优化、5 终止数值求解、6 数值优化；README 明确"目前仅实现 1-3（2、3 合并），优化 WIP"。"terminal"指不会再加入新约束。
- `core/solver/solver.py`（455 行）：`Solver.algorithms.iterative :47-58` 列出迭代算法顺序：`expression_groups.idempotent_unpack / involutory_fold / unary_identity_unpack / associative_fold`、`expression_wise.fold_algorithms`、`structural.predicate_unconstrained_operands_deduce / transitive_subset / upper_estimation_of_expressions_with_supersets / lower_estimation_of_expressions_with_subsets / correlated_contradiction`；`_run_iteration :92` 对每个算法建 `Mutator(mutation_map, algo, terminal, iteration)`，`mutator._run(mark_relevance=...)` → `algo_result = mutator.close()`，`dirty` 累积，直到无变化（算法名带 emoji 计时日志）。
- `core/solver/symbolic/`：`canonical.py`、`expression_groups.py`、`expression_wise.py`、`invariants.py`（119KB）、`pure_literal.py`、`rewrite.py`（49KB）、`structural.py`。`mutator.py` 115KB 是图改写引擎。
- `core/faebrykpy.py`（95 行）：Python 侧对 Zig `TypeGraph` 的薄封装（`TypeGraph.create`、`instantiate_node`、`merge_types`、`resolve_child_path`、`mark_constructable`、`TypeGraphInstantiationError`）。

### 3.3 构建流水线（`src/atopile/build_steps.py`，1048 行）

- `MusterTarget :170`（`__call__ :182` 包计时、写 SQLite `BuildHistory` 阶段状态、起 `multiprocessing.Process` ticker 进程定期刷新耗时；`succeeded :295`）；`Muster :299`（`register :323` 带 `dependencies` 声明、`select :352`）。这是一套**轻量 DAG 构建系统**，可独立借鉴。
- 注册的步骤（按依赖链）：`init_build_context_step :389` → `modify_typegraph :469` → `instantiate_app_step :480`（ATO 构建用 `tg.instantiate_node` 并把 `TypeGraphInstantiationError` 包成 `DslRichException`；PYTHON 构建走 `app_class.bind_typegraph().create_instance()`）→ `prepare_build :537`（建 `Solver`、`F.PCB` 实例、挂 `has_solver/has_pcb` trait、`attach_sub_pcbs_to_entry_points`）→ `post_instantiation_graph_check :567` / `post_instantiation_setup :588` / `post_instantiation_design_check :612`（`check_design` + `CheckStage`：POST_INSTANTIATION_GRAPH_CHECK / POST_INSTANTIATION_SETUP / POST_INSTANTIATION_DESIGN_CHECK / POST_SOLVE，可 `exclude_checks`）→ `load_pcb :633`（`pcb.run_transformer()`，`keep_designators` 时回读位号）→ `pick_parts :641`（`pick_parts_recursively(app, solver)`，`PickError` 聚成 `ExceptionGroup`）→ `prepare_nets :660`（`attach_random_designators`、`bind_electricals_to_fbrk_nets`、`pcb.transformer.attach()`、`keep_net_names` 时回读网名、`attach_net_names`、`check_net_names`）→ `post_solve_checks :693` → `update_pcb :706`（`_update_layout :710`：`kicad.compare_without_uuid(original, new)` 得 diff；`config.build.frozen` 时若布局变了写 `.original.kicad_pcb`/`.updated.kicad_pcb` 并抛 `UserException("Built as frozen, but layout changed.")`）→ `post_pcb_checks :847`。
- 导出步骤：`build_design :861`、`generate_bom :870`、`generate_glb :900`、`generate_step :946`、`generate_3d_models :966`、`generate_3d_render :977`、`generate_2d_render :997`、`generate_manufacturing_data :1018`、`generate_manifest :1091`、`generate_variable_report :1119`、`generate_power_tree :1136`、`generate_datasheets :1153`、`generate_default :1186`、`generate_all :1200`。
- `config.py`（1500 行）：`BuildTargetConfig :559`（含 `frozen`、`keep_designators`、`keep_net_names`、`keep_picked_parts`、`exclude_checks` 等开关）；依赖声明 `DependencySpec :684`，`from_str :691` 支持 `file://`、`git://<repo>.git[#ref][:path]`（正则见 `:744-753`）、`registry://<id>[@release]`（`:782-788`）——**依赖解析器的规格语法**可直接借鉴到工作台的"包/器件库依赖"。

### 3.4 导出器与器件库（`src/faebryk/exporters/`、`library/`）

- `exporters/pcb/kicad/transformer.py`（2198 行，仅读关键段）：`PCB_Transformer.attach() :194`——遍历所有带 `has_associated_footprint` trait 的模块；对原子器件从 KiCad 封装库读取焊盘（只取含 `Cu` 层的焊盘，按名去重）在图中建 `is_pad` 节点并 `add_child`；再用 `lead_t.find_matching_pad(pads_sorted, _presorted=True)` 把每个 lead 匹配到 pad，失败仅 `logger.warning`；然后 `map_footprints` 绑定已有封装、`bind_fbrk_nets_to_kicad_nets` 绑定网。**"图模型 ↔ KiCad 文件双向同步"的映射层**。
- `exporters/pcb/kicad/artifacts.py`：`githash_layout :26`、`export_step :50`、`export_dxf :75`、`export_glb :95`、`export_svg :127`、`export_3d_board_render :158`、`export_gerber :188`（调 `kicad-cli` 导出 gerber + excellon drill + gerberx2 钻孔图，再 `ZipFile` 打包）、`export_pick_and_place :233`（`k.pcb.export.pos(..., format="csv", units="mm", exclude_dnp=True)`）、`export_pcb_summary :253`。统一异常 `KicadCliExportError :18`。
- `exporters/bom/jlcpcb.py`（319 行）：`BOMLine :23`、`make_bom :52`、`write_bom :65`、`_compact_bomlines :87`、`_get_footprint_name :124`、`_get_bomline :153`，以及一组 pytest 用例（`test_get_bomline :194`、`test_bom_picker_pick :260` 等）。
- `exporters/pcb/pick_and_place/jlcpcb.py`、`exporters/documentation/{datasheets,i2c}.py`、`exporters/power_tree/power_tree.py`、`exporters/parameters/*`（未逐行读，仅列名）。
- `library/Resistor.py`（72 行，**全读**）：fabll 节点 `class Resistor(fabll.Node)`：`unnamed = [F.Electrical.MakeChild() for _ in range(2)]` 两个引脚；参数 `resistance = F.Parameters.NumericParameter.MakeChild(unit=F.Units.Ohm)`、`max_power`、`max_voltage`；traits：`_is_module`、`_is_sink`、`can_attach_to_footprint`、每个引脚 `F.Lead.is_lead` + `can_attach_to_any_pad`、`can_bridge(["unnamed[0]"], ["unnamed[1]"])`、`_is_pickable = F.Pickable.is_pickable_by_type.MakeChild(endpoint=Endpoint.RESISTORS, params={...})`、`has_simple_value_representation`、`has_designator_prefix(Prefix.R)`、`usage_example`。**"器件 = 节点 + 引脚 + 带单位参数 + 能力 trait"的建模方式**。
- `library/` 其余 102 个文件：`Capacitor.py`、`Diode.py`、`BJT.py`、`Electrical.py`、`ElectricPower.py`、`ElectricLogic.py`、`Filter.py`、`Crystal.py`、`CAN.py`、`Ethernet.py`、`Footprints.py` 等（仅列目录）。

## 4. 关键算法 / 数据流（如实）

```
.ato 源码
  └─ ANTLR4 (AtoLexer.g4 / AtoParser.g4) → CST
       └─ antlr_visitor.py → fabll 节点形式的 AST（带 source chunk/行号）
            └─ ast_visitor.py + gentypegraph.py → 初步 TypeGraph（类型定义、字段、连接、参数表达式）
                 └─ Linker.build_file/link_imports → 递归链接 import，合并为标准库/文件/ py 类型
                      └─ DeferredExecutor.execute → 继承(拓扑排序) / retype / for-loop → mark_constructable
                           └─ TypeGraph.instantiate_node("ENTRYPOINT") → 实例图 app
                                ├─ check_design(CheckStage.POST_INSTANTIATION_*)  图级校验
                                ├─ Solver + pick_parts_recursively               约束求解/选件
                                ├─ prepare_nets: bind_electricals_to_fbrk_nets + attach_net_names
                                ├─ PCB_Transformer.attach / update_pcb (KiCad 读写，frozen 保护)
                                └─ generate_bom / gerber / pos / step / glb / manifest ...
```

- 编译器"延迟执行"的核心：`PendingInheritance`/`PendingRetype`/`DeferredForLoop` 三类操作必须等链接完成才能执行，故由 `DeferredExecutor` 统一重放（`deferred_executor.py:73-79`）。
- 构建步骤之间靠 `@muster.register(..., dependencies=[...])` 声明 DAG；`Muster.select` 只跑被选中的目标及其依赖；每个目标记录 `BuildStage` 状态到 SQLite（`model/sqlite.py`、`model/build_history.py`）。
- 求解器：`Solver.algorithms.iterative` 列表顺序迭代，每轮对每个算法建 `Mutator`、执行、`close()` 得到 mutation stage，`dirty` 为真则下一轮继续；终止/非终止由 `_terminal` 标志控制。

## 5. 对工作台的可吸收点

- **适配器层**：`exporters/pcb/kicad/artifacts.py` 的 `export_*` 函数是"对外部 EDA CLI 的薄封装"标准形态（统一 `KicadCliExportError`、临时目录、打包 zip）；工作台的 easyeda CLI 适配器可仿其接口签名（`export_gerber(pcb, zip)`、`export_pick_and_place(pcb, csv)`、`export_pcb_summary`）。`PCB_Transformer.attach()` 的"封装库→焊盘→lead 匹配"逻辑对"从 EasyEDA 库读取封装焊盘并映射到引脚"有直接参考价值。
- **工具层**：`compiler/__init__.py` 的 `DslRichException` + `DSLTracebackStack` + 源码行高亮，是"DSL/配置错误可定位到文件:行"的完整实现，可直接移植到工作台的方案解析与校验报错；`build_steps.py` 的 `Muster`（DAG 步骤注册 + 阶段耗时 + 状态持久化）可直接用于三代理流水线的阶段编排与可观测性；`config.py` 的 `DependencySpec.from_str`（file/git/registry 三种依赖语法）可做器件库/子电路依赖声明。
- **技能层**：`library/Resistor.py` 的"节点 + 引脚 + 带单位参数 + `is_pickable_by_type` trait"是给 LLM 生成/校验器件描述的理想 schema；`usage_example` trait（内嵌 ato 用法示例）说明每个器件自带示例，适合作为技能层 RAG 语料；`examples/` 下的 `auto-picking`、`equations`、`i2c` 是现成的任务模板。
- **方案契约与审批**：`CheckStage` 四个阶段（POST_INSTANTIATION_GRAPH_CHECK / SETUP / DESIGN_CHECK / POST_SOLVE）+ `exclude_checks` + `frozen` 布局保护（`build_steps.py:718-770`：frozen 时布局变化即报错并输出 `.original/.updated` 供人工比对）——几乎就是"方案契约 + 审批/冻结"的现成实现。`CheckStage` 的命名也可直接借用为工作台三代理的校验节点名。
- **制板交付包**：`generate_manufacturing_data`、`generate_bom`、`generate_manifest`、`generate_pick_and_place`、`generate_variable_report`、`generate_power_tree`、`generate_datasheets` 组成交付物清单；`export_gerber`（gerber + excellon + map + zip）、`export_pick_and_place`（both sides、mm、exclude_dnp）的选项可作为工作台交付包默认参数；`generate_manifest` 思路可对应交付包里的 manifest.json。

## 6. 可直接复用的代码 / 思路（许可证兼容性）

- **MIT**（含 `src/faebryk`），可商用复用，保留版权声明。
- 可直接搬运或改写的候选：
  - `compiler/__init__.py` 的 `DslRichException` 及其 rich 渲染（依赖 `rich`，工作台可用纯标准库降级）。
  - `build_steps.py` 的 `Muster`/`MusterTarget` 步骤注册与计时（依赖 `atopile.dataclasses`、`model.sqlite`，需裁剪）。
  - `config.py` 的 `DependencySpec` 解析正则。
  - `exporters/pcb/kicad/artifacts.py` 的导出函数签名与打包逻辑（底层 `kicad-cli` 调用需换成 easyeda CLI）。
  - `core/solver/README.md` 的集合语义/约束表达思想（代码本体依赖 Zig 扩展，不能直接搬）。
- 不可直接复用：Zig 核心（`faebryk/core/zig`）需要编译为 `pyzig` 扩展且绑定 Python 3.14，工作台 Python 3 标准库环境无法直接使用；`atopile-easyeda2kicad`、`kicadcliwrapper` 等第三方依赖许可证需单独确认。

## 7. 风险与局限

- **Python 版本硬约束**：`requires-python = ">=3.14,<3.15"`，且核心是 Zig 扩展（`ziglang==0.15.1` 构建），与工作台"Python 3 标准库、Windows exe"路线不兼容，只能借思路不能借运行时。
- **求解器未完成**：README 自述仅实现阶段 1-3（规范化、符号求解），**优化（4/6）与数值求解（5）为 WIP**；选件依赖 picker 后端，完整约束求解能力有限。
- **KiCad 强绑定**：`PCB_Transformer`、`artifacts.py` 都调 `kicad-cli`/`kicad-python`；`examples` 需要 KiCad 工程。README 的 OS 说明为 macOS/Linux/Windows（WSL recommended），原生 Windows 支持存疑。
- **构建期依赖重**：ANTLR 运行时、FastAPI、MCP、OpenAI、PostHog 遥测等；`ui-server`/`vscode-atopile` 为 TypeScript，前端与核心分离。
- **体量大**：`node.py` 116KB、`mutator.py` 115KB、`invariants.py` 119KB、`transformer.py` 2198 行，二次开发门槛高；注释中多处 `TODO`（如 `solver.py:45 "TODO: get order from topo sort"`、`transformer.py:292 "TODO: fix this"`、`config.py:686 "TODO ugly af"`）。
- 未发现：完整的 DRC（间距/几何）规则集（`check_design` 的 `CheckStage` 仅见四个图/设计阶段，未逐条读各 check 实现）；未发现许可证文件对 `src/faebryk` 的单独声明（即随整仓 MIT）。

## 8. 实际读过的文件清单

- `README.md`、`LICENSE`、`pyproject.toml`、`CLAUDE.md`、`AGENTS.md`（同 CLAUDE.md 内容）、`.claude/skills/compiler/SKILL.md`
- `src/atopile/compiler/README.md`、`__init__.py`、`build.py`（300-429 行等关键段）、`deferred_executor.py`（42-181 行）、`gentypegraph.py`（仅 grep 符号表）、`ast_visitor.py`（仅符号表，未细读）
- `src/atopile/build_steps.py`（150-269、460-759 行 + 全文符号表）、`config.py`（684-803 行 + 符号表）
- `src/faebryk/core/core.py`（全）、`graph.py`（全）、`faebrykpy.py`（符号表）、`node.py`（仅经用法确认，未逐行）、`solver/README.md`（全 430 行）、`solver/solver.py`（1-140 行 + 符号表）、`solver/algorithm.py`（仅文件名）
- `src/faebryk/exporters/pcb/kicad/transformer.py`（194-303 行 + 符号表）、`exporters/pcb/kicad/artifacts.py`（188-257 行 + 符号表）、`exporters/bom/jlcpcb.py`（符号表）
- `src/faebryk/library/Resistor.py`（全 72 行）、`examples/quickstart/quickstart.ato`、`examples/quickstart/ato.yaml`
- 目录清单：`src/atopile`、`src/faebryk`、`src/faebryk/library`、`src/faebryk/exporters`、`src/faebryk/core/solver`、`examples`
