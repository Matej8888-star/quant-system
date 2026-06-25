"""VCP (Volatility Contraction Pattern) — Mark Minervini's supply/demand setup.

Core logic:
  1. Cup: price drops 20-35% from high, forms U-shaped rounded bottom
  2. Handle: 2-6 contractions after cup, each shallower than last (supply exhaustion)
  3. Volume: declining through contractions, expanding on breakout
  4. Breakout: above contraction high with volume surge
"""

import numpy as np
from typing import Optional
import pandas as pd
from dataclasses import dataclass


@dataclass
class VCPConfig:
    # Cup parameters
    cup_drop_min: float = 0.20      # min drop from high (v1.1: backtest-optimized)
    cup_drop_max: float = 0.45      # max drop
    cup_min_bars: int = 30          # min bars to form cup bottom
    cup_max_bars: int = 120         # max bars for cup

    # Handle parameters
    handle_min_bars: int = 10       # min handle bars
    handle_max_bars: int = 50       # max handle bars
    min_contractions: int = 2       # min number of VCP contractions
    max_contractions: int = 6       # max (more = tighter = better)

    # Contraction depth constraints
    contraction_depth_decay: bool = True  # each contraction must be shallower
    min_contraction_depth: float = 0.02  # min 2% pullback (v1.1: relaxed from 3%)
    max_contraction_depth: float = 0.15  # max 15% (first contraction)

    # Volume
    vol_decline_min: float = 0.25   # volume decline >= 25% (v1.1: relaxed from 30%)
    breakout_vol_min: float = 1.0   # breakout vol >= handle avg (v1.1: relaxed from 1.3)

    # Breakout
    breakout_close_min: float = 0.02  # close at least 2% above contraction high
    rsi_floor: float = 30           # RSI at low point should be oversold

    # Filters
    min_price: float = 10.0
    min_avg_volume: float = 1_000_000

    # Entry timing (v1.2: backtest-optimized, T+1 open is best)
    # Options: 'signal_close', 'next_open', 'next_close', 'first_red_day'
    entry_mode: str = 'next_open'

    # Exit strategy (v1.4: corrected partial take-profit, grid-optimized)
    # Sell 1/3 at +t1%, 1/3 at +t2%, last 1/3 with trailing stop
    partial_t1: float = 0.08        # first take-profit (v1.4: 15%->8%, grid-optimized)
    partial_t2: float = 0.25        # second take-profit (v1.4: 30%->25%)
    partial_trail: float = 0.15     # trailing stop (v1.4: 10%->15%, needs to be wide)
    max_hold: int = 35              # max holding days (v1.4: 30->35)

    # Position sizing (v2.0: soft D1-based sizing)
    soft_sizing: bool = True         # Use D1 return to scale position
    soft_sizing_min: float = 0.3     # Min position multiplier (D1 ret very negative)
    soft_sizing_max: float = 2.0     # Max position multiplier (D1 ret very positive)

    # Signal filtering (v2.0: relaxed for higher density)
    min_contractions_filter: int = 1  # Min contractions post-detection
    min_cup_drop_filter: float = 0.15 # Min cup drop post-detection
    min_vol_decline_filter: float = 0.15  # Min vol decline post-detection


DEFAULT_VCP_CONFIG = VCPConfig()


# ── Helpers ──

def _find_peaks(series, min_distance=5):
    """Find local maxima."""
    peaks = []
    n = len(series)
    for i in range(min_distance, n - min_distance):
        if all(series[i] > series[i-j] for j in range(1, min_distance+1)) and \
           all(series[i] > series[i+j] for j in range(1, min_distance+1)):
            peaks.append(i)
    return peaks


def _find_troughs(series, min_distance=5):
    """Find local minima."""
    troughs = []
    n = len(series)
    for i in range(min_distance, n - min_distance):
        if all(series[i] < series[i-j] for j in range(1, min_distance+1)) and \
           all(series[i] < series[i+j] for j in range(1, min_distance+1)):
            troughs.append(i)
    return troughs


