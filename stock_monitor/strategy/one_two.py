"""一进二 · 评分系统 — multi-factor scoring for 1st-to-2nd board strategy."""
import numpy as np
from typing import Optional
import pandas as pd
from dataclasses import dataclass


@dataclass
class OneTwoConfig:
    # Scoring weights
    w_ma_align: float = 0.15      # 均线多头
    w_volume: float = 0.15         # 量价健康
    w_board_time: float = 0.20     # 封板时间（权重最高）
    w_board_firm: float = 0.15     # 封板坚决度
    w_reverse: float = 0.10        # 逆势
    w_washout: float = 0.10        # 洗盘信号
    w_breakout: float = 0.10       # 缩量突破
    w_leader: float = 0.05         # 板块龙头

    # Position
    position_tier1: float = 0.20   # 极品 (90+)
    position_tier2: float = 0.15   # 优质 (70-89)
    position_tier3: float = 0.10   # 普通 (50-69)

    # Exit
    stop_loss_pct: float = -0.05
    take_profit: float = 0.10
    max_hold: int = 2  # Max 2 days (T+1 to T+2)


DEFAULT_CONFIG = OneTwoConfig()


def score_board_quality(limit_up_info: dict, kline_df: pd.DataFrame,
                        sector_data: Optional[dict] = None,
                        cfg: Optional[OneTwoConfig] = None) -> dict:
    """Score a first-board stock for 1-into-2 potential.

    Args:
        limit_up_info: {code, close, volume, board_time, break_count, mcap, sector, ...}
        kline_df: full daily kline data for this stock
        sector_data: {sector -> limit_up_count} for today

    Returns: {total_score, tier, factors: {...}}
    """
    cfg = cfg or DEFAULT_CONFIG
    close = kline_df['close'].values
    high = kline_df['high'].values
    low = kline_df['low'].values
    open_p = kline_df['open'].values
    volume = kline_df['volume'].values
    n = len(close)

    factors = {}
    score = 40.0  # Base score

    # ── f1: 均线多头排列 (0-10) ──
    ma5 = np.mean(close[-5:])
    ma10 = np.mean(close[-10:])
    ma20 = np.mean(close[-20:])
    if ma5 > ma10 > ma20:
        score += 10
        factors['ma_align'] = 10
    elif ma5 > ma20:
        score += 5
        factors['ma_align'] = 5
    else:
        factors['ma_align'] = 0

    # ── f2: 量价健康 — 涨放量跌缩量 (0-10) ──
    # Check last 5 days: up days avg vol vs down days avg vol
    up_vols = []; dn_vols = []
    for i in range(-6, -1):
        if close[i] > close[i-1]: up_vols.append(volume[i])
        else: dn_vols.append(volume[i])
    if up_vols and dn_vols:
        up_avg = np.mean(up_vols); dn_avg = np.mean(dn_vols)
        if up_avg > dn_avg * 1.2:
            score += 10; factors['vol_health'] = 10
        elif up_avg > dn_avg:
            score += 5; factors['vol_health'] = 5
        else:
            factors['vol_health'] = 0
    else:
        factors['vol_health'] = 5

    # ── f3: 封板时间 (0-10) ──
    board_time = limit_up_info.get('board_time', '140000')
    try:
        minutes = int(board_time[:2]) * 60 + int(board_time[2:4])
        market_open = 9 * 60 + 30  # 570 minutes
        if minutes <= market_open + 30:  # Before 10:00
            score += 10; factors['board_time'] = 10
        elif minutes <= market_open + 90:  # Before 11:00
            score += 10; factors['board_time'] = 10
        elif minutes <= market_open + 180:  # Before 13:00
            score += 5; factors['board_time'] = 5
        else:  # After 14:00 — late, deduct
            score -= 10; factors['board_time'] = -10
    except:
        factors['board_time'] = 5  # Unknown, neutral

    # ── f4: 封板坚决度 (0-10) ──
    break_count = limit_up_info.get('break_count', 0)
    if break_count == 0:
        score += 10; factors['board_firm'] = 10
    elif break_count <= 1:
        score += 10; factors['board_firm'] = 10
    elif break_count <= 2:
        score += 0; factors['board_firm'] = 0
    else:
        score -= 10; factors['board_firm'] = -10

    # ── f5: 板前3日逆势上涨 (0-10) ──
    if n >= 4 and close[-4] > 0:
        ret_3d = (close[-2] - close[-5]) / close[-5] * 100
        # Also check market: simplified — just check if stock went up while market flat
        if ret_3d > 2.0:
            score += 10; factors['reverse'] = 10
        elif ret_3d > 0:
            score += 5; factors['reverse'] = 5
        else:
            factors['reverse'] = 0
    else:
        factors['reverse'] = 0

    # ── f6: 洗盘信号 — 板前长下影线 (0-10) ──
    if n >= 4:
        prev_body = abs(close[-2] - open_p[-2])
        prev_lower = min(close[-2], open_p[-2]) - low[-2]
        if prev_lower > prev_body * 1.5:  # Long lower shadow = washout
            score += 10; factors['washout'] = 10
        else:
            factors['washout'] = 0
    else:
        factors['washout'] = 0

    # ── f7: 缩量整理后突破 (0-10) ──
    if n >= 10:
        vol_5d_ago = np.mean(volume[-8:-3])
        vol_recent = np.mean(volume[-3:])
        if vol_recent < vol_5d_ago * 0.8:
            score += 10; factors['breakout'] = 10
        elif vol_recent < vol_5d_ago:
            score += 5; factors['breakout'] = 5
        else:
            factors['breakout'] = 0
    else:
        factors['breakout'] = 0

    # ── f8: 板块龙头 (0-10) ──
    if sector_data:
        sec = limit_up_info.get('sector', '')
        sector_count = sector_data.get(sec, 0)
        if sector_count >= 5:
            score += 10; factors['leader'] = 10
        elif sector_count >= 3:
            score += 5; factors['leader'] = 5
        else:
            factors['leader'] = 0
    else:
        factors['leader'] = 5  # Unknown, neutral

    # ── Deductions ──
    # High position reversal board
    if n >= 20:
        ret_20d = (close[-1] - close[-21]) / close[-21] * 100
        if ret_20d > 30:  # Already up 30% — high position
            score -= 10; factors['high_pos'] = -10

    # Previous day big drop
    if n >= 3 and close[-3] > 0:
        prev_gain = (close[-2] - close[-3]) / close[-3] * 100
        if prev_gain < -5:
            score -= 10; factors['prev_drop'] = -10

    # Determine tier
    if score >= 90: tier = 'S'
    elif score >= 70: tier = 'A'
    elif score >= 50: tier = 'B'
    else: tier = 'F'

    return {
        'total_score': round(score, 1),
        'tier': tier,
        'factors': factors,
    }


def check_next_day_entry(score_result: dict, next_day_open: float,
                         prev_close: float, next_day_volume: float,
                         cfg: Optional[OneTwoConfig] = None) -> Optional[dict]:
    """Check next-day auction conditions for entry.

    Returns: {entry_price, position_pct, entry_type} or None if skip.
    """
    cfg = cfg or DEFAULT_CONFIG
    tier = score_result['tier']

    if tier == 'F':
        return None

    gap = (next_day_open - prev_close) / prev_close * 100

    # Auction judgment
    if 3 <= gap <= 5:
        entry_type = 'premium'  # Good
    elif 1 <= gap < 3:
        entry_type = 'normal'   # Observe 15 min
    elif gap >= 7:
        return None  # Too high — likely trap
    elif gap < 0:
        return None  # Flat/open down — weak
    else:
        return None

    # Position by tier
    if tier == 'S': pos_pct = cfg.position_tier1
    elif tier == 'A': pos_pct = cfg.position_tier2
    else: pos_pct = cfg.position_tier3

    return {
        'entry_price': round(next_day_open, 3),
        'position_pct': pos_pct,
        'entry_type': entry_type,
        'tier': tier,
    }
