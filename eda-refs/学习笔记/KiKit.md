# KiKit 学习笔记

> 基于仓库 `eda-refs/KiKit` 实际源码通读整理，未运行、未安装依赖。行号以当前检出为准。

## 1. 一句话定位与许可证

- **定位**：面向 KiCad 的命令行拼板（panelization）、制板文件导出（Gerber/钻孔/钢网 DXF/坐标/BOM 分包）与 DRC 封装工具，同时提供 KiCad 动作插件入口。
- **许可证**：仓库内许可证文件名为 `LICENCE`（非 `LICENSE`），正文为 **MIT License**，Copyright (c) 2020 Jan Mrázek。

## 2. 技术栈、目录结构、运行方式、依赖

- **语言/运行时**：Python 3（`setup.py` 声明 `python_requires=">=3.7"`）；强依赖 KiCad 自带的 `pcbnew` Python 模块与 `kicad-cli`（KiCad 9/10）。
- **依赖**（`setup.py`）：`numpy`、`shapely>=2.0.3`、`click>=7.1`、`markdown2>=2.4`、`solidpython>=1.1.2`；可选 `pcbdraw>=1.5.0`（present 子命令）。
- **入口点**：`kikit = kikit.ui:cli`、`kikit-info = kikit.info:cli`。
- **目录**：
  - `kikit/panelize.py`（约 132KB，拼板核心）、`kikit/substrate.py`（几何布尔与 Edge.Cuts 序列化）
  - `kikit/panelize_ui.py`（拼板命令行）、`kikit/panelize_ui_impl.py`
  - `kikit/export.py`（Gerber/钻孔/DXF）、`kikit/fab/`（JLC/PCBWay/OSHPark 交付包）
  - `kikit/drc.py`（DRC 封装）、`kikit/kicad_cli.py`（CLI 定位）
  - `kikit/eeschema_v6.py`、`kikit/sexpr.py`（S-expr 解析与原理图元件提取）
  - `kikit/project.py`、`kikit/common.py`、`kikit/plugin.py`、`kikit/actionPlugins/`、`kikit/panel_features/`
  - `docs/`、`test/`、`scripts/`、`pcm/`（KiCad 插件包）、`Dockerfile`、`mkdocs.yml`
- **运行**：`kikit panelize ...` / `kikit export ...` / `kikit fab jlcpcb ...` / `kikit drc run ...`，见 `kikit/ui.py:13-20` 的子命令注册。

## 3. 核心模块与关键函数/类

