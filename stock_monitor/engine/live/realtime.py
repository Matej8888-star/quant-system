"""Real-time data helper — triggers QMT downloads for today's data then reads it.

Key insight: QMT xtdata needs download_history_data() called first for today's
data to be available via get_market_data().
"""
import numpy as np
from datetime import datetime
from xtquant import xtdata


_today_downloaded = set()


def ensure_today(codes: list[str], period: str = "1d"):
    """Trigger download of today's data for given codes+period.

    This must be called before get_market_data() for today's date.
    Only triggers once per (code, period) combo per session.
    """
    today = datetime.now().strftime("%Y%m%d")
    for code in codes:
        key = (code, period, today)
        if key in _today_downloaded:
            continue
        try:
            qc = f"{code}.SH" if code.startswith(("6", "5")) else f"{code}.SZ"
            if period == "1d":
                xtdata.download_history_data(qc, period, today, today)
            else:
                xtdata.download_history_data(qc, period,
                                            today + "093000",
                                            today + "150000")
            _today_downloaded.add(key)
        except Exception:
            pass


def get_market_snapshot(codes: list[str], fields: list[str] = None) -> dict:
    """Get today's market data snapshot for a list of stocks."""
    if fields is None:
        fields = ["close", "pctChg", "volume", "amount"]

    ensure_today(codes, "1d")
    qcodes = [f"{c}.SH" if c.startswith(("6", "5")) else f"{c}.SZ" for c in codes]
    today = datetime.now().strftime("%Y%m%d")

    raw = xtdata.get_market_data(
        field_list=fields,
        stock_list=qcodes,
        period="1d",
        start_time=today, end_time=today,
        fill_data=True,
    )

    result = {}
    for f in fields:
        if f in raw:
            result[f] = raw[f]
    return result


def get_market_breadth() -> dict:
    """Fast market breadth using sample of stocks."""
    codes_raw = xtdata.get_stock_list_in_sector("沪深A股")
    codes = [c.split(".")[0] for c in codes_raw if "." in c and not c.split(".")[0].startswith(("8", "9"))]

    # Sample 500 stocks for speed
    sample = codes[:500]
    ensure_today(sample, "1d")

    qcodes = [f"{c}.SH" if c.startswith(("6", "5")) else f"{c}.SZ" for c in sample]
    today = datetime.now().strftime("%Y%m%d")

    try:
        raw = xtdata.get_market_data(
            field_list=["close", "open"],
            stock_list=qcodes,
            period="1d",
            start_time=today, end_time=today,
            fill_data=True,
        )

        if "close" not in raw or raw["close"].shape[1] == 0:
            return {"up": 0, "down": 0, "limit_up": 0, "limit_down": 0,
                    "total": 0, "boom_bust": 50}

        # Also get yesterday's close for change calculation
        raw_prev = xtdata.get_market_data(
            field_list=["close"],
            stock_list=qcodes,
            period="1d",
            start_time="", end_time=today, count=2,
            fill_data=True,
        )

        closes_today = raw["close"].iloc[:, 0].values
        opens_today = raw["open"].iloc[:, 0].values

        # Compute pct change
        chg_vals = []
        for i, qc in enumerate(qcodes):
            today_c = closes_today[i] if i < len(closes_today) else np.nan
            today_o = opens_today[i] if i < len(opens_today) else np.nan
            if np.isnan(today_o) or today_o <= 0:
                continue
            # Use open as reference (intraday change)
            chg = (today_c - today_o) / today_o * 100
            chg_vals.append(chg)

        chg_vals = np.array(chg_vals)
        chg_vals = chg_vals[~np.isnan(chg_vals)]
        up = int(np.sum(chg_vals > 0))
        down = int(np.sum(chg_vals < 0))
        limit_up = int(np.sum(chg_vals >= 9.5))
        limit_down = int(np.sum(chg_vals <= -9.5))
        avg_chg = float(np.mean(chg_vals)) if len(chg_vals) > 0 else 0
        boom_bust = min(100, max(0, 50 + avg_chg * 5 + (up / max(up + down, 1) - 0.5) * 30))

        return {
            "up": up, "down": down, "flat": len(chg_vals) - up - down,
            "limit_up": limit_up, "limit_down": limit_down,
            "total": len(chg_vals), "boom_bust": round(boom_bust, 1),
            "avg_chg": round(avg_chg, 2),
        }
    except Exception:
        return {"up": 0, "down": 0, "limit_up": 0, "limit_down": 0, "total": 0, "boom_bust": 50}


def get_intraday_bars(code: str, period: str, count: int = 10) -> dict:
    """Get intraday bars (1m or 5m) for a single stock."""
    ensure_today([code], period)
    qc = f"{code}.SH" if code.startswith(("6", "5")) else f"{code}.SZ"
    today = datetime.now().strftime("%Y%m%d")

    raw = xtdata.get_market_data(
        field_list=["close", "open", "high", "low", "volume"],
        stock_list=[qc],
        period=period,
        start_time=today + "093000",
        end_time=today + "150000",
        fill_data=True,
    )

    if "close" not in raw or qc not in raw["close"].index:
        return {}

    closes = raw["close"].loc[qc].values
    opens = raw["open"].loc[qc].values
    highs = raw["high"].loc[qc].values
    lows = raw["low"].loc[qc].values
    volumes = raw["volume"].loc[qc].values

    return {
        "close": closes[-count:] if len(closes) > count else closes,
        "open": opens[-count:] if len(opens) > count else opens,
        "high": highs[-count:] if len(highs) > count else highs,
        "low": lows[-count:] if len(lows) > count else lows,
        "volume": volumes[-count:] if len(volumes) > count else volumes,
    }
