#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QMT Collect Worker — standalone script runs under QMT-bundled Python 3.6.

Called by qmt_data_collector.py via subprocess. Outputs JSON result to stdout.

Usage (by QMT Python):
    D:/path/to/qmt/bin.x64/python.exe scripts/qmt_collect_worker.py \
        --date 20260616 --output D:/stock-monitor/data/.../daily_20260616.parquet \
        --type daily

Output (stdout, last line is JSON):
    {"status": "ok", "count": 5208, "source": "qmt", "date": "20260616"}
    {"status": "fail", "error": "QMT not logged in"}
"""

import sys
import os
import json
import argparse

# QMT xtquant lives in the bin.x64 Lib/site-packages
_qmt_site = r"D:\国金证券QMT交易端\bin.x64\Lib\site-packages"
try:
    from config.paths import QMT_SITE_PACKAGES
    _qmt_site = QMT_SITE_PACKAGES
except ImportError:
    pass
if os.path.exists(_qmt_site):
    sys.path.insert(0, _qmt_site)

try:
    from xtquant import xtdata
except ImportError:
    print(json.dumps({"status": "fail", "error": "xtquant.xtdata import failed"},
                     ensure_ascii=False))
    sys.exit(1)


def collect_daily(date_str, output_path):
    """Collect daily kline for all A-share stocks via download + get_market_data.

    P0 fix (2026-06-25): Replaced get_full_tick() with download_history_data() +
    get_market_data(). get_full_tick() only works during market hours; after hours
    it returns empty. download_history_data() retrieves completed daily bars from
    QMT's local cache, which works at any time.

    Output columns match strategy expectations:
      code (str), name (str), open, high, low, close (float64),
      volume, amount (float64), date (str)
    """
    import time as _time

    try:
        raw = xtdata.get_stock_list_in_sector("沪深A股")
        if not raw or len(raw) < 1000:
            return {"status": "fail", "error": "get_stock_list_in_sector returned < 1000 stocks"}

        # ── Download history data for target date ──
        # Try batch download (download_history_data2) first, fall back to per-stock
        _batch_download(raw, "1d", date_str, date_str)

        # ── Retrieve 1d bars for each stock ──
        codes_6 = []
        qmt_codes = []
        for c in raw:
            codes_6.append(c.split(".")[0])
            qmt_codes.append(c)

        # Fetch all at once via get_market_data_ex with stock list
        try:
            market_data = xtdata.get_market_data_ex(
                ["open", "high", "low", "close", "volume", "amount"],
                qmt_codes,
                period="1d",
                start_time=date_str,
                end_time=date_str,
                count=-1,
            )
        except Exception:
            market_data = {}

        records = []
        for code, qc in zip(codes_6, qmt_codes):
            try:
                df_stock = market_data.get(qc)
                if df_stock is None or (hasattr(df_stock, 'empty') and df_stock.empty):
                    continue

                row = df_stock.iloc[-1] if hasattr(df_stock, 'iloc') else df_stock
                open_p = float(row.get("open", 0))
                high_p = float(row.get("high", 0))
                low_p = float(row.get("low", 0))
                close_p = float(row.get("close", 0))
                vol = float(row.get("volume", 0))
                amt = float(row.get("amount", 0))

                if close_p <= 0:
                    continue
                if amt <= 0 and vol > 0 and close_p > 0:
                    amt = close_p * vol

                records.append({
                    "code": str(code),
                    "open": open_p,
                    "high": high_p,
                    "low": low_p,
                    "close": close_p,
                    "volume": vol,
                    "amount": amt,
                    "date": str(date_str),
                })
            except Exception:
                continue

        if not records:
            return {"status": "fail", "error": "0 valid records after filtering"}

        # Save to Parquet
        try:
            import pandas as pd
            df = pd.DataFrame(records)
            df["code"] = df["code"].astype(str)
            df["date"] = df["date"].astype(str)
            df = df.rename(columns={
                "open": "open_price",
                "high": "high_price",
                "low": "low_price",
                "close": "close_price",
            })
            df.to_parquet(output_path, index=False)
        except ImportError:
            import csv
            with open(output_path.replace(".parquet", ".csv"), "w", newline="",
                      encoding="utf-8") as f:
                if records:
                    w = csv.DictWriter(f, fieldnames=records[0].keys())
                    w.writeheader()
                    w.writerows(records)

        return {"status": "ok", "count": len(records), "source": "qmt",
                "date": date_str}

    except Exception as e:
        return {"status": "fail", "error": str(e)[:200]}


def _batch_download(stock_list, period, start_date, end_date):
    """Download history data for all stocks. Tries batch API first."""
    # Method 1: download_history_data2 (batch, available in newer xtquant)
    try:
        if hasattr(xtdata, 'download_history_data2'):
            xtdata.download_history_data2(stock_list, period, start_date, end_date)
            return
    except Exception:
        pass

    # Method 2: Per-stock download in batches of 200 for progress tracking
    total = len(stock_list)
    batch_size = 200
    for i in range(0, total, batch_size):
        batch = stock_list[i:i + batch_size]
        for qc in batch:
            try:
                xtdata.download_history_data(qc, period, start_date, end_date)
            except Exception:
                pass


def collect_history(start_date, end_date, output_path):
    """Collect historical daily kline for all A-share stocks."""
    try:
        raw = xtdata.get_stock_list_in_sector("沪深A股")
        if not raw or len(raw) < 1000:
            return {"status": "fail", "error": "get_stock_list_in_sector returned < 1000 stocks"}

        success = 0
        fail = 0
        all_records = []

        for qc in raw:
            try:
                xtdata.download_history_data(qc, "1d", start_date, end_date)
                data = xtdata.get_market_data(
                    stock_list=[qc], period="1d",
                    start_time=start_date, end_time=end_date)
                if data and qc in data and not data[qc].empty:
                    df = data[qc]
                    df["code"] = qc.split(".")[0]
                    all_records.append(df)
                    success += 1
                else:
                    fail += 1
            except Exception:
                fail += 1

        if not all_records:
            return {"status": "fail", "error": "0 stocks downloaded"}

        import pandas as pd
        combined = pd.concat(all_records, ignore_index=True)
        combined.to_parquet(output_path, index=False)

        return {"status": "ok", "count": success, "failed": fail,
                "total_rows": len(combined), "source": "qmt"}

    except Exception as e:
        return {"status": "fail", "error": str(e)[:200]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="QMT Collect Worker")
    parser.add_argument("--date", required=True, help="Trading date YYYYMMDD")
    parser.add_argument("--end-date", default=None, help="End date for history mode")
    parser.add_argument("--output", required=True, help="Output parquet path")
    parser.add_argument("--type", default="daily", choices=["daily", "history"],
                        help="Collection type")
    args = parser.parse_args()

    if args.type == "daily":
        result = collect_daily(args.date, args.output)
    else:
        end_date = args.end_date or args.date
        result = collect_history(args.date, end_date, args.output)

    # JSON result on stdout — caller parses the last JSON line
    print(json.dumps(result, ensure_ascii=False))
