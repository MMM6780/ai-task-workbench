# AI 任务工作台（ai-task-workbench）

面向非技术用户（Boss 视角）的本地「AI 员工管理平台」：
**自然语言提需求 → 四级审批 → 多 AI 协同执行 → 汇总结果交差。**

对应框架设计稿：`../ai-task-workbench-框架设计.md`；界面与模型配置参考：`../书童-界面与AI配置结构参考.md`。

## 快速开始

```bash
cd ai-task-workbench
pip install -e .            # 仅依赖 cryptography（已安装可跳过）
python -m workbench serve   # 启动后打开 http://127.0.0.1:8765
```

Windows 下可直接双击 `启动工作台.bat`。

其他命令：

| 命令 | 作用 |
|---|---|
| `python -m workbench serve` | 启动本地 HTTP 服务与界面（默认 127.0.0.1:8765） |
| `python -m workbench demo` | 命令行跑通一遍「提交→四级审批→执行→交付」闭环（本地兜底引擎） |
| `python -m workbench stats` | 打印任务与调用统计 |
| `python -m unittest discover -s tests` | 运行测试（203 项：核心闭环 19 + 接口层 12 + 通知 6 + 迁移 3 + 备份恢复 2 + 日志 3 + 多协议 7 + 用量预算 4 + 任务操作 8 + 执行器健壮性 9 + 执行策略 6 + 团队与模板 8 + 轻量知识库 11 + EDA 环境探测 22 + 案例库检索 10 + 证据链 16 + 交付包 6 + EDA 模板版本化 7 + 发布就绪 21 + 数据目录 v2 与团队文件夹 13 + 启动预检 3 + 规划 EDA 参数 7） |

常用参数：`--data-dir <目录>`（默认 `%LOCALAPPDATA%\AITaskWorkbench`，含 `workbench.db` 与 `master.key`）、`--host`、`--port`、`--no-browser`。

## 目录结构

