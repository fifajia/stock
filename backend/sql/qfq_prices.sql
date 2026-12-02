-- 已有后复权行情表一次性新增真实前复权字段；完整结构见 schema.sql。
ALTER TABLE stock_daily_kline
  ADD COLUMN qfq_open DECIMAL(12,4) DEFAULT NULL,
  ADD COLUMN qfq_high DECIMAL(12,4) DEFAULT NULL,
  ADD COLUMN qfq_low DECIMAL(12,4) DEFAULT NULL,
  ADD COLUMN qfq_close DECIMAL(12,4) DEFAULT NULL;
