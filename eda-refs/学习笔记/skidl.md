# skidl 源码学习笔记

> 仓库：`C:\Users\qweQW\Desktop\工作台项目\eda-refs\skidl`（devbisme/skidl）
> 版本：pyproject `version = "3.1.0"`，`requires-python = ">=3.8"`

## 1. 一句话定位 + 许可证

用 Python 代码描述电路（`Part` / `Net` / `Bus` / `Circuit`），把电气互连转换成 KiCad 网表、PCB、XML、SVG 原理图，并在生成前做 ERC（电气规则检查）的库。它是"代码即原理图"路线的老牌项目，核心价值是**电气连接模型 + 规则检查 + 网表输出**。

- **许可证：MIT**（`LICENSE`：`MIT License / Copyright (c) 2016-2021 Dave Vandenbout`）。子模块无单独许可证，整仓单一 MIT。对闭源/商业工作台友好，只需保留版权声明。

## 2. 技术栈、目录结构、运行方式、依赖

- 语言：纯 Python，无原生扩展；打包用 `hatchling`（`pyproject.toml`）。
- 运行方式：库调用（`from skidl import *`）；`pytest tests` 跑测试，`tox` 跨 KiCad 版本；`pip install -e .` 开发安装。命令行脚本：`netlist_to_skidl`（网表→Python 代码）、`skidl-part-search`（搜库）。
- 依赖（`pyproject.toml`）：`schematizer>=0.3.0`（原理图/SVG 放置布线渲染）、`kinet2pcb>=1.1.4`（网表→PCB）、`simp_sexp>=0.3.3`（S 表达式）、`ply`、`rich`、`graphviz`、`deprecation`，Python≥3.11 时 `inspice`。测试可选 `pytest`、`matplotlib`。
- 目录：
  - `src/skidl/`：核心模块（`part.py`、`net.py`、`pin.py`、`circuit.py`、`bus.py`、`node.py`、`interface.py`、`netpinlist.py`、`design_class.py`、`erc.py`、`schematic_netlist.py`、`part_query.py`、`schlib.py`、`alias.py`、`utilities.py`、`config_.py`、`skidl.py`、`netlist_to_skidl.py`）。
  - `src/skidl/tools/kicad5…kicad10/`：每个 KiCad 版本一套 `gen_netlist.py`、`gen_pcb.py`、`gen_sch.py`、`gen_svg.py`、`gen_xml.py`、`lib.py`。
  - `src/skidl/tools/skidl/libs/*_sklib.py`：内置 KiCad 符号库，纯 Python 数据表。
  - `src/skidl/tools/spice/spice.py`：SPICE 后端。
  - `tests/unit_tests/`（41 个文件）、`tests/examples/`（bricolage、stm32_usb_buck 等）。
- 关键架构事实（`CLAUDE.md`）：原理图与 SVG 的放置/布线/写文件**不在本仓**，委托给 `schematizer` 包；`Circuit.generate_schematic()` 只是组装通用 JSON 网表再调 `schematizer.render(...)`。放置布线是**随机的、不可复现**；KiCad 5 的 `gen_sch/gen_svg` 只抛 `ValueError`（需要 KiCad 6+）。

## 3. 核心模块与关键函数/类

- `src/skidl/__init__.py`（104 行）：导出 `Part/PartTmplt/SkidlPart`、`Net`、`Bus`、`Circuit`、`Pin`、`Interface`、`NetClass/PartClass`、`Group/SubCircuit/subcircuit`、`ERC`、`generate_netlist/generate_pcb/generate_xml/generate_schematic/generate_svg/generate_generic_netlist/generate_graph/generate_dot`、`config`、`reset`、`search_parts/search_footprints`、`PlacementFailure/RoutingFailure`。
- `src/skidl/skidl.py:50-80`：`KICAD=KICAD10`；`config=SkidlConfig(KICAD)`；`builtins.default_circuit=Circuit()`；`builtins.NC=default_circuit.NC`；模块级 `ERC()`、`generate_netlist()` 等直接绑定到默认电路对象的方法。
- `src/skidl/circuit.py`（1251 行）：
  - `Circuit` 类 `:51`，`__enter__/__exit__` `:121/:133` 上下文管理激活节点；`add_parts :350`、`add_nets :417`、`add_buses :486`、`add_stuff :557`。
  - `get_nets() :613` 去重、排除 NC 与空网；`merge_net_names() :643` 每个多段网调用 `net.merge_names()`；`merge_nets() :662` 合并连通段（注释说明合并后变量可能失效，只用于 schematic）。
  - `ERC() :690`：push erc_logger → 重置计数 → `merge_net_names()` → `super().ERC()` → 汇总报告。
  - `generate_netlist() :761`：`merge_net_names()` → `tool_modules[tool].gen_netlist(self, **kwargs)` → 写 `<script>.net` → `backup_parts()`；`generate_pcb() :817`；`generate_xml() :861`；`generate_generic_netlist() :893`；`generate_svg() :953`；`generate_schematic() :1021`；`generate_dot() :1066`。
  - `cull_unconnected_parts() :722`、`check_for_empty_footprints() :733`、`check_tags() :747`。
