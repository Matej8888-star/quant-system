"""Parameter scanner for FusionConfig — random search with backtest scoring.

Samples parameter combinations, runs walk-forward backtests, and ranks them
by a composite score (Sharpe + Win Rate + Profit Factor).

Usage:
  python quant/param_scan.py                # 50 iterations, 300 stocks
  python quant/param_scan.py --iters 100    # 100 iterations
  python quant/param_scan.py --full         # 500 stocks, 200 iterations
"""
import json
import sys
import random
import warnings
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

RESULTS_DIR = Path(__file__).parent.parent / "results" / "param_scan"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

# ── Parameter space definition ──
# Each entry: (default, min, max, step for grid / None for continuous)
PARAM_SPACE = {
    # Main wave scoring weights (total 120 points)
    "w_ma_alignment":   {"default": 25.0, "min": 15.0, "max": 35.0, "step": 2.5},
    "w_macd":           {"default": 20.0, "min": 10.0, "max": 30.0, "step": 2.5},
    "w_volume":         {"default": 25.0, "min": 15.0, "max": 35.0, "step": 2.5},
    "w_kline":          {"default": 15.0, "min": 5.0,  "max": 25.0, "step": 2.5},
    "w_trend":          {"default": 15.0, "min": 5.0,  "max": 25.0, "step": 2.5},

    # Entry/exit thresholds
    "main_wave_buy_threshold":  {"default": 60.0, "min": 45.0, "max": 75.0, "step": 5.0},
    "main_wave_sell_threshold": {"default": 40.0, "min": 25.0, "max": 55.0, "step": 5.0},

    # Retreat conditions
    "retreat_max_pullback": {"default": 0.05, "min": 0.03, "max": 0.10, "step": 0.01},
    "retreat_vol_shrink":   {"default": 0.60, "min": 0.30, "max": 0.80, "step": 0.05},
    "retreat_signal_vol":   {"default": 1.50, "min": 1.00, "max": 2.50, "step": 0.10},
    "retreat_signal_chg":   {"default": 0.02, "min": 0.01, "max": 0.05, "step": 0.005},

    # Risk management
    "stop_loss":    {"default": -0.05, "min": -0.10, "max": -0.03, "step": 0.01},
    "take_profit":  {"default": 0.15, "min": 0.08, "max": 0.25, "step": 0.01},
    "max_positions": {"default": 4, "min": 2, "max": 8, "step": 1},
}


def sample_params(randomize: bool = True) -> dict:
    """Sample one parameter set from the space."""
    params = {}
    for name, spec in PARAM_SPACE.items():
        if randomize:
            if spec["step"] is not None and spec["step"] >= 1:
                # Integer param
                vals = np.arange(spec["min"], spec["max"] + spec["step"], spec["step"])
                params[name] = float(random.choice(vals))
            elif spec["step"] is not None:
                # Discrete float
                vals = np.arange(spec["min"], spec["max"] + spec["step"] / 2, spec["step"])
                params[name] = round(float(random.choice(vals)), 4)
            else:
                params[name] = round(random.uniform(spec["min"], spec["max"]), 4)
        else:
            params[name] = spec["default"]
    return params


def apply_params_to_config(cfg, params: dict):
    """Apply sampled parameters to a FusionConfig instance."""
    for name, val in params.items():
        if hasattr(cfg, name):
            setattr(cfg, name, val)


def composite_score(metrics: dict) -> float:
    """Compute composite score from backtest metrics.

    Higher = better. Weights: Sharpe 35%, Win Rate 25%, Profit Factor 25%, DD 15%.
    """
    if not metrics:
        return -999

    n_trades = metrics.get("total_trades", 0)
    if n_trades < 3:
        return -999

    sharpe = metrics.get("sharpe_ratio", 0) or 0
    win_rate = (metrics.get("win_rate", 0) or 0) / 100
    profit_factor = metrics.get("profit_factor", 0) or 0
    max_dd = metrics.get("max_drawdown_pct", -100) or -100

    score_sharpe = max(0, (sharpe + 5) / 10)
    score_wr = max(0, win_rate)
    score_pf = min(1.0, max(0, (profit_factor - 0.5) / 2.0))
    score_dd = max(0, 1 + max_dd / 50)

    composite = (
        0.35 * score_sharpe +
        0.25 * score_wr +
        0.25 * score_pf +
        0.15 * score_dd
    )

    trade_bonus = min(0.1, n_trades / 500)
    composite += trade_bonus

    return round(composite, 4)