def _rsi(close, period=14):
    """Compute RSI."""
    n = len(close)
    if n < period + 1:
        return np.full(n, 50.0)
    delta = np.diff(close)
    gain = np.where(delta > 0, delta, 0)
    loss = np.where(delta < 0, -delta, 0)
    avg_gain = np.zeros(n)
    avg_loss = np.zeros(n)
    avg_gain[period] = np.mean(gain[:period])
    avg_loss[period] = np.mean(loss[:period])
    for i in range(period+1, n):
        avg_gain[i] = (avg_gain[i-1]*13 + gain[i-1]) / 14
        avg_loss[i] = (avg_loss[i-1]*13 + loss[i-1]) / 14
    rs = avg_gain / (avg_loss + 1e-8)
    return 100 - (100 / (1 + rs))


# ── Main Detection ──

def detect_vcp(df: pd.DataFrame, cfg: Optional[VCPConfig] = None) -> Optional[dict]:
    """Detect VCP pattern in a stock's price history.

    Returns dict with pattern details, or None if no pattern found.
    """
    cfg = cfg or DEFAULT_VCP_CONFIG
    n = len(df)
    if n < cfg.cup_min_bars + cfg.handle_min_bars:
        return None

    close = df['close'].values
    high = df['high'].values
    low = df['low'].values
    volume = df['volume'].values

    # Quick price/volume filter
    if close[-1] < cfg.min_price:
        return None
    if np.mean(volume[-50:]) < cfg.min_avg_volume:
        return None

    # ── Step 1: Find cup ──
    # Look for significant high point in the past 30-120 bars
    cup_start = n - cfg.cup_max_bars - cfg.handle_max_bars
    cup_start = max(0, cup_start)
    cup_end = n - cfg.handle_min_bars

    # Find highest point in potential cup formation window
    cup_high_idx = cup_start + np.argmax(high[cup_start:cup_end])
    cup_high_px = high[cup_high_idx]

    # Find lowest point after the high (cup bottom)
    bottom_search_start = cup_high_idx + 5
    bottom_search_end = min(n - cfg.handle_min_bars, cup_high_idx + cfg.cup_max_bars)
    if bottom_search_start >= bottom_search_end:
        return None

    cup_low_idx = bottom_search_start + np.argmin(low[bottom_search_start:bottom_search_end])
    cup_low_px = low[cup_low_idx]

    # Cup drop must be 20-40%
    cup_drop = (cup_high_px - cup_low_px) / cup_high_px
    if cup_drop < cfg.cup_drop_min or cup_drop > cfg.cup_drop_max:
        return None

    # Cup must have rounded bottom (price near low for several bars, not V-shape)
    bottom_zone = low[cup_low_idx:min(cup_low_idx+15, n-1)]
    near_bottom = sum(1 for l in bottom_zone if (l - cup_low_px) / cup_low_px < 0.05)
    if near_bottom < 3:  # Not rounded enough (V-shaped recovery)
        return None

    # Volume should decline during cup
    vol_before_cup = np.mean(volume[max(0,cup_high_idx-20):cup_high_idx+1])
    vol_at_bottom = np.mean(volume[cup_low_idx:min(cup_low_idx+20, n)])
    if vol_at_bottom > vol_before_cup * 0.8:  # Volume didn't shrink enough
        return None

    # ── Step 2: Find handle with contractions ──
    # The handle forms AFTER the right side of the cup rises
    # Search from cup bottom to current for contraction pattern
    handle_start = cup_low_idx + 10  # Allow some recovery
    handle_end = n

    if handle_end - handle_start < cfg.handle_min_bars:
        return None
    if handle_end - handle_start > cfg.handle_max_bars:
        handle_start = handle_end - cfg.handle_max_bars

    handle_high = close[handle_start:handle_end]
    handle_high_px = np.max(handle_high)  # High of handle = near cup high

    # The handle must be BELOW the cup high (retracement)
    if handle_high_px > cup_high_px * 1.02:  # Handle went too high
        return None

    # Find contractions within the handle
    # A contraction = price pulls back, then recovers, each pullback shallower
    handle_close = close[handle_start:handle_end]
    handle_low = low[handle_start:handle_end]

    # Find local troughs in the handle
    troughs = _find_troughs(handle_close, min_distance=3)
    if len(troughs) < cfg.min_contractions:
        return None

    # Get the last N contractions (from the end of handle)
    recent_troughs = []
    for t_idx in troughs[-cfg.max_contractions:]:
        recent_troughs.append({
            'idx': handle_start + t_idx,
            'price': handle_low[t_idx],
            'depth': (np.max(handle_close[max(0,t_idx-10):t_idx+1]) - handle_low[t_idx]) / np.max(handle_close[max(0,t_idx-10):t_idx+1]) * 100
                if t_idx > 0 else 0,
        })

    if len(recent_troughs) < cfg.min_contractions:
        return None

    # Check contraction depth decay (each one shallower than previous)
    contractions = recent_troughs[-cfg.max_contractions:]
    depths = [c['depth'] for c in contractions]

    if cfg.contraction_depth_decay:
        # Check monotonic decrease
        is_decaying = all(depths[i] >= depths[i+1] for i in range(len(depths)-1))
        if not is_decaying:
            return None

    # Check min/max depths
    if any(d < cfg.min_contraction_depth * 100 for d in depths):
        return None

    # ── Step 3: Volume analysis ──
    vol_start = np.mean(volume[handle_start:handle_start+5])
    vol_end = np.mean(volume[handle_end-15:handle_end])
    vol_decline = 1 - (vol_end / max(vol_start, 1))

    if vol_decline < cfg.vol_decline_min:
        return None

    # Volume on latest bar vs handle average
    vol_now = volume[-1]
    vol_handle = np.mean(volume[-30:-1]) if n > 30 else np.mean(volume[:-1])
    vol_ratio = vol_now / vol_handle if vol_handle > 0 else 1.0
    if vol_ratio < cfg.breakout_vol_min:
        return None

    # ── Step 4: Entry signal ──
    # Close must be near the high of the last contraction
    last_contraction_high = np.max(close[max(0, contractions[-1]['idx']-5):contractions[-1]['idx']+1])
    if close[-1] < last_contraction_high * (1 + cfg.breakout_close_min / 100):
        return None

    # RSI check at cup bottom
    rsi_vals = _rsi(close, 14)
    rsi_at_bottom = rsi_vals[cup_low_idx] if cup_low_idx < len(rsi_vals) else 50

    # ── Scoring ──
    score = 0
    # More contractions = better (supply more exhausted)
    score += min(len(contractions), cfg.max_contractions) * 10
    # Deeper volume decline = better
    score += min(vol_decline * 50, 30)
    # Cup near optimal size (25-30% drop)
    if 0.25 <= cup_drop <= 0.30:
        score += 20
    else:
        score += 10
    # RSI oversold at bottom = better
    if rsi_at_bottom < 30:
        score += 20
    elif rsi_at_bottom < 40:
        score += 10

    return {
        'pattern': 'VCP',
        'cup_high': round(float(cup_high_px), 2),
        'cup_low': round(float(cup_low_px), 2),
        'cup_drop': round(float(cup_drop * 100), 1),
        'cup_bars': cup_low_idx - cup_high_idx,
        'contractions': len(contractions),
        'contraction_depths': [round(d, 1) for d in depths],
        'vol_decline': round(float(vol_decline * 100), 1),
        'vol_ratio': round(float(vol_ratio), 2),
        'rsi_bottom': round(float(rsi_at_bottom), 1),
        'score': score,
        'entry_price': round(float(close[-1]), 3),  # Signal bar close (reference)
    }


