-- 008: 子任务 EDA 动作参数（easyeda CLI 参数数组与写入后的回读校验参数数组）
ALTER TABLE tasks ADD COLUMN eda_args_json TEXT;
ALTER TABLE tasks ADD COLUMN verify_args_json TEXT;
