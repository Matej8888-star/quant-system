"""一进二 v2.0 — 三维否决 + IC加权评分

Module 1: Board data collection
Module 2: 3D veto filter (board quality, pre-board trend, sector ecology)
Module 3: IC-weighted scoring (8 factors, rank-normalized)
Module 5: Auction decision (gap + volume + trend)
Module 6: Stop monitor
Module 7: Market regime filter
"""
import numpy as np
from typing import Optional
import pandas as pd
from dataclasses import dataclass
from collections import defaultdict


@dataclass
class OneTwoV2Config:
    # Veto thresholds
    veto_ma_min: float = 0.0       # MA5 must be > MA20
    veto_vol_min: float = 0.5      # Volume vs 5-day avg
    veto_mcap_lo: float = 15.0     # Min market cap (B)
    veto_mcap_hi: float = 300.0    # Max market cap
    veto_sealed: bool = True       # Must be sealed board

    # IC weights (would be computed from historical data)
    # These are placeholder — real weights from IC analysis
    w_f1: float = 0.18  # Board time rank
    w_f2: float = 0.12  # Break count rank
    w_f3: float = 0.15  # Pre-board strength
    w_f4: float = 0.12  # Volume health
    w_f5: float = 0.12  # MA alignment
    w_f6: float = 0.10  # Sector heat
    w_f7: float = 0.10  # Market cap rank
    w_f8: float = 0.11  # Turnover rank

    # Auction
    auction_gap_min: float = 0.0   # Must gap up
    auction_gap_max: float = 7.0   # Max gap
    auction_vol_min: float = 1.0   # Min auction vol ratio

    # Position
    signal_threshold: float = 0.6  # Min composite signal
    pos_pct_S: float = 0.20
    pos_pct_A: float = 0.15
    pos_pct_B: float = 0.10
    max_positions: int = 2

    # Exit
    stop_hard: float = -0.05
    stop_soft: float = -0.03
    target_t1: float = 0.10
    max_hold: int = 2


DEFAULT = OneTwoV2Config()


# ── Module 2: 3D Veto Filter ──

def veto_filter(lu_info: dict, kline: pd.DataFrame,
                sector_counts: dict, cfg: Optional[OneTwoV2Config] = None) -> tuple[bool, str]:
    """Three-dimensional veto check. Returns (pass, reason)."""
    cfg = cfg or DEFAULT
    close = kline['close'].values
    high = kline['high'].values
    low = kline['low'].values
    volume = kline['volume'].values
    open_p = kline['open'].values
    n = len(close)

    # Dimension 1: Board quality
    if cfg.veto_sealed and high[-1] != close[-1]:
        return False, "Board not sealed"
    vol_5 = np.mean(volume[-6:-1]) if n >= 6 else 0
    if vol_5 > 0 and volume[-1] < vol_5 * cfg.veto_vol_min:
        return False, "Volume too low"

    # Dimension 2: Pre-board trend
    ma5 = np.mean(close[-5:])
    ma20 = np.mean(close[-20:])
    if ma5 < ma20 * (1 + cfg.veto_ma_min):
        return False, "MA5 below MA20"
    # Check no previous-day big drop
    if n >= 3 and close[-3] > 0:
        prev_drop = (close[-2] - close[-3]) / close[-3] * 100
        if prev_drop < -7:
            return False, "Pre-board big drop"

    # Dimension 3: Sector ecology
    sec = lu_info.get('sector', '')
    if sector_counts.get(sec, 0) < 2:
        return False, "Sector too cold (no peer limit-ups)"

    return True, "PASS"


# ── Module 3: IC-Weighted Scoring ──

