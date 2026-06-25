# -*- coding: utf-8 -*-
"""QMT Data Collector — primary data source for daily market data.

Architecture: subprocess isolation.
  - System Python (3.10) runs this module → subprocess calls QMT Python (3.6)
  - Worker: scripts/qmt_collect_worker.py handles xtdata API
  - Fallback: akshare when QMT process not running

No direct xtquant import — avoids ModuleNotFoundError on system Python.
"""

import os
import sys
import json
import subprocess
import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger("data_layer.qmt_collector")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from config.paths import QMT_PYTHON, QMT_COLLECT_WORKER as _WORKER
except ImportError:
    QMT_PYTHON = r"D:\国金证券QMT交易端\bin.x64\python.exe"
    _WORKER = os.path.join(ROOT, "scripts", "qmt_collect_worker.py")
WORKER_SCRIPT = _WORKER


class QMTDataCollector:
    """Primary data collector — subprocess-isolated QMT xtdata calls.

    Usage:
        collector = QMTDataCollector()
        if collector.is_available():
            df = collector.collect_daily("20260616")
    """

    def __init__(self, qmt_python=None, worker_script=None):
        # P0 fix (2026-06-25): Use venv Python which has xtquant importable.
        # QMT's bundled pythonw.exe has encoding issues when called via subprocess.
        _venv_python = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
        if os.path.exists(_venv_python):
            self.qmt_python = qmt_python or _venv_python
        else:
            self.qmt_python = qmt_python or QMT_PYTHON
        self.worker = worker_script or WORKER_SCRIPT
        self._available = None

    # ── Availability check ──

    def is_available(self):
        """Check if QMT (XtMiniQmt.exe) is running."""
        if self._available is not None:
            return self._available

        # Check 1: XtMiniQmt.exe process
        try:
            result = subprocess.run(
                ["tasklist", "/fi", "imagename eq XtMiniQmt.exe"],
                capture_output=True, text=True, timeout=5,
            )
            if "XtMiniQmt.exe" in result.stdout:
                self._available = True
                return True
        except Exception:
            pass

        # Check 2: Fallback — can we run the worker at all?
        if os.path.exists(self.qmt_python) and os.path.exists(self.worker):
            try:
                result = subprocess.run(
                    [self.qmt_python, self.worker, "--date", "20260616",
                     "--output", os.path.join(ROOT, "data", "_qmt_test.parquet"),
                     "--type", "daily"],
                    capture_output=True, text=True, timeout=60,
                )
                if '"status": "ok"' in (result.stdout or ""):
                    self._available = True
                    # Clean up test file
                    test_path = os.path.join(ROOT, "data", "_qmt_test.parquet")
                    if os.path.exists(test_path):
                        os.remove(test_path)
                    return True
            except Exception:
                pass

        self._available = False
        return False

    # ── Subprocess worker call ──

    def _run_worker(self, date_str, output_path, collect_type="daily",
                    end_date=None, timeout=300):
        """Call QMT Python worker subprocess, parse JSON result."""
        cmd = [
            self.qmt_python, self.worker,
            "--date", date_str,
            "--output", output_path,
            "--type", collect_type,
        ]
        if end_date:
            cmd.extend(["--end-date", end_date])

        try:
            result = subprocess.run(cmd, capture_output=True, text=True,
                                    timeout=timeout)
            # Parse last JSON line from stdout
            for line in reversed((result.stdout or "").strip().split("\n")):
                line = line.strip()
                if line.startswith("{") and line.endswith("}"):
                    return json.loads(line)
            # If no JSON found, check stderr
            if result.stderr:
                logger.warning("[QMTCollector] worker stderr: {}".format(
                    result.stderr[:200]))
            return {"status": "fail", "error": "no json output from worker"}
        except subprocess.TimeoutExpired:
            return {"status": "fail", "error": "timeout after {}s".format(timeout)}
        except Exception as e:
            return {"status": "fail", "error": str(e)[:200]}

    # ── Daily collection ──

    def collect_daily(self, date_str):
        """Collect full-market daily snapshot via QMT worker subprocess.

        Returns DataFrame with columns: code, name, open, high, low, close,
        volume, amount, date. Returns None if QMT unavailable or worker fails.
        """
        output_path = os.path.join(
            ROOT, "data", "raw_akshare", "stock_info",
            "stock_info_{}.parquet".format(date_str))
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

        result = self._run_worker(date_str, output_path, "daily")

        if result.get("status") == "ok":
            try:
                import pandas as pd
                df = pd.read_parquet(output_path)
                logger.info("[QMTCollector] collect_daily: {} records".format(len(df)))
                return df
            except Exception as e:
                logger.warning("[QMTCollector] read parquet failed: {}".format(e))
                return None

        logger.warning("[QMTCollector] worker failed: {}".format(
            result.get("error", "unknown")))
        return None

    # ── History collection ──

    def collect_history(self, start_date, end_date=None):
        """Collect historical daily kline for all stocks.

        Returns DataFrame or None.
        """
        end_date = end_date or start_date
        output_path = os.path.join(
            ROOT, "data", "raw_akshare", "stock_info",
            "history_{}_{}.parquet".format(start_date, end_date))
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

        result = self._run_worker(start_date, output_path, "history",
                                  end_date=end_date, timeout=600)

        if result.get("status") == "ok":
            try:
                import pandas as pd
                df = pd.read_parquet(output_path)
                logger.info("[QMTCollector] collect_history: {} rows".format(len(df)))
                return df
            except Exception as e:
                logger.warning("[QMTCollector] read parquet failed: {}".format(e))
                return None

        logger.warning("[QMTCollector] history worker failed: {}".format(
            result.get("error", "unknown")))
        return None

    # ── Stock list ──

    def get_all_codes(self) -> List[str]:
        """Get all A-share codes. Tries QMT first, falls back to cached list."""
        # Try QMT worker for stock list
        output_path = os.path.join(ROOT, "data", "_codes_test.parquet")
        result = self._run_worker("20260616", output_path, "daily", timeout=60)

        if result.get("status") == "ok":
            try:
                import pandas as pd
                df = pd.read_parquet(output_path)
                codes = df["code"].astype(str).str.zfill(6).tolist()
                if os.path.exists(output_path):
                    os.remove(output_path)
                return codes
            except Exception:
                pass

        # Fallback: try reading from cached parquet
        cache_dir = os.path.join(ROOT, "data", "raw_akshare", "stock_info")
        if os.path.exists(cache_dir):
            import glob as _glob
            files = sorted(_glob.glob(os.path.join(cache_dir, "*.parquet")))
            for f in reversed(files):
                try:
                    import pandas as pd
                    df = pd.read_parquet(f)
                    if "code" in df.columns:
                        return df["code"].astype(str).str.zfill(6).unique().tolist()
                except Exception:
                    continue

        return []
