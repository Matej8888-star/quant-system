# -*- coding: utf-8 -*-
"""QMT Data Backup — post-market data collection from QMT xtdata.

Saves to E:/quant_data/qmt_backup/.
Runs independently; skips gracefully if QMT not logged in.
"""

import os
import json
import logging
from datetime import datetime
from typing import List, Optional

logger = logging.getLogger("data_ops.qmt_backup")


class QMTDataBackup:
    """Post-market QMT data backfill agent.

    Periods: 1m, 5m, tick (L2), financial snapshot.
    Data saved to E:/quant_data/qmt_backup/{period}/{code}_{date}.csv
    """

    def __init__(self):
        self._xtdata = None
        self._codes = None

    # ── Lazy QMT init ──

    @property
    def xtdata(self):
        if self._xtdata is None:
            try:
                from xtquant import xtdata
                self._xtdata = xtdata
            except ImportError:
                logger.warning("[QMTBackup] xtquant.xtdata not available")
                raise
        return self._xtdata

    def _get_codes(self):
        """Fetch all A-share codes from QMT."""
        if self._codes is None:
            try:
                raw = self.xtdata.get_stock_list_in_sector("沪深A股")
                self._codes = [
                    c.split(".")[0] for c in raw
                    if not c.split(".")[0].startswith(("688", "8", "4"))
                ]
                logger.info("[QMTBackup] Loaded {} A-share codes".format(len(self._codes)))
            except Exception:
                logger.warning("[QMTBackup] Cannot get stock list — using fallback")
                self._codes = []
        return self._codes

    # ── 1-minute backup ──

    def backup_1m(self, date_str: str, target_dir: str) -> bool:
        """Download and save 1-minute klines for all A-share stocks."""
        return self._backup_period("1m", date_str, target_dir)

    # ── 5-minute backup ──

    def backup_5m(self, date_str: str, target_dir: str) -> bool:
        """Download and save 5-minute klines for all A-share stocks."""
        return self._backup_period("5m", date_str, target_dir)

    # ── Tick backup (L2) ──

    def backup_tick(self, date_str: str, target_dir: str) -> bool:
        """Download tick data. Skips if L2 not available."""
        logger.info("[QMTBackup] L2 tick backup — checking availability...")
        try:
            # Try downloading tick for one stock to test
            self.xtdata.download_history_data("000001.SZ", "tick", date_str, date_str)
            return self._backup_period("tick", date_str, target_dir)
        except Exception as e:
            logger.warning("[QMTBackup] L2 tick not available: {} — skipped".format(e))
            return None  # None = skipped (not an error)

    # ── Unified daily backup ──

    def backup_daily(self, trade_date: str) -> dict:
        """Unified entry: backup all periods for a given trading day.

        Args:
            trade_date: YYYYMMDD format.

        Returns:
            {'1m': bool/None, '5m': bool/None, 'tick': bool/None, 'financial': bool/None}
        """
        base = "E:\\quant_data\\qmt_backup"
        results = {
            '1m': self.backup_1m(trade_date, os.path.join(base, "1m")),
            '5m': self.backup_5m(trade_date, os.path.join(base, "5m")),
            'tick': self.backup_tick(trade_date, os.path.join(base, "tick")),
            'financial': self.backup_financial(trade_date, os.path.join(base, "financial")),
        }
        ok = sum(1 for v in results.values() if v is True)
        skipped = sum(1 for v in results.values() if v is None)
        fail = sum(1 for v in results.values() if v is False)
        logger.info("[QMTBackup] backup_daily({}): {} ok, {} skipped, {} failed".format(
            trade_date, ok, skipped, fail))
        return results

    # ── Financial snapshot ──

    def backup_financial(self, date_str: str, target_dir: str) -> bool:
        """Snapshot financial indicators for all A-share stocks."""
        os.makedirs(target_dir, exist_ok=True)
        codes = self._get_codes()
        if not codes:
            return False

        records = []
        count = 0
        for code in codes:
            try:
                fin = self._fetch_finance_one(code)
                if fin:
                    records.append(fin)
                    count += 1
            except Exception:
                pass

        path = os.path.join(
            target_dir, "financial_snapshot_{}.json".format(date_str))
        with open(path, "w", encoding="utf-8") as f:
            json.dump(records, f, ensure_ascii=False, indent=2)

        logger.info("[QMTBackup] Financial snapshot: {} stocks → {}".format(count, path))
        return count > 0

    def _fetch_finance_one(self, code: str) -> Optional[dict]:
        """Fetch financial indicators for one stock via QMT FINANCE()."""
        try:
            qc = code + (".SH" if code.startswith(("6", "5", "9")) else ".SZ")
            # QMT FINANCE() indices:
            # 30: net_profit, 19: total_shares, 34: equity_per_share
            # 4: sales_gross_profit, 10: inc_revenue_rate, 11: equity_roe
            bps = self.xtdata.get_financial_data(["FINANCE(34)"], [qc])
            eps_data = self.xtdata.get_financial_data(["FINANCE(30)", "FINANCE(19)"], [qc])
            roe = self.xtdata.get_financial_data(["FINANCE(11)"], [qc])
            gm = self.xtdata.get_financial_data(["FINANCE(4)"], [qc])
            rg = self.xtdata.get_financial_data(["FINANCE(10)"], [qc])

            return {
                "code": code,
                "bps": self._safe_float(bps, qc),
                "eps": self._safe_float(eps_data, qc),
                "roe": self._safe_float(roe, qc),
                "gross_margin": self._safe_float(gm, qc),
                "revenue_growth": self._safe_float(rg, qc),
                "date": datetime.now().strftime("%Y%m%d"),
            }
        except Exception:
            return None

    # ── Internal helpers ──

    def _backup_period(self, period: str, date_str: str, target_dir: str) -> bool:
        """Generic kline backup for a given period."""
        os.makedirs(target_dir, exist_ok=True)
        codes = self._get_codes()
        if not codes:
            return False

        success = 0
        fail = 0
        for code in codes:
            try:
                qc = code + (".SH" if code.startswith(("6", "5", "9")) else ".SZ")
                self.xtdata.download_history_data(qc, period, date_str, date_str)
                data = self.xtdata.get_market_data(
                    stock_list=[qc], period=period,
                    start_time=date_str, end_time=date_str)
                if data and qc in data:
                    fname = "{}_{}.csv".format(code, date_str)
                    path = os.path.join(target_dir, fname)
                    df = data[qc]
                    df.to_csv(path, encoding="utf-8")
                    success += 1
            except Exception:
                fail += 1

        logger.info("[QMTBackup] {} {}: {}/{} OK, {} failed".format(
            period, date_str, success, len(codes), fail))
        return success > len(codes) * 0.5  # 50%+ success = pass

    def _safe_float(self, data, qc):
        """Extract float from QMT financial data structure."""
        try:
            if isinstance(data, dict):
                val = data.get(qc, 0)
                if isinstance(val, (list, tuple)) and len(val) > 0:
                    return float(val[-1] or 0)
                return float(val or 0)
            return 0.0
        except Exception:
            return 0.0


# ── Archive helper ──

def archive_daily(date_str: str):
    """Archive today's QMT backup data to E:/quant_data/archive/YYYY/MM/DD/."""
    import shutil
    dt = datetime.strptime(date_str, "%Y%m%d")
    archive_root = "E:\\quant_data\\archive"
    target = os.path.join(archive_root, dt.strftime("%Y"), dt.strftime("%m"), dt.strftime("%d"))
    os.makedirs(target, exist_ok=True)

    src = "E:\\quant_data\\qmt_backup"
    if os.path.exists(src):
        for period in ["1m", "5m", "tick", "financial"]:
            period_src = os.path.join(src, period)
            period_dst = os.path.join(target, period)
            if os.path.exists(period_src):
                if not os.path.exists(period_dst):
                    shutil.copytree(period_src, period_dst)
                logger.info("[Archive] {} → {}".format(period_src, period_dst))
    return True