### 3.1 拼板 `kikit/panelize.py`
- `class Panel(panelFilename)`（`kikit/panelize.py:747`）：核心数据模型，必须传入 `.kicad_pcb`；内部持有 `board`、`substrates`、`boardSubstrate`、`hVCuts/vVCuts`、`zonesToRefill`、`drcExclusions`、`customDRCRules`、`projectVars`、`variants` 等。
- `Panel.save(reconstructArcs, refillAllZones, edgeWidth=fromMm(0.1))`（`:836`）：**两阶段渲染**。先写入板边并调用 `transferProjectSettings` 把设计规则传播到面板 `.kicad_pro`；随后重新加载板、删掉临时边、填充铜皮、画面板外框、渲染 VCut、执行 `ZONE_FILLER.Fill`，最后把 `_adjustPageSize/makeLayersVisible/writeCustomDrcRules` 结果写回工程文件。
- `Panel.appendBoard(...)`（`:1302`）：把单板复制进面板，参数含 `sourceArea`、`origin`、`rotationAngle`、`shrink`、`tolerance`、`bufferOutline`、`netRenamer`、`refRenamer`、`inheritDrc`、`bakeText/bakeRef`。
- `Panel.makeGrid(...)`（`:1688`）：行列排布，使用 `GridPlacerBase` / `BasicGridPosition` / `OddEven*Position`（`:63-157`）等排布器，默认网络/位号重命名模板为 `Board_{n}-{orig}`。
- `makeFrame`（`:1781`）、`makeTightFrame`（`:1842`）、`makeRailsTb`（`:1880`）、`makeRailsLr`（`:1927`）：工艺边与紧贴框。
- `makeVCuts(cuts, boundCurves=False, offset=0)`（`:2003`）：只接受水平/垂直分割线，否则 `reportError`；简化几何后取中线，调用 `addVCutV/H`。
- `makeMouseBites(cuts, diameter, spacing, offset, prolongation)`（`:2039`）：沿分割线按 `spacing` 插值生成邮票孔（NPTH），仅保留落在基板内的点。
- 其他：`makeCutsToLayer`（`:2067`）、`addNPTHole`（`:2087`）、`addFiducial`（`:2118`）、`addCornerFiducials`（`:2174`）、`addCornerTooling`（`:2190`）、`addMillFillets`（`:2205`）。
- 连接桥（tab）生成：`buildTabAnnotationsFixed/Spacing/Corners`（`:2289/:2312/:2324`）、`buildFullTabs`（`:2378`）、`buildTabsFromAnnotations`（`:2233`）。
- 收尾：`inheritCopperLayers/setCopperLayers`（`:2498/:2510`）、`copperFillNonBoardAreas`（`:2517`）、`locateBoard`（`:2563`）、`addKeepout`（`:2579`）、`addText`（`:2595`）、`renderBackbone`（`:2752`）、`addCornerFillets`（`:2846`）、`addCornerChamfers`（`:2862`）、`translate`（`:2880`）、`addPanelDimensions`（`:2921`）、`apply(feature)`（`:2957`，调度 `panel_features/` 的填充/尺寸特性）。

### 3.2 拼板 CLI `kikit/panelize_ui.py`
- `panelize` 命令选项：`--preset/-p`（可叠加，内置 `kikit/resources/panelizePresets/default.json`、`jlcTooling.json`、`jlcVcuts.json`）、`--layout`、`--source`、`--tabs`、`--cuts`、`--framing`、`--tooling`、`--fiducials`、`--text`、`--copperfill`、`--dimensions`、`--post`、`--dump` 等。
- `doPanelization(input, output, preset, plugins)`（`:237`）；`separate` 命令（`:325`）把多板文件拆回单板。
- 插件钩子 `kikit/plugin.py`：`HookPlugin` 提供 `prePanelSetup/afterPanelSetup/afterLayout/afterTabs/afterFraming/afterCuts/finish` 阶段回调，每个阶段可改写 `panel`；`actionPlugins/` 里注册了 KiCad 动作插件（`panelize.py`、`hideReferences.py`）。

### 3.3 导出 `kikit/export.py`
- `fullGerberPlotPlan`（`:9-21`）：CuTop/CuBottom/PasteBottom/PasteTop/SilkTop/SilkBottom/MaskBottom/MaskTop/EdgeCuts/CmtUser。
- `exportSettingsJlcpcb`（`:23-33`）、`exportSettingsPcbway`、`exportSettingsOSHPark`：PlotOptions 预设（Protel 扩展名、UseAuxOrigin、ExcludeEdgeLayer、SubtractMaskFromSilk 等）。
- `gerberImpl(boardfile, outputdir, plot_plan=..., drilling=True, settings=...)`（`:74`）：`LoadBoard` → 设置 `PLOT_CONTROLLER` → 逐层 `OpenPlotfile`+`PlotLayer`（内层铜走 `Layer.innerCu`）→ `ClosePlot` → `EXCELLON_WRITER` 生成钻孔、map 与 `drill_report.rpt` → `GERBER_JOBFILE_WRITER` 生成 `.gbrjob`。
- `pasteDxfExport` / `dxfImpl`：钢网 DXF。

