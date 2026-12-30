# GitHub 及同类 EDA 项目吸收计划（2026-12-30）

> 定位：PCB 设计工作台。目标是把 GitHub 上成熟的开源 EDA 工具、AI-agent 工具链、技能与交付脚本"有用的全部吸收"，但不整仓照搬、不踩许可证红线。
> 许可证信息来自本次检索到的公开页面；动手前逐一核对仓库 LICENSE 原文。

---

## 0. 吸收原则（先说清楚"怎么抄"）

| 档位 | 许可 | 做法 |
|---|---|---|
| A 直接集成 | MIT / BSD / ISC | 作为依赖或脚本纳入，保留版权与许可声明 |
| B 只借思路 | Apache-2.0、GPL/AGPL 的代码 | 不复制代码，按能力重新实现，或通过独立进程调用 |
| C 外部调用 | AGPL / GPL 工具 | 不并入本仓库；用户自行安装，工作台用子进程调用（如 easyeda2kicad.py、FreeRouting） |

三条底线：不把 AGPL/GPL 代码拷进 MIT 项目；不引入 GUI 依赖（KiCad 只用 `kicad-cli` / `pcbnew` 无界面能力）；不声称"已支持"未跑通的工具。

---

## 1. 候选项目清单

| 项目 | 许可（检索值） | 有用的能力 | 吸收方式 | 用在工作台哪一层 |
|---|---|---|---|---|
| [kicad-tools](https://github.com/rjwalters/kicad-tools)（另有 fork [turian/kicad-tools](https://github.com/turian/kicad-tools)） | MIT | 给 AI agent 的 KiCad 解析/分析/修改工具，全部 JSON 输出，无需运行 KiCad；含 LLM 布局决策模块、JLCPCB 开放平台 API | A：直接作为外部 Python 工具调用 | EDA 适配器 / 工具层 |
| [KiKit](https://github.com/yaqwsx/KiKit) | MIT | KiCad 拼板、制板文件导出、自动化 | A：CLI 调用 | 交付工程师角色 |
| [KiCAD-MCP-Server](https://github.com/mixelpixx/KiCAD-MCP-Server) | MIT | DRC/ERC、导出 Gerber/钻孔/BOM/网表/PDF/SVG/STEP | B/C：先照其工具清单封装 CLI，不急着接 MCP | 工具层 |
| [TimurZJ/KiCAD-MCP](https://github.com/TimurZJ/KiCAD-MCP) | MIT | 65 个原理图工具、Freerouting 自动布线 | B：借工具分类与流程 | 工具层 |
| [bunnyf/pcb-mcp](https://github.com/bunnyf/pcb-mcp) | 待核实 | kicad-cli + pcbnew，DRC/ERC、导出、FreeRouting | C：远程/独立进程参考 | 工具层 |
| [atopile](https://github.com/atopile/atopile) | MIT（核心） | 硬件即代码：纯文本设计、校验、复用、版本控制 | B：作为可选输入格式，不先集成 | 方案层 |
| [SKiDL](https://github.com/devbisme/skidl) | 待核实 | Python 描述电路、自动生成网表 | B：网表契约与"积木"参考 | 方案层 |
| [tscircuit](https://github.com/tscircuit/tscircuit) | 待核实 | TypeScript/React 写 PCB | B：只借鉴组件化思路 | — |
| [easyeda2kicad.py](https://github.com/uPesy/easyeda2kicad.py) | AGPL-3.0 | LCSC/EasyEDA 元件转 KiCad 库 | C：独立安装、子进程调用，不拷代码 | 器件库工具 |
| [KiStack](https://github.com/American-Embedded/kistack) | 待核实 | 人工编写的 KiCad 技能：原理图、PCB 评审、器件/BOM、导出、Gerber 评审 | B：按结构重写为工作台 `skills/` | 技能层 |
| [CircuitAgent](https://github.com/mo9652962-ai/circuit-agent) | 待核实 | 把 LLM 输出约束在预验证电路积木 + Pydantic 网表契约，模型只选积木不画线 | B：直接借其设计哲学 | 方案审批 / 验证层 |
| 嘉立创 EDA 专业版 AI 自动化（EdaDesk） | 待核实 | EasyEDA Pro 原理图、布局布线、工程检查；CLI / Agent Skill / MCP | C：与现有 easyeda CLI 适配器对接 | EDA 适配器 |
| Altium/KiCad/EasyEDA MCP（560+ tools） | Apache-2.0 | 原理图、PCB、库、项目自动化、审查、渲染、自动布局、拼板 | B：只借工具清单与交互设计 | 工具层 |
| JLCPCB/制板包生成类工具（GitHub topic: gerber） | 逐个核实 | Gerber/BOM/CPL/IPC-2581/ODB++/STEP、按板厂 profile、DRC/ERC 规则、贴装评分、缝合过孔 | B：交付包结构与检查项 | 交付层 |

---

## 2. 落到工作台的具体接入点

1. **适配器**：新增 `kicad` 适配器（调用 `kicad-cli` / `pcbnew` / kicad-tools），与现有 `eda`（easyeda CLI）并列，Registry 按能力 `eda` 选提供方；提供方表增加 `adapter=kicad`。
2. **工具脚本**：把"解析工程、ERC/DRC、导出 BOM/网表/Gerber/钻孔/坐标/STEP"做成受控工具，放进 `tools/` 或 `skills/analog-pcb-delivery/scripts/`；EDA 角色的 `verify_args` 必须真正调用这些工具并把结果写回执行日志。
3. **技能目录**：吸收 KiStack 的结构（schematic / pcb-review / parts-bom / exports / gerber-review），按我们自己的模板重写 `SKILL.md`，角色 prompt 引用技能名；插件包里的 `analog-pcb-delivery` 脚本优先接入。
4. **方案契约**：借鉴 CircuitAgent——G2 方案审批只接受"预验证积木 + 结构化网表/BOM"，模型不直接生成走线；网表变化在审批页展示 diff。
5. **器件库**：easyeda2kicad 作为外部工具生成 KiCad 库；选型工程师必须现场核实封装/引脚，不得凭记忆编造。
6. **自动布线**：FreeRouting 作为 PCB 角色可选工具，布线后必须 DRC 复检并回读。
7. **MCP**：工作台暂无 MCP 客户端，短期不接；先把 MCP 工具清单映射为 CLI 脚本，后续再做独立 MCP server。

---

## 3. 分阶段计划

| 阶段 | 时间 | 内容 | 验收 |
|---|---|---|---|
| 0 盘点与许可清单 | 1 天 | 建 `docs/eda-projects.md`：仓库、许可、能力、调用方式、是否已实测 | 每个候选都有许可结论；AGPL/GPL 标 C 档 |
| 1 只读工具接入 | 2–3 天 | kicad-tools + kicad-cli：解析工程、ERC/DRC、导出 BOM/网表/Gerber；新增 `kicad` 适配器 | 对开源 KiCad 示例工程跑通只读命令，输出 JSON 落日志 |
| 2 技能化 | 3–5 天 | 吸收 KiStack 与插件包 `analog-pcb-delivery`；角色 prompt 引用技能；`verify_args` 真执行 | 写入后自动回读校验；危险动作被拒或需 G3 确认 |
| 3 方案契约化 | 1 周 | 预验证积木库 + JSON Schema 网表/BOM 契约；G2 审批展示 diff | 模型只输出积木选择与参数，越界被拒 |
| 4 制板交付包 | 1 周 | KiKit 拼板 + 板厂 profile（Gerber/钻孔/坐标/BOM/装配图/STEP）+ 交付清单 | 交付工程师一键出包，清单逐项对应验收标准 |
| 5 可选扩展 | 按需 | atopile/SKiDL 输入、FreeRouting 自动布线 + DRC 复检、MCP 封装 | 每项都有回读验证与许可记录 |

---

## 4. 风险与对策

- **许可证**：AGPL（easyeda2kicad）、GPL（FreeRouting 等）只做外部调用；Apache-2.0 只借思路；集成前在 `docs/eda-projects.md` 留证。
- **依赖膨胀**：KiCad/Java/Node 体积大，全部走"用户自装 + 检测 + 不可用则明确报错"，不打包进 exe。
- **模型不可信**：坚持"契约 + 工具验证 + 人工审批关"，任何"已生成"必须有回读证据。
- **不要一次全抄**：首批只做三个——kicad-tools（只读工具）、KiStack（技能结构）、easyeda2kicad/插件包脚本（器件库与交付脚本）；跑通后再扩。

---

## 5. 与文案计划的关系

文案改写（上一轮计划）先把产品语言统一到 PCB 设计；本计划在同一周内并行推进阶段 0–1，两者互不阻塞。所有新增工具与技能在文档里统一用 PCB 口径描述：任务=PCB 设计任务、团队=EDA 设计团队、产物=原理图/PCB/BOM/DRC 报告/制板交付包。