# ── Entry Timing ──

def get_entry_price(df: pd.DataFrame, signal_idx: int, mode: str = 'next_open') -> Optional[dict]:
    """Determine actual entry price and date based on timing mode.

    Args:
        df: full kline DataFrame
        signal_idx: index of the signal bar in df
        mode: 'signal_close', 'next_open', 'next_close', 'first_red_day'

    Returns: {'entry_idx': int, 'entry_price': float, 'entry_date': str} or None
    """
    n = len(df)
    if signal_idx >= n - 2:
        return None

    close = df['close'].values
    open_p = df['open'].values
    signal_close = close[signal_idx]

    if mode == 'signal_close':
        return {
            'entry_idx': signal_idx,
            'entry_price': round(float(signal_close), 3),
            'entry_date': str(df['date'].iloc[signal_idx]),
        }

    elif mode == 'next_open':
        return {
            'entry_idx': signal_idx + 1,
            'entry_price': round(float(open_p[signal_idx + 1]), 3),
            'entry_date': str(df['date'].iloc[signal_idx + 1]),
        }

    elif mode == 'next_close':
        return {
            'entry_idx': signal_idx + 1,
            'entry_price': round(float(close[signal_idx + 1]), 3),
            'entry_date': str(df['date'].iloc[signal_idx + 1]),
        }

    elif mode == 'first_red_day':
        for j in range(1, 4):
            if signal_idx + j >= n:
                break
            if close[signal_idx + j] < close[signal_idx + j - 1]:
                if close[signal_idx + j] >= signal_close * 0.95:
                    return {
                        'entry_idx': signal_idx + j,
                        'entry_price': round(float(close[signal_idx + j]), 3),
                        'entry_date': str(df['date'].iloc[signal_idx + j]),
                    }
        return None  # No red day within 3 days — signal invalidated

    return None


