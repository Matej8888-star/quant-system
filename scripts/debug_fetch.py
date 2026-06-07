"""Debug QMT data fetch and VCP detection."""
import sys, pickle
from pathlib import Path
import numpy as np
import pandas as pd

PROJECT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64")

from xtquant import xtdata
xtdata.connect()


def debug_fetch():
    """Test fetching daily kline for a few stocks."""
    test_codes = ["600519", "000858", "300750", "601012", "002594"]

    for code in test_codes:
        qc = code + (".SH" if code.startswith(("6", "5")) else ".SZ")
        print(f"\n--- {qc} ---")

        # Method 1: get_market_data with count
        data = xtdata.get_market_data(
            ["close", "open", "high", "low", "volume"],
            [qc], "1d", "", "", count=250, fill_data=True
        )
        print(f"  get_market_data keys: {list(data.keys()) if data else 'None'}")
        if "close" in data:
            print(f"  close index: {list(data['close'].index)[:3]}")
            if qc in data["close"].index:
                closes = data["close"].loc[qc].values
                print(f"  closes: {len(closes)} bars, last 5: {closes[-5:]}")
                print(f"  first 5: {closes[:5]}")

        # Method 2: Try download first then get
        today = "20260605"
        xtdata.download_history_data(qc, "1d", today, today)
        data2 = xtdata.get_market_data(
            ["close"], [qc], "1d", today, today, fill_data=True
        )
        if "close" in data2 and qc in data2["close"].index:
            print(f"  Today's close: {data2['close'].loc[qc].values}")

        # Method 3: Get full history as local data
        try:
            full = xtdata.get_local_data(["close"], [qc], "1d", "", "")
            if full and qc in full:
                print(f"  get_local_data: {len(full[qc])} bars")
        except Exception as e:
            print(f"  get_local_data error: {e}")


def debug_cache_vs_qmt():
    """Compare cache data format with what QMT returns."""
    cache_path = Path("quant/cache/kline_all_qmt.pkl")
    if not cache_path.exists():
        print("No cache found")
        return

    data = pickle.load(open(cache_path, 'rb'))

    # Pick first stock
    for code, df in list(data.items())[:1]:
        print(f"\n--- Cache: {code} ---")
        print(f"  type: {type(df)}")
        print(f"  columns: {list(df.columns)}")
        print(f"  dtypes:\n{df.dtypes}")
        print(f"  shape: {df.shape}")
        print(f"  head(3):\n{df.head(3)}")
        print(f"  tail(3):\n{df.tail(3)}")
        print(f"  date range: {df['date'].iloc[0]} to {df['date'].iloc[-1]}")

        # Now fetch same stock from QMT
        qc = code + (".SH" if code.startswith(("6", "5")) else ".SZ")
        raw = xtdata.get_market_data(
            ["close", "open", "high", "low", "volume"],
            [qc], "1d", "", "", count=250, fill_data=True
        )
        print(f"\n--- QMT: {qc} ---")
        if "close" in raw:
            print(f"  keys: {list(raw.keys())}")
            if qc in raw["close"].index:
                closes = raw["close"].loc[qc].values
                print(f"  closes: {len(closes)} bars")
                print(f"  last 5 closes: {closes[-5:]}")
                print(f"  first 5 closes: {closes[:5]}")

                # Check if last values match
                cache_last = df['close'].values[-5:]
                qmt_last = closes[-5:]
                print(f"  Cache last 5: {cache_last}")
                print(f"  QMT last 5:   {qmt_last}")
                print(f"  Match: {np.allclose(cache_last, qmt_last, rtol=0.01)}")


if __name__ == "__main__":
    print("=" * 60)
    print("DEBUG: QMT Data Fetch Test")
    print("=" * 60)
    debug_fetch()

    print("\n" + "=" * 60)
    print("DEBUG: Cache vs QMT Comparison")
    print("=" * 60)
    debug_cache_vs_qmt()
