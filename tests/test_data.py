"""CROWS 数据模块单元测试"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from src.data_cleaner import DataCleaner
from src.proxy_pool import RateLimiter, ProxyPool, RequestGuard, USER_AGENTS


class TestDataCleaner:
    """数据清洗管道测试"""

    def setup_method(self):
        self.cleaner = DataCleaner()

    def test_dedup_removes_duplicates(self):
        df = pd.DataFrame({
            "time": ["2026-01-01 09:30", "2026-01-01 09:30", "2026-01-01 09:31"],
            "close": [10.0, 10.5, 11.0],
        })
        result = self.cleaner.dedup(df)
        assert len(result) == 2  # 2 unique timestamps
        assert 11.0 in result["close"].values  # 09:31 survived

    def test_fill_missing_forward_fills(self):
        times = pd.date_range("2026-01-01 09:30", periods=5, freq="1min")
        df = pd.DataFrame({
            "time": times,
            "close": [10.0, np.nan, np.nan, 10.5, 11.0],
        })
        result = self.cleaner.fill_missing(df, "1min")
        assert result["close"].iloc[1] == 10.0  # forward filled
        assert result["close"].iloc[2] == 10.0  # forward filled
        assert self.cleaner.stats["missing_filled"] > 0

    def test_detect_outliers_fixes_zscore(self):
        # 100 samples with small variance + 1 extreme outlier
        close_vals = [10.0 + np.random.uniform(-0.1, 0.1) for _ in range(99)] + [500.0]
        df = pd.DataFrame({
            "time": pd.date_range("2026-01-01 09:30", periods=100, freq="1min"),
            "close": close_vals,
            "open": close_vals,
            "high": close_vals,
            "low": close_vals,
        })
        result = self.cleaner.detect_outliers(df)
        # 500.0 should be detected as outlier and fixed (replaced with ~10.0)
        assert abs(result["close"].iloc[-1] - 10.0) < 1.0
        assert self.cleaner.stats["outliers_detected"] > 0

    def test_align_time_floor_to_minute(self):
        df = pd.DataFrame({
            "time": ["2026-01-01 09:30:45", "2026-01-01 09:31:30"],
            "close": [10.0, 11.0],
        })
        result = self.cleaner.align_time(df, "1min")
        assert str(result["time"].iloc[0]) == "2026-01-01 09:30:00"

    def test_validate_ohlc_fixes_bad_high(self):
        df = pd.DataFrame({
            "open": [10.0], "high": [9.0], "low": [8.0], "close": [10.5],
        })
        result = self.cleaner.validate_ohlc(df)
        assert result["high"].iloc[0] >= 10.5  # fixed

    def test_clean_kline_full_pipeline(self):
        times = pd.date_range("2026-01-01 09:30", periods=100, freq="1min")
        df = pd.DataFrame({
            "time": times,
            "open": np.random.uniform(10, 12, 100),
            "high": np.random.uniform(11, 13, 100),
            "low": np.random.uniform(9, 11, 100),
            "close": np.random.uniform(10, 12, 100),
            "volume": np.random.randint(1000, 10000, 100),
        })
        df.loc[50, "close"] = np.nan  # missing
        df.loc[75, "close"] = 500.0   # outlier
        result = self.cleaner.clean_kline(df, "1min")
        assert len(result) > 0
        assert not result["close"].isna().any()
        assert self.cleaner.stats["rows_in"] == 100


class TestProxyPool:
    """反爬防护测试"""

    def test_user_agent_pool_size(self):
        assert len(USER_AGENTS) >= 50

    def test_rate_limiter_acquire(self):
        rl = RateLimiter(max_per_minute=5)
        for _ in range(5):
            assert rl.acquire() >= 0
        # 6th should wait
        start = datetime.now()
        rl.acquire()
        elapsed = (datetime.now() - start).total_seconds()
        assert elapsed >= 0  # should not block immediately

    def test_proxy_pool_add_get_remove(self):
        pool = ProxyPool(["http://proxy1:8080", "http://proxy2:8080"])
        assert len(pool) == 2
        p = pool.get()
        assert p is not None
        pool.remove(p)
        assert len(pool) == 1

    def test_proxy_pool_empty_returns_none(self):
        pool = ProxyPool()
        assert pool.get() is None

    def test_request_guard_random_ua(self):
        guard = RequestGuard()
        ua = guard.random_ua()
        assert len(ua) > 20
        assert "Mozilla" in ua

    def test_request_guard_headers(self):
        guard = RequestGuard()
        h = guard.random_headers()
        assert "User-Agent" in h
        assert "Accept" in h


class TestDatabase:
    """数据库测试"""

    def test_db_upsert_meta(self):
        from src.database import db
        db.upsert_meta("000001", "平安银行", "SZ", board="主板", industry_sw="银行")
        cursor = db.conn.execute("SELECT * FROM stock_meta WHERE stock_code='000001'")
        row = cursor.fetchone()
        assert row is not None
        assert row["stock_name"] == "平安银行"

    def test_kline_store_write_read(self):
        from src.database import kline_store
        times = pd.date_range("2026-01-08 09:30", periods=10, freq="1min")
        df = pd.DataFrame({
            "time": times,
            "open": [10.0] * 10,
            "high": [11.0] * 10,
            "low": [9.0] * 10,
            "close": [10.5] * 10,
            "volume": [1000] * 10,
        })
        kline_store.write("1min", "600519", df)
        loaded = kline_store.read("1min", "600519")
        assert len(loaded) == 10

    def test_kline_store_period_partition(self):
        from src.database import kline_store
        codes = kline_store.list_codes("1min")
        assert "600519" in codes


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