```
ai-task-workbench/
├─ workbench/
│  ├─ config.py            运行配置（数据目录、重试、超时、EDA 可执行文件；字段按用途分组并带注释）
│  ├─ util.py              ID / 时间 / JSON / 脱敏
│  ├─ api/                 接口层（REST 路由，每个资源一个文件）
│  │  ├─ http.py           路由表 Router、Request/Response、ApiError
│  │  ├─ tasks.py          任务：列表/详情/提交/审批/驳回/补充/暂停恢复/取消
│  │  ├─ catalog.py        目录：团队、模型提供方、API 密钥
│  │  ├─ system.py         系统：健康检查、设置、EDA 环境探测、审计、统计、退出、界面前台状态
│  │  ├─ notifications.py  通知：增量拉取、已读确认
│  │  ├─ backup.py         备份与恢复：导出 zip、校验并导入恢复
│  │  ├─ usage.py          用量与费用：按任务/提供方/Key/天汇总、CSV 导出
│  │  ├─ security.py       安全：访问口令登录/登出/状态、开启关闭口令、主密钥轮换、更新检查
│  │  ├─ workspaces.py     工作区：列表/新建/切换 + 界面状态（ui-state.json）
│  │  ├─ skills.py         技能与插件目录：技能增删查、插件清单（预留扩展）
│  │  └─ router.py         路由装配（build_router）
│  ├─ desktop.py           桌面集成：日志、单实例、错误弹窗、系统通知弹窗、独立应用窗口
│  ├─ db/
│  │  ├─ schema.sql        9 张核心表 + audit_log（触发器禁止改删），顶部声明结构版本 user_version
│  │  ├─ migrations/       结构迁移脚本（001_notifications / 002_execution_cost / 003_task_approval_template / 004_knowledge / 005_evidence / 006_team_template / 007_workspace / 008_subtask_eda_args，按版本号顺序执行；迁移后 user_version = 8）
│  │  └─ database.py       SQLite 访问层（WAL、BEGIN IMMEDIATE、结构版本与迁移）
│  ├─ domain/
│  │  ├─ stages.py         四级审批状态机：阶段、关卡、驳回目标
│  │  └─ templates.py      默认审批模板与预算估算
│  ├─ security/vault.py    AES-256-GCM + Windows DPAPI 密钥保险库（支持主密钥轮换）
│  ├─ services/security.py 访问口令：PBKDF2 哈希、内存会话令牌、请求鉴权判断
│  ├─ adapters/
│  │  ├─ base.py           适配器统一接口（任务只绑能力不绑厂商）
│  │  ├─ builtin.py        本地兜底文本引擎（确定性输出，不耗 Key）
│  │  ├─ llm.py            多协议模型适配器：OpenAI 兼容 / Anthropic Messages / Gemini / OpenAI Responses（标准库 urllib，支持流式与思考参数）
│  │  ├─ eda.py            EDA 设计能力适配器（本机 easyeda CLI；CLI 顶层/子命令白名单判读写、目标工程守卫、写入后自动跑 verify_args 回读）
│  │  └─ registry.py       能力注册表 + Key 池轮换 + 失败降级 + 执行日志
│  ├─ services/
│  │  ├─ engine.py         核心门面：提交、四关审批、驳回/补充/介入/取消、团队与密钥管理、通知触发
│  │  ├─ eda_env.py        EDA 环境探测：easyeda CLI 版本、daemon、连接器、宿主兼容性、修复指引与缓存
│  │  ├─ cases.py          案例库检索：802 套 EDA 案例目录（workbench/data/cases_catalog.json）关键词检索，EDA 任务拆解时作「参考非证据」输入
│  │  ├─ delivery.py       交付包打包：已完成任务导出 zip（交付说明/需求/方案/报告/子任务结果/证据/manifest sha256）
│  │  ├─ notify.py         主动通知：落库、去重、广播给桌面端
│  │  ├─ usage.py          用量与费用汇总（executions + 提供方/全局单价）
│  │  ├─ backup.py         备份与恢复：数据库快照（剔除 api_keys）、导入校验、恢复前安全副本
│  │  ├─ keypool.py        Key 池：轮询 + 权重 + 连续失败冷却
│  │  ├─ audit.py          追加式审计日志（支持导出 CSV）
│  │  ├─ version_check.py  版本与更新检查（可配置地址，3 秒超时，失败降级）
│  │  ├─ layout.py         数据目录 v2 布局：目录骨架、旧平铺数据备份+迁移+失败回滚、工作区目录
│  │  ├─ team_files.py     团队模板文件夹：teams/<folder>/team.json + roles/*.md 导出/导入
│  │  ├─ skills.py         技能目录规范：skills/<name>/SKILL.md + scripts/ references/ assets/
│  │  └─ seed.py           内置种子：EDA 设计团队（7 角色）、调研 / 内容 / 数据分析团队（各 3 角色）+ 默认提供方
│  ├─ orchestration/
│  │  ├─ intake.py         意图理解 → 需求规格书
│  │  ├─ planner.py        任务拆解 → 子任务树（读 spec_json；团队模板优先；EDA 子任务输出 eda_args/verify_args 并注入案例库参考）
│  │  ├─ exec_planner.py   执行计划与预算估算
│  │  └─ executor.py       依赖感知并发调度、指数退避重试、总调用上限保护、上游产物交接、断点续跑（已完成子任务不重跑）、目标工程名解析与回读证据落库
│  ├─ server.py            HTTP 服务薄壳：接路由、绑端口、启停服务
│  ├─ ui/index.html        界面壳（顶栏工作区切换/全局搜索 Ctrl+K/主题/通知 + 侧栏 + 主区）
│  ├─ ui/css/app.css       样式（含壳层与暗色主题变量）
│  ├─ ui/js/app.js         页面逻辑（看板/详情/审批/团队/技能与插件/模型/环境/用量/审计/设置/通知）
│  ├─ ui/js/api.js         fetch 封装（统一错误与 401 处理）
│  ├─ ui/js/ui.js          esc / toast / 时间格式化等工具
│  ├─ ui/icon.ico          应用图标（scripts/make_icon.py 生成）
│  └─ __main__.py          CLI 入口
├─ tests/
│  ├─ test_workbench.py    19 项核心闭环测试
│  ├─ test_api.py          12 项接口层测试（路由分发 + HTTP 往返 + 备份接口 + 执行策略/继续执行 + EDA 设置/环境）
│  ├─ test_notify.py       6 项通知测试（通知器/引擎推送/接口/前台状态）
│  ├─ test_migrations.py   3 项迁移测试（新库/旧库升级+备份/失败回滚顺延坏迁移号）
│  ├─ test_backup.py       2 项备份恢复测试（导出→恢复闭环、坏包拒绝）
│  ├─ test_logging.py      3 项日志测试（轮转参数、级别环境变量）
│  ├─ test_llm_protocols.py 7 项多协议适配测试
│  ├─ test_usage_budget.py 4 项用量与预算测试
│  ├─ test_task_ops.py     8 项任务操作测试（搜索分页/子任务增删改/重试/报告/超时/提供方编辑）
│  ├─ test_executor_resilience.py 9 项执行器测试（幂等/依赖快照/并发度/调用上限/受阻恢复/启动续跑）
│  ├─ test_execution_policy.py 6 项执行策略测试（默认值/覆盖/收敛/校验/运行时同步）
│  ├─ test_teams_templates.py 8 项团队编辑、内置团队与任务模板测试
│  ├─ test_eda_env.py      22 项 EDA 环境探测测试（CLI/daemon/连接器/宿主/缓存/接口/受阻提示/连接器告警不阻塞/无工程阻断）
│  ├─ test_cases.py        10 项案例库检索与 planner 参考输入测试
│  ├─ test_evidence.py     16 项证据链测试（写入回读校验证据、executions/子任务落库、验收可见、读写白名单分类）
│  ├─ test_delivery.py     6 项交付包打包测试（未完成拒绝、结构与 sha256 清单、证据入包、接口下载、HTTP 中文文件名）
│  ├─ test_eda_template.py 7 项 EDA 团队模板版本化测试（基线版本/修改标记/升级不覆盖/旧库回填/CLI 版本比对）
│  ├─ test_phase4.py       21 项发布就绪测试（访问口令/HTTP 鉴权/密钥与主密钥轮换/审计 CSV/版本检查/图标与界面冒烟/启动基线）
│  ├─ test_layout.py       6 项数据目录 v2 测试（目录骨架/旧平铺迁移与备份/失败回滚/工作区接口与任务过滤/ui-state/界面拆分）
│  ├─ test_team_skills.py  7 项团队文件夹与技能插件测试（内置团队导出/角色 md 往返与导入/重命名搬迁/技能增删/插件清单）
│  ├─ test_startup.py      3 项启动预检测试（数据目录不可写中文指引）
│  └─ test_planning_eda_args.py 7 项规划 EDA 参数测试（spec 传入/eda_args 落库可编辑/prompt meta/目标工程守卫）
├─ scripts/
│  ├─ build.ps1            一键构建：同步版本号 → 测试 → PyInstaller → 完整性级别（Win32 API）→ 真实 exe 冒烟
│  ├─ release.ps1          一键发布：构建 → 便携 zip + SHA256 + 文档 →（可选）Inno Setup 安装包
│  ├─ installer.iss        Inno Setup 安装包脚本（Inno Setup 6+）
│  └─ make_icon.py         生成 workbench/ui/icon.ico
├─ 接口文档.md             全部 REST 接口清单
├─ 用户手册.md             用户手册（Boss 视角）
├─ 管理员手册.md           管理员手册（部署/维护/发布/排障）
├─ CHANGELOG.md            更新日志
├─ pyproject.toml
├─ AI任务工作台.spec        PyInstaller 打包配置
└─ 启动工作台.bat
```

