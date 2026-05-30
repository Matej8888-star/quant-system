"""Ultra-short trading module — limit-up tracking, auction analysis, intraday momentum.

Relies on Mini QMT xtdata for real-time minute/tick data.
All detection is real-time (T+0), designed for same-day decision making.
"""
import numpy as np
import pandas as pd
from datetime import datetime, time


def is_market_active() -> bool:
    """Check if market is currently in trading session."""
    now = datetime.now()
    if now.weekday() >= 5:
        return False
    t = now.time()
    return (time(9, 15) <= t <= time(11, 30)) or (time(13, 0) <= t <= time(15, 0))


def is_auction_period() -> bool:
    """Check if in pre-market call auction (9:15-9:25)."""
    now = datetime.now()
    if now.weekday() >= 5:
        return False
    t = now.time()
    return time(9, 15) <= t <= time(9, 25)


def get_call_auction_data(codes: list[str] | None = None) -> pd.DataFrame:
    """Get pre-market call auction indicators for monitored stocks.

    Uses 1-minute kline to detect auction trends.
    Returns DataFrame with auction quality indicators.
    """
    from xtquant import xtdata

    if codes is None:
        codes_raw = xtdata.get_stock_list_in_sector("沪深A股")
        codes = [c.split(".")[0] for c in codes_raw if "." in c]

    qmt_codes = [f"{c}.SH" if c.startswith(("6","5")) else f"{c}.SZ" for c in codes]

    today = datetime.now().strftime("%Y%m%d")
    try:
        raw = xtdata.get_market_data(
            field_list=["close", "volume", "open", "high", "low"],
            stock_list=qmt_codes,
            period="1m",
            start_time=today,
            end_time=today,
            fill_data=False,
        )
    except Exception:
        return pd.DataFrame()

    if "close" not in raw:
        return pd.DataFrame()

    rows = []
    for c, qc in zip(codes, qmt_codes):
        if qc not in raw["close"].index:
            continue
        closes = raw["close"].loc[qc].dropna().values
        volumes = raw["volume"].loc[qc].dropna().values
        if len(closes) < 2:
            continue

        # Auction indicators
        auction_chg = (closes[-1] - closes[0]) / closes[0] * 100 if closes[0] > 0 else 0
        auction_vol = np.sum(volumes) if len(volumes) > 0 else 0
        auction_trend = 1 if closes[-1] > closes[0] * 1.01 else -1 if closes[-1] < closes[0] * 0.99 else 0

        # Gap up/down
        if "open" in raw and qc in raw["open"].index:
            opens = raw["open"].loc[qc].dropna().values
            prev_close = closes[0] if len(opens) > 0 else 0
            gap = (opens[0] - prev_close) / prev_close * 100 if prev_close > 0 else 0
        else:
            gap = auction_chg

        rows.append({
            "code": c,
            "auction_chg": round(float(auction_chg), 2),
            "auction_vol": int(auction_vol),
            "trend": auction_trend,
            "gap_pct": round(float(gap), 2) if gap else 0,
        })

    df = pd.DataFrame(rows)
    if not df.empty:
        df["auction_strength"] = df.apply(_auction_score, axis=1)
        df = df.sort_values("auction_strength", ascending=False)
    return df


def _auction_score(row) -> float:
    """Score auction quality: higher = stronger bullish signal."""
    score = 50.0
    # Gap up is bullish
    if row["gap_pct"] > 3:
        score += 25
    elif row["gap_pct"] > 1:
        score += 15
    elif row["gap_pct"] < -3:
        score -= 20

    # Rising auction = bullish
    if row["trend"] > 0:
        score += 20
    elif row["trend"] < 0:
        score -= 15

    # High auction volume = interest
    if row["auction_vol"] > 10_000_000:
        score += 15
    elif row["auction_vol"] > 1_000_000:
        score += 5

    return round(score, 1)


def scan_limit_up_board() -> pd.DataFrame:
    """Real-time limit-up board scan.

    Returns: DataFrame of stocks at/near limit-up with quality metrics.
    """
    from xtquant import xtdata

    codes_raw = xtdata.get_stock_list_in_sector("沪深A股")
    codes = [c.split(".")[0] for c in codes_raw if "." in c and not c.startswith(("8","9"))]
    qmt_codes = [f"{c}.SH" if c.startswith(("6","5")) else f"{c}.SZ" for c in codes]

    today = datetime.now().strftime("%Y%m%d")
    try:
        raw = xtdata.get_market_data(
            field_list=["close", "volume", "pctChg", "high", "low", "open"],
            stock_list=qmt_codes,
            period="1d",
            start_time=today,
            count=1,
        )
    except Exception:
        return pd.DataFrame()

    if "pctChg" not in raw and "close" not in raw:
        return pd.DataFrame()

    chg_field = "pctChg" if "pctChg" in raw else "close"
    chg_df = raw[chg_field]

    rows = []
    for i, qc in enumerate(qmt_codes):
        if qc not in chg_df.index:
            continue
        try:
            chg = float(chg_df.loc[qc].values[-1])
        except Exception:
            continue

        if chg < 5:
            continue  # Only track stocks near/at limit-up

        vol = 0
        if "volume" in raw and qc in raw["volume"].index:
            vol = int(raw["volume"].loc[qc].values[-1])

        open_px = 0
        if "open" in raw and qc in raw["open"].index:
            open_px = float(raw["open"].loc[qc].values[-1])

        high_px = 0
        if "high" in raw and qc in raw["high"].index:
            high_px = float(raw["high"].loc[qc].values[-1])

        # Board quality
        is_at_limit = chg >= 9.5
        limit_time = _estimate_board_time(open_px, high_px, chg)
        board_quality = _board_quality_score(is_at_limit, chg, vol, limit_time)

        name = ""
        try:
            detail = xtdata.get_instrument_detail(qc)
            name = detail.get("InstrumentName", "") if detail else ""
        except: pass

        rows.append({
            "code": codes[i],
            "name": name,
            "chg_pct": round(float(chg), 2),
            "at_limit": is_at_limit,
            "volume": vol,
            "board_time": limit_time,
            "quality": board_quality,
        })

    df = pd.DataFrame(rows)
    if not df.empty:
        df = df.sort_values(["at_limit", "quality"], ascending=[False, False])
    return df


