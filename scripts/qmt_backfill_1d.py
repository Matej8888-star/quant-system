#!/usr/bin/env python
"""QMT 1d backfill: June 11-25, 2026 — all A-share stocks.

Run with venv Python:
    D:/stock-monitor/.venv/Scripts/python.exe scripts/qmt_backfill_1d.py

Writes:
    E:/quant_data/raw/1d/{code}_1d.csv   — per-stock CSV
    D:/stock-monitor/data/history/daily/{code}.parquet — parquet history
"""

import sys
import os
import csv
import time
from pathlib import Path

# Ensure xtquant importable
_qmt_site = r"D:\国金证券QMT交易端\bin.x64\Lib\site-packages"
if os.path.exists(_qmt_site):
    sys.path.insert(0, _qmt_site)

from xtquant import xtdata

ROOT = Path("D:/stock-monitor")
CSV_DIR = Path("E:/quant_data/raw/1d")
PARQUET_DIR = ROOT / "data" / "history" / "daily"

START_DATE = "20260611"
END_DATE = "20260625"


def main():
    CSV_DIR.mkdir(parents=True, exist_ok=True)
    PARQUET_DIR.mkdir(parents=True, exist_ok=True)

    # Get stock list
    raw = xtdata.get_stock_list_in_sector("沪深A股")
    if not raw or len(raw) < 1000:
        print(f"ERROR: only {len(raw) if raw else 0} stocks returned")
        return 1

    codes = [(c.split(".")[0], c) for c in raw]
    total = len(codes)
    print(f"Total stocks: {total}")

    # Download all history data in one batch
    print(f"Downloading {START_DATE} ~ {END_DATE} 1d data for {total} stocks...")
    t0 = time.time()

    try:
        # Try batch download first
        xtdata.download_history_data2(raw, "1d", START_DATE, END_DATE)
        print(f"Batch download OK ({time.time() - t0:.0f}s)")
    except Exception as e:
        print(f"Batch download failed ({e}), using per-stock fallback...")
        for i, qc in enumerate(raw):
            try:
                xtdata.download_history_data(qc, "1d", START_DATE, END_DATE)
            except Exception:
                pass
            if (i + 1) % 500 == 0:
                print(f"  Downloaded {i + 1}/{total} ({time.time() - t0:.0f}s)")
        print(f"Per-stock download done ({time.time() - t0:.0f}s)")

    # Retrieve data for each stock
    print("Retrieving per-stock data...")
    success = 0
    skipped = 0
    failed = 0

    for code6, qc in codes:
        try:
            data = xtdata.get_market_data_ex(
                ["open", "high", "low", "close", "volume", "amount"],
                [qc],
                period="1d",
                start_time=START_DATE,
                end_time=END_DATE,
                count=-1,
            )
            df = data.get(qc)
            if df is None or (hasattr(df, 'empty') and df.empty):
                skipped += 1
                continue

            # ── Save per-stock CSV to E:\quant_data\raw\1d\ ──
            csv_path = CSV_DIR / f"{code6}_1d.csv"
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["datetime", "open", "high", "low", "close", "volume", "amount"])
                for idx, row in df.iterrows():
                    date_str = str(idx)[:10].replace("-", "")
                    writer.writerow([
                        date_str,
                        row.get("open", 0),
                        row.get("high", 0),
                        row.get("low", 0),
                        row.get("close", 0),
                        row.get("volume", 0),
                        row.get("amount", 0),
                    ])

            # ── Update parquet history ──
            parquet_path = PARQUET_DIR / f"{code6}.parquet"
            try:
                import pandas as pd
                if parquet_path.exists():
                    existing = pd.read_parquet(parquet_path)
                    # Merge: keep old data, append/overwrite new dates
                    if 'datetime' in existing.columns:
                        existing['datetime'] = pd.to_datetime(existing['datetime'])
                        existing = existing.set_index('datetime')
                    # Standardize new data
                    df_new = df.copy()
                    df_new.index = pd.to_datetime(df_new.index)
                    # Combine, dropping old duplicates
                    combined = pd.concat([existing[~existing.index.isin(df_new.index)], df_new])
                    combined = combined.sort_index()
                    # Standardize columns
                    col_map = {c: c for c in combined.columns}
                    col_map.update({
                        'open': 'open_price', 'high': 'high_price',
                        'low': 'low_price', 'close': 'close_price',
                    })
                    # Only rename if old-style columns exist
                    for old, new in col_map.items():
                        if old in combined.columns and new not in combined.columns:
                            combined[new] = combined[old]
                    # Keep standardized columns
                    keep_cols = [c for c in ['open_price', 'high_price', 'low_price',
                                              'close_price', 'volume', 'amount'] if c in combined.columns]
                    combined = combined[keep_cols]
                    combined.to_parquet(parquet_path)
                else:
                    # New file: standardize columns
                    df_out = df.rename(columns={
                        'open': 'open_price', 'high': 'high_price',
                        'low': 'low_price', 'close': 'close_price',
                    })
                    df_out.to_parquet(parquet_path)
            except Exception:
                # Fallback: just write the new data
                df.to_parquet(parquet_path)

            success += 1

        except Exception:
            failed += 1

        if (success + failed) % 500 == 0:
            print(f"  Progress: {success + failed}/{total} (ok={success}, skip={skipped}, fail={failed})")

    elapsed = time.time() - t0
    print(f"\nDone: {success} ok, {skipped} skipped, {failed} failed in {elapsed:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
