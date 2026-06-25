"""尾盘选股 — 3-mode end-of-day stock selection.

Mode 1: 尾盘放量直线拉升 (volume surge + price breakout near close)
Mode 2: 尾盘缩量回踩支撑 (volume shrink + pullback to support + recovery)
Mode 3: 全天强势高位横盘 (all-day strong + high-level consolidation)

All approximations from daily OHLCV data. Exit next day at open (T+1 morning).
"""
import numpy as np
from typing import List, Optional
import pandas as pd
from dataclasses import dataclass


@dataclass
class TailMarketConfig:
    # Mode 1: Volume surge breakout
    m1_gain_min: float = 1.5       # Min daily gain %
    m1_gain_max: float = 7.0       # Max daily gain (no chasing limit-up)
    m1_vol_ratio: float = 1.5      # Volume vs 5-day avg
    m1_close_position: float = 0.7  # Close near high (close-low)/(high-low)

    # Mode 2: Volume shrink pullback
    m2_gain_min: float = -2.0      # Max loss allowed
    m2_gain_max: float = 3.0       # Max gain (moderate)
    m2_vol_ratio_max: float = 0.8  # Volume < 80% of 5-day avg
    m2_close_position: float = 0.3  # Close near low (dip buy)

    # Mode 3: Strong consolidation
    m3_gain_min: float = 0.0
    m3_gain_max: float = 6.0
    m3_amplitude_max: float = 3.0  # Max intraday range %
    m3_close_position: float = 0.6  # Close in upper half

    # Filters
    min_price: float = 3.0
    max_price: float = 100.0
    min_volume: float = 500_000
    min_turnover: float = 1.0      # Min turnover rate %
    max_turnover: float = 50.0     # Max turnover rate
    min_market_cap: float = 5.0    # 5B

    # Exit
    exit_mode: str = 'next_open'   # next_open | next_close
    take_profit: float = 0.03      # +3% take profit
    stop_loss: float = -0.03       # -3% stop loss


DEFAULT_CONFIG = TailMarketConfig()


def detect_mode1(df: pd.DataFrame, cfg: Optional[TailMarketConfig] = None) -> Optional[dict]:
    """Mode 1: 尾盘放量直线拉升 — volume surge with price breakout."""
    cfg = cfg or DEFAULT_CONFIG
    n = len(df)
    if n < 30: return None

    close = df['close'].values
    high = df['high'].values
    low = df['low'].values
    volume = df['volume'].values

    latest_close = close[-1]
    latest_high = high[-1]
    latest_low = low[-1]
    latest_vol = volume[-1]

    # Price filters
    if latest_close < cfg.min_price or latest_close > cfg.max_price:
        return None

    # Daily gain
    if n < 2 or close[-2] <= 0: return None
    daily_gain = (latest_close - close[-2]) / close[-2] * 100
    if daily_gain < cfg.m1_gain_min or daily_gain > cfg.m1_gain_max:
        return None

    # Volume surge
    vol_5d = np.mean(volume[max(0, n-6):n-1])
    if vol_5d <= 0: return None
    vol_ratio = latest_vol / vol_5d
    if vol_ratio < cfg.m1_vol_ratio:
        return None

    # Close position within day's range
    day_range = latest_high - latest_low
    if day_range <= 0: return None
    close_pos = (latest_close - latest_low) / day_range
    if close_pos < cfg.m1_close_position:
        return None

    # Turnover check
    turnover = _estimate_turnover(df) if 'amount' in df.columns else 5.0
    if turnover < cfg.min_turnover or turnover > cfg.max_turnover:
        return None

    # Score
    score = 0
    score += min(daily_gain * 10, 30)  # Gain contribution
    score += min(vol_ratio * 15, 30)   # Volume contribution
    score += close_pos * 40             # Close position (strength)

    return {
        'mode': 'M1_breakout',
        'score': round(score, 1),
        'entry_price': round(float(latest_close), 3),
        'daily_gain': round(float(daily_gain), 2),
        'vol_ratio': round(float(vol_ratio), 2),
        'close_pos': round(float(close_pos * 100), 1),
        'turnover': round(float(turnover), 2),
    }


