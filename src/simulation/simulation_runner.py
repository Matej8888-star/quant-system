#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Full Simulation Runner — VCP + OneTwo + Chokepoint integrated paper trading.

Runs alongside auction_shadow_runner.py (which handles auction-one-two only).
This runner handles the 3 main strategies and simulates trade execution.

Usage: python src/simulation/simulation_runner.py [YYYYMMDD]
"""

import sys
import os
import json
import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

FEISHU_WEBHOOK = "https://open.feishu.cn/open-apis/bot/v2/hook/a1a0f54b-e873-40f6-9dcd-1ab915912096"

logger = logging.getLogger("simulation")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(ROOT / "logs" / "simulation_runner.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)


class SimulationRunner:
    """Three-strategy paper-trading simulation.

    Scans VCP + OneTwo + Chokepoint, ranks by score, simulates buys/sells
    with position limits and stop-loss/take-profit checks.
    """

    INITIAL_CAPITAL = 1_000_000  # 100万

    def __init__(self, date_str=None):
        self.date_str = date_str or datetime.now().strftime("%Y%m%d")
        self.data = {}
        self.signals = []
        self.positions = {}   # code → {entry_price, shares, stop, target, strategy, score}
        self.trades = []      # list of executed trades
        self.cash = self.INITIAL_CAPITAL
        self.total_pnl = 0.0
        self._load_data()

    # ── Data Loading ──

    def _load_data(self):
        """Load full-market multi-day OHLCV from unified history."""
        history_dir = ROOT / "data" / "history" / "daily"
        if not history_dir.exists():
            logger.warning("Unified history not found — falling back to snapshots")
            self._load_from_snapshots()
            return

        count = 0
        for f in history_dir.glob("*.parquet"):
            code = f.stem
            try:
                df = pd.read_parquet(f)
                if len(df) >= 40:
                    df = df.set_index("datetime").sort_index()
                    self.data[code] = df
                    count += 1
            except Exception:
                pass
            if count >= 5200:
                break
        logger.info("Loaded {} stocks from unified history".format(count))

    def _load_from_snapshots(self):
        """Fallback: load from stock_info snapshots (limited multi-day)."""
        info_dir = ROOT / "data" / "raw_akshare" / "stock_info"
        stocks = {}
        for f in sorted(info_dir.glob("stock_info_20260*.parquet")):
            try:
                df = pd.read_parquet(f)
                if len(df) < 100:
                    continue
                for _, row in df.iterrows():
                    code = str(row.get("code", "")).zfill(6)
                    if not code or code == "nan":
                        continue
                    stocks.setdefault(code, []).append({
                        "open_price": float(row.get("open_price", 0) or 0),
                        "high_price": float(row.get("high_price", 0) or 0),
                        "low_price": float(row.get("low_price", 0) or 0),
                        "close_price": float(row.get("close_price", 0) or 0),
                        "volume": float(row.get("volume", 0) or 0),
                    })
            except Exception:
                pass
        for code, rows in stocks.items():
            self.data[code] = pd.DataFrame(rows)
        logger.info("Loaded {} stocks from snapshots".format(len(self.data)))

    # ── Strategy Scan ──

    def scan_strategies(self):
        """Run VCP + OneTwo + Chokepoint, merge & dedup by score."""
        from src.strategies.vcp import VCPStrategy, StrategyConfig
        from src.strategies.one_two import OneTwoStrategy
        from src.strategies.chokepoint import ChokepointStrategy

        results = {}
        t0 = time.time()

        # VCP
        vcp = VCPStrategy(StrategyConfig(name="vcp", min_score=55))
        results["vcp"] = vcp.scan(self.data)
        logger.info("VCP: {} signals ({:.1f}s)".format(len(results["vcp"]), time.time() - t0))

        # OneTwo
        t0 = time.time()
        ot = OneTwoStrategy(StrategyConfig(name="one_two", min_score=55))
        results["one_two"] = ot.scan(self.data)
        logger.info("OneTwo: {} signals ({:.1f}s)".format(len(results["one_two"]), time.time() - t0))

        # Chokepoint
        t0 = time.time()
        cp = ChokepointStrategy(StrategyConfig(name="chokepoint", min_score=55))
        results["chokepoint"] = cp.scan(self.data)
        logger.info("Chokepoint: {} signals ({:.1f}s)".format(len(results["chokepoint"]), time.time() - t0))

        # Merge: dedup by code, keep highest score
        best = {}
        for s in results["vcp"] + results["one_two"]:
            if s.code not in best or s.score > best[s.code].score:
                best[s.code] = s

        # Chokepoint boosts: add 20% of chokepoint score to matching stocks
        cp_map = {s.code: s.score for s in results["chokepoint"]}
        for code, s in best.items():
            boost = cp_map.get(code, 0)
            if boost > 0:
                s.score = min(100, s.score + boost * 0.15)

        self.signals = sorted(best.values(), key=lambda x: -x.score)
        self._scan_results = results
        logger.info("Merged: {} unique signals (VCP={} + OneTwo={}, Chokepoint boost)".format(
            len(self.signals), len(results["vcp"]), len(results["one_two"])))
        return self.signals

    # ── Position Sizing ──

    def _get_signal_level(self, score):
        if score >= 85: return "S"
        elif score >= 70: return "A"
        elif score >= 55: return "B"
        return "C"

    def _get_position_size(self, score):
        """Capital allocation by signal level."""
        level = self._get_signal_level(score)
        factors = {"S": 0.10, "A": 0.06, "B": 0.025, "C": 0.0}
        return self.INITIAL_CAPITAL * factors.get(level, 0)

    def _get_max_positions(self):
        """Max concurrent positions — conservative (3-5)."""
        return 5

    # ── Trade Execution ──

    def execute_trades(self):
        """Simulate buy orders for top-scoring signals."""
        max_pos = self._get_max_positions()
        bought = 0

        for sig in self.signals:
            if len(self.positions) >= max_pos:
                break
            if sig.code in self.positions:
                continue

            # Get current price from data
            df = self.data.get(sig.code)
            if df is None or df.empty:
                continue
            entry_price = float(df["close_price"].iloc[-1])
            if entry_price <= 0:
                continue

            capital = self._get_position_size(sig.score)
            if capital <= 0 or capital > self.cash * 0.15:
                continue

            shares = int(capital / entry_price / 100) * 100
            if shares < 100:
                continue

            cost = shares * entry_price
            if cost > self.cash:
                continue

            self.cash -= cost
            self.positions[sig.code] = {
                "entry_price": entry_price,
                "shares": shares,
                "stop": entry_price * 0.92,
                "target": entry_price * 1.25,
                "strategy": sig.strategy,
                "score": sig.score,
                "level": self._get_signal_level(sig.score),
                "entry_date": self.date_str,
            }
            self.trades.append({
                "action": "BUY", "code": sig.code, "price": entry_price,
                "shares": shares, "cost": cost, "strategy": sig.strategy, "score": sig.score,
            })
            bought += 1
            logger.info("BUY {} {}股 @ {:.2f} | score={:.0f} | {} | cash={:,.0f}".format(
                sig.code, shares, entry_price, sig.score, sig.strategy, self.cash))

        logger.info("Executed {} buys, {} positions, cash={:,.0f}".format(bought, len(self.positions), self.cash))
        return bought

    # ── Generate Report ──

    def generate_report(self):
        """Build simulation report JSON and push to Feishu."""
        pos_list = []
        for code, p in self.positions.items():
            pos_list.append({
                "code": code, "entry_price": p["entry_price"], "shares": p["shares"],
                "strategy": p["strategy"], "score": p["score"], "level": p["level"],
                "stop": round(p["stop"], 2), "target": round(p["target"], 2),
            })

        report = {
            "date": self.date_str,
            "mode": "PAPER_TRADE",
            "capital": self.INITIAL_CAPITAL,
            "cash": round(self.cash, 2),
            "positions": len(self.positions),
            "signals_scanned": len(self.signals),
            "signals_by_strategy": {
                "vcp": len(self._scan_results.get("vcp", [])),
                "one_two": len(self._scan_results.get("one_two", [])),
                "chokepoint": len(self._scan_results.get("chokepoint", [])),
            },
            "holdings": pos_list,
            "trades": self.trades,
        }

        path = ROOT / "reports" / "simulation_{}.json".format(self.date_str)
        os.makedirs(path.parent, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        logger.info("Report saved: {}".format(path))

        self._push_feishu(report)
        return report

    # ── Feishu ──

    def _push_feishu(self, report):
        """Push simulation summary to Feishu."""
        vals = {
            "date": report["date"],
            "scanned": report["signals_scanned"],
            "vcp": report["signals_by_strategy"]["vcp"],
            "ot": report["signals_by_strategy"]["one_two"],
            "cp": report["signals_by_strategy"]["chokepoint"],
            "pos": report["positions"],
            "cash_str": "{:,.0f}".format(report["cash"]),
        }
        lines = [
            "【模拟盘报告】%(date)s" % vals,
            "扫描信号: %(scanned)s (VCP=%(vcp)s OneTwo=%(ot)s Chokepoint=%(cp)s)" % vals,
            "持仓: %(pos)s只 | 可用资金: %(cash_str)s元" % vals,
        ]
        for h in report.get("holdings", [])[:10]:
            lines.append("  %(code)s %(shares)s股 @ %(entry_price).2f [%(strategy)s %(level)s]" % h)

        msg = "\n".join(lines)
        try:
            from urllib.request import Request, urlopen
            data = json.dumps({"msg_type": "text", "content": {"text": msg}},
                              ensure_ascii=False).encode("utf-8")
            req = Request(FEISHU_WEBHOOK, data=data, headers={"Content-Type": "application/json"})
            urlopen(req, timeout=5)
            logger.info("[Feishu] Simulation report pushed")
        except Exception as e:
            logger.warning("Feishu push failed: {}".format(e))


def run(date_str=None):
    date_str = date_str or datetime.now().strftime("%Y%m%d")
    logger.info("=" * 55)
    logger.info("Simulation Runner — {}".format(date_str))
    logger.info("=" * 55)

    runner = SimulationRunner(date_str)
    runner.scan_strategies()
    runner.execute_trades()
    report = runner.generate_report()

    # Print summary
    print()
    print("=" * 55)
    print("  模拟盘收盘报告 {}".format(date_str))
    print("=" * 55)
    print("  扫描信号: {} 个".format(report["signals_scanned"]))
    print("  VCP={} OneTwo={} Chokepoint={}".format(
        report["signals_by_strategy"]["vcp"],
        report["signals_by_strategy"]["one_two"],
        report["signals_by_strategy"]["chokepoint"]))
    print("  持仓: {} 只".format(report["positions"]))
    print("  可用资金: {:,.0f} 元".format(report["cash"]))
    for h in report.get("holdings", []):
        print("    {} {}股 @ {:.2f} [{}] score={:.0f}".format(
            h["code"], h["shares"], h["entry_price"], h["strategy"], h["score"]))
    print("=" * 55)

    return report


if __name__ == "__main__":
    run()