- `src/skidl/net.py`（1883 行）：
  - `Net :142`、`__init__ :240`、`__iadd__ :360`（连接）、`__and__/__or__ :372-414`（串联语法 `a & b & c`）、`get(cls, name) :538`（按名取/建，忽略大小写）。
  - `connect(*pins_nets_buses) :878`：对每个参数调 `join(net)` `:957`——用共享 pin / PhantomPin 把两张网电气相连；禁止 join `NCNet`；跨电路连接抛 `ValueError("Can't attach nets in different circuits")`；join 后双向传播 `drive` 最大值和 `netclasses`；`connect_pin :1013` 用 `_pin_keys` 计数去重。
  - `merge_names() :1097` 内含 `select_name(nets) :1106` 递归选名：空名让位、`fixed_name` 优先、隐式网让位给具名网、两具名网合并打 warning，两个 `fixed_name` 同时存在抛 `ValueError("Cannot merge two nets with fixed names")`。
  - `nets` 属性 `:1336` 遍历连通段；`drive` 属性 `:1518`；`NCNet :1621`（生成网表时被排除，见 `generate_netlist_net :1780`）。
- `src/skidl/part.py`（49KB）：
  - `PinNumberSearch :46`（`part.p`）、`PinNameSearch :91`（`part.n`），支持 `part['B C']` 多引脚切片。
  - `Part.__init__(lib=None, name=None, dest=NETLIST, tool=None, connections=None, part_defn=None, circuit=None, ref_prefix="", ref=None, tag=None, pin_splitters=None, **kwargs) :184`：`dest` 可为 `NETLIST/LIBRARY/TEMPLATE`；从 `SchLib` 取符号拷贝；`associate_pins`；`copy_units`；默认 `ref_prefix="U"`；`dest==NETLIST` 时 `circuit += self`；`connections` 字典自动连接；额外 `kwargs` 变属性。
  - `__call__ :397` 批量复制、`__and__ :447` 串联、`similarity :548` / `score_pins :560` 搜索打分、`copy :600`、`validate :751`、`make_unit :856`、`export :946`、`PartUnit :1212`。
- `src/skidl/pin.py`（36KB）：`Pin :184`、`connect :676`、`chk_conflict(other_pin) :778`——查 `conflict_matrix[self.func][other_pin.func]` 得 `[erc_result, erc_msg]`，WARNING/ERROR 记日志，消息 `Pin conflict on net {n}, {p1} <==> {p2} ({erc_msg})`；`get_pin_info :828`；`PhantomPin :1018`。
- `src/skidl/node.py`：`Node :30` 可当装饰器（保存 `func`、docstring 作 description、`functools.update_wrapper`）或上下文管理器；`__enter__ :103` 调 `circuit.activate(self)`，`__exit__ :116` 调 `deactivate`；`children/parent` 树；`SubCircuit/Group/subcircuit` 别名。
- `src/skidl/erc.py`（141 行，整个 ERC 规则集就这么多）：
  - `dflt_circuit_erc(circuit) :19`：先 `merge_net_names()`，按小写名去重后对每个唯一 net 调 `net.ERC()`，再对 parts + interfaces 调 `ERC()`。
  - `dflt_part_erc :55`：未连接且非 NOCONNECT 引脚 warning "Unconnected pin"；NOCONNECT 引脚接到非 NC 网 warning。
  - `dflt_net_erc :94`：0 引脚 "No pins attached to net"、1 引脚 "Only one pin ... attached to net" warning；≥2 两两 `chk_conflict`；`net_drive = max(p.drive) + net.drive`，`<= NONE` 报 "No drivers for net"；`pin_info[p.func]["min_rcv"] > net_drive` 报 "Insufficient drive current on net ... for pin ..."。
  - 每个 part/net 有 `do_erc` 开关；`Circuit.add_erc_assertion/erc_assert` 可加自定义断言。
