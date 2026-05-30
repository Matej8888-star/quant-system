"""Main Wave (主升浪) & Leading Stock (龙头) detection module.

Detects stocks entering the accelerated upward phase after consolidation breakout.
Designed to complement the Chan theory grid-screener with trend-following logic.

Architecture:
    1. Consolidation detection — find sideways ranges with shrinking volume
    2. Breakout confirmation — volume surge + price break resistance
    3. MA alignment check — MA5>MA10>MA20, all sloping up
    4. Wave strength scoring — persistence, volume quality, relative strength
    5. Exit strategy — trailing stop based on ATR / MA breakdown
"""
import numpy as np
import pandas as pd


class WaveConfig:
    """Main wave detection parameters."""

    def __init__(self, **kwargs):
        # Consolidation
        self.consolidation_min_days = kwargs.get("consolidation_min_days", 15)
        self.consolidation_max_days = kwargs.get("consolidation_max_days", 60)
        self.consolidation_range_max = kwargs.get("consolidation_range_max", 0.12)
        self.consolidation_vol_shrink = kwargs.get("consolidation_vol_shrink", 0.7)

        # Breakout
        self.breakout_vol_ratio = kwargs.get("breakout_vol_ratio", 1.5)
        self.breakout_body_ratio = kwargs.get("breakout_body_ratio", 0.5)
        self.breakout_close_high = kwargs.get("breakout_close_high", 0.95)

        # Wave confirmation
        self.wave_min_streak = kwargs.get("wave_min_streak", 3)
        self.wave_vol_expand = kwargs.get("wave_vol_expand", 1.2)
        self.ma_periods = kwargs.get("ma_periods", [5, 10, 20, 60])

        # Stop loss
        self.atr_mult_stop = kwargs.get("atr_mult_stop", 2.0)
        self.atr_mult_target = kwargs.get("atr_mult_target", 4.0)
        self.ma_stop_period = kwargs.get("ma_stop_period", 10)


DEFAULT_WAVE_CONFIG = WaveConfig()


# ── Helpers ──────────────────────────────────────

def _rolling_high(series: np.ndarray, window: int) -> np.ndarray:
    """Rolling max over window."""
    result = np.full_like(series, np.nan)
    for i in range(window - 1, len(series)):
        result[i] = np.max(series[i - window + 1:i + 1])
    return result


def _rolling_low(series: np.ndarray, window: int) -> np.ndarray:
    """Rolling min over window."""
    result = np.full_like(series, np.nan)
    for i in range(window - 1, len(series)):
        result[i] = np.min(series[i - window + 1:i + 1])
    return result


def _ma(values: np.ndarray, period: int) -> np.ndarray:
    """Simple moving average."""
    result = np.full_like(values, np.nan)
    for i in range(period - 1, len(values)):
        result[i] = np.mean(values[i - period + 1:i + 1])
    return result


def _atr(df: pd.DataFrame, period: int = 14) -> np.ndarray:
    """Average True Range."""
    high = df["high"].values
    low = df["low"].values
    close = df["close"].values
    tr = np.maximum(high[1:] - low[1:],
                    np.abs(high[1:] - close[:-1]))
    tr = np.insert(tr, 0, high[0] - low[0])  # Pad first element
    atr = np.full_like(tr, np.nan)
    for i in range(period - 1, len(tr)):
        atr[i] = np.mean(tr[i - period + 1:i + 1])
    return atr


# ── Consolidation Detection ─────────────────────

def find_consolidation(
    df: pd.DataFrame,
    config: WaveConfig | None = None,
) -> dict | None:
    """Detect the most recent consolidation zone before breakout.

    A consolidation zone is characterized by:
    - Price range < range_max (tight oscillation)
    - Volume shrinking from beginning to end
    - Duration within [min_days, max_days]

    Returns: {start_idx, end_idx, high, low, vol_ratio, quality}
    """
    cfg = config or DEFAULT_WAVE_CONFIG
    n = len(df)
    if n < cfg.consolidation_min_days + 20:
        return None

    close = df["close"].values
    high = df["high"].values
    low = df["low"].values
    volume = df["volume"].values

    best_zone = None
    best_quality = 0

    # Scan backwards from ~20 bars ago to leave room for breakout
    end_scan = n - 10
    start_scan = max(0, n - cfg.consolidation_max_days - 30)

    for end_idx in range(end_scan, max(cfg.consolidation_min_days, start_scan), -1):
        for length in range(cfg.consolidation_min_days,
                            min(cfg.consolidation_max_days + 1, end_idx)):
            start_idx = end_idx - length

            zone_high = np.max(high[start_idx:end_idx])
            zone_low = np.min(low[start_idx:end_idx])
            if zone_low <= 0:
                continue

            zone_range = (zone_high - zone_low) / zone_low

            if zone_range > cfg.consolidation_range_max:
                continue

            # Volume shrinkage check
            vol_first = np.mean(volume[start_idx:start_idx + 5])
            vol_last = np.mean(volume[end_idx - 5:end_idx])
            if vol_first <= 0:
                continue
            vol_shrink = vol_last / vol_first

            if vol_shrink > cfg.consolidation_vol_shrink:
                continue

            # Quality scoring
            quality = 0
            # Tighter range = better
            quality += max(0, (cfg.consolidation_range_max - zone_range) / cfg.consolidation_range_max) * 40
            # Longer consolidation = better (up to a point)
            quality += min(1.0, length / 30) * 30
            # More volume shrinkage = better
            quality += max(0, (1.0 - vol_shrink)) * 30

            if quality > best_quality:
                best_quality = quality
                best_zone = {
                    "start_idx": start_idx,
                    "end_idx": end_idx,
                    "high": round(float(zone_high), 3),
                    "low": round(float(zone_low), 3),
                    "range_pct": round(float(zone_range) * 100, 2),
                    "days": length,
                    "vol_shrink_ratio": round(float(vol_shrink), 3),
                    "quality": round(float(quality), 1),
                }

    return best_zone


