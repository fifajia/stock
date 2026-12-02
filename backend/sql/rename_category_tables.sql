-- 已完成 merge_stock_and_kline.sql 的旧七表库执行一次。
-- 仅修改表名；数据库名 stock、字段、索引和数据保持不变。
USE `stock`;

RENAME TABLE
  stock TO stock_info,
  daily_kline TO stock_daily_kline,
  strategy TO strategy_config,
  extreme_record TO strategy_extreme_record,
  app_user TO user_account,
  operation_reminder TO reminder_operation;