def detect_mode2(df: pd.DataFrame, cfg: Optional[TailMarketConfig] = None) -> Optional[dict]:
    """Mode 2: 尾盘缩量回踩支撑 — volume shrink + pullback + recovery."""
    cfg = cfg or DEFAULT_CONFIG
    n = len(df)
    if n < 30: return None

    close = df['close'].values
    high = df['high'].values
    low = df['low'].values
    volume = df['volume'].values
    open_p = df['open'].values

    latest_close = close[-1]
    latest_low = low[-1]
    latest_high = high[-1]
    latest_vol = volume[-1]
    latest_open = open_p[-1]

    if latest_close < cfg.min_price or latest_close > cfg.max_price:
        return None

    # Daily gain must be moderate
    if n < 2 or close[-2] <= 0: return None
    daily_gain = (latest_close - close[-2]) / close[-2] * 100
    if daily_gain < cfg.m2_gain_min or daily_gain > cfg.m2_gain_max:
        return None

    # Volume must shrink
    vol_5d = np.mean(volume[max(0, n-6):n-1])
    if vol_5d <= 0: return None
    vol_ratio = latest_vol / vol_5d
    if vol_ratio > cfg.m2_vol_ratio_max:
        return None

    # MA5 check (price near MA5 = support zone)
    ma5 = np.mean(close[-5:])
    near_ma5 = abs(latest_close - ma5) / ma5 < 0.03

    # MA5 must be upward
    ma5_prev = np.mean(close[-10:-5]) if n >= 10 else ma5
    ma5_up = ma5 > ma5_prev

    # Low was near support (dipped, then recovered)
    day_range = latest_high - latest_low
    if day_range <= 0: return None
    close_pos = (latest_close - latest_low) / day_range

    # Must have dipped intraday then recovered to upper half
    dipped = (latest_low - latest_open) / latest_open < -0.01
    recovered = close_pos > 0.5

    if not (dipped and recovered):
        return None

    # Turnover
    turnover = _estimate_turnover(df) if 'amount' in df.columns else 3.0
    if turnover < cfg.min_turnover or turnover > cfg.max_turnover:
        return None

    score = 0
    score += (1 - vol_ratio) * 40   # More shrink = better
    score += (20 if near_ma5 else 0)
    score += (20 if ma5_up else 0)
    score += close_pos * 20

    return {
        'mode': 'M2_pullback',
        'score': round(score, 1),
        'entry_price': round(float(latest_close), 3),
        'daily_gain': round(float(daily_gain), 2),
        'vol_ratio': round(float(vol_ratio), 2),
        'close_pos': round(float(close_pos * 100), 1),
        'turnover': round(float(turnover), 2),
        'near_ma5': near_ma5,
        'ma5_up': ma5_up,
    }


def detect_mode3(df: pd.DataFrame, cfg: Optional[TailMarketConfig] = None) -> Optional[dict]:
    """Mode 3: 全天强势高位横盘 — all-day strength + high consolidation."""
    cfg = cfg or DEFAULT_CONFIG
    n = len(df)
    if n < 30: return None

    close = df['close'].values
    high = df['high'].values
    low = df['low'].values
    volume = df['volume'].values
    open_p = df['open'].values

    latest_close = close[-1]
    latest_high = high[-1]
    latest_low = low[-1]
    latest_vol = volume[-1]

    if latest_close < cfg.min_price or latest_close > cfg.max_price:
        return None

    # Daily gain moderate
    if n < 2 or close[-2] <= 0: return None
    daily_gain = (latest_close - close[-2]) / close[-2] * 100
    if daily_gain < cfg.m3_gain_min or daily_gain > cfg.m3_gain_max:
        return None

    # Intraday amplitude must be tight (consolidation)
    day_range = (latest_high - latest_low) / latest_close * 100
    if day_range > cfg.m3_amplitude_max:
        return None

    # Close position in upper half
    close_pos = (latest_close - latest_low) / (latest_high - latest_low) if latest_high > latest_low else 0.5
    if close_pos < cfg.m3_close_position:
        return None

    # Volume not extreme
    vol_5d = np.mean(volume[max(0, n-6):n-1])
    if vol_5d <= 0: return None
    vol_ratio = latest_vol / vol_5d
    if vol_ratio > 3.0 or vol_ratio < 0.3: return None

    # MA7 upward
    ma7 = np.mean(close[-7:])
    ma7_prev = np.mean(close[-14:-7]) if n >= 14 else ma7
    ma7_up = ma7 > ma7_prev

    score = 0
    score += (1 - day_range / 10) * 50  # Tighter = better
    score += close_pos * 30
    score += (20 if ma7_up else 0)

    return {
        'mode': 'M3_consolidation',
        'score': round(score, 1),
        'entry_price': round(float(latest_close), 3),
        'daily_gain': round(float(daily_gain), 2),
        'amplitude': round(float(day_range), 2),
        'close_pos': round(float(close_pos * 100), 1),
    }


def _estimate_turnover(df: pd.DataFrame) -> float:
    """Estimate turnover rate from volume and available data."""
    if 'amount' not in df.columns:
        return 5.0
    # Rough estimate: turnover = amount / market_cap
    # Without real market cap, use a rough proxy
    close = df['close'].values[-1]
    volume = df['volume'].values[-1]
    # Assume float shares ~ 500M as rough avg
    return float(volume / 5e8 * 100)


def scan_all_modes(df: pd.DataFrame, cfg: Optional[TailMarketConfig] = None) -> List[dict]:
    """Scan a stock for all three modes. Returns list of signals found."""
    cfg = cfg or DEFAULT_CONFIG
    signals = []
    for detector in [detect_mode1, detect_mode2, detect_mode3]:
        result = detector(df, cfg)
        if result:
            signals.append(result)
    return signals
