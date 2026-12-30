# 更新日志（CHANGELOG）

本项目遵循语义化版本 `主.次.修订`；版本号唯一来源为 `workbench/__init__.py` 的 `__version__`。

## v1.1.1（未发布，工作区改动）— 规划读 spec、EDA 参数落库、目标工程守卫

### 修复
- **规划阶段读不到规格文档**：`_do_planning` / `_do_summarizing` 改从 `spec_json` 读需求（原先规划 prompt 只有任务标题）。
- **EDA 子任务参数丢失**：规划模型现在可为 `eda` 能力子任务输出 `eda_args`（去掉 `easyeda` 前缀的参数数组）与写入类动作必备的 `verify_args`；字段落库（迁移 `008_subtask_eda_args.sql`，`tasks.eda_args_json` / `tasks.verify_args_json`，user_version 8），G2 可通过 `POST/PATCH /api/tasks/{id}/subtasks` 编辑，`plan_json` 同步保留；planner 规则 token 上限 1600 → 4000。
- **写错工程风险**：执行器从任务描述解析目标工程名（`projects\<工程名>` 或 `*.eprj3/.eprj`），EDA 适配器执行前先 `easyeda health` 核对当前打开工程，不匹配/无窗口/无工程时阻断且不执行动作（「不是任务目标工程」不重试）。
- EDA 适配器可执行文件在 PATH 找不到时自动探测 `~/.qoder-cn/tools/easyeda-agent/*/easyeda.exe` 最大版本。

### 质量
- 新增 `tests/test_planning_eda_args.py`（7 项）；全量 203 项测试通过。
- 已知遗留：G2 子任务编辑表单尚未在 `index.html` 加 `eda_args/verify_args` 输入框（后端已支持）；连接器仍为 v1.21.0，需用户在 EasyEDA 图形界面手动导入 v1.28.0 `.eext`。

## v1.1.0（2026-12-30）— 数据目录 v2 与界面壳层（目录架构规划 Phase A/B/D）

### 新增
- **数据目录 v2 布局**：用户数据根改为 `config/ data/ secrets/ workspaces/ teams/ skills/ plugins/ artifacts/ logs/ backups/ cache/ runtime/ app-window/`；`workbench.db` 与 `master.key` 移入 `data/`，`port.txt` 等运行态移入 `runtime/`，版本化迁移 SQL 落到 `data/migrations/`。`config/layout.json` 记录 `layout_version=2`。
- **旧版平铺数据自动迁移**：启动检测到旧平铺文件（`workbench.db` / `master.key` / `port.txt`）时，先打包 `backups/pre-v0.2-<时间戳>.zip`，再迁移并建默认工作区；任一步失败回滚已移动文件并保留旧布局。
- **工作区（workspaces）**：`workspaces/<id>/` 含 `workspace.json` + `memory/ attachments/ plans/ tasks/ outputs/`；任务归属工作区（`tasks.workspace_id`，迁移 `007_workspace.sql`，`user_version = 7`）；新增 `/api/workspaces`、`/api/workspaces/select`、`/api/ui-state` 接口。
- **界面壳层与拆分**：`index.html` 拆为壳 + `css/app.css` + `js/app.js` + `js/api.js` + `js/ui.js`（原生 ES Module，免构建）；顶栏新增工作区切换/新建、全局搜索与命令面板（`Ctrl+K`）、运行状态、通知；浅色/暗色主题切换并持久化到 `config/ui-state.json`。
- **团队模板文件夹**：内置团队启动时导出为 `teams/<folder>/team.json` + `roles/<role-key>.md`；团队/角色增删改后自动同步投影；新增「导出文件夹」「从文件夹导入团队」（导入新建自定义团队，重名自动加后缀），接口 `GET /api/team-folders`、`POST /api/teams/{id}/export`、`POST /api/teams/import`。
- **技能与插件目录**：`skills/<name>/SKILL.md + scripts/ references/ assets/` 目录规范与增删查（`/api/skills`），插件清单读取 `plugins/installed.json`（`/api/plugins`）；界面新增「技能与插件」页（预留扩展，暂不接入执行链路）。

### 质量
- 新增 `tests/test_layout.py`（6 项）与 `tests/test_team_skills.py`（7 项）；全量 196 项测试通过。

## v1.0.0（2026-12-30）— Phase 4 发布就绪