## 接口一览

完整请求/响应说明见 [接口文档.md](接口文档.md)。所有响应都是 JSON：成功 `{"ok": true, ...}`，失败 `{"ok": false, "error": "原因"}`（400 参数/状态错误，404 不存在）。

## 核心机制

### 四级审批状态机

```
intake → ①G1 提交确认 → planning → ②G2 方案审批 → exec_planning → ③G3 执行前确认
       → executing → ④G4 结果验收 → summarizing → completed
```

每关四动作：`approve` 通过 / `reject` 指定回退节点 / `supplement` 补充信息重做本关前置 / `intervene` 暂停恢复。
驳回目标受限合法集合（如 G4 可退 `executing`/`g3`/`g2`/`g1`）。审批关可在设置中关闭，关闭时自动通过并写审计。

### 内置团队与团队可视化编辑（Phase 2）

- 内置 4 支团队：**EDA 设计团队**（需求监理 → 方案架构师 → 选型工程师 → 原理图工程师 → PCB 工程师 → 质量评审员 → 交付工程师，7 角色）、**调研团队**（检索员 → 归纳员 → 成稿员）、**内容团队**（选题策划 → 撰稿人 → 审校员）、**数据分析团队**（需求理解员 → 数据处理员 → 结论顾问）。
- 团队页可新建、复制、改名改说明、删除自定义团队；角色可增删改（名称 / 能力 / 职责 / 提示词 / 可用工具 / 输入输出产物）。内置团队不可删除，可复制为自定义团队后修改，改动对之后新提交的任务拆解生效。
- 按产物交接、设计与评审分离、不核实不编造。

