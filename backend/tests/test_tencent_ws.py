"""数据源适配器冒烟测试：验证腾讯自选股全部接口。

用法:
    cd backend
    python -m tests.test_tencent_ws   （需已安装 pandas / pymysql）
"""
from app.collector.datasources.tencent_ws import TencentWSDataSource, normalize_code

ds = TencentWSDataSource()


def test_normalize():
    print("=== 1) 代码归一化 ===")
    for c in ["600000", "000001", "sh000001", "399006", "688981"]:
        print(f"  {c} -> {normalize_code(c)}")


def test_kline():
    print("\n=== 2) 日K线: 浦发银行 2019-01-01 至今（翻页验证） ===")
    df = ds.get_daily_kline("sh600000", "2019-01-01", "2026-08-30")
    print(f"  行数: {len(df)}  缺失值: {df.isna().sum().sum()}")
    print(f"  首行: {df.iloc[0].to_dict()}")
    print(f"  末行: {df.iloc[-1].to_dict()}")
    sub = df[(df.trade_date >= "2024-01-01") & (df.trade_date <= "2024-01-31")]
    print(f"  2024-01 共 {len(sub)} 根, 价格 {sub.low.min():.3f}~{sub.high.max():.3f}")

    print("\n=== 3) 日K线: 上证指数（指数验证） ===")
    df_idx = ds.get_daily_kline("sh000001", "2026-08-01", "2026-08-30")
    print(f"  行数: {len(df_idx)}, 首行: {df_idx.iloc[0].to_dict()}")


def test_quote():
    print("\n=== 4) 实时行情（股票+指数混搭批量） ===")
    q = ds.get_realtime_quote(["sh600000", "sz000001", "sh000001"])
    for code, v in q.items():
        print(f"  {code}: {v['name']} 现价={v['price']} 最高={v['high']} 最低={v['low']} "
              f"量={v['volume']} 总市值={v['total_mv']}亿 总股本={v['total_share']}万股")


def test_basic():
    print("\n=== 5) 基础信息 ===")
    info = ds.get_basic_info("sh600000")
    for k, v in info.items():
        print(f"  {k} = {v}")


def test_minute():
    print("\n=== 6) 分时数据 ===")
    df = ds.get_minute_data("sh600000")
    print(f"  行数: {len(df)}")
    print(f"  首行: {df.iloc[0].to_dict()}")
    print(f"  末行: {df.iloc[-1].to_dict()}")


if __name__ == "__main__":
    test_normalize()
    test_kline()
    test_quote()
    test_basic()
    test_minute()
    print("\n全部通过 ✅")
