-- 已有库执行一次，再使用策略计算刷新历史事件。
ALTER TABLE `strategy_extreme_record`
  ADD COLUMN `execution_date` DATE DEFAULT NULL COMMENT '次一有效交易日成交日期',
  ADD COLUMN `execution_price` DECIMAL(16,6) DEFAULT NULL COMMENT '真实前复权开盘成交价',
  ADD COLUMN `trade_no` INT UNSIGNED DEFAULT NULL COMMENT '单股成交序号',
  ADD COLUMN `trade_qty` INT UNSIGNED DEFAULT NULL COMMENT '本笔成交股数',
  ADD COLUMN `trade_amount` DECIMAL(20,6) DEFAULT NULL COMMENT '本笔成交额',
  ADD COLUMN `position_qty_after` INT UNSIGNED DEFAULT NULL COMMENT '成交后持仓股数',
  ADD COLUMN `cash_after` DECIMAL(20,6) DEFAULT NULL COMMENT '成交后现金',
  ADD COLUMN `realized_pnl` DECIMAL(20,6) DEFAULT NULL COMMENT '卖出已实现盈亏',
  ADD UNIQUE KEY `uq_extreme_record_execution_date` (`code`, `execution_date`);
