"""Export QMT kline data to pickle for use by our Python 3.10 environment.

Must run with QMT's bundled Python while QMT client is open:
    "D:/国金证券QMT交易端/bin.x64/python.exe" quant/qmt_export.py
"""
import os, pickle, sys
from datetime import datetime

qmt_bin = r"D:\国金证券QMT交易端\bin.x64"
if qmt_bin not in sys.path:
    sys.path.insert(0, qmt_bin)

import numpy as np
import pandas as pd
from xtquant import xtdata

OUT = os.path.join(os.path.dirname(__file__), "cache", "qmt_export")
os.makedirs(OUT, exist_ok=True)
FIELDS = ["open", "high", "low", "close", "volume", "amount"]
OUTPUT_COLS = ["date"] + FIELDS + ["code"]


def main():
    print("=== QMT Data Export ===\n")

    # ── Stock list ──
    print("[1/2] Stock list...")
    raw_codes = xtdata.get_stock_list_in_sector("沪深A股")
    rows = []
    for c in raw_codes:
        parts = c.split(".")
        detail = xtdata.get_instrument_detail(c)
        name = detail.get("InstrumentName", "") if detail else ""
        rows.append({"code": parts[0], "name": name})

    stocks = pd.DataFrame(rows)
    stocks = stocks[~stocks["code"].str.startswith(("8", "9"))]
    stocks = stocks[~stocks["name"].str.contains("ST|退", na=False)]
    stocks.to_pickle(os.path.join(OUT, "stock_list.pkl"))
    print(f"  {len(stocks)} stocks\n")

    # ── Kline ──
    codes = stocks["code"].tolist()
    names = dict(zip(stocks["code"], stocks["name"]))
    qmt_codes = [f"{c}.SH" if c.startswith(("6", "5")) else f"{c}.SZ" for c in codes]

    start = "20150101"
    end = datetime.now().strftime("%Y%m%d")
    batch_size = 300
    all_data = {}

    print(f"[2/2] Kline: {len(codes)} stocks, {start}-{end}")
    batches = list(range(0, len(codes), batch_size))
    n_batches = len(batches)

    for bi, i in enumerate(batches):
        batch = qmt_codes[i:i + batch_size]
        print(f"  Batch {bi + 1}/{n_batches} ({len(batch)} stocks)...", end=" ")

        # download_history_data is fast if already cached by QMT GUI
        for qc in batch:
            try:
                xtdata.download_history_data(qc, "1d", start, end)
            except Exception:
                pass

        raw = xtdata.get_market_data(
            field_list=FIELDS + ["amount"],
            stock_list=batch,
            period="1d",
            start_time=start,
            end_time=end,
            dividend_type="front_ratio",
            fill_data=True,
        )

        # raw[field] is DataFrame: rows=stocks, cols=dates (YYYYMMDD strings)
        if "close" not in raw:
            print("no close data, skip")
            continue

        close_df = raw["close"]
        dates = list(close_df.columns)

        for qc in batch:
            if qc not in close_df.index:
                continue
            code = qc.split(".")[0]

            df = pd.DataFrame({"date": dates, "code": code})
            for f in FIELDS:
                if f in raw and qc in raw[f].index:
                    df[f] = raw[f].loc[qc].values
                else:
                    df[f] = np.nan

            # Drop rows where close is NaN
            df = df.dropna(subset=["close"])
            if len(df) < 60:
                continue

            df["name"] = names.get(code, "")
            all_data[code] = df[[c for c in OUTPUT_COLS + ["name"] if c in df.columns]]

        count = sum(1 for c in batch if c.split(".")[0] in all_data)
        print(f"{count} exported")

    # Save as single CSV per stock (compatible across pandas versions)
    csv_dir = os.path.join(OUT, "kline_csv")
    os.makedirs(csv_dir, exist_ok=True)
    for code, df in all_data.items():
        df.to_csv(os.path.join(csv_dir, f"{code}.csv"), index=False)

    # Save code list
    with open(os.path.join(OUT, "code_list.txt"), "w") as f:
        f.write("\n".join(sorted(all_data.keys())))

    print(f"\nDone! {len(all_data)} stocks -> {csv_dir}")


if __name__ == "__main__":
    main()