def _estimate_board_time(open_px: float, high_px: float, chg_pct: float) -> int:
    """Estimate when the stock hit limit-up (minutes from open)."""
    if chg_pct < 9.5 or open_px <= 0:
        return -1
    target = open_px * 1.10
    if high_px >= target * 0.995:
        if chg_pct >= 9.8:
            return 15  # Within first 15 min
        elif chg_pct >= 9.5:
            return 60  # Within first hour
        else:
            return 120
    return 180  # Late or not real board


def _board_quality_score(is_at_limit: bool, chg_pct: float, volume: int, board_time: int) -> int:
    """Score limit-up board quality (0-100)."""
    if not is_at_limit:
        return 0
    score = 60
    # Earlier = stronger
    if board_time <= 15:
        score += 25
    elif board_time <= 60:
        score += 15
    elif board_time <= 120:
        score += 5

    # Strong board = high volume on first board
    if volume > 50_000_000:
        score += 15
    elif volume > 20_000_000:
        score += 10

    # Nearing limit with momentum
    if chg_pct >= 9.8:
        score += 10

    return min(100, score)


def scan_intraday_momentum(top_n: int = 30) -> pd.DataFrame:
    """Scan for intraday momentum breakouts on 5-minute bars.

    Detects: volume surge + price breakout on 5-min timeframe.
    Best used after 10:00 AM (post opening volatility).
    """
    from xtquant import xtdata

    codes_raw = xtdata.get_stock_list_in_sector("沪深A股")
    codes = [c.split(".")[0] for c in codes_raw if "." in c and not c.startswith(("8","9"))]
    qmt_codes = [f"{c}.SH" if c.startswith(("6","5")) else f"{c}.SZ" for c in codes]

    # Trigger today data download first
    sample = codes[:200]
    from quant.realtime import ensure_today
    ensure_today(sample, "5m")

    today = datetime.now().strftime("%Y%m%d")
    try:
        raw = xtdata.get_market_data(
            field_list=["close", "volume"],
            stock_list=qmt_codes[:200],
            period="5m",
            start_time=today,
            end_time=today,
            fill_data=False,
        )
    except Exception:
        return pd.DataFrame()

    if "close" not in raw:
        return pd.DataFrame()

    rows = []
    for i, qc in enumerate(qmt_codes):
        if qc not in raw["close"].index:
            continue
        closes = raw["close"].loc[qc].dropna().values
        volumes = raw["volume"].loc[qc].dropna().values
        if len(closes) < 5:
            continue

        # Latest 5-min bar
        latest_chg = (closes[-1] - closes[-2]) / closes[-2] * 100 if len(closes) >= 2 and closes[-2] > 0 else 0
        avg_vol = np.mean(volumes[-10:-1]) if len(volumes) >= 10 else np.mean(volumes)
        vol_ratio = volumes[-1] / avg_vol if avg_vol > 0 else 1.0

        # Momentum score
        score = 0
        if latest_chg > 1.5:
            score += 40
        elif latest_chg > 0.5:
            score += 20

        if vol_ratio > 3:
            score += 40
        elif vol_ratio > 1.5:
            score += 20

        if len(closes) >= 3:
            trend = closes[-1] > closes[-3]
            if trend:
                score += 20

        if score >= 40:
            name = ""
            try:
                detail = xtdata.get_instrument_detail(qc)
                name = detail.get("InstrumentName", "") if detail else ""
            except: pass
            realtime_chg = round(float((closes[-1] - closes[0]) / closes[0] * 100), 2) if len(closes) >= 2 and closes[0] > 0 else 0

            rows.append({
                "code": codes[i],
                "name": name,
                "bar_chg": round(float(latest_chg), 2),
                "vol_ratio": round(float(vol_ratio), 2),
                "realtime_chg": realtime_chg,
                "score": score,
            })

    df = pd.DataFrame(rows)
    if not df.empty:
        df = df.sort_values("score", ascending=False)
    return df.head(top_n)