def run_scan(
    data: dict,
    n_iters: int = 50,
    start_date: str = "2024-01-01",
    end_date: str = "2025-12-31",
    step_months: int = 6,
    include_baseline: bool = True,
    verbose: bool = True,
) -> list[dict]:
    """Run parameter scan.

    Args:
        data: kline data dict (should be pre-filtered).
        n_iters: number of random parameter combinations to try.
        start_date/end_date: backtest period.
        step_months: walk-forward window step.
        include_baseline: start with default params.
        verbose: print progress.

    Returns: list of {params, metrics, score}, sorted by score descending.
    """
    from quant.backtest.engine import run_walkforward_backtest, BacktestConfig
    from quant.fusion_config import FusionConfig

    bt_config = BacktestConfig(initial_capital=1_000_000, position_pct=0.15)
    results = []

    # Baseline first
    if include_baseline:
        if verbose:
            print("[0] Baseline (default params)...")
        default_params = sample_params(randomize=False)
        r = run_walkforward_backtest(
            data=data, start_date=start_date, end_date=end_date,
            step_months=step_months, config=bt_config,
            strategies=["fusion"], verbose=False,
        )
        score = composite_score(r["metrics"])
        results.append({"params": default_params, "metrics": r["metrics"], "score": score, "run": 0})
        if verbose:
            m = r["metrics"]
            print(f"    {m['total_trades']} trades, WR={m['win_rate']:.1f}%, "
                  f"PF={m['profit_factor']:.2f}, Sharpe={m['sharpe_ratio']:.2f}, "
                  f"Score={score:.4f}")

    for i in range(1, n_iters + 1):
        params = sample_params(randomize=True)

        cfg = FusionConfig()
        apply_params_to_config(cfg, params)

        try:
            r = run_walkforward_backtest(
                data=data, start_date=start_date, end_date=end_date,
                step_months=step_months, config=bt_config,
                strategies=["fusion"], verbose=False,
                fusion_config=cfg,
            )
        except Exception as e:
            if verbose:
                print(f"[{i}] Error: {e}")
            continue

        score = composite_score(r["metrics"])
        results.append({"params": params, "metrics": r["metrics"], "score": score, "run": i})

        if verbose and i % 10 == 0:
            m = r["metrics"]
            print(f"[{i}/{n_iters}] {m['total_trades']} trades, "
                  f"WR={m['win_rate']:.1f}%, PF={m['profit_factor']:.2f}, "
                  f"Sharpe={m['sharpe_ratio']:.2f}, Score={score:.4f}")

    results.sort(key=lambda x: x["score"], reverse=True)
    return results


def save_results(results: list[dict], label: str = ""):
    """Save scan results to JSON."""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    name = f"scan_{ts}" + (f"_{label}" if label else "") + ".json"
    path = RESULTS_DIR / name

    # Simplify for JSON
    output = []
    for r in results:
        output.append({
            "run": r["run"],
            "score": r["score"],
            "params": r["params"],
            "summary": {
                "trades": r["metrics"]["total_trades"],
                "win_rate": r["metrics"]["win_rate"],
                "profit_factor": r["metrics"]["profit_factor"],
                "total_return_pct": r["metrics"]["total_return_pct"],
                "max_drawdown_pct": r["metrics"]["max_drawdown_pct"],
                "sharpe": r["metrics"]["sharpe_ratio"],
                "avg_win_pct": r["metrics"]["avg_win_pct"],
                "avg_loss_pct": r["metrics"]["avg_loss_pct"],
            },
        })

    with open(path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print(f"\nResults saved to {path}")
    return path


def print_top(results: list[dict], n: int = 10):
    """Print top N results."""
    print(f"\n{'='*70}")
    print(f"TOP {n} PARAMETER COMBINATIONS")
    print(f"{'='*70}")

    baseline = next((r for r in results if r["run"] == 0), None)
    if baseline:
        print(f"\n  BASELINE (default): Score={baseline['score']:.4f} | "
              f"{baseline['metrics']['total_trades']} trades | "
              f"WR={baseline['metrics']['win_rate']:.1f}% | "
              f"Sharpe={baseline['metrics']['sharpe_ratio']:.2f}")

    print()
    for i, r in enumerate(results[:n]):
        m = r["metrics"]
        if not m:
            continue
        params_str = ", ".join(
            f"{k}={v}" for k, v in r["params"].items()
            if abs(v - PARAM_SPACE[k]["default"]) > PARAM_SPACE[k].get("step", 0.001) / 2
        ) or "(default)"
        print(f"  #{i+1} [Run {r['run']}] Score={r['score']:.4f} | "
              f"{m.get('total_trades', 0)} trades | "
              f"WR={m.get('win_rate', 0):.1f}% | "
              f"PF={m.get('profit_factor', 0):.2f} | "
              f"Sharpe={m.get('sharpe_ratio', 0):.2f} | "
              f"DD={m.get('max_drawdown_pct', 0):.1f}%")
        if params_str != "(default)":
            print(f"      Changed: {params_str}")


# ═══════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="FusionConfig Parameter Scanner")
    parser.add_argument("--iters", type=int, default=50, help="Random search iterations")
    parser.add_argument("--stocks", type=int, default=300, help="Stock subset size")
    parser.add_argument("--full", action="store_true", help="500 stocks, 200 iterations")
    parser.add_argument("--start", default="2024-01-01")
    parser.add_argument("--end", default="2025-12-31")
    args = parser.parse_args()

    if args.full:
        args.iters = 200
        args.stocks = 500

    print(f"Parameter Scanner: {args.iters} iterations, {args.stocks} stocks")
    print(f"Period: {args.start} → {args.end}")

    # Load and filter data
    from quant.qmt_reader import fetch_all_kline
    from quant.data_enrich import filter_by_market_cap

    print("Loading data...")
    data = fetch_all_kline()
    data = filter_by_market_cap(data, min_float_mv=0, min_daily_amount=3000_0000)
    keys = list(data.keys())[:args.stocks]
    data = {k: data[k] for k in keys}
    print(f"Using {len(data)} stocks")

    results = run_scan(
        data=data,
        n_iters=args.iters,
        start_date=args.start,
        end_date=args.end,
        step_months=6,
    )

    print_top(results)
    save_results(results)
