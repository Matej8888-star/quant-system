"""Signal Generator — VCP + Dragon unified scan for standalone app."""
import sys, pickle, json
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd

PROJECT = Path(__file__).resolve().parent.parent
CORE = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(CORE))
sys.path.insert(0, str(PROJECT / "ai_quant"))


def load_cache_data():
    """Load kline cache for scanning."""
    paths = [
        PROJECT / "quant" / "cache" / "kline_all_qmt.pkl",
        PROJECT / "quant" / "cache" / "kline_all_bs.pkl",
    ]
    for p in paths:
        if p.exists():
            with open(p, "rb") as f:
                data = pickle.load(f)
            meta_path = PROJECT / "quant" / "cache" / "stock_meta.pkl"
            meta = {}
            if meta_path.exists():
                meta = pickle.load(open(meta_path, "rb"))
            return data, meta
    return {}, {}


def scan_vcp(data, meta, cfg, lookback=60):
    """VCP pattern scan."""
    from stock_monitor.strategy.vcp import detect_vcp

    signals = []
    for code, df in data.items():
        if len(df) < 150:
            continue
        df2 = df.tail(300).reset_index(drop=True)
        n = len(df2)
        best = None
        step_start = max(150, n - lookback)
        for i in range(step_start, n, 10):
            sub = df2.iloc[: i + 1]
            try:
                r = detect_vcp(sub, cfg)
                if r and r.get("score", 0) >= 30 and r.get("contractions", 0) >= 2:
                    if r.get("cup_drop", 0) < 0.20 or r.get("vol_decline", 0) < 0.25:
                        continue
                    ep = r["entry_price"]
                    m = meta.get(code, {})
                    fv = m.get("float_volume", 0)
                    mcap = float(ep * fv / 1e8) if fv > 0 else 0
                    if mcap < 20 or mcap > 500:
                        continue
                    cur = float(df2["close"].values[-1])
                    cup_low = r.get("cup_low", ep * 0.7)
                    if cur > ep * 1.05 or cur < cup_low * 0.95:
                        continue
                    r["code"] = code
                    r["name"] = str(m.get("name", ""))
                    r["sector"] = str(m.get("sector", ""))
                    r["market_cap"] = round(mcap, 1)
                    r["entry"] = round(ep, 2)
                    r["stop"] = round(ep * 0.94, 2)
                    r["t1"] = round(ep * 1.08, 2)
                    r["t2"] = round(ep * 1.25, 2)
                    r["contractions"] = r.get("contractions", 0)
                    r["cup_depth"] = round(r.get("cup_drop", 0) * 100, 1)
                    r["volume_contraction"] = round(r.get("vol_decline", 0), 1)
                    if best is None or i > best.get("_idx", 0):
                        r["_idx"] = i
                        best = r
            except Exception:
                pass
        if best:
            del best["_idx"]
            signals.append(best)
    signals.sort(key=lambda x: x["score"], reverse=True)
    return signals


def scan_dragon(data, meta, cfg, lookback=60):
    """Dragon (retreat) pattern scan."""
    from stock_monitor.strategy.retreat import detect_retreat_signal

    signals = []
    for code, df in data.items():
        if len(df) < 150:
            continue
        df2 = df.tail(300).reset_index(drop=True)
        n = len(df2)
        best = None
        step_start = max(150, n - lookback)
        for i in range(step_start, n, 10):
            sub = df2.iloc[: i + 1]
            try:
                r = detect_retreat_signal(sub, cfg)
                if r and r.get("score", 0) >= 70:
                    ep = r["entry_price"]
                    m = meta.get(code, {})
                    fv = m.get("float_volume", 0)
                    mcap = float(ep * fv / 1e8) if fv > 0 else 0
                    cur = float(df2["close"].values[-1])
                    if mcap < 10 or cur > ep * 1.12 or cur < ep * 0.82:
                        continue
                    limit_up = r.get("limit_up", {})
                    pullback = r.get("pullback", {})
                    stop = pullback.get("stop_loss", ep * 0.95)
                    r["code"] = code
                    r["name"] = str(m.get("name", ""))
                    r["sector"] = str(m.get("sector", ""))
                    r["market_cap"] = round(mcap, 1)
                    r["entry"] = round(ep, 2)
                    r["stop"] = round(stop, 2)
                    r["t1"] = round(stop * 1.1, 2)
                    r["t2"] = round(stop * 1.2, 2)
                    r["lu_date"] = str(limit_up.get("limit_up_date", ""))[:10]
                    r["lu_gain"] = limit_up.get("limit_up_gain", "")
                    r["pb_pct"] = round(pullback.get("pullback_pct", 0), 1)
                    r["vol_shrink"] = round(pullback.get("vol_shrink_ratio", 0) * 100, 1)
                    if best is None or i > best.get("_idx", 0):
                        r["_idx"] = i
                        best = r
            except Exception:
                pass
        if best:
            del best["_idx"]
            signals.append(best)
    signals.sort(key=lambda x: x["score"], reverse=True)
    return signals


def run_full_scan():
    """Run full VCP + Dragon scan. Returns (dragon_signals, vcp_signals)."""
    from stock_monitor.strategy.vcp import VCPConfig
    from stock_monitor.strategy.retreat import RetreatConfig

    data, meta = load_cache_data()
    if not data:
        return _mock_signals()

    vcp_cfg = VCPConfig(min_price=3.0, min_avg_volume=300000)
    dragon_cfg = RetreatConfig(min_score_filter=70)

    vcp = scan_vcp(data, meta, vcp_cfg)
    dragon = scan_dragon(data, meta, dragon_cfg)

    return dragon, vcp


def _mock_signals():
    """Mock signals when no cache available."""
    return [
        {
            "code": "000807", "name": "云铝股份", "score": 90,
            "entry": 31.99, "stop": 30.39, "t1": 33.43, "t2": 36.47,
            "market_cap": 1109, "lu_date": "2026-03-30", "lu_gain": 9.5,
            "pb_pct": 3.3, "vol_shrink": 52.0,
        },
        {
            "code": "301112", "name": "信安世纪", "score": 85,
            "entry": 36.10, "stop": 34.30, "t1": 37.72, "t2": 41.15,
            "market_cap": 40, "lu_date": "2026-04-27", "lu_gain": 11.63,
            "pb_pct": 5.5, "vol_shrink": 38.0,
        },
    ], [
        {
            "code": "300448", "name": "仁智科技", "score": 55,
            "entry": 8.16, "stop": 7.67, "t1": 8.81, "t2": 10.20,
            "market_cap": 52, "contractions": 2, "cup_depth": 43.5,
            "volume_contraction": 30.5,
        },
    ]
