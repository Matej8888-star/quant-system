"""QMT data reader — reads QMT-exported CSV files, builds pickle cache.

Same interface as baostock — drop-in replacement.
Data exported via qmt_export.py (run with QMT's bundled Python).
"""
from pathlib import Path

import pandas as pd

from stock_monitor.data.base import DataSource
from stock_monitor.data.cache import save, load
from stock_monitor.core.config import CACHE_DIR


EXPORT_DIR = CACHE_DIR / "qmt_export" / "kline_csv"


def _load_csvs():
    """Load all CSVs once, build pickle cache, return dict."""
    cache = load("kline_all_qmt.pkl")
    if cache is not None:
        return cache

    if not EXPORT_DIR.exists():
        print(f"QMT export directory not found: {EXPORT_DIR}")
        print("Run quant/qmt_export.py with QMT's Python first.")
        return {}

    print(f"Loading QMT CSVs from {EXPORT_DIR}...")
    result = {}
    csv_files = sorted(EXPORT_DIR.glob("*.csv"))
    for fp in csv_files:
        try:
            df = pd.read_csv(fp, dtype={"code": str, "date": str, "name": str})
            code = fp.stem
            if len(df) >= 60:
                result[code] = df
        except Exception:
            pass

    print(f"  Loaded {len(result)} stocks")
    save("kline_all_qmt.pkl", result)
    return result


class QmtSource(DataSource):
    """QMT-based data source for A-stock kline data."""

    def get_stock_list(self):
        """Get stock list from QMT export."""
        df = load("stock_list_qmt.pkl")
        if df is not None:
            return df

        data = self.fetch_all_kline()
        codes = sorted(data.keys())
        rows = []
        for c in codes:
            df = data[c]
            name = str(df["name"].iloc[-1]) if "name" in df.columns else ""
            rows.append({"code": c, "name": name})
        df = pd.DataFrame(rows)
        save("stock_list_qmt.pkl", df)
        return df

    def fetch_all_kline(self):
        """Fetch full market daily kline from QMT export.

        Returns: dict[str, DataFrame] — same format as baostock reader.
        """
        return _load_csvs()

    def codes(self):
        """Return cached stock codes."""
        data = _load_csvs()
        return sorted(data.keys())

    def get(self, code):
        """Get single stock DataFrame by code."""
        data = _load_csvs()
        return data.get(code)

    def update_kline(self):
        """Re-export from QMT to get latest days."""
        print("To update data, run: ")
        print(r'  "D:/国金证券QMT交易端/bin.x64/python.exe" quant/qmt_export.py')
        print("  Then restart the app.")


# Module-level convenience (backward-compatible with old quant.qmt_reader interface)
_source = QmtSource()


def get_stock_list():
    return _source.get_stock_list()


def fetch_all_kline():
    return _source.fetch_all_kline()


def codes():
    return _source.codes()


def get(code):
    return _source.get(code)


def update_kline():
    return _source.update_kline()
