"""应用配置，通过环境变量 STOCK_* 覆盖"""
from pydantic_settings import BaseSettings
from pydantic import Field


class Settings(BaseSettings):
    app_name: str = "股票分析监控系统"

    # 数据库
    mysql_host: str = "127.0.0.1"
    mysql_port: int = 3306
    mysql_user: str = "stock_app"
    mysql_password: str = "stock_app"
    mysql_db: str = "stock"

    session_hours: int = Field(default=12, ge=1, le=168)
    session_cookie_secure: bool = False

    # 数据源（可插拔，当前为腾讯自选股）
    datasource: str = "tencent_ws"

    # 监控轮询间隔（秒）
    poll_interval: int = 5
    # 活跃集筛选间隔（秒）
    active_set_interval: int = 120
    # 「接近阈值」的接近度（如 0.02 = ±2%）
    near_threshold: float = 0.02

    class Config:
        env_prefix = "STOCK_"


settings = Settings()
