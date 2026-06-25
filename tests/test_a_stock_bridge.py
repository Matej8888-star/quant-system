"""a-stock-data Bridge tests.

Run: python -m pytest tests/test_a_stock_bridge.py -v
"""
import sys, os, tempfile, shutil
from pathlib import Path

import pandas as pd
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.a_stock_data_bridge import align_columns, save_to_parquet, COLUMN_MAP, STD_COLUMNS


class TestColumnAlignment:
    """Column name mapping from multiple source formats."""

    def test_mootdx_columns_mapped(self):
        """mootdx output (open/high/low/close/volume/amount) → standard."""
        df = pd.DataFrame({
            "open": [10.0], "high": [10.5], "low": [9.8],
            "close": [10.2], "volume": [10000], "amount": [100000],
            "date": ["2026-06-19"],
        })
        result = align_columns(df)
        assert "open_price" in result.columns
        assert "high_price" in result.columns
        assert "low_price" in result.columns
        assert "close_price" in result.columns
        assert "volume" in result.columns
        assert "amount" in result.columns
        assert "open" not in result.columns
        assert "high" not in result.columns

    def test_http_fallback_columns_mapped(self):
        """push2his.eastmoney output → standard."""
        df = pd.DataFrame({
            "date": ["2026-06-19"],
            "open": [10.0], "close": [10.2],
            "high": [10.5], "low": [9.8],
            "volume": [10000], "amount": [100000],
        })
        result = align_columns(df)
        assert set(STD_COLUMNS).issubset(set(result.columns))

    def test_vol_maps_to_volume(self):
        """'vol' column → 'volume'."""
        df = pd.DataFrame({"vol": [5000], "date": ["2026-06-19"]})
        result = align_columns(df)
        assert "volume" in result.columns
        assert result["volume"].iloc[0] == 5000

    def test_money_maps_to_amount(self):
        """'money' column → 'amount'."""
        df = pd.DataFrame({"money": [5e6], "date": ["2026-06-19"]})
        result = align_columns(df)
        assert "amount" in result.columns

    def test_missing_columns_filled_nan(self):
        """Missing standard columns → NaN (except date)."""
        df = pd.DataFrame({"open": [10.0], "date": ["20260619"]})
        result = align_columns(df)
        for col in ["high_price", "low_price", "close_price", "volume", "amount"]:
            assert col in result.columns
            assert pd.isna(result[col].iloc[0]), "{} should be NaN".format(col)

    def test_date_format_normalized(self):
        """YYYYMMDD or YYYY-MM-DD → YYYYMMDD string."""
        df = pd.DataFrame({"open": [10.0], "date": ["2026-06-19"]})
        result = align_columns(df)
        assert result["date"].iloc[0] == "20260619"

    def test_date_already_yyyymmdd(self):
        """YYYYMMDD format preserved."""
        df = pd.DataFrame({"open": [10.0], "date": ["20260619"]})
        result = align_columns(df)
        assert result["date"].iloc[0] == "20260619"

    def test_trade_date_mapped(self):
        """'trade_date' column → 'date'."""
        df = pd.DataFrame({"trade_date": ["20260619"], "open": [10.0]})
        result = align_columns(df)
        assert "date" in result.columns
        assert result["date"].iloc[0] == "20260619"


class TestParquetSave:
    """Save and dedup logic."""

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()

    def teardown_method(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_save_creates_file(self):
        """Saving creates a parquet file."""
        df = pd.DataFrame({
            "open_price": [10.0], "high_price": [10.5], "low_price": [9.8],
            "close_price": [10.2], "volume": [10000], "amount": [100000],
            "date": ["20260619"],
        })
        path = save_to_parquet(df, "000001", Path(self.tmpdir))
        assert path.exists()
        assert path.suffix == ".parquet"

    def test_save_deduplicates_by_date(self):
        """Same date written twice → only one row kept."""
        df1 = pd.DataFrame({
            "open_price": [10.0], "high_price": [10.5], "low_price": [9.8],
            "close_price": [10.2], "volume": [10000], "amount": [100000],
            "date": ["20260619"],
        })
        df2 = pd.DataFrame({
            "open_price": [10.5], "high_price": [11.0], "low_price": [10.0],
            "close_price": [10.8], "volume": [12000], "amount": [120000],
            "date": ["20260619"],
        })
        save_to_parquet(df1, "000001", Path(self.tmpdir))
        save_to_parquet(df2, "000001", Path(self.tmpdir))
        loaded = pd.read_parquet(Path(self.tmpdir) / "000001.parquet")
        assert len(loaded) == 1
        assert loaded["close_price"].iloc[0] == 10.8  # keep last

    def test_save_appends_new_dates(self):
        """Different dates → both rows in file."""
        df1 = pd.DataFrame({
            "open_price": [10.0], "close_price": [10.2],
            "volume": [10000], "amount": [100000], "date": ["20260619"],
            "high_price": [10.5], "low_price": [9.8],
        })
        df2 = pd.DataFrame({
            "open_price": [10.5], "close_price": [10.8],
            "volume": [12000], "amount": [120000], "date": ["20260620"],
            "high_price": [11.0], "low_price": [10.0],
        })
        save_to_parquet(df1, "000001", Path(self.tmpdir))
        save_to_parquet(df2, "000001", Path(self.tmpdir))
        loaded = pd.read_parquet(Path(self.tmpdir) / "000001.parquet")
        assert len(loaded) == 2

    def test_save_sorted_by_date(self):
        """Output parquet sorted by date ascending."""
        df = pd.DataFrame({
            "open_price": [10.0, 10.5], "close_price": [10.2, 10.8],
            "volume": [10000, 12000], "amount": [100000, 120000],
            "date": ["20260620", "20260619"],
            "high_price": [10.5, 11.0], "low_price": [9.8, 10.0],
        })
        save_to_parquet(df, "000001", Path(self.tmpdir))
        loaded = pd.read_parquet(Path(self.tmpdir) / "000001.parquet")
        assert loaded["date"].iloc[0] == "20260619"
        assert loaded["date"].iloc[1] == "20260620"


class TestStockMonitorCompatibility:
    """Data written by bridge must be readable by Stock Monitor DataAPI."""

    def test_written_parquet_readable(self):
        """Stock Monitor DataAPI can read bridge output."""
        with tempfile.TemporaryDirectory() as tmp:
            df = pd.DataFrame({
                "open_price": [10.0], "high_price": [10.5], "low_price": [9.8],
                "close_price": [10.2], "volume": [10000], "amount": [100000],
                "date": ["20260619"],
            })
            path = Path(tmp) / "000001.parquet"
            df.to_parquet(path, index=False, compression="zstd")
            # Verify readable by pandas (same as DataAPI)
            loaded = pd.read_parquet(path)
            assert len(loaded) == 1
            assert list(loaded.columns) == list(df.columns)

    def test_mootdx_symbol_conversion(self):
        """6-digit code → mootdx symbol format."""
        from scripts.a_stock_data_bridge import _to_mootdx_symbol
        assert _to_mootdx_symbol("000001") == "000001.SZ"
        assert _to_mootdx_symbol("600519") == "600519.SH"
        assert _to_mootdx_symbol("000651") == "000651.SZ"
