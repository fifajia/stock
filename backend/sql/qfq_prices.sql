-- 真实前复权展示行情；不参与策略计算。
CREATE TABLE IF NOT EXISTS daily_kline_qfq (
  code VARCHAR(16) NOT NULL,
  trade_date DATE NOT NULL,
  open DECIMAL(12,4) NOT NULL,
  high DECIMAL(12,4) NOT NULL,
  low DECIMAL(12,4) NOT NULL,
  close DECIMAL(12,4) NOT NULL,
  volume BIGINT NOT NULL DEFAULT 0,
  source VARCHAR(32) NOT NULL DEFAULT '',
  PRIMARY KEY (code, trade_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='真实前复权展示行情';
