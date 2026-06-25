# -*- coding: utf-8 -*-
"""Daily DataOps scheduler — orchestrates data collection, quality check, backtest.

Runs independently from main trading loop. Triggered by time checkpoints.
Designed for Windows Task Scheduler or manual invocation.
"""

import os
import sys
import json
import time
import logging
import traceback
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

logger = logging.getLogger("data_ops.scheduler")

# ── Optional dependencies (mocked in tests) ──
try:
    from src.data_layer.qmt_data_collector import QMTDataCollector
except ImportError:
    QMTDataCollector = None  # type: ignore

try:
    from src.data_layer.jqdata_collector import JQDataCollector
except ImportError:
    JQDataCollector = None  # type: ignore


class DataScheduler:
    """Orchestrates daily data pipeline tasks.

    Each task records: start time, end time, success/fail, file count, target path.
    Failed tasks retry once; if still failing → CRITICAL alert via Feishu.
    """

    # ── Checkpoint schedule (hardcoded per PRD) ──
    SCHEDULE = [
        ("16:00", "akshare_daily",     "D:\\stock-monitor\\data\\raw_akshare\\stock_info"),
        ("16:15", "akshare_financial",  "D:\\stock-monitor\\data\\raw_akshare\\financial"),
        ("16:30", "akshare_sector",     "D:\\stock-monitor\\data\\raw_akshare\\sector"),
        ("16:45", "akshare_news",       "D:\\stock-monitor\\data\\raw_akshare\\news"),
        ("17:00", "qmt_1m_backup",      "E:\\quant_data\\qmt_backup\\1m"),
        ("17:10", "qmt_5m_backup",      "E:\\quant_data\\qmt_backup\\5m"),
        ("17:20", "qmt_financial_snap", "E:\\quant_data\\qmt_backup\\financial"),
        ("17:30", "qmt_tick_backup",    "E:\\quant_data\\qmt_backup\\tick"),
        ("17:40", "data_quality",       "D:\\stock-monitor\\reports"),
        ("18:00", "auto_backtest",      "D:\\stock-monitor\\reports"),
        ("18:30", "data_ops_report",    "D:\\stock-monitor\\reports"),
    ]

    # ── Chinese holiday set (YYYYMMDD) — update annually ──
    _HOLIDAYS = set()

    # ── QMT alert throttle: max 1 Feishu alert per cooldown seconds ──
    _last_qmt_alert_at: float = 0.0
    _QMT_ALERT_COOLDOWN = 600  # seconds

    def __init__(self, date_str: str = None):
        self.date_str = date_str or datetime.now().strftime("%Y%m%d")
        self.tasks_done = {}          # task_name → True/False/None
        self.task_results = []        # list of result dicts
        self._load_source_config()
        self._setup_logging()

    def _setup_logging(self):
        log_dir = os.path.join(ROOT, "logs")
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, "data_ops_{}.log".format(self.date_str))
        fh = logging.FileHandler(log_path, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger.addHandler(fh)
        logger.setLevel(logging.INFO)

    # ── Trading day check ──

    @staticmethod
    def is_trading_day(date_str: str = None) -> bool:
        """Check if date_str (YYYYMMDD) is a trading day.

        Skips weekends and known Chinese holidays.
        Returns True for trading days, False otherwise.
        """
        if date_str is None:
            date_str = datetime.now().strftime("%Y%m%d")
        dt = datetime.strptime(date_str, "%Y%m%d")
        # Weekend
        if dt.weekday() >= 5:
            return False
        # Holiday
        if date_str in DataScheduler._HOLIDAYS:
            return False
        return True

    # ── Config loading ──

    def _load_source_config(self):
        """Load data source configuration from config/data_source.yaml."""
        cfg_path = os.path.join(ROOT, "config", "data_source.yaml")
        cfg = {}
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = yaml.safe_load(f) or {}
        except Exception as e:
            logger.warning("[Config] data_source.yaml load failed: {} — using defaults".format(e))

        lc = cfg.get("local_cache", {})
        self._local_cache_enabled = bool(lc.get("enabled", False))
        self._local_cache_paths = [
            lc.get("path_1d", "E:\\quant_data\\raw\\1d"),
            lc.get("path_history", "D:\\stock-monitor\\data\\history"),
        ]

        hp = cfg.get("health_probe", {})
        self._health_timeout = int(hp.get("timeout", 5))
        self._health_retries = int(hp.get("retries", 2))

    # ── Source health probe ──

    def probe_source_health(self) -> Dict[str, Any]:
        """Detect data source availability with timeout per source.

        Returns:
            {"qmt": bool, "jqdata": bool, "local_cache": str|None}
        """
        health = {"qmt": False, "jqdata": False, "local_cache": None}

        # QMT: check process
        t0 = time.time()
        for attempt in range(self._health_retries + 1):
            try:
                health["qmt"] = self.check_qmt_status()
                if health["qmt"]:
                    break
            except Exception as e:
                logger.warning("[Health] QMT probe attempt {} failed: {}".format(attempt + 1, e))
            if time.time() - t0 > self._health_timeout:
                break

        # JQData: try auth
        t0 = time.time()
        for attempt in range(self._health_retries + 1):
            try:
                if JQDataCollector is not None:
                    jq = JQDataCollector()
                    health["jqdata"] = jq.authed
                    if health["jqdata"]:
                        break
            except ImportError:
                health["jqdata"] = False
                break
            except Exception as e:
                logger.warning("[Health] JQData probe attempt {} failed: {}".format(attempt + 1, e))
            if time.time() - t0 > self._health_timeout:
                break

        # LocalCache: get latest date
        health["local_cache"] = self.get_latest_local_cache_date()

        logger.info("[Health] QMT=%s | JQData=%s | LocalCache=%s",
                    health["qmt"], health["jqdata"], health["local_cache"])
        return health

    # ── Local cache date scanning ──

    def get_latest_local_cache_date(self) -> Optional[str]:
        """Scan configured local cache directories for newest data date.

        Returns:
            YYYYMMDD string of latest date found, or None if no data.
        """
        dirs = self._get_cache_dirs()
        if not dirs:
            return None

        latest = None
        date_re = re.compile(r"(\d{8})")

        for d in dirs:
            if not os.path.isdir(d):
                continue
            try:
                for fname in os.listdir(d):
                    m = date_re.search(fname)
                    if m:
                        d_str = m.group(1)
                        if latest is None or d_str > latest:
                            latest = d_str
            except OSError as e:
                logger.warning("[Cache] Cannot scan {}: {}".format(d, e))

        return latest

    def _get_cache_dirs(self) -> List[str]:
        """Return configured cache directories that exist on disk."""
        dirs = []
        for p in self._local_cache_paths:
            if os.path.isdir(p):
                dirs.append(p)
            else:
                logger.info("[Cache] Path not found, skipping: {}".format(p))
        return dirs

    # ── Column alignment ──

    @staticmethod
    def auto_align_columns(df: "pd.DataFrame") -> "pd.DataFrame":
        """Map arbitrary column names to standard format.

        Mapping rules:
          open / openPrice   → open_price
          close / closePrice → close_price
          high / highPrice   → high_price
          low / lowPrice     → low_price
          money / turnover   → amount
          vol                → volume

        Missing standard columns are filled with NaN and logged.

        Args:
            df: Input DataFrame with potentially non-standard columns.

        Returns:
            DataFrame with standard column names.
        """
        import pandas as pd

        # Case-insensitive column mapping
        COLUMN_ALIASES = {
            "open_price": ["open", "openprice", "open_price"],
            "close_price": ["close", "closeprice", "close_price"],
            "high_price": ["high", "highprice", "high_price"],
            "low_price": ["low", "lowprice", "low_price"],
            "volume": ["vol", "volume"],
            "amount": ["money", "turnover", "amount"],
        }

        if df.empty:
            for col in ["open_price", "close_price", "high_price",
                         "low_price", "volume", "amount"]:
                if col not in df.columns:
                    df[col] = np.nan
            return df

        result = df.copy()
        rename_map = {}

        for std_col, aliases in COLUMN_ALIASES.items():
            for alias in aliases:
                if alias in result.columns and alias != std_col:
                    rename_map[alias] = std_col
                    break

        if rename_map:
            result = result.rename(columns=rename_map)

        # Fill missing standard columns with NaN
        std_cols = ["open_price", "close_price", "high_price",
                     "low_price", "volume", "amount"]
        for col in std_cols:
            if col not in result.columns:
                result[col] = np.nan
                logger.warning("[Align] Column '{}' missing — filled NaN".format(col))

        return result

    # ── Local cache loader ──

    def _load_local_cache(self) -> Optional["pd.DataFrame"]:
        """Load latest available data from local cache directories.

        Returns:
            DataFrame with standard columns, or None if no data found.
        """
        import pandas as pd

        dirs = self._get_cache_dirs()
        if not dirs:
            logger.warning("[LocalCache] No cache directories available")
            return None

        latest_date = self.get_latest_local_cache_date()
        if not latest_date:
            logger.warning("[LocalCache] No dated files found in cache")
            return None

        # Try to find and load parquet/CSV for latest date
        date_re = re.compile(re.escape(latest_date))
        for d in dirs:
            if not os.path.isdir(d):
                continue
            try:
                for fname in sorted(os.listdir(d), reverse=True):
                    if not date_re.search(fname):
                        continue
                    fpath = os.path.join(d, fname)
                    if fname.endswith(".parquet"):
                        df = pd.read_parquet(fpath)
                        logger.info("[LocalCache] Loaded {} ({} rows) → {}".format(
                            fname, len(df), d))
                        return self.auto_align_columns(df)
                    elif fname.endswith(".csv"):
                        df = pd.read_csv(fpath)
                        logger.info("[LocalCache] Loaded {} ({} rows) → {}".format(
                            fname, len(df), d))
                        return self.auto_align_columns(df)
            except OSError as e:
                logger.warning("[LocalCache] Error reading {}: {}".format(d, e))

        logger.warning("[LocalCache] No file found for date {}".format(latest_date))
        return None

    # ── QMT status monitor ──

    def check_qmt_status(self):
        """Check if QMT (XtMiniQmt.exe) is running.

        Returns True if running, False otherwise.
        Logs warning each call; Feishu alert throttled to once per cooldown period.
        """
        import subprocess
        try:
            result = subprocess.run(
                ["tasklist", "/fi", "imagename eq XtMiniQmt.exe"],
                capture_output=True, text=True, timeout=5,
            )
            running = "XtMiniQmt.exe" in result.stdout
            if running:
                logger.info("[QMT Status] XtMiniQmt.exe RUNNING")
            else:
                logger.warning("[QMT Status] XtMiniQmt.exe NOT RUNNING")
                # Throttle Feishu alerts: max 1 per cooldown period
                now = time.time()
                if now - DataScheduler._last_qmt_alert_at > DataScheduler._QMT_ALERT_COOLDOWN:
                    DataScheduler._last_qmt_alert_at = now
                    self._push_feishu(
                        "【系统告警】QMT 客户端未启动\n"
                        "XtMiniQmt.exe 未检测到运行\n"
                        "DataOps 将降级到 JQData\n"
                        "请启动 QMT 客户端以恢复主数据源"
                    )
            return running
        except Exception as e:
            logger.warning("[QMT Status] check failed: {}".format(e))
            return False

    # ── Main execution ──

    def run_all(self):
        """Execute all scheduled tasks in order.

        Skips non-trading days to avoid unnecessary work.
        """
        if not self.is_trading_day(self.date_str):
            logger.info("[DataOps] SKIP — {} is not a trading day".format(self.date_str))
            return

        logger.info("=" * 60)
        logger.info("[DataOps] Starting daily pipeline for {}".format(self.date_str))
        logger.info("=" * 60)

        # Pre-flight: QMT status check (does not block)
        self.check_qmt_status()

        for time_slot, task_name, target_path in self.SCHEDULE:
            logger.info("[{}] Running: {} → {}".format(time_slot, task_name, target_path))
            start = datetime.now()
            try:
                ok = self._execute_task(task_name, target_path)
            except Exception as e:
                ok = False
                logger.error("[{}] {} FAILED: {}".format(time_slot, task_name, e))
                traceback.print_exc()

            elapsed = (datetime.now() - start).total_seconds()
            self.tasks_done[task_name] = ok
            self.task_results.append({
                "task": task_name,
                "time": time_slot,
                "target": target_path,
                "success": ok,
                "elapsed_sec": round(elapsed, 1),
            })

            if not ok:
                logger.warning("[{}] {} retrying...".format(time_slot, task_name))
                try:
                    ok = self._execute_task(task_name, target_path)
                except Exception:
                    ok = False
                self.tasks_done[task_name] = ok
                self.task_results[-1]["retry_success"] = ok

                if not ok:
                    self._alert_critical(task_name, target_path)

        logger.info("[DataOps] Pipeline complete: {}/{} tasks OK".format(
            sum(1 for v in self.tasks_done.values() if v),
            len(self.tasks_done)))

    # ── Task dispatch ──

    def _execute_task(self, task_name, target_path):
        """Dispatch to concrete task implementation."""
        if task_name.startswith("akshare_"):
            return self._run_akshare_collect(task_name, target_path)
        elif task_name.startswith("qmt_"):
            return self._run_qmt_backup(task_name, target_path)
        elif task_name == "data_quality":
            return self._run_quality_check(target_path)
        elif task_name == "auto_backtest":
            return self._run_backtest(target_path)
        elif task_name == "data_ops_report":
            return self._run_report(target_path)
        return False

    # ── D-disk: daily collection (QMT primary → akshare fallback) ──

    def _run_akshare_collect(self, task_name, target_path):
        """Collect data via QMT (primary) or akshare (fallback) → D-disk Parquet."""
        os.makedirs(target_path, exist_ok=True)
        date_str = self.date_str

        # ── Daily snapshot: QMT first, akshare fallback ──
        if task_name == "akshare_daily":
            source = None
            df = None

            # Try QMT first
            try:
                from src.data_layer.qmt_data_collector import QMTDataCollector
                qmt = QMTDataCollector()
                if qmt.is_available():
                    df = qmt.collect_daily(date_str)
                    if df is not None and len(df) > 1000:
                        source = "qmt"
                        logger.info("  [daily] QMT source: {} records".format(len(df)))
            except Exception as e:
                logger.warning("  [daily] QMT failed: {} — falling back to akshare".format(e))

            # Fallback to akshare
            if source is None:
                try:
                    import akshare as ak
                    df = ak.stock_zh_a_spot_em()
                    if df is not None and not df.empty:
                        source = "akshare"
                        logger.info("  [daily] akshare fallback: {} records".format(len(df)))
                except Exception as e2:
                    logger.error("  [daily] akshare also failed: {}".format(e2))

            # Save if we got data
            if df is not None and len(df) > 0:
                path = os.path.join(target_path, "daily_{}.parquet".format(date_str))
                df.to_parquet(path)
                df["_source"] = source  # Track which source was used
                logger.info("  [daily] Saved {} records (source={}) → {}".format(
                    len(df), source, path))
                return True

            # Both failed
            logger.critical("  [daily] QMT + akshare both FAILED — data stale")
            return False

        try:
            import akshare as ak
            if task_name == "akshare_financial":
                # Sample: fetch top 5000 stocks' financial indicators
                count = 0
                records = []
                try:
                    spot = ak.stock_zh_a_spot_em()
                    codes = spot["代码"].tolist()[:5000]
                except Exception:
                    codes = []
                for code in codes:
                    try:
                        ind = ak.stock_financial_analysis_indicator(symbol=code)
                        if ind is not None and not ind.empty:
                            row = ind.iloc[0].to_dict()
                            row["code"] = code
                            records.append(row)
                            count += 1
                    except Exception:
                        pass
                if records:
                    import pandas as pd
                    df = pd.DataFrame(records)
                    path = os.path.join(target_path, "financial_{}.parquet".format(date_str))
                    df.to_parquet(path)
                    logger.info("  [akshare_financial] {} stocks → {}".format(count, path))
                    return True
                return count > 0

            elif task_name == "akshare_sector":
                # Collect sector/industry data
                try:
                    df = ak.stock_board_industry_name_em()
                    if df is not None and not df.empty:
                        path = os.path.join(target_path, "sector_{}.parquet".format(date_str))
                        df.to_parquet(path)
                        logger.info("  [akshare_sector] {} sectors → {}".format(len(df), path))
                        return True
                except Exception:
                    pass
                return False

            elif task_name == "akshare_news":
                # Collect news headlines
                try:
                    news = ak.stock_news_em()
                    if news is not None and not news.empty:
                        path = os.path.join(target_path, "news_{}.parquet".format(date_str))
                        news.to_parquet(path)
                        logger.info("  [akshare_news] {} items → {}".format(len(news), path))
                        return True
                except Exception:
                    pass
                return False

        except ImportError:
            logger.warning("  [akshare] not installed — skipping {}".format(task_name))
            return None  # None = skipped, not failed
        except Exception as e:
            logger.error("  [{}] error: {}".format(task_name, e))
            return False

        return False

    # ── E-disk: QMT backup ──

    def _run_qmt_backup(self, task_name, target_path):
        """QMT data backfill → E-disk CSV."""
        os.makedirs(target_path, exist_ok=True)
        try:
            from src.data_layer.qmt_data_backup import QMTDataBackup
            backup = QMTDataBackup()
            if task_name == "qmt_1m_backup":
                return backup.backup_1m(self.date_str, target_path)
            elif task_name == "qmt_5m_backup":
                return backup.backup_5m(self.date_str, target_path)
            elif task_name == "qmt_financial_snap":
                return backup.backup_financial(self.date_str, target_path)
            elif task_name == "qmt_tick_backup":
                return backup.backup_tick(self.date_str, target_path)
            elif task_name == "qmt_all":
                results = backup.backup_daily(self.date_str)
                ok = sum(1 for v in results.values() if v is True)
                return ok >= 2  # At least 2 of 4 periods succeeded
        except ImportError:
            logger.warning("  [QMT] xtquant not available — skipping {}".format(task_name))
            return None
        except Exception as e:
            logger.error("  [{}] error: {}".format(task_name, e))
            return False
        return False

    # ── Public: unified QMT backup (for force-backup scripts) ──

    def run_qmt_backup_all(self):
        """Unified entry: run all QMT backup periods at once."""
        target = "E:\\quant_data\\qmt_backup"
        os.makedirs(target, exist_ok=True)
        return self._run_qmt_backup("qmt_all", target)

    # ── Public: unified daily collection (QMT → JQData → LocalCache) ──

    def run_daily_collection(self):
        """Run full daily data collection with automatic source fallback.

        Priority: QMT → JQData → LocalCache.
        LocalCache must be enabled in config/data_source.yaml.
        Sends Feishu alerts on degradation and CRITICAL on total failure.

        Returns:
            dict with date, source, record_count keys.
        """
        # Skip non-trading days
        if not self.is_trading_day(self.date_str):
            logger.info("[DataOps] SKIP daily collection — {} is not a trading day".format(self.date_str))
            return {"date": self.date_str, "source": "skip_nontrading", "record_count": 0}

        logger.info("[DataOps] run_daily_collection() — QMT → JQData → LocalCache")
        target = "D:\\stock-monitor\\data\\raw_akshare\\stock_info"
        os.makedirs(target, exist_ok=True)

        result = {
            "date": self.date_str,
            "source": None,
            "record_count": 0,
        }

        # ── Level 1: QMT (primary) ──
        try:
            qmt_running = self.check_qmt_status()
            if qmt_running and QMTDataCollector is not None:
                qmt = QMTDataCollector()
                if qmt.is_available():
                    df = qmt.collect_daily(self.date_str)
                    if df is not None and len(df) > 1000:
                        df = self.auto_align_columns(df)
                        path = os.path.join(target, "stock_info_{}.parquet".format(self.date_str))
                        df.to_parquet(path)
                        result["source"] = "qmt"
                        result["record_count"] = len(df)
                        logger.info("[DataOps] Daily collection: QMT {} records".format(len(df)))
                        return result
                    else:
                        logger.warning("[DataOps] QMT returned insufficient data ({} rows)".format(
                            len(df) if df is not None else 0))
                else:
                    logger.info("[DataOps] QMT not available")
            else:
                logger.info("[DataOps] QMT unavailable — fallback to JQData")
        except Exception as e:
            logger.warning("[DataOps] QMT failed: {} — trying JQData".format(e))

        # ── Level 2: JQData (backup) ──
        try:
            if JQDataCollector is not None:
                jq = JQDataCollector()
                if jq.authed:
                    df = jq.collect_daily(self.date_str)
                    if df is not None and len(df) > 1000:
                        df = self.auto_align_columns(df)
                        path = os.path.join(target, "stock_info_{}.parquet".format(self.date_str))
                        df.to_parquet(path)
                        result["source"] = "jqdata"
                        result["record_count"] = len(df)
                        logger.info("[DataOps] Daily collection: JQData {} records".format(len(df)))
                        self._push_feishu(
                            "【数据降级】QMT 不可用，已切换至 JQData\n"
                            "日期: {}\n"
                            "记录数: {}".format(self.date_str, len(df))
                        )
                        return result
                    else:
                        logger.warning("[DataOps] JQData returned insufficient data ({} rows)".format(
                            len(df) if df is not None else 0))
                else:
                    logger.warning("[DataOps] JQData not authenticated")
            else:
                logger.info("[DataOps] JQData not installed — fallback to LocalCache")
        except Exception as e:
            logger.warning("[DataOps] JQData failed: {} — trying LocalCache".format(e))

        # ── Level 3: LocalCache (fallback, must be enabled) ──
        if self._local_cache_enabled:
            try:
                df = self._load_local_cache()
                if df is not None and len(df) > 1000:
                    path = os.path.join(target, "stock_info_{}.parquet".format(self.date_str))
                    df.to_parquet(path)
                    result["source"] = "local_cache"
                    result["record_count"] = len(df)
                    logger.info("[DataOps] Daily collection: LocalCache {} records".format(len(df)))
                    self._push_feishu(
                        "【数据降级】QMT + JQData 不可用，已切换至本地缓存\n"
                        "日期: {}\n"
                        "缓存记录数: {}".format(self.date_str, len(df))
                    )
                    return result
                else:
                    logger.warning("[DataOps] LocalCache returned insufficient data")
            except Exception as e:
                logger.warning("[DataOps] LocalCache failed: {}".format(e))
        else:
            logger.info("[DataOps] LocalCache disabled — no further fallback")

        # ── CRITICAL: All sources failed ──
        logger.critical("[DataOps] ALL sources failed — data collection CRITICAL")
        self._push_feishu(
            "【CRITICAL】数据全断\n"
            "QMT + JQData + LocalCache 全部不可用\n"
            "日期: {}\n"
            "请立即检查数据源状态".format(self.date_str)
        )
        result["source"] = "none"

        # Still run pipeline with existing/stale data
        self._run_full_pipeline()
        return result

    def _run_full_pipeline(self):
        """Run quality check + backtest + report (called after data collection)."""
        reports_dir = "D:\\stock-monitor\\reports"
        os.makedirs(reports_dir, exist_ok=True)
        try:
            self._run_quality_check(reports_dir)
        except Exception as e:
            logger.warning("[DataOps] Quality check failed: {}".format(e))
        try:
            self._run_backtest(reports_dir)
        except Exception as e:
            logger.warning("[DataOps] Backtest failed: {}".format(e))
        try:
            # Build task results from what we know
            self.task_results.append({
                "task": "run_daily_collection", "success": True,
                "target": reports_dir, "elapsed_sec": 0,
            })
            self._run_report(reports_dir, include_health=True)
        except Exception as e:
            logger.warning("[DataOps] Report failed: {}".format(e))

    # ── Public: akshare collection (for force-backup scripts) ──

    def run_akshare_collection(self):
        """Run all akshare collection tasks."""
        results = {}
        for task_name in ["akshare_daily", "akshare_financial", "akshare_sector", "akshare_news"]:
            target_map = {
                "akshare_daily": "D:\\stock-monitor\\data\\raw_akshare\\stock_info",
                "akshare_financial": "D:\\stock-monitor\\data\\raw_akshare\\financial",
                "akshare_sector": "D:\\stock-monitor\\data\\raw_akshare\\sector",
                "akshare_news": "D:\\stock-monitor\\data\\raw_akshare\\news",
            }
            target = target_map.get(task_name, "D:\\stock-monitor\\data\\raw_akshare")
            results[task_name] = self._run_akshare_collect(task_name, target)
        return results

    # ── Quality check ──

    def _run_quality_check(self, target_path):
        try:
            from src.data_ops.data_quality_engine import DataQualityEngine
            engine = DataQualityEngine()
            result = engine.run_checks(self.date_str)
            path = os.path.join(target_path, "data_quality_{}.json".format(self.date_str))
            with open(path, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
            logger.info("  [data_quality] status={} → {}".format(
                result.get("status", "?"), path))
            return result.get("status") != "CRITICAL"
        except Exception as e:
            logger.error("  [data_quality] error: {}".format(e))
            return False

    # ── Auto backtest ──

    def _run_backtest(self, target_path):
        try:
            import time
            from src.data_ops.auto_backtest_engine import AutoBacktestEngine
            engine = AutoBacktestEngine()
            t0 = time.perf_counter()
            result = engine.run(self.date_str)
            t1 = time.perf_counter()

            # Performance metrics
            result["_perf"] = {
                "backtest_time_ms": round((t1 - t0) * 1000, 1),
                "parquet_reads": engine._io_counter,
                "cache_enabled": engine._cache_enabled,
            }

            path = os.path.join(target_path, "auto_backtest_{}.json".format(self.date_str))
            with open(path, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
            logger.info("  [auto_backtest] ok ({}ms, {} reads, cache={}) → {}".format(
                result["_perf"]["backtest_time_ms"],
                result["_perf"]["parquet_reads"],
                "ON" if result["_perf"]["cache_enabled"] else "OFF",
                path))
            return True
        except Exception as e:
            logger.error("  [auto_backtest] error: {}".format(e))
            return False

    # ── Report ──

    def _run_report(self, target_path, include_health=False):
        try:
            from src.data_ops.data_ops_report import DataOpsReport
            reporter = DataOpsReport()
            health = self.probe_source_health() if include_health else None
            report = reporter.generate(self.date_str, self.task_results,
                                       source_health=health)
            path = os.path.join(target_path, "data_ops_{}.json".format(self.date_str))
            with open(path, "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=2)
            reporter.push_feishu(report)
            logger.info("  [data_ops_report] → {}".format(path))
            return True
        except Exception as e:
            logger.error("  [data_ops_report] error: {}".format(e))
            return False

    # ── Alerting ──

    def _alert_critical(self, task_name, target_path):
        msg = "[DataOps CRITICAL] {} FAILED after retry\nTarget: {}\nDate: {}".format(
            task_name, target_path, self.date_str)
        logger.critical(msg)
        self._push_feishu(msg)

    def _push_feishu(self, msg):
        try:
            from urllib.request import Request, urlopen
            webhook = os.environ.get(
                "FEISHU_WEBHOOK",
                "https://open.feishu.cn/open-apis/bot/v2/hook/a1a0f54b-e873-40f6-9dcd-1ab915912096")
            data = json.dumps({"msg_type": "text", "content": {"text": msg}},
                              ensure_ascii=False).encode("utf-8")
            req = Request(webhook, data=data,
                          headers={"Content-Type": "application/json"})
            urlopen(req, timeout=5)
        except Exception as e:
            logger.warning("Feishu push failed: {}".format(e))


# ── Standalone entry ──

if __name__ == "__main__":
    scheduler = DataScheduler()
    scheduler.run_daily_collection()
