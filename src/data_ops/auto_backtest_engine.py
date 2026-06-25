# -*- coding: utf-8 -*-
"""Auto Backtest Engine — daily post-market virtual P&L tracking.

No dependency on main backtest engine. Lightweight virtual trade simulation.
Tracks rolling windows (20/60/120 day) for early warning signals.
"""

import os
import sys
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

logger = logging.getLogger("data_ops.backtest")

# ── Early-warning thresholds ──
WIN_RATE_MIN = 0.40
SHARPE_MIN = 0.30
SHARPE_BLOCK = 0.0
CONSECUTIVE_LOSS_DAYS = 5
CONSECUTIVE_BLOCK_DAYS = 10


class AutoBacktestEngine:
    """Lightweight virtual P&L tracker for daily strategy validation.

    Simulates buy-at-open-next-day and sell-after-5-days-or-stop.
    Computes rolling Sharpe, win rate, profit factor, max drawdown.
    """

    HOLD_DAYS = 5
    STOP_LOSS = -0.05
    WINDOWS = [20, 60, 120]

    def __init__(self):
        self.signals_dir = ROOT / "reports"
        self.data_dir = ROOT / "data" / "raw_akshare" / "stock_info"

        # Date-level price cache (P1 optimization, disabled by default)
        self._price_cache = None   # {date_str: DataFrame}
        self._cache_enabled = False
        self._io_counter = 0       # parquet read counter for monitoring
        self._load_cache_config()

    # ── Main entry ──

    def run(self, date_str: str) -> Dict[str, Any]:
        """Run auto backtest for given date.

        Returns dict with rolling stats, strategy performance, warnings.
        """
        signals = self._load_latest_signals(date_str)
        if not signals:
            return {"date": date_str, "status": "no_signals", "strategies": {}}

        trades = self._simulate_trades(signals, date_str)
        per_strategy = self._aggregate_by_strategy(trades)
        rolling = self._rolling_stats(date_str, per_strategy)
        warnings = self._check_early_warnings(per_strategy, rolling)

        return {
            "date": date_str,
            "status": "ok",
            "signal_count": len(signals),
            "trade_count": len(trades),
            "strategies": per_strategy,
            "rolling": rolling,
            "warnings": warnings,
        }

    # ── Signal loading ──

    def _load_latest_signals(self, date_str: str) -> List[Dict]:
        """Load signals from today's shadow/strategy reports."""
        signals = []

        # Try auction shadow report
        shadow_path = self.signals_dir / "auction_shadow_{}.json".format(date_str)
        if shadow_path.exists():
            try:
                with open(shadow_path, "r", encoding="utf-8") as f:
                    report = json.load(f)
                    for s in report.get("signals", []):
                        s["source"] = "auction_shadow"
                        signals.append(s)
            except Exception:
                pass

        # Try DataAPI signals from logs
        log_dir = ROOT / "logs"
        signal_log = log_dir / "simulation" / "signals_{}.json".format(date_str)
        if signal_log.exists():
            try:
                with open(signal_log, "r", encoding="utf-8") as f:
                    extra = json.load(f)
                    if isinstance(extra, list):
                        for s in extra:
                            s["source"] = "simulation"
                            signals.append(s)
            except Exception:
                pass

        return signals

    # ── Trade simulation ──

    def _simulate_trades(self, signals: List[Dict], date_str: str) -> List[Dict]:
        """Simulate simple buy-hold-stop trades."""
        trades = []
        next_day = self._next_trading_day(date_str)

        # Pre-load date-level cache (P1: O(N×M×4) → O(M) I/O)
        if self._cache_enabled and self._price_cache is None:
            self._load_date_index()

        for sig in signals:
            code = str(sig.get("code", ""))
            strategy = str(sig.get("strategy", sig.get("source", "unknown")))
            entry = self._get_open_price(code, next_day)
            if entry <= 0:
                continue

            # Find exit: 5 days later or stop-loss
            exit_day = self._nth_trading_day(next_day, self.HOLD_DAYS)
            exit_px = self._get_close_price(code, exit_day)
            low_px = self._get_low_between(code, next_day, exit_day)

            # Check if stop-loss was triggered intraday
            stop_price = entry * (1 + self.STOP_LOSS)
            if low_px > 0 and low_px <= stop_price:
                pnl = self.STOP_LOSS
                exit_price = stop_price
                exit_type = "stop_loss"
            elif exit_px > 0:
                pnl = (exit_px - entry) / entry
                exit_price = exit_px
                exit_type = "close"
            else:
                continue

            trades.append({
                "code": code,
                "strategy": strategy,
                "entry_date": next_day,
                "exit_date": exit_day,
                "entry_price": entry,
                "exit_price": exit_price,
                "pnl_pct": round(pnl, 4),
                "exit_type": exit_type,
                "score": sig.get("score", sig.get("auction_score", 0)),
            })

        return trades

    # ── Strategy aggregation ──

    def _aggregate_by_strategy(self, trades: List[Dict]) -> Dict[str, Any]:
        """Compute per-strategy metrics."""
        result = {}
        groups = {}
        for t in trades:
            s = t["strategy"]
            if s not in groups:
                groups[s] = []
            groups[s].append(t)

        for strategy, tlist in groups.items():
            pnls = [t["pnl_pct"] for t in tlist]
            wins = [p for p in pnls if p > 0]
            n = len(pnls)
            win_rate = len(wins) / max(n, 1)
            avg_pnl = sum(pnls) / max(n, 1)
            avg_win = sum(wins) / max(len(wins), 1) if wins else 0
            avg_loss = sum(p for p in pnls if p <= 0) / max(n - len(wins), 1)

            # Sharpe (simplified: mean/std of P&L series)
            std_pnl = (sum((p - avg_pnl) ** 2 for p in pnls) / max(n, 1)) ** 0.5
            sharpe = avg_pnl / max(std_pnl, 0.001) * (252 ** 0.5)

            # Max drawdown
            cum = 1.0
            peak = 1.0
            mdd = 0.0
            for p in pnls:
                cum *= (1 + p)
                peak = max(peak, cum)
                mdd = max(mdd, (peak - cum) / peak)

            result[strategy] = {
                "trades": n,
                "win_rate": round(win_rate, 3),
                "avg_pnl": round(avg_pnl, 4),
                "avg_win": round(avg_win, 4),
                "avg_loss": round(avg_loss, 4),
                "sharpe": round(sharpe, 2),
                "max_drawdown": round(mdd, 3),
                "total_return": round(cum - 1.0, 4),
            }

        return result

    # ── Rolling stats ──

    def _rolling_stats(self, date_str: str,
                       per_strategy: Dict[str, Any]) -> Dict[str, Any]:
        """Build rolling window aggregates from historical reports."""
        rolling = {}
        for window in self.WINDOWS:
            hist = self._load_history(date_str, window)
            if not hist:
                rolling["{}d".format(window)] = None
                continue

            all_pnls = []
            for day_report in hist:
                for sname, sdata in day_report.get("strategies", {}).items():
                    # Extract daily P&L — simplified
                    all_pnls.append(sdata.get("total_return", 0))

            if all_pnls:
                avg = sum(all_pnls) / len(all_pnls)
                std = (sum((p - avg) ** 2 for p in all_pnls) / len(all_pnls)) ** 0.5
                wins = [p for p in all_pnls if p > 0]
                rolling["{}d".format(window)] = {
                    "days": len(all_pnls),
                    "avg_daily_pnl": round(avg, 4),
                    "sharpe": round(avg / max(std, 0.001) * (252 ** 0.5), 2),
                    "win_rate": round(len(wins) / len(all_pnls), 3),
                }
            else:
                rolling["{}d".format(window)] = None

        return rolling

    def _load_history(self, date_str, days):
        """Load past N days of backtest reports."""
        history = []
        dt = datetime.strptime(date_str, "%Y%m%d")
        for i in range(1, days + 1):
            past = (dt - timedelta(days=i)).strftime("%Y%m%d")
            path = self.signals_dir / "auto_backtest_{}.json".format(past)
            if path.exists():
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        history.append(json.load(f))
                except Exception:
                    pass
        return history

    # ── Early warnings ──

    def _check_early_warnings(self, per_strategy, rolling) -> List[Dict]:
        """Check strategy decay thresholds and generate alerts."""
        warnings = []

        for sname, sdata in per_strategy.items():
            wr = sdata.get("win_rate", 0)
            sh = sdata.get("sharpe", 0)

            if wr < WIN_RATE_MIN:
                level = "BLOCKING" if wr < WIN_RATE_MIN * 0.7 else "ADVISORY"
                warnings.append({
                    "strategy": sname,
                    "level": level,
                    "metric": "win_rate",
                    "value": wr,
                    "threshold": WIN_RATE_MIN,
                    "msg": "{} win_rate {:.1%} < {:.0%} threshold".format(
                        sname, wr, WIN_RATE_MIN),
                })

            if sh < SHARPE_BLOCK:
                warnings.append({
                    "strategy": sname,
                    "level": "BLOCKING",
                    "metric": "sharpe",
                    "value": sh,
                    "threshold": SHARPE_BLOCK,
                    "msg": "{} sharpe {:.2f} < 0 — blocking".format(sname, sh),
                })
            elif sh < SHARPE_MIN:
                warnings.append({
                    "strategy": sname,
                    "level": "ADVISORY",
                    "metric": "sharpe",
                    "value": sh,
                    "threshold": SHARPE_MIN,
                    "msg": "{} sharpe {:.2f} < {:.2f} advisory".format(sname, sh, SHARPE_MIN),
                })

        # Check rolling 20d win rate
        r20 = rolling.get("20d") or {}
        r20_wr = r20.get("win_rate", 1.0)
        if r20_wr < WIN_RATE_MIN:
            warnings.append({
                "strategy": "ALL",
                "level": "ADVISORY",
                "metric": "rolling_20d_win_rate",
                "value": r20_wr,
                "threshold": WIN_RATE_MIN,
                "msg": "Rolling 20d win_rate {:.1%} < {:.0%}".format(r20_wr, WIN_RATE_MIN),
            })

        return warnings

    # ── Price cache (P1: date-level indexing) ──

    def _load_cache_config(self):
        """Read price_cache.enabled from config/backtest.yaml."""
        try:
            import yaml
            cfg_path = ROOT / "config" / "backtest.yaml"
            if cfg_path.exists():
                with open(cfg_path, "r", encoding="utf-8") as f:
                    cfg = yaml.safe_load(f)
                self._cache_enabled = cfg.get("price_cache", {}).get("enabled", False)
        except Exception:
            self._cache_enabled = False

    def _load_date_index(self):
        """Build date-level cache: {date_str: DataFrame} from all stock_info_*.parquet files.

        Reduces I/O from O(N×M×4) to O(M): 200 reads → 5 reads for 10 signals × 5 days.
        Called once before _simulate_trades when cache is enabled.

        Per-file exception handling: corrupt files are skipped, valid files load.
        """
        self._price_cache = {}
        for f in self.data_dir.glob("stock_info_*.parquet"):
            try:
                df = pd.read_parquet(f)
                self._io_counter += 1
                if "date" in df.columns:
                    df["date"] = df["date"].astype(str)
                if "code" in df.columns:
                    df["code"] = df["code"].astype(str).str.zfill(6)
                # Extract date from filename: stock_info_20260616.parquet
                date_key = f.stem.replace("stock_info_", "")
                self._price_cache[date_key] = df
            except Exception as e:
                logger.warning("[Backtest] Skipping corrupt file {}: {}".format(f.name, e))

    # ── Price helpers (cache-first, original logic as fallback) ──

    def _get_open_price(self, code, date_str):
        """Get open price — cache-first with original glob fallback."""
        code = str(code).zfill(6)
        date_str = str(date_str)

        # Cache path
        if self._cache_enabled and self._price_cache is not None:
            df = self._price_cache.get(date_str)
            if df is not None:
                row = df[df["code"] == code]
                if not row.empty:
                    val = row.iloc[0].get("open_price", row.iloc[0].get("open", 0))
                    return float(val or 0)

        # Original path (fallback)
        try:
            for f in self.data_dir.glob("*.parquet"):
                df = pd.read_parquet(f)
                self._io_counter += 1
                if "code" not in df.columns:
                    continue
                if "date" not in df.columns:
                    continue
                df["code"] = df["code"].astype(str).str.zfill(6)
                df["date"] = df["date"].astype(str)
                row = df[(df["code"] == code) & (df["date"] == date_str)]
                if not row.empty:
                    return float(row.iloc[0].get("open_price",
                               row.iloc[0].get("open", 0)))
        except Exception:
            pass
        return 0.0

    def _get_close_price(self, code, date_str):
        """Get close price — cache-first with original glob fallback."""
        code = str(code).zfill(6)
        date_str = str(date_str)

        # Cache path
        if self._cache_enabled and self._price_cache is not None:
            df = self._price_cache.get(date_str)
            if df is not None:
                row = df[df["code"] == code]
                if not row.empty:
                    val = row.iloc[0].get("close_price", row.iloc[0].get("close", 0))
                    return float(val or 0)

        # Original path (fallback)
        try:
            for f in self.data_dir.glob("*.parquet"):
                df = pd.read_parquet(f)
                self._io_counter += 1
                if "code" not in df.columns or "date" not in df.columns:
                    continue
                df["code"] = df["code"].astype(str).str.zfill(6)
                df["date"] = df["date"].astype(str)
                row = df[(df["code"] == code) & (df["date"] == date_str)]
                if not row.empty:
                    return float(row.iloc[0].get("close_price",
                               row.iloc[0].get("close", 0)))
        except Exception:
            pass
        return 0.0

    def _get_high_between(self, code, start, end):
        """Get highest price in range — cache-first with original glob fallback."""
        code = str(code).zfill(6)

        # Cache path
        if self._cache_enabled and self._price_cache is not None:
            best = 0.0
            for date_key, df in self._price_cache.items():
                if start <= date_key <= end:
                    row = df[df["code"] == code]
                    if not row.empty:
                        val = float(row.iloc[0].get("high_price",
                                   row.iloc[0].get("high", 0)) or 0)
                        best = max(best, val)
            if best > 0:
                return best

        # Original path (fallback)
        try:
            best = 0.0
            for f in self.data_dir.glob("*.parquet"):
                df = pd.read_parquet(f)
                self._io_counter += 1
                if "code" not in df.columns or "date" not in df.columns:
                    continue
                df["code"] = df["code"].astype(str).str.zfill(6)
                df["date"] = df["date"].astype(str)
                mask = (df["code"] == code) & (df["date"] >= start) & (df["date"] <= end)
                subset = df[mask]
                if not subset.empty:
                    high = float(subset.get("high_price", subset.get("high", pd.Series([0]))).max())
                    best = max(best, high)
            return best
        except Exception:
            pass
        return 0.0

    def _get_low_between(self, code, start, end):
        """Get lowest price in range — cache-first with original glob fallback."""
        code = str(code).zfill(6)

        # Cache path
        if self._cache_enabled and self._price_cache is not None:
            best = float("inf")
            for date_key, df in self._price_cache.items():
                if start <= date_key <= end:
                    row = df[df["code"] == code]
                    if not row.empty:
                        val = float(row.iloc[0].get("low_price",
                                   row.iloc[0].get("low", 9999)) or 9999)
                        best = min(best, val)
            if best < float("inf"):
                return best

        # Original path (fallback)
        try:
            best = float("inf")
            for f in self.data_dir.glob("*.parquet"):
                df = pd.read_parquet(f)
                self._io_counter += 1
                if "code" not in df.columns or "date" not in df.columns:
                    continue
                df["code"] = df["code"].astype(str).str.zfill(6)
                df["date"] = df["date"].astype(str)
                mask = (df["code"] == code) & (df["date"] >= start) & (df["date"] <= end)
                subset = df[mask]
                if not subset.empty:
                    low = float(subset.get("low_price", subset.get("low", pd.Series([9999]))).min())
                    best = min(best, low)
            return best if best < float("inf") else 0.0
        except Exception:
            pass
        return 0.0

    def _has_stop_triggered(self, code, entry, stop, start, end):
        """Check stop-loss — cache-first with original glob fallback."""
        code = str(code).zfill(6)

        # Cache path
        if self._cache_enabled and self._price_cache is not None:
            for date_key, df in self._price_cache.items():
                if start <= date_key <= end:
                    row = df[df["code"] == code]
                    if not row.empty:
                        low = float(row.iloc[0].get("low_price",
                                   row.iloc[0].get("low", 9999)) or 9999)
                        if low <= stop:
                            return True
            return False

        # Original path (fallback)
        try:
            for f in self.data_dir.glob("*.parquet"):
                df = pd.read_parquet(f)
                self._io_counter += 1
                if "code" not in df.columns or "date" not in df.columns:
                    continue
                df["code"] = df["code"].astype(str).str.zfill(6)
                df["date"] = df["date"].astype(str)
                mask = (df["code"] == code) & (df["date"] >= start) & (df["date"] <= end)
                subset = df[mask]
                if not subset.empty:
                    low = float(subset.get("low_price", subset.get("low", pd.Series([9999]))).min())
                    if low <= stop:
                        return True
        except Exception:
            pass
        return False

    def _next_trading_day(self, date_str):
        """Next trading day — skips weekends (Sat=5, Sun=6)."""
        dt = datetime.strptime(date_str, "%Y%m%d")
        dt += timedelta(days=1)
        while dt.weekday() >= 5:
            dt += timedelta(days=1)
        return dt.strftime("%Y%m%d")

    def _nth_trading_day(self, start_str, n):
        """N trading days later — skips weekends for each step."""
        dt = datetime.strptime(start_str, "%Y%m%d")
        for _ in range(n):
            dt += timedelta(days=1)
            while dt.weekday() >= 5:
                dt += timedelta(days=1)
        return dt.strftime("%Y%m%d")
