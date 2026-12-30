-- 005: 证据链落库（EDA 写入回读校验、DRC/DFM 报告等原始证据，JSON 存储）
ALTER TABLE executions ADD COLUMN evidence_json TEXT;
ALTER TABLE tasks ADD COLUMN evidence_json TEXT;
