"""龙回潮 — limit-up pullback recovery strategy.

Core: Stock hits limit-up (dragon), pulls back on shrinking volume (retreat),
finds support, then recovers (return). Grid-optimized v2.0.
"""
import numpy as np
from typing import Optional
import pandas as pd
from dataclasses import dataclass


@dataclass
class RetreatConfig:
    """Retreat (援军战法) configuration."""
    # Limit-up detection
    limit_up_threshold: float = 9.5    # Daily gain >= this = limit-up
    limit_up_lookback: int = 4         # Look back N days for limit-up

    # Pullback conditions
    pullback_max: float = 0.08         # Max pullback from limit-up high
    pullback_min: float = 0.01         # Min pullback (must retrace some)
    vol_shrink: float = 0.6            # Pullback volume < limit-up volume * shrink

    # Support conditions
    support_ma: bool = True            # Must hold above MA5 or MA10
    support_box_top: bool = True        # Must hold above the breakout level

    # Entry signal
    entry_gain_min: float = 0.0        # Entry day must have positive gain
    entry_vol_ratio: float = 1.2       # Entry day vol > recent avg * ratio

    # Exit (v2.0: full grid-optimized — 2-batch 5/12%, trail 12%, 10d)
    stop_loss: float = -0.05
    take_profit_t1: float = 0.05     # First target (sell 50%)
    take_profit_t2: float = 0.12     # Second target (sell 50%) — v2.0: 8%->12%
    trail_pct: float = 0.12          # Trailing stop — v2.0: 10%->12%
    max_hold: int = 10               # Max holding — v2.0: 8->10d

    # Signal filter (v2.0: score filter strongly improves PF)
    min_score_filter: int = 70       # Minimum signal score — v2.0: 50->70


DEFAULT_RETREAT_CONFIG = RetreatConfig()


def has_recent_limit_up(df: pd.DataFrame, cfg: Optional[RetreatConfig] = None) -> Optional[dict]:
    """Check if stock had a limit-up board in recent days."""
    cfg = cfg or DEFAULT_RETREAT_CONFIG
    n = len(df)
    if n < cfg.limit_up_lookback + 2:
        return None

    close = df['close'].values
    open_p = df['open'].values
    high = df['high'].values
    low = df['low'].values
    volume = df['volume'].values

    for i in range(max(0, n - cfg.limit_up_lookback - 1), n):
        if i > 0 and open_p[i] > 0:
            chg = (close[i] - close[i-1]) / close[i-1] * 100
            if chg >= cfg.limit_up_threshold:
                return {
                    'limit_up_idx': i,
                    'limit_up_date': str(df['date'].iloc[i]) if 'date' in df.columns else '',
                    'limit_up_price': round(float(close[i]), 3),
                    'limit_up_high': round(float(high[i]), 3),
                    'limit_up_gain': round(float(chg), 2),
                    'limit_up_vol': int(volume[i]),
                }
    return None


def check_retreat_pullback(df: pd.DataFrame, limit_up: dict,
                            cfg: Optional[RetreatConfig] = None) -> Optional[dict]:
    """Check if stock has pulled back after limit-up with proper volume/price pattern."""
    cfg = cfg or DEFAULT_RETREAT_CONFIG
    n = len(df)
    lu_idx = limit_up['limit_up_idx']
    lu_high = limit_up['limit_up_high']
    lu_close = limit_up['limit_up_price']
    lu_vol = limit_up['limit_up_vol']

    close = df['close'].values
    low = df['low'].values
    high = df['high'].values
    volume = df['volume'].values

    # Check bars after limit-up
    if n - lu_idx < 2:
        return None

    # Find the pullback low
    pb_low_idx = lu_idx + 1
    pb_low_px = low[pb_low_idx]
    for i in range(lu_idx + 1, n):
        if low[i] < pb_low_px:
            pb_low_px = low[i]
            pb_low_idx = i

    # Pullback magnitude
    pullback_pct = (lu_high - pb_low_px) / lu_high
    if pullback_pct < cfg.pullback_min or pullback_pct > cfg.pullback_max:
        return None

    # Volume must shrink during pullback
    pb_vol = np.mean(volume[lu_idx+1:n])
    if pb_vol > lu_vol * cfg.vol_shrink:
        return None

    # Current price must be recovering (above recent low)
    current = close[-1]
    recovery = (current - pb_low_px) / pb_low_px if pb_low_px > 0 else 0
    if recovery < 0.01:  # Must have bounced at least 1%
        return None

    # Support check: near MA5 or MA10
    if cfg.support_ma:
        ma5 = np.mean(close[-5:])
        ma10 = np.mean(close[-10:])
        near_ma = abs(current - ma5) / ma5 < 0.03 or abs(current - ma10) / ma10 < 0.03
        if not near_ma:
            return None

    return {
        'pullback_low': round(float(pb_low_px), 3),
        'pullback_pct': round(float(pullback_pct * 100), 2),
        'pullback_days': pb_low_idx - lu_idx,
        'vol_shrink_ratio': round(float(pb_vol / lu_vol), 2) if lu_vol > 0 else 0,
        'recovery_pct': round(float(recovery * 100), 2),
        'current_price': round(float(current), 3),
        'entry_price': round(float(current), 3),
        'stop_loss': round(float(current * (1 + cfg.stop_loss)), 3),
        'target': round(float(current * (1 + cfg.take_profit_t2)), 3),
    }


def detect_retreat_signal(df: pd.DataFrame, cfg: Optional[RetreatConfig] = None) -> Optional[dict]:
    """Full retreat signal detection."""
    cfg = cfg or DEFAULT_RETREAT_CONFIG

    limit_up = has_recent_limit_up(df, cfg)
    if limit_up is None:
        return None

    pullback = check_retreat_pullback(df, limit_up, cfg)
    if pullback is None:
        return None

    # Score the setup
    score = 0
    # Closer pullback to limit-up high = stronger (less damage)
    if pullback['pullback_pct'] < 4:
        score += 40
    elif pullback['pullback_pct'] < 6:
        score += 25
    else:
        score += 10
    # Better volume shrink = better
    if pullback['vol_shrink_ratio'] < 0.4:
        score += 30
    elif pullback['vol_shrink_ratio'] < 0.6:
        score += 20
    # Shorter pullback = stronger
    if pullback['pullback_days'] <= 2:
        score += 30
    elif pullback['pullback_days'] <= 4:
        score += 20

    return {
        'type': 'retreat',
        'score': score,
        'limit_up': limit_up,
        'pullback': pullback,
        'entry_price': pullback['entry_price'],
        'stop_loss': pullback['stop_loss'],
        'target': pullback['target'],
        'max_hold': cfg.max_hold,
    }
