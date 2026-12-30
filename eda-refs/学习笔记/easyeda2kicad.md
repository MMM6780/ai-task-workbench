# easyeda2kicad.py 源码学习笔记

## 1. 一句话定位与许可证

- 定位：把 LCSC / EasyEDA 的元件 CAD 数据（符号、封装、3D 模型）转换成 KiCad v6+ 库文件（`.kicad_sym` / `.pretty/*.kicad_mod` / `.wrl` + `.step`）的命令行工具。
- 许可证：**AGPL-3.0**（`LICENSE` 为 GNU AGPL v3 全文；`setup.py` 中 `license="AGPL-3.0"`，classifier 为 "GNU Affero General Public License v3"）。
- 结论：**不可拷贝代码进工作台**（AGPL 传染性，网络分发也触发）；只能以独立进程/CLI 外部调用，或只借鉴其数据格式与算法思路后自行重写。

## 2. 技术栈、目录结构、运行方式、依赖

- 语言/版本：纯 Python，`setup.py` 要求 `python_requires=">=3.9"`。
- 运行时依赖：`install_requires=[]`，**零第三方依赖**，仅标准库（`urllib.request`、`ssl`、`gzip`、`json`、`re`、`dataclasses`、`pathlib`）。
- 入口：`setup.py` 注册 console_scripts `easyeda2kicad = easyeda2kicad.__main__:main`。
- 目录结构：

```
easyeda2kicad/
  __init__.py            公共导出（EasyedaApi / 各 Importer / 各 Exporter）
  __main__.py            CLI：参数解析、输出路径规则、按 ID 调度导入导出
  _version.py            版本号与 GENERATOR_URL
  easyeda/
    easyeda_api.py            EasyEDA/JLCPCB HTTP 接口 + 本地缓存
    easyeda_importer.py       原始 JSON / shape 字符串 → EasyEDA 数据模型
    parameters_easyeda.py     EasyEDA 数据模型（dataclass）+ 单位换算
    easyeda_svg_renderer.py   直接把原始 shape 渲染成 SVG 预览
    svg_path_parser.py        SVG path 子集解析器（M/L/A/Z）
  kicad/
    parameters_kicad_symbol.py    KiCad 符号 S-expression 模板与版本适配
    parameters_kicad_footprint.py KiCad 封装 S-expression 模板与图层/焊盘映射
    export_kicad_symbol.py        符号转换 + 读写 .kicad_sym
    export_kicad_footprint.py     封装转换 + 写 .kicad_mod
    export_kicad_3d_model.py      OBJ → VRML(.wrl) 转换，STEP 透传
tests/                    pytest 用例（api、footprint writer、symbol converter、svg、regression 等）
```

- 运行方式（README 示例）：`easyeda2kicad --full --lcsc_id=C2040 [--output <lib>] [--overwrite] [--project-relative] [--use-cache] [--debug] [--custom-field K:V ...]`，可一次传多个 LCSC ID；也支持 `--symbol` / `--footprint` / `--3d` / `--svg` 单项。
- 默认输出目录 `~/Documents/Kicad/easyeda2kicad`（`__main__.py:142-200` 的 `valid_arguments`），`--output` 指向目录时库名固定为 `easyeda2kicad`，指向文件名时用 stem。
- 缓存：`--use-cache` 时读写当前目录 `.easyeda_cache/`（`easyeda_api.py:56-66`）；代理走 `HTTPS_PROXY` 环境变量（urllib 默认行为）。

## 3. 核心模块与关键函数/类

### 3.1 CLI 调度 `easyeda2kicad/__main__.py`
- `parse_custom_fields`（`easyeda2kicad/__main__.py:26-41`）：解析 `--custom-field "Key:Value"`，缺 `:` 立即报错，重复 key 后者覆盖。
- `valid_arguments`（`easyeda2kicad/__main__.py:142-200`）：校验 LCSC ID 以 `C` 开头；`--full` 等价于同时开启 symbol/footprint/3d；推导输出基路径。
- `_process_component`（`easyeda2kicad/__main__.py:203-326`）：单个 ID 的完整导入→导出管线；封装 3D 路径三态（默认 `${EASYEDA2KICAD}` / `--project-relative` 时 `${KIPRJMOD}/...` / 绝对 posix 路径）。
- `main`（`easyeda2kicad/__main__.py:329-361`）：逐 ID 处理，任一失败返回 1。

