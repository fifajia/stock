"""策略抽象接口与结果模型。所有策略实现统一继承 Strategy。"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import pandas as pd


@dataclass
class StrategyResult:
    """单个策略对单只股票的计算结果"""

    code: str                      # 股票代码
    strategy: str                  # 策略名
    signal: str                    # 信号类型（买入/卖出/持有等）
    threshold: float               # 触发阈值价格
    direction: str                 # 触发方向：above / below
    metrics: dict[str, Any] = field(default_factory=dict)  # 附加指标
    computed_at: datetime = field(default_factory=datetime.now)


class Strategy(ABC):
    """策略抽象接口（插件式）"""

    name: str = "base"

    @abstractmethod
    def analyze(
        self,
        kline: pd.DataFrame,
        basic: dict[str, Any],
        config: dict[str, Any] | None = None,
    ) -> StrategyResult:
        """基于单只股票的日线 + 基础信息计算，返回信号与阈值"""
