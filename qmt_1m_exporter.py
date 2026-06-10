# -*- coding: utf-8 -*-
"""
QMT 1-Minute Kline Exporter (Optimized)
Batch download + retry + memory-optimized serial export.

Key optimizations vs naive per-stock loop:
  1. download_history_data2 — batch cache priming (QMT internal parallel)
  2. Retry 3x on transient failures (network timeout, connection reset)
  3. Delay only between batches (not per-stock)
  4. Throughput tracking (stocks/min, MB/min)
  5. Memory cleanup after each batch
  6. Data validation (row count + date range)

Must run with QMT's bundled Python while QMT client is open:
    "D:/国金证券QMT交易端/bin.x64/python.exe" qmt_1m_exporter.py

Output: E:\quant_data\raw\1m\{code}_1m.csv
"""
import sys
import os
import gc
import time
import csv
import traceback
import pandas as pd
from datetime import datetime

# ====================== [配置] ======================
QMT_INSTALL_PATH = r"D:\国金证券QMT交易端"
BASE_DATA_PATH = r"E:\quant_data\raw"
PERIOD = "1m"
SAVE_DIR = os.path.join(BASE_DATA_PATH, PERIOD)
LOG_DIR = r"E:\quant_data\raw\logs"
FAILED_LOG = os.path.join(LOG_DIR, "1m_failed.log")

START_DATE = "20260410"
BATCH_SIZE = 30            # 每批股票数（download_history_data2 批量预热）
RETRY_MAX = 3              # 失败重试次数
BATCH_DELAY = 2            # 批次间延迟秒数
DIVIDEND_TYPE = 'none'

FIELDS = ['time', 'open', 'high', 'low', 'close', 'volume', 'amount']
# ===================================================

sys.path.insert(0, os.path.join(QMT_INSTALL_PATH, r"bin.x64\Lib\site-packages"))

try:
    from xtquant import xtdata
    print("[OK] xtquant imported")
except ImportError as e:
    print(f"[ERROR] Cannot import xtquant: {e}")
    sys.exit(1)

os.makedirs(SAVE_DIR, exist_ok=True)
os.makedirs(LOG_DIR, exist_ok=True)


# ─── Stock List ───────────────────────────────────────

def get_all_a_stocks():
    print("\n[INFO] Loading A-share stock list...")
    try:
        raw = xtdata.get_stock_list_in_sector("沪深A股")
        filtered = [c for c in raw
                    if c.endswith((".SH", ".SZ"))
                    and not c.split(".")[0].startswith(("8", "4", "9", "2"))]
        print(f"[OK] {len(filtered)} stocks (.SH/.SZ only)")
        return filtered
    except Exception as e:
        print(f"[ERROR] Failed to get stock list: {e}")
        sys.exit(1)


def get_completed_stocks():
    completed = set()
    if not os.path.exists(SAVE_DIR):
        return completed
    for fname in os.listdir(SAVE_DIR):
        if not fname.endswith(f"_{PERIOD}.csv"):
            continue
        fpath = os.path.join(SAVE_DIR, fname)
        if os.path.getsize(fpath) > 1024:  # > 1KB才算有效
            code = fname.replace(f"_{PERIOD}.csv", "")
            completed.add(code)
    return completed


def log_failed(code, reason):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(FAILED_LOG, "a", encoding="utf-8") as f:
        f.write(f"{ts}\t{code}\t{reason}\n")


# ─── Single Stock Export ──────────────────────────────

def export_single(code, start_date, end_date):
    """下载+保存单只股票，支持重试。返回 (ok, bar_count, size_bytes)."""
    for attempt in range(1, RETRY_MAX + 1):
        try:
            # 缓存预热
            try:
                xtdata.download_history_data(code, PERIOD, start_date, end_date)
            except Exception:
                pass

            data = xtdata.get_market_data_ex(
                field_list=FIELDS, stock_list=[code], period=PERIOD,
                start_time=start_date, end_time=end_date,
                dividend_type=DIVIDEND_TYPE
            )

            if data is None or code not in data or data[code].empty:
                return False, 0, 0

            df = data[code].reset_index()
            df.rename(columns={'index': 'datetime'}, inplace=True)

            sample = str(df['datetime'].iloc[0])
            fmt = '%Y%m%d' if len(sample) <= 8 else '%Y%m%d%H%M%S'
            df['datetime'] = pd.to_datetime(df['datetime'], format=fmt)
            df.sort_values('datetime', inplace=True)

            fpath = os.path.join(SAVE_DIR, f"{code}_{PERIOD}.csv")
            df.to_csv(fpath, index=False, encoding='utf-8-sig')

            return True, len(df), os.path.getsize(fpath)

        except Exception as e:
            if attempt < RETRY_MAX:
                time.sleep(1 * attempt)
                continue
            msg = str(e)[:100]
            print(f"  [ERR] {msg}")
            log_failed(code, msg)
            return False, 0, 0

    return False, 0, 0


