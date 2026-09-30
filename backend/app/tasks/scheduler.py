"""定时任务调度（APScheduler）。

- 交易日收盘后增量采集日线（周一至周五 18:00，A股 15:00 收盘）
- 每周六同步基础信息
- 通过 main.py 的 lifespan 在应用启动时挂载

调度器单例保护：以 127.0.0.1 哨兵端口实现跨进程互斥，
即使 uvicorn --reload / --workers 多进程同时执行 lifespan，
也只有一个进程真正启动 APScheduler，避免定时任务重复触发。
"""
from __future__ import annotations

import logging
import socket
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.collector.service import collector

logger = logging.getLogger(__name__)

# 调度器进程级单例锁端口（仅监听不接受连接，无业务流量）
_SINGLETON_PORT = 18765

_scheduler: BackgroundScheduler | None = None
_lock_sock: socket.socket | None = None


def _acquire_singleton() -> bool:
    """尝试占用单例端口；成功返回 True（本进程为唯一调度者）。"""
    global _lock_sock
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", _SINGLETON_PORT))
        s.listen(1)
        _lock_sock = s
        return True
    except OSError:
        s.close()
        _lock_sock = None
        return False


def _job_collect_kline() -> None:
    """增量采集 watchlist 全部股票日线（断点续传）。"""
    try:
        result = collector.collect_all()
        logger.info("定时增量采集完成: %s", result)
    except Exception as e:  # noqa: BLE001
        logger.exception("定时增量采集失败: %s", e)


def _job_sync_basic() -> None:
    """同步全部基础信息。"""
    try:
        result = collector.sync_basic_all()
        logger.info("基础信息同步完成: %s", result)
    except Exception as e:  # noqa: BLE001
        logger.exception("基础信息同步失败: %s", e)


def start_scheduler() -> BackgroundScheduler | None:
    """启动后台调度器（幂等，重复调用返回已有实例；跨进程仅一份）。

    返回 None 表示本进程未抢到单例锁（已有其他进程在跑调度）。
    """
    global _scheduler
    if _scheduler is not None:
        return _scheduler
    if not _acquire_singleton():
        logger.warning(
            "检测到已有调度器实例（单例端口 %s 被占用），本进程跳过调度启动",
            _SINGLETON_PORT,
        )
        return None

    sched = BackgroundScheduler(timezone="Asia/Shanghai")
    # 每个交易日收盘后增量采集（18:00，留出行情源数据刷新时间）
    sched.add_job(
        _job_collect_kline,
        CronTrigger(day_of_week="mon-fri", hour=18, minute=0),
        id="collect_kline_daily",
        replace_existing=True,
        misfire_grace_time=3600,
    )
    # 每周六上午同步基础信息
    sched.add_job(
        _job_sync_basic,
        CronTrigger(day_of_week="sat", hour=10, minute=0),
        id="sync_basic_weekly",
        replace_existing=True,
        misfire_grace_time=3600,
    )
    sched.start()
    _scheduler = sched
    logger.info("定时调度已启动: 交易日18:00增量采集 / 周六10:00同步基础信息")
    return sched


def stop_scheduler() -> None:
    """停止调度器并释放单例锁（应用退出时调用）。"""
    global _scheduler, _lock_sock
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
    if _lock_sock is not None:
        try:
            _lock_sock.close()
        except OSError:
            pass
        _lock_sock = None