### 任务模板库

- 模板 = 需求描述 + 默认团队（+ 可选默认审批模板），存于 settings 的 `task_templates`。
- 任务看板提交页可选用模板自动填入需求与团队，也可把填好的需求「存为模板」；模板携带的审批模板对该任务生效，覆盖全局审批开关（全局设置不被改写）。

### 能力适配与降级

- `providers` 表按 `sort_order` 排序，一个能力可挂多个提供方；失败逐个降级。
- LLM 适配器需配置 Key，走 Key 池轮换；失败 3 次冷却 5 分钟。
- 本地兜底引擎排在最后，保证任何情况下闭环不空转。
- EDA 写入类动作没有回读校验参数直接拒绝执行；某提供方失败且后面还有候选时，错误信息附「已切换下一提供方」留痕。

### EDA 环境探测（Phase 3.1）

- 启动时后台探测本机 easyeda-agent CLI 版本、daemon、连接器与宿主兼容性（`easyeda --version` + `easyeda health`），侧栏「运行环境」显示已就绪 / 未就绪；看板在未就绪时提示原因与首条修复指引。
- 「运行环境」页展示探测明细（CLI 路径与版本、daemon 状态与端口、连接器窗口数、宿主兼容性、原始检查项）与完整修复指引，可点「重新探测」；可填写 easyeda 可执行文件路径并保存立即重探（存 `settings.eda`）。默认值 `easyeda` 会依次在 PATH 与 `~/.qoder-cn/tools/easyeda-agent/*/easyeda.exe` 自动查找。
- EDA 子任务执行前实时校验环境：未就绪时任务受阻，错误信息含「EDA 环境未就绪：原因。修复：…」，属配置类错误不重试；环境修复后点「继续执行」即可续跑。

### 案例库参考输入（Phase 3.2）

- 随包分发 802 套 EDA 案例目录（`workbench/data/cases_catalog.json`，只含 id/标题/关键词/标签/压缩包相对路径，不含原件）；`GET /api/cases?q=&limit=5` 关键词检索，`GET /api/cases/library` 查看条数与路径。
- EDA 任务（EDA 团队，或标题/描述/规格含 PCB、原理图、电源板等关键词）在方案拆解时自动检索相似案例，写入 `plan.references`（每条带 `note: 参考非证据`）并把参考条目注入规划提示词；非 EDA 任务不检索。
- 任务详情「任务方案」区展示参考案例列表并标注「参考非证据」，方案审批时可据此判断方案是否参考了合适案例。`settings.cases.catalog_path` 可覆盖目录文件路径，文件损坏/缺失时自动降级为无参考案例。

