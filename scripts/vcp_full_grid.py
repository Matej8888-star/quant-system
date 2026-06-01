"""VCP full optimization grid — measure impact of each dimension."""
import pickle, time, numpy as np
from itertools import product

t0 = time.time()
print("Loading and scanning VCP...")
with open('quant/cache/kline_all_bs.pkl', 'rb') as f: all_data = pickle.load(f)
with open('quant/cache/stock_meta.pkl', 'rb') as f: meta = pickle.load(f)
sh_idx = __import__('pandas').read_pickle('quant/cache/sh_index.pkl')
sh_idx = sh_idx.sort_values('date')
ci = sh_idx['close'].values; di = sh_idx['date'].values
ma60 = np.full(len(ci), np.nan)
for i in range(59, len(ci)): ma60[i] = np.mean(ci[i-59:i+1])
regime = {}
for i in range(60, len(ci)):
    d = str(di[i])
    if not np.isnan(ma60[i]):
        if ci[i] > ma60[i]: regime[d] = 'bull'
        elif ci[i] < ma60[i]: regime[d] = 'bear'
        else: regime[d] = 'sideways'

from stock_monitor.strategy.vcp import detect_vcp, VCPConfig

cfg = VCPConfig()
signals = []
for code, df in all_data.items():
    if len(df) < 150: continue
    df = df.copy(); df['date'] = df['date'].astype(str)
    mask = (df['date'] >= '20200101') & (df['date'] <= '20260501')
    df = df[mask].reset_index(drop=True)
    if len(df) < 150: continue
    m = meta.get(code, {}); fv = m.get('float_volume', 0)
    for i in range(150, len(df), 10):
        sub = df.iloc[:i+1]
        try:
            result = detect_vcp(sub, cfg)
            if result and result['score'] >= 30:
                result['code'] = code
                result['date'] = str(df['date'].iloc[i])
                result['market_cap'] = float(result['entry_price'] * fv / 1e8) if fv > 0 else 0
                result['regime'] = regime.get(result['date'], 'sideways')
                signals.append(result)
        except: pass

# Base filter
base = [s for s in signals if s['contractions']>=2 and s['cup_drop']>=20 and s['vol_decline']>=25 and s['market_cap']>=20 and s['market_cap']<=500]
print(f"Base signals: {len(base)}")

# Extract trade data once per signal
def get_trade_data(sig):
    code = sig['code']
    df = all_data.get(code)
    if df is None: return None
    df = df.copy(); df['date'] = df['date'].astype(str)
    matches = df[df['date'] == sig['date']]
    if matches.empty: return None
    si = matches.index[0]; n = len(df)
    if si >= n-3: return None
    return df, si, n

