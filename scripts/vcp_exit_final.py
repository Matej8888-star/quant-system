"""VCP exit parameter grid — fixed simulator, correct partial take-profit logic."""
import pickle, time, numpy as np, pandas as pd, re

t0 = time.time()
print("Loading...")
with open('quant/cache/kline_all_bs.pkl', 'rb') as f: all_data = pickle.load(f)
with open('quant/cache/stock_meta.pkl', 'rb') as f: meta = pickle.load(f)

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
            r = detect_vcp(sub, cfg)
            if r and r['score'] >= 30:
                r['code'] = code; r['date'] = str(df['date'].iloc[i])
                r['market_cap'] = float(r['entry_price']*fv/1e8) if fv>0 else 0
                signals.append(r)
        except: pass

base = [s for s in signals if s['contractions']>=2 and s['cup_drop']>=20 and
        s['vol_decline']>=25 and s['market_cap']>=20 and s['market_cap']<=500]
print(f"Signals: {len(base)}")

def sim_partial(targets, trail_pct, max_hold=35):
    """targets: list of (profit_target, fraction_to_sell). Remaining gets trailing stop."""
    trades = []
    for sig in base:
        code = sig['code']
        df = all_data.get(code)
        if df is None: continue
        df = df.copy(); df['date'] = df['date'].astype(str)
        matches = df[df['date'] == sig['date']]
        if matches.empty: continue
        si = matches.index[0]; n = len(df)
        if si >= n-3: continue

        close = df['close'].values; high = df['high'].values
        low = df['low'].values; open_p = df['open'].values

        # T+1 entry
        if si+1 >= n: continue
        ei, ep = si+1, open_p[si+1]
        if ep <= 0: continue

        # ATR initial stop
        hist = df.iloc[max(0,si-20):si+1]
        if len(hist) >= 14:
            h=hist['high'].values; l=hist['low'].values; c=hist['close'].values
            tr=[max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) for i in range(1,len(h))]
            atr=np.mean(tr[-14:])
            init_stop = ep - atr*2.5
        else:
            init_stop = ep*0.92
        stop = max(init_stop, ep*0.92)

        highest = ep
        sold = [False] * len(targets)
        pnl_parts = []

        for j in range(1, min(max_hold+1, n-ei)):
            idx = ei + j
            if high[idx] > highest:
                highest = high[idx]

            # Check each target
            for ti, (tgt, frac) in enumerate(targets):
                if not sold[ti] and high[idx] >= ep * (1 + tgt):
                    pnl_parts.append(tgt * frac)
                    sold[ti] = True

            # Trailing stop on remaining
            trail_stop = highest * (1 - trail_pct)
            current_stop = max(stop, trail_stop)
            if low[idx] <= current_stop:
                remaining_frac = 1.0 - sum(targets[i][1] for i in range(len(targets)) if sold[i])
                pnl_parts.append((current_stop - ep) / ep * remaining_frac)
                total_pnl = sum(pnl_parts)
                trades.append(total_pnl * 100)
                break
        else:
            # Time stop
            last = min(ei+max_hold, n-1)
            remaining_frac = 1.0 - sum(targets[i][1] for i in range(len(targets)) if sold[i])
            pnl_parts.append((close[last] - ep) / ep * remaining_frac)
            total_pnl = sum(pnl_parts)
            trades.append(total_pnl * 100)

    pnls = np.array(trades)
    n = len(pnls); nw = np.sum(pnls>0)
    wr = nw/n*100 if n>0 else 0
    aw = np.mean(pnls[pnls>0]) if nw>0 else 0
    al = abs(np.mean(pnls[pnls<=0])) if n-nw>0 else 0
    ws = np.sum(pnls[pnls>0]); ls = abs(np.sum(pnls[pnls<=0]))
    pf = ws/ls if ls>0 else 0
    return {'n':n, 'wr':round(wr,1), 'aw':round(aw,2), 'al':round(al,2),
            'pf':round(pf,2), 'ret':round(np.sum(pnls),2),
            'hold':np.nan, 'ev':round(np.mean(pnls),2)}

