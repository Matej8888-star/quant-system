"""Chan Theory (缠论) structure detection — Layer 2 of the screening pipeline.

Identifies: fractals (分型) → strokes (笔) → pivots (中枢) → buy/sell points (买卖点).
"""
import numpy as np
import pandas as pd


class ChanConfig:
    """Chan theory detection parameters."""

    def __init__(self, **kwargs):
        self.fractal_period = kwargs.get("fractal_period", 3)
        self.min_bi_bars = kwargs.get("min_bi_bars", 5)
        self.min_bi_ratio = kwargs.get("min_bi_ratio", 0.3)
        self.pivot_min_bi = kwargs.get("pivot_min_bi", 3)
        self.pivot_width_min = kwargs.get("pivot_width_min", 0.02)
        self.pivot_width_max = kwargs.get("pivot_width_max", 0.10)
        self.macd_fast = kwargs.get("macd_fast", 12)
        self.macd_slow = kwargs.get("macd_slow", 26)
        self.macd_signal = kwargs.get("macd_signal", 9)
        self.divergence_lookback = kwargs.get("divergence_lookback", 60)


DEFAULT_CHAN_CONFIG = ChanConfig()


# ── Fractals (分型) ──────────────────────────────

def find_fractals(df: pd.DataFrame, period: int = 3) -> tuple[np.ndarray, np.ndarray]:
    """Identify top fractals (顶分型) and bottom fractals (底分型).

    A top fractal: high[i] is the maximum of [i-period, i+period].
    A bottom fractal: low[i] is the minimum of [i-period, i+period].

    Returns: (top_indices, bottom_indices) — 1D boolean arrays.
    """
    n = len(df)
    top = np.zeros(n, dtype=bool)
    bot = np.zeros(n, dtype=bool)
    close = df["close"].values
    high = df["high"].values
    low = df["low"].values

    for i in range(period, n - period):
        window_h = high[i - period:i + period + 1]
        window_l = low[i - period:i + period + 1]

        if high[i] == window_h.max():
            # Verify no equal maxima at edges
            if np.sum(window_h == high[i]) == 1:
                top[i] = True

        if low[i] == window_l.min():
            if np.sum(window_l == low[i]) == 1:
                bot[i] = True

    return top, bot


# ── Strokes / Bi (笔) ────────────────────────────

def build_bi(
    df: pd.DataFrame,
    top: np.ndarray,
    bot: np.ndarray,
    min_bars: int = 5,
    min_ratio: float = 0.3,
) -> list[dict]:
    """Build strokes (笔) from fractals.

    Returns: list of strokes, each = {start_idx, end_idx, start_price, end_price,
             direction (1=up, -1=down), bars, amplitude}.
    """
    # Collect sorted fractal points
    points = []
    for i in range(len(df)):
        if top[i]:
            points.append({"idx": i, "type": "top", "price": df["high"].iloc[i]})
        elif bot[i]:
            points.append({"idx": i, "type": "bot", "price": df["low"].iloc[i]})
    points.sort(key=lambda x: x["idx"])

    if len(points) < 2:
        return []

    # Build alternating sequence
    strokes = []
    prev = points[0]

    for curr in points[1:]:
        # Must alternate: top→bot→top or bot→top→bot
        if curr["type"] == prev["type"]:
            # Keep the more extreme one
            if curr["type"] == "top" and curr["price"] > prev["price"]:
                prev = curr
            elif curr["type"] == "bot" and curr["price"] < prev["price"]:
                prev = curr
            continue

        bars = curr["idx"] - prev["idx"]
        if bars < min_bars:
            continue

        direction = -1 if prev["type"] == "top" else 1
        amp = abs(curr["price"] - prev["price"]) / prev["price"]

        # Merge tiny strokes
        if len(strokes) >= 1 and amp < strokes[-1]["amplitude"] * min_ratio:
            curr_with_prev_price = curr["price"]
            prev_stroke_start = strokes[-1]["start_price"]
            merged_amp = abs(curr_with_prev_price - prev_stroke_start) / prev_stroke_start
            if merged_amp > strokes[-1]["amplitude"] * 0.5:
                continue  # Skip this tiny stroke and retry next

        strokes.append({
            "start_idx": prev["idx"],
            "end_idx": curr["idx"],
            "start_price": prev["price"],
            "end_price": curr["price"],
            "direction": direction,
            "bars": bars,
            "amplitude": round(amp, 4),
        })
        prev = curr

    return strokes