### 3.4 kicad-cli 定位与 DRC `kikit/kicad_cli.py`、`kikit/drc.py`
- `findKicadCli()`（`kicad_cli.py:96`）：先看 `KICAD_CLI` 环境变量 → PATH 中版本与 `pcbnew.GetBuildVersion()` 一致的 `kicad-cli` → 从 `pcbnew` 模块路径推断同安装目录；`_matchesPcbnew` 用 `kicad-cli version` 比对；找不到抛 `KicadCliNotFound`（错误信息里给出 Windows 路径示例）。
- `_runCliDrc`（`drc.py:232`）：`kicad-cli pcb drc --format json --output <tmp> --units mm --severity-all --exit-code-violations [--all-track-errors] [--schematic-parity]`，退出码 0/5 视为正常。
- `DrcReport`（drc/unconnected/footprint 三类）；`pruneExclusions` 用 UUID 集合过滤项目中的 DRC 排除项；`_readExclusionsFromProjectFile` 读 `.kicad_pro` 的 `board.design_settings.drc_exclusions`。
- `_ensureSchematic`：缺 `.kicad_sch` 时 parity 会被跳过；`_parityTested` 统计输出中纯数字行数 >=3 判断 parity 是否真的执行。
- `runImpl(...)` 汇总为可读文本报告。

### 3.5 制板交付包 `kikit/fab/`
- `fab_ui.py`：`fabCommand` 装饰器统一 `--drc/--no-drc`、`--nametemplate`、`--debug`；子命令 `jlcpcb`、`pcbway`、`oshpark`、`neodenyy1`、`openpnp`；`jlcpcb` 选项含 `--assembly`、`--schematic`、`--ignore`、`--field`（默认 LCSC）、`--corrections`、`--correctionpatterns`、`--missingError/--missingWarn`、`--autoname`。
- `fab/common.py`：
  - `extractComponents(filename)`（按后缀分派 `eeschema_v6` / `eeschema`）；
  - `ensurePassingDrc(board)`：级别 error，失败 `sys.exit(1)`；
  - `collectPosData(board, correctionFields, posFilter, footprintX, footprintY, bom, correctionFile, orientationHandling)`：生成 `(ref,x,y,side,rot)`，支持 BOM 字段 `X;Y;ROT` 补偿与 CSV 正则补偿（`readCorrectionPatterns`/`applyCorrectionPattern`）；
  - `footprintPosition`/`footprintOrientation`：底层 `MirrorBottom` 时 Y 取反、角度 `180-rot`；
  - `posDataToFile`：表头 `Designator,Mid X,Mid Y,Layer,Rotation`（2 位小数）；
  - `naturalComponentKey` 自然排序、`expandNameTemplate` 用 `kikitTextVars` 填 `{type}/{var}` 模板、`parseCompensation`。
- `fab/jlcpcb.py`：
  - `collectBom(components, lscsFields, ignore)`：跳过 `unit!=1`、`#PWR/#FL`、ignore、`JLCPCB_IGNORE`、`in_bom/on_board` 为假、DNP；按 `(Value,Footprint,LCSC)` 聚合；
  - `bomToCsv`：表头 `Comment,Designator,Footprint,LCSC`，每 100 个位号切一行（JLCPCB 上限 200）；
  - `exportJlcpcb(...)`：`LoadBoard` → 可选 DRC → `removeComponents(ignore)` → `gerberImpl` 到 `outputdir/gerber` → zip → 若 `--assembly`：要求 schematic，`extractComponents` → `collectBom` → `collectPosData`（用 `MirrorBottom`）→ BOM 只保留出现在 posData 的位号 → 缺 ordercode 时 warning 或 `sys.exit` → 写 pos/bom CSV。
- `fab/pcbway.py`：`collectSolderTypes`（存在非 SMD 焊盘即 thru-hole）；`collectBom` 按 description/footprint/manufacturer/partNumber/notes/solderType 聚合，footprint 回退 `"Footprint"`、description 回退 `"Value"`；`bomToCsv(bomData, filename, nBoards, types)` 表头 `Item #,Designator,Qty,Manufacturer,Mfg Part #,Description / Value,Footprint,Type,Your Instructions / Notes`，`Qty = len(refs)*nBoards`。
- `fab/oshpark.py`：`exportOSHPark` 去掉 CmtUser 层的 `plotPlanNoVCuts` + `exportSettingsOSHPark` + zip。