def compute_factors(lu_info: dict, kline: pd.DataFrame,
                    sector_counts: dict) -> dict:
    """Compute 8 rank-normalized factors for IC-weighted scoring."""
    close = kline['close'].values
    high = kline['high'].values
    low = kline['low'].values
    volume = kline['volume'].values
    open_p = kline['open'].values
    n = len(close)

    factors = {}

    # f1: Board time rank (earlier = better, proxy: close vs high ratio)
    # Sealed boards (close==high) get 1.0, partial get scaled
    if high[-1] > low[-1]:
        factors['f1_board_time'] = (close[-1] - low[-1]) / (high[-1] - low[-1])
    else:
        factors['f1_board_time'] = 0.5

    # f2: Break count (proxy: volume stability — less erratic = fewer breaks)
    vol_cv = np.std(volume[-10:]) / (np.mean(volume[-10:]) + 1)
    factors['f2_stability'] = 1.0 - min(vol_cv, 2.0) / 2.0  # Normalize to 0-1

    # f3: Pre-board 3-day alpha vs flat
    if n >= 5 and close[-5] > 0:
        ret_3d = (close[-2] - close[-5]) / close[-5] * 100
        factors['f3_pre_strength'] = min(max(ret_3d / 10.0, -1.0), 1.0)  # Clip to -1..1, scale by 10%
    else:
        factors['f3_pre_strength'] = 0.0

    # f4: Volume health — ratio of up-day vs down-day volume
    up_v, dn_v = [], []
    for i in range(-6, -1):
        if close[i] > close[i-1]: up_v.append(volume[i])
        else: dn_v.append(volume[i])
    if up_v and dn_v:
        factors['f4_vol_health'] = min(np.mean(up_v) / max(np.mean(dn_v), 1), 3.0) / 3.0
    else:
        factors['f4_vol_health'] = 0.5

    # f5: MA alignment — how far above MA20
    ma5 = np.mean(close[-5:])
    ma20 = np.mean(close[-20:])
    if ma20 > 0:
        factors['f5_ma_align'] = min(max((ma5 - ma20) / ma20 * 10, -1.0), 1.0)
    else:
        factors['f5_ma_align'] = 0.0

    # f6: Sector heat — proportion of limit-ups in sector
    total_lu = sum(sector_counts.values())
    sec_lu = sector_counts.get(lu_info.get('sector', ''), 0)
    factors['f6_sector_heat'] = min(sec_lu / max(total_lu * 0.1, 1), 1.0)

    # f7: Market cap rank (inverse — smaller is better for 1-into-2)
    mcap = lu_info.get('mcap', 100)
    factors['f7_mcap_rank'] = 1.0 - min(mcap / 500.0, 1.0)

    # f8: Turnover (proxy: volume / 20-day avg)
    vol_20 = np.mean(volume[-20:]) if n >= 20 else np.mean(volume)
    if vol_20 > 0:
        turnover_ratio = volume[-1] / vol_20
        factors['f8_turnover'] = min(turnover_ratio / 5.0, 1.0)
    else:
        factors['f8_turnover'] = 0.5

    return factors


def compute_composite(factors: dict, cfg: Optional[OneTwoV2Config] = None) -> float:
    """IC-weighted composite signal."""
    cfg = cfg or DEFAULT
    weights = {
        'f1_board_time': cfg.w_f1,
        'f2_stability': cfg.w_f2,
        'f3_pre_strength': cfg.w_f3,
        'f4_vol_health': cfg.w_f4,
        'f5_ma_align': cfg.w_f5,
        'f6_sector_heat': cfg.w_f6,
        'f7_mcap_rank': cfg.w_f7,
        'f8_turnover': cfg.w_f8,
    }
    composite = sum(factors[k] * weights[k] for k in weights if k in factors)
    return round(composite, 4)


# ── Module 5: Auction Decision ──

def auction_decision(composite: float, gap_pct: float, auction_vol_ratio: float,
                     cfg: Optional[OneTwoV2Config] = None) -> str:
    """Determine entry based on next-day auction."""
    cfg = cfg or DEFAULT
    if composite < cfg.signal_threshold:
        return 'SKIP'
    if gap_pct < cfg.auction_gap_min or gap_pct > cfg.auction_gap_max:
        return 'SKIP'
    if auction_vol_ratio < cfg.auction_vol_min:
        return 'SKIP'
    if gap_pct >= 3:
        return 'GO'
    elif gap_pct >= 1:
        return 'WATCH'
    return 'SKIP'


# ── Module 7: Market Regime ──

def market_regime_filter(index_data: Optional[pd.DataFrame] = None,
                          limit_up_count: int = 0) -> tuple[bool, str]:
    """Check if market conditions favor trading."""
    if index_data is not None:
        close = index_data['close'].values
        ma20 = np.mean(close[-20:])
        if close[-1] < ma20 * 0.97:  # Market below MA20 by >3%
            return False, "Market weak (below MA20)"
    if limit_up_count < 20:  # Too few limit-ups = cold market
        return False, f"Market cold ({limit_up_count} limit-ups)"
    return True, "OK"