# ── Grid: 2-batch and 3-batch ──
results = []

# 2-batch: [t1, t2] fractions = [0.5, 0.5]
for t1 in [0.08, 0.10, 0.12, 0.15, 0.18]:
    for t2 in [0.20, 0.25, 0.30, 0.35]:
        for tr in [0.06, 0.08, 0.10, 0.12]:
            if t2 <= t1: continue
            r = sim_partial([(t1,0.5),(t2,0.5)], tr)
            r['label'] = f"2B t1={t1:.0%} t2={t2:.0%} tr={tr:.0%}"
            r['batches'] = 2
            results.append(r)

# 3-batch: [t1, t2] fractions = [1/3, 1/3] (remaining 1/3 = trail)
for t1 in [0.08, 0.10, 0.12, 0.15, 0.18]:
    for t2 in [0.20, 0.25, 0.30, 0.35, 0.40]:
        for tr in [0.06, 0.08, 0.10, 0.12, 0.15]:
            if t2 <= t1: continue
            r = sim_partial([(t1,1/3),(t2,1/3)], tr)
            r['label'] = f"3B t1={t1:.0%} t2={t2:.0%} tr={tr:.0%}"
            r['batches'] = 3
            results.append(r)

df = pd.DataFrame(results)
print(f"\nTotal combos: {len(df)}")

# ── Best overall ──
print(f"\n{'='*85}")
print("TOP 15 — ALL CONFIGS")
print(f"{'='*85}")
top = df.nlargest(15, 'pf')
print(f"{'Rank':<5} {'Config':<32} {'B':>2} {'PF':>6} {'WR%':>6} {'Ret%':>8} {'aW%':>7} {'aL%':>7} {'EV':>7}")
print("-"*85)
for i, (_, r) in enumerate(top.iterrows()):
    print(f"  {i+1:<5} {r['label']:<32} {r['batches']:>2} {r['pf']:>5.2f} {r['wr']:>5.1f}% {r['ret']:>+7.0f}% {r['aw']:>+6.2f}% {r['al']:>+6.2f}% {r['ev']:>+6.2f}%")

# ── By batches ──
print(f"\n{'='*85}")
print("2-BATCH vs 3-BATCH (avg of top 10 per category)")
print(f"{'='*85}")
for bt in [2, 3]:
    sub = df[df['batches']==bt].nlargest(10, 'pf')
    print(f"  {bt}-batch top10: avg PF={sub['pf'].mean():.2f}  WR={sub['wr'].mean():.1f}%  EV={sub['ev'].mean():+.2f}%  best PF={sub['pf'].max():.2f}")

# ── Parameter stability ──
print(f"\n{'='*85}")
print("PARAMETER STABILITY (top 30 by PF)")
print(f"{'='*85}")
top30 = df.nlargest(30, 'pf')
labels = top30['label'].tolist()
t1_vals=[]; t2_vals=[]; tr_vals=[]
for l in labels:
    nums = re.findall(r'(\d+)%', l)
    t1_vals.append(int(nums[0])); t2_vals.append(int(nums[1])); tr_vals.append(int(nums[2]))
print(f"  t1: median={np.median(t1_vals):.0f}%  mean={np.mean(t1_vals):.1f}%  range=[{min(t1_vals)}-{max(t1_vals)}]%")
print(f"  t2: median={np.median(t2_vals):.0f}%  mean={np.mean(t2_vals):.1f}%  range=[{min(t2_vals)}-{max(t2_vals)}]%")
print(f"  trail: median={np.median(tr_vals):.0f}%  mean={np.mean(tr_vals):.1f}%  range=[{min(tr_vals)}-{max(tr_vals)}]%")

# ── Absolute best ──
best = df.loc[df['pf'].idxmax()]
print(f"\nABSOLUTE BEST: {best['label']} (batches={best['batches']})")
print(f"  PF={best['pf']:.2f} WR={best['wr']:.1f}% Ret={best['ret']:+.0f}% aW={best['aw']:+.2f}% aL={best['al']:+.2f}% EV={best['ev']:+.2f}%")

print(f"\nTime: {time.time()-t0:.0f}s")
