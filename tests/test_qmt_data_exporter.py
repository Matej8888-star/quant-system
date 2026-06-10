"""
TDD tests for qmt_data_exporter.py

Key test: verifies that download_history_data is NEVER called with 'incrementally'.
Also tests: single-stock export, checkpoint resume, data processing logic.

Run: python -m pytest tests/test_qmt_data_exporter.py -v
"""
import os
import sys
import tempfile
import shutil
import unittest
from unittest.mock import MagicMock, patch, call
from datetime import datetime

import pandas as pd
import numpy as np

# ── Setup: mock xtquant before importing the module under test ──
mock_xtdata = MagicMock()
mock_xtquant = MagicMock()
mock_xtquant.xtdata = mock_xtdata
sys.modules['xtquant'] = mock_xtquant

# Import the module under test (it will use our mocked xtquant)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import qmt_data_exporter as sut


def _full_reset():
    """Fully reset all mock state including side_effect and return_value."""
    mock_xtdata.reset_mock()
    # reset_mock() does NOT clear return_value/side_effect on nested mocks
    for attr in dir(mock_xtdata):
        try:
            m = getattr(mock_xtdata, attr)
            if isinstance(m, MagicMock):
                m.reset_mock()
                m.return_value = MagicMock()
                m.side_effect = None
        except Exception:
            pass
    mock_xtdata.download_history_data.return_value = None
    mock_xtdata.download_history_data.side_effect = None
    mock_xtdata.get_market_data_ex.return_value = None
    mock_xtdata.get_market_data_ex.side_effect = None
    mock_xtdata.get_stock_list_in_sector.return_value = None
    mock_xtdata.get_stock_list_in_sector.side_effect = None


class TestDownloadHistoryDataNoIncrementally(unittest.TestCase):
    """Verify download_history_data is NEVER called with incrementally."""

    def setUp(self):
        _full_reset()

    def test_download_history_data_receives_no_incrementally_keyword(self):
        """The core bug: incrementally must NOT appear in kwargs."""
        mock_xtdata.get_market_data_ex.side_effect = _make_mock_market_data()

        sut.export_single_stock("000151.SZ", "1d", "20250101", "20250609")

        self.assertGreaterEqual(mock_xtdata.download_history_data.call_count, 1)
        call_kwargs = mock_xtdata.download_history_data.call_args.kwargs
        self.assertNotIn('incrementally', call_kwargs,
                         "BUG: incrementally parameter found in download_history_data call!")

    def test_download_history_data_receives_only_4_positional_args(self):
        """Positional call: exactly 4 args, no unexpected kwargs."""
        mock_xtdata.get_market_data_ex.side_effect = _make_mock_market_data()

        sut.export_single_stock("000001.SZ", "1d", "20200101", "20250609")

        args = mock_xtdata.download_history_data.call_args.args
        kwargs = mock_xtdata.download_history_data.call_args.kwargs

        self.assertEqual(len(args), 4,
                         f"Expected 4 positional args, got {len(args)}: {args}")
        self.assertEqual(kwargs, {},
                         f"Expected no kwargs, got: {kwargs}")


class TestExportSingleStock(unittest.TestCase):
    """Verify export_single_stock produces correct CSV output."""

    def setUp(self):
        _full_reset()
        self.tmpdir = tempfile.mkdtemp()
        sut.BASE_DATA_PATH = self.tmpdir

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        sut.BASE_DATA_PATH = r"E:\quant_data\raw"

    def test_export_single_stock_saves_csv_and_returns_true(self):
        """Successful export saves CSV and returns True."""
        mock_xtdata.get_market_data_ex.side_effect = _make_mock_market_data()

        result = sut.export_single_stock("000001.SZ", "1d", "20250101", "20250609")

        self.assertTrue(result)
        # Verify CSV was created
        save_dir = os.path.join(self.tmpdir, "1d")
        self.assertTrue(os.path.isdir(save_dir))
        csv_path = os.path.join(save_dir, "000001_SZ_1d.csv")
        self.assertTrue(os.path.isfile(csv_path), f"CSV not found at {csv_path}")

        # Verify CSV content
        df = pd.read_csv(csv_path)
        self.assertIn('datetime', df.columns)
        self.assertIn('open', df.columns)
        self.assertIn('close', df.columns)
        self.assertGreater(len(df), 0)

    def test_export_single_stock_returns_false_when_data_is_none(self):
        """When QMT returns None, export_single_stock returns False."""
        mock_xtdata.get_market_data_ex.return_value = None

        result = sut.export_single_stock("000151.SZ", "1d", "20250101", "20250609")

        self.assertFalse(result)

    def test_export_single_stock_returns_false_on_exception(self):
        """When download_history_data raises, export_single_stock returns False."""
        mock_xtdata.download_history_data.side_effect = RuntimeError("QMT connection lost")

        result = sut.export_single_stock("000151.SZ", "1d", "20250101", "20250609")

        self.assertFalse(result)


