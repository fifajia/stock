-- 将关注、采集进度和前复权行情并入 stock/daily_kline。
-- 执行前备份 stock、watchlist、collect_progress、daily_kline、daily_kline_qfq。
USE `stock`;

DELIMITER $$
CREATE PROCEDURE check_storage_merge()
BEGIN
  IF EXISTS (SELECT 1 FROM stock s LEFT JOIN watchlist w ON w.code=s.code
             WHERE w.code IS NULL OR w.enabled<>1)
     OR EXISTS (SELECT 1 FROM watchlist w LEFT JOIN stock s ON s.code=w.code WHERE s.code IS NULL)
     OR EXISTS (SELECT 1 FROM collect_progress p LEFT JOIN stock s ON s.code=p.code WHERE s.code IS NULL) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Stock scope differs; migration stopped before changing business scope';
  END IF;
  IF EXISTS (SELECT 1 FROM daily_kline_qfq q LEFT JOIN daily_kline h
               ON h.code=q.code AND h.trade_date=q.trade_date WHERE h.code IS NULL)
     OR EXISTS (SELECT 1 FROM daily_kline_qfq q JOIN daily_kline h
               ON h.code=q.code AND h.trade_date=q.trade_date
               WHERE q.volume<>h.volume OR q.source<>h.source) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'QFQ dates, volume or source differ; migration stopped';
  END IF;
END$$
DELIMITER ;
CALL check_storage_merge();
DROP PROCEDURE check_storage_merge;

ALTER TABLE stock
  DROP COLUMN adj_factor,
  ADD COLUMN group_name VARCHAR(64) NOT NULL DEFAULT '默认',
  ADD COLUMN remark VARCHAR(255) NOT NULL DEFAULT '',
  ADD COLUMN sort_order INT NOT NULL DEFAULT 0,
  ADD COLUMN last_kline_date DATE DEFAULT NULL,
  ADD COLUMN first_kline_date DATE DEFAULT NULL,
  ADD COLUMN basic_synced TINYINT NOT NULL DEFAULT 0,
  ADD COLUMN collect_status VARCHAR(16) NOT NULL DEFAULT 'pending',
  ADD COLUMN retry_count INT NOT NULL DEFAULT 0,
  ADD COLUMN error_msg VARCHAR(512) NOT NULL DEFAULT '',
  ADD COLUMN collect_updated_at DATETIME DEFAULT NULL;

UPDATE stock s
LEFT JOIN watchlist w ON w.code = s.code
LEFT JOIN collect_progress p ON p.code = s.code
SET s.group_name = COALESCE(w.group_name, '默认'),
    s.remark = COALESCE(w.remark, ''),
    s.sort_order = COALESCE(w.sort_order, 0),
    s.last_kline_date = p.last_kline_date,
    s.first_kline_date = p.first_kline_date,
    s.basic_synced = COALESCE(p.basic_synced, 0),
    s.collect_status = COALESCE(p.status, 'pending'),
    s.retry_count = COALESCE(p.retry_count, 0),
    s.error_msg = COALESCE(p.error_msg, ''),
    s.collect_updated_at = p.updated_at,
    s.updated_at = s.updated_at;

ALTER TABLE daily_kline
  ADD COLUMN qfq_open DECIMAL(12,4) DEFAULT NULL,
  ADD COLUMN qfq_high DECIMAL(12,4) DEFAULT NULL,
  ADD COLUMN qfq_low DECIMAL(12,4) DEFAULT NULL,
  ADD COLUMN qfq_close DECIMAL(12,4) DEFAULT NULL;

UPDATE daily_kline h
JOIN daily_kline_qfq q ON q.code = h.code AND q.trade_date = h.trade_date
SET h.qfq_open = q.open,
    h.qfq_high = q.high,
    h.qfq_low = q.low,
    h.qfq_close = q.close;

DROP TABLE daily_kline_qfq;
DROP TABLE watchlist;
DROP TABLE collect_progress;
DROP TABLE trade_calendar;
