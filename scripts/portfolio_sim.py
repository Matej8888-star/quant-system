"""Realistic portfolio simulator with capital constraints.

Tests different allocation strategies between Dragon and VCP.
"""
import pickle, time, numpy as np
from collections import defaultdict

t0 = time.time()
print("Loading...")
with open('quant/cache/kline_all_bs.pkl', 'rb') as f: all_data = pickle.load(f)
with open('quant/cache/stock_meta.pkl', 'rb') as f: meta = pickle.load(f)

from stock_monitor.strategy.vcp import detect_vcp, VCPConfig
from stock_monitor.strategy.retreat import detect_retreat_signal, RetreatConfig

# Scan both strategies
cfg_v = VCPConfig(); cfg_r = RetreatConfig()
vcp_sigs = []; ret_sigs = []

for code, df in all_data.items():
    if len(df) < 150: continue
    df = df.copy(); df['date'] = df['date'].astype(str)
    mask = (df['date'] >= '20200101') & (df['date'] <= '20260501')
    df = df[mask].reset_index(drop=True)
    if len(df) < 150: continue
    m = meta.get(code, {}); fv = m.get('float_volume', 0)

    for i in range(150, len(df), 15):
        sub = df.iloc[:i+1]
        try:
            r = detect_vcp(sub, cfg_v)
            if r and r['score'] >= 30 and r['contractions'] >= 1 and r['cup_drop'] >= 15 and r['vol_decline'] >= 15:
                ep = r['entry_price']; mcap = float(ep * fv / 1e8) if fv > 0 else 0
                if mcap >= 10: vcp_sigs.append({'code': code, 'date': str(df['date'].iloc[i]), 'entry': ep, 'score': r['score']})
        except: pass
        try:
            r2 = detect_retreat_signal(sub, cfg_r)
            if r2 and r2['score'] >= cfg_r.min_score_filter:
                mcap = float(sub['close'].values[-1] * fv / 1e8) if fv > 0 else 0
                pb = r2.get('pullback', {})
                if mcap >= 10: ret_sigs.append({'code': code, 'date': str(df['date'].iloc[i]), 'entry': pb.get('entry_price', 0), 'score': r2['score']})
        except: pass

# Dedup retreat
ret_sigs.sort(key=lambda x: (x['code'], x.get('limit_up_date', x['date'])))
ret_uniq = []; seen = set()
for s in ret_sigs:
    key = (s['code'], s.get('limit_up_date', s['date']))
    if key not in seen: seen.add(key); ret_uniq.append(s)

print(f"Dragon: {len(ret_uniq)} | VCP: {len(vcp_sigs)}")

# ---- Simulate with realistic capital management ----
def sim_trade(sig, df, targets, trail, max_h):
    si = None
    for i, d in enumerate(df['date'].astype(str).values):
        if d == sig['date']: si = i; break
    if si is None or si + 2 >= len(df): return None
    close = df['close'].values; high = df['high'].values
    low = df['low'].values; open_p = df['open'].values
    ei, ep = si + 1, open_p[si + 1]
    if ep <= 0: return None
    ret_d1 = (close[ei] - ep) / ep * 100 if ei < len(df) else 0
    sm = 1.0 + ret_d1 / 6.0; sm = max(0.3, min(2.0, sm))
    hist = df.iloc[max(0, si - 20):si + 1]
    if len(hist) >= 14:
        h = hist['high'].values; l = hist['low'].values; c = hist['close'].values
        tr = [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, len(h))]
        stop_px = max(ep - np.mean(tr[-14:]) * 2.5, ep * 0.92)
    else: stop_px = ep * 0.92
    highest = ep; sold = [False] * len(targets); parts = []
    for j in range(1, min(max_h, len(df) - ei)):
        idx = ei + j
        if high[idx] > highest: highest = high[idx]
        for ti in range(len(targets)):
            if not sold[ti] and high[idx] >= ep * (1 + targets[ti][0]):
                parts.append(targets[ti][0] * targets[ti][1]); sold[ti] = True
        if low[idx] <= max(stop_px, highest * (1 - trail)):
            rem = 1.0 - sum(targets[i][1] for i in range(len(targets)) if sold[i])
            parts.append((max(stop_px, highest * (1 - trail)) - ep) / ep * rem)
            return sum(parts) * sm, j
    else:
        last = min(ei + max_h - 1, len(df) - 1)
        rem = 1.0 - sum(targets[i][1] for i in range(len(targets)) if sold[i])
        parts.append((close[last] - ep) / ep * rem)
        return sum(parts) * sm, max_h

# Simulate all trades with dates and hold periods
all_trades = []
for sig in ret_uniq:
    df = all_data.get(sig['code'])
    if df is None: continue
    result = sim_trade(sig, df, [(0.05, 0.5), (0.12, 0.5)], 0.12, 11)
    if result:
        all_trades.append({'type': 'Dragon', 'pnl': result[0], 'hold': result[1],
                          'entry_date': sig['date']})

for sig in vcp_sigs:
    df = all_data.get(sig['code'])
    if df is None: continue
    result = sim_trade(sig, df, [(0.08, 1/3), (0.25, 1/3)], 0.15, 36)
    if result:
        all_trades.append({'type': 'VCP', 'pnl': result[0], 'hold': result[1],
                          'entry_date': sig['date']})

all_trades.sort(key=lambda x: x['entry_date'])

# Portfolio simulation: fixed capital, max 5 concurrent positions, 20% per position
def run_portfolio(trades, capital=100000, pos_pct=0.25):
    """Simple sequential compounding: one trade at a time, reinvest."""
    cash = capital
    n = 0
    for t in trades:
        alloc = cash * pos_pct
        pnl_return = t['pnl'] * alloc  # pnl is fraction (0.03 = +3%)
        cash += pnl_return
        n += 1
    return cash, n

# Test different configs
configs = [
    ('Dragon only', [t for t in all_trades if t['type']=='Dragon']),
    ('VCP only', [t for t in all_trades if t['type']=='VCP']),
    ('Combined', all_trades),
]

print(f"\n{'='*55}")
print(f"Portfolio Simulation (100k initial, 25% per trade, compound)")
print(f"{'='*55}")
print(f"{'Strategy':<20} {'Final':>10} {'Return':>8} {'CAGR':>8} {'Trades':>6}")
print("-" * 55)

for label, trades in configs:
    final, n = run_portfolio(trades, 100000, 0.25)
    cagr = (final/100000)**(1/6.5) - 1
    print(f"  {label:<20} {final:>10,.0f} {(final/100000-1)*100:>+7.1f}% {cagr*100:>+7.1f}% {n:>6}")

# Standalone comparison
d_pnls = [t['pnl'] for t in all_trades if t['type'] == 'Dragon']
v_pnls = [t['pnl'] for t in all_trades if t['type'] == 'VCP']

print(f"\nStandalone:")
for name, pnls in [('Dragon', d_pnls), ('VCP', v_pnls), ('Combined', d_pnls + v_pnls)]:
    p = np.array(pnls)
    n = len(p); nw = np.sum(p > 0)
    ws = np.sum(p[p > 0]); ls = abs(np.sum(p[p <= 0]))
    pf = ws / ls if ls > 0 else 0
    print(f"  {name}: n={n} WR={nw/n*100:.0f}% PF={pf:.2f} Avg={np.mean(p):+.2f}% /yr={n//6}")

print(f"\nTime: {time.time()-t0:.0f}s")