# ── Breakout Detection ──────────────────────────

def detect_breakout(
    df: pd.DataFrame,
    consolidation: dict | None,
    config: WaveConfig | None = None,
) -> dict | None:
    """Detect if price has broken out of the consolidation zone.

    Returns: breakout signal dict or None.
    """
    cfg = config or DEFAULT_WAVE_CONFIG
    n = len(df)
    if consolidation is None:
        return None

    close = df["close"].values
    high = df["high"].values
    low = df["low"].values
    open_p = df["open"].values
    volume = df["volume"].values

    zone_high = consolidation["high"]
    zone_low = consolidation["low"]
    end_idx = consolidation["end_idx"]

    # Scan for breakout after consolidation
    breakout_idx = None
    breakout_strength = 0

    for i in range(end_idx, min(n, end_idx + 20)):
        c = close[i]
        o = open_p[i]
        h = high[i]
        vol = volume[i]
        avg_vol = np.mean(volume[max(0, i - 20):i]) if i > 0 else vol

        # Price must close above zone high
        if c < zone_high * 0.98:
            continue

        # Volume must expand
        if vol < avg_vol * cfg.breakout_vol_ratio:
            continue

        # Candle body quality
        body = abs(c - o) / (h - low[i] + 1e-8)
        if body < cfg.breakout_body_ratio:
            continue

        # Strength scoring
        strength = 0
        vol_ratio = vol / avg_vol if avg_vol > 0 else 1.0
        strength += min(1.0, vol_ratio / 3) * 40
        body_quality = body
        strength += body_quality * 30
        # Close near high = strong
        close_position = (c - low[i]) / (h - low[i] + 1e-8)
        strength += close_position * 30

        if strength > breakout_strength:
            breakout_strength = strength
            breakout_idx = i

    if breakout_idx is None:
        return None

    return {
        "index": breakout_idx,
        "price": round(float(close[breakout_idx]), 2),
        "date": str(df["date"].iloc[breakout_idx]) if "date" in df.columns else "",
        "vol_ratio": round(float(volume[breakout_idx] / np.mean(volume[max(0, breakout_idx - 20):breakout_idx])), 2)
                     if breakout_idx > 0 else 0,
        "body_pct": round(float(abs(close[breakout_idx] - open_p[breakout_idx]) / close[breakout_idx] * 100), 2),
        "strength": round(float(breakout_strength), 1),
    }


# ── MA Alignment ────────────────────────────────

def check_ma_alignment(
    df: pd.DataFrame,
    config: WaveConfig | None = None,
) -> dict:
    """Check if moving averages are in bull alignment (MA5 > MA10 > MA20).

    Also checks if MAs are sloping upward.
    """
    cfg = config or DEFAULT_WAVE_CONFIG
    close = df["close"].values

    result = {}
    mas = {}
    for p in cfg.ma_periods:
        mas[p] = _ma(close, p)

    latest = {p: mas[p][-1] for p in cfg.ma_periods if not np.isnan(mas[p][-1])}

    # Alignment check
    alignment_ok = True
    sorted_periods = sorted(cfg.ma_periods)
    for i in range(len(sorted_periods) - 1):
        shorter = sorted_periods[i]
        longer = sorted_periods[i + 1]
        if shorter in latest and longer in latest:
            if latest[shorter] <= latest[longer]:
                alignment_ok = False
                break

    # Slope check (last 5 days)
    slopes = {}
    for p in cfg.ma_periods:
        if p in mas and len(mas[p]) >= 6:
            recent = mas[p][-6:]
            if not np.any(np.isnan(recent)):
                slopes[p] = (recent[-1] - recent[0]) / (recent[0] + 1e-8)
            else:
                slopes[p] = 0
        else:
            slopes[p] = 0

    slopes_ok = all(s > -0.005 for s in slopes.values())

    # Score
    score = 0
    if alignment_ok:
        score += 50
    if slopes_ok:
        score += 30
    if latest:
        # How far above MAs
        for p in cfg.ma_periods:
            ma_val = latest.get(p)
            if ma_val:
                pct_above = (close[-1] - ma_val) / ma_val * 100
                if 1 < pct_above < 15:
                    score += 5

    result = {
        "alignment_ok": alignment_ok,
        "slopes_ok": slopes_ok,
        "ma_values": {str(p): round(float(v), 2) for p, v in latest.items()},
        "slopes": {str(p): round(float(v), 4) for p, v in slopes.items()},
        "score": min(100, score),
    }
    return result


