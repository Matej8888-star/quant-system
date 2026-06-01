"""Download historical limit-up board data from akshare."""
import akshare as ak
import pandas as pd
from datetime import datetime, timedelta
from pathlib import Path
import time

OUT_DIR = Path(__file__).parent.parent / "data" / "limit_up"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def download_date(date_str: str) -> pd.DataFrame | None:
    """Download limit-up pool for a single date."""
    try:
        df = ak.stock_zt_pool_em(date=date_str)
        if df is not None and len(df) > 0:
            return df
    except Exception:
        pass
    return None


def download_range(start_date: str, end_date: str, pause: float = 0.5):
    """Download limit-up data for a date range."""
    all_data = {}
    current = datetime.strptime(start_date, "%Y%m%d")
    end = datetime.strptime(end_date, "%Y%m%d")

    while current <= end:
        date_str = current.strftime("%Y%m%d")
        cache_file = OUT_DIR / f"{date_str}.pkl"

        if cache_file.exists():
            df = pd.read_pickle(cache_file)
        else:
            df = download_date(date_str)
            if df is not None:
                df.to_pickle(cache_file)

        if df is not None and len(df) > 0:
            codes = df.iloc[:, 1].tolist()  # Column 1 = stock code
            all_data[date_str] = codes
            print(f"  {date_str}: {len(codes)} limit-ups")
        else:
            print(f"  {date_str}: 0 (weekend/holiday)")

        current += timedelta(days=1)
        if pause > 0:
            time.sleep(pause)

    # Save summary
    summary = {}
    for d, codes in all_data.items():
        summary[d] = len(codes)

    import json
    with open(OUT_DIR / "summary.json", "w") as f:
        json.dump(summary, f, indent=2)

    print(f"\nTotal trading days: {len(all_data)}")
    print(f"Saved to: {OUT_DIR}")
    return all_data


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="20240101", help="Start date YYYYMMDD")
    ap.add_argument("--end", default=datetime.now().strftime("%Y%m%d"), help="End date")
    ap.add_argument("--today", action="store_true", help="Download today only")
    ap.add_argument("--last-days", type=int, default=0, help="Download last N trading days")
    args = ap.parse_args()

    if args.today:
        today = datetime.now().strftime("%Y%m%d")
        df = download_date(today)
        if df is not None:
            print(f"Today ({today}): {len(df)} limit-ups")
            print(df.iloc[:, :6].to_string())
        else:
            print("No data (market closed?)")

    elif args.last_days > 0:
        end = datetime.now()
        start = end - timedelta(days=args.last_days * 2)  # 2x to cover weekends
        download_range(start.strftime("%Y%m%d"), end.strftime("%Y%m%d"))

    else:
        download_range(args.start, args.end)
