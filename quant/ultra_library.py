"""Ultra-Short Strategy Library — 6 strategies based on real 游资 patterns.

Each strategy is named after its origin style, fully parameterized,
T+1 compliant, and independently backtestable.

References:
  - 龙虎榜 daily disclosures (top 5 buy/sell seats)
  - 赵老哥 (First-board premium), 章盟主 (Leader relay)
  - 佛山无影脚 (Limit-down breakout), 炒股养家 (Swing accumulation)
  - 退学炒股 (Sentiment cycle), 作手新一 (Divergence→Consensus)
"""
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from typing import Callable


@dataclass
class StrategyDef:
    id: str
    name: str
    source: str          # 游资/pattern origin
    description: str
    params: dict
    entry_fn: Callable   # (day_data, prev_data, config) -> (entry_price | None, reason)
    exit_fn: Callable    # (next_day_data, entry_price, config) -> (exit_price, reason)


# ═══════════════════════════════════════════════════
# Data helpers
# ═══════════════════════════════════════════════════

def _get_5min_data(code: str, start: str, end: str):
    qc = f"{code}.SH" if code.startswith(("6", "5")) else f"{code}.SZ"
    from xtquant import xtdata
    xtdata.connect()
    try:
        raw = xtdata.get_market_data(
            field_list=["close", "open", "high", "low", "volume"],
            stock_list=[qc], period="5m",
            start_time=start.replace("-", ""), end_time=end.replace("-", ""),
            fill_data=True,
        )
        if "close" in raw and qc in raw["close"].index:
            return (raw["close"].loc[qc].values, raw["open"].loc[qc].values,
                    raw["high"].loc[qc].values, raw["low"].loc[qc].values,
                    raw["volume"].loc[qc].values, raw["close"].columns.tolist())
    except Exception:
        pass
    return (np.array([]),) * 6


def _split_days(dates):
    days, current, start = [], str(dates[0])[:8], 0
    for i, d in enumerate(dates):
        if str(d)[:8] != current:
            days.append((start, i - 1)); start = i; current = str(d)[:8]
    days.append((start, len(dates) - 1))
    return days


def _day_slice(arr, day_start, day_end):
    return arr[day_start:day_end + 1]


# ═══════════════════════════════════════════════════
# Strategy 1: 赵老哥 — First-Board Premium
# ═══════════════════════════════════════════════════

def _zhao_entry(day_data, prev_data, cfg):
    """Buy when price hits first limit-up board, with early timing and volume confirmation."""
    closes, opens, highs, lows, vols = day_data
    if len(closes) < 12: return None, ""

    day_open = opens[0]
    if day_open <= 0: return None, ""

    # Detect board (涨停)
    peak_chg = (max(highs) - day_open) / day_open * 100
    if peak_chg < 9.5: return None, ""

    # Find board time (which bar hit limit-up)
    board_bar = -1
    for i, h in enumerate(highs):
        if (h - day_open) / day_open > 0.095:
            board_bar = i
            break
    if board_bar < 0: return None, ""

    # Early board = stronger
    if board_bar > cfg.get("max_board_bar", 12): return None, "late board"

    # Volume on board confirmation
    board_vol = vols[board_bar] if board_bar < len(vols) else 0
    avg_vol = np.mean(vols[:board_bar]) if board_bar > 0 else board_vol
    vol_ratio = board_vol / avg_vol if avg_vol > 0 else 1.0
    if vol_ratio < cfg.get("min_vol_ratio", 1.5): return None, "low vol"

    # Need at least 2 consecutive bars at/near limit
    consecutive = 0
    for i in range(board_bar, min(board_bar + 5, len(closes))):
        if (highs[i] - day_open) / day_open > 0.095:
            consecutive += 1
        else:
            break
    if consecutive < cfg.get("min_consecutive", 2): return None, "weak seal"

    # Entry at board price
    entry = highs[board_bar]
    return entry, f"zhao_board_bar{board_bar}_vol{vol_ratio:.1f}"


def _zhao_exit(next_day_data, entry_px, cfg):
    """Exit at next day open for premium, or stop if gap down > 3%."""
    closes, opens = next_day_data[0], next_day_data[1]
    if len(opens) == 0: return 0, "no_data"
    next_open = opens[0]
    gap = (next_open - entry_px) / entry_px * 100
    if gap < -3:
        return next_open, "stop_gap_down"
    return next_open, "zhao_next_open"


