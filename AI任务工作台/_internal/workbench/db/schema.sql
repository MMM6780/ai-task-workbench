-- AI 任务工作台 · SQLite 数据结构（最新结构，用于新建库）
-- 对应框架设计第 7 章「核心 9 张表」+ 审计日志 / 执行明细 / 通知。
-- 旧库升级不执行本文件，而是按 migrations/ 下的版本脚本逐步迁移（见 database.py）。

PRAGMA foreign_keys = ON;
-- 结构版本（新建库直接标记为最新；与 workbench/db/migrations/ 最大版本号保持一致）
PRAGMA user_version = 7;

-- 1. 用户与角色
CREATE TABLE IF NOT EXISTS users (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  name        TEXT NOT NULL UNIQUE,
  role        TEXT NOT NULL CHECK (role IN ('boss', 'admin', 'auditor')),
  created_at  TEXT NOT NULL
);

-- 2. 能力注册表：能力 → 厂商适配器列表
CREATE TABLE IF NOT EXISTS providers (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  name         TEXT NOT NULL UNIQUE,
  capability   TEXT NOT NULL,                 -- text / image / video / search / eda ...
  adapter      TEXT NOT NULL,                 -- builtin / llm / eda ...
  base_url     TEXT,
  model        TEXT,
  config_json  TEXT NOT NULL DEFAULT '{}',
  needs_key    INTEGER NOT NULL DEFAULT 0,
  enabled      INTEGER NOT NULL DEFAULT 1,
  sort_order   INTEGER NOT NULL DEFAULT 100,  -- 越小越优先；内置兜底引擎排在最后
  created_at   TEXT NOT NULL
);

-- 3. 加密存储的密钥、所属能力、用量、冷却状态
CREATE TABLE IF NOT EXISTS api_keys (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  provider_id     INTEGER NOT NULL REFERENCES providers(id) ON DELETE CASCADE,
  label           TEXT NOT NULL,
  ciphertext      TEXT NOT NULL,
  hint            TEXT NOT NULL,              -- 脱敏尾号，如 ****3f2a
  weight          INTEGER NOT NULL DEFAULT 1,
  status          TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'cooling', 'disabled')),
  fail_count      INTEGER NOT NULL DEFAULT 0,
  cooldown_until  TEXT,
  total_requests  INTEGER NOT NULL DEFAULT 0,
  total_tokens    INTEGER NOT NULL DEFAULT 0,
  last_used_at    TEXT,
  created_at      TEXT NOT NULL
);

-- 4. 团队编制模板（如「EDA 设计团队」）
CREATE TABLE IF NOT EXISTS teams (
  id                            INTEGER PRIMARY KEY AUTOINCREMENT,
  name                          TEXT NOT NULL UNIQUE,
  description                   TEXT NOT NULL DEFAULT '',
  default_approval_template_json TEXT,
  is_builtin                    INTEGER NOT NULL DEFAULT 0,
  template_source               TEXT NOT NULL DEFAULT '',  -- 模板基线来源（内置 EDA 团队为 easyeda-agent）
  template_version              TEXT NOT NULL DEFAULT '',  -- 模板基线版本（跟随 easyeda-agent CLI 版本号记录）
  template_hash                 TEXT NOT NULL DEFAULT '',  -- 当前角色提示词/工具/产物指纹
  template_meta_json            TEXT,                      -- 基线与回填信息（baseline_hash 等）
  created_at                    TEXT NOT NULL
);

-- 5. 团队角色：职责、能力要求、提示词、可用工具、上游输入与交付产物
CREATE TABLE IF NOT EXISTS team_roles (
  id                     INTEGER PRIMARY KEY AUTOINCREMENT,
  team_id                INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
  role_key               TEXT NOT NULL,
  name                   TEXT NOT NULL,
  duty                   TEXT NOT NULL,
  capability             TEXT NOT NULL DEFAULT 'text',
  prompt                 TEXT NOT NULL DEFAULT '',
  tools_json             TEXT NOT NULL DEFAULT '[]',
  input_artifacts_json   TEXT NOT NULL DEFAULT '[]',
  output_artifacts_json  TEXT NOT NULL DEFAULT '[]',
  sort_order             INTEGER NOT NULL DEFAULT 0,
  UNIQUE (team_id, role_key)
);

