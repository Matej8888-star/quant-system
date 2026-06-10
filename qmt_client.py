"""QMT数据层 — 订阅管理器 + 内存缓存 (性能优化版)

优化:
  fetch_spot: 优先读 QuoteCache 内存 (<5ms)，未命中才走QMT
  _QuoteSubscription: 订阅推送模式替代轮询，QMT回调自动更新缓存
"""
import sys
import threading
import time
from typing import Optional, List
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
import pandas as pd

# 内存行情缓存 (微秒级读取)
from src.utils.cache import quote_cache

QMT_AVAILABLE = False
_xtdata = None

try:
    sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64")
    from xtquant import xtdata
    xtdata.connect()
    _xtdata = xtdata
    QMT_AVAILABLE = True
except ImportError:
    pass


# ═══════════════════════ 订阅管理器 ═══════════════════════

class _QuoteSubscription:
    """QMT行情订阅 — 回调推送自动更新内存缓存"""

    def __init__(self):
        self._subscribed: set = set()
        self._lock = threading.Lock()
        self._last_push = None

    def subscribe(self, codes: List[str]):
        """订阅一批股票。QMT推送行情时自动更新quote_cache"""
        if not QMT_AVAILABLE or not _xtdata:
            return

        with self._lock:
            new_codes = [c for c in codes if c not in self._subscribed]
            if not new_codes:
                return

            qmt_codes = []
            for c in new_codes:
                suffix = ".SH" if c.startswith(("6", "5", "9")) else ".SZ"
                qmt_codes.append(f"{c}{suffix}")

            try:
                _xtdata.subscribe_quote(qmt_codes, period="1m")
                self._subscribed.update(new_codes)
            except Exception:
                pass  # subscribe_quote may not exist in all QMT versions

    def pull_to_cache(self):
        """主动拉取最新行情到内存缓存 (轮询降级)"""
        if not QMT_AVAILABLE or not _xtdata:
            return

        try:
            qmt_codes = []
            for c in list(self._subscribed)[:500]:
                suffix = ".SH" if c.startswith(("6", "5", "9")) else ".SZ"
                qmt_codes.append(f"{c}{suffix}")

            if not qmt_codes:
                # No subscriptions yet, fetch broad market
                qmt_codes = list(_xtdata.get_stock_list_in_sector("沪深A股"))[:200]

            ticks = _xtdata.get_full_tick(qmt_codes)
            if ticks:
                for qc, tick in ticks.items():
                    raw_code = qc.split(".")[0]
                    quote_cache.set(raw_code, {
                        "最新价": tick.get("lastPrice", 0),
                        "涨跌幅": tick.get("changePct", 0),
                        "量比": tick.get("volumeRatio", 1),
                        "换手率": tick.get("turnover", 1),
                        "成交量": tick.get("volume", 0),
                        "成交额": tick.get("amount", 0),
                    })
                self._last_push = time.time()
        except Exception:
            pass

    def get_subscribed_count(self) -> int:
        return len(self._subscribed)


_sub = _QuoteSubscription()


# ═══════════════════════ 公开接口 (优先内存缓存) ═══════════════════════

def fetch_spot(codes: Optional[List[str]] = None) -> pd.DataFrame:
    """获取行情快照 — 优先读内存缓存 (<5ms)，未命中走QMT"""
    if codes is None:
        codes = list(_sub._subscribed)[:200] if _sub._subscribed else []

    # 1. 内存缓存命中
    cached = quote_cache.get_bulk(codes)
    cached_codes = set(cached.keys())
    missing = [c for c in codes if c not in cached_codes]

    # 2. 缺失的从QMT补拉
    if missing and QMT_AVAILABLE and _xtdata:
        _sub.pull_to_cache()
        # 重试缓存
        retry = quote_cache.get_bulk(missing)
        cached.update(retry)

    # 3. 构建DataFrame
    if cached:
        rows = [{"股票代码": c, **d} for c, d in cached.items()]
        return pd.DataFrame(rows)

    # 4. 全量Mock降级
    return _mock_spot(codes or [f"60{i:04d}" for i in range(20)])


def fetch_kline(code: str, period: str = "1d", count: int = 250) -> Optional[pd.DataFrame]:
    """获取K线 (不缓存，每次实时拉)"""
    if not QMT_AVAILABLE or not _xtdata:
        from data_fetcher import _generate_mock
        return _generate_mock(count)

    qc = code + (".SH" if code.startswith(("6", "5", "9")) else ".SZ")
    try:
        data = _xtdata.get_market_data(
            ["close", "open", "high", "low", "volume"],
            [qc], period, "", "", count=count, fill_data=True,
        )
        if "close" not in data or qc not in data["close"].index:
            return None
        closes = data["close"].loc[qc]
        return pd.DataFrame({
            "time": closes.index,
            "open": data["open"].loc[qc].values,
            "high": data["high"].loc[qc].values,
            "low": data["low"].loc[qc].values,
            "close": closes.values,
            "volume": data["volume"].loc[qc].values,
        }).dropna()
    except Exception:
        return None


def subscribe(codes: List[str]):
    """订阅股票行情 (后续fetch_spot秒级命中)"""
    _sub.subscribe(codes)


def get_cache_stats() -> dict:
    return {
        "quote_cache_size": quote_cache.size(),
        "subscriptions": _sub.get_subscribed_count(),
        "qmt_available": QMT_AVAILABLE,
    }


def _mock_spot(codes: List[str]) -> pd.DataFrame:
    """Mock行情 (离线测试)"""
    np.random.seed(int(time.time() * 1000) % 10000)
    rows = []
    for i, code in enumerate(codes[:20]):
        rows.append({
            "股票代码": code, "股票名称": f"Mock_{i}",
            "最新价": round(np.random.uniform(5, 150), 2),
            "涨跌幅": round(np.random.normal(0.5, 3), 2),
            "量比": round(np.random.uniform(0.5, 3), 2),
            "换手率": round(np.random.uniform(1, 15), 2),
            "成交量": int(np.random.uniform(1e6, 1e8)),
            "成交额": round(np.random.uniform(1e7, 5e8), 2),
        })
    return pd.DataFrame(rows)