# Simulate one trade with given entry/exit params
def sim_one(df, si, n, entry_mode, exit_mode, params):
    close = df['close'].values; high = df['high'].values
    low = df['low'].values; open_p = df['open'].values
    sig_close = close[si]

    # Entry
    if entry_mode == 'next_open':
        if si+1 >= n: return None
        ei, ep = si+1, open_p[si+1]
    elif entry_mode == 'first_red':
        found = False
        for j in range(1, 4):
            if si+j >= n: break
            if close[si+j] < close[si+j-1] and close[si+j] >= sig_close*0.95:
                ei, ep = si+j, close[si+j]; found = True; break
        if not found: return None
    elif entry_mode == 'signal_close':
        ei, ep = si, sig_close
    else:
        return None

    if ep <= 0: return None

    # ATR stop
    hist = df.iloc[max(0,si-20):si+1]
    if len(hist) >= 14:
        h=hist['high'].values; l=hist['low'].values; c=hist['close'].values
        tr=[max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) for i in range(1,len(h))]
        atr=np.mean(tr[-14:])
        init_stop = ep - atr*2.5
    else:
        init_stop = ep*0.92
    stop = max(init_stop, ep*0.92)

    # Exit
    if exit_mode == 'fixed':
        target = ep * (1 + params.get('tgt', 0.20))
        max_hold = params.get('max_hold', 25)
        highest = ep
        for j in range(1, min(max_hold+1, n-ei)):
            idx = ei + j
            if high[idx] > highest: highest = high[idx]
            if low[idx] <= stop: return (stop-ep)/ep, j, 'stop', (highest-ep)/ep
            if high[idx] >= target: return (target-ep)/ep, j, 'target', (highest-ep)/ep
        last = min(ei+max_hold, n-1)
        return (close[last]-ep)/ep, max_hold, 'time', (highest-ep)/ep

    elif exit_mode == 'partial':
        t1 = params.get('t1', 0.15); t2 = params.get('t2', 0.30)
        trail_pct = params.get('trail', 0.10)
        max_hold = params.get('max_hold', 30)
        highest = ep; sold_t1 = sold_t2 = False; parts = []
        for j in range(1, min(max_hold+1, n-ei)):
            idx = ei + j
            if high[idx] > highest: highest = high[idx]
            if not sold_t1 and high[idx] >= ep*(1+t1):
                parts.append(t1/3); sold_t1 = True
            if not sold_t2 and high[idx] >= ep*(1+t2):
                parts.append(t2/3); sold_t2 = True
            trail_stop = highest*(1-trail_pct)
            if low[idx] <= max(stop, trail_stop):
                parts.append((max(stop,trail_stop)-ep)/ep/3)
                return sum(parts), j, 'partial', (highest-ep)/ep
        last = min(ei+max_hold, n-1)
        rem = 1.0 - (1/3 if sold_t1 else 0) - (1/3 if sold_t2 else 0)
        parts.append((close[last]-ep)/ep*rem)
        return sum(parts), max_hold, 'partial', (highest-ep)/ep

    elif exit_mode == 'trail':
        trail_pct = params.get('trail', 0.08)
        max_hold = params.get('max_hold', 25)
        highest = ep
        for j in range(1, min(max_hold+1, n-ei)):
            idx = ei + j
            if high[idx] > highest: highest = high[idx]
            if low[idx] <= max(stop, highest*(1-trail_pct)):
                return (max(stop, highest*(1-trail_pct))-ep)/ep, j, 'trail', (highest-ep)/ep
        last = min(ei+max_hold, n-1)
        return (close[last]-ep)/ep, max_hold, 'time', (highest-ep)/ep

    return None

def compute_metrics(trade_results):
    pnls = [t[0]*100 for t in trade_results]
    n = len(pnls)
    if n == 0: return {'n':0}
    wins = [p for p in pnls if p>0]; losses = [abs(p) for p in pnls if p<=0]
    wr = len(wins)/n*100
    aw = np.mean(wins) if wins else 0; al = np.mean(losses) if losses else 0
    ws = sum(wins); ls = sum(losses)
    pf = ws/ls if ls>0 else 0
    return {'n':n, 'wr':round(wr,1), 'aw':round(aw,2), 'al':round(al,2),
            'pf':round(pf,2), 'ret':round(sum(pnls),2), 'avg_hold':round(np.mean([t[1] for t in trade_results]),1),
            'max_fav':round(np.mean([t[3]*100 for t in trade_results if t[3]]),2) if trade_results else 0}

# ── Full grid ──
print("\nRunning optimization grid...")

grid = {
    'entry': ['next_open', 'first_red', 'signal_close'],
    'exit': ['fixed', 'partial', 'trail'],
    'exit_params': [
        {},  # will be filled per exit mode
    ],
}

# Define exit param combos
exit_combos = [
    ('fixed', {'tgt': 0.20, 'max_hold': 25}, 'Fixed 20%/25d'),
    ('fixed', {'tgt': 0.25, 'max_hold': 30}, 'Fixed 25%/30d'),
    ('partial', {'t1':0.10,'t2':0.20,'trail':0.08,'max_hold':30}, 'Part 10/20+trail8'),
    ('partial', {'t1':0.15,'t2':0.30,'trail':0.10,'max_hold':30}, 'Part 15/30+trail10'),
    ('partial', {'t1':0.20,'t2':0.35,'trail':0.12,'max_hold':35}, 'Part 20/35+trail12'),
    ('trail', {'trail':0.08,'max_hold':25}, 'Trail 8%/25d'),
    ('trail', {'trail':0.12,'max_hold':30}, 'Trail 12%/30d'),
]

