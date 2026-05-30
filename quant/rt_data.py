"""Real-time QMT data polling layer for the Live Trading Desk.

Provides:
  - Market breadth (涨跌比、涨停数、跌停数)
  - Live sector heatmap
  - Individual stock price monitoring
  - Entry zone proximity alerts
  - Tick-level big-order tracking

Requires QMT client to be running and logged in.
"""
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd
from xtquant import xtdata


def _ensure():
    """Lazy connect to QMT if not already connected."""
    try:
        xtdata.connect()
        return True
    except Exception:
        return False


def get_market_breadth() -> dict:
    """Get market breadth. Delegates to realtime module with proper today-data handling."""
    from quant.realtime import get_market_breadth as _breadth
    return _breadth()

def get_market_breadth_legacy() -> dict:
    """Get real-time market-wide statistics.

    Uses 沪深A股 sector to compute breadth metrics.
    Returns: {
        up_count, down_count, flat_count, limit_up, limit_down,
        zhaban_rate, avg_chg_pct, lianban_height
    }
    """
    if not _ensure():
        return {}

    codes = xtdata.get_stock_list_in_sector("沪深A股")
    if not codes:
        return {}

    try:
        raw = xtdata.get_market_data(
            field_list=["close", "volume", "pctChg"],
            stock_list=codes,
            period="1d",
            start_time=datetime.now().strftime("%Y%m%d"),
            count=1,
            dividend_type="none",
            fill_data=False,
        )
    except Exception as e:
        print(f"Breadth fetch error: {e}")
        return {}

    if "pctChg" not in raw and "close" not in raw:
        return {}

    # Use pctChg if available, else compute from close
    chg_field = "pctChg" if "pctChg" in raw else "close"
    chg_df = raw[chg_field]

    changes = chg_df.iloc[:, 0].values if chg_df.shape[1] > 0 else np.array([])

    up = int(np.sum(changes > 0.01))
    down = int(np.sum(changes < -0.01))
    flat = len(changes) - up - down

    limit_up_ct = int(np.sum(changes >= 9.5))
    limit_down_ct = int(np.sum(changes <= -9.5))

    total = len(changes)
    up_ratio = up / total * 100 if total > 0 else 0
    avg_chg = float(np.mean(changes)) if len(changes) > 0 else 0

    # Lianban height: check individual stocks for consecutive limit-ups
    lianban_height = _get_lianban_height(codes)

    # Boom-bust index (0-100)
    boom_bust = min(100, max(0, 50 + avg_chg * 5 + up_ratio * 0.3))

    return {
        "total": total,
        "up": up, "down": down, "flat": flat,
        "up_pct": round(up_ratio, 1),
        "limit_up": limit_up_ct, "limit_down": limit_down_ct,
        "zhaban_rate": round(limit_up_ct / max(up, 1) * 100, 1),
        "avg_chg": round(avg_chg, 2),
        "lianban_height": lianban_height,
        "boom_bust": round(boom_bust, 1),
        "timestamp": datetime.now().strftime("%H:%M:%S"),
    }


def _get_lianban_height(codes: list[str]) -> int:
    """Get current market lianban height (max consecutive limit-ups)."""
    # Quick check: scan top gainers for consecutive limit-up pattern
    try:
        raw = xtdata.get_market_data(
            field_list=["close"],
            stock_list=codes,
            period="1d",
            start_time="",
            count=10,
            dividend_type="front_ratio",
            fill_data=False,
        )
    except Exception:
        return 0

    if "close" not in raw:
        return 0

    close_df = raw["close"]
    max_streak = 0
    limit_threshold = 9.5

    for code in codes:
        if code not in close_df.index:
            continue
        closes = close_df.loc[code].values
        if len(closes) < 3:
            continue

        streak = 0
        for i in range(len(closes) - 1, 0, -1):
            if closes[i - 1] <= 0:
                break
            chg = (closes[i] - closes[i - 1]) / closes[i - 1] * 100
            if chg >= limit_threshold:
                streak += 1
            else:
                break
        max_streak = max(max_streak, streak)

    return max_streak


def get_sector_heatmap() -> pd.DataFrame:
    """Get sector-level performance heatmap.

    Returns DataFrame with columns: sector, chg_pct, up_ratio, hot_level.
    """
    if not _ensure():
        return pd.DataFrame()

    sectors = xtdata.get_sector_list()
    sector_data = []

    for s in sectors:
        stocks = xtdata.get_stock_list_in_sector(s)
        if not stocks or len(stocks) < 3:
            continue

        try:
            raw = xtdata.get_market_data(
                field_list=["pctChg"],
                stock_list=stocks,
                period="1d",
                start_time=datetime.now().strftime("%Y%m%d"),
                count=1,
            )
        except Exception:
            continue

        if "pctChg" not in raw:
            continue

        chg_values = raw["pctChg"].iloc[:, 0].dropna().values
        if len(chg_values) < 3:
            continue

        avg_chg = float(np.mean(chg_values))
        up_ratio = int(np.sum(chg_values > 0)) / len(chg_values) * 100

        # Hot level
        if avg_chg > 2: hot = "🔥"
        elif avg_chg > 0.5: hot = "🟢"
        elif avg_chg > -0.5: hot = "⚪"
        elif avg_chg > -2: hot = "🔵"
        else: hot = "❄️"

        sector_data.append({
            "sector": s,
            "avg_chg": round(avg_chg, 2),
            "up_ratio": round(up_ratio, 1),
            "hot": hot,
        })

    df = pd.DataFrame(sector_data)
    if not df.empty:
        df = df.sort_values("avg_chg", ascending=False)
    return df


