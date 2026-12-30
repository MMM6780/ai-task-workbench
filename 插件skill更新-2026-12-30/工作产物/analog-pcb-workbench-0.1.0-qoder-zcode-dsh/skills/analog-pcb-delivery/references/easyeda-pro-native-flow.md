# 嘉立创 EDA 专业版原生流程（MCP / 类型化动作）

这份参考来自 DUALSHIFT 双生压缩器在 EasyEDA Pro 4.1.105 + easyeda-agent 1.21.0 上从 W0 到 W12 的真实交付。它只讲可复用的操作规律，不包含那个项目的 UUID、坐标或固定数值。
本机当前 easyeda-agent 已升级至 **v1.28.0**（CLI：`C:\Users\qweQW\.qoder-cn\tools\easyeda-agent\v1.28.0\easyeda.exe`；skill：`C:\Users\qweQW\.agents\skills\easyeda-agent`）。v1.28.0 相对 1.21.0 新增 `pcb dfm`、`pcb fanout`、`pcb route-diagnose`、`pcb silk-list`、`pcb tidy`、`pcb via-modify`、`sch net-audit` 等命令，以当前 `--help` / `easyeda actions` 为准；上述经验来自 1.21.0，落到 1.28.0 前先用现场帮助核对命令名与参数。

## 先定边界

- 有已连接的 EDA MCP / easyeda-agent / lceda-pro 时，用类型化动作、CLI 和读取接口做原生设计与检查；不要用电脑屏幕自动化去点界面。
- 设计前可先离线检索 easyeda-agent 内置通用案例库（802 套）：`python "C:\Users\qweQW\.agents\skills\easyeda-agent\scripts\case-library.py" search <关键词>`；案例只作参考，不执行包内程序，器件引脚/封装以现场库核实（规则见 `C:\Users\qweQW\.agents\skills\easyeda-agent\references\case-library.md`）。
- 没连接、连接器断开或身份读不到时，停下来说明实际情况和恢复步骤，不要猜“应该写进去了”。连接后再重新解析项目、文档和窗口身份，再继续。
- 原生权威始终是 EasyEDA Pro；KiCad 导出只做兼容和独立复核。
- 所有“通过”必须有新读回或真实检查输出；`ok:true`、命令退出 0、自动保存都不算保存成功。

## 每次写入的固定闭环

`确认身份 → 类型化动作 → 立刻新读回 → 保存 → 重载 → 再新读回 → 原生 DRC`

- 工具调用可能把真实 JSON 加上日志前后缀，或把结果放在 `result` / `result.nativeResult` 下；先用 `normalize_native_drc.py` 归一化，不要用正则猜。
- 读回要核对项目/文档身份、器件位号、网络名、几何数量、文字包围盒和规则结果，不是只看动作返回。
- 后台常驻进程要脱离当前调用启动，避免工具超时；daemon 重启、窗口 ID 变化、连接器掉线后，重新读状态。
- 不要一次提交大批改动；先批量读，小批写，每批后新读回。

## 原理图阶段

- 冻结网表是唯一真相；页面、连接、BOM、文档都从它派生，旧的 `PLANNED_COMPONENTS`、`MOVED_REFS`、旧器件清单要退役。
- 每个实体引脚都要有归属；未知不等于 NC，NC 单独记录并核对。
- 10 单位引脚间距下，标签框容易压到相邻引脚；左区锚点要抬回边界内，标记框要避开器件。应用/修复后重新读标签和连接。
- 自由文本标题和图纸框（如 `Drawing-Symbol_A4`）标题栏是两个对象。修标题用类型化标题栏动作，例如 `modifySchematicPageTitleBlock(..., {Name:{showTitle:false, showValue:true, value:"<中文>"}})`，然后逐页保存 → 重载 → 新读回。
- `schematic.check {allPages:true}` 可能返回 `INTERNAL_ERROR (Check pin API did not return an array)`。改逐页严格原生 DRC 兜底；报告里如实写工具报错，不能把报错的全页检查写成通过。
- `schematic.export.image` 可能卡死并报 `DISPATCH_FAILED` / 上下文超时。用文档重载清掉当前文档状态，再走 CLI 兜底（如 `easyeda sch export-image --format pdf --scope page --page <uuid>`），最后检查新导出的 PDF 文本。

## PCB 阶段