# ── Wave Strength ────────────────────────────────

def compute_wave_strength(
    df: pd.DataFrame,
    breakout: dict | None,
    ma_result: dict,
    config: WaveConfig | None = None,
) -> dict:
    """Score the quality of the main wave (post-breakout momentum)."""
    cfg = config or DEFAULT_WAVE_CONFIG
    n = len(df)
    close = df["close"].values
    volume = df["volume"].values

    if breakout is None:
        return {"stage": "NONE", "score": 0, "streak": 0, "vol_expand_ratio": 1.0}

    bi = breakout["index"]
    post_data = close[bi + 1:] if bi + 1 < n else np.array([])

    # Streak: consecutive closes above previous day
    streak = 0
    for i in range(bi + 1, n):
        if close[i] > close[i - 1]:
            streak += 1
        else:
            break

    # Volume quality post-breakout
    vol_post = volume[bi + 1:] if bi + 1 < n else np.array([])
    vol_pre = volume[max(0, bi - 20):bi]
    if len(vol_post) >= 3 and len(vol_pre) > 0:
        vol_expand = np.mean(vol_post[:min(5, len(vol_post))]) / np.mean(vol_pre)
    else:
        vol_expand = 1.0

    # Price advance post-breakout
    if len(post_data) >= 3:
        advance = (post_data[-1] - close[bi]) / close[bi] * 100
    else:
        advance = 0

    # Stage classification
    if streak >= 5 and vol_expand > 1.5:
        stage = "ACCELERATING"
    elif streak >= cfg.wave_min_streak and vol_expand > cfg.wave_vol_expand:
        stage = "CONFIRMED"
    elif streak >= 1:
        stage = "EARLY"
    else:
        stage = "PULLBACK"

    # Composite score
    score = 0
    score += min(1.0, streak / 8) * 30
    score += min(1.0, vol_expand / 2.5) * 25
    score += ma_result.get("score", 0) * 0.25
    score += min(1.0, max(0, advance / 15)) * 20

    return {
        "stage": stage,
        "score": round(float(score), 1),
        "streak": streak,
        "vol_expand_ratio": round(float(vol_expand), 2),
        "advance_pct": round(float(advance), 2),
    }


# ── Exit Strategy ────────────────────────────────

def compute_exit_strategy(
    df: pd.DataFrame,
    breakout: dict | None,
    consolidation: dict | None,
    config: WaveConfig | None = None,
) -> dict:
    """Compute stop loss, target, and trailing stop for a main wave position."""
    cfg = config or DEFAULT_WAVE_CONFIG
    close = df["close"].values
    atr_vals = _atr(df, 14)

    if breakout is None:
        return {}

    entry = close[breakout["index"]]
    atr_now = atr_vals[breakout["index"]] if not np.isnan(atr_vals[breakout["index"]]) else entry * 0.03
    zone_low = consolidation["low"] if consolidation else entry * 0.9

    # Stop: use the tighter of (zone_low, ATR-based stop)
    atr_stop = entry - atr_now * cfg.atr_mult_stop
    stop_loss = round(float(max(atr_stop, zone_low * 0.98)), 2)

    # Targets
    target_1 = round(float(entry + atr_now * cfg.atr_mult_target), 2)
    target_2 = round(float(entry + atr_now * 6), 2)

    ma10 = _ma(close, cfg.ma_stop_period)
    trailing_stop_ref = round(float(ma10[-1]), 2) if not np.isnan(ma10[-1]) else stop_loss

    return {
        "entry": round(float(entry), 2),
        "stop_loss": stop_loss,
        "stop_pct": round(float((entry - stop_loss) / entry * 100), 2),
        "target_1": target_1,
        "target_2": target_2,
        "risk_reward_1": round(float((target_1 - entry) / (entry - stop_loss)), 2) if entry > stop_loss else 0,
        "trailing_ma": f"MA{cfg.ma_stop_period}",
        "trailing_ref": trailing_stop_ref,
    }


