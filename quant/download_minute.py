"""Download minute-level kline data for ultra-short backtesting.

Run ONCE to populate QMT local cache.
  5-minute: 12 months (~240 trading days × 48 bars = ~11520 bars/stock)
  1-minute: 6 months (~120 trading days × 240 bars = ~28800 bars/stock)

Must have QMT client running.
"""
import sys
sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64")

from xtquant import xtdata
from datetime import datetime, timedelta
import time

PERIOD_MONTHS = {"5m": 12, "1m": 6}
BATCH_SIZE = 100
BATCH_PAUSE = 5  # seconds between batches to avoid QMT overload


def main():
    xtdata.connect()
    print("Downloading minute-level kline for ultra-short backtesting...")

    codes_raw = xtdata.get_stock_list_in_sector("沪深A股")
    codes = [c for c in codes_raw if "." in c and not c.split(".")[0].startswith(("8", "9"))]
    print(f"Total stocks: {len(codes)}")

    for period, months in PERIOD_MONTHS.items():
        end = datetime.now()
        start = end - timedelta(days=int(months * 30.5))
        start_str = start.strftime("%Y%m%d")
        end_str = end.strftime("%Y%m%d")

        print(f"\n{'='*50}")
        print(f"Downloading {period} kline: {start_str} -> {end_str} ({months} months)")
        print(f"{'='*50}")

        total = len(codes)
        for idx, code in enumerate(codes):
            try:
                xtdata.download_history_data(code, period, start_str, end_str)
            except Exception:
                pass

            if (idx + 1) % BATCH_SIZE == 0:
                progress = (idx + 1) / total * 100
                print(f"  {period}: {idx + 1}/{total} ({progress:.0f}%)...")
                time.sleep(BATCH_PAUSE)

            if (idx + 1) % 500 == 0:
                print(f"  {period}: {idx + 1}/{total} — pausing 15s")
                time.sleep(15)

        print(f"  {period}: DONE ({total} stocks)")

    print("\nAll minute data downloaded to QMT local storage.")
    print("Next: run ultra-short backtesting.")


if __name__ == "__main__":
    main()