### 3.2 EasyEDA API 层 `easyeda2kicad/easyeda/easyeda_api.py`
- 常量：组件接口 `https://easyeda.com/api/products/{lcsc_id}/components`、SVG 接口、3D 模型接口 `https://modules.easyeda.com/3dmodel/{uuid}`、STEP 接口；另有 EasyEDA Pro v2 端点与 JLCPCB 搜索端点（文件头部常量区）。
- `EasyedaApi.__init__`（`easyeda/easyeda_api.py:56-66`）：浏览器 UA/Referer 头、缓存目录。
- `_decode_response`（`easyeda/easyeda_api.py:118-123`）：检测 gzip 魔数 `1f8b` 手动解压。
- `_create_ssl_context`（`easyeda/easyeda_api.py:125-162`）：macOS 下优先加载 KiCad 内置 certifi，其次 certifi 包，再回退系统证书。
- `get_info_from_easyeda_api`（`easyeda/easyeda_api.py:164-201`）：带磁盘缓存的 GET，`success is False` 返回 `{}`。
- `get_cad_data_of_component`（`easyeda/easyeda_api.py:203-208`）：返回 `cp_cad_info["result"]`。
- `get_raw_3d_model_obj` / `get_step_3d_model`（`easyeda/easyeda_api.py:210-268`）：分别缓存 OBJ 文本与 STEP 二进制。
- `search_v2_component_uuids_by_lcsc`（`easyeda/easyeda_api.py:290-319`）：EasyEDA Pro v2 免鉴权按 LCSC 号查 UUID（其余 v2 接口需 auth，仓库只定义未封装调用）。
- `search_jlcpcb_components`（`easyeda/easyeda_api.py:321-403`）：匿名 POST 搜索 JLCPCB 元件库，归一化为 `lcsc/name/model/brand/package/stock/type/price/price_breaks/...`。
- `get_svg_from_api`（`easyeda/easyeda_api.py:405-444`）：拉取符号/封装原始 SVG，多 unit 只取首个。
- `get_product_image_url`（`easyeda/easyeda_api.py:446-505`）：只允许 `lcsc.com` 域名，正则抓 `og:image`，回退 JSON-LD。

### 3.3 导入层 `easyeda2kicad/easyeda/easyeda_importer.py`
- 符号 shape 是 `~` 分隔的字符串，引脚段再以 `^^` 分段；`easyeda_handlers`（`easyeda/easyeda_importer.py:359-369`）按首 token 分发 `P/R/E/C/A/PL/PG/PT/T`。
- `add_easyeda_pin`（`easyeda/easyeda_importer.py:111-218`）：解析 `P~settings^^dot^^path^^name^^num^^dot_bis^^clock`，引脚号取 `segment[4][4]`。
- `add_easyeda_rectangle`（`easyeda/easyeda_importer.py:221-267`）：兼容有/无圆角两种字段布局。
- `add_easyeda_text`（`easyeda/easyeda_importer.py:335-356`）：字号 `pt*0.3528` → mm。
- `EasyedaSymbolImporter`（`easyeda/easyeda_importer.py:372-478`）：`_extract`（`:395-414`）主单元 + 各子单元；`_shared_origin`（`:380-393`）多 unit 共用原点；`_extract_unit`（`:416-478`）算 bbox 原点、填 `c_para` 元数据（name/prefix/package/Manufacturer/MPN/LCSC/datasheet/tags/description），datasheet 缺失回退 `https://www.lcsc.com/datasheet/{id}.pdf`。
- `EasyedaFootprintImporter`（`easyeda/easyeda_importer.py:481-619`）：`is_smd` 优先看 `customData.jlcPara.assemblyProcess=="SMT"`，否则 SMT 标志且标题不含 `-TH_`；`extract_easyeda_data`（`:515-619`）遍历 shape：`PAD/TRACK/HOLE/VIA/CIRCLE/ARC/RECT/TEXT/SVGNODE/SOLIDREGION`，SVGNODE 同时构造 3D 模型导入器（`:515-619` 内）。
- `Easyeda3dModelImporter`（`easyeda/easyeda_importer.py:625-750`）：`_CANVAS_SCALE=0.254`（1 canvas 单位 = 0.254mm）；`create_3d_model`（`:657-673`）取 SVGNODE JSON 再下载 OBJ/STEP；`parse_3d_model_info`（`:709-750`）算 translation = (c_origin - canvas_origin)*0.254 且 y 取负、z=attrs.z*0.254；若外框中心与偏移差 > 0.1mm（`_outline_centre_mm`，`:691-707`）改用外框中心（outline fix）。

