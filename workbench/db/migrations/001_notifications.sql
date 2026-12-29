-- 001：主动通知表（v0.1 旧库升级用；新建库由 schema.sql 直接创建）
CREATE TABLE IF NOT EXISTS notifications (
  id        INTEGER PRIMARY KEY AUTOINCREMENT,
  ts        TEXT NOT NULL,
  task_id   TEXT,
  kind      TEXT NOT NULL,
  title     TEXT NOT NULL,
  message   TEXT NOT NULL DEFAULT '',
  action    TEXT NOT NULL DEFAULT 'view',
  read_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_notifications_read ON notifications(read_at, id);
