"""A股行情数据读取底层 — 下载、过滤、缓存、增量更新"""
import pickle
from datetime import datetime, timedelta
from pathlib import Path

import akshare as ak
import pandas as pd

CACHE = Path(__file__).parent / "cache"
TODAY = datetime.now().strftime("%Y%m%d")
COL_MAP = {
    "日期": "date", "开盘": "open", "最高": "high",
    "最低": "low", "收盘": "close", "成交量": "volume", "成交额": "amount",
}
_OUTPUT_COLS = ["date", "open", "high", "low", "close", "volume", "amount",
                "code", "name", "total_mv", "float_mv"]


def _save(name, obj):
    CACHE.mkdir(parents=True, exist_ok=True)
    with open(CACHE / name, "wb") as f:
        pickle.dump(obj, f)


def _load(name):
    p = CACHE / name
    if p.exists():
        with open(p, "rb") as f:
            return pickle.load(f)
    return None


def get_stock_list():
    """全A股列表 + 市值快照，自动缓存"""
    df = _load("stock_list.pkl")
    if df is not None:
        return df
    df = ak.stock_zh_a_spot_em()
    df = df.rename(columns={
        "代码": "code", "名称": "name",
        "总市值": "total_mv", "流通市值": "float_mv",
    })
    _save("stock_list.pkl", df)
    return df


def _valid(row):
    """过滤 ST/退市/北交所/B股"""
    name, code = row["name"], row["code"]
    if "ST" in name or "退" in name:
        return False
    return not code.startswith(("8", "9"))


def _fetch_one(code, start="19900101", end=None):
    """拉取单只个股日线前复权数据"""
    try:
        df = ak.stock_zh_a_hist(
            symbol=code, period="daily",
            start_date=start, end_date=end or TODAY, adjust="qfq",
        )
        return df.rename(columns=COL_MAP) if not df.empty else None
    except Exception:
        return None


def _add_meta(df, row):
    """附加 code/name/市值 并规整列顺序"""
    df["code"] = row["code"]
    df["name"] = row["name"]
    df["total_mv"] = row.get("total_mv")
    df["float_mv"] = row.get("float_mv")
    return df[[c for c in _OUTPUT_COLS if c in df.columns]]


def fetch_all_kline():
    """拉取全市场日线前复权数据，自动过滤 + 缓存

    Returns:
        dict[str, DataFrame]: {股票代码: DataFrame}
        每只 DataFrame 列: date, open, high, low, close, volume, amount,
                          code, name, total_mv, float_mv
    """
    cache = _load("kline_all.pkl")
    if cache is not None:
        return cache
    stocks = get_stock_list()
    result = {}
    for _, r in stocks.iterrows():
        if not _valid(r):
            continue
        df = _fetch_one(r["code"])
        if df is None or len(df) < 60:
            continue
        if df.iloc[-1]["volume"] == 0:
            continue
        result[r["code"]] = _add_meta(df, r)
    _save("kline_all.pkl", result)
    return result


def update_kline(days=5):
    """增量更新缓存：只拉取最近 N 天数据合并

    Args:
        days: 拉取最近多少天的数据，默认5个交易日
    Returns:
        dict[str, DataFrame]: 更新后的全量数据
    """
    kline = _load("kline_all.pkl")
    if kline is None:
        return fetch_all_kline()
    start = (datetime.now() - timedelta(days=days + 10)).strftime("%Y%m%d")
    stocks = get_stock_list()
    for _, r in stocks.iterrows():
        if not _valid(r):
            continue
        code = r["code"]
        new = _fetch_one(code, start)
        if new is None or new.empty:
            continue
        if code in kline:
            merged = pd.concat([kline[code], new])
            kline[code] = _add_meta(
                merged.drop_duplicates("date").sort_values("date").reset_index(drop=True), r
            )
        else:
            full = _fetch_one(code)
            if full is not None and len(full) >= 60:
                kline[code] = _add_meta(full, r)
    _save("kline_all.pkl", kline)
    return kline


# ——— 便捷函数 ———
def codes():
    """返回缓存中所有股票代码列表"""
    kline = _load("kline_all.pkl")
    return sorted(kline.keys()) if kline else []


def get(code):
    """按代码取单只股票 DataFrame"""
    kline = _load("kline_all.pkl")
    return kline.get(code) if kline else None


if __name__ == "__main__":
    print("正在拉取全市场日线数据（首次运行较慢，约需几分钟）...")
    data = fetch_all_kline()
    print(f"共 {len(data)} 只股票")
    for code, df in list(data.items())[:3]:
        print(f"\n{code} {df.iloc[0]['name']} — {len(df)} 条记录")
        print(df.head(2).to_string())
