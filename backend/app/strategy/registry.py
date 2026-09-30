"""策略插件注册表：配置编辑元数据与配置校验均由策略插件提供。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from app.strategy.strategies.extreme_value import parse_config as parse_extreme_config


ConfigParser = Callable[[dict[str, Any]], dict[str, Any]]


@dataclass(frozen=True)
class StrategyDefinition:
    key: str
    display_name: str
    description: str
    documentation: str
    editor_template: str = "json"
    fields: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    default_config: dict[str, Any] = field(default_factory=dict)
    parse_config: ConfigParser | None = None

    def validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
        if self.parse_config is None:
            return config
        return self.parse_config(config)


def _json_config(config: dict[str, Any]) -> dict[str, Any]:
    return config


DEFINITIONS: dict[str, StrategyDefinition] = {
    "extreme_value": StrategyDefinition(
        key="extreme_value",
        display_name="极值策略",
        description="跟踪每日 OHLC 极值，迭代计算历史高低点与下跌预警。",
        documentation="每日最高值=max(开盘、最高、最低、收盘)，每日最低值=min(开盘、最高、最低、收盘)。首次达到最低值×初始最高倍数后建立最高值；之后只有跌至最高值×最低更新比例才更新最低值，创新高则更新最高值。",
        editor_template="extreme_value",
        fields=(
            {"key": "initial_high_multiple", "label": "初始最高倍数", "type": "number", "required": True, "description": "最低值的多少倍确认第一个最高值"},
            {"key": "low_update_ratio", "label": "最低值更新比例", "type": "number", "required": True, "description": "价格跌至最高值的该比例时允许更新最低值"},
            {"key": "warning_ratio", "label": "下跌预警比例", "type": "number", "required": True, "description": "首次触及最高值的该比例时记录预警"},
        ),
        default_config={"initial_high_multiple": 2.2, "low_update_ratio": 0.30, "warning_ratio": 0.65},
        parse_config=parse_extreme_config,
    ),
    "take_profit": StrategyDefinition(
        key="take_profit",
        display_name="止盈策略",
        description="基于策略自身配置计算止盈阈值。",
        documentation="配置字段由止盈策略解析器定义；保存前会经过策略校验。",
        parse_config=_json_config,
    ),
    "stop_loss": StrategyDefinition(
        key="stop_loss",
        display_name="止损策略",
        description="基于策略自身配置计算止损阈值。",
        documentation="配置字段由止损策略解析器定义；保存前会经过策略校验。",
        parse_config=_json_config,
    ),
    "chase_high": StrategyDefinition(
        key="chase_high",
        display_name="追高策略",
        description="基于策略自身配置识别突破并计算阈值。",
        documentation="配置字段由追高策略解析器定义；保存前会经过策略校验。",
        parse_config=_json_config,
    ),
    "dip_buy": StrategyDefinition(
        key="dip_buy",
        display_name="抄底策略",
        description="基于策略自身配置识别超跌并计算阈值。",
        documentation="配置字段由抄底策略解析器定义；保存前会经过策略校验。",
        parse_config=_json_config,
    ),
}


def get_definition(key: str, row: dict[str, Any]) -> StrategyDefinition:
    """数据库已有但代码尚未注册的策略仍可被管理。"""
    return DEFINITIONS.get(
        key,
        StrategyDefinition(
            key=key,
            display_name=row.get("display_name") or key,
            description=row.get("description") or "暂无策略说明。",
            documentation="该策略尚未提供专属编辑模板，将使用 JSON 编辑器。",
        ),
    )
