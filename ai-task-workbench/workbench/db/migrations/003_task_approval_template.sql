-- 003: 任务级审批模板（任务模板可携带默认审批开关，覆盖全局设置）
ALTER TABLE tasks ADD COLUMN approval_template_json TEXT;
