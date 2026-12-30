# 模拟电路 PCB 交付工作台

一个面向低压模拟电路、吉他效果器和**通用电子设计**（单片机、电源、通信、传感器、创客硬件等，不限于效果器）的跨平台插件（Qoder / ZCode / DeepSeek Harness）。它把“我想做什么”推进为可复核的电路数据、PCB、普通电阻洞洞板、面板接线、检查报告和交付包；在用户已连接 EasyEDA Pro MCP / easyeda-agent 时，也按原生类型化流程完成设计、审计和发布核验，开工前可离线检索 easyeda-agent 内置的 802 套通用电子设计案例库作参考。

## 核心能力

| 用户触发 | 工作流产物 |
| --- | --- |
| 设计效果器/低压模拟或通用电子 PCB | 需求边界、案例库参考检索、架构比较、关键计算、器件与网络表 |
| 绘制贴片 PCB 并布线 | 可重复生成的 KiCad 源文件，或 EasyEDA Pro 原生类型化写入、重载读回和原生 DRC |
| 制作普通电阻洞洞板 | 元件布局、BOM、逐脚接线表、装配说明 |
| 制作面板和外壳接口 | 板框与安装孔参考、面板脚位映射、轴孔待确认项 |
| 检查并打包现有设计 | 原生 DRC/BOM/丝印/导出文本/交付包审计、静态几何/连通性报告、CRC/SHA-256 校验 |
| 领券与下单前检查 | 锁定券参数、真实下单页核验闸门；未验证或未授权绝不下单付款 |

## 设计边界

- 只做一个端到端 Skill：`analog-pcb-delivery`。
- 不做前端、MCP App、Hook、Subagent 或外部 Connector。
- 不直接操作电脑桌面画布；用户已配置并连通 EasyEDA Pro MCP / easyeda-agent / lceda-pro 时，用类型化动作做原生设计并每次保存 → 重载 → 新读回；未连接或身份不明时停下来说明恢复步骤，不猜 EDA 状态，只生成文件并给准确交接步骤。
- 不把独立静态检查称为 ERC/DRC，不把布线完成称为 DFM 通过或量产就绪，不把工具报错或旧导出当通过。
- 不编造器件参数、厂商模型、板厂能力、优惠券规则、认证或实测结果。
- 近似计算和 SPICE 仿真必须与实物测量分开标注。
- 优惠券/免费券只认真实下单页的抵扣与应付金额；无法核验或券不可用则停止并报告。未明确授权不提交订单、不付款、不上传。

## 安装后的使用方式

在聊天输入框输入 `/`，选择 **模拟电路 PCB 交付工作台**，或直接描述明确任务。示例：

```text
/analog-pcb-delivery 我想做一块现代 JPOP 过载效果器，单 9V 供电，要有触弦空气感。请完成电路优化、贴片 PCB、普通电阻洞洞板、面板接线和交付资料。
```

```text
/analog-pcb-delivery 这是我现有的 KiCad PCB，请做独立静态几何和连通性检查，修复布线，再生成完整交付包。
```

Skill 会先读取项目现状；资料已足够时不会重复提问。缺少供电、接口、机械尺寸或交付范围等关键信息时，一次只问最影响方案的问题。

## 跨平台安装

本 ZIP 保留完整 Qoder 插件内容，并额外包含 ZCode 清单、ZCode 本地市场元数据和 DeepSeek Harness 原生 bundle。先解压，再按目标平台选择一种方式。

### Qoder

直接导入本 ZIP，或在 Qoder 的扩展管理中选择本地插件 ZIP。安装后启用 `analog-pcb-workbench`。

### ZCode

1. 解压本 ZIP。
2. 在 ZCode 插件市场中选择“添加本地市场”。
3. 选择包含 `marketplace.json` 的解压目录。
4. 安装 `analog-pcb-workbench`。

### DeepSeek Harness

需要 Node.js 和已配置的 DeepSeek Harness。进入解压后的插件根目录，执行：

```bash
dsh plugin --profile <配置名> add .
```