### 3.6 原理图提取 `kikit/eeschema_v6.py`、`kikit/project.py`
- 手写 S-expr 解析（`kikit/sexpr.py:parseSexprF`）；dataclass `Symbol`(uuid,path,unit,lib_id,in_bom,on_board,dnp,properties) 与 `SymbolInstance`；`collectSymbols(filename, path=None)` 递归爬子 sheet（`Sheet file`/`Sheetfile` 属性）；`extractComponents(filename)` 用 instances 覆盖 symbol 的 Reference/Value/Footprint/unit。
- 注：`extractSymbol` 中存在重复的 `elif key == "lib_id"` 死分支，unit 实际依赖 instance。
- `KiCADProject(path)`（`kikit/project.py`）：解析 `.kicad_pro`/`.kicad_pcb`/目录；`board` 属性调用 `pcbnew.LoadBoard`；`textVars` 读 `kicad_pro` 的 `text_variables`；`expandText`。
- `kikit/common.py:fakeKiCADGui()`：把 fd1/fd2 `dup2` 到 `/dev/null` 屏蔽 KiCAD/wx 噪声（保留原 stdout/stderr 对象）。

## 4. 关键算法/数据流（据代码）

1. **拼板流**：`panelize` CLI 解析选项 → 叠加 preset → 构造 `Panel` → `appendBoard`/`makeGrid` 复制单板（可选网表/位号重命名）→ `makeFrame`/`makeTabs`/`makeVCuts`/`makeMouseBites`/工艺边孔与基准点 → `apply(feature)` 处理铜填充/尺寸 → `Panel.save()` 两阶段写盘（先传播设计规则，再重载填铜写回）。
2. **制板导出流**：`gerberImpl` 逐层 `OpenPlotfile → PlotLayer`，钻孔用 `EXCELLON_WRITER`（map+报告），`GERBER_JOBFILE_WRITER` 输出 `.gbrjob`。
3. **JLC 装配流**：原理图 `eeschema_v6` 提取元件 → BOM 聚合/位号分桶 → 坐标 `collectPosData` 带旋转与底层镜像修正 + 补偿文件 → 与 Gerber zip 一起落盘；缺 LCSC 号按开关报错或告警。
4. **DRC 流**：`kicad-cli pcb drc --format json` → 解析三类结果 → 用工程内 UUID 排除项过滤 → 生成文本报告；可选 `--schematic-parity` 校验原理图一致性。
5. **几何**：`substrate.py` 用 shapely 做布尔与偏移，结果序列化成 `Edge.Cuts` 图形；邮票孔/VCut 均在该几何上求交与插值。

## 5. 对工作台的可吸收点

- **适配器层**：`kicad_cli.py:findKicadCli` 的“环境变量 → PATH → 与 pcbnew 版本一致 → 安装目录推断”定位链，以及 `kicad-cli` 与 Python 模块版本对齐校验，可直接改成 easyeda CLI / 外部 EDA 工具的探测适配器；`fakeKiCADGui()` 的 fd 重定向思路可借鉴到子进程噪声隔离。
- **工具层**：`Panel` 的“数据模型 + 特性钩子（`panel_features/`、`HookPlugin` 阶段回调）”适合作为工作台拼板/面板工具的插件化骨架；`panelize_ui.py` 的 preset 叠加设计可映射为“方案契约 → 可复用参数预设”。
- **技能层**：`fab/` 各厂商的 BOM 规则（位号分桶 100/行、跳过 PWR/FL、DNP 排除、缺料策略 `--missingError/--missingWarn`）是现成的“制板规则知识”；`docs/` 中的 CLI 用法可直接转成技能文档。
- **方案契约与审批**：`fabCommand` 的 `--drc` 强制门（`ensurePassingDrc` 失败即 `sys.exit(1)`）与 `--missingError` 可映射为工作台的“导出前硬闸门 + 缺料审批策略”；建议把“DRC 未通过禁止出制板包”写成方案契约中的必过项。
- **制板交付包**：`jlcpcb.py` 的目录结构（`gerber/` + zip + pos CSV + BOM CSV + `.gbrjob` + 钻孔报告）与 `posDataToFile` 固定表头、`bomToCsv` 位号分桶规则可直接作为交付包规范模板；`pcbway.py` 的 `Qty = 位号数 × 板数` 与 solderType 汇总可用于多厂商交付。

