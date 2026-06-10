# -*- coding: utf-8 -*-
"""
QMT 5-Minute Kline Exporter
Full A-share 5-minute data download with checkpoint resume.

Must run with QMT's bundled Python while QMT client is open:
    "D:/国金证券QMT交易端/bin.x64/python.exe" qmt_5m_exporter.py

Data range: ~1 year (QMT 5m limit)
Output: E:\quant_data\raw\5m\{code}_5m.csv
"""
import sys
import os
import time
import csv
import traceback
import pandas as pd
from datetime import datetime

# ====================== [配置参数] ======================
QMT_INSTALL_PATH = r"D:\国金证券QMT交易端"
BASE_DATA_PATH = r"E:\quant_data\raw"
PERIOD = "5m"
SAVE_DIR = os.path.join(BASE_DATA_PATH, PERIOD)
LOG_DIR = r"E:\quant_data\logs"
FAILED_LOG = os.path.join(LOG_DIR, "5m_failed.log")

# QMT 5分钟数据最多回溯约1年
START_DATE = "20250609"
# end_date 在 main() 中动态生成

BATCH_SIZE = 50           # 每批显示间隔
REQUEST_DELAY = 3          # 每次请求后等待秒数
DIVIDEND_TYPE = 'front'

FIELDS = ['time', 'open', 'high', 'low', 'close', 'volume', 'amount']
# =========================================================

# 添加QMT库路径
sys.path.insert(0, os.path.join(QMT_INSTALL_PATH, r"bin.x64\Lib\site-packages"))

try:
    from xtquant import xtdata
    print("[OK] xtquant imported")
except ImportError as e:
    print(f"[ERROR] Cannot import xtquant: {e}")
    sys.exit(1)

# 确保目录存在
os.makedirs(SAVE_DIR, exist_ok=True)
os.makedirs(LOG_DIR, exist_ok=True)


def get_all_a_stocks():
    """获取全A股列表（已含 .SH/.SZ 后缀）。"""
    print("\n[INFO] Loading A-share stock list...")
    try:
        raw = xtdata.get_stock_list_in_sector("沪深A股")
        # 过滤：排除8开头(北交所/新三板)、4开头
        filtered = [c for c in raw
                    if not c.split(".")[0].startswith(("8", "4"))]
        print(f"[OK] {len(filtered)} stocks loaded")
        return filtered
    except Exception as e:
        print(f"[ERROR] Failed to get stock list: {e}")
        sys.exit(1)


def get_completed_stocks():
    """扫描已下载的股票（CSV存在且非空），返回已完成的code集合。"""
    completed = set()
    if not os.path.exists(SAVE_DIR):
        return completed
    for fname in os.listdir(SAVE_DIR):
        if not fname.endswith(f"_{PERIOD}.csv"):
            continue
        fpath = os.path.join(SAVE_DIR, fname)
        if os.path.getsize(fpath) > 0:
            # 从文件名提取code: "000001.SZ_5m.csv" -> "000001.SZ"
            code = fname.replace(f"_{PERIOD}.csv", "")
            completed.add(code)
    return completed


def log_failed(code, reason):
    """记录下载失败的股票到日志文件。"""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(FAILED_LOG, "a", encoding="utf-8") as f:
        f.write(f"{timestamp}\t{code}\t{reason}\n")


