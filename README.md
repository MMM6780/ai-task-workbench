# easyeda-agent 升级备份（v1.21.0 → v1.28.0，2026-12-29）

本目录是 easyeda-agent CLI / skill / MCP 升级与案例库增强的工作产物备份。

## AI 协作手册、购物助手与工具

**[按六类浏览全部成果](REUSABLE.md)**　[精准用词手册](prompt-guide/README.md)　[下载 31 页 PDF](prompt-guide/guide.pdf?raw=true)　[离线检索与复制版](prompt-guide/guide.zip?raw=true)

[精准提示词翻译器](skills/precise-prompt/README.md) · [免安装提示词](skills/precise-prompt/PROMPT.md) · [下载独立技能包](skills/precise-prompt.zip?raw=true) · [Windows 翻译按钮](skills/precise-prompt/windows/README.md) · [下载按钮源码包](skills/precise-prompt-windows.zip?raw=true)

**[复制提示词，免安装使用](skills/README.md)** · [下载七项常用技能](skills/shopping-skills.zip?raw=true) · [下载合单采购台](shopping-desk/shopping-desk.zip?raw=true)

**[全部技能目录与来源](skills/CATALOG.md)** · [下载技能合集（含可选扩展）](skills/all-skills.zip?raw=true) · [中文消息助手](skills/chat-ime/README.md)

- 先用 [产品选型与兼容性验证](skills/product-selector/SKILL.md) 选型号。找二手时用 [闲鱼选购与核价](skills/xianyu-scout/SKILL.md) 比较实物和验货条件。
- 用 [采购清单与合并结算](skills/shopping-cart/SKILL.md) 生成四列清单，导入[合单采购台](shopping-desk/README.md)。京东、淘宝和天猫、拼多多、闲鱼按各自支持的方式处理。最终在官方平台核对并付款。
- 用[任务复盘与技能更新](skills/README.md#任务复盘与技能更新)将验收结果留在本地。后续遇到同类工作时先读经验，有新证据就修正。
- 用[技能与平台搭建模板](templates/README.md) 将其他工作流程做成技能、本地平台或两者的组合。无需下载整个仓库。
- 也可单独使用 [Windows 悬停关键词](hover-keyword/README.md)、[4K 信号检查](display-check/README.md)和[公开归档清单](templates/PUBLISHING.md)。

## 内容

| 路径 | 说明 |
|---|---|
| `backup/easyeda-agent-v1.21.0/` | 升级前的原始 skill 文件（v1.21.0，192 文件） |
| `custom-backup/easyeda-agent-v1.28.0-custom/` | **当前生效的定制版 skill 完整副本**（v1.28.0 + 案例库增强） |
| `v128-skill/easyeda-agent/` | 上游 v1.28.0 skill 原始解压（未定制） |
| `v128-assets/` | v1.28.0 release 资产：CLI exe、skills.tar.gz、checksums.txt、connector .eext、install.ps1 |
| `v128-mcp/` | v1.28.0 MCP 适配器源码（package.json / package-lock.json / src/core.mjs / src/server.mjs） |
| `scan_cases.py` | 案例库扫描脚本（早期工作版；skill 内已整理为 `scripts/case-library-scan.py`） |
| `cases-catalog.json` | 802 套案例离线索引（与 skill 内 `library/cases/catalog.json` 一致） |
| `cases-catalog-rescan.json` | 重扫复现校验用，与上面内容一致 |
| `v121-skill/` | 空目录（占位） |

## 当前安装状态（2026-12-29）

- CLI/daemon：`C:\Users\qweQW\.qoder-cn\tools\easyeda-agent\v1.28.0\easyeda.exe`（v1.21.0 目录保留作回滚）
- MCP 适配器：`...\v1.28.0\mcp\src\server.mjs`；`.qoder-cn\settings.json` 与 `.zcode\cli\config.json` 已指向它并设置 `EASYEDA_BIN`
- Skill 实体：`C:\Users\qweQW\.agents\skills\easyeda-agent`
  - `~\.qoder-cn\skills\easyeda-agent` → junction 指向它
  - `~\.zcode\skills\easyeda-agent` → 原符号链接指向 `.qoder-cn` 路径
- 连接器：`...\v1.28.0\easyeda-agent-connector.eext` 已下载校验；**需在 EasyEDA Pro 手动导入**（1.21.0 与 1.28.0 主次版本不一致）

## 恢复方法

1. 从 `custom-backup/easyeda-agent-v1.28.0-custom/` 覆盖复制到 `C:\Users\qweQW\.agents\skills\easyeda-agent\`。
2. 确认 junction/符号链接仍指向它：`easyeda.exe skill status --json` 应显示 version 1.28.0。
3. 如 CLI 被回滚：把 `v128-assets/easyeda_windows_amd64.exe` 复制为 `...\v1.28.0\easyeda.exe`（sha256 见 `v128-assets/checksums.txt`）。
4. 如 MCP 异常：把 `v128-mcp/package.json`、`package-lock.json`、`src/*.mjs` 复制到 `...\v1.28.0\mcp\`，node_modules 可从 v1.21.0 的 `mcp\node_modules` 复制（依赖版本一致）。
5. 案例库索引可重新生成：
   `python "C:\Users\qweQW\.agents\skills\easyeda-agent\scripts\case-library-scan.py" "<D94源目录>" "C:\Users\qweQW\.agents\skills\easyeda-agent\library\cases\catalog.json"`
   （D94 源目录现位于 `C:\Users\qweQW\Downloads\新建文件夹 (3)\D94-电子设计电路图 800套 PCB单片机案例 电子技术应用论文设计图纸G32`，未包含在本备份内；目录再移动后重跑扫描脚本即可。）

> 注：2026-12-30 本备份内容已平铺到 `工作台项目` 顶层（原 `easyeda-agent-升级备份-2026-12-29/` 子目录已合并）。D94 案例库已移至 `Downloads\新建文件夹 (3)\`，各处 catalog 与文档已同步更新。

## 定制版附加文件（相对上游 v1.28.0）

- `references/case-library.md`
- `scripts/case-library.py`
- `scripts/case-library-scan.py`
- `library/cases/catalog.json`
- `library/cases/README.md`
- `SKILL.md`（已修改 description、开头适用范围、边界规则、任务路由表、维护段）
