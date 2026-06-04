"""QMT-based board data collector — extracts board time + break count from 5-min data.

More accurate than akshare. QMT caches ~30 days of 5-min data.
"""
import sys, pickle, time
from pathlib import Path
from datetime import datetime, timedelta

sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64")
from xtquant import xtdata
import numpy as np

PROJECT = Path(__file__).parent.parent
OUT = PROJECT / "data" / "board_data"
OUT.mkdir(parents=True, exist_ok=True)


def extract_board_info(code, date_str):
    """Extract board time and break count from QMT 5-min data."""
    qc = f"{code}.SH" if code.startswith(("6", "5")) else f"{code}.SZ"
    try:
        raw = xtdata.get_market_data(
            ["close", "high", "low", "open"],
            [qc], "5m", date_str, date_str, fill_data=True
        )
        if "close" not in raw or qc not in raw["close"].index:
            return None
        closes = raw["close"].loc[qc].values
        highs = raw["high"].loc[qc].values
        n_bars = len(closes)
        if n_bars < 40:
            return None

        # Get prev close from daily data
        daily = xtdata.get_market_data(["close"], [qc], "1d", "", date_str, count=2, fill_data=True)
        if "close" not in daily or qc not in daily["close"].index:
            return None
        prev_close = float(daily["close"].loc[qc].values[-2])
        limit_price = prev_close * 1.1  # A-share 10% limit

        first_board_bar = None
        break_count = 0
        sealed = True

        for j, c in enumerate(closes):
            if c <= 0: continue
            if first_board_bar is None and c >= limit_price * 0.995:
                first_board_bar = j
            if first_board_bar is not None and c < limit_price * 0.995:
                break_count += 1
                sealed = False

        if first_board_bar is None:
            return None

        board_time = f"{9 + first_board_bar // 12:02d}:{(first_board_bar % 12) * 5:02d}"
        morning = first_board_bar < 24  # Before 11:30

        return {
            "code": code,
            "date": date_str,
            "board_time": board_time,
            "board_bar": int(first_board_bar),
            "break_count": break_count,
            "sealed": sealed,
            "morning_board": morning,
            "total_bars": n_bars,
        }
    except Exception:
        return None


def collect_recent(days=30):
    """Collect board data for the last N trading days."""
    with open(PROJECT / "quant" / "cache" / "kline_all_qmt.pkl", "rb") as f:
        all_data = pickle.load(f)

    today = datetime.now()
    collected = 0
    new_dates = 0

    for offset in range(days):
        check_date = (today - timedelta(days=offset)).strftime("%Y%m%d")
        out_file = OUT / f"{check_date}.pkl"

        if out_file.exists():
            continue

        new_dates += 1
        day_results = []

        for code, df in all_data.items():
            if len(df) < 100: continue
            df = df.copy()
            df["date"] = df["date"].astype(str)
            mask = df["date"] == check_date
            if not mask.any(): continue

            idx = df[mask].index[0]
            if idx < 1: continue
            prev_c = float(df["close"].values[idx - 1])
            curr_c = float(df["close"].values[idx])
            if prev_c <= 0: continue
            gain = (curr_c - prev_c) / prev_c * 100
            if gain < 9.5: continue

            # Extract board details from 5-min data
            info = extract_board_info(code, check_date)
            if info:
                info["gain"] = round(gain, 2)
                info["volume"] = int(df["volume"].values[idx])
                day_results.append(info)
                collected += 1

        if day_results:
            with open(out_file, "wb") as f:
                pickle.dump(day_results, f)
            print(f"{check_date}: {len(day_results)} limit-ups collected ({new_dates} new dates)")

    print(f"\nTotal: {collected} limit-up events across {new_dates} new dates")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--date", type=str, help="Specific date YYYYMMDD")
    args = ap.parse_args()

    xtdata.connect()

    if args.date:
        info = extract_board_info("000001", args.date)
        print(f"Test {args.date}: {info}")
    else:
        collect_recent(days=args.days)