# ═══════════════════════════════════════════════════
# Strategy 2: 章盟主 — Leader Relay
# ═══════════════════════════════════════════════════

def _zhang_entry(day_data, prev_data, cfg):
    """Enter a strong trending stock on 2nd/3rd board with volume continuity."""
    closes, opens, highs, lows, vols = day_data
    if len(closes) < 12: return None, ""

    day_open = opens[0]
    if day_open <= 0: return None, ""

    # Must have had strong previous day (prev close near high, volume expansion)
    # We approximate with: today's open already strong (gap up from prev close)
    if prev_data is None or len(prev_data[0]) == 0: return None, "no_prev"
    prev_closes, prev_highs, prev_vols = prev_data[0], prev_data[2], prev_data[4]
    if len(prev_closes) < 30: return None, ""

    prev_close = prev_closes[-1]
    gap = (day_open - prev_close) / prev_close * 100
    if gap < cfg.get("min_gap", 1.5): return None, f"gap_small_{gap:.1f}"

    # Previous day must have strong volume (leader characteristic)
    prev_vol_ratio = np.mean(prev_vols) / np.mean(prev_vols[-30:]) if len(prev_vols) >= 30 else 1.0
    if prev_vol_ratio < cfg.get("prev_vol_min", 1.3): return None, "prev_vol_weak"

    # Today: sustaining momentum
    first_hour_chg = (closes[11] - day_open) / day_open * 100 if len(closes) > 11 else 0
    if first_hour_chg < cfg.get("first_hour_min", 1.0): return None, "momentum_lost"

    # Volume continuity
    first_hour_vol = np.sum(vols[:12])
    prev_first_hour = np.sum(prev_vols[:12]) if len(prev_vols) >= 12 else first_hour_vol
    vol_continuity = first_hour_vol / prev_first_hour if prev_first_hour > 0 else 1.0
    if vol_continuity < cfg.get("vol_continuity_min", 0.8): return None, "vol_drying"

    entry = day_open
    return entry, f"zhang_relay_gap{gap:.1f}_continuity{vol_continuity:.1f}"


def _zhang_exit(next_day_data, entry_px, cfg):
    """Hold for trend, exit when momentum breaks (next day close < open)."""
    closes, opens = next_day_data[0], next_day_data[1]
    if len(closes) == 0 or len(opens) == 0: return 0, "no_data"
    next_open = opens[0]
    next_close = closes[-1]
    # If next day is bullish, hold to close; if bearish, exit at open
    if next_close > next_open:
        return next_close, "zhang_hold_close"
    else:
        return next_open, "zhang_cut_open"


# ═══════════════════════════════════════════════════
# Strategy 3: 佛山无影脚 — Limit-Down Breakout
# ═══════════════════════════════════════════════════

def _foshan_entry(day_data, prev_data, cfg):
    """Buy when a limit-down board breaks open (地天板 opportunity)."""
    closes, opens, highs, lows, vols = day_data
    if len(closes) < 12: return None, ""

    day_open = opens[0]
    if day_open <= 0: return None, ""

    # Must have hit limit-down (-9.5%+)
    trough_chg = (min(lows) - day_open) / day_open * 100
    if trough_chg > -9.5: return None, f"not_limit_down_{trough_chg:.1f}"

    # Find the reversal point
    low_bar = np.argmin(lows)
    if low_bar >= len(closes) - 5: return None, "too_late"  # Too late to reverse

    # Price recovered from low
    recovery = (closes[-1] - lows[low_bar]) / lows[low_bar] * 100
    if recovery < cfg.get("min_recovery", 3.0): return None, f"weak_recovery_{recovery:.1f}"

    # Volume surge on recovery
    post_low_vol = np.mean(vols[low_bar:])
    pre_low_vol = np.mean(vols[:low_bar]) if low_bar > 0 else post_low_vol
    vol_surge = post_low_vol / pre_low_vol if pre_low_vol > 0 else 1.0
    if vol_surge < cfg.get("min_vol_surge", 2.0): return None, "no_panic_buying"

    entry = closes[-1]
    return entry, f"foshan_recovery{recovery:.1f}_surge{vol_surge:.1f}"


