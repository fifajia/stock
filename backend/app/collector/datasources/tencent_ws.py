"""腾讯自选股数据源实现。

基于腾讯公开行情接口，零第三方 HTTP 依赖（urllib 即可），
实现 DataSource 抽象接口。后续接入其他数据源时新增一个文件即可。

接口清单（均已实测，2026-08 验证）：
- 日K线:  https://web.ifzq.gtimg.cn/appstock/app/fqkline/get
          param=code,day,start,end,count,fq  （count 上限 640，需翻页）
          返回 data[code].qfqday（前复权）/ .hfqday（后复权）/ .day（不复权/指数）
          每行: [日期, 开盘, 收盘, 最高, 最低, 成交量(手)]
- 实时行情: https://qt.gtimg.cn/q=code1,code2,...   （GBK 编码，~ 分隔 88 字段）
- 分时:    https://web.ifzq.gtimg.cn/appstock/app/minute/query?code=xxx
          每行: [时间HHMM, 价格, 累计成交量(手), 累计成交额]
"""
from __future__ import annotations

import time
import urllib.request
from typing import Any

import pandas as pd

from app.collector.datasources.base import DataSource

# 行情接口地址
KLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
MINUTE_URL = "https://web.ifzq.gtimg.cn/appstock/app/minute/query"
QUOTE_URL = "https://qt.gtimg.cn/q="

# 腾讯接口单次返回的 K 线根数上限（实测传 2000 也只返回 640）
MAX_KLINE_COUNT = 640

# K线行内索引: [0]日期 [1]开盘 [2]收盘 [3]最高 [4]最低 [5]成交量(手)
_I_DATE, _I_OPEN, _I_CLOSE, _I_HIGH, _I_LOW, _I_VOL = range(6)

_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def normalize_code(code: str) -> str:
    """代码归一化: '600000' -> 'sh600000'（数字则按首位数推断市场）。"""
    code = code.strip().lower()
    if code.startswith(("sh", "sz", "bj", "hk", "us")):
        return code
    if code.isdigit():
        if code.startswith(("4", "8", "9")):
            return f"bj{code}"
        if code.startswith(("5", "6", "9")):
            return f"sh{code}"
        if code.startswith(("0", "1", "2", "3")):
            return f"sz{code}"
    raise ValueError(f"无法识别的股票代码: {code!r}，请使用如 sh600000 / sz000001 / 600000 格式")


