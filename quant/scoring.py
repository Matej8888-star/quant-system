"""Multi-factor scoring engine — Layer 3 of the screening pipeline.

Computes composite scores for stocks that passed risk + chan checks,
weighted for Chan signal strength, grid trading suitability, momentum, and risk.
"""
import numpy as np
import pandas as pd


class ScoreConfig:
    """Scoring weights and thresholds — all configurable."""

    def __init__(self, **kwargs):
        # Category weights (must sum to 1.0)
        self.w_chan = kwargs.get("w_chan", 0.40)
        self.w_grid = kwargs.get("w_grid", 0.30)
        self.w_momentum = kwargs.get("w_momentum", 0.20)
        self.w_risk = kwargs.get("w_risk", 0.10)

        # Grid comfort zone
        self.grid_atr_min = kwargs.get("grid_atr_min", 0.02)   # 2% min daily ATR
        self.grid_atr_max = kwargs.get("grid_atr_max", 0.06)   # 6% max daily ATR
        self.grid_amplitude_ideal = kwargs.get("grid_amplitude_ideal", 0.05)

        # Volume thresholds
        self.vol_ratio_strong = kwargs.get("vol_ratio_strong", 2.0)
        self.vol_ratio_normal = kwargs.get("vol_ratio_normal", 1.2)

        # Momentum thresholds
        self.mom_period = kwargs.get("mom_period", 5)
        self.mom_max = kwargs.get("mom_max", 15)


DEFAULT_SCORE_CONFIG = ScoreConfig()


# ── Factor Computation ───────────────────────────

def _norm(x, cap=3.0):
    """Clip to [-cap, cap] then map to [0, 1]."""
    return (np.clip(x, -cap, cap) + cap) / (2 * cap)


def compute_chan_factors(signal: dict, sq: dict, divergence: dict | None) -> dict:
    """Compute Chan theory sub-scores (0-100 scale)."""
    factors = {}

    # Signal type bonus
    type_map = {"BP3": 100, "BP2": 80, "BP1": 65, "BP3_LATE": 50, "NONE": 0}
    factors["signal_type_score"] = type_map.get(signal.get("type", "NONE"), 0)

    # Signal confidence
    factors["signal_confidence"] = signal.get("confidence", 0) * 100

    # Structure quality
    factors["structure_quality"] = sq.get("total", 0)

    # Divergence bonus
    factors["divergence_score"] = 0
    if divergence and divergence.get("type") == "bottom":
        factors["divergence_score"] = divergence.get("strength", 0) * 100

    # Weighted combination
    factors["chan_total"] = round(
        factors["signal_type_score"] * 0.30
        + factors["signal_confidence"] * 0.25
        + factors["structure_quality"] * 0.30
        + factors["divergence_score"] * 0.15
    )
    return factors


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


def compute_risk_factors(df: pd.DataFrame) -> dict:
    """Compute risk adjustment sub-scores. Returns penalty (negative value, 0-100)."""
    factors = {}
    close = df["close"].values
    penalty = 0

    if len(close) >= 60:
        # 1. Drawdown risk
        rolling_max = np.maximum.accumulate(close[-60:])
        dd = (close[-1] - rolling_max[-1]) / rolling_max[-1]
        factors["drawdown_60d"] = round(float(dd), 4)
        if dd < -0.15:
            penalty += 30  # >15% drawdown
        elif dd < -0.08:
            penalty += 15

        # 2. Gap risk
        gap_count = 0
        for i in range(-20, 0):
            if i < -1:
                today_low = df["low"].values[i]
                yesterday_high = df["high"].values[i - 1]
                today_high = df["high"].values[i]
                yesterday_low = df["low"].values[i - 1]
                if today_low > yesterday_high * 1.01:
                    gap_count += 1  # Gap up
                if today_high < yesterday_low * 0.99:
                    gap_count += 1  # Gap down
        factors["gap_count_20d"] = gap_count
        penalty += min(20, gap_count * 5)

        # 3. Tail risk (extreme daily moves)
        returns = np.diff(close) / (close[:-1] + 1e-8)
        extreme_low = np.sum(returns < -0.07)  # >7% daily drops
        factors["extreme_drops_60d"] = int(extreme_low)
        penalty += min(20, extreme_low * 10)

    factors["risk_penalty"] = min(100, penalty)
    return factors


# ── Composite Score ──────────────────────────────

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