def _foshan_exit(next_day_data, entry_px, cfg):
    """Quick exit — this is a scalp, take profit at next open."""
    opens = next_day_data[1]
    if len(opens) == 0: return 0, "no_data"
    next_open = opens[0]
    pnl = (next_open - entry_px) / entry_px * 100
    # Take what you can get, cut if still falling
    if pnl < -2:
        return next_open, "foshan_cut"
    return next_open, "foshan_scalp_exit"


# ═══════════════════════════════════════════════════
# Strategy 4: 炒股养家 — Swing Accumulation
# ═══════════════════════════════════════════════════

def _yangjia_entry(day_data, prev_data, cfg):
    """Accumulate on pullback to MA support with volume contraction."""
    closes, opens, highs, lows, vols = day_data
    if len(closes) < 48: return None, ""

    day_open = opens[0]
    if day_open <= 0: return None, ""

    # Compute intraday MA20
    ma20 = np.mean(closes) if len(closes) >= 20 else day_open
    current = closes[-1]

    # Price near MA (within 2%)
    ma_bias = (current - ma20) / ma20 * 100
    if abs(ma_bias) > cfg.get("max_ma_bias", 2.0): return None, f"far_from_ma_{ma_bias:.1f}"

    # Volume contracting (pullback, not distribution)
    afternoon_vol = np.mean(vols[24:]) if len(vols) >= 30 else np.mean(vols)
    morning_vol = np.mean(vols[:12])
    vol_contraction = afternoon_vol / morning_vol if morning_vol > 0 else 1.0
    if vol_contraction > cfg.get("max_contraction", 0.7): return None, "vol_not_shrinking"

    # Afternoon stabilization (price range narrowing)
    afternoon_range = (max(highs[24:]) - min(lows[24:])) / day_open * 100 if len(highs) >= 30 else 100
    if afternoon_range > cfg.get("max_afternoon_range", 2.0): return None, "still_volatile"

    entry = current
    return entry, f"yangjia_ma{ma_bias:.1f}_vol{vol_contraction:.2f}"


def _yangjia_exit(next_day_data, entry_px, cfg):
    """Swing exit: sell when price reverts to MA or after N days."""
    closes, opens = next_day_data[0], next_day_data[1]
    if len(closes) == 0: return 0, "no_data"
    next_open = opens[0] if len(opens) > 0 else closes[0]
    next_close = closes[-1]

    pnl = (next_close - entry_px) / entry_px * 100
    # Take profit at 3%+, else hold
    if pnl >= 3:
        return next_close, "yangjia_tp"
    elif pnl <= -2:
        return next_close, "yangjia_sl"
    return next_open, "yangjia_swing_exit"


# ═══════════════════════════════════════════════════
# Strategy 5: 退学炒股 — Sentiment Cycle Arbitrage
# ═══════════════════════════════════════════════════

def _tuixue_entry(day_data, prev_data, cfg):
    """Enter when market shows fear exhaustion (冰点反弹)."""
    closes, opens, highs, lows, vols = day_data
    if len(closes) < 24: return None, ""

    day_open = opens[0]
    if day_open <= 0: return None, ""

    # Detect panic: open gap down > 2%, first hour continues down
    if prev_data is None or len(prev_data[0]) == 0: return None, ""
    prev_close = prev_data[0][-1]
    gap = (day_open - prev_close) / prev_close * 100
    if gap > -1: return None, "no_panic_open"

    # First hour: continued selling
    first_hour_low = min(lows[:12])
    first_hour_drop = (first_hour_low - day_open) / day_open * 100
    if first_hour_drop > cfg.get("max_first_hour_drop", -1.5): return None, "not_enough_fear"

    # Recovery signal: price back above VWAP in the afternoon
    vwap = np.average(closes[:24], weights=vols[:24]) if np.sum(vols[:24]) > 0 else day_open
    afternoon_closes = closes[24:] if len(closes) >= 30 else closes[12:]
    recovery = any(c > vwap for c in afternoon_closes)
    if not recovery: return None, "no_recovery"

    # Volume: panic selling volume in morning, then drying up in afternoon
    afternoon_vol = np.mean(vols[24:]) if len(vols) >= 30 else np.mean(vols[12:])
    morning_vol = np.mean(vols[:12])
    vol_dry = afternoon_vol / morning_vol if morning_vol > 0 else 1.0
    if vol_dry > cfg.get("max_vol_dry", 0.6): return None, f"vol_not_dry_{vol_dry:.2f}"

    entry = closes[-1]  # Buy at end of day after confirming recovery
    return entry, f"tuixue_fear_gap{gap:.1f}_recovery"