- `src/skidl/design_class.py`（311 行）：`DesignClass(name, priority=DEFAULT_PRIORITY=0, **attribs) :23`；`PartClass :83` / `NetClass :110` 构造时注册进 circuit；`DesignClasses(dict) :136`，`add() :217`（同名不同属性抛 `ValueError("Cannot add ... with differing attributes")`），`by_priority() :266`；`PartClasses :276`、`NetClasses :295`。`kicad10/gen_netlist.py` 用它们输出 net class 与 component_classes。
- `src/skidl/tools/kicad10/gen_netlist.py`（362 行）：
  - `namespace_uuid :20` 固定 UUID；`gen_part_tstamp :45` 用 `uuid.uuid5(namespace_uuid, part.hiername)` 生成确定性 tstamp；`gen_sheetpath_tstamp :66`。
  - `gen_netlist_comp(part) :152`：输出 ref/value/description/footprint/fields（Description/Footprint/Datasheet/SKiDL Tag/SKiDL Line）/libsource/sheetpath/component_classes/tstamps；支持 `dnp`、`exclude_from_bom` 属性 `:227-232`。
  - `gen_netlist_net :237`：code/name/class/每个 node(ref,pin,pintype)。
  - `gen_netlist(circuit, **kwargs) :269`：空封装检查、tags 检查、默认 netclass、`get_nets` 排序后构 S 表达式，net code 从 1 递增，最后 `add_quotes` 并 `replace("(export\n","(export \n",1)` 兼容 PCBNEW。
- `src/skidl/schematic_netlist.py`：`build_generic_netlist(circuit, title="", top_name="") :215` 返回 `dict{format,version,title,top_name,sheets,symbols(按 lib_id 去重嵌入符号定义),components(按 ref 排序),nets(按名排序,code 从 1),netclasses}`，NC 网带 `"nc":True` 追加在 `:251-259`，供 `schematizer` 渲染。

## 4. 关键算法 / 数据流

1. **建网**：`Part(...)` 创建时（`dest==NETLIST`）自动挂到当前激活电路（`Circuit.__enter__` 激活节点；`node.py:103`）。引脚连接 `pin += net` 走 `Pin.__iadd__`→`connect`；`net += pins` 走 `Net.__iadd__`→`connect`→`join`。
2. **连通合并**：两个网共享引脚时，`Net.join`（`net.py:957`）把两张网对象绑定成一组（`self.nets` 集合），并传播 `drive` 与 `netclasses`；`get_nets()`（`circuit.py:613`）按连通集合去重；`merge_net_names()` 用 `select_name` 的优先级规则给多段网定名；`NCNet` 不参与合并、不输出。
3. **ERC**：`Circuit.ERC()`（`circuit.py:690`）→ `Node.ERC` 递归 → `dflt_circuit_erc`（`erc.py:19`）→ `dflt_part_erc`（未连接/NOCONNECT）、`dflt_net_erc`（0/1 引脚、驱动能力 `net_drive` vs `min_rcv`、引脚冲突矩阵）。全部是 warning/error 记日志 + 计数，由 `add_erc_assertion` 可断言失败。
4. **网表输出**：`generate_netlist()`（`circuit.py:761`）按工具分发到 `tools/kicad10/gen_netlist.py:269`，用 S 表达式写 KiCad `.net`；PCB/XML/SVG/原理图同理分发（`generate_pcb`→`kinet2pcb`；`generate_schematic/generate_svg`→`schematic_netlist.build_generic_netlist`→`schematizer.render`）。
5. **反向**：`netlist_to_skidl.py` 把 KiCad 网表转回 Python `Part/Net` 代码（可读性不错的逆向生成）。

## 5. 对工作台的可吸收点