### 证据链落库（Phase 3.3）

- `AdapterResult.evidence` 承载原始证据，`Registry._log_execution` 写入 `executions.evidence_json`（超 60000 字符截断），执行器把成功/失败子任务的证据写入 `tasks.evidence_json`（迁移 005，schema `user_version = 5`）。
- EDA 适配器：写入类动作成功后自动执行 `verify_args` 回读校验，回读失败按失败处理；证据结构 `{kind: eda_write_verify, action_args, verify_args, write: {exit_code, ok, output, json?}, verify: {...}, verified, checked_at}`；读取/DRC 类动作记 `eda_action` 证据，输出可解析为 JSON 时存 `json` 字段。
- 任务详情：子任务卡片与「AI 调用日志」表的「证据」列可展开查看原始证据 JSON（验收页同样可见）；失败子任务同样保留证据便于追溯。

### 交付包自动打包（Phase 3.4）

- 任务到达「已完成」后，任务详情结果报告区出现「下载交付包（zip）」（`GET /api/tasks/{task_id}/delivery`）；未完成任务返回 400。
- 包内结构：`00_交付说明.md`、`01_需求规格.json`、`02_方案.json`、`03_交付报告.md`、`04_审批记录.json`、`05_知识库清单.json`、`subtasks/NN_<标题>.md`（结果+证据摘要）、`evidence/NN_<子任务>.json`、`evidence/executions.json`、`manifest.json`（各文件 bytes + sha256、证据统计、版本号）。
- 导出时同时在数据目录 `artifacts/<task_id>/` 留档一份并写审计 `export_delivery`；文件名安全化，不含非法字符。

### EDA 团队模板版本化（Phase 3.5）

- 内置 EDA 设计团队的 7 个角色带 `tools` 工具绑定（easyeda CLI 命令前缀：`easyeda lib/selection/api`、`easyeda sch/doc/call`、`easyeda pcb/project/doc/call`、`easyeda pcb/plugin/audit/debug connector-logs`、`easyeda bom/workflow/project`），并记录模板基线 `template_source = easyeda-agent`、`template_version = v1.28.0`（seed 常量 `EDA_TEMPLATE_SOURCE/EDA_TEMPLATE_VERSION`）、`template_hash` 与 `template_meta_json`（含 `baseline_hash`）。
- 迁移 006 为 `teams` 增加 `template_source/template_version/template_hash/template_meta_json`；旧库启动时由 `seed._ensure_eda_template_meta` 回填基线信息，**绝不改动已有角色内容**；`ensure_seed` 对已存在的团队只补基线不覆盖角色，升级 easyeda-agent skill / CLI 不会破坏或重置模板。
- `get_team`/`list_teams` 返回 `team.template = {source, version, hash, baseline_hash, modified, meta}`，`modified` 由当前角色提示词/工具/产物指纹与 `baseline_hash` 比对得出；`GET /api/teams` 额外返回 `eda_template`（模板基线版本、`cli_version` 来自环境探测快照、`version_match`、`upgradable`、`latest_version`）。
- 「团队编制」页 EDA 团队卡片显示模板基线、CLI 版本是否一致、是否已自定义修改、是否有新模板基线（提示升级不覆盖）。

### 执行策略与断点恢复

- 「审批与设置 → 执行策略」可调三项：并发度（1~8，默认 2，无依赖子任务并行，1 为完全串行）、单子任务重试上限（1~10，默认 3，含首次，指数退避）、单任务总调用上限（0~500，默认 40，0 不限）。设置存 `settings.execution`，保存后立即生效并记审计。
- 总调用上限按 `executions` 表计数（含重试与降级），超限即阻断任务并提示，防止死循环烧额度；配置类错误（缺 Key、协议不支持、EDA 缺回读校验等）不重试。
- 任一子任务最终失败 → 根任务受阻，已成功的保留结果；界面受阻区提供「继续执行」（`POST /api/tasks/{id}/resume`），重置失败子任务后按依赖续跑。
- 程序意外退出（断电/杀进程）后重启，会自动续跑停在中间环节的任务（已暂停的不动）；执行器断点续跑保证已完成子任务不重跑。

