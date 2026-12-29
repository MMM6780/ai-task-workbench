-- v0.2：执行明细记录实际费用（按调用时的提供方单价计算，单位：元）
ALTER TABLE executions ADD COLUMN cost REAL NOT NULL DEFAULT 0;
ALTER TABLE executions ADD COLUMN currency TEXT NOT NULL DEFAULT '元';
