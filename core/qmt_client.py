"""QMT Client — QMT real-time + akshare + mock fallback with retry."""
import sys
import time
import functools
import numpy as np
import pandas as pd
from pathlib import Path
from datetime import datetime
import logging

logger = logging.getLogger(__name__)

sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64")


def retry(max_retries=3, delay=1):
    """API retry decorator with exponential backoff."""
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            for i in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    if i == max_retries - 1:
                        logger.error(f"{func.__name__} failed after {max_retries} retries: {e}", exc_info=True)
                        raise
                    time.sleep(delay * (2 ** i))
            return None
        return wrapper
    return decorator


class QMTClient:
    """Unified market data client."""

    def __init__(self):
        self.available = False
        self._xtdata = None
        try:
            from xtquant import xtdata
            xtdata.connect()
            self._xtdata = xtdata
            self.available = True
            logger.info("QMT connected")
        except Exception:
            logger.warning("QMT unavailable — using mock")

    def get_realtime_quotes(self, codes=None):
        """Get latest price/change/volume. Returns {code: {...}}."""
        quotes = {}

        # Try akshare (market hours only)
        try:
            import akshare as ak
            df = ak.stock_zh_a_spot_em()
            df["代码"] = df["代码"].astype(str).str.zfill(6)
            spot = df.set_index("代码")
            target = codes if codes else spot.index[:200].tolist()
            for code in target:
                if code in spot.index:
                    row = spot.loc[code]
                    quotes[code] = {
                        "最新价": float(row["最新价"]),
                        "涨跌幅": float(row["涨跌幅"]),
                        "量比": float(row.get("量比", 1)),
                        "换手率": float(row.get("换手率", 1)),
                        "成交额": float(row.get("成交额", 0)),
                    }
            if quotes:
                logger.info(f"akshare: {len(quotes)} quotes")
                return quotes
        except Exception as e:
            logger.debug(f"akshare unavailable: {e}")

        # Try QMT daily close
        if self.available and self._xtdata:
            try:
                if codes is None:
                    codes = []
                for code in codes:
                    qc = code + (".SH" if code.startswith(("6", "5")) else ".SZ")
                    try:
                        d = self._xtdata.get_market_data(
                            ["close", "open", "volume"],
                            [qc], "1d", "", "", count=2, fill_data=True,
                        )
                        if "close" in d and qc in d["close"].index:
                            closes = d["close"].loc[qc].values
                            opens = d["open"].loc[qc].values
                            vols = d["volume"].loc[qc].values
                            if len(closes) >= 1:
                                px = float(closes[-1])
                                prev = float(closes[-2]) if len(closes) >= 2 else float(opens[-1])
                                chg = (px - prev) / prev * 100 if prev > 0 else 0
                                vol_r = float(vols[-1] / np.mean(vols[-6:-1])) if len(vols) >= 6 and np.mean(vols[-6:-1]) > 0 else 1.0
                                quotes[code] = {"最新价": round(px, 2), "涨跌幅": round(chg, 2),
                                                "量比": round(vol_r, 2), "换手率": 1.0, "成交额": 0}
                    except Exception:
                        pass
                if quotes:
                    logger.info(f"QMT: {len(quotes)} quotes")
                    return quotes
            except Exception as e:
                logger.warning(f"QMT quote failed: {e}")

        # Mock fallback
        return self._mock_quotes(codes)

    def _mock_quotes(self, codes):
        np.random.seed(42)
        codes = codes or [f"600{i:04d}" for i in range(10)]
        quotes = {}
        for code in codes:
            quotes[code] = {"最新价": round(np.random.uniform(10, 100), 2),
                           "涨跌幅": round(np.random.normal(0, 3), 2),
                           "量比": round(np.random.uniform(0.5, 3), 2),
                           "换手率": round(np.random.uniform(1, 15), 2),
                           "成交额": round(np.random.uniform(1, 50), 2)}
        return quotes

    def get_kline_data(self, code, period="1d", count=60):
        """Get kline OHLCV data. Returns DataFrame."""
        qc = code + (".SH" if code.startswith(("6", "5")) else ".SZ")

        if self.available and self._xtdata:
            try:
                d = self._xtdata.get_market_data(
                    ["close", "open", "high", "low", "volume"],
                    [qc], period, "", "", count=count, fill_data=True,
                )
                if "close" in d and qc in d["close"].index:
                    closes = d["close"].loc[qc].values
                    opens = d["open"].loc[qc].values
                    highs = d["high"].loc[qc].values
                    lows = d["low"].loc[qc].values
                    vols = d["volume"].loc[qc].values
                    times = [f"T{i}" for i in range(len(closes))]
                    return pd.DataFrame({"time": times, "open": opens, "high": highs,
                                         "low": lows, "close": closes, "volume": vols})
            except Exception as e:
                logger.warning(f"QMT kline {code} failed: {e}")

        # Mock kline
        np.random.seed(hash(code) % 10000)
        base = np.random.uniform(10, 100)
        closes = base + np.cumsum(np.random.normal(0, 1, count))
        opens = closes + np.random.normal(0, 0.5, count)
        highs = np.maximum(opens, closes) + np.abs(np.random.normal(0, 0.5, count))
        lows = np.minimum(opens, closes) - np.abs(np.random.normal(0, 0.5, count))
        return pd.DataFrame({"time": [f"T{i}" for i in range(count)],
                             "open": opens, "high": highs, "low": lows,
                             "close": closes, "volume": np.random.uniform(1e6, 1e7, count)})


qmt_client = QMTClient()
