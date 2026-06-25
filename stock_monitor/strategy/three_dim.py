"""三维共振选股法 v8-Final — box breakout + 4D scoring + pullback + pyramid.

Core logic translated from the strategy manual:
  Box detection (35d, 10-35% amplitude, 3 touches)
  Breakout (5 conditions)
  4D scoring (technical 50 + sentiment 20 + sector 15 + market 15)
  Pullback confirmation (1-7d wait)
  Exit (-6% / +18% / 12d)
"""

import numpy as np
from typing import Dict, Optional
import pandas as pd
from dataclasses import dataclass, field


# ═══════════════════════════════════════════════════
# Config
# ═══════════════════════════════════════════════════

@dataclass
class ThreeDimConfig:
    # Box detection
    box_period: int = 35
    box_amp_min: float = 0.10
    box_amp_max: float = 0.35
    box_amp_best_max: float = 0.25  # optimal range 10-25%
    box_min_touches: int = 3

    # Breakout
    breakout_close_above: float = 1.005  # close > box_high * 1.005
    breakout_min_gain: float = 0.03      # daily gain >= 3%
    breakout_vol_ratio: float = 1.0      # vol >= 20d avg
    breakout_ma_ratio: float = 0.995     # MA5 >= MA10 * 0.995
    breakout_bullish: bool = True        # close > open

    # Scoring
    score_pass: float = 52.0

    # Pullback
    pullback_max_days: int = 7
    pullback_ideal_range: float = 0.04   # within ±4% of breakout price
    pullback_box_floor: float = 0.97     # ≥ box_high * 0.97

    # Exit
    stop_loss: float = -0.06
    take_profit: float = 0.18
    max_hold_days: int = 12

    # Position
    max_positions: int = 3
    base_position_pct: float = 0.333     # 1/3 of capital per position
    max_single_pct: float = 0.50
    max_total_pct: float = 0.80

    # Pyramid
    ma_pullback_range: float = 0.02     # within ±2% of MA5/MA10
    ma_pullback_max_loss: float = -0.03 # price not below entry -3%
    pyramid1_ratio: float = 0.40        # 40% of original
    pyramid2_trigger_low: float = 0.10  # gain +10%
    pyramid2_trigger_high: float = 0.15 # gain +15%
    pyramid2_max: float = 0.20          # don't add above +20%
    pyramid2_ratio: float = 0.50        # 50% of original


DEFAULT_CONFIG = ThreeDimConfig()


# ═══════════════════════════════════════════════════
# Box Detection
# ═══════════════════════════════════════════════════

def detect_box(df: pd.DataFrame, cfg: Optional[ThreeDimConfig] = None) -> Optional[dict]:
    """Detect the most recent valid consolidation box.

    Scans the last `box_period` bars for a sideways range with:
      - Amplitude within [amp_min, amp_max]
      - At least `min_touches` touches of high and low bounds
    """
    cfg = cfg or DEFAULT_CONFIG
    n = len(df)
    if n < cfg.box_period + 10:
        return None

    high = df["high"].values[-cfg.box_period:]
    low = df["low"].values[-cfg.box_period:]
    close = df["close"].values[-cfg.box_period:]
    open_p = df["open"].values[-cfg.box_period:]
    # Use the actual index within the full df later

    box_high = np.max(high[:-5])   # exclude last 5 bars (potential breakout zone)
    box_low = np.min(low[:-5])

    if box_low <= 0:
        return None

    box_amp = (box_high - box_low) / box_low
    if box_amp < cfg.box_amp_min or box_amp > cfg.box_amp_max:
        return None

    # Count touches: price within 1.5% of box_high or box_low
    touch_high = 0
    touch_low = 0
    for i in range(cfg.box_period - 5):
        if (high[i] >= box_high * 0.985 or close[i] >= box_high * 0.985):
            touch_high += 1
        if (low[i] <= box_low * 1.015 or close[i] <= box_low * 1.015):
            touch_low += 1

    if touch_high < cfg.box_min_touches or touch_low < cfg.box_min_touches:
        return None

    # Box quality: tighter within 10-25% = best
    if cfg.box_amp_best_max >= box_amp >= cfg.box_amp_min:
        box_quality = "optimal"
        quality_score = 12
    else:
        box_quality = "acceptable"
        quality_score = 8

    return {
        "box_high": round(float(box_high), 3),
        "box_low": round(float(box_low), 3),
        "box_amp": round(float(box_amp * 100), 2),
        "touch_high": touch_high,
        "touch_low": touch_low,
        "box_quality": box_quality,
        "quality_score": quality_score,
        "period_end_idx": len(df) - 1,
    }


