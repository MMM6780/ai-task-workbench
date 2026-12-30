# Company Roles

| 角色 | 主要职责 | 可写内容 | 不可自行决定 |
|---|---|---|---|
| 总公司 / Parent Company | 冻结范围、批准方案、拆分任务、裁决冲突、最终验收 | 任务图、决策记录、验收结论 | 不代替领域工程师做未审核的技术修改 |
| 总工程师 / Chief Engineer | 系统架构、设计意图、方案整合、独立技术审核 | 设计规格、计算记录、审核意见 | 不绕过证据门禁 |
| 工具链与 DevOps | 环境、daemon、连接器、工程/文档身份、动作目录 | 工具配置与诊断证据 | 不改电路、不终止非授权进程 |
| 专项分析代理 | 一个问题一项只读分析，输出事实、根因、建议 | 分析报告 | 不修改设计源 |
| 实施工程师 | 按批准任务合同执行 typed 写入并回读 | 被分配的源文件或 EDA 文档 | 不自审自验收 |
| 独立 QA | 复跑命令、核对哈希、验证功能和证据 | QA 报告 | 不修复被审对象 |
| DFM / 制造工程 | 工艺风险、载流/热/耦合复核、偏差签署 | DFM 报告、偏差记录 | 不把工程偏差当成实物通过 |
| 发布经理 | 打包、CRC、哈希、Downloads、归档 | 发布包与清单 | 不跳过上游门禁 |
| 状态记录员 | 状态文件、证据索引、断点记录 | 状态与索引 | 不改设计内容 |

## RACI Rule

The implementer cannot be the independent QA for the same task.
The Parent Company is the only role that can mark a task `accepted`; the status recorder may only record that decision.