class TencentWSDataSource(DataSource):
    """腾讯自选股数据源"""

    name = "tencent_ws"

    def __init__(self, timeout: int = 15, retries: int = 3, retry_delay: float = 1.0) -> None:
        self.timeout = timeout
        self.retries = retries
        self.retry_delay = retry_delay

    # ------------------------------------------------------------------
    # HTTP 基础
    # ------------------------------------------------------------------
    def _http_get(self, url: str, encoding: str = "utf-8") -> str:
        """GET 请求，带重试，返回文本。"""
        last_err: Exception | None = None
        for i in range(self.retries):
            try:
                req = urllib.request.Request(url, headers=_UA)
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return resp.read().decode(encoding, errors="replace")
            except Exception as e:  # noqa: BLE001 - 网络异常统一重试
                last_err = e
                if i < self.retries - 1:
                    time.sleep(self.retry_delay * (i + 1))
        raise ConnectionError(f"请求失败(重试{self.retries}次): {url} -> {last_err}")

    def _http_get_json(self, url: str) -> dict:
        import json

        text = self._http_get(url)
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise ValueError(f"返回非 JSON: {url} -> {text[:200]}") from e

    # ------------------------------------------------------------------
    # 基础信息
    # ------------------------------------------------------------------
    @staticmethod
    def _market_of(code: str) -> str:
        if code.startswith("sh"):
            return "SH"
        if code.startswith("sz"):
            return "SZ"
        if code.startswith("bj"):
            return "BJ"
        if code.startswith("hk"):
            return "HK"
        if code.startswith("us"):
            return "US"
        return ""

    def get_stock_list(self) -> list[dict]:
        """腾讯无公开的全市场列表接口，股票池由 stock 表驱动，此处返回空。"""
        return []

    def get_basic_info(self, code: str) -> dict[str, Any]:
        """获取基础信息（名称/市场/市值/换手率）。

        说明: qt 行情接口不提供行业与上市日期，industry/listing_date 留空，
        后续有需要可从 F10 类接口补充。
        """
        code = normalize_code(code)
        q = self.get_realtime_quote([code]).get(code, {})
        if not q:
            return {}
        from datetime import datetime

        return {
            "code": code,
            "name": q.get("name", ""),
            "market": self._market_of(code),
            "exchange": "上交所" if code.startswith("sh") else "深交所" if code.startswith("sz") else "",
            "industry": "",
            "listing_date": None,
            "total_share": q.get("total_share"),
            "float_share": q.get("float_share"),
            "basic_synced_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    # ------------------------------------------------------------------
    # 实时行情（批量）
    # ------------------------------------------------------------------
    def get_realtime_quote(self, codes: list[str]) -> dict[str, dict[str, Any]]:
        """批量获取实时行情。

        qt.gtimg.cn 返回 GBK 文本，每行 v_code="f0~f1~...~f87"。
        实测字段索引: [1]名称 [3]现价 [4]昨收 [5]今开 [6]成交量(手)
                      [33]最高 [34]最低 [38]换手率(%) [44]流通市值(亿) [45]总市值(亿)
        """
        codes = [normalize_code(c) for c in codes]
        if not codes:
            return {}
        text = self._http_get(QUOTE_URL + ",".join(codes), encoding="gbk")
        result: dict[str, dict[str, Any]] = {}
        for line in text.strip().split(";"):
            line = line.strip()
            if not line or "=" not in line:
                continue
            key, val = line.split("=", 1)
            code = key[2:]  # 去掉 "v_" 前缀
            f = val.strip('"').split("~")
            if len(f) < 35:
                continue

            def _f(idx: int) -> float | None:
                v = f[idx] if idx < len(f) else ""
                return float(v) if v else None

            # 市值单位: 亿元
            total_mv = _f(45)
            float_mv = _f(44)
            price = _f(3)
            volume = _f(6)  # 手
            result[code] = {
                "name": f[1] if len(f) > 1 else "",
                "price": price,
                "pre_close": _f(4),
                "open": _f(5),
                "high": _f(33),
                "low": _f(34),
                "turnover_rate": _f(38),
                # 手 -> 股
                "volume": int(volume * 100) if volume is not None else 0,
                "trade_date": f"{f[30][:4]}-{f[30][4:6]}-{f[30][6:8]}" if len(f[30]) >= 8 and f[30][:8].isdigit() else None,
                # 总股本/流通股本(万股) = 市值(亿)*10000 / 现价
                "total_share": round(total_mv * 10000 / price, 2) if (total_mv and price) else None,
                "float_share": round(float_mv * 10000 / price, 2) if (float_mv and price) else None,
                "total_mv": total_mv,
                "float_mv": float_mv,
            }
        return result

    # ------------------------------------------------------------------
    # 日线 K 线（含翻页）
    # ------------------------------------------------------------------
    def get_daily_kline(
        self, code: str, start: str, end: str, fq: str = "hfq"
    ) -> pd.DataFrame:
        """获取日线 K 线（OHLCV）。

        参数:
            code:  归一化代码（sh600000 / sz000001 / sh000001 等）
            start: 起始日期 YYYY-MM-DD（含）
            end:   结束日期 YYYY-MM-DD（含）
            fq:    复权方式 hfq 后复权（默认，价格持续累计分红送转，
                   适合长期收益评估与量化研究）/ qfq 前复权 / "" 不复权
        返回:
            DataFrame 列: trade_date, open, high, low, close, volume(股), source
            按 trade_date 升序，无成交额字段（接口不提供）。
            指数（如 sh000001 / sz399006）无复权概念，接口返回 day，此处自然落到 .day。
        """
        code = normalize_code(code)
        rows: dict[str, list] = {}  # 按日期去重
        page_end = end
        while True:
            param = f"{code},day,{start},{page_end},{MAX_KLINE_COUNT},{fq}"
            url = f"{KLINE_URL}?param={param}"
            data = self._http_get_json(url)
            node = (data.get("data") or {}).get(code) or {}
            # 复权节点: qfq→qfqday, hfq→hfqday, 不复权/指数→day
            node_key = {"qfq": "qfqday", "hfq": "hfqday"}.get(fq, "day")
            arr = node.get(node_key) or node.get("day") or []
            if not arr:
                break
            for row in arr:
                if len(row) >= 6:
                    rows[row[_I_DATE]] = row
            # 返回按日期升序，若最早日期仍晚于 start，说明还有更早数据，向前翻页
            if arr[0][_I_DATE] <= start:
                break
            page_end = (pd.Timestamp(arr[0][_I_DATE]) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")

        if not rows:
            return pd.DataFrame(
                columns=["trade_date", "open", "high", "low", "close", "volume", "source"]
            )

        df = pd.DataFrame(
            [
                {
                    "trade_date": d,
                    "open": float(r[_I_OPEN]),
                    "high": float(r[_I_HIGH]),
                    "low": float(r[_I_LOW]),
                    "close": float(r[_I_CLOSE]),
                    "volume": int(float(r[_I_VOL]) * 100),  # 手 -> 股
                }
                for d, r in rows.items()
            ]
        )
        df["trade_date"] = pd.to_datetime(df["trade_date"])
        df = df.sort_values("trade_date").drop_duplicates("trade_date").reset_index(drop=True)
        # 过滤范围外数据：腾讯接口在无交易日区间（如周末）会返回最后一根，
        # 日期可能早于 start，属于异常行为，必须剔除保证契约（返回 [start, end] 内数据）
        lo, hi = pd.Timestamp(start), pd.Timestamp(end)
        df = df[(df.trade_date >= lo) & (df.trade_date <= hi)].reset_index(drop=True)
        df = df[["trade_date", "open", "high", "low", "close", "volume"]]
        df["source"] = self.name
        return df

    # ------------------------------------------------------------------
    # 分时数据
    # ------------------------------------------------------------------
    def get_minute_data(self, code: str) -> pd.DataFrame:
        """获取当日分时数据。

        返回列: time(HHMM), price, cum_volume(股, 累计), cum_amount(元, 累计)
        """
        code = normalize_code(code)
        url = f"{MINUTE_URL}?code={code}"
        data = self._http_get_json(url)
        node = (((data.get("data") or {}).get(code) or {}).get("data") or {})
        rows = node.get("data") or []
        if not rows:
            return pd.DataFrame(columns=["time", "price", "cum_volume", "cum_amount"])
        # 注意: 接口返回的每行是单个字符串 "0930 9.01 6485 5842985.00"（空格分隔），需 split
        parsed = []
        for r in rows:
            parts = r.split()
            if len(parts) >= 3:
                parsed.append(parts)
        df = pd.DataFrame(
            [
                {
                    "time": p[0],
                    "price": float(p[1]),
                    "cum_volume": int(float(p[2]) * 100),  # 手 -> 股
                    "cum_amount": float(p[3]) if len(p) > 3 else 0.0,
                }
                for p in parsed
            ]
        )
        return df


# 模块级单例，供 collector / monitor 直接引用
tencent_ws = TencentWSDataSource()