# ═══════════════════════════════════════════════════
# Breakout Detection
# ═══════════════════════════════════════════════════

def check_breakout(df: pd.DataFrame, box: dict, cfg: Optional[ThreeDimConfig] = None) -> Optional[dict]:
    """Check if the latest bar confirms a breakout from the box."""
    cfg = cfg or DEFAULT_CONFIG
    n = len(df)

    if n < 25:
        return None

    close = df["close"].values
    open_p = df["open"].values
    high = df["high"].values
    volume = df["volume"].values

    latest_close = close[-1]
    latest_open = open_p[-1]
    latest_high = high[-1]
    box_high = box["box_high"]

    # 1. Close above box high
    if latest_close < box_high * cfg.breakout_close_above:
        return None

    # 2. Daily gain >= 3%
    if n >= 2 and close[-2] > 0:
        daily_gain = (latest_close - close[-2]) / close[-2]
    else:
        return None
    if daily_gain < cfg.breakout_min_gain:
        return None

    # 3. Volume >= 20d avg
    vol_20 = np.mean(volume[-21:-1]) if n >= 21 else np.mean(volume[:-1])
    if vol_20 <= 0:
        return None
    vol_ratio = volume[-1] / vol_20
    if vol_ratio < cfg.breakout_vol_ratio:
        return None

    # 4. MA5 >= MA10 * 0.995
    ma5 = np.mean(close[-5:])
    ma10 = np.mean(close[-10:])
    if ma10 > 0 and ma5 < ma10 * cfg.breakout_ma_ratio:
        return None

    # 5. Bullish candle (close > open)
    if cfg.breakout_bullish and latest_close <= latest_open:
        return None

    # Compute breakout strength
    breakout_strength = (latest_close - box_high) / box_high

    return {
        "breakout_date": str(df["date"].iloc[-1]) if "date" in df.columns else "",
        "breakout_price": round(float(latest_close), 3),
        "breakout_strength": round(float(breakout_strength * 100), 2),
        "daily_gain": round(float(daily_gain * 100), 2),
        "vol_ratio": round(float(vol_ratio), 2),
        "ma5": round(float(ma5), 3),
        "ma10": round(float(ma10), 3),
    }


# ═══════════════════════════════════════════════════
# 4D Scoring
# ═══════════════════════════════════════════════════

def score_technical(box: dict, breakout: dict) -> dict:
    """Technical scoring (0-50)."""
    scores = {}

    # 1. Breakout strength (0-15)
    bs = breakout["breakout_strength"]
    if bs >= 5:
        scores["breakout_force"] = 15
    elif bs >= 3:
        scores["breakout_force"] = 12
    elif bs >= 1:
        scores["breakout_force"] = 8
    else:
        scores["breakout_force"] = 4

    # 2. Volume quality (0-15)
    vr = breakout["vol_ratio"]
    if vr >= 3.0:
        scores["volume_quality"] = 15
    elif vr >= 2.0:
        scores["volume_quality"] = 12
    elif vr >= 1.5:
        scores["volume_quality"] = 10
    elif vr >= 1.0:
        scores["volume_quality"] = 7
    else:
        scores["volume_quality"] = 3

    # 3. Box quality (0-12)
    scores["box_quality"] = box["quality_score"]

    # 4. Gain confirmation (0-8)
    dg = breakout["daily_gain"]
    if dg >= 7:
        scores["gain_confirm"] = 8
    elif dg >= 5:
        scores["gain_confirm"] = 6
    elif dg >= 3:
        scores["gain_confirm"] = 4
    else:
        scores["gain_confirm"] = 2

    total = sum(scores.values())
    return {"sub_scores": scores, "total": total}