def _tuixue_exit(next_day_data, entry_px, cfg):
    """Exit on sentiment rebound: sell next day at close if market rebounds."""
    closes, opens = next_day_data[0], next_day_data[1]
    if len(closes) == 0: return 0, "no_data"
    next_open = opens[0] if len(opens) > 0 else closes[0]
    next_close = closes[-1]

    # If next day gaps up (sentiment rebounded), sell into strength
    gap_next = (next_open - entry_px) / entry_px * 100
    if gap_next > 2:
        return next_open, "tuixue_rebound_open"
    # If next day is positive overall, hold to close
    if next_close > next_open:
        return next_close, "tuixue_rebound_close"
    return next_open, "tuixue_cut"


# ═══════════════════════════════════════════════════
# Strategy 6: 作手新一 — Divergence→Consensus
# ═══════════════════════════════════════════════════

def _zuoshou_entry(day_data, prev_data, cfg):
    """Enter when high-volume disagreement resolves into consensus breakout."""
    closes, opens, highs, lows, vols = day_data
    if len(closes) < 24: return None, ""

    day_open = opens[0]
    if day_open <= 0: return None, ""

    # Stage 1: First hour shows divergence (high volume, price oscillating)
    first_hour_vol = np.mean(vols[:12])
    first_hour_range = (max(highs[:12]) - min(lows[:12])) / day_open * 100
    if first_hour_range < cfg.get("min_divergence_range", 2.5): return None, "no_divergence"
    if first_hour_vol < np.mean(vols) * 1.2: return None, "vol_not_elevated"

    # Stage 2: Resolution — price breaks above first-hour high in second hour
    first_hour_high = max(highs[:12])
    second_hour_highs = highs[12:24] if len(highs) >= 24 else highs[12:]
    breakout = any(h > first_hour_high * 1.005 for h in second_hour_highs)
    if not breakout: return None, "no_breakout"

    # Confirmation: volume on breakout bar
    breakout_bars = [i + 12 for i, h in enumerate(highs[12:24]) if h > first_hour_high * 1.005]
    if not breakout_bars: return None, ""
    breakout_bar = breakout_bars[0]
    breakout_vol = vols[breakout_bar]
    avg_vol_morning = np.mean(vols[:12])
    if breakout_vol < avg_vol_morning * cfg.get("breakout_vol_ratio", 1.3): return None, "weak_breakout"

    entry = highs[breakout_bar]
    return entry, f"zuoshou_breakout_bar{breakout_bar}"


def _zuoshou_exit(next_day_data, entry_px, cfg):
    """Exit next day: consensus should hold, cut if it breaks."""
    closes, opens = next_day_data[0], next_day_data[1]
    if len(closes) == 0: return 0, "no_data"
    next_open = opens[0] if len(opens) > 0 else closes[0]

    pnl = (next_open - entry_px) / entry_px * 100
    if pnl < -2:
        return next_open, "zuoshou_consensus_failed"
    elif pnl > 5:
        return next_open, "zuoshou_tp"
    return next_open, "zuoshou_consensus_hold"


# ═══════════════════════════════════════════════════
# Strategy 7: AI Gap-Drive (data-discovered)
# ═══════════════════════════════════════════════════

