"""V1.0.0 主升浪120分评分引擎 — 7维度评分 + 阶段判定."""
import numpy as np
import pandas as pd


def score_main_wave(df: pd.DataFrame, cfg=None) -> dict:
    """计算主升浪120分综合评分。

    Args:
        df: kline DataFrame with close/open/high/low/volume columns.
        cfg: FusionConfig instance.

    Returns: {total, ma, macd, vol, kline, trend, sector, fund_flow, stage}
    """
    if cfg is None:
        from stock_monitor.engine.fusion.config import DEFAULT_CONFIG as cfg

    close = df["close"].values
    high = df["high"].values
    low = df["low"].values
    volume = df["volume"].values
    n = len(close)

    if n < 61:
        return _empty_score()

    # ── 1. 均线排列 (0-25分) ──
    ma5 = np.mean(close[-5:])
    ma10 = np.mean(close[-10:])
    ma20 = np.mean(close[-20:])
    ma60 = np.mean(close[-60:])
    ma5_prev = np.mean(close[-10:-5]) if n >= 10 else ma5
    ma10_prev = np.mean(close[-20:-10]) if n >= 20 else ma10
    ma20_prev = np.mean(close[-40:-20]) if n >= 40 else ma20

    alignment = (ma5 > ma10 > ma20 > ma60)
    ma5_up = ma5 > ma5_prev
    ma10_up = ma10 > ma10_prev
    ma20_up = ma20 > ma20_prev

    if alignment and ma5_up and ma10_up:
        score_ma = 25.0
    elif alignment and (ma5_up or ma10_up):
        score_ma = 18.0
    elif alignment:
        score_ma = 12.0
    elif ma5 > ma10 > ma20:
        score_ma = 8.0
    elif ma5 > ma20:
        score_ma = 4.0
    else:
        score_ma = 0.0

    # ── 2. MACD动能 (0-20分) ──
    if n >= 35:  # 26+9 for full MACD
        ema12_arr = _ema_series(close, 12)
        ema26_arr = _ema_series(close, 26)
        dif_arr = ema12_arr - ema26_arr
        valid_dif = dif_arr[~np.isnan(dif_arr)]
        if len(valid_dif) >= 9:
            dea_arr = _ema_series(valid_dif, 9)
            dif_latest = valid_dif[-1]
            dea_latest = dea_arr[-1] if not np.isnan(dea_arr[-1]) else 0
            macd_bar_latest = 2 * (dif_latest - dea_latest)
            macd_bar_prev = 2 * (valid_dif[-2] - (dea_arr[-2] if not np.isnan(dea_arr[-2]) else 0)) if len(valid_dif) >= 2 and len(dea_arr) >= 2 else macd_bar_latest
            dif_pos = dif_latest > 0
            dea_pos = dea_latest > 0
            bar_expanding = macd_bar_latest > macd_bar_prev
            # Golden cross: DIF crossed above DEA recently (last 3 bars)
            golden_cross = False
            if len(valid_dif) >= 3 and len(dea_arr) >= 3:
                for j in range(1, min(4, len(valid_dif))):
                    if valid_dif[-j] > dea_arr[-j] and valid_dif[-j-1] <= dea_arr[-j-1]:
                        golden_cross = True
                        break
        else:
            dif_pos = dea_pos = bar_expanding = golden_cross = False
    else:
        dif_pos = dea_pos = bar_expanding = golden_cross = False

    if golden_cross and bar_expanding:
        score_macd = 20.0
    elif dif_pos and dea_pos and bar_expanding:
        score_macd = 18.0
    elif golden_cross:
        score_macd = 17.0
    elif dif_pos and dea_pos:
        score_macd = 14.0
    elif dif_pos:
        score_macd = 8.0
    else:
        score_macd = 0.0

    # ── 3. 成交量能 (0-25分) ──
    vol_ma5 = np.mean(volume[-5:])
    vol_ma60 = np.mean(volume[-60:])
    vol_ratio = vol_ma5 / vol_ma60 if vol_ma60 > 0 else 1.0

    if vol_ratio >= 1.8:
        score_vol = 25.0
    elif vol_ratio >= 1.5:
        score_vol = 20.0
    elif vol_ratio >= 1.2:
        score_vol = 15.0
    elif vol_ratio >= 1.0:
        score_vol = 10.0
    elif vol_ratio >= 0.8:
        score_vol = 5.0
    else:
        score_vol = 0.0

    # 量价齐升加分
    price_up = close[-1] > close[-6] if n >= 6 else False
    vol_up = volume[-1] > np.mean(volume[-6:-1]) if n >= 6 else False
    if price_up and vol_up:
        score_vol = min(25.0, score_vol + 3)

    # ── 4. K线形态 (0-15分) ──
    score_kline = 0.0
    # 大阳线: 当日涨幅>3% 且 实体>影线
    today_chg = (close[-1] - close[-2]) / close[-2] if n >= 2 and close[-2] > 0 else 0
    body = abs(close[-1] - df["open"].values[-1]) / close[-1]
    upper_shadow = (high[-1] - max(close[-1], df["open"].values[-1])) / close[-1]
    lower_shadow = (min(close[-1], df["open"].values[-1]) - low[-1]) / close[-1]

    if today_chg > 0.05 and body > (upper_shadow + lower_shadow):
        score_kline += 8
    elif today_chg > 0.03:
        score_kline += 5
    elif today_chg > 0.01:
        score_kline += 3

    # 跳空缺口
    if n >= 2 and df["open"].values[-1] > close[-2] * 1.01:
        score_kline += 4

    # 涨停板
    if today_chg >= 0.095:
        score_kline += 3

    # Bearish reversal patterns (penalty)
    # Long upper shadow: high rejection (upper shadow > 2x body and > 3%)
    if upper_shadow > 0.03 and upper_shadow > body * 2 and today_chg < 0.03:
        score_kline -= 4
    # Doji: tiny body relative to range
    total_range = (high[-1] - low[-1]) / close[-1] if close[-1] > 0 else 0
    if body < 0.005 and total_range > 0.02:
        score_kline -= 3
    # Bearish engulfing: today down, body > yesterday body
    if n >= 2 and today_chg < -0.02:
        prev_body = abs(close[-2] - df["open"].values[-2]) / close[-2] if close[-2] > 0 else 0
        if body > prev_body * 1.5:
            score_kline -= 3

    score_kline = max(0.0, min(15.0, score_kline))

    # ── 5. 趋势强度 (0-15分) ──
    if n >= 20:
        ret_20d = (close[-1] - close[-21]) / close[-21] * 100
    else:
        ret_20d = 0

    if ret_20d > 40:
        score_trend = 10.0  # Overheated — penalty applied below
    elif ret_20d >= 30:
        score_trend = 14.0
    elif ret_20d >= 20:
        score_trend = 12.0
    elif ret_20d >= 10:
        score_trend = 8.0
    elif ret_20d >= 5:
        score_trend = 5.0
    elif ret_20d >= 0:
        score_trend = 2.0
    else:
        score_trend = 0.0

    # Overheat penalty: 20d return > 40% is chasing mania
    if ret_20d > 40:
        score_trend = max(0, score_trend - int((ret_20d - 40) / 10))

    # 创60日新高加分
    if n >= 60 and close[-1] >= np.max(close[-61:-1]):
        score_trend = min(15.0, score_trend + 3)

    # ── 6. 板块强度 (0-10分) ──
    score_sector = _score_sector(df, close, cfg)

    # ── 7. 资金流向 (0-10分) — 默认5分(中性) ──
    score_fund = _score_fund_flow(df, close, high, low, volume, cfg)

    # ── 8. VCP供给枯竭 (0-15分) v2.0: fusion-integrated ──
    try:
        from stock_monitor.strategy.vcp import score_vcp_quality
        vcp_result = score_vcp_quality(df)
        score_vcp = vcp_result['score']
        has_vcp = vcp_result['has_vcp']
    except Exception:
        score_vcp = 0
        has_vcp = False

    # Weighted total — normalize each dimension by its max so weights are comparable
    total = (
        score_ma * (cfg.w_ma_alignment / 25.0) +
        score_macd * (cfg.w_macd / 20.0) +
        score_vol * (cfg.w_volume / 25.0) +
        score_kline * (cfg.w_kline / 15.0) +
        score_trend * (cfg.w_trend / 15.0) +
        score_sector * (cfg.w_sector / 10.0) +
        score_fund * (cfg.w_fund_flow / 10.0) +
        score_vcp * (cfg.w_vcp / 15.0)
    )

    # 阶段判定
    if total >= 80:
        stage = "强烈买入"
    elif total >= 60:
        stage = "买入信号"
    elif total >= 40:
        stage = "关注观察"
    else:
        stage = "观望回避"

    return {
        "total": round(total, 1), "ma": round(score_ma, 1), "macd": round(score_macd, 1),
        "vol": round(score_vol, 1), "kline": round(score_kline, 1), "trend": round(score_trend, 1),
        "sector": round(score_sector, 1), "fund_flow": round(score_fund, 1),
        "vcp": round(score_vcp, 1),
        "stage": stage,
    }