def score_sentiment(data: Dict[str, pd.DataFrame] | None = None) -> dict:
    """Sentiment scoring (0-20) — estimated from available data.

    Uses daily return distribution as proxy for market breadth:
      - Stocks with gain > 9.5% = proxy for limit-up count
      - Up/down ratio = market breadth
    """
    scores = {}
    if data is None or len(data) < 50:
        return {"sub_scores": {"limit_up": 4, "breadth": 3, "continuity": 3}, "total": 10}

    up_count = 0
    dn_count = 0
    limit_up_count = 0

    for df in data.values():
        if len(df) < 2:
            continue
        chg = (df["close"].values[-1] - df["close"].values[-2]) / (df["close"].values[-2] + 1e-8)
        if chg >= 0.095:
            limit_up_count += 1
        if chg > 0:
            up_count += 1
        else:
            dn_count += 1

    # 1. Limit-up count (0-8)
    if limit_up_count >= 50:
        scores["limit_up"] = 8
    elif limit_up_count >= 35:
        scores["limit_up"] = 5
    elif limit_up_count >= 20:
        scores["limit_up"] = 3
    else:
        scores["limit_up"] = 1

    # 2. Breadth — up/down ratio as proxy for 连板率 (0-6)
    breadth = up_count / max(dn_count, 1)
    if breadth >= 2.0:
        scores["breadth"] = 6
    elif breadth >= 1.5:
        scores["breadth"] = 4
    elif breadth >= 1.0:
        scores["breadth"] = 3
    else:
        scores["breadth"] = 1

    # 3. Continuity — low breakdown rate proxy (0-6)
    # Use proportion of stocks near their daily high as proxy
    near_high = 0
    for df in data.values():
        if len(df) < 1:
            continue
        if df["close"].values[-1] > df["open"].values[-1]:
            near_high += 1
    continuity_pct = near_high / max(up_count + dn_count, 1) * 100
    if continuity_pct >= 60:
        scores["continuity"] = 6
    elif continuity_pct >= 40:
        scores["continuity"] = 4
    else:
        scores["continuity"] = 2

    total = sum(scores.values())
    return {"sub_scores": scores, "total": min(20, total)}


def score_sector(code: str, data: Dict[str, pd.DataFrame]) -> dict:
    """Sector scoring (0-15) — rank by sector avg return.

    Without real industry data during backtest, use simple ranking:
    all stocks ranked by 5d return, top 10% = 15pts, etc.
    """
    rets = {}
    for c, df in data.items():
        if len(df) >= 6:
            rets[c] = (df["close"].values[-1] - df["close"].values[-6]) / (df["close"].values[-6] + 1e-8)

    if not rets:
        return {"sub_scores": {}, "total": 8}

    # Sort by return, find percentile
    sorted_codes = sorted(rets, key=rets.get, reverse=True)
    n = len(sorted_codes)
    rank = sorted_codes.index(code) + 1 if code in sorted_codes else n // 2
    pct = rank / n * 100

    if pct <= 10:
        score = 15
    elif pct <= 20:
        score = 10
    elif pct <= 30:
        score = 6
    else:
        score = 3

    return {"sub_scores": {"rank_pct": round(pct, 1), "score": score}, "total": score}


def score_market(data: Dict[str, pd.DataFrame] | None = None) -> dict:
    """Market scoring (0-15) — proxy Shanghai Composite vs MA20.

    Without real index data, use median stock position vs MA20 as proxy.
    """
    if data is None or len(data) < 50:
        return {"sub_scores": {}, "total": 10}

    above_ma20 = 0
    total = 0
    ret_5d_vals = []

    for df in data.values():
        if len(df) < 25:
            continue
        close = df["close"].values
        ma20 = np.mean(close[-20:])
        if close[-1] > ma20:
            above_ma20 += 1
        if len(close) >= 6:
            ret_5d_vals.append((close[-1] - close[-6]) / (close[-6] + 1e-8) * 100)
        total += 1

    ma20_ratio = above_ma20 / max(total, 1)
    avg_ret_5d = np.mean(ret_5d_vals) if ret_5d_vals else 0

    # Market status
    if ma20_ratio > 0.5 and avg_ret_5d >= 0:
        score = 15  # Above MA20 + positive 5d
    elif ma20_ratio > 0.4 and avg_ret_5d >= -1:
        score = 10  # Near MA20
    elif ma20_ratio > 0.3:
        score = 5   # Below MA20
    else:
        score = 3

    return {"sub_scores": {"above_ma20_ratio": round(ma20_ratio, 2), "avg_ret_5d": round(float(avg_ret_5d), 2)}, "total": score}