class TestExportQmtDataCheckpointResume(unittest.TestCase):
    """Verify checkpoint/resume (断点续传) works correctly."""

    def setUp(self):
        _full_reset()
        self.tmpdir = tempfile.mkdtemp()
        sut.BASE_DATA_PATH = self.tmpdir

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        sut.BASE_DATA_PATH = r"E:\quant_data\raw"

    def test_resume_skips_already_exported_stocks(self):
        """Already-exported stocks should be skipped; new stocks exported."""
        save_dir = os.path.join(self.tmpdir, "1d")
        os.makedirs(save_dir, exist_ok=True)
        # Pre-create CSV for 000001 to simulate prior export
        pd.DataFrame({'datetime': ['20250101'], 'close': [10.0]}).to_csv(
            os.path.join(save_dir, "000001_SZ_1d.csv"), index=False
        )

        mock_xtdata.get_market_data_ex.side_effect = _make_mock_market_data()

        codes = ["000001.SZ", "000002.SZ"]

        sut.export_qmt_data(codes, "1d", "20250101", "20250609")

        # 000002 CSV should now exist (newly exported)
        csv_000002 = os.path.join(save_dir, "000002_SZ_1d.csv")
        self.assertTrue(os.path.isfile(csv_000002),
                        f"000002.SZ CSV should have been created at {csv_000002}")
        # 000001 CSV should still exist (pre-existing, not deleted)
        csv_000001 = os.path.join(save_dir, "000001_SZ_1d.csv")
        self.assertTrue(os.path.isfile(csv_000001),
                        "000001.SZ CSV should be preserved")

    def test_export_qmt_data_all_already_done(self):
        """When all stocks already exported, prints complete message."""
        save_dir = os.path.join(self.tmpdir, "1d")
        os.makedirs(save_dir, exist_ok=True)
        for code in ["000001_SZ", "000002_SZ"]:
            pd.DataFrame({'datetime': ['20250101'], 'close': [10.0]}).to_csv(
                os.path.join(save_dir, f"{code}_1d.csv"), index=False
            )

        codes = ["000001.SZ", "000002.SZ"]
        result = sut.export_qmt_data(codes, "1d", "20250101", "20250609")

        # Function returns None when all done
        self.assertIsNone(result)


# ── Helpers ──

def _make_mock_market_data(dates=None, o=10.0, h=11.0, l=9.5, c=10.5, v=1000000, amt=10500000):
    """Create a realistic mock return value for get_market_data_ex.

    Returns {code: DataFrame} where DataFrame has time values as index
    with NO index name, matching the real QMT xtdata output format.
    After reset_index(), the index becomes a column named 'index'.

    When used as a side_effect, keys the result by whatever stock_code was requested
    so tests with multiple stock codes work correctly.
    """
    if dates is None:
        dates = pd.date_range('2025-01-01', periods=100, freq='B')

    n = len(dates)
    time_values = [int(d.strftime('%Y%m%d%H%M%S')) for d in dates]

    def _build_df():
        df = pd.DataFrame({
            'time': time_values,
            'open': [o] * n,
            'high': [h] * n,
            'low': [l] * n,
            'close': [c] * n,
            'volume': [v] * n,
            'amount': [amt] * n,
        })
        df.set_index('time', inplace=True)
        df.index.name = None
        return df

    # Builder function: accepts any stock code, returns appropriately keyed data
    def _build(stock_list=None, **kwargs):
        if stock_list is None:
            code = '000001.SZ'
        else:
            code = stock_list[0]
        return {code: _build_df()}

    return _build


if __name__ == '__main__':
    unittest.main()