首次使用会自动创建该 profile；之后用 `dsh --profile <配置名>` 启动。

该目录包含 `package.json`、`cordis.patch.yml` 和 `index.js`，DSH 会通过 Skill provider 注册 `analog-pcb-delivery`，同时保留 `references/`、`scripts/` 等支撑文件。

本插件的审计脚本位于插件根目录的 `scripts/`，因此 DeepSeek Harness 请使用上面的原生 bundle 方式安装，不要只复制 Skill 目录，否则会缺少脚本。

## 默认交付物

```text
project/
├── design.json                  # 电路与器件的唯一数据源
├── generate_*.py                # 可重复生成的原理图/PCB/洞洞板脚本
├── *.kicad_pcb / *.sch           # EDA 源文件
├── 网络表.csv / BOM.csv
├── 洞洞板_布局.png / 洞洞板_接线表.csv
├── 面板接线表.csv / 面板机械参考.png
├── PCB静态检查.json / PCB静态检查.txt
├── 使用说明.txt / 验证计划.txt
└── 完整设计包.zip / 交付校验清单.txt
```

只生成项目真正需要的文件。原理图、PCB、预览图、报告和 ZIP 必须来自同一份设计数据，避免多处手工修改后互相矛盾。

## 内置工具

### PCB 独立静态检查

```bash
python "<插件目录>/scripts/pcb_layout.py" "project/board.kicad_pcb" --strict --json "project/PCB静态检查.json"
```

检查焊盘重叠与间距、庭院重叠、板边净空、环形圈、线宽、走线/过孔间距、安装孔净空和网络连通。支持 `module` 与 `footprint` 节点，但只覆盖脚本实际实现的几何模型；圆弧、复杂焊盘和现代 KiCad 全部特性仍需原生 DRC 兜底。

### 项目交付打包

```bash
python "<插件目录>/scripts/package_delivery.py" "project" "输出/完整设计包.zip" "输出/交付校验清单.txt" --root-name "project-delivery"
```

自动排除隐藏文件、版本库、缓存和依赖目录，拒绝符号链接，生成 CRC/SHA-256 校验清单。不会删除源文件，也不会上传或下单。

### 原生 EDA 与交付审计工具

以下五个脚本来自 DUALSHIFT 双生压缩器真实交付，不绑定特定工程路径或元件：

```bash
python "<插件目录>/scripts/normalize_native_drc.py" "drc.json" --output "drc_norm.json"
python "<插件目录>/scripts/audit_native_bom.py" "BOM.csv" --pcb-dump "pcb_dump.json" --expect-component-count 136 --output "BOM审计.json"
python "<插件目录>/scripts/audit_silkscreen_geometry.py" --pcb-dump "pcb_dump.json" --silk "silk_live.json" --output "丝印审计.json"
python "<插件目录>/scripts/audit_export_text.py" --pdf "a.pdf" --expect-map "export_expect.json" --output "导出文本审计.json"
python "<插件目录>/scripts/audit_delivery_bundle.py" --source "交付目录" --archive "release.zip" --copy "<Downloads>/release.zip" --release-manifest "发布清单.json" --output "交付审计.json"
```

- `normalize_native_drc.py`：处理日志前后缀、嵌套 `nativeResult`、原始坐标缩放和工具报错；报错不算通过。
- `audit_native_bom.py`：UTF-16/TAB/逗号解码、分组位号展开、数量、Supplier Part 覆盖、重复位号、与 PCB dump 的 MPN 逐项一致。
- `audit_silkscreen_geometry.py`：现场读回包围盒、旋转焊盘宽高交换、同面焊盘过滤、硬门槛与规划目标分离、板边距离；`--fail-on-target` 可把规划目标当失败。
- `audit_export_text.py`：从 PDF（需 PyMuPDF）或文本 JSON 检查预期中文/glob 标题、乱码正则和 `U+FFFD`。
- `audit_delivery_bundle.py`：校验源清单、ZIP 路径/CRC/无多余成员、内层清单与源逐字节一致、发布清单字段和副本 SHA-256。