def compute_4d_score(code: str, box: dict, breakout: dict, data: Dict[str, pd.DataFrame]) -> dict:
    """Compute full 4D composite score (0-100)."""
    tech = score_technical(box, breakout)
    sentiment = score_sentiment(data)
    sector = score_sector(code, data)
    market = score_market(data)

    total = tech["total"] + sentiment["total"] + sector["total"] + market["total"]

    return {
        "total": total,
        "pass": total >= DEFAULT_CONFIG.score_pass,
        "technical": tech,
        "sentiment": sentiment,
        "sector": sector,
        "market": market,
    }


# ═══════════════════════════════════════════════════
# Pullback Confirmation
# ═══════════════════════════════════════════════════

def check_pullback(df: pd.DataFrame, breakout_price: float, box_high: float,
                   cfg: Optional[ThreeDimConfig] = None) -> Optional[dict]:
    """Check if price has pulled back to buy zone (within breakout + 1-7 days).

    Returns pullback quality assessment or None if no valid pullback.
    """
    cfg = cfg or DEFAULT_CONFIG

    close = df["close"].values
    high = df["high"].values
    low = df["low"].values
    n = len(close)

    if n < cfg.pullback_max_days + 1:
        return None

    current = close[-1]
    current_low = low[-1]

    # 1. Ideal pullback: within ±4% of breakout price
    if abs(current - breakout_price) / breakout_price <= cfg.pullback_ideal_range:
        quality = "ideal"
        quality_score = 3
    # 2. Box-floor pullback: above box_high * 0.97
    elif current >= box_high * cfg.pullback_floor:
        quality = "box_floor"
        quality_score = 2
    # 3. MA pullback: near MA5 or MA10
    elif n >= 10:
        ma5 = np.mean(close[-5:])
        ma10 = np.mean(close[-10:])
        if abs(current - ma5) / ma5 <= 0.02 or abs(current - ma10) / ma10 <= 0.02:
            quality = "ma_support"
            quality_score = 1
        else:
            return None
    else:
        return None

    return {
        "quality": quality,
        "quality_score": quality_score,
        "current_price": round(float(current), 3),
        "pullback_pct": round(float((current - breakout_price) / breakout_price * 100), 2),
    }


# ═══════════════════════════════════════════════════
# Sentiment-based Position Adjustment
# ═══════════════════════════════════════════════════

def compute_sentiment_adj(data: Dict[str, pd.DataFrame]) -> tuple[float, float]:
    """Compute sentiment index and position multiplier.

    Returns (sentiment_score, position_multiplier).
    """
    if data is None or len(data) < 20:
        return 50.0, 1.0

    # Count metrics
    up_count = 0
    total = 0
    limit_up = 0
    near_high = 0

    for df in data.values():
        if len(df) < 2:
            continue
        chg = (df["close"].values[-1] - df["close"].values[-2]) / (df["close"].values[-2] + 1e-8)
        if chg >= 0.095:
            limit_up += 1
        if chg > 0:
            up_count += 1
        if df["close"].values[-1] > df["open"].values[-1]:
            near_high += 1
        total += 1

    sentiment = 50.0

    # Limit-up count
    if limit_up >= 70:
        sentiment += 30
    elif limit_up >= 50:
        sentiment += 20
    elif limit_up >= 35:
        sentiment += 10

    # Up/down ratio
    dn_count = total - up_count
    breadth = up_count / max(dn_count, 1)
    if breadth > 1.5:
        sentiment += 20
    elif breadth >= 1.0:
        sentiment += 10

    # Near high ratio (proxy for continuity/溢价率)
    continuity = near_high / max(total, 1)
    if continuity > 0.5:
        sentiment += 15

    sentiment = min(100, max(0, sentiment))

    # Position multiplier
    if sentiment >= 75:
        mult = 1.5
    elif sentiment >= 60:
        mult = 1.25
    elif sentiment >= 45:
        mult = 1.0
    elif sentiment >= 30:
        mult = 0.6
    else:
        mult = 0.4

    return sentiment, mult