# ── Exit Strategy (Partial Take-Profit) ──

def simulate_partial_exit(df, entry_idx, entry_px, cfg=None):
    """Simulate partial take-profit exit.

    Returns: total_pnl (as fraction), max_favorable, exit_day, hold_days
    """
    cfg = cfg or DEFAULT_VCP_CONFIG
    n = len(df)
    close = df['close'].values
    high = df['high'].values
    low = df['low'].values

    # Initial stop
    hist = df.iloc[max(0, entry_idx-20):entry_idx+1]
    if len(hist) >= 14:
        h, l, c = hist['high'].values, hist['low'].values, hist['close'].values
        tr = [max(h[i]-l[i], abs(h[i]-c[i-1]), abs(l[i]-c[i-1])) for i in range(1, len(h))]
        atr = np.mean(tr[-14:])
        init_stop = entry_px - atr * 2.5
    else:
        init_stop = entry_px * 0.92

    stop = max(init_stop, entry_px * 0.92)
    highest = entry_px
    sold_t1, sold_t2 = False, False
    pnl_parts = []

    for j in range(1, min(cfg.max_hold+1, n - entry_idx)):
        idx = entry_idx + j
        if high[idx] > highest:
            highest = high[idx]

        if not sold_t1 and high[idx] >= entry_px * (1 + cfg.partial_t1):
            pnl_parts.append(cfg.partial_t1 / 3)
            sold_t1 = True

        if not sold_t2 and high[idx] >= entry_px * (1 + cfg.partial_t2):
            pnl_parts.append(cfg.partial_t2 / 3)
            sold_t2 = True

        trail_stop = highest * (1 - cfg.partial_trail)
        current_stop = max(stop, trail_stop)
        if low[idx] <= current_stop:
            remaining_frac = 1.0 - (1/3 if sold_t1 else 0) - (1/3 if sold_t2 else 0)
            remaining_pnl = (current_stop - entry_px) / entry_px * remaining_frac
            pnl_parts.append(remaining_pnl)
            return sum(pnl_parts), j

    # Time stop
    last_idx = min(entry_idx + cfg.max_hold, n - 1)
    remaining_frac = 1.0 - (1/3 if sold_t1 else 0) - (1/3 if sold_t2 else 0)
    remaining_pnl = (close[last_idx] - entry_px) / entry_px * remaining_frac
    pnl_parts.append(remaining_pnl)
    return sum(pnl_parts), cfg.max_hold