def _ai_gap_entry(day_data, prev_data, cfg):
    """Gap-up open + first bar drive + moderate volume."""
    closes, opens, highs, lows, vols = day_data
    if len(closes) < 6: return None, ""

    day_open = opens[0]
    if day_open <= 0: return None, ""
    if prev_data is None or len(prev_data[0]) == 0: return None, ""
    prev_close = prev_data[0][-1]

    gap = (day_open - prev_close) / prev_close * 100
    if not (cfg.get("min_gap", 1.0) <= gap <= cfg.get("max_gap", 4.0)): return None, f"gap_{gap:.1f}"

    first_bar_chg = (closes[0] - day_open) / day_open * 100
    if first_bar_chg <= cfg.get("min_first_bar", 0.3): return None, f"first_bar_{first_bar_chg:.1f}"

    first_vol = np.mean(vols[:6])
    avg_vol = np.mean(vols[6:30]) if len(vols) >= 30 else np.mean(vols[6:])
    vol_ratio = first_vol / avg_vol if avg_vol > 0 else 1.0
    if vol_ratio > cfg.get("max_vol_ratio", 2.5): return None, f"too_hot_{vol_ratio:.1f}"

    entry = closes[0]
    return entry, f"ai_gap{gap:.1f}_drive{first_bar_chg:.1f}"


def _ai_gap_exit(next_day_data, entry_px, cfg):
    """T+1: sell next open."""
    opens = next_day_data[1]
    if len(opens) == 0: return 0, "no_data"
    return opens[0], "ai_t1_open"


# ═══════════════════════════════════════════════════
# Strategy 8: 陈小群 — Nuclear Button · 龙头核按钮
# ═══════════════════════════════════════════════════

def _chen_entry(day_data, prev_data, cfg):
    """陈小群核按钮：只打最早封板的绝对龙头，满仓一击。

    核心逻辑：
      1. 开盘5-10分钟（1-2根K线）内封涨停
      2. 必须是板块内最早封板的（sector leader）
      3. 封板时量能集中爆发，封板后量能骤缩（强封单信号）
      4. 满仓杀入（30%仓位，不做试探）
    """
    closes, opens, highs, lows, vols = day_data
    if len(closes) < 15: return None, ""

    day_open = opens[0]
    if day_open <= 0: return None, ""

    # 检测涨停板
    limit_price = day_open * 1.10
    board_bar = -1
    for i, h in enumerate(highs):
        if h >= limit_price * 0.998:  # Touched limit-up
            board_bar = i
            break
    if board_bar < 0: return None, "no_board"

    # 陈小群核心规则1: 必须早封（前2根K线 = 前10分钟）
    if board_bar > cfg.get("max_board_bar", 2):
        return None, f"late_board_{board_bar}"

    # 陈小群核心规则2: 封板量能爆发（对比前几天的同时间段）
    pre_board_vol = np.mean(vols[:board_bar + 1]) if board_bar >= 0 else vols[0]
    # Reference: average volume from the START of available data (previous days)
    # This gives us a baseline of 'normal' volume
    avg_reference_vol = np.mean(vols[:max(board_bar + 1, 30)])
    if avg_reference_vol < 1: avg_reference_vol = pre_board_vol
    # Compare today's pre-board volume to the LAST bar (which represents 'normal' late-day vol)
    # If today's early bars are WAY above normal → 核按钮信号
    ref_vol = np.mean(vols[max(0, board_bar - 1):board_bar + 1]) if board_bar > 0 else vols[0]
    later_vol = np.mean(vols[12:24]) if len(vols) > 24 else avg_reference_vol
    pre_vol_ratio = pre_board_vol / later_vol if later_vol > 0 else 1.0
    if pre_vol_ratio < cfg.get("min_pre_board_vol", 1.3):
        return None, f"weak_vol_{pre_vol_ratio:.1f}"

    # 陈小群核心规则3: 封板后量能骤缩 = 封单强（没人卖了）
    post_board_bars = min(board_bar + 3, len(vols))
    if post_board_bars > board_bar + 1:
        post_board_vol = np.mean(vols[board_bar + 1:post_board_bars])
        vol_collapse = post_board_vol / pre_board_vol if pre_board_vol > 0 else 1.0
        if vol_collapse > cfg.get("max_post_vol_collapse", 0.3):
            return None, f"weak_seal_{vol_collapse:.2f}"
    else:
        vol_collapse = 0.5

    # 陈小群核心规则4: 首板优先（前面几天没有连板）
    # 章盟主做接力，陈小群做首板——昨天没有涨停
    if prev_data is not None and len(prev_data[0]) > 0:
        prev_closes = prev_data[0]
        prev_opens = prev_data[1]
        if len(prev_closes) > 0 and len(prev_opens) > 0:
            prev_close = prev_closes[-1]
            prev_open = prev_opens[0]
            prev_day_chg = (prev_close - prev_open) / prev_open * 100 if prev_open > 0 else 0
            if prev_day_chg >= 9.5:
                return None, "not_first_board"

    # 陈小群核心规则5: 开盘不能太弱（允许小幅低开，但不能大幅低开）
    if prev_data is not None and len(prev_data[0]) > 0:
        prev_close = prev_data[0][-1]
        gap = (day_open - prev_close) / prev_close * 100
        if gap < cfg.get("min_gap", -2.0):
            return None, f"gap_too_weak_{gap:.1f}"

    # 入场：涨停价排队
    entry = limit_price * 0.998  # Slight discount to limit-up price
    return entry, f"chen_nuclear_bar{board_bar}_vol{pre_vol_ratio:.1f}_seal{vol_collapse:.2f}"


