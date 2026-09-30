"""MySQL 连接管理（pymysql，原生 SQL）

约定：所有带用户输入的查询必须参数化（cursor.execute(sql, params)），严禁字符串拼接。
"""
from pymysql import connect
from pymysql.connections import Connection
from pymysql.cursors import DictCursor

from app.core.config import settings


def get_connection() -> Connection:
    """获取数据库连接"""
    return connect(
        host=settings.mysql_host,
        port=settings.mysql_port,
        user=settings.mysql_user,
        password=settings.mysql_password,
        database=settings.mysql_db,
        cursorclass=DictCursor,
        charset="utf8mb4",
    )