### 3.4 EasyEDA 数据模型 `easyeda2kicad/easyeda/parameters_easyeda.py`
- `EasyedaPinType`（`easyeda/parameters_easyeda.py:49-54`）：unspecified/input/output/bidirectional/power。
- 各图形 dataclass 的 `__post_init__` 做字符串→数值/布尔安全转换，fill_color 为 `"none"`/空时转 False。
- `convert_to_mm`（`easyeda/parameters_easyeda.py:395-397`）：`round(float(dim)*10*0.0254, 6)`，即 10mil 网格 → mm。
- `EeFootprintBbox` 保留 `x_px/y_px` 原始单位，供 SOLIDREGION 路径在像素空间减 bbox。

### 3.5 符号导出 `easyeda2kicad/kicad/export_kicad_symbol.py` + `parameters_kicad_symbol.py`
- 支持版本常量 `20211014/20220914/20230620/20231120/20241209/20251024`（`kicad/parameters_kicad_symbol.py:14-26`）。
- `read_symbol_lib_version`（`kicad/export_kicad_symbol.py:45-66`）：读现有库头部 `(version N)`，取不超过它的最大已知版本；无则用最旧版。
- `id_already_in_symbol_lib`（`:69-82`）与 `write_component_in_symbol_lib_file`（`:85-124`）：正则按 `(symbol "name" ... )` 定位，存在则整块替换，不存在则插在最后一个 `)` 前；文件不存在时写入 `(kicad_symbol_lib (version ..) (generator ..))` 骨架。
- `snap_bbox`（`:150-162`）：bbox 原点吸附到 5px（1.27mm=50mil）网格，保证引脚减原点后落在 KiCad 栅格；`px_to_mm_grid`（`:144-147`）同理。
- `convert_ee_pins`（`:165-192`）：引脚名/号去空格，`dot`/`clock` 映射为 inverted/inverted_clock/clock 样式，y 取负。
- `_svg_arc_mid_point`（`:244-330`）实现 SVG 端点→圆心换算并求弧中点；`convert_ee_arcs`（`:333-395`）因 Y 翻转镜像需交换起止点。
- `convert_ee_paths`（`:438-541`）：`M/L/Z` → 多边形，`C` → 4 点贝塞尔，`Q` → 升阶为三次贝塞尔。
- `convert_to_kicad`（`:560-611`）：汇总所有图形到 `KiSymbol`；椭圆仅在 `rx==ry` 时转圆（`:228-241`）。
- `integrate_sub_units`（`:618-654`）：把各子单元的 `_0_1` 块重命名为 `_1_1/_2_1/...` 合并进主符号。
- `ExporterSymbolKicad`（`:657-715`）：`export` 递归导出子单元并合并；`save_to_lib`（`:695-715`）按 overwrite 决定是否覆盖。
- `KiSymbolInfo.export`（`kicad/parameters_kicad_symbol.py:154-299`）：输出 Reference/Value/Footprint/Datasheet/Manufacturer/MPN/LCSC Part/keywords/Description 等属性，内置 id 0–9 保留，自定义字段从 id 10 起（`:281-297`）；description 键名按版本在 `Description` 与 `ki_description` 间切换（`:155-157`）。

### 3.6 封装导出 `easyeda2kicad/kicad/export_kicad_footprint.py` + `parameters_kicad_footprint.py`
- 模板常量：`KI_MODULE_INFO/KI_PAD/KI_LINE/KI_HOLE/KI_VIA/KI_CIRCLE/KI_ARC/KI_TEXT/KI_FP_POLY/KI_MODEL_3D`（`kicad/parameters_kicad_footprint.py:9-65`）。
- 映射表：`KI_PAD_SHAPE`（ELLIPSE→circle, RECT→rect, OVAL→oval, POLYGON→custom，`:70-75`）；`KI_PAD_LAYER` / `KI_PAD_LAYER_THT`（`:76-92`）；`KI_LAYERS`（含 10 Edge.Cuts、12 Cmts.User、99→F.CrtYd、100→F.Fab、101→F.SilkS，`:94-112`）。
- `compute_arc`（`kicad/export_kicad_footprint.py:61-141`）：按 SVG 规范把椭圆弧端点参数换算为中心+角度跨度；`fp_to_ki`（`:147-155`）、`drill_to_ki`（`:161-176`，椭圆孔输出 `(drill oval ...)`）、`angle_to_ki`（`:182-190`）。
- `_SOLID_REGION_LAYERS={3,4,13,14,99}`（`:210`）；`_parse_solid_region_path`（`:213-252`）支持 `M/L/H/V/A/Z`，A 只取端点近似；`_convert_solid_region`（`:255-276`）层 99 输出到 F.CrtYd。
- `ExporterFootprintKicad`（`:282-690`）：`generate_kicad_footprint`（`:290-580`）逐类转换 pads/tracks/holes/vias/circles/rectangles/arcs/texts/solid_regions；焊盘号 `A(1)` 归一化为 `1`（`:348-355`）；自定义多边形焊盘把宽高设 0.005、orientation 归零、点位相对基焊盘生成 `(primitives (gr_poly ...))`（`:357-388`）；`export`（`:585-690`）拼接 S-expression 写出 `.kicad_mod`。

