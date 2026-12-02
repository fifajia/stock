-- 已有 stock 库仅需执行本脚本，不清除或回填历史数据。
CREATE TABLE IF NOT EXISTS `reminder_operation` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '操作提醒ID',
  `code` VARCHAR(16) NOT NULL COMMENT '归一化股票代码',
  `strategy_key` VARCHAR(64) NOT NULL COMMENT '策略标识',
  `trade_date` DATE NOT NULL COMMENT 'B/S点交易日期',
  `reminder_type` ENUM('warning_sell', 'rebuy', 'clear_sell') NOT NULL,
  `price` DECIMAL(16,6) NOT NULL COMMENT '信号日真实前复权收盘价快照',
  `reason` VARCHAR(512) NOT NULL COMMENT '生成时策略详情的前复权说明',
  `status` ENUM('pending', 'completed', 'ignored') NOT NULL DEFAULT 'pending',
  `confirmed_by` BIGINT DEFAULT NULL COMMENT '确认人，逻辑关联user_account.id',
  `confirmed_at` DATETIME DEFAULT NULL COMMENT '确认完成或忽略的UTC时间',
  `created_at` DATETIME NOT NULL COMMENT 'UTC生成时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_reminder_signal` (`code`, `strategy_key`, `trade_date`),
  KEY `idx_reminder_status_date` (`status`, `trade_date`, `id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='策略买卖操作确认提醒';
