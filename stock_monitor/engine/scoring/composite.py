"""Composite scoring engine — combines all factor scores."""
import numpy as np
import pandas as pd
from stock_monitor.engine.scoring.config import ScoreConfig, DEFAULT_SCORE_CONFIG
from stock_monitor.engine.scoring.chan import compute_chan_factors
from stock_monitor.engine.scoring.grid import compute_grid_factors
from stock_monitor.engine.scoring.momentum import compute_momentum_factors
from stock_monitor.engine.scoring.risk import compute_risk_factors


def compute_composite(
    chan_result: dict,
    df: pd.DataFrame,
    score_config: ScoreConfig | None = None,
) -> dict:
    """Compute full composite score for one stock.

    Args:
        chan_result: output from chan.analyze().
        df: stock kline DataFrame.
        score_config: ScoreConfig with weight settings.

    Returns:
        dict with sub-scores, weights, and final composite.
    """
    cfg = score_config or DEFAULT_SCORE_CONFIG

    signal = chan_result.get("signal", {})
    sq = chan_result.get("structure_quality", {})
    divergence = chan_result.get("divergence", {})
    pivot = signal.get("pivot_ref", {})

    chan_f = compute_chan_factors(signal, sq, divergence)
    grid_f = compute_grid_factors(df, pivot, cfg)
    mom_f = compute_momentum_factors(df, cfg)
    risk_f = compute_risk_factors(df)

    # Composite (risk is penalty)
    composite = (
        max(chan_f.get("chan_total", 0), 0) * cfg.w_chan
        + max(grid_f.get("grid_total", 0), 0) * cfg.w_grid
        + max(mom_f.get("momentum_total", 0), 0) * cfg.w_momentum
        - risk_f.get("risk_penalty", 0) * cfg.w_risk
    )

    # Compute grid parameters anchored to Chan pivot, NOT arbitrary % of close
    close = float(df["close"].values[-1])
    sig_type = signal.get("type", "NONE")
    entry_zone = signal.get("entry_zone", [])

    # Pivot reference — the structural anchor for all price levels
    zg = pivot.get("zg", 0) if pivot else 0
    zd = pivot.get("zd", 0) if pivot else 0
    pivot_height = (zg - zd) if zg > 0 and zd > 0 else close * 0.05

    # Derive stop loss and target from signal logic, not flat %
    stop_ref = 0.0
    if sig_type == "BP3" and zg > 0:
        # 第三类买点: 突破中枢上沿 → 止损在 ZD 下方, 目标投影中枢高度
        stop_ref = zd
        lower = round(zd * 0.98, 2)
        upper = round(zg + pivot_height, 2)
    elif sig_type == "BP2" and zd > 0:
        # 第二类买点: 回踩中枢下沿 → 止损紧贴 ZD 下方, 目标回 ZG
        stop_ref = zd
        lower = round(zd * 0.97, 2)
        upper = round(zg + pivot_height * 0.5, 2) if zg > 0 else round(close * 1.08, 2)
    elif sig_type == "BP1" and zd > 0:
        # 第一类买点: 中枢下方+背驰 → 止损在近期低点, 目标回 ZD
        recent_low = float(df["low"].values[-20:].min())
        stop_ref = recent_low
        lower = round(recent_low * 0.98, 2)
        upper = round(zd, 2)
    elif sig_type == "BP3_LATE":
        # 已远离中枢 → 止损在 ZG, 目标继续持有
        stop_ref = zg if zg > 0 else close * 0.95
        lower = round(zg * 0.97, 2) if zg > 0 else round(close * 0.93, 2)
        upper = round(close * 1.08, 2)
    else:
        # Fallback: use ATR-based estimation
        atr_vals = np.array([max(df["high"].values[i] - df["low"].values[i],
                                  abs(df["high"].values[i] - df["close"].values[i-1]))
                             for i in range(max(1, len(df)-20), len(df))])
        atr = np.mean(atr_vals) if len(atr_vals) > 0 else close * 0.03
        stop_ref = close - atr * 2
        lower = round(close - atr * 2, 2)
        upper = round(close + atr * 4, 2)

    interval = round(pivot_height / 4, 2) if pivot_height > 0 else 0.10
    levels = max(3, int((upper - lower) / max(interval, 0.01)))

    grid_params = {
        "lower": lower,                       # Stop loss zone
        "upper": upper,                       # Target zone
        "interval": max(interval, 0.03),      # Grid spacing
        "levels": min(levels, 20),            # Grid levels
        "stop_ref": round(stop_ref, 2),       # Reference support
        "pivot_height": round(pivot_height, 2),
        "suggested_qty": _suggest_qty(float(df["amount"].tail(5).mean())),
    }

    return {
        "composite_score": round(composite, 1),
        "weights": {
            "chan": cfg.w_chan,
            "grid": cfg.w_grid,
            "momentum": cfg.w_momentum,
            "risk": cfg.w_risk,
        },
        "sub_scores": {
            "chan": chan_f,
            "grid": grid_f,
            "momentum": mom_f,
            "risk": risk_f,
        },
        "grid_params": grid_params,
    }


def _suggest_qty(avg_amount: float) -> int:
    """Suggest order quantity based on liquidity (round lots of 100)."""
    if avg_amount <= 0:
        return 100
    # Use 0.5% of daily volume
    qty = int(avg_amount * 0.005 / 10)
    return max(100, min(100000, qty // 100 * 100))
