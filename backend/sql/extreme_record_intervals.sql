-- 仅用于旧算法切换，执行一次；旧算法结果需重新计算。
DELETE FROM extreme_record;
UPDATE strategy SET params = JSON_SET(COALESCE(params, JSON_OBJECT()), '$.interval_percent', 25, '$.initial_high_multiple', 2.2, '$.cycle_reset_drop_percent', 70) WHERE strategy_key = 'extreme_value';