def _ema_series(data, period):
    """指数移动平均序列 — 与输入同长度，前period-1个值用NaN填充"""
    arr = np.asarray(data, dtype=float)
    n = len(arr)
    result = np.full(n, np.nan)
    if n < period:
        return result
    k = 2.0 / (period + 1)
    result[period - 1] = np.mean(arr[:period])
    for i in range(period, n):
        result[i] = arr[i] * k + result[i - 1] * (1 - k)
    return result

def _ema(data, period):
    """指数移动平均(标量版)"""
    arr = np.asarray(data, dtype=float)
    if len(arr) < period:
        return np.mean(arr)
    k = 2.0 / (period + 1)
    val = np.mean(arr[:period])
    for x in arr[period:]:
        val = x * k + val * (1 - k)
    return val


def _score_sector(df: pd.DataFrame, close: np.ndarray, cfg) -> float:
    """Score sector strength (0-10) based on the stock's relative performance.

    Uses the stock's own trend as a proxy for sector health:
    - Strong trend + high volume = likely strong sector
    - Breaking above recent highs = sector leadership
    """
    n = len(close)
    if n < 60:
        return 5.0

    # Stock vs market proxy: 20-day return
    ret_20d = (close[-1] - close[-21]) / close[-21] if close[-21] > 0 else 0

    # Relative strength: compare 5-day return to 20-day return
    ret_5d = (close[-1] - close[-6]) / close[-6] if n >= 6 and close[-6] > 0 else 0

    score = 5.0

    # Strong absolute return
    if ret_20d > 0.20:
        score += 3
    elif ret_20d > 0.10:
        score += 2
    elif ret_20d > 0.05:
        score += 1
    elif ret_20d < -0.10:
        score -= 2
    elif ret_20d < -0.05:
        score -= 1

    # Acceleration (5-day > 20-day average pace)
    if ret_5d > ret_20d / 4 and ret_20d > 0:
        score += 1

    # New high within 60 days
    if n >= 60 and close[-1] >= np.max(close[-21:-1]):
        score += 1

    return max(0.0, min(10.0, score))