- **适配器层**：`tools/kicadN/gen_netlist.py` 的"一个 `tool_modules[tool]` 表 + `gen_*` 分发"模式，可直接照搬为 `adapters/easyeda`（`gen_schematic/gen_pcb/gen_netlist` 同一接口，按后端名查表）；`Circuit.generate_netlist(tool=...)` 的签名也值得对齐。
- **工具层**：`erc.py` 的规则组织——"每个 part/net 对象有 `ERC()` + 冲突矩阵 `[erc_result, erc_msg]` + 级别 + 计数"——可直接实现为工作台的独立静态检查器（未连接引脚、单引脚网络、驱动能力不足、电源冲突）。`merge_net_names` 的命名优先级规则（fixed > 具名 > 隐式）是网表合并的标准做法。
- **技能层**：`search_parts_in_libs` + `similarity/score_pins`（`part.py:548-560`）的"按引脚名/编号打分选符号"思路，可用于工作台的器件库匹配技能；`Part(...)` 的 `connections` 字典式批量连接适合作为给 LLM 生成的 DSL 语法（比逐条 `+=` 更紧凑）。
- **方案契约与审批**：`add_erc_assertion` / `erc_assert` 的"声明式断言 + 失败即拒绝"机制，可对应工作台"方案契约"里可执行的验收断言；`PartClass/NetClass` 的优先级与冲突检测（同名不同属性即报错）可迁移为方案参数的契约校验。
- **制板交付包**：`dnp`、`exclude_from_bom` 属性、`build_generic_netlist` 的结构化 JSON（symbols/components/nets/netclasses）可作为交付包里的中间表示；`namespace_uuid + uuid5(hiername)` 的确定性 tstamp 思路可保证重复生成 BOM/网表时引用稳定。

## 6. 可直接复用的代码 / 思路（许可证兼容性）

- 整仓 **MIT**，与工作台闭源/商业分发兼容，保留版权与许可声明即可复用。可直接搬运或改写的候选：
  - `erc.py`（141 行，几乎零依赖）——规则框架与提示语。
  - `design_class.py`（311 行）——类注册与优先级。
  - `net.py` 的 `select_name/merge_names` 命名规则逻辑。
  - `schematic_netlist.py` 的通用 JSON 中间格式。
- 不可直接复用（许可证另算）：`schematizer`、`kinet2pcb`、`simp_sexp`、`inspice` 是独立包，需单独查各自许可证；工作台若用标准库重写网表输出，应避免引入这些依赖。

## 7. 风险与局限

- 依赖 KiCad 符号库（`KICAD*_SYMBOL_DIR`/`KICAD*_FOOTPRINT_DIR` 环境变量，见 `CLAUDE.md`），符号解析强绑定 KiCad 版本；工作台对接 EasyEDA 时需自建符号表，不能直接沿用 `*_sklib.py` 的 KiCad 数据（数据可用但格式需转换）。
- 原理图/SVG 生成依赖外部 `schematizer` 且**随机不可复现**（`CLAUDE.md` 明说），不适合做需要 diff 的交付物；工作台若要确定性输出必须自写布局或固定随机种子——仓库未提供种子参数。
- `generate_schematic/generate_svg` 不支持 KiCad 5；`merge_nets()` 合并后原 `Net` 变量失效（注释明说），是易踩的坑。
- ERC 规则集很小（仅 4 类检查），没有 DRC/几何/间距检查；`erc.py` 的驱动电流模型依赖手写 `drive` 值，不够精确。
- 无增量编译/缓存（每次全量生成），大型电路性能取决于 Python 对象图遍历；`net.py` 1883 行、`part.py` 49KB 是单文件巨石，二次开发成本高。
- 未发现：类型检查、GUI、多语言 DSL、约束求解、自动选件（这些在 atopile 中）。

## 8. 实际读过的文件清单

- `README.md`、`LICENSE`、`pyproject.toml`、`CLAUDE.md`
- `src/skidl/__init__.py`、`skidl.py`、`erc.py`（全）、`design_class.py`（全）、`circuit.py`（关键段）、`net.py`（关键段）、`part.py`（关键段）、`pin.py`（关键段）、`node.py`（关键段）、`schematic_netlist.py`（关键段）
- `src/skidl/tools/kicad10/gen_netlist.py`（全）
- 目录与测试文件名清单（`tests/unit_tests/`、`tests/examples/`、`src/skidl/tools/*`）