def export_single_stock(code, start_date, end_date):
    """下载并保存单只股票的5分钟K线数据。

    Returns:
        True:  成功
        False: 失败（数据不存在或异常）
    """
    try:
        # 缓存预热（位置参数，无额外kwarg）
        try:
            xtdata.download_history_data(code, PERIOD, start_date, end_date)
        except Exception:
            pass  # 预热失败不阻断，后续读取可能命中已有缓存

        # 读取数据
        data = xtdata.get_market_data_ex(
            field_list=FIELDS,
            stock_list=[code],
            period=PERIOD,
            start_time=start_date,
            end_time=end_date,
            dividend_type=DIVIDEND_TYPE
        )

        if data is None or code not in data or data[code].empty:
            return False

        # 转DataFrame
        df = data[code].reset_index()
        df.rename(columns={'index': 'datetime'}, inplace=True)

        # 5分钟数据时间戳为14位(YYYYMMDDHHMMSS)
        sample = str(df['datetime'].iloc[0])
        date_fmt = '%Y%m%d' if len(sample) <= 8 else '%Y%m%d%H%M%S'
        df['datetime'] = pd.to_datetime(df['datetime'], format=date_fmt)
        df.sort_values('datetime', inplace=True)

        # 保存CSV
        fname = f"{code}_{PERIOD}.csv"
        fpath = os.path.join(SAVE_DIR, fname)
        df.to_csv(fpath, index=False, encoding='utf-8-sig')

        return True

    except Exception as e:
        msg = str(e)
        print(f"  [ERROR] {msg}")
        traceback.print_exc()
        log_failed(code, msg)
        return False


def export_qmt_data(stock_list, start_date, end_date):
    """逐只导出5分钟数据，支持断点续传。

    Returns:
        (success_count, fail_count)
    """
    # 断点续传：加载已完成列表
    completed = get_completed_stocks()
    to_export = [c for c in stock_list if c not in completed]

    total_all = len(stock_list)
    total_done = len(completed)
    total_todo = len(to_export)

    print(f"\n{'='*60}")
    print(f"5-Minute Kline Export")
    print(f"  Total stocks : {total_all}")
    print(f"  Already done : {total_done}")
    print(f"  To export    : {total_todo}")
    print(f"  Date range   : {start_date} ~ {end_date}")
    print(f"  Save path    : {SAVE_DIR}")
    print(f"{'='*60}")

    if not to_export:
        print("\n[OK] All stocks already exported. Nothing to do.")
        return 0, 0

    success = 0
    fail = 0
    total = len(to_export)
    start_time = time.time()

    for i, code in enumerate(to_export):
        pct = (i + 1) / total * 100
        remaining = total - (i + 1)

        # 进度前缀
        print(f"[{i+1}/{total} {pct:.1f}%] {code} ...", end=" ", flush=True)

        if export_single_stock(code, start_date, end_date):
            print("OK")
            success += 1
        else:
            print("FAIL")
            fail += 1

        # 每 BATCH_SIZE 只输出一次统计摘要
        if (i + 1) % BATCH_SIZE == 0:
            elapsed = time.time() - start_time
            rate = (i + 1) / elapsed if elapsed > 0 else 0
            eta = (remaining / rate) if rate > 0 else 0
            print(f"  --- Batch { (i+1)//BATCH_SIZE }: "
                  f"OK={success} FAIL={fail} "
                  f"ETA={eta/60:.0f}min "
                  f"Rate={rate:.1f}/s ---")

        # QMT接口限流
        time.sleep(REQUEST_DELAY)

    return success, fail


def main():
    print("=" * 60)
    print("QMT 5-Minute Kline Exporter")
    print(f"QMT path : {QMT_INSTALL_PATH}")
    print(f"Save path: {SAVE_DIR}")
    print("=" * 60)

    # 获取股票列表
    all_stocks = get_all_a_stocks()

    # 日期范围
    start_date = START_DATE
    end_date = datetime.now().strftime("%Y%m%d")

    # 导出
    success, fail = export_qmt_data(all_stocks, start_date, end_date)

    # 统计
    total = len(all_stocks)
    completed = len(get_completed_stocks())

    print(f"\n{'='*60}")
    print(f"[DONE] Export Complete")
    print(f"  Total stocks : {total}")
    print(f"  Exported     : {success}")
    print(f"  Failed       : {fail}")
    print(f"  Total done   : {completed}")
    print(f"  Save path    : {SAVE_DIR}")
    if fail > 0:
        print(f"  Failed log   : {FAILED_LOG}")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
