"""QMT data backend — reads CSV kline files exported by qmt_*_exporter.py."""
import os
from pathlib import Path

import pandas as pd


COLUMN_MAP = {
    'open': 'open_price',
    'high': 'high_price',
    'low': 'low_price',
    'close': 'close_price',
    'volume': 'volume',
    'amount': 'amount',
}

STANDARD_COLS = ['open_price', 'high_price', 'low_price', 'close_price', 'volume', 'amount']


def read_qmt_csv(code: str, period: str = "1d",
                 base_dir: str = r"E:\quant_data\raw") -> pd.DataFrame:
    """Read a single QMT kline CSV, normalize columns, set DatetimeIndex.

    Args:
        code: Stock code in QMT format (e.g. "000001.SZ" or "600519.SH")
        period: Kline period — "1d" | "5m" | "1m"
        base_dir: Root path of QMT raw data

    Returns:
        DataFrame with standardized columns and DatetimeIndex
    """
    # Normalize code to full format: "000001" → "000001_SZ", "600519.SH" → "600519_SH"
    if "." in code:
        code_underscore = code.replace(".", "_")
    else:
        market = "SH" if code.startswith(("6", "5", "9")) else "SZ"
        code_underscore = f"{code}_{market}"

    csv_path = os.path.join(base_dir, period, f"{code_underscore}_{period}.csv")
    df = pd.read_csv(csv_path)

    # Rename columns to standard names
    df = df.rename(columns=COLUMN_MAP)

    # Discard 'time' column (epoch ms, not needed with datetime)
    df = df.drop(columns=['time'], errors='ignore')

    # Set datetime index
    df['datetime'] = pd.to_datetime(df['datetime'])
    df = df.set_index('datetime')

    # Standard column order
    existing = [c for c in STANDARD_COLS if c in df.columns]
    return df[existing]


if __name__ == "__main__":
    for test_code in ["000001.SZ", "000651.SZ"]:
        df = read_qmt_csv(test_code, "1d")
        print(f"=== {test_code} ===")
        print(f"Shape: {df.shape}  Index: {df.index[0]} ~ {df.index[-1]}")
        print(f"Columns: {list(df.columns)}")
        print(f"Head:\n{df.head(2)}\n")
        print(f"Tail:\n{df.tail(2)}\n")
