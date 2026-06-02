"""尾盘 — fast backtest + optimize using sampled data."""
import pickle, time, numpy as np
from itertools import product

t0 = time.time()
print("Loading...")
with open('quant/cache/kline_all_bs.pkl', 'rb') as f: all_data = pickle.load(f)
with open('quant/cache/stock_meta.pkl', 'rb') as f: meta = pickle.load(f)

# Sample 2000 stocks
np.random.seed(42)
codes = sorted(all_data.keys())
sampled = np.random.choice(codes, min(2000, len(codes)), replace=False)
data = {c: all_data[c] for c in sampled}
print(f"Sampled: {len(data)} stocks")

from stock_monitor.strategy.tail_market import (
    TailMarketConfig, detect_mode1, detect_mode2, detect_mode3
)

# Pick 40 scan dates (monthly-ish)
all_dates = set()
for df in data.values():
    if len(df) > 200:
        all_dates.update(df['date'].astype(str).values)
scan_dates = sorted(all_dates)[250::22]  # Monthly from year 1
scan_dates = scan_dates[:40]
print(f"Scan dates: {len(scan_dates)}")

# Scan ONCE
def fast_scan(cfg=TailMarketConfig()):
    sigs = []
    for date_str in scan_dates:
        for code, df in data.items():
            if len(df) < 50: continue
            df = df.copy(); df['date'] = df['date'].astype(str)
            mask = df['date'] <= date_str
            df = df[mask].tail(60)
            if len(df) < 30: continue
            m = meta.get(code, {}); fv = m.get('float_volume', 0)
            for detector in [detect_mode1, detect_mode2, detect_mode3]:
                try:
                    sig = detector(df, cfg)
                    if sig:
                        close = df['close'].values[-1]
                        mcap = float(close * fv / 1e8) if fv > 0 else 0
                        if mcap < 5: continue
                        sig['code'] = code; sig['date'] = date_str
                        sigs.append(sig)
                except: pass
    return sigs

def sim_trades(sigs, exit_mode='next_open', tp=0.03, sl=-0.03):
    trades = []
    for sig in sigs:
        code = sig['code']
        df = all_data.get(code)
        if df is None: continue
        df = df.copy(); df['date'] = df['date'].astype(str)
        matches = df[df['date'] == sig['date']]
        if matches.empty: continue
        si = matches.index[0]; n = len(df)
        if si + 1 >= n: continue
        ep = sig['entry_price']

        if exit_mode == 'next_open':
            exit_px = df['open'].values[si + 1]
        elif exit_mode == 'intraday':
            ei = si + 1
            day_high = df['high'].values[ei]
            day_low = df['low'].values[ei]
            if day_low <= ep * (1 + sl):
                exit_px = ep * (1 + sl)
            elif day_high >= ep * (1 + tp):
                exit_px = ep * (1 + tp)
            else:
                exit_px = df['close'].values[ei]
        else:
            exit_px = df['close'].values[si + 1]

        pnl = (exit_px - ep) / ep * 100
        trades.append(pnl)
    return trades

def metrics(trades):
    p = np.array(trades)
    n = len(p); nw = np.sum(p > 0)
    wr = nw / n * 100 if n > 0 else 0
    ws = np.sum(p[p > 0]); ls = abs(np.sum(p[p <= 0]))
    pf = ws / ls if ls > 0 else 0
    return n, wr, pf, np.mean(p)

print("\nScanning baseline...")
baseline = fast_scan()
print(f"Signals: {len(baseline)} — M1:{sum(1 for s in baseline if s['mode']=='M1_breakout')} M2:{sum(1 for s in baseline if s['mode']=='M2_pullback')} M3:{sum(1 for s in baseline if s['mode']=='M3_consolidation')}")

# Round 1: Exit optimization
print("\n--- Exit sweep ---")
best = None
for em in ['next_open', 'intraday']:
    for tp in [0.02, 0.03, 0.05]:
        for sl in [-0.02, -0.03, -0.05]:
            t = sim_trades(baseline, em, tp, sl)
            n, wr, pf, avg = metrics(t)
            if n < 50: continue
            if best is None or pf > best[4]:
                best = (em, tp, sl, n, pf, wr, avg)

print(f"Best exit: {best[0]} tp={best[1]*100:.0f}% sl={abs(best[2])*100:.0f}% PF={best[4]:.2f} WR={best[5]:.1f}% n={best[3]}")