# ── Pivot Zone / 中枢 ────────────────────────────

def find_pivots(
    strokes: list[dict],
    min_bi: int = 3,
    width_min: float = 0.02,
    width_max: float = 0.10,
) -> list[dict]:
    """Identify pivot zones (中枢) from strokes.

    A pivot requires at least `min_bi` consecutive overlapping strokes.

    Returns: list of pivots, each with {zg, zd, width, start_bar, end_bar, bi_count}.
    """
    if len(strokes) < min_bi:
        return []

    pivots = []
    i = 0
    while i < len(strokes) - min_bi + 1:
        window = strokes[i:i + min_bi]

        # Determine overlap
        highs = []
        lows = []
        for s in window:
            highs.append(max(s["start_price"], s["end_price"]))
            lows.append(min(s["start_price"], s["end_price"]))

        zg = min(highs)  # Pivot upper bound
        zd = max(lows)   # Pivot lower bound

        if zd >= zg:
            i += 1
            continue  # No overlap

        width = (zg - zd) / zd
        if width < width_min or width > width_max:
            i += 1
            continue

        # Found a pivot — try to extend it
        end = i + min_bi - 1
        while end + 1 < len(strokes):
            s = strokes[end + 1]
            s_high = max(s["start_price"], s["end_price"])
            s_low = min(s["start_price"], s["end_price"])

            if s_low >= zg or s_high <= zd:
                break  # No overlap with existing pivot
            zg = min(zg, s_high)
            zd = max(zd, s_low)
            end += 1

        width = (zg - zd) / zd if zd > 0 else 0
        pivots.append({
            "zg": round(zg, 4),
            "zd": round(zd, 4),
            "width": round(width, 4),
            "start_bar": strokes[i]["start_idx"],
            "end_bar": strokes[end]["end_idx"],
            "bi_count": end - i + 1,
        })
        i = end + 1

    return pivots


# ── MACD ─────────────────────────────────────────