全部脚本失败返回非 0，支持 `--root` 防路径越界、`--expect-*-sha256` 绑定输入、`--output` 独占创建防覆盖。

### 插件自身校验

```bash
python "<插件目录>/scripts/validate_plugin.py"
python -m unittest discover -s "<插件目录>/tests" -v
npm test --prefix "<插件目录>"
```

## 运行前提

- Python 3.10 或更高版本；静态检查、打包和多数原生审计脚本只使用标准库。
- `audit_export_text.py` 从 PDF 提取文本时需要 PyMuPDF（`pymupdf` 或 `fitz`）；只查文本 JSON 时不需要。
- 实际布线可选用 KiCad 或嘉立创 EDA 专业版；原生 MCP 流程使用用户已配置并连接的 easyeda-agent / lceda-pro。
- 其余 SPICE、PDF 和预览图按项目需要安装 ngspice、ReportLab、Matplotlib 等工具；缺少工具时如实降级，不伪造输出。
- 投产前需要目标板厂的层叠、最小线宽线距、孔径、装配和 DFM 规则；优惠券资格以真实下单页为准。
- 市电、大功率、电池安全、汽车、医疗等高风险项目必须由有资质的工程师复核。

## 质量门槛

1. 先验证网表和结构，再布线；冻结网表是唯一真相，过期规划表/旧器件清单必须退役；每次修改后重新生成报告。
2. 先查数据手册硬限制和控制律工作点；独立评审可以否决第一版拓扑；行为级仿真不是签核。
3. 每次原生写入后保存 → 重载 → 新读回；全页检查报错改逐页兜底并如实记录。
4. 布线失败时先定位阻塞网络和封闭铜障碍，不盲目加密网格或叠加重复铜；铺铜后审计回流连通和孤立铜块。
5. 丝印覆盖全部位号、极性、1 脚点、二极管阴极、电源极性、TRUE BYPASS、测试点功能名和 MLCC 说明；硬门槛 0 失败，偏差有记录和用户决定；用户不改板后不得偷偷移动。
6. 导出 PDF/归档文本必须检查中文标题和乱码；源修改后重导全部派生文件并换新哈希。
7. 最终 PCB、导入 ZIP 和交付 ZIP 中的 PCB 必须哈希一致；发布包、清单和 Downloads 副本逐字节一致。
8. 面板机械图缺少实物外壳尺寸时，只能标为参考图。
9. 真实优惠券/下单页未验证或券不可用时停止并报告；无明确授权不下单、不付款。
10. 最终报告必须列出已通过的检查、未完成的检查和绝对交付路径；QA 复算的数字与报告一致。

## 来源与合并说明

本插件以 JPOP Touch Air 效果器项目的实际工作成果为主：输入缓冲、动态音调控制、双层 SMD 布线、独立静态检查、普通电阻洞洞板、面板机械参考和完整交付包。

后续合并了 DUALSHIFT 双生压缩器完整交付（W0–W12）的教训：EasyEDA Pro 原生类型化闭环与掉线/身份处理、原生 DRC 兜底与工具报错、控制律/硬限制评审、冻结网表唯一真相、铺铜回流救援、丝印量化标准与偏差决策、UTF-16 BOM/导出文本审计、独立 QA 复算、发布包/副本一致性和真实优惠券下单闸门。详见 `skills/analog-pcb-delivery/references/easyeda-pro-native-flow.md` 与 `coupon-and-release-gate.md`。

参考合并了两个旧插件会话：

- `caaebc7d-b95c-4e0c-82bf-ec2b830f226e`：PCB 创新设计的需求、计算、图纸和 DFM 框架。
- `08ed8f5b-1045-4869-bc5a-bdc6c6c09c63`：嘉立创项目简报与“纯工具、不做前端”的边界。

旧插件的 MCP App、简报 Server 和重复 Skill 未纳入本插件；没有复制任何用户配置、凭证、缓存或机器专用路径。

## 管理或卸载

安装后打开 **Extensions → Installed**，可启用、停用或删除本插件。单独保留的源码目录和 ZIP 不会因卸载自动删除。
