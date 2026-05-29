"""Grid trading scoring factors."""
import numpy as np
import pandas as pd
from stock_monitor.engine.scoring.config import ScoreConfig


def compute_grid_factors(df: pd.DataFrame, pivot: dict | None, config: ScoreConfig) -> dict:
    """Compute grid-trading suitability sub-scores (0-100 scale)."""
    factors = {}
    close = df["close"].values
    high = df["high"].values
    low = df["low"].values
    volume = df["volume"].values
    amount = df.get("amount", pd.Series(volume * close)).values

    # 1. ATR / volatility score
    tr = np.maximum(high[-20:] - low[-20:],
                    np.abs(high[-20:] - np.roll(close[-20:], 1)))
    atr = np.mean(tr[-14:]) / close[-1] if close[-1] > 0 else 0.03
    factors["atr"] = round(float(atr), 4)

    if config.grid_atr_min <= atr <= config.grid_atr_max:
        factors["volatility_score"] = 90
    elif config.grid_atr_min * 0.7 <= atr <= config.grid_atr_max * 1.3:
        factors["volatility_score"] = 60
    else:
        factors["volatility_score"] = 30

    # 2. Range stability (振幅一致性)
    if len(close) >= 20:
        daily_range = (high[-20:] - low[-20:]) / close[-20:]
        range_mean = np.mean(daily_range)
        range_std = np.std(daily_range)
        cv = range_std / (range_mean + 1e-8)  # coefficient of variation
        factors["range_cv"] = round(float(cv), 3)
        if cv < 0.6:
            factors["range_stability"] = 90
        elif cv < 1.0:
            factors["range_stability"] = 60
        else:
            factors["range_stability"] = 35

    # 3. Grid fit: pivot width vs ideal grid spacing
    if pivot:
        pw = pivot.get("width", 0.04)
        distance = abs(pw - config.grid_amplitude_ideal)
        if distance < 0.02:
            factors["grid_fit"] = 90
        elif distance < 0.04:
            factors["grid_fit"] = 60
        else:
            factors["grid_fit"] = 30
    else:
        factors["grid_fit"] = 40

    # 4. Liquidity (amount-based)
    if len(amount) >= 20:
        avg_amount = np.mean(amount[-20:])
        # Normalize: 10M-1B range mapped to 0-100
        factors["liquidity_score"] = min(100, max(20, 10 * np.log10(avg_amount / 1e6 + 1)))
        factors["avg_amount"] = round(float(avg_amount), 0)
    else:
        factors["liquidity_score"] = 40

    factors["grid_total"] = round(
        factors["volatility_score"] * 0.35
        + factors.get("range_stability", 50) * 0.25
        + factors["grid_fit"] * 0.20
        + factors.get("liquidity_score", 50) * 0.20
    )
    return factors