### 主动通知

- 引擎在三个时刻写入 `notifications` 表并推送：到达审批关（需要老板审批）、任务完成、任务最终受阻/出错（含模型服务异常、循环保护、子任务不可重试失败）。
- 界面每 3 秒轮询 `/api/notifications`，有新通知就弹窗（审批通知带「去审批」，完成通知带「查看结果」，出错通知带「去处理」）；未读数显示在标签页标题上。
- 窗口不在前台时，桌面端按通知再弹一次系统通知（前台时只弹界面内通知，不打扰）。通知可单条已读或全部已读（`POST /api/notifications/ack`）。

### 安全（Phase 4 / v1.0）

- API Key AES-256-GCM 加密入库，主密钥在 Windows 上用当前账户 DPAPI 包裹（`data/master.key`）。
- 界面只显示尾 4 位；列表接口不返回密文或明文。
- 审计日志追加式，触发器拒绝 UPDATE/DELETE；审计页可「导出 CSV」（`GET /api/audit/export`，UTF-8 BOM）。
- **访问口令**：设置页可开启（4~32 位，PBKDF2-SHA256 20 万次迭代加盐存储）。开启后除健康检查/登录接口外全部接口需有效令牌（请求头 `X-Auth-Token`、Cookie `wb_token` 或查询参数 `token`，12 小时过期）；界面显示登录遮罩；关闭口令需校验当前口令。
- **密钥轮换**：提供方密钥行「轮换」更换 API 密钥并重置冷却（`POST /api/keys/{key_id}/rotate`）；设置页「轮换主密钥」重新加密全部密钥（`POST /api/security/rotate-master`）。
- **版本与更新检查**：设置页显示版本号；可配置更新地址（`POST /api/settings/update`）并手动检查（`GET /api/version/check`），仅提示不自动升级。

### 备份与恢复

- 设置页「备份与恢复」：导出 zip 备份（`workbench.db` 一致性快照 + `meta.json`），快照中已剔除 `api_keys`；密钥与 `master.key` 不随备份迁移，恢复后需重新录入 API 密钥。
- 导入前校验 zip 结构、格式版本、SQLite 完整性、必要数据表与结构版本（不允许导入更新版本程序的备份）；校验失败不改动当前库。
- 导入通过后先把当前库另存为 `<data_dir>/backups/pre-restore-<时间>.db` 安全副本，再覆盖并迁移到最新结构版本，同时写一条 `restore_backup` 审计日志。

### 数据库升级与日志

- 数据库结构版本记录在 `PRAGMA user_version`；旧库打开时自动执行 `workbench/db/migrations/` 中未应用的迁移，迁移前自动另存 `<db>.bak-v<旧版本>`，单个迁移失败整体回滚。
- 日志写入 `<data_dir>/logs/workbench.log`，按 2MB 轮转、保留 5 份历史；级别由环境变量 `WORKBENCH_LOG_LEVEL`（DEBUG/INFO/WARNING/ERROR，默认 INFO）控制。

## 已知边界

- 模型协议支持 OpenAI 兼容（默认）、Anthropic Messages、Gemini generateContent、OpenAI Responses；由提供方 `config.protocol` 选择，`config.reasoning_effort` / `config.thinking_budget` 控制思考档位，`config.stream` 控制流式。
- 服务器默认仅监听 127.0.0.1；访问口令为可选的单机轻量保护（默认关闭），非多用户权限系统。
- EDA 适配器需要本机已安装 easyeda-agent CLI、daemon 与 EasyEDA Pro 连接器（可在「运行环境」页查看状态与修复指引并配置可执行文件路径）；子任务需通过方案中的 `eda_args`/`verify_args` 提供具体动作。
- 案例库为关键词检索（非向量检索）：仅用标题/关键词/标签/压缩包名打分，返回的案例只作参考、不构成已核实证据；目录元数据来自本机下载的案例清单，不含压缩包内容。
- 预算估算基于 token 单价设置（提供方 `config.price_in_per_1k` / `price_out_per_1k` 优先，回退全局 `pricing`），默认单价为 0；设置 `budget_limit_per_task` 后 G3 超预算会拦截并退回方案审批；实际以 executions 记录为准，可在「用量与费用」接口按任务/提供方/Key/天汇总并导出 CSV。