# Filter variants
filter_sets = [
    ('Standard (227)', base),
    ('Strict (contr>=3)', [s for s in base if s['contractions']>=3]),
    ('Bear only', [s for s in base if s['regime']=='bear']),
    ('Bear+Sideways', [s for s in base if s['regime']!='bull']),
]

all_results = []
for filter_name, sig_set in filter_sets:
    if len(sig_set) < 10: continue
    for entry_mode in ['next_open', 'first_red', 'signal_close']:
        for exit_mode, exit_params, exit_label in exit_combos:
            trades = []
            for sig in sig_set:
                td = get_trade_data(sig)
                if td is None: continue
                df, si, n = td
                r = sim_one(df, si, n, entry_mode, exit_mode, exit_params)
                if r is not None:
                    trades.append(r)
            m = compute_metrics(trades)
            if m['n'] < 10: continue
            all_results.append({
                'config': f"{filter_name} | {entry_mode} | {exit_label}",
                **m,
                'filter': filter_name,
                'entry': entry_mode,
                'exit': exit_label,
            })

# ── Report: best of each dimension ──
import pandas as pd
df_r = pd.DataFrame(all_results)
print(f"\nTotal combos tested: {len(df_r)}")

# Top 10 overall
print(f"\n{'='*95}")
print("TOP 20 CONFIGURATIONS (by PF)")
print(f"{'='*95}")
top = df_r.nlargest(20, 'pf')
for i, (_, r) in enumerate(top.iterrows()):
    print(f"  {i+1:>2}. PF={r['pf']:.2f} WR={r['wr']:.1f}% Ret={r['ret']:+.0f}% aw={r['aw']:+.1f}% al={r['al']:+.1f}% maxFav={r['max_fav']:+.1f}%")
    print(f"      {r['config']}")

# Dimension impact analysis
print(f"\n{'='*95}")
print("DIMENSION IMPACT ANALYSIS (avg PF by dimension value)")
print(f"{'='*95}")

for dim in ['entry', 'exit', 'filter']:
    print(f"\n--- {dim.upper()} ---")
    grouped = df_r.groupby(dim).agg(pf_mean=('pf','mean'), pf_max=('pf','max'),
                                     wr_mean=('wr','mean'), n=('n','sum'),
                                     ret_mean=('ret','mean')).round(2)
    grouped = grouped.sort_values('pf_mean', ascending=False)
    for val, row in grouped.iterrows():
        print(f"  {val:<30s} avgPF={row['pf_mean']:.2f} maxPF={row['pf_max']:.2f} avgWR={row['wr_mean']:.1f}% avgRet={row['ret_mean']:+.0f}% n={int(row['n'])}")

# Cross: best entry x best exit
print(f"\n{'='*95}")
print("CROSS ANALYSIS: Entry x Exit (PF heatmap, standard filter)")
print(f"{'='*95}")
std = df_r[df_r['filter']=='Standard (227)']
entries = ['next_open', 'first_red', 'signal_close']
exits = std['exit'].unique()
header = "Entry/Exit"
print(f"{header:<20}", end='')
for e in exits: print(f"{e:>18}", end='')
print()
for entry in entries:
    print(f"{entry:<20}", end='')
    for ex in exits:
        sub = std[(std['entry']==entry)&(std['exit']==ex)]
        if len(sub) > 0:
            best = sub.loc[sub['pf'].idxmax()]
            print(f"  PF={best['pf']:.2f}/WR={best['wr']:.0f}%", end='')
        else:
            print(f"  {'--':>18}", end='')
    print()

print(f"\nTime: {time.time()-t0:.0f}s")
