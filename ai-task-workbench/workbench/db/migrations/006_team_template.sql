-- 006: 团队模板版本化（内置 EDA 团队记录角色提示词与工具绑定的基线来源/版本/哈希）
ALTER TABLE teams ADD COLUMN template_source TEXT NOT NULL DEFAULT '';
ALTER TABLE teams ADD COLUMN template_version TEXT NOT NULL DEFAULT '';
ALTER TABLE teams ADD COLUMN template_hash TEXT NOT NULL DEFAULT '';
ALTER TABLE teams ADD COLUMN template_meta_json TEXT;