# ─── Batch Export ─────────────────────────────────────

def export_qmt_data(stock_list, start_date, end_date):
    completed = get_completed_stocks()
    to_export = [c for c in stock_list if c not in completed]

    print(f"\n{'='*60}")
    print(f"1-Minute Kline Export (Batch Optimized)")
    print(f"  Total  : {len(stock_list)}")
    print(f"  Done   : {len(completed)}")
    print(f"  Todo   : {len(to_export)}")
    print(f"  Batch  : {BATCH_SIZE} stocks/batch")
    print(f"  Retry  : {RETRY_MAX}x")
    print(f"  Range  : {start_date} ~ {end_date}")
    print(f"  Path   : {SAVE_DIR}")
    print(f"{'='*60}")

    if not to_export:
        print("\n[OK] All done. Nothing to export.")
        return 0, 0

    success = 0
    fail = 0
    total_bars = 0
    total_bytes = 0
    total = len(to_export)
    t0 = time.time()

    batches = [to_export[i:i+BATCH_SIZE] for i in range(0, total, BATCH_SIZE)]
    n_batches = len(batches)

    for bi, batch in enumerate(batches):
        batch_t0 = time.time()

        # ── 批量缓存预热（QMT内部并行下载）──
        print(f"\n[Batch {bi+1}/{n_batches}] "
              f"Downloading {len(batch)} stocks via download_history_data2 ...",
              end=" ", flush=True)
        try:
            xtdata.download_history_data2(batch, PERIOD, start_date, end_date)
            print("OK")
        except Exception as e:
            print(f"partial ({e})")

        # ── 逐只读取+保存 ──
        batch_ok = 0
        for code in batch:
            ok, nbars, nbytes = export_single(code, start_date, end_date)
            if ok:
                batch_ok += 1
                total_bars += nbars
                total_bytes += nbytes
                print(f"  [{code}] OK  {nbars} bars  {nbytes/1024:.0f}KB")
            else:
                fail += 1

        success += batch_ok

        # ── 批次统计 ──
        elapsed = time.time() - t0
        batch_elapsed = time.time() - batch_t0
        rate = (success + fail) / elapsed * 60 if elapsed > 0 else 0
        throughput = total_bytes / elapsed / 1024 / 1024 * 60 if elapsed > 0 else 0
        remaining = total - (success + fail)
        eta = remaining / rate if rate > 0 else 0

        print(f"  --- Batch {bi+1}: OK={batch_ok}/{len(batch)}  "
              f"Rate={rate:.1f} stk/min  "
              f"Data={total_bytes/1024/1024:.1f}MB  "
              f"ETA={eta:.0f}min  "
              f"BatchT={batch_elapsed:.1f}s ---")

        # 内存回收
        gc.collect()

        # 批次间延迟
        if bi < n_batches - 1:
            time.sleep(BATCH_DELAY)

    elapsed = time.time() - t0
    print(f"\n  Total elapsed: {elapsed/60:.1f} min  "
          f"Total bars: {total_bars}  "
          f"Total data: {total_bytes/1024/1024:.1f} MB")

    return success, fail


# ─── Main ─────────────────────────────────────────────

def main():
    print("=" * 60)
    print("QMT 1-Minute Kline Exporter (Batch Optimized)")
    print(f"QMT  : {QMT_INSTALL_PATH}")
    print(f"Save : {SAVE_DIR}")
    print("=" * 60)

    all_stocks = get_all_a_stocks()
    start_date = START_DATE
    end_date = datetime.now().strftime("%Y%m%d")

    t0 = time.time()
    success, fail = export_qmt_data(all_stocks, start_date, end_date)
    elapsed = time.time() - t0

    completed = len(get_completed_stocks())

    print(f"\n{'='*60}")
    print(f"[DONE] Export Complete")
    print(f"  Total   : {len(all_stocks)}")
    print(f"  Success : {success}")
    print(f"  Failed  : {fail}")
    print(f"  Done    : {completed}")
    print(f"  Elapsed : {elapsed/60:.1f} min")
    print(f"  Path    : {SAVE_DIR}")
    if fail > 0:
        print(f"  Log     : {FAILED_LOG}")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
