"""Retreat 分时精确入场 — intraday recovery confirmation + dynamic position sizing.

Logic:
  1. Detect limit-up + pullback on daily data (already done)
  2. On entry day, monitor 5-min bars for recovery confirmation:
     - Price bounces off MA support
     - Volume starts expanding
     - Close > open (bullish bar)
  3. Enter at the confirmed bar close
  4. Position size = base_position * (ATR_multiplier) * (volume_quality)
"""
import sys, json, time
from pathlib import Path
from datetime import datetime

PROJECT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64")

import numpy as np
import requests
from xtquant import xtdata


def compute_entry_params(code, qc, entry_px):
    """Compute position size and stop based on ATR."""
    try:
        # Get 14-day daily ATR
        daily = xtdata.get_market_data(["close","high","low"], [qc], "1d", "", "", count=20, fill_data=True)
        if "close" not in daily or qc not in daily["close"].index: return None

        closes = daily["close"].loc[qc].values
        highs = daily["high"].loc[qc].values
        lows = daily["low"].loc[qc].values

        tr_list = []
        for i in range(1, len(closes)):
            tr = max(highs[i]-lows[i], abs(highs[i]-closes[i-1]), abs(lows[i]-closes[i-1]))
            tr_list.append(tr)

        atr_14 = np.mean(tr_list[-14:]) if len(tr_list) >= 14 else entry_px * 0.03
        atr_pct = atr_14 / entry_px

        # Position sizing: risk 2% of capital per trade
        # Position = 2% of capital / (entry - stop)
        stop = max(entry_px * 0.94, entry_px - atr_14 * 2.0)
        risk_per_share = entry_px - stop
        capital_risk = 0.02  # 2% risk per trade
        position_pct = min(0.30, capital_risk / max(risk_per_share / entry_px, 0.01))

        # Adjust for volatility: high vol = smaller position
        if atr_pct > 0.05:
            position_pct *= 0.7
        elif atr_pct > 0.03:
            position_pct *= 0.85

        return {
            "entry_price": round(entry_px, 2),
            "stop_loss": round(stop, 2),
            "stop_pct": round((1 - stop / entry_px) * 100, 1),
            "t1_target": round(entry_px * 1.05, 2),
            "t2_target": round(entry_px * 1.08, 2),
            "position_pct": round(position_pct * 100, 1),
            "atr_pct": round(atr_pct * 100, 2),
        }
    except Exception:
        return None


def check_intraday_recovery(code, qc, prev_close):
    """Check 5-min bars for recovery confirmation after pullback."""
    today = datetime.now().strftime("%Y%m%d")
    try:
        raw = xtdata.get_market_data(
            ["close","open","high","low","volume"], [qc], "5m", today, today, fill_data=True
        )
        if "close" not in raw or qc not in raw["close"].index: return None

        closes = raw["close"].loc[qc].values
        opens = raw["open"].loc[qc].values
        highs = raw["high"].loc[qc].values
        lows = raw["low"].loc[qc].values
        vols = raw["volume"].loc[qc].values
        n_bars = len(closes)
        if n_bars < 10: return None

        # Check last 3 bars for recovery signal:
        # 1. Bar is bullish (close > open)
        # 2. Volume > recent 5-bar average
        # 3. Price near day high (strength)
        # 4. Price above VWAP
        vwap = np.average(closes, weights=vols) if vols.sum() > 0 else closes[-1]

        for offset in [0, 1]:
            idx = n_bars - 1 - offset
            if idx < 5: continue

            bar_close = closes[idx]
            bar_open = opens[idx]
            bar_high = highs[idx]
            bar_vol = vols[idx]
            vol_avg = np.mean(vols[max(0, idx-4):idx+1])

            # Recovery conditions
            bullish = bar_close > bar_open
            vol_expanding = bar_vol > vol_avg * 1.2
            strength = (bar_close - bar_open) / (bar_high - bar_open + 0.001) > 0.4
            above_vwap = bar_close > vwap
            gain_from_prev = (bar_close - prev_close) / prev_close * 100

            if bullish and vol_expanding and strength and above_vwap and gain_from_prev > 0:
                return {
                    "bar_idx": idx,
                    "entry_price": round(bar_close, 2),
                    "bar_time": f"{9+idx//12:02d}:{(idx%12)*5:02d}",
                    "gain_from_close": round(gain_from_prev, 2),
                    "vol_ratio": round(bar_vol / vol_avg, 2) if vol_avg > 0 else 0,
                }

        return None
    except Exception:
        return None


if __name__ == "__main__":
    # Test: load retreat signals and check intraday recovery
    xtdata.connect()
    import pickle
    with open('quant/cache/kline_all_qmt.pkl', 'rb') as f: all_data = pickle.load(f)
    with open('quant/cache/stock_meta.pkl', 'rb') as f: meta = pickle.load(f)

    from stock_monitor.strategy.retreat import detect_retreat_signal, RetreatConfig
    cfg = RetreatConfig()

    print("Scanning Retreat signals + intraday confirmation...")
    found = 0
    for code, df in all_data.items():
        if len(df) < 150: continue
        df = df.copy(); df['date'] = df['date'].astype(str)
        df = df.tail(200).reset_index(drop=True)
        if len(df) < 50: continue

        r = detect_retreat_signal(df, cfg)
        if not r or r['score'] < 50: continue

        qc = f"{code}.SH" if code.startswith(("6", "5")) else f"{code}.SZ"
        pb = r.get('pullback', {})
        entry_px = pb.get('entry_price', 0)

        # Get prev close for intraday check
        prev_close = entry_px  # approximate
        if prev_close <= 0: continue

        intraday = check_intraday_recovery(code, qc, prev_close)
        params = compute_entry_params(code, qc, entry_px)

        found += 1
        if intraday:
            print(f"\n  {code} {meta.get(code,{}).get('name','')} | Score:{r['score']:.0f}")
            print(f"  Intraday CONFIRMED at {intraday['entry_price']:.2f} ({intraday['bar_time']})")
            if params:
                print(f"  Stop:{params['stop_loss']:.2f} | Pos:{params['position_pct']}% | T1:{params['t1_target']:.2f} | T2:{params['t2_target']:.2f}")
        else:
            print(f"  {code} Retreat signal found but intraday NOT confirmed yet")
        if found >= 5: break

    print(f"\nTotal retreat signals: {found}")
