#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Full Strategy Backtest — 3 active strategies × 6 trading days.

Usage: python scripts/full_backtest_runner.py
Output: reports/full_backtest_20260611_20260618.json
"""

import sys
import json
from pathlib import Path
from datetime import datetime

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def run_full_backtest(date_str):
    """Run all 3 strategies on a single day's full-market data."""
    data_path = ROOT / "data" / "raw_akshare" / "stock_info" / "stock_info_{}.parquet".format(date_str)
    if not data_path.exists():
        print("  [SKIP] {} — no data file".format(date_str))
        return None

    try:
        df = pd.read_parquet(data_path)
    except Exception as e:
        print("  [SKIP] {} — read error: {}".format(date_str, e))
        return None

    if len(df) < 100:
        print("  [SKIP] {} — only {} rows (weekend?)".format(date_str, len(df)))
        return None

    # Build {code: day_df} dict — each code gets its row as a mini DataFrame
    data = {}
    for _, row in df.iterrows():
        code = str(row.get("code", "")).zfill(6)
        if not code or code == "nan":
            continue
        # Convert single row to a DataFrame the strategy can process
        row_df = pd.DataFrame([{
            "open_price": float(row.get("open_price", 0) or 0),
            "high_price": float(row.get("high_price", 0) or 0),
            "low_price": float(row.get("low_price", 0) or 0),
            "close_price": float(row.get("close_price", 0) or 0),
            "volume": float(row.get("volume", 0) or 0),
        }])
        data[code] = row_df

    print("  Loaded {} stocks".format(len(data)))

    results = {"date": date_str, "stock_count": len(data)}

    # Strategy 1: VCP
    t0 = datetime.now()
    try:
        from src.strategies.vcp import VCPStrategy, StrategyConfig
        vcp = VCPStrategy(StrategyConfig(name="vcp", min_score=55))
        vcp_signals = vcp.scan(data)
        results["vcp"] = _summarize(vcp_signals)
        print("  VCP: {} signals ({}s)".format(len(vcp_signals), (datetime.now()-t0).seconds))
    except Exception as e:
        results["vcp"] = {"error": str(e)[:120]}
        print("  VCP: ERROR — {}".format(str(e)[:80]))

    # Strategy 2: OneTwo
    t0 = datetime.now()
    try:
        from src.strategies.one_two import OneTwoStrategy, StrategyConfig
        ot = OneTwoStrategy(StrategyConfig(name="one_two", min_score=55))
        ot_signals = ot.scan(data)
        results["one_two"] = _summarize(ot_signals)
        print("  OneTwo: {} signals ({}s)".format(len(ot_signals), (datetime.now()-t0).seconds))
    except Exception as e:
        results["one_two"] = {"error": str(e)[:120]}
        print("  OneTwo: ERROR — {}".format(str(e)[:80]))

    # Strategy 3: Chokepoint
    t0 = datetime.now()
    try:
        from src.strategies.chokepoint import ChokepointStrategy, StrategyConfig
        cp = ChokepointStrategy(StrategyConfig(name="chokepoint", min_score=55))
        cp_signals = cp.scan(data)
        results["chokepoint"] = _summarize(cp_signals)
        print("  Chokepoint: {} signals ({}s)".format(len(cp_signals), (datetime.now()-t0).seconds))
    except Exception as e:
        results["chokepoint"] = {"error": str(e)[:120]}
        print("  Chokepoint: ERROR — {}".format(str(e)[:80]))

    # Auto backtest engine (virtual P&L)
    try:
        from src.data_ops.auto_backtest_engine import AutoBacktestEngine
        engine = AutoBacktestEngine()
        bt_result = engine.run(date_str)
        results["backtest"] = {
            "status": bt_result.get("status"),
            "signal_count": bt_result.get("signal_count", 0),
            "trade_count": bt_result.get("trade_count", 0),
            "strategies": {k: _fmt_strategy(v) for k, v in bt_result.get("strategies", {}).items()},
            "warnings": bt_result.get("warnings", [])[:3],
        }
    except Exception as e:
        results["backtest"] = {"error": str(e)[:120]}

    return results


def _summarize(signals):
    if not signals:
        return {"signals": 0, "avg_score": 0, "max_score": 0, "grades": {"S": 0, "A": 0, "B": 0, "C": 0}}
    scores = [s.score for s in signals]
    grades = {"S": 0, "A": 0, "B": 0, "C": 0}
    for s in scores:
        if s >= 85: grades["S"] += 1
        elif s >= 70: grades["A"] += 1
        elif s >= 55: grades["B"] += 1
        else: grades["C"] += 1
    return {
        "signals": len(signals),
        "avg_score": round(sum(scores) / len(scores), 1),
        "max_score": round(max(scores), 1),
        "top_codes": [s.code for s in sorted(signals, key=lambda x: -x.score)[:5]],
        "grades": grades,
    }


def _fmt_strategy(data):
    return {
        "trades": data.get("trades", 0),
        "win_rate": data.get("win_rate", 0),
        "sharpe": data.get("sharpe", 0),
        "total_return": data.get("total_return", 0),
    }


if __name__ == "__main__":
    dates = ["20260611", "20260612", "20260615", "20260616", "20260617", "20260618"]
    # 6/13 Sat, 6/14 Sun — skip

    all_results = {}
    print("=" * 55)
    print(" Full Strategy Backtest — {} to {}".format(dates[0], dates[-1]))
    print("=" * 55)

    for d in dates:
        print()
        print("--- {} ---".format(d))
        result = run_full_backtest(d)
        if result:
            all_results[d] = result

    # Save report
    report_path = ROOT / "reports" / "full_backtest_20260611_20260618.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2, default=str)

    # Summary
    print()
    print("=" * 55)
    print(" Summary")
    print("=" * 55)
    total_vcp = sum(r.get("vcp", {}).get("signals", 0) for r in all_results.values())
    total_ot = sum(r.get("one_two", {}).get("signals", 0) for r in all_results.values())
    total_cp = sum(r.get("chokepoint", {}).get("signals", 0) for r in all_results.values())
    print("VCP:        {} total signals".format(total_vcp))
    print("OneTwo:     {} total signals".format(total_ot))
    print("Chokepoint: {} total signals".format(total_cp))
    print("Report:     {}".format(report_path))
    print("=" * 55)