# ── Lightweight VCP Score for Fusion Engine (0-15 pts) ──

def score_vcp_quality(df: pd.DataFrame, cfg: Optional[VCPConfig] = None) -> dict:
    """Fast VCP quality assessment for integration into fusion scorer.

    Returns {score: 0-15, has_vcp: bool, details: dict}
    Designed to be fast enough for full-market scanning.
    """
    cfg = cfg or DEFAULT_VCP_CONFIG
    n = len(df)
    if n < 80:
        return {'score': 0, 'has_vcp': False, 'details': {}}

    close = df['close'].values
    high = df['high'].values
    low = df['low'].values
    volume = df['volume'].values

    score = 0
    details = {}

    # 1. Check for recent cup formation (fast scan)
    lookback = min(120, n - 20)
    recent_high = np.max(high[-lookback:-10])
    recent_low = np.min(low[-lookback:-10])
    if recent_low <= 0:
        return {'score': 0, 'has_vcp': False, 'details': {}}

    cup_drop = (recent_high - recent_low) / recent_high
    if cup_drop < 0.15 or cup_drop > 0.50:
        return {'score': 0, 'has_vcp': False, 'details': {}}

    details['cup_drop'] = round(float(cup_drop * 100), 1)

    # Score cup quality
    if 0.20 <= cup_drop <= 0.35:
        score += 5
    elif 0.15 <= cup_drop <= 0.45:
        score += 3

    # 2. Volume decline check (cup area volume vs recent volume)
    vol_cup = np.mean(volume[-80:-30])
    vol_recent = np.mean(volume[-20:])
    if vol_cup > 0:
        vol_decline = 1 - (vol_recent / vol_cup)
        details['vol_decline'] = round(float(vol_decline * 100), 1)
        if vol_decline >= 0.30:
            score += 4
        elif vol_decline >= 0.20:
            score += 2
        elif vol_decline >= 0.10:
            score += 1

    # 3. Contraction pattern (check recent pullbacks getting shallower)
    recent_lows = []
    for i in range(n-30, n-2):
        if low[i] < low[i-1] and low[i] < low[i+1]:
            recent_lows.append((i, low[i]))

    if len(recent_lows) >= 2:
        # Get last 3 pullback depths
        pullbacks = []
        for idx, px in recent_lows[-3:]:
            prev_high = np.max(high[max(0,idx-10):idx])
            depth = (prev_high - px) / prev_high * 100 if prev_high > 0 else 0
            pullbacks.append(depth)

        details['contraction_count'] = len(pullbacks)
        details['contraction_depths'] = [round(d, 1) for d in pullbacks]

        # Check depth decay (each shallower than previous)
        if len(pullbacks) >= 2:
            is_decaying = all(pullbacks[i] >= pullbacks[i+1] for i in range(len(pullbacks)-1))
            details['depth_decaying'] = is_decaying

            if is_decaying and len(pullbacks) >= 3:
                score += 4
            elif is_decaying and len(pullbacks) >= 2:
                score += 3
            else:
                score += 1
    else:
        details['contraction_count'] = 0

    # 4. Recent price position (near cup recovery high)
    recovery_ratio = (close[-1] - recent_low) / (recent_high - recent_low) if recent_high > recent_low else 0
    details['recovery_ratio'] = round(float(recovery_ratio * 100), 1)
    if 0.60 <= recovery_ratio <= 0.95:
        score += 2  # In the handle zone (recovered but not at peak yet)

    has_vcp = score >= 6
    return {'score': min(15, score), 'has_vcp': has_vcp, 'details': details}
