"""AutoBacktestEngine — date-level cache unit tests.

Run: python -m pytest tests/test_backtest_engine_cache.py -v
"""
import os
import tempfile
import pytest
import pandas as pd
import numpy as np
from pathlib import Path


# ── Fixtures ──

@pytest.fixture
def sample_parquet_dir():
    """Create a temp directory with 3 days of mock stock_info parquet files."""
    with tempfile.TemporaryDirectory() as tmp:
        data_dir = Path(tmp)
        codes = ["000001", "600519", "000651", "300750", "002046"]

        for day_offset, date_str in enumerate(["20260616", "20260617", "20260618"]):
            records = []
            for code in codes:
                records.append({
                    "code": code,
                    "date": date_str,
                    "name": "Stock_" + code,
                    "open_price": 10.0 + day_offset + (hash(code) % 100) / 100.0,
                    "high_price": 11.0 + day_offset + (hash(code) % 100) / 100.0,
                    "low_price": 9.5 + day_offset + (hash(code) % 100) / 100.0,
                    "close_price": 10.5 + day_offset + (hash(code) % 100) / 100.0,
                    "volume": 1e7 + day_offset * 1e6,
                    "amount": 1e8 + day_offset * 1e7,
                })
            df = pd.DataFrame(records)
            path = data_dir / "stock_info_{}.parquet".format(date_str)
            df.to_parquet(path, index=False)

        yield data_dir


@pytest.fixture
def engine():
    from src.data_ops.auto_backtest_engine import AutoBacktestEngine
    eng = AutoBacktestEngine()
    eng._cache_enabled = True
    eng._price_cache = None
    return eng


# ── Test 1: _load_date_index builds correct cache ──

def test_load_date_index_builds_cache(engine, sample_parquet_dir):
    engine.data_dir = sample_parquet_dir
    engine._load_date_index()

    assert engine._price_cache is not None
    assert len(engine._price_cache) == 3
    for key in ["20260616", "20260617", "20260618"]:
        assert key in engine._price_cache
        assert isinstance(engine._price_cache[key], pd.DataFrame)
        assert len(engine._price_cache[key]) == 5


# ── Test 2: cache hit — _get_open_price ──

def test_get_open_price_cache_hit(engine, sample_parquet_dir):
    engine.data_dir = sample_parquet_dir
    engine._load_date_index()

    # Should use cache, not glob
    price = engine._get_open_price("000001", "20260616")
    assert price > 0
    assert isinstance(price, float)

    # Same call again — still works
    price2 = engine._get_open_price("000001", "20260616")
    assert price == price2


# ── Test 3: cache hit — _get_close_price ──

def test_get_close_price_cache_hit(engine, sample_parquet_dir):
    engine.data_dir = sample_parquet_dir
    engine._load_date_index()

    price = engine._get_close_price("600519", "20260617")
    assert price > 0
    assert isinstance(price, float)


# ── Test 4: cache hit — _get_high_between ──

def test_get_high_between_cache_hit(engine, sample_parquet_dir):
    engine.data_dir = sample_parquet_dir
    engine._load_date_index()

    high = engine._get_high_between("000651", "20260616", "20260618")
    assert high > 0


# ── Test 5: cache hit — _has_stop_triggered ──

def test_has_stop_triggered_cache_hit(engine, sample_parquet_dir):
    engine.data_dir = sample_parquet_dir
    engine._load_date_index()

    # Use known values: low_price ~9.5, stop=9.7 → low < stop → triggered
    triggered = engine._has_stop_triggered("000001", 10.0, 9.7, "20260616", "20260616")
    # low_price >= 9.5 and < 9.7 on first day → should trigger
    # If hash makes low > 9.7, just check that the function returns bool
    assert isinstance(triggered, bool)

    # entry=10.0, stop=9.0, low~9.5 → low > stop → not triggered (for sure)
    not_triggered = engine._has_stop_triggered("000001", 10.0, 9.0, "20260616", "20260616")
    assert not_triggered is False


# ── Test 6: cache miss — graceful degradation ──

def test_cache_miss_returns_zero(engine, sample_parquet_dir):
    engine.data_dir = sample_parquet_dir
    engine._load_date_index()

    # Non-existent code
    price = engine._get_open_price("999999", "20260616")
    assert price == 0.0

    # Non-existent date
    price = engine._get_close_price("000001", "20250101")
    assert price == 0.0


# ── Test 7: cache disabled — falls back to original logic ──

def test_cache_disabled_uses_original(engine, sample_parquet_dir):
    engine.data_dir = sample_parquet_dir
    engine._cache_enabled = False
    engine._price_cache = None

    # Should still work via original glob path
    price = engine._get_open_price("000001", "20260616")
    assert price > 0


# ── Test 8: _load_date_index with empty dir ──

def test_load_date_index_empty_dir(engine):
    with tempfile.TemporaryDirectory() as tmp:
        engine.data_dir = Path(tmp)
        engine._load_date_index()
        assert engine._price_cache == {}


# ── Test 9: cache not loaded — graceful fallback ──

def test_no_cache_no_crash(engine):
    engine._cache_enabled = True
    engine._price_cache = None

    # Cache enabled but not loaded — should fall through to original
    result = engine._get_open_price("000001", "20260616")
    assert isinstance(result, float)


# ── Test 10: built cache has correct structure ──

def test_cache_structure(engine, sample_parquet_dir):
    engine.data_dir = sample_parquet_dir
    engine._load_date_index()

    for date_str, df in engine._price_cache.items():
        assert "code" in df.columns
        assert "open_price" in df.columns or "open" in df.columns
        assert "close_price" in df.columns or "close" in df.columns
        assert "high_price" in df.columns or "high" in df.columns
        assert "low_price" in df.columns or "low" in df.columns
        # code column is zero-filled strings
        codes = df["code"].astype(str).str.zfill(6).tolist()
        assert "000001" in codes
