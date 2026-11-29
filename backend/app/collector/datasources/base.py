"""数据源抽象接口。所有数据源实现统一继承 DataSource。"""
from abc import ABC, abstractmethod
from typing import Any

import pandas as pd


class DataSource(ABC):
    """股票数据源抽象接口（可插拔）"""

    @abstractmethod
    def get_stock_list(self) -> list[dict]:
        """获取股票列表（代码、名称、市场等）"""

    @abstractmethod
    def get_daily_kline(self, code: str, start: str, end: str, fq: str = "hfq") -> pd.DataFrame:
        """获取日线 K 线（OHLCV）"""

    @abstractmethod
    def get_basic_info(self, code: str) -> dict[str, Any]:
        """获取股票基础信息（名称、行业、股本等）"""

    @abstractmethod
    def get_realtime_quote(self, codes: list[str]) -> dict[str, dict[str, Any]]:
        """批量获取实时行情（现价等）"""

    @abstractmethod
    def get_minute_data(self, code: str) -> pd.DataFrame:
        """获取当日分时数据"""