## 6. 可直接复用的代码或思路（许可证兼容性）

- KiKit 为 **MIT**，与工作台（若同为 MIT/宽松许可）兼容，可复用代码但需保留版权与许可声明，并注明改动。
- 可优先参考/移植（注意其运行依赖 `pcbnew`、`shapely`，工作台若走标准库+CLI 路线需改为调用外部 `kicad-cli` 或等价命令）：
  - `kicad_cli.py:findKicadCli` 的探测与版本比对逻辑；
  - `drc.py` 的 CLI DRC 调用参数、退出码判定与 `pruneExclusions` UUID 过滤；
  - `fab/jlcpcb.py` 的 BOM 分桶、位号过滤与坐标补偿（`collectPosData`、`applyCorrectionPattern`）；
  - `panelize.py:makeMouseBites/makeVCuts` 的几何算法思路（依赖 shapely，纯标准库需重写几何）。
- 纯 Python 的 S-expr 解析（`sexpr.py`）与 `eeschema_v6.py` 的符号提取不依赖 KiCad 也能参考，适合作为工作台读取原理图/元件清单的解析器蓝本。

## 7. 风险与局限

- **强依赖 KiCad**：`pcbnew` Python 模块与 `kicad-cli` 必须同版本安装；工作台若只依赖标准库/CLI，需隔离这一层。
- **版本敏感**：`kicad-cli` 参数随 KiCad 版本变化（如 `--refill-zones` 在 KiCad 10 才出现，代码中已有探测）；`export.py` 直接调用 `PLOT_CONTROLLER` 等 C++ 绑定，升级 KiCad 易失效。
- **依赖较重**：`shapely`、`numpy`、`solidpython` 对“标准库 + Windows exe”路线是额外打包负担。
- **未发现**：未发现自动布线功能；未发现图形界面（仅 CLI + KiCad 动作插件）。
- **潜在缺陷**：`eeschema_v6.py` 的重复 `elif` 分支；部分导出流程对缺失原理图直接 `sys.exit`，在嵌入工作台时需改为结构化错误返回。
- **测试覆盖**：`test/` 目录存在但本次未逐一核对覆盖面。

## 8. 对工作台的整体结论

KiKit 的价值集中在“**可复现的制板交付包**”和“**拼板几何 + 厂商规则**”两块，其 CLI 定位、DRC 硬闸门、BOM/坐标规则是最容易直接吸收的部分；拼板核心与 KiCad C++ 绑定较深，若工作台不依赖 pcbnew，宜只借鉴规则与数据流，而非直接调用 `Panel`。

## 9. 实际读过的文件清单

- `setup.py`、`LICENCE`
- `kikit/ui.py`、`kikit/export.py`、`kikit/kicad_cli.py`、`kikit/drc.py`
- `kikit/fab_ui.py`、`kikit/fab/common.py`、`kikit/fab/jlcpcb.py`、`kikit/fab/pcbway.py`、`kikit/fab/oshpark.py`
- `kikit/eeschema_v6.py`、`kikit/project.py`、`kikit/common.py`、`kikit/plugin.py`
- `kikit/panelize.py`（关键函数段）、`kikit/panelize_ui.py`
- 目录结构：`kikit/`、`docs/`、`test/`、`scripts/`、`pcm/`（仅列目录）
