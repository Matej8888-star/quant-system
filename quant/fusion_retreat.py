"""V1.0.0 援军战法信号引擎 — 6核心条件 + 3增强条件."""
import numpy as np
import pandas as pd


def check_retreat_signal(df: pd.DataFrame, main_wave_score: dict, cfg=None) -> dict:
    """检测援军战法信号。

    Args:
        df: kline DataFrame.
        main_wave_score: from fusion_scorer.score_main_wave().
        cfg: FusionConfig.

    Returns:
        {triggered, conditions_met, signal_strength, entry_price, stop_loss, target, reasons}
    """
    if cfg is None:
        from quant.fusion_config import DEFAULT_CONFIG as cfg

    close = df["close"].values
    high = df["high"].values
    low = df["low"].values
    open_p = df["open"].values
    volume = df["volume"].values
    n = len(close)

    conditions = {}
    extra = {}

    # ── 前置条件：前3日内有涨停 ──
    has_limit_up = False
    limit_up_day = -1
    for i in range(max(0, n - 4), n):
        if i > 0 and open_p[i] > 0:
            chg = (close[i] - open_p[i]) / open_p[i] * 100
            if chg >= 9.5:
                has_limit_up = True
                limit_up_day = i
                break

    if not has_limit_up:
        return {"triggered": False, "conditions_met": 0, "signal_strength": "无信号",
                "reasons": ["前置条件不满足：前3日无涨停"]}

    limit_vol = volume[limit_up_day]
    limit_close = close[limit_up_day]

    # ── 条件①：涨停后最大回调≤5% ──
    post_high = np.max(high[limit_up_day:])
    post_low_after_limit = np.min(low[limit_up_day + 1:]) if limit_up_day + 1 < n else low[-1]
    max_pullback = (post_high - post_low_after_limit) / post_high
    conditions["c1_pullback"] = max_pullback <= cfg.retreat_max_pullback

    # ── 条件②：回调期成交量<涨停日×0.6 ──
    post_vol = np.mean(volume[limit_up_day + 1:n - 1]) if limit_up_day + 1 < n - 1 else volume[-1]
    conditions["c2_vol_shrink"] = post_vol < limit_vol * cfg.retreat_vol_shrink

    # ── 条件③：信号日成交量>前两日平均×1.5 ──
    prev_2_vol = np.mean(volume[max(0, n - 3):n - 1])
    today_vol = volume[-1]
    conditions["c3_signal_vol"] = today_vol > prev_2_vol * cfg.retreat_signal_vol

    # ── 条件④：信号日涨幅≥2% 且 收盘≥前日最高 ──
    today_chg = (close[-1] - open_p[-1]) / open_p[-1] * 100 if open_p[-1] > 0 else 0
    close_above_prev_high = close[-1] >= high[-2] if n >= 2 else False
    conditions["c4_signal_break"] = (today_chg >= cfg.retreat_signal_chg * 100) and close_above_prev_high

    # ── 条件⑤：信号日收盘≥涨停日收盘 ──
    conditions["c5_recover"] = close[-1] >= limit_close

    # ── 条件⑥：处于主升浪通道内 ──
    in_channel = (main_wave_score.get("total", 0) >= cfg.retreat_channel_min)
    conditions["c6_channel"] = in_channel

    # ── 增强⑦：章盟主量能接力 ──
    if cfg.retreat_zhang_relay and n >= 20:
        prev_vol_avg = np.mean(volume[-21:-1])
        prev_vol_ratio = np.mean(volume[-6:-1]) / prev_vol_avg if prev_vol_avg > 0 else 1.0
        today_vol_ratio = today_vol / prev_vol_avg if prev_vol_avg > 0 else 1.0
        extra["e7_zhang_relay"] = prev_vol_ratio >= 1.3 and today_vol_ratio >= 1.5
    else:
        extra["e7_zhang_relay"] = False

    # ── 增强⑧：陈小群封板质量 ──
    if cfg.retreat_chen_board and has_limit_up:
        limit_bar_vol = limit_vol
        post_limit_vol = np.mean(volume[limit_up_day + 1:min(limit_up_day + 4, n)])
        vol_collapse = post_limit_vol / limit_bar_vol if limit_bar_vol > 0 else 1.0
        is_first_board = True  # Simplified
        extra["e8_chen_board"] = is_first_board and vol_collapse < 0.4
    else:
        extra["e8_chen_board"] = False

    # ── 增强⑨：AI跳空确认 ──
    if cfg.retreat_ai_gap and n >= 2:
        gap = (open_p[-1] - close[-2]) / close[-2] * 100 if close[-2] > 0 else 0
        first_bar_chg = (close[-1] - open_p[-1]) / open_p[-1] * 100 if open_p[-1] > 0 else 0
        first_vol = volume[-1]
        avg_vol = np.mean(volume[-11:-1]) if n >= 11 else first_vol
        vol_ratio = first_vol / avg_vol if avg_vol > 0 else 1.0
        extra["e9_ai_gap"] = (1 <= gap <= 4) and first_bar_chg > 0.3 and vol_ratio < 2.5
    else:
        extra["e9_ai_gap"] = False

    # ── 信号强度 ──
    core_met = sum(conditions.values())
    extra_met = sum(extra.values())
    total_met = core_met + extra_met

    # 20日涨幅
    ret_20d = (close[-1] - close[-21]) / close[-21] * 100 if n >= 21 else 0

    if total_met >= 8 and ret_20d > 20:
        strength = "5星极强"
    elif total_met >= 6:
        strength = "4星强"
    elif total_met >= 5:
        strength = "3星标准"
    elif total_met >= 4:
        strength = "2星弱"
    else:
        strength = "无信号"

    triggered = total_met >= 4

    # Use config stop/take-profit for exit targets
    stop_pct = cfg.stop_loss  # e.g., -0.05
    take_pct = cfg.take_profit  # e.g., 0.15

    return {
        "triggered": triggered,
        "core_met": core_met,
        "extra_met": extra_met,
        "total_met": total_met,
        "signal_strength": strength,
        "conditions": conditions,
        "extra_conditions": extra,
        "entry_price": round(float(close[-1]), 2),
        "stop_loss": round(float(close[-1] * (1 + stop_pct)), 2),
        "target": round(float(close[-1] * (1 + take_pct)), 2),
        "reasons": [f"涨停日{limit_up_day}, 核心{core_met}/6, 增强{extra_met}/3, {strength}"],
    }