### 3.7 3D 模型导出 `easyeda2kicad/kicad/export_kicad_3d_model.py`
- `get_materials`（`kicad/export_kicad_3d_model.py:22-49`）：解析 OBJ 的 `newmtl ... endmtl` 块，取 Ka/Kd/Ks/d。
- `get_vertices`（`:52-73`）：顶点 `(v+offset)/2.54`（OBJ 单位 → 英寸）。
- `generate_wrl_model`（`:99-222`）：bbox 居中 XY、Z 底对齐 0，再叠加 `model_3d.translation`；按 `usemtl` 切 shape 并重建 IndexedFaceSet（顶点去重），ambientIntensity 用 Ka 亮度 0.299/0.587/0.114。
- `Exporter3dModelKicad`（`:241-284`）：`export(output_dir, overwrite)` 写 `{name}.wrl` 与 `{name}.step`；文件内 TODO（`:277-281`）注明 STEP 原样写出、未烘焙 offset，translation≠0 时 STEP 会错位。

### 3.8 SVG 预览 `easyeda2kicad/easyeda/easyeda_svg_renderer.py`
- `render_symbol_svg`（`:432`）、`render_footprint_svg`（`:464`）：不经过 KiCad 转换，直接按 shape 字符串生成 SVG 预览；`_render_pin/_render_polyline/_render_ellipse/_render_circle/_render_rectangle/_render_arc/_render_path/_render_text` 分别处理各图元。`svg_path_parser.py:51` 的 `parse_svg_path` 只解析 M/L/A/Z 子集。

## 4. 关键算法 / 数据流

1. CLI 解析参数 → 对每个 LCSC ID 调 `EasyedaApi.get_cad_data_of_component(lcsc_id)`（缓存可开）。
2. 符号：`cad_data` → `EasyedaSymbolImporter.get_symbol()`（shape 字符串 → EeSymbol 数据类，像素坐标）→ `ExporterSymbolKicad`（bbox 吸附 5px → 减原点、Y 翻转、px→mm → S-expression）→ `save_to_lib` 合并进 `.kicad_sym`。
3. 封装：`cad_data.packageDetail` → `EasyedaFootprintImporter.get_footprint()`（pad 等坐标减 bbox 转 mm）→ `ExporterFootprintKicad.export()` 写 `.kicad_mod`，3D 路径写进 `(model ...)`。
4. 3D：`SVGNODE` 节点 → `Easyeda3dModelImporter` 下载 OBJ/STEP → `Exporter3dModelKicad` 把 OBJ 转 VRML，STEP 透传。
5. SVG：`get_svg_from_api` 直接拉取并渲染。
- 坐标约定：EasyEDA 为像素（10mil=1 单位），KiCad 为 mm 且 Y 轴向上；符号转换用 `10*0.0254` 乘系数并取负 Y，封装转换对 bbox 原点做减法。
- 版本兼容：符号库按已有文件的 `(version N)` 选择输出格式（属性名、贝塞尔等随版本变化），封装模板固定为旧式 `(module ...)` 语法。

## 5. 对工作台的可吸收点

- **适配器层**：`EasyedaApi` 的"HTTP 拉取 + 磁盘缓存 + gzip 魔数解压 + success 标志判断 + 自定义 SSL 证书"模式可直接借鉴到工作台的 easyeda CLI 适配器（缓存目录、错误返回 `{}` 而非抛异常）；`--output` / `--project-relative` 的路径三态与 `${KIPRJMOD}` 变量值得学。搜索接口 `search_jlcpcb_components` 的归一化字段（lcsc/name/package/stock/type/price/price_breaks/attributes）可作为选型数据模型参考。
- **工具层**：`__main__` 的"参数校验 → 逐 ID 处理 → 任一失败返回 1"的 CLI 契约；`_process_component` 里"已存在且非 overwrite 则报错"的幂等保护；`ExporterSymbolKicad.save_to_lib` 返回布尔、`Exporter3dModelKicad.export` 返回是否写入的约定；`--custom-field` 的解析与去重；`--svg` 无 KiCad 预览可作为工作台"器件预览"功能。
- **技能层**：转换分层（API → Importer → EasyEDA 模型 → Exporter → KiCad 模型）是"先解析成中间模型再渲染"的教科书结构，适合写成工作台的器件获取/转换 skill 流程说明；`snap_bbox`、SVG 弧换算、贝塞尔升阶等属于"单位/坐标/几何约定"，应写入技能文档的检查清单。
- **方案契约与审批**：该仓库**未发现**任何审批、契约、权限或确认机制；可借鉴的只有"不覆盖已有库文件除非显式 overwrite"这一保守默认，可上升为工作台契约审批里的"破坏性写操作需显式标志"。
- **制板交付包**：该仓库只产出 KiCad 库文件（符号/封装/3D），**未发现** Gerber/BOM/坐标等制造交付物；可借鉴的是 3D 模型同时输出 `.wrl` + `.step`、封装内嵌 `(model ...)` 相对路径，以及符号里写入 LCSC Part / Manufacturer / MPN 等属性，方便交付包的 BOM 与追溯。