# ── Relative Strength (Leading Stock proxy) ──────

def relative_strength(
    df: pd.DataFrame,
    index_df: pd.DataFrame | None = None,
    lookback: int = 20,
) -> dict:
    """Compute relative strength vs a benchmark index.

    When sector data is unavailable, this approximates "leading stock" behavior:
    stocks with higher RS are more likely to be leaders.

    Without an index, self-normalizes: high RS = strong recent momentum.
    """
    close = df["close"].values
    if len(close) < lookback + 1:
        return {"rs_score": 50, "vs_ma20": 0}

    ret_5d = (close[-1] - close[-6]) / (close[-6] + 1e-8) * 100 if len(close) >= 6 else 0
    ret_10d = (close[-1] - close[-11]) / (close[-11] + 1e-8) * 100 if len(close) >= 11 else 0
    ret_20d = (close[-1] - close[-21]) / (close[-21] + 1e-8) * 100 if len(close) >= 21 else 0

    vs_ma20 = (close[-1] - np.mean(close[-20:])) / (np.mean(close[-20:]) + 1e-8) * 100

    if index_df is not None:
        idx_close = index_df["close"].values
        idx_ret_20d = (idx_close[-1] - idx_close[-21]) / (idx_close[-21] + 1e-8) * 100 if len(idx_close) >= 21 else 0
        excess = ret_20d - idx_ret_20d
    else:
        excess = ret_20d - 0  # Self-referenced

    rs_score = min(100, max(0, 50 + excess * 2.5 + vs_ma20 * 1.5))

    return {
        "rs_score": round(float(rs_score), 1),
        "ret_5d": round(float(ret_5d), 2),
        "ret_10d": round(float(ret_10d), 2),
        "ret_20d": round(float(ret_20d), 2),
        "vs_ma20": round(float(vs_ma20), 2),
    }


# ── Full Analysis ────────────────────────────────

def analyze(
    df: pd.DataFrame,
    config: WaveConfig | None = None,
    index_df: pd.DataFrame | None = None,
) -> dict:
    """Complete main wave / leading stock analysis.

    Returns: dict with consolidation, breakout, ma_alignment, wave_strength,
             exit_strategy, relative_strength, summary.
    """
    cfg = config or DEFAULT_WAVE_CONFIG

    consolidation = find_consolidation(df, cfg)
    breakout = detect_breakout(df, consolidation, cfg)
    ma_result = check_ma_alignment(df, cfg)
    wave_strength = compute_wave_strength(df, breakout, ma_result, cfg)
    exit_strat = compute_exit_strategy(df, breakout, consolidation, cfg)
    rs = relative_strength(df, index_df)

    # Determine overall status
    if breakout and wave_strength["stage"] in ("CONFIRMED", "ACCELERATING"):
        status = "ACTIVE"
    elif breakout and wave_strength["stage"] == "EARLY":
        status = "WATCH"
    elif breakout and wave_strength["stage"] == "PULLBACK":
        status = "PULLBACK"
    elif consolidation and consolidation.get("quality", 0) > 50:
        status = "BUILDING"  # Building consolidation, potential breakout soon
    else:
        status = "NONE"

    # Composite score (0-100)
    composite = 0
    if breakout:
        composite += breakout.get("strength", 0) * 0.30
        composite += wave_strength["score"] * 0.30
        composite += ma_result.get("score", 0) * 0.20
        composite += rs.get("rs_score", 50) * 0.20

    summary = {
        "status": status,
        "composite_score": round(float(composite), 1),
        "stage": wave_strength.get("stage", "NONE"),
        "breakout_date": breakout.get("date", "") if breakout else "",
        "breakout_price": breakout.get("price", 0) if breakout else 0,
    }

    return {
        "consolidation": consolidation,
        "breakout": breakout,
        "ma_alignment": ma_result,
        "wave_strength": wave_strength,
        "exit_strategy": exit_strat,
        "relative_strength": rs,
        "summary": summary,
    }


def scan_wave_candidates(
    data: dict[str, pd.DataFrame],
    config: WaveConfig | None = None,
    top_k: int = 20,
    min_score: float = 50,
    status_filter: list[str] | None = None,
) -> list[dict]:
    """Scan a universe of stocks for main wave candidates, return ranked list."""
    cfg = config or DEFAULT_WAVE_CONFIG

    results = []
    for code, df in data.items():
        if df is None or len(df) < 120:
            continue
        r = analyze(df, cfg)
        s = r["summary"]

        status_ok = status_filter is None or s["status"] in status_filter
        score_ok = s["composite_score"] >= min_score

        if status_ok and score_ok:
            results.append({
                "code": code,
                "name": str(df["name"].iloc[-1]) if "name" in df.columns else "",
                **r,
            })

    results.sort(key=lambda x: x["summary"]["composite_score"], reverse=True)
    return results[:top_k]
