"""QMT数据层 + Mock回退"""
import pandas as pd
import numpy as np
from typing import Optional, List

try:
    from xtquant import xtdata
    QMT_AVAILABLE = True
except ImportError:
    QMT_AVAILABLE = False

MOCK_SEED = [
    {"股票代码": "000381", "名称": " moran股份", "量比": 2.10, "换手率": 7.81, "低位评分": 95.5, "涨跌幅": 3.56, "行业": "沪主板", "最新价": 47.70, "产业链": "半导体材料", "chokepoint环节": "光刻胶"},
    {"股票代码": "000350", "名称": "山东路桥", "量比": 1.77, "换手率": 6.77, "低位评分": 95.5, "涨跌幅": 0.66, "行业": "沪主板", "最新价": 98.52, "产业链": "信创", "chokepoint环节": "数据库"},
    {"股票代码": "002616", "名称": "长青集团", "量比": 1.55, "换手率": 11.91, "低位评分": 95.5, "涨跌幅": 2.99, "行业": "深主板", "最新价": 17.93, "产业链": "光伏储能", "chokepoint环节": "光伏玻璃"},
    {"股票代码": "000168", "名称": "泸州老窖", "量比": 1.78, "换手率": 7.55, "低位评分": 95.5, "涨跌幅": 4.32, "行业": "沪主板", "最新价": 7.00, "产业链": "军工", "chokepoint环节": "雷达电子"},
    {"股票代码": "000988", "名称": "华工科技", "量比": 1.84, "换手率": 8.91, "低位评分": 95.5, "涨跌幅": 4.68, "行业": "沪主板", "最新价": 33.77, "产业链": "AI算力", "chokepoint环节": "光模块"},
    {"股票代码": "002719", "名称": "麦趣尔", "量比": 1.80, "换手率": 5.58, "低位评分": 95.5, "涨跌幅": 2.60, "行业": "深主板", "最新价": 162.47, "产业链": "新能源车", "chokepoint环节": "智能驾驶"},
    {"股票代码": "002439", "名称": "启明星辰", "量比": 1.82, "换手率": 5.36, "低位评分": 95.5, "涨跌幅": 4.52, "行业": "深主板", "最新价": 20.80, "产业链": "信创", "chokepoint环节": "网络安全"},
    {"股票代码": "002973", "名称": "侨银股份", "量比": 1.88, "换手率": 6.86, "低位评分": 95.5, "涨跌幅": 4.63, "行业": "深主板", "最新价": 52.89, "产业链": "商业航天", "chokepoint环节": "地面终端"},
]

def _generate_mock(n: int = 20) -> pd.DataFrame:
    from config import get_stock_chokepoint_info, list_all_chokepoints
    rng = np.random.default_rng(seed=42)
    rows = []
    for s in MOCK_SEED:
        row = s.copy()
        cp = get_stock_chokepoint_info(row["股票代码"])
        row.update({"产业链": cp["industry"], "chokepoint环节": cp["segment"], "主线评分": cp["score"]})
        row["主力价格"] = round(row["最新价"] * (0.93 + hash(row["股票代码"]) % 100 / 5000), 2)
        rows.append(row)
    if n <= 8:
        return pd.DataFrame(rows[:n])
    all_cps = list_all_chokepoints()
    boards = ["沪主板", "深主板", "科创板", "创业板"]
    for i in range(n - 8):
        cp = all_cps[rng.integers(0, len(all_cps))]
        price = round(rng.uniform(5.0, 160.0), 2)
        rows.append({"股票代码": f"{rng.integers(300000, 399999):06d}", "名称": f"测试{i+1:02d}",
                     "量比": round(rng.uniform(1.2, 2.5), 2), "换手率": round(rng.uniform(4.0, 12.0), 2),
                     "低位评分": round(rng.uniform(80.0, 98.0), 1), "涨跌幅": round(rng.uniform(0.5, 5.0), 2),
                     "行业": boards[rng.integers(0, 4)], "最新价": price, "产业链": cp[0], "chokepoint环节": cp[1],
                     "主线评分": cp[2], "主力价格": round(price * rng.uniform(0.93, 0.97), 2)})
    return pd.DataFrame(rows)

def fetch_spot(codes: Optional[List[str]] = None) -> pd.DataFrame:
    if not QMT_AVAILABLE:
        return _generate_mock(20)
    try:
        qmt_codes = codes if codes else list(xtdata.get_stock_list_in_sector("沪深A股"))
        ticks = xtdata.get_full_tick(qmt_codes)
        if not ticks:
            return _generate_mock(20)
        df = pd.DataFrame.from_dict(ticks, orient="index").reset_index()
        col_map = {"lastPrice": "最新价", "open": "今开", "high": "最高", "low": "最低", "lastClose": "昨收",
                   "volume": "成交量", "amount": "成交额", "changePct": "涨跌幅", "amplitude": "振幅",
                   "volumeRatio": "量比", "turnover": "换手率", "speed": "涨速", "pe": "市盈率-动态",
                   "pb": "市净率", "totalMV": "总市值", "floatMV": "流通市值", "limitUpCount": "连板数",
                   "lockFund": "封单资金", "firstLimitTime": "首次封板时间", "lastLimitTime": "最后封板时间"}
        for k, v in col_map.items():
            if k in df.columns:
                df[v] = pd.to_numeric(df[k], errors="coerce")
        return df[df["最新价"].notna() & (df["最新价"] > 0)].copy()
    except Exception as e:
        print(f"[WARN] QMT失败({e})，Mock回退")
        return _generate_mock(20)

def fetch_index_quotes() -> pd.DataFrame:
    return fetch_spot(["000001.SH", "399001.SZ", "399006.SZ"]) if QMT_AVAILABLE else pd.DataFrame()

def fetch_limit_pool() -> pd.DataFrame:
    if not QMT_AVAILABLE:
        return pd.DataFrame()
    try:
        codes = list(xtdata.get_stock_list_in_sector("涨停池"))
        return fetch_spot(codes) if codes else pd.DataFrame()
    except:
        return pd.DataFrame()