def get_stock_snapshot(codes: list[str]) -> pd.DataFrame:
    """Get real-time snapshot for a list of stocks.

    Returns DataFrame with: code, last_price, chg_pct, volume, amount, turnover.
    """
    if not _ensure() or not codes:
        return pd.DataFrame()

    qmt_codes = [f"{c}.SH" if c.startswith(("6", "5")) else f"{c}.SZ" for c in codes]

    try:
        raw = xtdata.get_market_data(
            field_list=["close", "pctChg", "volume", "amount"],
            stock_list=qmt_codes,
            period="1d",
            start_time=datetime.now().strftime("%Y%m%d"),
            count=1,
        )
    except Exception:
        return pd.DataFrame()

    if "close" not in raw:
        return pd.DataFrame()

    rows = []
    for c, qc in zip(codes, qmt_codes):
        if qc not in raw["close"].index:
            continue
        try:
            price = float(raw["close"].loc[qc].values[-1])
            chg = float(raw.get("pctChg", raw["close"]).loc[qc].values[-1])
            rows.append({"code": c, "price": round(price, 2), "chg_pct": round(chg, 2)})
        except Exception:
            pass

    return pd.DataFrame(rows)


def check_entry_alerts(
    watchlist: list[dict],
) -> list[dict]:
    """Check if any watched stocks have entered their entry zone.

    Args:
        watchlist: list of {code, name, entry_low, entry_high, stop_loss, signal_type}

    Returns: list of alert dicts with proximity info.
    """
    if not watchlist:
        return []

    codes = [w["code"] for w in watchlist]
    snap = get_stock_snapshot(codes)

    if snap.empty:
        return []

    snap_map = dict(zip(snap["code"], zip(snap["price"], snap["chg_pct"])))
    alerts = []

    for w in watchlist:
        code = w["code"]
        if code not in snap_map:
            continue

        price, chg = snap_map[code]
        entry_low = w.get("entry_low", 0)
        entry_high = w.get("entry_high", price)

        # Proximity to entry zone (0-100%, 100 = inside zone)
        if entry_low <= price <= entry_high:
            proximity = 100
            status = "IN_ZONE"
        elif price < entry_low:
            proximity = price / entry_low * 100 if entry_low > 0 else 0
            status = "BELOW"
        else:
            proximity = entry_high / price * 100 if price > 0 else 0
            status = "ABOVE"

        distance_pct = round(abs(price - entry_low) / price * 100, 2) if entry_low > 0 else 0

        alerts.append({
            "code": code,
            "name": w.get("name", ""),
            "price": price,
            "chg_pct": chg,
            "entry_low": entry_low,
            "entry_high": entry_high,
            "stop_loss": w.get("stop_loss", 0),
            "proximity": round(proximity, 1),
            "status": status,
            "distance_pct": distance_pct,
            "signal_type": w.get("signal_type", ""),
        })

    # Sort: IN_ZONE first, then by proximity descending
    order = {"IN_ZONE": 0, "BELOW": 1, "ABOVE": 2}
    alerts.sort(key=lambda a: (order.get(a["status"], 9), -a["proximity"]))
    return alerts


def get_t_trade_signals(
    positions: list[dict],
) -> list[dict]:
    """Check T-trade (做T) signals for held positions.

    Args:
        positions: list of {code, name, entry_price, float_profit_pct, cost}

    Returns: list of T-trade signals.
    """
    if not positions:
        return []

    codes = [p["code"] for p in positions]
    qmt_codes = [f"{c}.SH" if c.startswith(("6", "5")) else f"{c}.SZ" for c in codes]

    try:
        raw = xtdata.get_market_data(
            field_list=["close", "open", "high", "low", "volume"],
            stock_list=qmt_codes,
            period="1d",
            start_time=datetime.now().strftime("%Y%m%d"),
            count=1,
        )
    except Exception:
        return []

    if "close" not in raw:
        return []

    snap = get_stock_snapshot(codes)
    snap_map = dict(zip(snap["code"], snap["price"])) if not snap.empty else {}

    signals = []
    for p in positions:
        code = p["code"]
        price = snap_map.get(code, p.get("entry_price", 0))
        profit_pct = p.get("float_profit_pct", 0)

        # 做T准入: profit ≥ 3%
        can_t = profit_pct >= 3

        # 侥幸线 (T-buy) = min(open*0.98, avg_price-1.5%)
        open_price = float(raw["open"].loc[f"{code}.SH" if code.startswith(("6","5")) else f"{code}.SZ"].values[-1]) if f"{code}.SH" in raw["open"].index or f"{code}.SZ" in raw["open"].index else price

        xingxing_line = round(open_price * 0.98, 2)  # 侥幸线
        tanxin_line = round(open_price * 1.015, 2)   # 贪心线

        # Current position relative to lines
        if price <= xingxing_line and can_t:
            t_signal = "T买"
        elif price >= tanxin_line and can_t:
            t_signal = "T卖"
        else:
            t_signal = "观望"

        signals.append({
            "code": code,
            "name": p.get("name", ""),
            "price": price,
            "profit_pct": round(profit_pct, 2),
            "can_t": can_t,
            "xingxing_line": xingxing_line,
            "tanxin_line": tanxin_line,
            "t_signal": t_signal,
        })

    return signals


if __name__ == "__main__":
    print("=== Market Breadth ===")
    breadth = get_market_breadth()
    for k, v in breadth.items():
        print(f"  {k}: {v}")

    print("\n=== Sector Heatmap (Top 5) ===")
    hm = get_sector_heatmap()
    if not hm.empty:
        print(hm.head(5).to_string())