# Round 2: Score filter
print("\n--- Score threshold ---")
best_em, best_tp, best_sl = best[0], best[1], best[2]
for th in [0, 30, 40, 50, 60]:
    filt = [s for s in baseline if s['score'] >= th]
    if len(filt) < 30: continue
    t = sim_trades(filt, best_em, best_tp, best_sl)
    n, wr, pf, avg = metrics(t)
    print(f"  Score>={th}: n={n:>5} WR={wr:>5.1f}% PF={pf:>5.2f} Avg={avg:>+.2f}%")

# Round 3: Per-mode best config
print("\n--- Per-mode best ---")
for mode in ['M1_breakout', 'M2_pullback', 'M3_consolidation']:
    mode_sigs = [s for s in baseline if s['mode'] == mode]
    if len(mode_sigs) < 30:
        print(f"  {mode}: too few signals ({len(mode_sigs)})")
        continue
    t = sim_trades(mode_sigs, best_em, best_tp, best_sl)
    n, wr, pf, avg = metrics(t)
    print(f"  {mode}: n={n} WR={wr:.1f}% PF={pf:.2f} Avg={avg:+.2f}%")

# Round 4: M2 parameter optimization (best mode from Round 3 if it shows promise)
print("\n--- M1 param grid (narrow) ---")
best_pf = 0; best_cfg = None
for gain_min in [1.0, 1.5, 2.0]:
    for vol_r in [1.2, 1.5, 1.8]:
        for close_p in [0.6, 0.7, 0.8]:
            cfg = TailMarketConfig(m1_gain_min=gain_min, m1_vol_ratio=vol_r, m1_close_position=close_p)
            m1s = []
            for date_str in scan_dates:
                for code, df in data.items():
                    if len(df) < 50: continue
                    df = df.copy(); df['date'] = df['date'].astype(str)
                    mask = df['date'] <= date_str
                    df = df[mask].tail(60)
                    if len(df) < 30: continue
                    m = meta.get(code, {}); fv = m.get('float_volume', 0)
                    try:
                        sig = detect_mode1(df, cfg)
                        if sig:
                            c = df['close'].values[-1]; mcap = float(c * fv / 1e8) if fv > 0 else 0
                            if mcap < 5: continue
                            sig['code'] = code; sig['date'] = date_str; m1s.append(sig)
                    except: pass
            if len(m1s) < 30: continue
            t = sim_trades(m1s, best_em, best_tp, best_sl)
            n, wr, pf, avg = metrics(t)
            if pf > best_pf:
                best_pf = pf; best_cfg = (gain_min, vol_r, close_p, n, wr, pf, avg)

if best_cfg:
    print(f"  Best M1: gain>={best_cfg[0]}% vol>{best_cfg[1]}x close>{best_cfg[2]:.1f}")
    print(f"    n={best_cfg[3]} WR={best_cfg[4]:.1f}% PF={best_cfg[5]:.2f} Avg={best_cfg[6]:+.2f}%")

# Round 5: Combined strategy with optimized params
print("\n--- Final: optimized combined strategy ---")
opt_cfg = TailMarketConfig(
    m1_gain_min=1.5, m1_gain_max=5.0, m1_vol_ratio=1.5, m1_close_position=0.7,
    m2_gain_min=-1.0, m2_gain_max=3.0, m2_vol_ratio_max=0.7, m2_close_position=0.5,
    m3_gain_min=1.0, m3_gain_max=6.0, m3_amplitude_max=2.5, m3_close_position=0.6,
)
opt_sigs = fast_scan(opt_cfg)
print(f"Optimized signals: {len(opt_sigs)}")
opt_trades = sim_trades(opt_sigs, best_em, best_tp, best_sl)
n, wr, pf, avg = metrics(opt_trades)
print(f"  n={n} WR={wr:.1f}% PF={pf:.2f} Avg={avg:+.2f}% Total={np.sum(opt_trades):+.0f}%")

# Yearly
yearly = {}
for i, s in enumerate(opt_sigs):
    yr = s['date'][:4]
    yearly[yr] = yearly.get(yr, {'n': 0, 'wins': 0, 'pnl': 0})
    yearly[yr]['n'] += 1
    if len(opt_trades) > i and opt_trades[i] > 0:
        yearly[yr]['wins'] += 1
        yearly[yr]['pnl'] += opt_trades[i]
    elif len(opt_trades) > i:
        yearly[yr]['pnl'] += opt_trades[i]

print(f"\nYearly:")
for yr in sorted(yearly):
    y = yearly[yr]
    wr = y['wins'] / y['n'] * 100 if y['n'] > 0 else 0
    print(f"  {yr}: n={y['n']} WR={wr:.1f}% PnL={y['pnl']:+.1f}%")

print(f"\nTime: {time.time()-t0:.0f}s")