### 新增
- **访问口令（可选登录保护）**：设置页可开启访问口令（4~32 位，PBKDF2-SHA256 20 万次迭代加盐存储，不落明文）；开启后除健康检查与登录接口外的全部接口都要求有效会话令牌（请求头 `X-Auth-Token`、Cookie `wb_token` 或查询参数 `token`，会话 12 小时过期）；界面显示登录遮罩；关闭口令需校验当前口令。
- **API 密钥轮换**：提供方密钥行新增「轮换」按钮（`POST /api/keys/{key_id}/rotate`），更换密钥并重置冷却与失败计数。
- **主密钥轮换**：设置页「轮换主密钥」（`POST /api/security/rotate-master`），重新加密全部已存 API 密钥，旧密文作废。
- **审计日志导出 CSV**：审计页新增「导出 CSV」（`GET /api/audit/export`，UTF-8 BOM，Excel 可直接打开）。
- **版本与更新检查**：设置页显示当前版本；可配置更新检查地址（`POST /api/settings/update`）并手动检查（`GET /api/version/check`，支持 JSON `{"version": "x.y.z", "notes": "..."}` 或纯文本首行；网络失败只提示不报错）。
- **应用图标**：`workbench/ui/icon.ico`（脚本 `scripts/make_icon.py` 生成），exe 与安装包共用。
- **发布脚本**：`scripts/release.ps1` 一键生成便携 zip、SHA256 校验和与文档；`scripts/installer.iss` 为 Inno Setup 安装包脚本（本机无 Inno Setup 时自动跳过）。
- **文档**：新增 `用户手册.md`、`管理员手册.md`、本 `CHANGELOG.md`。

### 修复
- **启动失败（数据目录不可写）**：数据目录不可写时在启动阶段给出中文修复指引；构建脚本改用 Win32 API 设置 Medium 完整性标签，不再依赖 `icacls`；`--data-dir` 等显式参数优先于环境变量与默认目录。
- **执行器健壮性**：子任务执行幂等（不重复调用已完成子任务）、依赖快照、启动续跑、调用上限保护、受阻恢复等（Phase 1 起持续加固）。

### 安全
- 访问口令启用后 `/api/shutdown`、`/api/settings/*`、`/api/keys/*` 等全部受保护；静态界面可打开但无法获取数据。
- 主密钥轮换失败不改动现有密钥；密钥明文只在内存中出现。

### 质量
- 测试从 151 项增至 175 项（新增 `tests/test_phase4.py` 21 项：口令服务/HTTP 鉴权/密钥与主密钥轮换/审计 CSV/版本检查/图标与界面冒烟/启动基线）。
- 启动基线 < 3 秒（实测约 0.1 秒）。

## v0.9.0（2026-12-30）— Phase 3 功能补全

- **3.1 EDA 环境探测**：启动后台探测 easyeda CLI 版本、daemon、连接器、宿主兼容性；「运行环境」页展示明细与修复指引，可配置可执行文件路径；EDA 子任务执行前实时校验，未就绪则受阻并给出修复指引。
- **3.2 案例库参考输入**：随包分发 802 套 EDA 案例目录；EDA 任务拆解时自动检索相似案例作为「参考非证据」注入方案。
- **3.3 证据链落库**：EDA 写入类动作自动回读校验；证据 JSON 落库并在子任务卡片、调用日志、验收页可展开查看。
- **3.4 交付包自动打包**：已完成任务可下载 zip（交付说明/需求/方案/报告/审批/知识库/子任务/证据/manifest sha256），同时留档 `artifacts/<task_id>/`。
- **3.5 EDA 团队模板版本化**：内置 EDA 团队记录模板基线与指纹，升级不覆盖用户自定义；团队页显示版本一致性与可升级提示。
- 迁移 006；测试 151 项。

## v0.8.0（2026-12-30）— Phase 2.5 体验完善

- 多协议模型适配（OpenAI 兼容 / Anthropic Messages / Gemini / OpenAI Responses，流式与思考参数）。
- 用量与费用汇总（按任务/提供方/Key/天，CSV 导出）、单任务预算上限拦截。
- 任务搜索分页、方案阶段子任务增删改、单子任务重试、交付报告 Markdown 导出、审批超时提醒、提供方编辑。
- 执行策略（并发度/重试上限/总调用上限）、断点续跑、主动通知、轻量知识库、任务模板库、团队可视化编辑。

## v0.7.0（2026-12-30）— Phase 2 团队与模板

- 内置 4 支团队（EDA / 调研 / 内容 / 数据分析），团队与角色可编辑、可复制；任务模板库。

## v0.6.0（2026-12-30）— Phase 1 多协议与预算

- 多协议适配、Key 池冷却与降级、执行日志与证据字段、任务操作接口扩展。

## v0.5.0（2026-12-30）— Phase 0 工程基线

- 数据库迁移框架（`PRAGMA user_version` + 迁移脚本 + 自动备份）、备份导出/导入恢复、日志轮转、一键构建脚本、测试体系。

## v0.1.0 — 初始基线

- 本地 HTTP 服务 + 单文件界面 + 四级审批状态机 + 本地兜底引擎 + EDA 适配器骨架。
