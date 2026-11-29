"""策略插件注册表：配置编辑元数据与配置校验均由策略插件提供。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from app.strategy.strategies.extreme_value import TEMPLATE, parse_config as parse_extreme_config


ConfigParser = Callable[[dict[str, Any]], dict[str, Any]]


@dataclass(frozen=True)
class StrategyDefinition:
    key: str
    display_name: str
    description: str
    params: dict[str, dict[str, Any]] = field(default_factory=dict)
    parse_config: ConfigParser | None = None

    def template(self, values: dict[str, Any]) -> dict[str, Any]:
        return {
            "strategy_key": self.key,
            "strategy_name": self.display_name,
            "description": self.description,
            "params": {key: param | {"value": values.get(key, param["default"])}
                       for key, param in self.params.items()},
        }

    def validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
        if self.parse_config is None:
            return config
        return self.parse_config(config)


DEFINITIONS: dict[str, StrategyDefinition] = {
    "extreme_value": StrategyDefinition(
        key="extreme_value",
        display_name="极值策略",
        description=TEMPLATE["description"],
        params=TEMPLATE["params"],
        parse_config=parse_extreme_config,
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
        ),
    )
