"""Retreat Line (撤军线) module — the core of 援军战法.

Three-tier dynamic support line management:
    L1 — Hard bottom (20-day low × (1 - buffer))
         Used for initial entry. Never moves down.

    L2 — Moving support (tracks higher lows post-rebound)
         Activates after price rebounds 5%+ from L1.
         Moves UP only when a new higher low forms.

    L3 — Capital protection (entry_price × 1.005 or max(L3, L2))
         Activates when float profit ≥ 3%.
         Ensures the trade at minimum breaks even.

Entry zones, risk/reward validation, and stop-loss signals
are all derived from the active 撤军线 level.
"""
import numpy as np
import pandas as pd


class RetreatConfig:
    """撤军线 calculation parameters — all from the 狙盘手 document."""

    def __init__(self, **kwargs):
        # L1 parameters
        self.l1_window = kwargs.get("l1_window", 20)
        self.l1_buffer = kwargs.get("l1_buffer", 0.008)  # 0.8%

        # L2 parameters
        self.l2_rebound_threshold = kwargs.get("l2_rebound_threshold", 0.05)  # 5%
        self.l2_new_low_ratio = kwargs.get("l2_new_low_ratio", 1.02)  # 2% improvement

        # L3 parameters
        self.l3_profit_trigger = kwargs.get("l3_profit_trigger", 0.03)  # 3% float profit
        self.l3_safety_margin = kwargs.get("l3_safety_margin", 1.005)  # entry × 1.005

        # Entry rules
        self.entry_zone_min = kwargs.get("entry_zone_min", 0.0)   # 0% above line
        self.entry_zone_max = kwargs.get("entry_zone_max", 0.02)  # 2% above line
        self.min_rr_ratio = kwargs.get("min_rr_ratio", 2.0)       # Risk/reward ≥ 2.0
        self.target_pct = kwargs.get("target_pct", 0.08)          # Fixed target 8% above entry

        # Confirmation
        self.no_new_low_days = kwargs.get("no_new_low_days", 3)   # Must not make new low for N days
        self.vol_shrink_range = kwargs.get("vol_shrink_range", (0.5, 0.8))  # Volume 50-80% of MA20

        # Stop / time
        self.max_hold_days = kwargs.get("max_hold_days", 7)
        self.stop_buffer = kwargs.get("stop_buffer", 0.03)  # 3% confirmation of breakdown
        self.cooling_period = kwargs.get("cooling_period", 5)  # Days banned after stop


DEFAULT_RETREAT_CONFIG = RetreatConfig()


# ── L1: Hard Bottom ──────────────────────────────

def compute_l1(
    df: pd.DataFrame,
    end_idx: int,
    config: RetreatConfig | None = None,
) -> dict:
    """Compute L1 撤军线: min(20-day low) × (1 - buffer).

    end_idx should point to the end of the lianban streak (break day).
    """
    cfg = config or DEFAULT_RETREAT_CONFIG
    n = len(df)
    start = max(0, end_idx - cfg.l1_window + 1)
    window = slice(start, end_idx + 1)

    low = df["low"].values[window]
    l1 = float(np.min(low)) * (1 - cfg.l1_buffer)

    # Check if price is no longer making new lows
    post_lows = df["low"].values[end_idx + 1:end_idx + cfg.no_new_low_days + 1]
    no_new_low = all(pl > l1 for pl in post_lows) if len(post_lows) >= cfg.no_new_low_days else False

    # Check price proximity to L1
    current_close = float(df["close"].values[-1])
    proximity = (current_close - l1) / l1  # How far above L1

    return {
        "l1": round(l1, 3),
        "window_start": start,
        "window_end": end_idx,
        "no_new_low_days": int(no_new_low),
        "price_proximity": round(float(proximity), 4),
        "l1_valid": no_new_low and 0 <= proximity <= 0.03,
    }


# ── L2: Moving Support ───────────────────────────

