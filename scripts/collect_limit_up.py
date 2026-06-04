"""Daily limit-up data collector — run daily to build historical database.

Run: python scripts/collect_limit_up.py
Add to cron/task scheduler for daily auto-collection.
"""
import akshare as ak
import pickle
from pathlib import Path
from datetime import datetime

OUT = Path(__file__).parent.parent / "data" / "limit_up_history"
OUT.mkdir(parents=True, exist_ok=True)


def collect_today():
    today = datetime.now().strftime("%Y%m%d")
    out_file = OUT / f"{today}.pkl"

    if out_file.exists():
        print(f"{today} already collected")
        return

    try:
        df = ak.stock_zt_pool_em(date=today)
        if df is not None and len(df) > 0:
            df.to_pickle(out_file)
            print(f"Collected {today}: {len(df)} stocks")
        else:
            print(f"{today}: 0 (weekend/holiday)")
    except Exception as e:
        print(f"{today}: Error - {e}")


if __name__ == "__main__":
    collect_today()
