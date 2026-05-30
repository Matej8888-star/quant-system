"""QMT data reader — reads QMT-exported CSV files, builds pickle cache.

Same interface as baostock_reader.py — drop-in replacement.
Data exported via qmt_export.py (run with QMT's bundled Python).
"""
import pickle
from pathlib import Path

import pandas as pd

CACHE = Path(__file__).parent / "cache"
EXPORT_DIR = CACHE / "qmt_export" / "kline_csv"


def _load_csvs():
    """Load all CSVs once, build pickle cache, return dict."""
    cache_path = CACHE / "kline_all_qmt.pkl"
    if cache_path.exists():
        with open(cache_path, "rb") as f:
            return pickle.load(f)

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

    # Cache for next time
    CACHE.mkdir(parents=True, exist_ok=True)
    with open(cache_path, "wb") as f:
        pickle.dump(result, f)

    return result


def get_stock_list():
    """Get stock list from QMT export."""
    sl_path = CACHE / "qmt_export" / "stock_list.pkl"
    if sl_path.exists():
        return pd.read_pickle(sl_path)

    data = fetch_all_kline()
    codes = sorted(data.keys())
    rows = []
    for c in codes:
        df = data[c]
        name = str(df["name"].iloc[-1]) if "name" in df.columns else ""
        rows.append({"code": c, "name": name})
    return pd.DataFrame(rows)


def fetch_all_kline():
    """Fetch full market daily kline from QMT export.

    Returns: dict[str, DataFrame] — same format as baostock_reader.
    """
    return _load_csvs()


def codes():
    """Return cached stock codes."""
    data = _load_csvs()
    return sorted(data.keys())


def get(code):
    """Get single stock DataFrame by code."""
    data = _load_csvs()
    return data.get(code)


def update_kline():
    """Re-export from QMT to get latest days.

    Returns to QMT's Python and re-run qmt_export.py.
    """
    print("To update data, run: ")
    print(r'  "D:/国金证券QMT交易端/bin.x64/python.exe" quant/qmt_export.py')
    print("  Then restart the app.")


if __name__ == "__main__":
    data = fetch_all_kline()
    print(f"QMT data: {len(data)} stocks")
    for c in sorted(data.keys())[:5]:
        df = data[c]
        print(f"  {c}: {len(df)} rows, {df['date'].iloc[0]} - {df['date'].iloc[-1]}")
