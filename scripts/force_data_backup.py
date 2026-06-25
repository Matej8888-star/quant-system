#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Force data backup — emergency catch-up when data is stale.

Uses subprocess-isolated QMTDataCollector (calls QMT Python worker).
No direct xtquant import needed on system Python.

Usage:
    python scripts/force_data_backup.py              # Today, QMT + akshare
    python scripts/force_data_backup.py 20260611     # Specific date
    python scripts/force_data_backup.py --qmt-only   # QMT collector only
    python scripts/force_data_backup.py --ak-only    # akshare only
"""

import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def force_qmt_collect(date_str):
    """Collect full-market daily snapshot via QMT subprocess worker."""
    print("[ForceBackup] QMT collection for {} ...".format(date_str))
    try:
        from src.data_layer.qmt_data_collector import QMTDataCollector
        qmt = QMTDataCollector()
        if not qmt.is_available():
            print("  QMT NOT RUNNING — start XtMiniQmt.exe first")
            return False
        df = qmt.collect_daily(date_str)
        if df is not None and len(df) > 1000:
            print("  QMT daily: {} records [OK]".format(len(df)))
            return True
        else:
            print("  QMT daily: FAILED — trying history fallback")
            df = qmt.collect_history(date_str)
            if df is not None and len(df) > 1000:
                print("  QMT history: {} records [OK]".format(len(df)))
                return True
            print("  QMT history: also FAILED")
            return False
    except Exception as e:
        print("  QMT error: {}".format(e))
        return False


def force_akshare_collection(date_str):
    """Immediate akshare data collection."""
    print("[ForceBackup] akshare collection for {} ...".format(date_str))
    from src.data_ops.data_scheduler import DataScheduler
    scheduler = DataScheduler(date_str)
    results = scheduler.run_akshare_collection()
    ok = sum(1 for v in results.values() if v is True)
    skipped = sum(1 for v in results.values() if v is None)
    fail = sum(1 for v in results.values() if v is False)
    print("  akshare: {} ok, {} skipped, {} failed".format(ok, skipped, fail))
    for task, status in sorted(results.items()):
        icon = "[OK]" if status is True else ("[SKIP]" if status is None else "[FAIL]")
        print("    {} {}".format(task.replace("akshare_", ""), icon))
    return fail == 0


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Force Data Backup")
    parser.add_argument("date", nargs="?", default=None,
                        help="Target date YYYYMMDD (default: today)")
    parser.add_argument("--qmt-only", action="store_true", help="QMT collection only")
    parser.add_argument("--ak-only", action="store_true", help="akshare only")
    args = parser.parse_args()

    date_str = args.date or __import__("datetime").datetime.now().strftime("%Y%m%d")
    print("=" * 50)
    print("[ForceBackup] Date: {}".format(date_str))
    print("=" * 50)

    qmt_ok = ak_ok = True
    if not args.ak_only:
        qmt_ok = force_qmt_collect(date_str)
    if not args.qmt_only:
        ak_ok = force_akshare_collection(date_str)

    print("=" * 50)
    if qmt_ok and ak_ok:
        print("[ForceBackup] All tasks completed successfully")
    else:
        print("[ForceBackup] Some tasks failed — check logs")
    print("=" * 50)
