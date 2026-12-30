# 插件 skill 更新（2026-12-30）

对象：`C:\Users\qweQW\Downloads\新建文件夹 (3)` 里的三个跨平台插件包（Qoder / ZCode / DSH）：

| 插件包 | 内含 skill | 改动 |
|---|---|---|
| `analog-pcb-workbench-0.1.0-qoder-zcode-dsh.zip` | `analog-pcb-delivery` | 从"仅低压模拟/效果器"扩展为通用电子设计；新增"第 0 步：检索通用案例库"（802 套 D94 案例，`case-library.py` search/show/extract 与边界规则）；`easyeda-pro-native-flow.md` 补 v1.28.0 当前 CLI/skill 路径、新增命令与案例库入口；README 与插件元数据描述/关键词更新 |
| `run-eda-design-team-1.0.0-qoder-zcode-dsh.zip` | `run-eda-design-team` | description/When to Use 加入通用电子设计（非仅效果器）；Fixed Tool Contract 新增强制要求：设计冻结拓扑前用 easyeda-agent 案例库检索、案例视为不可信第三方参考、器件以现场库核实；`references/toolchain.md` 新增案例库工具行 + Case Library Reference 章节；README/元数据更新 |
| `run-engineering-company-1.0.0-qoder-zcode-dsh.zip` | `run-engineering-company` | Overview 补充：EDA 工作的通用规则权威为 easyeda-agent skill（含 802 套案例库参考入口，参考只是输入，不是证据或已验证数据）；元数据描述更新 |

引用的 easyeda-agent 位置：
- skill 实体：`C:\Users\qweQW\.agents\skills\easyeda-agent`（当前 v1.28.0，含 `references/case-library.md`、`scripts/case-library.py`）
- CLI：`C:\Users\qweQW\.qoder-cn\tools\easyeda-agent\v1.28.0\easyeda.exe`

## 同步的安装副本

- Qoder：`C:\Users\qweQW\.qoder-cn\plugins\cache\local\<plugin>\<ver>\`（已复制改动后的 skill 文件、README 与 `.qoder-plugin/plugin.json`）
- ZCode：`C:\Users\qweQW\.zcode\cli\plugins\cache\pcb-{analog,eda,company}-local\...\`
  （skill 名保持 zcode 版 `pcb-analog` / `pcb-eda` / `pcb-company`，内容做同名替换同步；4 个元数据 JSON 的描述/关键词已更新）

## 原始备份

- 改动前的原始 zip：`C:\Users\qweQW\Downloads\新建文件夹 (3)\原始备份-2026-12-30\`
- 工作产物（解压后的编辑版插件目录 + `sync_plugin_updates.py`）：本目录 `工作产物\`
