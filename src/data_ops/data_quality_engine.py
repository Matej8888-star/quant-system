# -*- coding: utf-8 -*-
"""Data Quality Engine — completeness, freshness, alignment checks.

Runs after data collection. Generates data_quality_{date}.json.
Degradation: CRITICAL → strategy thresholds relaxed; WARNING → skip missing stocks.
"""

import os
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("data_ops.quality")


class DataQualityEngine:
    """Validates collected data against quality thresholds.

    Checks:
      1. Completeness: record counts >= minimum thresholds
      2. Freshness: latest date matches current trading day
      3. Alignment: spot-check code consistency across data sources
      4. Financial staleness: lag ratio < 30%
    """

    THRESHOLDS = {
        "daily_min_stocks": 5000,
        "minute_min_stocks": 5000,
        "financial_min_stocks": 4500,
        "news_min_items": 50,
        "max_financial_lag_days": 5,
        "alignment_sample_size": 100,
        "alignment_max_missing_pct": 0.10,
        "stale_financial_max_pct": 0.30,
    }

    def __init__(self):
        self.root = Path(__file__).resolve().parent.parent.parent

    # ── Main entry ──

    def run_checks(self, date_str: str) -> Dict[str, Any]:
        """Run all quality checks and return status dict.

        Returns:
            {"status": "PASS"|"WARNING"|"CRITICAL", "checks": [...], "summary": str}
        """
        checks = []
        checks.append(self._check_completeness(date_str))
        checks.append(self._check_freshness(date_str))
        checks.append(self._check_alignment(date_str))
        checks.append(self._check_financial_staleness(date_str))

        criticals = [c for c in checks if c.get("level") == "CRITICAL"]
        warnings = [c for c in checks if c.get("level") == "WARNING"]

        if criticals:
            status = "CRITICAL"
        elif warnings:
            status = "WARNING"
        else:
            status = "PASS"

        return {
            "status": status,
            "date": date_str,
            "checks": checks,
            "critical_count": len(criticals),
            "warning_count": len(warnings),
            "summary": self._summarize(status, criticals, warnings),
        }

    def _summarize(self, status, criticals, warnings):
        if status == "PASS":
            return "All quality checks passed"
        parts = []
        for c in criticals:
            parts.append("[CRITICAL] {}".format(c.get("name", "?")))
        for w in warnings:
            parts.append("[WARNING] {}".format(w.get("name", "?")))
        return "; ".join(parts)

    # ── Check 1: Completeness ──

    def _check_completeness(self, date_str):
        """Verify record counts meet minimum thresholds."""
        issues = []
        result = {"name": "completeness", "level": "PASS", "details": {}}

        # D-disk daily data
        daily_dir = self.root / "data" / "raw_akshare" / "stock_info"
        daily_count = self._count_parquet_records(daily_dir, "daily_{}".format(date_str))
        result["details"]["daily_stocks"] = daily_count
        if daily_count < self.THRESHOLDS["daily_min_stocks"]:
            issues.append("Daily stocks: {} < {}".format(
                daily_count, self.THRESHOLDS["daily_min_stocks"]))

        # D-disk financial data
        fin_dir = self.root / "data" / "raw_akshare" / "financial"
        fin_count = self._count_parquet_records(fin_dir, "financial_{}".format(date_str))
        result["details"]["financial_stocks"] = fin_count
        if fin_count < self.THRESHOLDS["financial_min_stocks"]:
            issues.append("Financial stocks: {} < {}".format(
                fin_count, self.THRESHOLDS["financial_min_stocks"]))

        # D-disk news data
        news_dir = self.root / "data" / "raw_akshare" / "news"
        news_count = self._count_parquet_records(news_dir, "news_{}".format(date_str))
        result["details"]["news_items"] = news_count
        if news_count < self.THRESHOLDS["news_min_items"]:
            issues.append("News items: {} < {}".format(
                news_count, self.THRESHOLDS["news_min_items"]))

        # E-disk minute data
        e_minute_dir = Path("E:/quant_data/raw/1m")
        minute_count = self._count_csv_files(e_minute_dir)
        result["details"]["minute_stocks"] = minute_count
        if minute_count < self.THRESHOLDS["minute_min_stocks"]:
            issues.append("Minute stocks: {} < {}".format(
                minute_count, self.THRESHOLDS["minute_min_stocks"]))

        if issues:
            result["level"] = "CRITICAL"
            result["issues"] = issues

        return result

    # ── Check 2: Freshness ──

    def _check_freshness(self, date_str):
        """Check that data timestamps match current trading day."""
        result = {"name": "freshness", "level": "PASS", "details": {}}
        issues = []

        target_date = datetime.strptime(date_str, "%Y%m%d")

        # Check D-disk daily data
        daily_dir = self.root / "data" / "raw_akshare" / "stock_info"
        daily_date = self._get_latest_file_date(daily_dir)
        result["details"]["daily_latest_date"] = daily_date
        if daily_date and abs((target_date - daily_date).days) > 1:
            issues.append("Daily data date mismatch: {}".format(daily_date))

        # Check E-disk minute data freshness
        e_minute_dir = Path("E:/quant_data/raw/1m")
        minute_date = self._get_dir_mtime(e_minute_dir)
        result["details"]["minute_mtime"] = str(minute_date)
        if minute_date and abs((target_date - minute_date).days) > 1:
            issues.append("Minute data stale: {}".format(minute_date))

        if issues:
            result["level"] = "CRITICAL"
            result["issues"] = issues

        return result

    # ── Check 3: Alignment ──

    def _check_alignment(self, date_str):
        """Spot-check code consistency across data sources."""
        result = {"name": "alignment", "level": "PASS", "details": {}}

        sample_size = self.THRESHOLDS["alignment_sample_size"]
        max_missing = self.THRESHOLDS["alignment_max_missing_pct"]

        daily_codes = self._sample_codes(
            self.root / "data" / "raw_akshare" / "stock_info", sample_size)
        fin_codes = self._sample_codes(
            self.root / "data" / "raw_akshare" / "financial", sample_size)

        daily_in_fin = len(daily_codes & fin_codes) / max(len(daily_codes), 1)
        result["details"]["daily_in_financial"] = round(daily_in_fin, 3)
        result["details"]["sample_size"] = sample_size

        missing_pct = 1.0 - daily_in_fin
        if missing_pct > max_missing:
            result["level"] = "WARNING"
            result["details"]["missing_pct"] = round(missing_pct, 3)

        return result

    # ── Check 4: Financial staleness ──

    def _check_financial_staleness(self, date_str):
        """Check proportion of stale financial report data."""
        result = {"name": "financial_staleness", "level": "PASS", "details": {}}

        fin_dir = self.root / "data" / "raw_akshare" / "financial"
        stale_count = 0
        total = 0

        try:
            import pandas as pd
            files = sorted(fin_dir.glob("financial_*.parquet"))
            if files:
                df = pd.read_parquet(files[-1])
                total = len(df)
                if "report_date" in df.columns:
                    target_date = datetime.strptime(date_str, "%Y%m%d")
                    for rd in df["report_date"]:
                        try:
                            rd_date = pd.Timestamp(rd).to_pydatetime()
                            if (target_date - rd_date).days > self.THRESHOLDS["max_financial_lag_days"]:
                                stale_count += 1
                        except Exception:
                            pass
        except Exception:
            pass

        result["details"]["total"] = total
        result["details"]["stale_count"] = stale_count
        stale_pct = stale_count / max(total, 1)
        result["details"]["stale_pct"] = round(stale_pct, 3)

        if stale_pct > self.THRESHOLDS["stale_financial_max_pct"]:
            result["level"] = "WARNING"

        return result

    # ── Helpers ──

    def _count_parquet_records(self, directory, pattern_part):
        try:
            import pandas as pd
            # Exact prefix match to avoid false positives (e.g. 'daily' vs 'daily_sector')
            for f in directory.glob("{}.parquet".format(pattern_part)):
                df = pd.read_parquet(f)
                return len(df)
            # Fallback: count any parquet in dir
            files = list(directory.glob("*.parquet"))
            if files:
                df = pd.read_parquet(files[-1])
                return len(df)
        except Exception:
            pass
        return 0

    def _count_csv_files(self, directory):
        try:
            if directory.exists():
                return len(list(directory.glob("*.csv"))) + len(list(directory.glob("*.parquet")))
        except Exception:
            pass
        return 0

    def _get_latest_file_date(self, directory):
        try:
            files = list(directory.glob("*.*"))
            if files:
                latest = max(files, key=lambda f: f.stat().st_mtime)
                return datetime.fromtimestamp(latest.stat().st_mtime)
        except Exception:
            pass
        return None

    def _get_dir_mtime(self, directory):
        try:
            if directory.exists():
                return datetime.fromtimestamp(directory.stat().st_mtime)
        except Exception:
            pass
        return None

    def _sample_codes(self, directory, n):
        codes = set()
        try:
            import pandas as pd
            for f in directory.glob("*.parquet"):
                df = pd.read_parquet(f)
                if "code" in df.columns:
                    codes.update(df["code"].dropna().astype(str).str.zfill(6).head(n).tolist())
                if len(codes) >= n:
                    break
        except Exception:
            pass
        return codes