def _score_fund_flow(df: pd.DataFrame, close: np.ndarray, high: np.ndarray, low: np.ndarray, volume: np.ndarray, cfg) -> float:
    """Score fund flow (0-10) using volume-price relationship as proxy."""
    n = len(close)
    if n < 20:
        return 5.0

    typical = (high + low + close) / 3  # True typical price
    money_flow = typical * volume

    positive_flow = 0.0
    negative_flow = 0.0

    for i in range(max(1, n - 20), n):
        if typical[i] > typical[i - 1]:
            positive_flow += money_flow[i]
        else:
            negative_flow += money_flow[i]

    if negative_flow > 0:
        mfr = positive_flow / negative_flow
    else:
        mfr = 2.0 if positive_flow > 0 else 1.0

    score = 5.0
    if mfr > 2.0:
        score += 3
    elif mfr > 1.5:
        score += 2
    elif mfr > 1.2:
        score += 1
    elif mfr < 0.5:
        score -= 3
    elif mfr < 0.8:
        score -= 1

    # Volume expansion with price up = strong inflow signal
    vol_5 = np.mean(volume[-5:])
    vol_20 = np.mean(volume[-20:])
    if vol_5 > vol_20 * 1.5 and close[-1] > close[-6]:
        score += 1

    return max(0.0, min(10.0, score))


def _empty_score():
    return {"total": 0, "ma": 0, "macd": 0, "vol": 0, "kline": 0, "trend": 0,
            "sector": 5, "fund_flow": 5, "stage": "观望回避"}