# ═══════════════════════════════════════════════════
# Main Signal Generator
# ═══════════════════════════════════════════════════

def generate_signal(code: str, df: pd.DataFrame, full_data: Dict[str, pd.DataFrame],
                    cfg: Optional[ThreeDimConfig] = None) -> Optional[dict]:
    """Generate a complete 3D resonance signal for a stock.

    Returns full signal dict or None if conditions not met.
    """
    cfg = cfg or DEFAULT_CONFIG

    if len(df) < cfg.box_period + 20:
        return None

    # Step 1: Box detection
    box = detect_box(df, cfg)
    if box is None:
        return None

    # Step 2: Breakout confirmation
    breakout = check_breakout(df, box, cfg)
    if breakout is None:
        return None

    # Step 3: 4D scoring
    score = compute_4d_score(code, box, breakout, full_data)
    if not score["pass"]:
        return None

    # Step 4: Pullback confirmation (check if in pullback zone now)
    pullback = check_pullback(df, breakout["breakout_price"], box["box_high"], cfg)
    if pullback is None:
        return None

    # Step 5: Sentiment adjustment
    sentiment_score, pos_mult = compute_sentiment_adj(full_data)

    # Determine entry price and stops
    entry_price = pullback["current_price"]
    stop_loss = entry_price * (1 + cfg.stop_loss)
    take_profit = entry_price * (1 + cfg.take_profit)

    return {
        "code": code,
        "name": str(df["name"].iloc[-1]) if "name" in df.columns else "",
        "entry_price": round(float(entry_price), 3),
        "stop_loss": round(float(stop_loss), 3),
        "take_profit": round(float(take_profit), 3),
        "max_hold": cfg.max_hold_days,
        "score": score["total"],
        "score_pass": score["pass"],
        "box": box,
        "breakout": breakout,
        "pullback": pullback,
        "score_detail": score,
        "sentiment": round(sentiment_score, 1),
        "pos_mult": pos_mult,
    }


# ═══════════════════════════════════════════════════
# Pyramid (加仓) Logic
# ═══════════════════════════════════════════════════

def check_pyramid1(df: pd.DataFrame, entry_price: float, cfg: Optional[ThreeDimConfig] = None) -> Optional[dict]:
    """Check level-1 pyramid: MA pullback add.

    Returns {add_ratio, add_price} or None.
    """
    cfg = cfg or DEFAULT_CONFIG
    close = df["close"].values
    n = len(close)

    if n < 10:
        return None

    current = close[-1]
    ma5 = np.mean(close[-5:])
    ma10 = np.mean(close[-10:])

    # Near MA5 or MA10 (±2%)
    near_ma = (abs(current - ma5) / max(ma5, 1e-8) <= cfg.ma_pullback_range or
               abs(current - ma10) / max(ma10, 1e-8) <= cfg.ma_pullback_range)

    if not near_ma:
        return None

    # Not below entry -3%
    if (current - entry_price) / entry_price < cfg.ma_pullback_max_loss:
        return None

    return {"add_ratio": cfg.pyramid1_ratio, "add_price": round(float(current), 3), "type": "ma_pullback"}


def check_pyramid2(df: pd.DataFrame, entry_price: float, cfg: Optional[ThreeDimConfig] = None) -> Optional[dict]:
    """Check level-2 pyramid: trend confirmed add.

    Returns {add_ratio, add_price} or None.
    """
    cfg = cfg or DEFAULT_CONFIG
    close = df["close"].values
    n = len(close)

    if n < 5:
        return None

    current = close[-1]
    gain = (current - entry_price) / entry_price

    # Gain between +10% and +15% (max +20%)
    if gain < cfg.pyramid2_trigger_low or gain > cfg.pyramid2_max:
        return None

    # MA alignment check (bullish)
    ma5 = np.mean(close[-5:])
    ma10 = np.mean(close[-10:])
    if ma5 <= ma10:
        return None

    return {"add_ratio": cfg.pyramid2_ratio, "add_price": round(float(current), 3), "type": "trend_confirm"}
