USE stock;

ALTER TABLE extreme_record
  ADD COLUMN cycle_no INT NOT NULL DEFAULT 0 COMMENT '股票内周期编号，0初始观察，正式周期从1递增' AFTER record_type,
  ADD COLUMN is_latest_extreme TINYINT NOT NULL DEFAULT 0 COMMENT '本周期最终高低点1，其余事件0' AFTER cycle_no,
  ADD KEY idx_extreme_record_cycle_extreme (code, cycle_no, is_latest_extreme, record_type);

DELETE FROM extreme_record;

ALTER TABLE extreme_record ALTER COLUMN cycle_no DROP DEFAULT;