def compute_l2(
    df: pd.DataFrame,
    l1_result: dict,
    break_idx: int,
    config: RetreatConfig | None = None,
) -> dict | None:
    """Compute L2 移动撤军线: tracks higher lows after a 5%+ rebound from L1.

    Returns None if L2 hasn't been triggered yet.
    """
    cfg = config or DEFAULT_RETREAT_CONFIG
    l1 = l1_result["l1"]
    close = df["close"].values
    low_post = df["low"].values[break_idx + 1:]
    n_post = len(low_post)
    if n_post < 5:
        return None

    # Check if price rebounded 5%+ from L1
    max_post = np.max(close[break_idx + 1:])
    rebound = (max_post - l1) / l1

    if rebound < cfg.l2_rebound_threshold:
        return None  # L2 not triggered yet

    # Find the most recent low AFTER the rebound high
    max_idx_local = int(np.argmax(close[break_idx + 1:])) + break_idx + 1
    if max_idx_local >= len(df) - 3:
        return None

    post_rebound_low = float(np.min(df["low"].values[max_idx_local + 1:]))

    # Only activate L2 if the new low is visibly higher than L1
    if post_rebound_low > l1 * cfg.l2_new_low_ratio:
        l2 = post_rebound_low * (1 - cfg.l1_buffer)
        return {
            "l2": round(l2, 3),
            "rebound_pct": round(float(rebound) * 100, 1),
            "new_low": round(post_rebound_low, 2),
            "activated": True,
        }

    return {"l2": l1, "rebound_pct": round(float(rebound) * 100, 1), "activated": False}


# ── L3: Capital Protection ───────────────────────

def compute_l3(
    entry_price: float,
    l2_result: dict | None,
    float_profit_pct: float,
    config: RetreatConfig | None = None,
) -> dict:
    """Compute L3 保本撤军线: activates when float profit ≥ 3%.

    L3 = max(entry × 1.005, current L2)
    Once L3 activates, the trade SHOULD NOT lose money.
    """
    cfg = config or DEFAULT_RETREAT_CONFIG
    active = float_profit_pct >= cfg.l3_profit_trigger * 100

    current_l2 = l2_result.get("l2") if l2_result and l2_result.get("activated") else 0
    l3 = max(entry_price * cfg.l3_safety_margin, current_l2)

    return {
        "l3": round(l3, 3),
        "activated": active,
        "entry_breakeven": round(entry_price * cfg.l3_safety_margin, 3),
        "above_entry": round(l3 > entry_price, 3),
    }


# ── Entry Signal ─────────────────────────────────