def compute_macd(
    df: pd.DataFrame,
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute MACD: DIF, DEA, MACD histogram."""
    close = df["close"].values.astype(float)
    ema_fast = _ema(close, fast)
    ema_slow = _ema(close, slow)
    dif = ema_fast - ema_slow
    dea = _ema(dif, signal)
    hist = (dif - dea) * 2
    return dif, dea, hist


def _ema(data: np.ndarray, period: int) -> np.ndarray:
    result = np.full_like(data, np.nan, dtype=float)
    if len(data) < period:
        return result
    result[period - 1] = data[:period].mean()
    alpha = 2 / (period + 1)
    for i in range(period, len(data)):
        result[i] = alpha * data[i] + (1 - alpha) * result[i - 1]
    return result


# ── Divergence / 背驰 ────────────────────────────

def detect_divergence(
    df: pd.DataFrame,
    lookback: int = 60,
) -> dict | None:
    """Detect bottom/top divergence between price and MACD.

    Bottom divergence: price makes new low, MACD histogram makes higher low.
    Top divergence: price makes new high, MACD histogram makes lower high.

    Returns: {type: 'bottom'|'top', strength: 0.0-1.0, price_point, macd_point}
    """
    n = len(df)
    if n < lookback:
        return None

    recent = df.tail(lookback).reset_index(drop=True)
    dif, dea, hist = compute_macd(recent)
    close = recent["close"].values

    # Bottom divergence scan
    half = lookback // 2
    first_low = np.nanmin(close[:half])
    second_low = np.nanmin(close[half:])
    first_hist_low = np.nanmin(hist[:half]) if not np.all(np.isnan(hist[:half])) else 0
    second_hist_low = np.nanmin(hist[half:]) if not np.all(np.isnan(hist[half:])) else 0

    if second_low < first_low * 0.98 and second_hist_low > first_hist_low:
        strength = min(1.0, (second_hist_low - first_hist_low) / abs(first_hist_low + 1e-8))
        return {"type": "bottom", "strength": round(float(strength), 3)}

    # Top divergence scan
    first_high = np.nanmax(close[:half])
    second_high = np.nanmax(close[half:])
    first_hist_high = np.nanmax(hist[:half]) if not np.all(np.isnan(hist[:half])) else 0
    second_hist_high = np.nanmax(hist[half:]) if not np.all(np.isnan(hist[half:])) else 0

    if second_high > first_high * 1.02 and second_hist_high < first_hist_high:
        strength = min(1.0, (first_hist_high - second_hist_high) / abs(first_hist_high + 1e-8))
        return {"type": "top", "strength": round(float(strength), 3)}

    return None


# ── Buy/Sell Point Classification ────────────────

def classify_signal(
    df: pd.DataFrame,
    strokes: list[dict],
    pivots: list[dict],
    divergence: dict | None,
) -> dict:
    """Classify buy/sell signals based on Chan theory.

    Returns: signal dict with type, confidence, entry zone, pivot reference.
    """
    n = len(df)
    close = float(df["close"].iloc[-1])
    recent_close = df["close"].tail(60)

    signal = {
        "type": "NONE",
        "confidence": 0.0,
        "pivot_ref": None,
        "entry_zone": None,
        "reason": "",
    }

    # Find nearest active pivot (most recent one)
    active_pivot = None
    for p in reversed(pivots):
        if p["end_bar"] < n - 60:
            break
        active_pivot = p

    if active_pivot is None and pivots:
        active_pivot = pivots[-1]

    if active_pivot is None:
        return signal

    zg = active_pivot["zg"]
    zd = active_pivot["zd"]
    width = active_pivot["width"]
    signal["pivot_ref"] = {"zg": zg, "zd": zd, "width": width}

    # Volume check
    recent_vol = df["volume"].tail(5).mean()
    avg_vol = df["volume"].tail(60).mean()
    vol_ratio = recent_vol / avg_vol if avg_vol > 0 else 1.0

    # BP3 (第三类买点): price breaks above ZG with volume
    if close > zg:
        was_below = any(recent_close.iloc[:-3] < zg) if len(recent_close) > 3 else False
        if was_below and vol_ratio > 1.2:
            confidence = min(1.0, 0.6 + (vol_ratio - 1.2) * 0.3 + width * 2)
            signal = {
                **signal,
                "type": "BP3",
                "confidence": round(confidence, 3),
                "entry_zone": [round(zg * 0.98, 2), round(zg * 1.02, 2)],
                "reason": f"第三类买点: 放量突破中枢上沿(ZG={zg:.2f})",
            }
        elif close > zg * 1.05:
            signal = {
                **signal,
                "type": "BP3_LATE",
                "confidence": 0.4,
                "entry_zone": [round(zg * 1.00, 2), round(zg * 1.03, 2)],
                "reason": f"BP3延伸: 已远离中枢上沿, 等回调确认",
            }

    # BP2 (第二类买点): price retests ZD area after a rise
    if close >= zd * 0.95 and close <= zg:
        recent_high = float(recent_close.max())
        if recent_high > zg * 1.02:
            confidence = min(1.0, 0.5 + (close - zd) / (zg - zd + 1e-8) * 0.3)
            signal = {
                **signal,
                "type": "BP2",
                "confidence": max(signal["confidence"], round(confidence, 3)),
                "entry_zone": [round(zd, 2), round(zd * 1.03, 2)],
                "reason": f"第二类买点: 回踩中枢, 支撑区({zd:.2f}-{zd*1.03:.2f})",
            }

    # BP1 (第一类买点): price below ZD + bottom divergence
    if close < zd and divergence and divergence.get("type") == "bottom":
        conf = 0.5 + divergence.get("strength", 0.3) * 0.4
        signal = {
            **signal,
            "type": "BP1",
            "confidence": max(signal["confidence"], round(conf, 3)),
            "entry_zone": [round(close * 0.97, 2), round(close * 1.01, 2)],
            "reason": f"第一类买点: 中枢下方+底背驰(强度{divergence.get('strength',0):.2f})",
        }

    return signal


# ── Structure Quality ────────────────────────────

def structure_score(
    df: pd.DataFrame,
    strokes: list[dict],
    pivots: list[dict],
    divergence: dict | None,
) -> dict:
    """Evaluate the quality of the Chan structure (0-100)."""
    scores = {}
    reasons = []

    # 1. Pivot clarity (0-30)
    if pivots:
        best_pivot = min(pivots, key=lambda p: abs(p["width"] - 0.05))
        width = best_pivot["width"]
        if 0.03 <= width <= 0.08:
            scores["pivot_clarity"] = 30
            reasons.append("中枢宽度理想")
        elif 0.02 <= width <= 0.10:
            scores["pivot_clarity"] = 20
        else:
            scores["pivot_clarity"] = 10
            reasons.append("中枢宽度不理想")
    else:
        scores["pivot_clarity"] = 0
        reasons.append("未检测到清晰中枢")

    # 2. Stroke regularity (0-25)
    if len(strokes) >= 5:
        amps = [s["amplitude"] for s in strokes[-5:]]
        amp_ratio = max(amps) / (min(amps) + 1e-8)
        if amp_ratio < 3:
            scores["stroke_regularity"] = 25
        elif amp_ratio < 5:
            scores["stroke_regularity"] = 18
        else:
            scores["stroke_regularity"] = 10
    else:
        scores["stroke_regularity"] = max(5, len(strokes) * 3)
        reasons.append(f"笔数偏少({len(strokes)})")

    # 3. Divergence clarity (0-25)
    if divergence and divergence.get("strength", 0) > 0.3:
        scores["divergence_clarity"] = min(25, int(divergence["strength"] * 30))
        reasons.append(f"背驰信号({divergence['type']}, {divergence['strength']:.2f})")
    else:
        scores["divergence_clarity"] = 0

    # 4. Multi-level consistency (0-20) — approximated via trend alignment
    close = df["close"].values
    if len(close) >= 60:
        ma20 = np.mean(close[-20:])
        ma60 = np.mean(close[-60:])
        current = close[-1]
        if (current > ma20 > ma60) or (current < ma20 < ma60):
            scores["trend_consistency"] = 20
        elif (current > ma20 and ma20 < ma60) or (current < ma20 and ma20 > ma60):
            scores["trend_consistency"] = 8
            reasons.append("多周期方向不一致")
        else:
            scores["trend_consistency"] = 14
    else:
        scores["trend_consistency"] = 10

    total = sum(scores.values())
    return {
        "total": total,
        "breakdown": scores,
        "reasons": reasons,
    }


# ── Full Analysis ────────────────────────────────

def analyze(
    df: pd.DataFrame,
    config: ChanConfig | None = None,
) -> dict:
    """Full Chan theory analysis for a single stock.

    Returns: dict with fractals, strokes, pivots, divergence, signal, structure_score.
    """
    cfg = config or DEFAULT_CHAN_CONFIG

    top, bot = find_fractals(df, period=cfg.fractal_period)
    strokes = build_bi(df, top, bot, min_bars=cfg.min_bi_bars, min_ratio=cfg.min_bi_ratio)
    pivots = find_pivots(strokes, min_bi=cfg.pivot_min_bi,
                         width_min=cfg.pivot_width_min, width_max=cfg.pivot_width_max)
    divergence = detect_divergence(df, lookback=cfg.divergence_lookback)
    signal = classify_signal(df, strokes, pivots, divergence)
    sq = structure_score(df, strokes, pivots, divergence)

    return {
        "fractal_count": int(top.sum() + bot.sum()),
        "stroke_count": len(strokes),
        "pivot_count": len(pivots),
        "strokes": strokes,
        "pivots": pivots,
        "divergence": divergence,
        "signal": signal,
        "structure_quality": sq,
    }