-- 6. 任务（父子任务树）：kind=requirement 为根任务（走审批流），kind=subtask 为子任务
CREATE TABLE IF NOT EXISTS tasks (
  id               TEXT PRIMARY KEY,
  parent_id        TEXT REFERENCES tasks(id) ON DELETE CASCADE,
  kind             TEXT NOT NULL CHECK (kind IN ('requirement', 'subtask')),
  title            TEXT NOT NULL,
  description      TEXT NOT NULL DEFAULT '',
  team_id          INTEGER REFERENCES teams(id) ON DELETE SET NULL,
  capability       TEXT,                      -- 子任务所需能力
  assigned_role    TEXT,                      -- 子任务负责角色
  depends_on_json  TEXT NOT NULL DEFAULT '[]',-- 子任务依赖（子任务 id 列表）
  deliverable      TEXT NOT NULL DEFAULT '',
  acceptance       TEXT NOT NULL DEFAULT '',
  sort_order       INTEGER NOT NULL DEFAULT 0,
  stage            TEXT,                      -- 根任务当前阶段（见 domain/stages.py）
  status           TEXT NOT NULL DEFAULT 'running',
  paused           INTEGER NOT NULL DEFAULT 0,
  spec_json        TEXT,                      -- 需求规格书（意图理解产物）
  plan_json        TEXT,                      -- 方案（子任务拆解）
  exec_plan_json   TEXT,                      -- 执行计划与预算
  report_json      TEXT,                      -- 最终结果报告
  result_text      TEXT,                      -- 子任务执行结果
  evidence_json    TEXT,                      -- 子任务原始证据（EDA 写入回读校验 / DRC 报告等）
  error            TEXT,
  feedback         TEXT NOT NULL DEFAULT '',  -- 驳回 / 补充信息累积的上下文
  approval_template_json TEXT,                -- 任务级审批模板（任务模板携带，覆盖全局）
  workspace_id     TEXT NOT NULL DEFAULT 'default', -- 所属工作区（workspaces/<id>）
  created_at       TEXT NOT NULL,
  updated_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_parent ON tasks(parent_id);
CREATE INDEX IF NOT EXISTS idx_tasks_kind ON tasks(kind, status);
CREATE INDEX IF NOT EXISTS idx_tasks_workspace ON tasks(workspace_id);

-- 7. 审批记录
CREATE TABLE IF NOT EXISTS approvals (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id       TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  gate          TEXT NOT NULL,                -- g1 / g2 / g3 / g4
  stage         TEXT NOT NULL,
  action        TEXT NOT NULL,                -- approve / reject / supplement / intervene / resume / auto_approve / cancel / retry
  target        TEXT,
  opinion       TEXT NOT NULL DEFAULT '',
  operator      TEXT NOT NULL DEFAULT 'boss',
  payload_json  TEXT,
  created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_approvals_task ON approvals(task_id);

-- 8. 每次调用日志：Key、耗时、token、结果摘要
CREATE TABLE IF NOT EXISTS executions (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id         TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  subtask_id      TEXT,
  capability      TEXT NOT NULL,
  provider_id     INTEGER,
  provider_name   TEXT,
  api_key_id      INTEGER,
  attempt         INTEGER NOT NULL DEFAULT 1,
  status          TEXT NOT NULL,              -- success / failed
  latency_ms      INTEGER NOT NULL DEFAULT 0,
  tokens_in       INTEGER NOT NULL DEFAULT 0,
  tokens_out      INTEGER NOT NULL DEFAULT 0,
  cost            REAL NOT NULL DEFAULT 0,    -- 本次调用实际费用（元，按调用时单价计算）
  currency        TEXT NOT NULL DEFAULT '元',
  request_summary TEXT NOT NULL DEFAULT '',
  result_summary  TEXT NOT NULL DEFAULT '',
  evidence_json   TEXT,                       -- 本次调用的原始证据（EDA 写入回读校验 / 工具输出 JSON）
  error           TEXT,
  started_at      TEXT NOT NULL,
  finished_at     TEXT
);
CREATE INDEX IF NOT EXISTS idx_executions_task ON executions(task_id, started_at);

-- 9. 配置：审批流模板等
CREATE TABLE IF NOT EXISTS settings (
  key         TEXT PRIMARY KEY,
  value_json  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
);

-- 10. 审计日志：追加式写入，界面不提供删除
CREATE TABLE IF NOT EXISTS audit_log (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  ts           TEXT NOT NULL,
  actor        TEXT NOT NULL,
  action       TEXT NOT NULL,
  entity_type  TEXT NOT NULL,
  entity_id    TEXT,
  detail_json  TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts);

CREATE TRIGGER IF NOT EXISTS audit_log_no_update
BEFORE UPDATE ON audit_log
BEGIN
  SELECT RAISE(ABORT, 'audit_log is append-only');
END;

CREATE TRIGGER IF NOT EXISTS audit_log_no_delete
BEFORE DELETE ON audit_log
BEGIN
  SELECT RAISE(ABORT, 'audit_log is append-only');
END;

-- 11. 主动通知：AI 完成一个环节 / 需要审批 / 出现问题 时写入，界面轮询后弹窗
CREATE TABLE IF NOT EXISTS notifications (
  id        INTEGER PRIMARY KEY AUTOINCREMENT,
  ts        TEXT NOT NULL,
  task_id   TEXT,                             -- 关联任务（可空）
  kind      TEXT NOT NULL,                    -- approval / completed / error
  title     TEXT NOT NULL,
  message   TEXT NOT NULL DEFAULT '',
  action    TEXT NOT NULL DEFAULT 'view',     -- 建议动作：approve / view / fix
  read_at   TEXT                              -- 用户点「知道了 / 去处理」后写入
);
CREATE INDEX IF NOT EXISTS idx_notifications_read ON notifications(read_at, id);

-- 12. 轻量知识库：任务挂载的本地文件，抽取文本后作为上下文注入子任务（不做向量库）
CREATE TABLE IF NOT EXISTS knowledge_items (
  id          TEXT PRIMARY KEY,
  task_id     TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  name        TEXT NOT NULL,                 -- 展示名（默认取文件名）
  source_path TEXT NOT NULL,                 -- 本机文件绝对路径（仅记录，不复制原件）
  kind        TEXT NOT NULL DEFAULT 'text',  -- text / markdown / pdf
  content     TEXT NOT NULL DEFAULT '',      -- 抽取出的文本（超长截断）
  char_count  INTEGER NOT NULL DEFAULT 0,    -- 抽取文本字符数
  truncated   INTEGER NOT NULL DEFAULT 0,    -- 是否因超长被截断
  error       TEXT,                          -- 抽取失败原因（失败时 content 为空）
  created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_knowledge_task ON knowledge_items(task_id);