def compute_entry_signal(
    df: pd.DataFrame,
    retreat_line: float,
    break_info: dict | None,
    config: RetreatConfig | None = None,
) -> dict:
    """Generate entry signal for 援军战法.

    Required conditions (from document):
    1. Price in entry zone (0-2% above 撤军线)
    2. No new low for ≥ 3 days
    3. Volume shrunk to 50-80% of 5-day MA
    4. Risk/reward ≥ 2.0
    5. Has stop-loss K-line pattern (hammer / doji / small yang)
    """
    cfg = config or DEFAULT_RETREAT_CONFIG
    n = len(df)
    close = df["close"].values
    high = df["high"].values
    low = df["low"].values
    open_p = df["open"].values
    volume = df["volume"].values

    current = float(close[-1])
    prev = float(close[-2]) if n > 1 else current

    # 1. Proximity check
    proximity = (current - retreat_line) / retreat_line
    in_entry_zone = cfg.entry_zone_min <= proximity <= cfg.entry_zone_max

    # 2. No new low check
    recent_lows = low[-cfg.no_new_low_days:]
    min_recent = float(np.min(recent_lows))
    no_new_low = min_recent > retreat_line

    # 3. Volume shrinkage
    vol_ma5 = np.mean(volume[-6:-1]) if n > 5 else np.mean(volume[-5:])
    vol_ratio = volume[-1] / vol_ma5 if vol_ma5 > 0 else 1.0
    vol_shrunk = cfg.vol_shrink_range[0] <= vol_ratio <= cfg.vol_shrink_range[1]

    # 4. Risk/reward — use configurable fixed target, not distant limit-up peak
    target = current * (1 + cfg.target_pct)
    rr = (target - current) / max(current - retreat_line, 0.001)

    # 5. K-line pattern check
    body = abs(current - open_p[-1]) / current
    lower_shadow = (min(open_p[-1], current) - low[-1]) / (current + 1e-8)
    upper_shadow = (high[-1] - max(open_p[-1], current)) / (current + 1e-8)

    has_hammer = lower_shadow > body * 2 and upper_shadow < body * 0.5
    is_doji = body < 0.003
    is_small_yang = current > open_p[-1] and body < 0.02
    pattern_ok = has_hammer or is_doji or is_small_yang

    # Composite
    conditions = {
        "in_entry_zone": in_entry_zone,
        "no_new_low_3d": no_new_low,
        "vol_shrunk": vol_shrunk,
        "rr_ok": rr >= cfg.min_rr_ratio,
        "pattern_ok": pattern_ok,
    }
    met = sum(conditions.values())

    signal_type = "NONE"
    if met >= 5:
        signal_type = "STRONG"
    elif met >= 4:
        signal_type = "STANDARD"
    elif met >= 3:
        signal_type = "WEAK"

    entry_zone = [round(retreat_line * (1 + cfg.entry_zone_min), 2),
                  round(retreat_line * (1 + cfg.entry_zone_max), 2)]

    return {
        "signal": signal_type,
        "conditions_met": met,
        "details": conditions,
        "retreat_line": round(retreat_line, 2),
        "entry_zone": entry_zone,
        "current_price": round(current, 2),
        "proximity_pct": round(float(proximity) * 100, 2),
        "vol_ratio": round(float(vol_ratio), 2),
        "rr_ratio": round(float(rr), 2),
        "target": round(float(target), 2),
        "stop_loss": round(float(retreat_line * (1 - cfg.stop_buffer)), 2),
        "kline": {
            "body_pct": round(float(body) * 100, 2),
            "lower_shadow_ratio": round(float(lower_shadow), 3),
            "pattern": "hammer" if has_hammer else "doji" if is_doji else "small_yang" if is_small_yang else "none",
        },
    }


# ── Full Retreat Analysis ────────────────────────

def analyze_retreat(
    df: pd.DataFrame,
    break_info: dict | None,
    entry_price: float | None = None,
    float_profit_pct: float = 0,
    config: RetreatConfig | None = None,
) -> dict:
    """Complete 撤军线 analysis: L1 → L2 → L3 → entry signal.

    Args:
        df: kline DataFrame.
        break_info: from limit_up_tracker.find_latest_lianban_break().
        entry_price: existing entry price if already holding.
        float_profit_pct: current float profit % if holding.
        config: RetreatConfig.

    Returns: full analysis dict with l1, l2, l3, entry_signal, holding_status.
    """
    cfg = config or DEFAULT_RETREAT_CONFIG

    if break_info is None:
        return {"active": False, "reason": "No lianban break detected"}

    break_idx = break_info["break_idx"]

    # L1 — Always computed
    l1 = compute_l1(df, break_idx, cfg)

    # Active retreat line: use L2 if available, else L1
    l2 = compute_l2(df, l1, break_idx, cfg)

    active_line = l1["l1"]
    active_level = "L1"
    if l2 and l2.get("activated"):
        active_line = l2["l2"]
        active_level = "L2"

    # L3 — Only if holding a position
    l3 = None
    if entry_price:
        l3 = compute_l3(entry_price, l2, float_profit_pct, cfg)
        if l3.get("activated"):
            active_line = l3["l3"]
            active_level = "L3"

    # Entry signal (only if not holding)
    entry_signal = None
    if entry_price is None:
        entry_signal = compute_entry_signal(df, active_line, break_info, cfg)

    # Holding status
    current = float(df["close"].values[-1])
    holding_status = None
    if entry_price:
        above_line = current > active_line
        days_since_entry = 0  # Would need to track from entry date
        time_warning = days_since_entry >= cfg.max_hold_days - 2
        holding_status = {
            "entry_price": entry_price,
            "float_profit_pct": round(float_profit_pct, 2),
            "active_line": round(active_line, 2),
            "active_level": active_level,
            "above_line": above_line,
            "time_warning": time_warning,
            "should_stop": current < active_line * (1 - cfg.stop_buffer),
            "should_protect": float_profit_pct >= 10,
        }

    return {
        "active": True,
        "l1": l1,
        "l2": l2,
        "l3": l3,
        "active_line": round(active_line, 2),
        "active_level": active_level,
        "entry_signal": entry_signal,
        "holding_status": holding_status,
    }


