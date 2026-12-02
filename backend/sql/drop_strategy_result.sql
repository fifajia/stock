-- 删除未接入业务的通用策略结果表及其最新结果视图。
-- 执行前确认没有外部任务依赖这两个对象。
USE `stock`;

DROP VIEW IF EXISTS `v_latest_strategy_result`;
DROP TABLE IF EXISTS `strategy_result`;