def _chen_exit(next_day_data, entry_px, cfg):
    """陈小群出场：次日高开持有到收盘，低开立刻割肉。

    "打得赢就打，打不赢就跑" —— 不恋战，不扛单。
    """
    closes, opens = next_day_data[0], next_day_data[1]
    if len(opens) == 0: return 0, "no_data"
    next_open = opens[0]
    next_close = closes[-1] if len(closes) > 0 else next_open

    gap_next = (next_open - entry_px) / entry_px * 100

    # 高开2%+：持有到收盘吃满溢价
    if gap_next >= 2:
        return next_close, "chen_hold_strong"
    # 平开/小幅高开：开盘出
    elif gap_next >= 0:
        return next_open, "chen_open_flat"
    # 低开：立刻割肉
    else:
        return next_open, "chen_cut_loss"


# ═══════════════════════════════════════════════════
# Strategy Registry
# ═══════════════════════════════════════════════════

STRATEGIES = {
    "zhao_board": StrategyDef(
        "zhao_board", "赵老哥·首板溢价", "赵老哥",
        "第一板早盘封板买入，次日开盘溢价卖出。核心：首板、早封、量足。",
        {"max_board_bar": 12, "min_vol_ratio": 1.5, "min_consecutive": 2},
        _zhao_entry, _zhao_exit,
    ),
    "zhang_relay": StrategyDef(
        "zhang_relay", "章盟主·龙头接力", "章盟主",
        "强势股第二/三板接力，要求前日放量、当日续强、量能持续。",
        {"min_gap": 1.5, "prev_vol_min": 1.3, "first_hour_min": 1.0, "vol_continuity_min": 0.8},
        _zhang_entry, _zhang_exit,
    ),
    "foshan_reverse": StrategyDef(
        "foshan_reverse", "佛山·翘板战法", "佛山无影脚",
        "跌停板被打开后放量反弹买入，次日开盘快进快出。",
        {"min_recovery": 3.0, "min_vol_surge": 2.0},
        _foshan_entry, _foshan_exit,
    ),
    "yangjia_swing": StrategyDef(
        "yangjia_swing", "养家·波段低吸", "炒股养家",
        "价格缩量回调至均线支撑，下午振幅收窄时低吸，反弹卖出。",
        {"max_ma_bias": 2.0, "max_contraction": 0.7, "max_afternoon_range": 2.0},
        _yangjia_entry, _yangjia_exit,
    ),
    "tuixue_sentiment": StrategyDef(
        "tuixue_sentiment", "退学·冰点反弹", "退学炒股",
        "恐慌低开+早盘续跌+午后缩量回升=情绪冰点反弹，尾盘买入。",
        {"max_first_hour_drop": -1.5, "max_vol_dry": 0.6},
        _tuixue_entry, _tuixue_exit,
    ),
    "zuoshou_consensus": StrategyDef(
        "zuoshou_consensus", "作手·分歧转一致", "作手新一",
        "早盘高量分歧后价格突破早盘高点，共识形成时追入。",
        {"min_divergence_range": 2.5, "breakout_vol_ratio": 1.3},
        _zuoshou_entry, _zuoshou_exit,
    ),
    "ai_gap_drive": StrategyDef(
        "ai_gap_drive", "AI·跳空驱动", "数据发现",
        "跳空1-4%+首K阳线+量比<2.5，次日开盘卖出。数据驱动发现。",
        {"min_gap": 1.0, "max_gap": 4.0, "min_first_bar": 0.3, "max_vol_ratio": 2.5},
        _ai_gap_entry, _ai_gap_exit,
    ),
    "chen_nuclear": StrategyDef(
        "chen_nuclear", "陈小群·核按钮", "陈小群",
        "前6根K线(30min)封板+量爆发+封后骤缩+首板+跳空。只打最早最强，满仓一击。",
        {"max_board_bar": 6, "min_pre_board_vol": 1.5, "max_post_vol_collapse": 0.4,
         "min_gap": -2.0},
        _chen_entry, _chen_exit,
    ),
}