## 6. 可直接复用的代码或思路（许可证兼容性）

- **许可证：AGPL-3.0。结论：不可直接复制源码**（包括 `compute_arc`、`generate_wrl_model`、S-expression 模板等），否则工作台整体需以 AGPL 兼容方式开源；若工作台对外分发或提供网络服务，风险更高。
- 允许的做法：把 `easyeda2kicad` 作为独立 CLI 以子进程方式调用（`easyeda2kicad --full --lcsc_id=... --output ...`），工作台只依赖其输出文件与进程退出码，不链接、不改写其代码。
- 只可"借鉴思路后自行重写"的点（需按自身代码实现）：10mil→mm 换算（`*10*0.0254`）、bbox 吸附网格、SVG 弧端点→圆心公式（SVG 规范公开）、VRML 顶点英寸换算 `(v+offset)/2.54`、缓存与 gzip 处理模式。
- 工作台自身为 Python 3 标准库 + PySide6，调用子进程时注意传入 `sys.executable` 或已安装的 `easyeda2kicad` 可执行文件，并设置超时与输出目录隔离。

## 7. 风险与局限

- 依赖 EasyEDA 非官方 HTTP 接口，接口字段/端点可能变更；`easyeda_api.py` 中 EasyEDA Pro v2 多数端点标注需 auth 且未封装调用。
- 符号：多 unit 只处理 `subparts` 结构，`get_svg_from_api` 多 unit 只取首个；椭圆仅 rx==ry 时转换；`PT` 路径解析是手写最小解析器，未知命令直接跳过（`export_kicad_symbol.py:533-534`）。
- 封装：`_parse_solid_region_path` 对弧 `A` 只取端点近似（`export_kicad_footprint.py:245-248`）；SOLIDREGION 仅支持层 3/4/13/14/99 且类型 solid/npth；`KI_MODULE_INFO` 为旧式 `(module ...)` 语法，KiCad 9 下可能产生警告；自定义焊盘宽高被压到 0.005 属经验性 workaround。
- 3D：STEP 未烘焙 offset（文件内 TODO），translation≠0 时 STEP 与 WRL 不一致；WRL 按材质分组重建，材质解析假设 OBJ 含 `newmtl/endmtl` 块。
- 安全/工程：SSL 证书查找带平台分支；`get_product_image_url` 有域名白名单但其余接口无重试/限流；无并发、无进度反馈；无版本锁（`_version.py` 单点）。
- 测试：仓库有 pytest 用例但未在本次阅读中执行（按要求未安装依赖、未运行）。

## 8. 实际读过的文件清单

- `README.md`（前 140 行）、`LICENSE`、`setup.py`
- `easyeda2kicad/__init__.py`、`__main__.py`、`_version.py`
- `easyeda2kicad/easyeda/easyeda_api.py`（全文）
- `easyeda2kicad/easyeda/easyeda_importer.py`（全文）
- `easyeda2kicad/easyeda/parameters_easyeda.py`（全文）
- `easyeda2kicad/easyeda/easyeda_svg_renderer.py`（函数清单与关键片段）
- `easyeda2kicad/easyeda/svg_path_parser.py`（函数清单）
- `easyeda2kicad/kicad/export_kicad_symbol.py`（全文）
- `easyeda2kicad/kicad/export_kicad_footprint.py`（全文）
- `easyeda2kicad/kicad/export_kicad_3d_model.py`（全文）
- `easyeda2kicad/kicad/parameters_kicad_symbol.py`（版本常量与 `KiSymbolInfo.export` 等关键段）
- `easyeda2kicad/kicad/parameters_kicad_footprint.py`（模板与映射表段）
- `tests/` 目录清单（未逐个读）
