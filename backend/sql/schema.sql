-- =============================================================
-- 股票历史数据分析与监控系统 — MySQL 数据库建表脚本
-- 适用: MySQL 8.0+，当前七表结构的全新初始化
-- 不迁移历史数据、不删除已有数据库；清空重建由部署脚本显式执行。
-- 设计文档: docs/03-数据库表结构设计.md
-- =============================================================

SET NAMES utf8mb4;

CREATE DATABASE IF NOT EXISTS `stock`
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_0900_ai_ci;

USE `stock`;


-- =============================================================
-- 1. 股票基础信息表
-- =============================================================
CREATE TABLE IF NOT EXISTS `stock_info` (
  `code`            VARCHAR(16)   NOT NULL                COMMENT '股票代码（归一化，如 sh600000）',
  `name`            VARCHAR(64)   NOT NULL DEFAULT ''     COMMENT '股票名称',
  `market`          VARCHAR(16)   NOT NULL DEFAULT ''     COMMENT '市场: SH/SZ/BJ/HK/US',
  `exchange`        VARCHAR(16)   NOT NULL DEFAULT ''     COMMENT '交易所',
  `industry`        VARCHAR(64)   NOT NULL DEFAULT ''     COMMENT '所属行业',
  `listing_date`    DATE                   DEFAULT NULL   COMMENT '上市日期',
  `total_share`     DECIMAL(20,2)          DEFAULT NULL   COMMENT '总股本（万股）',
  `float_share`     DECIMAL(20,2)          DEFAULT NULL   COMMENT '流通股本（万股）',
  `status`          TINYINT       NOT NULL DEFAULT 1      COMMENT '状态: 1正常 2退市 3停牌',
  `basic_synced_at` DATETIME               DEFAULT NULL   COMMENT '基础信息最近同步时间',
  `group_name`      VARCHAR(64)   NOT NULL DEFAULT '默认' COMMENT '关注分组',
  `remark`          VARCHAR(255)  NOT NULL DEFAULT ''     COMMENT '关注备注',
  `sort_order`      INT           NOT NULL DEFAULT 0      COMMENT '关注排序',
  `last_kline_date` DATE                   DEFAULT NULL  COMMENT '已采集最新日线日期',
  `first_kline_date` DATE                  DEFAULT NULL  COMMENT '已采集最早日线日期',
  `basic_synced`    TINYINT       NOT NULL DEFAULT 0      COMMENT '基础信息是否已抓取: 1是 0否',
  `collect_status`  VARCHAR(16)   NOT NULL DEFAULT 'pending' COMMENT '采集状态: pending/running/success/failed',
  `retry_count`     INT           NOT NULL DEFAULT 0      COMMENT '采集失败重试次数',
  `error_msg`       VARCHAR(512)  NOT NULL DEFAULT ''     COMMENT '最近一次采集失败原因',
  `collect_updated_at` DATETIME             DEFAULT NULL COMMENT '采集进度更新时间',
  `created_at`      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`code`),
  KEY `idx_industry` (`industry`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='股票基础信息表';


-- =============================================================
-- 2. 日线行情表（核心大表）
--    主键 (code, trade_date) 聚簇，同一股票数据物理连续
-- =============================================================
CREATE TABLE IF NOT EXISTS `stock_daily_kline` (
  `code`          VARCHAR(16)   NOT NULL               COMMENT '股票代码',
  `trade_date`    DATE          NOT NULL               COMMENT '交易日期',
  `open`          DECIMAL(12,4) NOT NULL               COMMENT '开盘价',
  `high`          DECIMAL(12,4) NOT NULL               COMMENT '最高价',
  `low`           DECIMAL(12,4) NOT NULL               COMMENT '最低价',
  `close`         DECIMAL(12,4) NOT NULL               COMMENT '收盘价',
  `qfq_open`      DECIMAL(12,4)          DEFAULT NULL  COMMENT '真实前复权开盘价',
  `qfq_high`      DECIMAL(12,4)          DEFAULT NULL  COMMENT '真实前复权最高价',
  `qfq_low`       DECIMAL(12,4)          DEFAULT NULL  COMMENT '真实前复权最低价',
  `qfq_close`     DECIMAL(12,4)          DEFAULT NULL  COMMENT '真实前复权收盘价',
  `pre_close`     DECIMAL(12,4)          DEFAULT NULL  COMMENT '昨收价',
  `volume`        BIGINT        NOT NULL DEFAULT 0     COMMENT '成交量（股）',
  `amount`        DECIMAL(20,4) NOT NULL DEFAULT 0     COMMENT '成交额（元）',
  `amplitude`     DECIMAL(8,4)           DEFAULT NULL  COMMENT '振幅(%)',
  `pct_chg`       DECIMAL(8,4)           DEFAULT NULL  COMMENT '涨跌幅(%)',
  `chg_amount`    DECIMAL(12,4)          DEFAULT NULL  COMMENT '涨跌额',
  `turnover_rate` DECIMAL(8,4)           DEFAULT NULL  COMMENT '换手率(%)',
  `adj_factor`    DECIMAL(16,6)          DEFAULT NULL  COMMENT '逐日复权因子（预留，未启用）',
  `source`        VARCHAR(32)   NOT NULL DEFAULT ''    COMMENT '数据来源标识（可插拔数据源）',
  `created_at`    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '写入时间',
  PRIMARY KEY (`code`, `trade_date`),
  KEY `idx_trade_date` (`trade_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='日线行情表';


-- =============================================================
-- 3. 策略配置表（策略算法在代码，本表只存启用状态与参数）
-- =============================================================
CREATE TABLE IF NOT EXISTS `strategy_config` (
  `strategy_key` VARCHAR(64)   NOT NULL               COMMENT '策略唯一标识（对应代码中 Strategy.name）',
  `display_name` VARCHAR(64)   NOT NULL DEFAULT ''    COMMENT '策略显示名',
  `description`  VARCHAR(255)  NOT NULL DEFAULT ''    COMMENT '策略描述',
  `enabled`      TINYINT       NOT NULL DEFAULT 1     COMMENT '是否启用: 1是 0否',
  `params`       JSON                   DEFAULT NULL  COMMENT '策略参数（JSON，由策略自行解析）',
  `sort_order`   INT           NOT NULL DEFAULT 0     COMMENT '排序',
  `created_at`   DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`   DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`strategy_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='策略配置表';


-- =============================================================
-- 4. 极值策略极值记录表（单表记录所有股票的周期边界和高低值）
-- =============================================================
CREATE TABLE IF NOT EXISTS `strategy_extreme_record` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '极值记录ID',
  `code` VARCHAR(16) NOT NULL COMMENT '股票代码',
  `trade_date` DATE NOT NULL COMMENT '极值或状态实际发生日期',
  `record_type` VARCHAR(16) NOT NULL COMMENT 'cycle_start/high_start/cycle_high/cycle_reset/warning/rebuy',
  `cycle_no` INT NOT NULL COMMENT '股票内周期编号，正式周期从1递增',
  `is_latest_extreme` TINYINT NOT NULL DEFAULT 0 COMMENT '本周期最终高低点1，其余事件0',
  `price` DECIMAL(16,6) NOT NULL COMMENT '极值或事件触发价格',
  `close_price` DECIMAL(16,6) NOT NULL COMMENT '发生日收盘价',
  `reason` VARCHAR(512) NOT NULL COMMENT '触发原因及判断数值',
  `execution_date` DATE DEFAULT NULL COMMENT '次一有效交易日成交日期',
  `execution_price` DECIMAL(16,6) DEFAULT NULL COMMENT '真实前复权开盘成交价',
  `trade_no` INT UNSIGNED DEFAULT NULL COMMENT '单股成交序号',
  `trade_qty` INT UNSIGNED DEFAULT NULL COMMENT '本笔成交股数',
  `trade_amount` DECIMAL(20,6) DEFAULT NULL COMMENT '本笔成交额',
  `position_qty_after` INT UNSIGNED DEFAULT NULL COMMENT '成交后持仓股数',
  `cash_after` DECIMAL(20,6) DEFAULT NULL COMMENT '成交后现金',
  `realized_pnl` DECIMAL(20,6) DEFAULT NULL COMMENT '卖出已实现盈亏',
  `recorded_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '数据库记录时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_extreme_record_execution_date` (`code`, `execution_date`),
  KEY `idx_extreme_record_code_date` (`code`, `trade_date`, `id`),
  KEY `idx_extreme_record_code_type_date` (`code`, `record_type`, `trade_date`, `id`),
  KEY `idx_extreme_record_cycle_extreme` (`code`, `cycle_no`, `is_latest_extreme`, `record_type`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='极值策略独立极值与状态触发记录';


-- =============================================================
-- 初始化策略配置（策略算法在代码实现，此处仅注册运行时配置）
-- =============================================================
INSERT IGNORE INTO `strategy_config`
  (`strategy_key`, `display_name`, `description`, `enabled`, `sort_order`)
VALUES
  ('extreme_value', '极值策略', '2009年起历史回测、40%区间止损及75%区间重置', 1, 0);


-- 5. 用户账号表
CREATE TABLE IF NOT EXISTS `user_account` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `username` VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `password_hash` VARCHAR(256) NOT NULL,
  `role` ENUM('reader', 'operator') NOT NULL,
  `enabled` TINYINT NOT NULL DEFAULT 1,
  `failed_attempts` INT NOT NULL DEFAULT 0,
  `locked_until` DATETIME DEFAULT NULL,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_username` (`username`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- 6. 用户会话表
CREATE TABLE IF NOT EXISTS `user_session` (
  `token_hash` CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `user_id` BIGINT NOT NULL,
  `expires_at` DATETIME NOT NULL,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`token_hash`),
  KEY `idx_user_id` (`user_id`),
  KEY `idx_expires_at` (`expires_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- 7. 买卖操作确认提醒表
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
