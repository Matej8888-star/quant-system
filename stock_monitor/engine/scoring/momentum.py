"""Momentum scoring factors."""
import numpy as np
import pandas as pd
from stock_monitor.engine.scoring.config import ScoreConfig


def compute_momentum_factors(df: pd.DataFrame, config: ScoreConfig) -> dict:
    """Compute momentum / volume sub-scores (0-100 scale)."""
    factors = {}
    close = df["close"].values
    volume = df["volume"].values

    if len(close) < config.mom_period + 1:
        return {"momentum_total": 50}

    # 1. Volume intensity
    vol_ratio = volume[-1] / np.mean(volume[-20:]) if np.mean(volume[-20:]) > 0 else 1.0
    factors["volume_intensity"] = round(float(vol_ratio), 2)

    if vol_ratio >= config.vol_ratio_strong:
        factors["volume_score"] = 95
    elif vol_ratio >= config.vol_ratio_normal:
        factors["volume_score"] = 70
    elif vol_ratio >= 1.0:
        factors["volume_score"] = 45
    else:
        factors["volume_score"] = 20

    # 2. Trend alignment
    ma5 = np.mean(close[-5:])
    ma20 = np.mean(close[-20:])
    current = close[-1]
    ma5_bias = (current - ma5) / ma5
    factors["ma5_bias"] = round(float(ma5_bias), 4)

    if 0 < ma5_bias < 0.06:
        factors["trend_score"] = 90  # Slightly above MA5, uptrend
    elif -0.02 < ma5_bias <= 0:
        factors["trend_score"] = 65  # Near MA5
    elif ma5_bias >= 0.06:
        factors["trend_score"] = 40  # Too extended
    else:
        factors["trend_score"] = 30  # Below MA5

    # 3. Short-term momentum
    if len(close) > config.mom_period:
        mom = (close[-1] - close[-config.mom_period - 1]) / (close[-config.mom_period - 1] + 1e-8)
        factors["momentum_5d"] = round(float(mom * 100), 2)
        # Sweet spot: 1%-8% in 5 days
        if 1 <= mom * 100 <= 8:
            factors["momentum_score"] = 90
        elif 0 <= mom * 100 <= 15:
            factors["momentum_score"] = 70
        elif -5 <= mom * 100 < 0:
            factors["momentum_score"] = 40
        else:
            factors["momentum_score"] = 20
    else:
        factors["momentum_score"] = 50

    # 4. Amplitude quality
    high, low = df["high"].values[-1], df["low"].values[-1]
    prev_close = close[-2] if len(close) > 1 else close[-1]
    amp = (high - low) / prev_close if prev_close > 0 else 0
    factors["amplitude"] = round(float(amp), 4)

    if 0.03 <= amp <= 0.07:
        factors["amplitude_score"] = 85
    elif 0.02 <= amp <= 0.09:
        factors["amplitude_score"] = 60
    else:
        factors["amplitude_score"] = 30

    factors["momentum_total"] = round(
        factors["volume_score"] * 0.30
        + factors["trend_score"] * 0.25
        + factors["momentum_score"] * 0.25
        + factors["amplitude_score"] * 0.20
    )
    return factors