- 先规划回流路径，再追密度。铺铜生成成功不等于连成一片：DUALSHIFT 曾出现孤立铜块和悬空器件，靠连通图审计和分批救援才恢复；新项目要主动审计铺铜连通性。
- 布线顺序：长接口网络 → 电源 → 局部/短网络。失败时找具体阻塞网络或铜障碍，不要盲目加密网格。
- 布线器的物理模型必须匹配实测几何。v1 的过孔/间隙尺寸不对，近距跳线全失败；v2 按实际焊盘、过孔、钻孔障碍校验计划线段和过孔后才应用。
- 迭代真原生 DRC 到 0，再确认飞线 = 0；记录移动过的器件和规则来源。布通不等于 DFM，更不等于量产。

## 丝印与 DFM

丝印属于功能正确性。DUALSHIFT 因用户发现电容正负极和电阻/功放位置不清，补全了整套标注：

- 全部位号可见；电容极性（`+`/`-`）、芯片 1 脚点、二极管阴极 `K`、9V DC 中心负极、TRUE BYPASS、测试点功能名、MLCC 耐压/降额说明。
- 尺寸以现场读回包围盒为准，不要用字号乘系数估算（实际字形约 0.72×，与 0.62× 估算不符；不同焊盘/字符串尺寸也会不同）。
- 焊盘 AABB 在 90°/270° 旋转时必须交换宽高，否则出现假重叠（DUALSHIFT 曾出现 3 对假重叠）。
- 硬门槛与规划目标分开：案例硬门槛丝印到焊盘/文字 0.15 mm（5.906 mil），规划目标 0.20/0.25 mm；板边审计硬值 0.60 mm（23.6 mil），规划 0.30 mm。两者之间（案例 36 对，0.161–0.25 mm）要作为偏差记录，不能算硬失败，也不能悄悄抹掉。
- 分别报告全局最小间距、位号类最小间距、最小板边距离及对应对象；QA 要能复算（案例：全局 6.339 mil 是 `K (near R61)`↔R61.1，位号最小 6.549 mil 是 `J1`↔`J1.b`，板边最小 28.929 mil 是 `K (near D8)`）。
- 每次移动后：保存 → 重载 → 新读包围盒 → 重新审计。偏差要写残余风险和关闭条件；用户决定不改板后，不要偷偷再动丝印。

## BOM 与派生文件

- 插件最新原生 BOM 可能是 UTF-16LE + TAB，含空 `Value` 列，一行多个位号。检查展开后的位号总数、数量一致、Supplier Part 覆盖、重复位号，以及和 PCB dump 的 MPN 逐项一致；用 `audit_native_bom.py`。
- 生成 BOM 和文档前，退役旧器件清单（案例旧 123 项列表里还有过期位号和值，而最终是 136 个器件）。
- 任何源文本或标题修正后，重导全部派生文件（7 页 PDF、原生工程归档、预览、Gerber/装配等），重新算哈希；旧文件哈希自动作废。
- 中文标题是否正常要看实际 PDF/归档文本和渲染效果；自由文本标题正常不代表标题栏正常，实时视图正常也不代表导出是最新的。
- 用 `audit_export_text.py` 检查预期中文标题、乱码正则和替换字符 `U+FFFD`。

## 独立 QA 与交付

- 独立 QA 要重新计算所有头条数字（最小间距、数量、哈希），搜索过时句子；案例 QA 抓出了 6.549 与 6.339 的混用和旧表述。发现假声明立刻修证据文件并复跑 QA，不改 QA 自己的结论文件。
- 发布清单绑定 ZIP 路径、字节数、SHA-256、成员数、内层清单和全部检查项；用 `audit_delivery_bundle.py` 验证源目录、ZIP CRC、内层清单、逐字节一致和 Downloads 副本哈希。
- 新版本交付到 Downloads 后，先确认新副本哈希，再删掉自己之前放的同一交付旧版本；不要动无关文件。

## 常用命令示例

```bash
python "<插件目录>/scripts/normalize_native_drc.py" "drc.json" --output "drc_norm.json"
python "<插件目录>/scripts/audit_native_bom.py" "BOM.csv" --pcb-dump "pcb_dump.json" --expect-component-count 136 --output "BOM审计.json"
python "<插件目录>/scripts/audit_silkscreen_geometry.py" --pcb-dump "pcb_dump.json" --silk "silk_live.json" --output "丝印审计.json"
python "<插件目录>/scripts/audit_export_text.py" --pdf "01.pdf" "02.pdf" --expect-map "export_expect.json" --output "导出文本审计.json"
python "<插件目录>/scripts/audit_delivery_bundle.py" --source "交付目录" --archive "release.zip" --copy "<Downloads>/release.zip" --release-manifest "发布清单.json" --output "交付审计.json"
```

示例里的 `136` 和目标数量只是演示，换成项目真值。所有审计失败返回非 0；失败时先查真实原因，不要放宽阈值。
