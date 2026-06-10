"""
Tests for qmt_5m_exporter.py
Run: python -m pytest tests/test_qmt_5m_exporter.py -v
"""
import os
import sys
import tempfile
import shutil
import unittest
from unittest.mock import MagicMock

import pandas as pd
import numpy as np

# ── Mock xtquant before import ──
mock_xtdata = MagicMock()
mock_xtquant = MagicMock()
mock_xtquant.xtdata = mock_xtdata
sys.modules['xtquant'] = mock_xtquant

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import qmt_5m_exporter as sut


def _full_reset():
    mock_xtdata.reset_mock()
    mock_xtdata.download_history_data.reset_mock()
    mock_xtdata.download_history_data.return_value = None
    mock_xtdata.download_history_data.side_effect = None
    mock_xtdata.get_market_data_ex.reset_mock()
    mock_xtdata.get_market_data_ex.return_value = None
    mock_xtdata.get_market_data_ex.side_effect = None
    mock_xtdata.get_stock_list_in_sector.reset_mock()
    mock_xtdata.get_stock_list_in_sector.return_value = None
    mock_xtdata.get_stock_list_in_sector.side_effect = None


def _make_5m_data(code="000001.SZ"):
    """Build realistic 5-minute mock data with valid 14-digit time values."""
    n = 100
    # Generate proper 5-min timestamps using pandas
    dr = pd.date_range("2025-06-09 09:30", periods=n, freq="5min")
    # Convert to int format: YYYYMMDDHHMMSS
    times = [int(t.strftime("%Y%m%d%H%M%S")) for t in dr]
    df = pd.DataFrame({
        'time': times,
        'open':  [10.0] * n,
        'high':  [10.5] * n,
        'low':   [9.8] * n,
        'close': [10.2] * n,
        'volume': [100000] * n,
        'amount': [1020000] * n,
    })
    df.set_index('time', inplace=True)
    df.index.name = None
    return {code: df}


class TestSingleStockExport(unittest.TestCase):

    def setUp(self):
        _full_reset()
        self.tmpdir = tempfile.mkdtemp()
        sut.SAVE_DIR = self.tmpdir
        sut.LOG_DIR = self.tmpdir
        sut.FAILED_LOG = os.path.join(self.tmpdir, "5m_failed.log")

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        sut.SAVE_DIR = os.path.join(sut.BASE_DATA_PATH, "5m")
        sut.LOG_DIR = r"E:\quant_data\logs"
        sut.FAILED_LOG = os.path.join(sut.LOG_DIR, "5m_failed.log")

    def test_export_single_stock_saves_csv_and_returns_true(self):
        mock_xtdata.get_market_data_ex.side_effect = lambda **kw: _make_5m_data(
            kw.get('stock_list', ['000001.SZ'])[0]
        )

        result = sut.export_single_stock("000001.SZ", "20250609", "20260609")

        self.assertTrue(result)
        csv_path = os.path.join(self.tmpdir, "000001.SZ_5m.csv")
        self.assertTrue(os.path.isfile(csv_path))
        df = pd.read_csv(csv_path)
        self.assertIn('datetime', df.columns)
        self.assertIn('close', df.columns)
        self.assertGreater(len(df), 0)

    def test_download_history_data_called_with_positional_args(self):
        mock_xtdata.get_market_data_ex.side_effect = lambda **kw: _make_5m_data(
            kw.get('stock_list', ['000001.SZ'])[0]
        )

        sut.export_single_stock("000002.SZ", "20250609", "20260609")

        args = mock_xtdata.download_history_data.call_args.args
        self.assertEqual(len(args), 4,
                         f"Expected 4 positional args, got {len(args)}: {args}")
        kwargs = mock_xtdata.download_history_data.call_args.kwargs
        self.assertEqual(kwargs, {}, f"Expected no kwargs, got: {kwargs}")

    def test_export_returns_false_when_data_is_none(self):
        mock_xtdata.get_market_data_ex.return_value = None

        result = sut.export_single_stock("000151.SZ", "20250609", "20260609")

        self.assertFalse(result)

    def test_failed_log_written_on_exception(self):
        mock_xtdata.get_market_data_ex.side_effect = RuntimeError("Boom")

        result = sut.export_single_stock("000151.SZ", "20250609", "20260609")

        self.assertFalse(result)
        self.assertTrue(os.path.isfile(self.tmpdir + "/5m_failed.log"))

    def test_14_digit_date_format_used_for_5m_data(self):
        """5-minute data timestamps are 14 digits."""
        mock_xtdata.get_market_data_ex.side_effect = lambda **kw: _make_5m_data(
            kw.get('stock_list', ['000001.SZ'])[0]
        )

        sut.export_single_stock("000001.SZ", "20250609", "20260609")

        df = pd.read_csv(os.path.join(self.tmpdir, "000001.SZ_5m.csv"))
        sample = str(df['datetime'].iloc[0])
        # Should have been parsed from 14-digit to full datetime string
        self.assertIn('-', sample)  # pandas datetime has dashes
        self.assertIn(':', sample)  # has time component


class TestCheckpointResume(unittest.TestCase):

    def setUp(self):
        _full_reset()
        self.tmpdir = tempfile.mkdtemp()
        sut.SAVE_DIR = self.tmpdir
        sut.LOG_DIR = self.tmpdir
        sut.FAILED_LOG = os.path.join(self.tmpdir, "5m_failed.log")

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        sut.SAVE_DIR = os.path.join(sut.BASE_DATA_PATH, "5m")
        sut.LOG_DIR = r"E:\quant_data\logs"
        sut.FAILED_LOG = os.path.join(sut.LOG_DIR, "5m_failed.log")

    def test_get_completed_returns_set(self):
        # Pre-create a CSV
        pd.DataFrame({'datetime': ['2025-01-01 09:30:00'], 'close': [10.0]}).to_csv(
            os.path.join(self.tmpdir, "000001.SZ_5m.csv"), index=False
        )

        completed = sut.get_completed_stocks()
        self.assertIn("000001.SZ", completed)

    def test_empty_file_not_counted(self):
        # Empty file
        open(os.path.join(self.tmpdir, "600000.SH_5m.csv"), "w").close()

        completed = sut.get_completed_stocks()
        self.assertNotIn("600000.SH", completed)

    def test_export_qmt_data_skips_completed(self):
        # Pre-create CSV for 000001
        pd.DataFrame({'datetime': ['2025-01-01 09:30:00'], 'close': [10.0]}).to_csv(
            os.path.join(self.tmpdir, "000001.SZ_5m.csv"), index=False
        )
        mock_xtdata.get_market_data_ex.side_effect = lambda **kw: _make_5m_data(
            kw.get('stock_list', ['000002.SZ'])[0]
        )

        codes = ["000001.SZ", "000002.SZ"]
        success, fail = sut.export_qmt_data(codes, "20250609", "20260609")

        # 000001 skipped, 000002 exported
        self.assertEqual(success, 1)
        self.assertEqual(fail, 0)
        self.assertTrue(os.path.isfile(
            os.path.join(self.tmpdir, "000002.SZ_5m.csv")))


if __name__ == '__main__':
    unittest.main()
