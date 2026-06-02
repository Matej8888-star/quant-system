"""次日预测策略 — next-day reversal/continuation from daily OHLCV.

Three patterns detectable from daily data with predictive power:
  Pattern 1: 缩量回调 (volume-shrinking pullback) — 2-3 day dip on low vol, buy bounce
  Pattern 2: 跳空回补 (gap fill) — gap down at open, filled during day, closed strong
  Pattern 3: 放量突破回踩 (volume breakout retest) — yesterday breakout, today pullback

All entries at today's close. Exit next day.
"""
import numpy as np
import pandas as pd
from dataclasses import dataclass


@dataclass
class NxDayConfig:
    # P1: Volume-shrinking pullback
    p1_dip_days_min: int = 2
    p1_dip_days_max: int = 4
    p1_dip_total_max: float = -5.0  # Max total dip %
    p1_vol_shrink: float = 0.7      # Today vol < avg * shrink
    p1_recovery: float = 0.0        # Today close > yesterday close (stabilizing)

    # P2: Gap fill
    p2_gap_down_max: float = -1.0   # Open gap down at least 1%
    p2_fill_strength: float = 0.5   # Close in upper half = filled strong
    p2_close_gain: float = -0.5     # Close at most -0.5% (nearly flat or green)

    # P3: Breakout retest
    p3_yesterday_gain_min: float = 3.0  # Yesterday gained >= 3%
    p3_yesterday_vol_ratio: float = 1.3 # Yesterday volume >= 1.3x avg
    p3_today_gain_min: float = -3.0     # Today pullback but not crashed
    p3_today_gain_max: float = 1.0      # Today max +1% (not chasing)
    p3_today_vol_shrink: float = 0.8    # Today volume < yesterday * shrink

    # General filters
    min_price: float = 3.0
    max_price: float = 100.0
    min_market_cap: float = 5.0
    min_ma5_up: bool = False       # Require MA5 upward

    # Exit
    take_profit: float = 0.03
    stop_loss: float = -0.03


DEFAULT_CONFIG = NxDayConfig()


def detect_p1_shrink_pullback(df, cfg=None):
    """缩量回调: multi-day dip on shrinking volume."""
    cfg = cfg or DEFAULT_CONFIG
    n = len(df)
    if n < 20: return None

    close = df['close'].values
    volume = df['volume'].values
    high = df['high'].values
    low = df['low'].values

    today_close = close[-1]
    if today_close < cfg.min_price or today_close > cfg.max_price:
        return None

    # Check dip: last N days progressively lower but not crashing
    dip_start = n - 1 - cfg.p1_dip_days_max
    dip_start = max(0, dip_start)
    dip_closes = close[dip_start:]

    total_dip = (close[-1] - close[-(cfg.p1_dip_days_max+1)]) / close[-(cfg.p1_dip_days_max+1)] * 100 if len(close) > cfg.p1_dip_days_max else 0
    if total_dip > cfg.p1_dip_total_max:
        return None

    # Today volume must shrink
    vol_5d = np.mean(volume[max(0, n-6):n-1])
    if vol_5d <= 0: return None
    if volume[-1] > vol_5d * cfg.p1_vol_shrink:
        return None

    # Today must show stabilization (close >= yesterday close or hammer pattern)
    if n >= 2 and close[-2] > 0:
        daily_gain = (today_close - close[-2]) / close[-2] * 100
        # Hammer: long lower shadow, small body, close near high
        body = abs(today_close - df['open'].values[-1])
        lower_shadow = min(today_close, df['open'].values[-1]) - low[-1]
        upper_shadow = high[-1] - max(today_close, df['open'].values[-1])
        is_hammer = lower_shadow > body * 2 and upper_shadow < body
        stabilized = daily_gain > cfg.p1_recovery or is_hammer
        if not stabilized:
            return None

    # MA5 upward (optional)
    if cfg.min_ma5_up:
        ma5 = np.mean(close[-5:])
        ma5_prev = np.mean(close[-10:-5]) if n >= 10 else ma5
        if ma5 <= ma5_prev:
            return None

    score = 0
    score += (1 - volume[-1] / vol_5d) * 40  # More shrink = better
    score += min(abs(total_dip) * 5, 30)  # More dip = more oversold (up to a point)
    score += (30 if (n >= 2 and daily_gain > 0) else 10)

    return {
        'pattern': 'P1_shrink_pullback',
        'score': round(score, 1),
        'entry_price': round(float(today_close), 3),
        'detail': f"dip={total_dip:.1f}% vol={volume[-1]/vol_5d:.0%}",
    }