# ── Full Pipeline ────────────────────────────────

def scan_retreat_signals(
    lianban_pool: pd.DataFrame,
    data: dict[str, pd.DataFrame],
    config: RetreatConfig | None = None,
    min_signal: str = "STANDARD",
) -> pd.DataFrame:
    """Combine limit-up tracking with retreat line analysis to generate signals.

    Args:
        lianban_pool: from limit_up_tracker.scan_lianban_pool().
        data: full kline dict.
        config: RetreatConfig.
        min_signal: minimum signal strength ("STANDARD" or "STRONG").

    Returns:
        DataFrame of stocks with valid 援军 entry signals, sorted by quality.
    """
    cfg = config or DEFAULT_RETREAT_CONFIG
    signal_order = {"STRONG": 3, "STANDARD": 2, "WEAK": 1, "NONE": 0}

    results = []
    for _, row in lianban_pool.iterrows():
        code = row["code"]
        df = data.get(code)
        if df is None:
            continue

        break_info = {
            "break_idx": int(row["break_idx"]),
            "high_price": row["high_price"],
            "board_count": int(row["board_count"]),
            "pullback_pct": row["pullback_pct"],
            "pre_trend": row["pre_trend"],
            "days_no_new_low": int(row["days_no_new_low"]),
            "vol_shrink_ratio": row["vol_shrink_ratio"],
        }

        retreat = analyze_retreat(df, break_info, config=cfg)
        entry = retreat.get("entry_signal")

        if entry is None:
            continue

        sig_level = signal_order.get(entry["signal"], 0)
        min_level = signal_order.get(min_signal, 1)
        if sig_level < min_level:
            continue

        l1 = retreat.get("l1", {})
        l2 = retreat.get("l2", {})

        results.append({
            "code": code,
            "name": row.get("name", ""),
            "board_count": row["board_count"],
            "pullback_pct": row["pullback_pct"],
            "days_since_break": row["days_since_break"],
            "days_no_new_low": row["days_no_new_low"],
            "retreat_level": retreat["active_level"],
            "retreat_line": retreat["active_line"],
            "signal": entry["signal"],
            "entry_zone": entry["entry_zone"],
            "current_price": entry["current_price"],
            "proximity_pct": entry["proximity_pct"],
            "rr_ratio": entry["rr_ratio"],
            "target": entry["target"],
            "stop_loss": entry["stop_loss"],
            "max_hold": cfg.max_hold_days,
            "conditions": entry["details"],
            "l1_valid": l1.get("l1_valid", False),
            "l2_activated": l2.get("activated", False) if l2 else False,
            "vol_ratio": entry["vol_ratio"],
            "kline_pattern": entry["kline"]["pattern"],
        })

    df_result = pd.DataFrame(results)
    if df_result.empty:
        return df_result

    # Sort: STRONG first, then by rr_ratio
    df_result["_sig_order"] = df_result["signal"].map(signal_order)
    df_result = df_result.sort_values(
        ["_sig_order", "rr_ratio", "days_no_new_low"],
        ascending=[False, False, False],
    ).drop(columns=["_sig_order"])

    return df_result.reset_index(drop=True)
