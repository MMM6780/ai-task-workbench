-- 007: 工作区支持（tasks.workspace_id 归属 workspaces/<id> 文件夹）
ALTER TABLE tasks ADD COLUMN workspace_id TEXT NOT NULL DEFAULT 'default';
CREATE INDEX IF NOT EXISTS idx_tasks_workspace ON tasks(workspace_id);