def detect_p2_gap_fill(df, cfg=None):
    """跳空回补: gap down, filled during day, closed strong."""
    cfg = cfg or DEFAULT_CONFIG
    n = len(df)
    if n < 10: return None

    open_p = df['open'].values
    close = df['close'].values
    high = df['high'].values
    low = df['low'].values
    volume = df['volume'].values

    today_open = open_p[-1]
    today_close = close[-1]
    today_high = high[-1]

    if today_close < cfg.min_price or today_close > cfg.max_price:
        return None

    if n < 2 or close[-2] <= 0: return None

    # Gap down
    gap = (today_open - close[-2]) / close[-2] * 100
    if gap > cfg.p2_gap_down_max:
        return None

    # Gap fill: close above open, or at least in upper half
    day_range = today_high - low[-1]
    if day_range <= 0: return None
    close_pos = (today_close - low[-1]) / day_range
    if close_pos < cfg.p2_fill_strength:
        return None

    # Close must be near flat or green
    daily_gain = (today_close - close[-2]) / close[-2] * 100
    if daily_gain < cfg.p2_close_gain:
        return None

    score = 0
    score += abs(gap) * 10  # Bigger gap filled = stronger signal
    score += close_pos * 50
    score += max(0, daily_gain * 10)  # Green close bonus

    return {
        'pattern': 'P2_gap_fill',
        'score': round(score, 1),
        'entry_price': round(float(today_close), 3),
        'detail': f"gap={gap:.1f}% fill_pos={close_pos*100:.0f}% gain={daily_gain:.1f}%",
    }


def detect_p3_breakout_retest(df, cfg=None):
    """放量突破回踩: yesterday breakout on volume, today pullback on shrinking vol."""
    cfg = cfg or DEFAULT_CONFIG
    n = len(df)
    if n < 20: return None

    close = df['close'].values
    volume = df['volume'].values
    high = df['high'].values

    today_close = close[-1]
    if today_close < cfg.min_price or today_close > cfg.max_price:
        return None

    if n < 3: return None

    # Yesterday was a breakout
    yesterday_gain = (close[-2] - close[-3]) / close[-3] * 100 if close[-3] > 0 else 0
    if yesterday_gain < cfg.p3_yesterday_gain_min:
        return None

    yesterday_vol = volume[-2]
    vol_20 = np.mean(volume[max(0, n-21):n-2])
    if vol_20 <= 0: return None
    if yesterday_vol < vol_20 * cfg.p3_yesterday_vol_ratio:
        return None

    # Today is a pullback
    today_gain = (today_close - close[-2]) / close[-2] * 100 if close[-2] > 0 else 0
    if today_gain < cfg.p3_today_gain_min or today_gain > cfg.p3_today_gain_max:
        return None

    # Today volume must shrink vs yesterday
    if volume[-1] > yesterday_vol * cfg.p3_today_vol_shrink:
        return None

    # Today close near high (pullback being bought)
    day_range = high[-1] - df['low'].values[-1]
    if day_range <= 0: return None
    close_pos = (today_close - df['low'].values[-1]) / day_range

    score = 0
    score += yesterday_gain * 8  # Stronger breakout = better
    score += (1 - volume[-1] / yesterday_vol) * 30  # More shrink = better
    score += close_pos * 30  # Close position

    return {
        'pattern': 'P3_breakout_retest',
        'score': round(score, 1),
        'entry_price': round(float(today_close), 3),
        'detail': f"yday_gain={yesterday_gain:.1f}% today_gain={today_gain:.1f}% vol_shrink={volume[-1]/yesterday_vol:.0%}",
    }
