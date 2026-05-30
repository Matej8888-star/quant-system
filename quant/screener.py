"""Short-term stock screener — layered pipeline with Chan theory + grid trading.

Architecture:
    Layer 1: risk.py — Risk filter (ST, liquidity, price range, limit-up)
    Layer 2: chan.py — Chan theory analysis (fractals→strokes→pivots→signals)
    Layer 3: scoring.py — Multi-factor composite scoring
    Layer 4: Ranking + QMT-ready output
"""
import json
from datetime import datetime
from pathlib import Path

import pandas as pd

from quant.risk import RiskConfig, risk_filter, risk_summary
from quant.chan import ChanConfig, analyze as chan_analyze
from quant.scoring import ScoreConfig, compute_composite

# ── Output config ────────────────────────────────

OUTPUT_DIR = Path(__file__).parent.parent / "results" / "screener"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


class ScreenConfig:
    """Master screening config that holds all sub-configs."""

    def __init__(self, **kwargs):
        self.top_k = kwargs.get("top_k", 20)
        self.min_score = kwargs.get("min_score", 30)
        self.max_price = kwargs.get("max_price", 200)
        self.min_price = kwargs.get("min_price", 2)
        self.data_source = kwargs.get("data_source", "baostock")

        # Sub-configs
        self.risk = RiskConfig(
            min_daily_amount=kwargs.get("min_daily_amount", 50_000_000),
            max_price=self.max_price,
            min_price=self.min_price,
        )
        self.chan = ChanConfig()
        self.score = ScoreConfig()


DEFAULT_CONFIG = ScreenConfig()


# ── Main Pipeline ────────────────────────────────

def screen(
    data: dict[str, pd.DataFrame] | None = None,
    stock_list: pd.DataFrame | None = None,
    config: ScreenConfig | None = None,
    verbose: bool = True,
) -> dict:
    """Run the full 4-layer screening pipeline.

    Args:
        data: {code: DataFrame} from data reader.
        stock_list: DataFrame with code/name columns.
        config: ScreenConfig instance.
        verbose: print progress.

    Returns:
        Dict with: summary, picks (list of detailed dicts), meta.
    """
    cfg = config or DEFAULT_CONFIG

    if data is None:
        from quant.baostock_reader import fetch_all_kline, get_stock_list
        data = fetch_all_kline()
        stock_list = get_stock_list()

    total_in = len(data)
    if verbose:
        print(f"[Layer 1] Risk filter: {total_in} stocks")

    # ── Layer 1: Risk filter ──
    passed_codes, risk_results = risk_filter(data, stock_list, cfg.risk)
    risk_sum = risk_summary(risk_results)
    if verbose:
        print(f"  Passed: {len(passed_codes)} ({len(passed_codes)/max(total_in,1)*100:.1f}%)")
        print(f"  Top rejections: {[r['reason'] for r in risk_sum['top_reasons'][:3]]}")

    # Build name map
    name_map = {}
    if stock_list is not None and "code" in stock_list.columns:
        name_map = dict(zip(
            stock_list["code"].astype(str),
            stock_list.get("name", pd.Series([""] * len(stock_list))).astype(str),
        ))
    else:
        for code, df in data.items():
            if "name" in df.columns and len(df) > 0:
                name_map[code] = str(df["name"].iloc[-1])

    # ── Layer 2: Chan analysis ──
    if verbose:
        print(f"[Layer 2] Chan theory analysis: {len(passed_codes)} candidates")
    chan_results = {}
    for code in passed_codes:
        df = data[code]
        if df is None or len(df) < 120:
            continue
        chan_results[code] = chan_analyze(df, cfg.chan)

    # ── Layer 3: Scoring ──
    if verbose:
        print(f"[Layer 3] Multi-factor scoring: {len(chan_results)} stocks")
    scores = {}
    for code, chan_r in chan_results.items():
        df = data[code]
        scores[code] = compute_composite(chan_r, df, cfg.score)

    # ── Layer 4: Ranking ──
    if verbose:
        print(f"[Layer 4] Ranking: min_score={cfg.min_score}, top_k={cfg.top_k}")

    ranked = sorted(scores.items(),
                    key=lambda x: x[1]["composite_score"],
                    reverse=True)

    qualified = [(c, s) for c, s in ranked if s["composite_score"] >= cfg.min_score]
    top_n = qualified[:cfg.top_k]

    # ── Build output ──
    picks = []
    for code, sc in top_n:
        cr = chan_results.get(code, {})
        r_r = next((r for r in risk_results if r.code == code), None)

        picks.append({
            "code": code,
            "name": name_map.get(code, ""),
            "score": sc["composite_score"],
            "close": float(data[code]["close"].values[-1]),
            "change_pct": float((data[code]["close"].values[-1] / data[code]["close"].values[-2] - 1) * 100)
                          if len(data[code]) > 1 else 0,
            "chan_signal": {
                "type": cr.get("signal", {}).get("type", "NONE"),
                "confidence": cr.get("signal", {}).get("confidence", 0),
                "pivot_zone": cr.get("signal", {}).get("pivot_ref"),
                "entry_zone": cr.get("signal", {}).get("entry_zone"),
                "reason": cr.get("signal", {}).get("reason", ""),
            },
            "grid_params": sc["grid_params"],
            "factors": {
                "structure_quality": cr.get("structure_quality", {}).get("total", 0),
                "volatility_score": sc["sub_scores"]["grid"].get("volatility_score", 0),
                "volume_intensity": sc["sub_scores"]["momentum"].get("volume_intensity", 1.0),
                "momentum_5d": sc["sub_scores"]["momentum"].get("momentum_5d", 0),
            },
            "risk_flags": r_r.flags if r_r and not r_r.passed else [],
            "sub_scores": {
                "chan": sc["sub_scores"]["chan"].get("chan_total", 0),
                "grid": sc["sub_scores"]["grid"].get("grid_total", 0),
                "momentum": sc["sub_scores"]["momentum"].get("momentum_total", 0),
                "risk_penalty": sc["sub_scores"]["risk"].get("risk_penalty", 0),
            },
        })

    result = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "universe": "A-stock",
        "total_screened": total_in,
        "risk_passed": len(passed_codes),
        "chan_analyzed": len(chan_results),
        "candidates": len(qualified),
        "top_picks": picks,
        "summary": risk_sum,
        "meta": {
            "model_version": "chan-v1",
            "data_source": cfg.data_source,
            "config": {
                "top_k": cfg.top_k,
                "min_score": cfg.min_score,
                "max_price": cfg.max_price,
                "min_price": cfg.min_price,
            },
        },
    }

    # Save to disk
    fname = f"scan_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    with open(OUTPUT_DIR / fname, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, default=str)
    if verbose:
        print(f"  Saved to {OUTPUT_DIR / fname}")
        print(f"  Top 5: {[(p['code'], p['name'], p['score']) for p in picks[:5]]}")

    return result


def load_last_scan() -> dict | None:
    """Load the most recent scan result from disk."""
    scans = sorted(OUTPUT_DIR.glob("scan_*.json"), reverse=True)
    if not scans:
        return None
    with open(scans[0], encoding="utf-8") as f:
        return json.load(f)