## 运行 exe（打包版）

产物在 `C:\Users\qweQW\Desktop\工作台项目\AI任务工作台\`，整个目录一起拷走即可：

```
AI任务工作台\
├─ AI任务工作台.exe
└─ _internal\
```

- 注意：`ai-task-workbench\build\` 是 PyInstaller 的中间缓存目录，里面的 exe 缺少 `_internal`，双击会报"找不到 python313.dll"，不要运行它；要运行的只有上面这个目录里的 exe。
- 双击 `AI任务工作台.exe`：启动本地服务，并以独立应用窗口打开界面（无地址栏、无标签页；基于本机 Edge/Chrome 的 `--app` 模式，窗口配置存于数据目录的 `app-window\`，找不到 Chromium 浏览器时退回默认浏览器）。地址 `http://127.0.0.1:8765`，被占自动顺延，最多试到 8784，无控制台黑框。
- 重复双击：不会启动第二个服务（单实例互斥量），只会重新打开已有实例的窗口。
- 端口全被占 / 数据目录不可写：弹出中文提示框说明原因，不会静默闪退。
- 数据目录：`%LOCALAPPDATA%\AITaskWorkbench\`（`workbench.db`、`port.txt`、`logs\workbench.log`、`app-window\`；`master.key` 在首次保存模型密钥时生成）。可用环境变量 `WORKBENCH_DATA_DIR` 覆盖。
- 退出：关闭应用窗口即退出程序；也可点击界面左下角「退出程序」→ 确认。重启后任务、审批记录、审计日志保留。
- 若把目录复制到带"低完整性标签（Low Mandatory Level）"的位置（本工作台项目目录即如此，复制出的文件会继承），exe 无权写数据目录，会弹「服务启动失败：unable to open database file」。复制后执行一次：
  `icacls "C:\Users\qweQW\Desktop\工作台项目\AI任务工作台" /setintegritylevel "(OI)(CI)Medium" /T /C`
- 命令行参数仍可用：`AI任务工作台.exe --port 8903 --no-browser --data-dir D:\xx`。

### 重新构建与发布

推荐用一键脚本（版本号唯一来源 `workbench/__init__.py` 的 `__version__`，脚本会自动同步 `version_info.txt`、跑测试、打包、设置完整性级别并用临时数据目录真实启动 exe 冒烟）：

```powershell
cd "C:\Users\qweQW\Desktop\工作台项目\ai-task-workbench"
powershell -ExecutionPolicy Bypass -File scripts\build.ps1
```

发布包（便携 zip + SHA256 + 文档，可选 Inno Setup 安装包）：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\release.ps1
```

（若本机装有 PowerShell 7，也可用 `pwsh -File scripts\build.ps1`；脚本以 UTF-8 BOM 保存，Windows PowerShell 5.1 可直接运行。）

也可手动执行：

```bash
cd "C:\Users\qweQW\Desktop\工作台项目\ai-task-workbench"
python -m PyInstaller --noconfirm --clean --distpath "C:\Users\qweQW\Desktop\工作台项目" --workpath "C:\Users\qweQW\Desktop\工作台项目\ai-task-workbench\build" "AI任务工作台.spec"
icacls "C:\Users\qweQW\Desktop\工作台项目\AI任务工作台" /setintegritylevel "(OI)(CI)Medium" /T /C
```

spec 已包含界面与 `schema.sql` 的资源声明、cryptography 全量收集、`console=False`、中文产物名与版本信息（`version_info.txt`）。