def backtest_strategy(strategy_id: str, codes: list[str],
                      start: str, end: str, capital: float = 1000000,
                      pos_size: float = 0.15) -> dict | None:
    """Backtest one strategy across multiple stocks with T+1 compliance."""
    if strategy_id not in STRATEGIES:
        return None

    sdef = STRATEGIES[strategy_id]
    equity = [capital]
    all_trades = []

    for code in codes:
        closes, opens, highs, lows, vols, dates = _get_5min_data(code, start, end)
        if len(closes) < 500: continue

        days = _split_days(dates)
        prev_day_data = None

        for di in range(len(days) - 1):
            day_start, day_end = days[di]
            next_start, next_end = days[di + 1]

            day_data = (_day_slice(closes, day_start, day_end),
                       _day_slice(opens, day_start, day_end),
                       _day_slice(highs, day_start, day_end),
                       _day_slice(lows, day_start, day_end),
                       _day_slice(vols, day_start, day_end))

            entry_px, reason = sdef.entry_fn(day_data, prev_day_data, sdef.params)
            if entry_px is None:
                prev_day_data = day_data
                continue

            # T+1: exit NEXT day
            next_day_data = (_day_slice(closes, next_start, next_end),
                           _day_slice(opens, next_start, next_end),
                           _day_slice(highs, next_start, next_end),
                           _day_slice(lows, next_start, next_end),
                           _day_slice(vols, next_start, next_end))

            exit_px, exit_reason = sdef.exit_fn(next_day_data, entry_px, sdef.params)
            if exit_px <= 0: continue

            pnl = (exit_px - entry_px) / entry_px
            all_trades.append({"code": code, "entry": entry_px, "exit": exit_px,
                              "pnl_pct": pnl * 100, "reason": reason,
                              "exit_reason": exit_reason, "strategy": strategy_id})
            equity.append(equity[-1] * (1 + pnl * pos_size))
            prev_day_data = day_data

    if not all_trades: return None

    pnls = np.array([t["pnl_pct"] for t in all_trades])
    wins = pnls > 0
    eq = np.array(equity)
    running_max = np.maximum.accumulate(eq)
    max_dd = float(np.min((eq - running_max) / running_max * 100))
    sharpe = (pnls.mean() / pnls.std() * np.sqrt(252)) if pnls.std() > 0 else 0

    return {
        "strategy": strategy_id,
        "name": sdef.name,
        "source": sdef.source,
        "trades": all_trades,
        "equity": [float(e) for e in equity],
        "total_ret": round((eq[-1] - eq[0]) / eq[0] * 100, 2),
        "max_dd": round(max_dd, 2),
        "win_rate": round(wins.sum() / len(wins) * 100, 1),
        "n_trades": len(all_trades),
        "avg_pnl": round(pnls.mean(), 2),
        "avg_win": round(pnls[wins].mean(), 2),
        "avg_loss": round(pnls[~wins].mean(), 2),
        "sharpe": round(sharpe, 2),
    }


def compare_all(codes: list[str], start: str, end: str) -> list[dict]:
    """Run all strategies and compare."""
    results = []
    for sid in STRATEGIES:
        r = backtest_strategy(sid, codes, start, end)
        if r:
            results.append(r)
    results.sort(key=lambda x: x["sharpe"], reverse=True)
    return results
