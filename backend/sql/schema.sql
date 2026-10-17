-- =============================================================
-- 股票历史数据分析与监控系统 — MySQL 数据库建表脚本
-- 版本: v1.0     适用: MySQL 8.0+
-- 说明: 脚本可重复执行（IF NOT EXISTS / INSERT IGNORE）
-- 设计文档: docs/03-数据库表结构设计.md
-- =============================================================

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

CREATE DATABASE IF NOT EXISTS `stock`
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_0900_ai_ci;

USE `stock`;


-- =============================================================
-- 1. 股票基础信息表
-- =============================================================
CREATE TABLE IF NOT EXISTS `stock` (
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
  `adj_factor`      DECIMAL(16,6)          DEFAULT NULL   COMMENT '后复权总因子 K = 最新交易日 hfq收盘÷不复权收盘（股票级单个标量；查看前复权视图时 OHLC 整体 ÷K 换算）',
  `created_at`      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`code`),
  KEY `idx_industry` (`industry`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='股票基础信息表';


-- =============================================================
-- 2. 交易日历表
-- =============================================================
CREATE TABLE IF NOT EXISTS `trade_calendar` (
  `trade_date` DATE    NOT NULL           COMMENT '交易日期',
  `is_open`    TINYINT NOT NULL DEFAULT 1 COMMENT '是否交易日: 1是 0否',
  PRIMARY KEY (`trade_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='交易日历表';


-- =============================================================
-- 3. 日线行情表（核心大表）
--    主键 (code, trade_date) 聚簇，同一股票数据物理连续
-- =============================================================
CREATE TABLE IF NOT EXISTS `daily_kline` (
  `code`          VARCHAR(16)   NOT NULL               COMMENT '股票代码',
  `trade_date`    DATE          NOT NULL               COMMENT '交易日期',
  `open`          DECIMAL(12,4) NOT NULL               COMMENT '开盘价',
  `high`          DECIMAL(12,4) NOT NULL               COMMENT '最高价',
  `low`           DECIMAL(12,4) NOT NULL               COMMENT '最低价',
  `close`         DECIMAL(12,4) NOT NULL               COMMENT '收盘价',
  `pre_close`     DECIMAL(12,4)          DEFAULT NULL  COMMENT '昨收价',
  `volume`        BIGINT        NOT NULL DEFAULT 0     COMMENT '成交量（股）',
  `amount`        DECIMAL(20,4) NOT NULL DEFAULT 0     COMMENT '成交额（元）',
  `amplitude`     DECIMAL(8,4)           DEFAULT NULL  COMMENT '振幅(%)',
  `pct_chg`       DECIMAL(8,4)           DEFAULT NULL  COMMENT '涨跌幅(%)',
  `chg_amount`    DECIMAL(12,4)          DEFAULT NULL  COMMENT '涨跌额',
  `turnover_rate` DECIMAL(8,4)           DEFAULT NULL  COMMENT '换手率(%)',
  `adj_factor`    DECIMAL(16,6)          DEFAULT NULL  COMMENT '逐日复权因子（预留，未启用；前复权换算统一用 stock.adj_factor 总因子）',
  `source`        VARCHAR(32)   NOT NULL DEFAULT ''    COMMENT '数据来源标识（可插拔数据源）',
  `created_at`    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '写入时间',
  PRIMARY KEY (`code`, `trade_date`),
  KEY `idx_trade_date` (`trade_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='日线行情表';


-- =============================================================
-- 4. 关注股票池表
-- =============================================================
CREATE TABLE IF NOT EXISTS `watchlist` (
  `id`         BIGINT       NOT NULL AUTO_INCREMENT    COMMENT '自增ID',
  `code`       VARCHAR(16)  NOT NULL                   COMMENT '股票代码',
  `group_name` VARCHAR(64)  NOT NULL DEFAULT '默认'     COMMENT '分组名',
  `enabled`    TINYINT      NOT NULL DEFAULT 1         COMMENT '是否参与监控: 1是 0否',
  `remark`     VARCHAR(255) NOT NULL DEFAULT ''        COMMENT '备注',
  `sort_order` INT          NOT NULL DEFAULT 0         COMMENT '排序',
  `created_at` DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_code` (`code`),
  KEY `idx_enabled` (`enabled`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='关注股票池表';


-- =============================================================
-- 5. 采集进度表（断点续传）
-- =============================================================
CREATE TABLE IF NOT EXISTS `collect_progress` (
  `code`             VARCHAR(16)   NOT NULL               COMMENT '股票代码',
  `last_kline_date`  DATE                   DEFAULT NULL  COMMENT '已采集到的最新日线日期（增量起点）',
  `first_kline_date` DATE                   DEFAULT NULL  COMMENT '已采集到的最早日线日期',
  `basic_synced`     TINYINT       NOT NULL DEFAULT 0     COMMENT '基础信息是否已抓取: 1是 0否',
  `status`           VARCHAR(16)   NOT NULL DEFAULT 'pending' COMMENT 'pending/running/success/failed',
  `retry_count`      INT           NOT NULL DEFAULT 0     COMMENT '重试次数',
  `error_msg`        VARCHAR(512)  NOT NULL DEFAULT ''    COMMENT '失败原因',
  `updated_at`       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`code`),
  KEY `idx_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='采集进度表';


-- =============================================================
-- 6. 策略配置表（策略算法在代码，本表只存启用状态与参数）
-- =============================================================
CREATE TABLE IF NOT EXISTS `strategy` (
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
-- 7. 策略计算结果表（含触发阈值，两阶段监控的枢纽）
-- =============================================================
CREATE TABLE IF NOT EXISTS `strategy_result` (
  `id`           BIGINT        NOT NULL AUTO_INCREMENT   COMMENT '自增ID',
  `code`         VARCHAR(16)   NOT NULL                  COMMENT '股票代码',
  `strategy_key` VARCHAR(64)   NOT NULL                  COMMENT '策略标识',
  `trade_date`   DATE          NOT NULL                  COMMENT '计算基准日（基于该日及之前数据算出）',
  `signal`       VARCHAR(32)   NOT NULL DEFAULT ''       COMMENT '信号: buy/sell/hold 等',
  `threshold`    DECIMAL(12,4)          DEFAULT NULL     COMMENT '触发阈值价格',
  `direction`    VARCHAR(8)    NOT NULL DEFAULT 'above'  COMMENT '触发方向: above 现价上穿 / below 现价下穿',
  `base_price`   DECIMAL(12,4)          DEFAULT NULL     COMMENT '计算阈值时的基准价',
  `metrics`      JSON                   DEFAULT NULL     COMMENT '附加指标（最高/最低/均线等，策略自定义）',
  `computed_at`  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '计算时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_code_strategy_date` (`code`, `strategy_key`, `trade_date`),
  KEY `idx_strategy_date` (`strategy_key`, `trade_date`),
  KEY `idx_trade_date` (`trade_date`),
  KEY `idx_code` (`code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='策略计算结果表';


-- =============================================================
-- 8. 极值策略极值记录表（单表记录所有股票的周期边界和高低值）
-- =============================================================
CREATE TABLE IF NOT EXISTS `extreme_record` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '极值记录ID',
  `code` VARCHAR(16) NOT NULL COMMENT '股票代码',
  `cycle_no` INT NOT NULL COMMENT '周期序号：0=初始周期，正式周期从1开始',
  `record_type` VARCHAR(16) NOT NULL COMMENT 'initial_low/cycle_start/high/low/warning/cycle_reset',
  `trade_date` DATE NOT NULL COMMENT '当前高低值或关键节点发生日期',
  `price` DECIMAL(16,6) NOT NULL COMMENT '当前极值或事件触发价格',
  `close_price` DECIMAL(16,6) NOT NULL COMMENT '发生日收盘价',
  `reference_high` DECIMAL(16,6) DEFAULT NULL COMMENT '预警或周期切换使用的最高值',
  `threshold_price` DECIMAL(16,6) DEFAULT NULL COMMENT '预警或周期切换阈值',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '记录首次创建时间',
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '记录更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_extreme_record_code_cycle_type` (`code`, `cycle_no`, `record_type`),
  KEY `idx_extreme_record_code_date` (`code`, `trade_date`),
  KEY `idx_extreme_record_cycle` (`code`, `cycle_no`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='极值策略高低值与关键节点记录表';


-- =============================================================
-- 9. 报警记录表
-- =============================================================
CREATE TABLE IF NOT EXISTS `alert_record` (
  `id`            BIGINT        NOT NULL AUTO_INCREMENT   COMMENT '自增ID',
  `code`          VARCHAR(16)   NOT NULL                  COMMENT '股票代码',
  `code_name`     VARCHAR(64)   NOT NULL DEFAULT ''       COMMENT '股票名称（冗余，避免联表）',
  `strategy_key`  VARCHAR(64)   NOT NULL                  COMMENT '策略标识',
  `strategy_name` VARCHAR(64)   NOT NULL DEFAULT ''       COMMENT '策略名称（冗余）',
  `threshold`     DECIMAL(12,4)          DEFAULT NULL     COMMENT '被触发的阈值价格',
  `direction`     VARCHAR(8)    NOT NULL DEFAULT 'above'  COMMENT '触发方向: above/below',
  `trigger_price` DECIMAL(12,4)          DEFAULT NULL     COMMENT '触发时价格',
  `distance_pct`  DECIMAL(8,4)           DEFAULT NULL     COMMENT '触发时与阈值偏离百分比',
  `signal`        VARCHAR(32)   NOT NULL DEFAULT ''       COMMENT '信号',
  `message`       VARCHAR(512)  NOT NULL DEFAULT ''       COMMENT '报警文案',
  `dedup_key`     VARCHAR(128)  NOT NULL                  COMMENT '去重键: code+strategy+threshold+date',
  `read_status`   TINYINT       NOT NULL DEFAULT 0        COMMENT '已读状态: 0未读 1已读',
  `read_at`       DATETIME               DEFAULT NULL     COMMENT '已读时间',
  `triggered_at`  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '触发时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_dedup` (`dedup_key`),
  KEY `idx_read_status` (`read_status`, `triggered_at`),
  KEY `idx_triggered_at` (`triggered_at`),
  KEY `idx_code` (`code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='报警记录表';


-- =============================================================
-- 10. 任务执行记录表（前端轮询进度）
-- =============================================================
CREATE TABLE IF NOT EXISTS `task_record` (
  `task_id`     VARCHAR(64)   NOT NULL                  COMMENT '任务ID',
  `task_type`   VARCHAR(32)   NOT NULL                  COMMENT '任务类型: collect_kline/collect_basic/run_strategy/screen_active',
  `status`      VARCHAR(16)   NOT NULL DEFAULT 'running' COMMENT 'running/success/failed/cancelled',
  `total`       INT           NOT NULL DEFAULT 0        COMMENT '总数',
  `processed`   INT           NOT NULL DEFAULT 0        COMMENT '已处理数',
  `params`      JSON                   DEFAULT NULL     COMMENT '任务参数',
  `message`     VARCHAR(512)  NOT NULL DEFAULT ''       COMMENT '说明/错误信息',
  `trigger_by`  VARCHAR(16)   NOT NULL DEFAULT 'manual' COMMENT '触发方式: manual/schedule',
  `started_at`  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '开始时间',
  `finished_at` DATETIME               DEFAULT NULL     COMMENT '结束时间',
  PRIMARY KEY (`task_id`),
  KEY `idx_status` (`status`),
  KEY `idx_started_at` (`started_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='任务执行记录表';


-- =============================================================
-- 11. 操作审计日志表
-- =============================================================
CREATE TABLE IF NOT EXISTS `operation_log` (
  `id`          BIGINT       NOT NULL AUTO_INCREMENT       COMMENT '自增ID',
  `operator`    VARCHAR(64)  NOT NULL DEFAULT 'system'     COMMENT '操作者',
  `action`      VARCHAR(64)  NOT NULL                      COMMENT '动作: import_kline/run_strategy/add_watch/set_strategy/export/ack_alert',
  `target_type` VARCHAR(32)  NOT NULL DEFAULT ''           COMMENT '对象类型: stock/strategy/task/system',
  `target_id`   VARCHAR(64)  NOT NULL DEFAULT ''           COMMENT '对象标识',
  `detail`      JSON                  DEFAULT NULL         COMMENT '操作详情',
  `result`      VARCHAR(16)  NOT NULL DEFAULT 'success'    COMMENT 'success/failed',
  `client_ip`   VARCHAR(64)  NOT NULL DEFAULT ''           COMMENT '来源IP',
  `created_at`  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '操作时间',
  PRIMARY KEY (`id`),
  KEY `idx_created_at` (`created_at`),
  KEY `idx_action` (`action`, `created_at`),
  KEY `idx_target` (`target_type`, `target_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='操作审计日志表';


-- =============================================================
-- 视图：每只股票 × 每个策略的最新一条结果
-- =============================================================
CREATE OR REPLACE VIEW `v_latest_strategy_result` AS
SELECT r.*
FROM `strategy_result` r
JOIN (
  SELECT `code`, `strategy_key`, MAX(`trade_date`) AS `max_date`
  FROM `strategy_result`
  GROUP BY `code`, `strategy_key`
) t
  ON  r.`code`         = t.`code`
  AND r.`strategy_key` = t.`strategy_key`
  AND r.`trade_date`   = t.`max_date`;


-- =============================================================
-- 初始化策略配置（策略算法在代码实现，此处仅注册运行时配置）
-- =============================================================
INSERT IGNORE INTO `strategy`
  (`strategy_key`, `display_name`, `description`, `enabled`, `sort_order`)
VALUES
  ('extreme_value', '极值策略', '跟踪 OHLC 极值并计算历史高低点与下跌预警', 1, 0),
  ('take_profit', '止盈策略', '基于持仓成本与近期高点计算止盈阈值', 1, 1),
  ('stop_loss',   '止损策略', '基于持仓成本与回撤幅度计算止损阈值', 1, 2),
  ('chase_high',  '追高策略', '识别放量突破，计算追高介入阈值',     0, 3),
  ('dip_buy',     '抄底策略', '识别超跌回踩，计算抄底介入阈值',     0, 4);


SET FOREIGN_KEY_CHECKS = 1;

-- 已移除的行情概览、实时监控、报警、任务与操作日志模块不再保留对应表。
DROP TABLE IF EXISTS `alert_record`;
DROP TABLE IF EXISTS `task_record`;
DROP TABLE IF EXISTS `operation_log`;

-- 初始化完成
