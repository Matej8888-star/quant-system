"""VCP exit strategy fine-tuning — grid search on partial take-profit parameters."""
import pickle, time, numpy as np

t0 = time.time()
print("Loading and scanning VCP...")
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
            result = detect_vcp(sub, cfg)
            if result and result['score'] >= 30:
                result['code'] = code; result['date'] = str(df['date'].iloc[i])
                result['market_cap'] = float(result['entry_price']*fv/1e8) if fv>0 else 0
                signals.append(result)
        except: pass

# Standard filter
base = [s for s in signals if s['contractions']>=2 and s['cup_drop']>=20 and
        s['vol_decline']>=25 and s['market_cap']>=20 and s['market_cap']<=500]
print(f"Base signals: {len(base)}")

# ── Simulator ──
def sim_partial(t1, t2, trail_pct, batches, max_hold=30):
    """Simulate N-batch partial take-profit. Returns list of pnl fractions."""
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

        # Build target list from batches
        # Example: batches=2, t1=0.12, t2=0.30 -> targets [0.12, 0.30]
        # batches=3, t1=0.10, t2=0.20 -> targets [0.10, 0.20, 0.30] (auto-spaced)
        if batches == 2:
            targets = [(t1, 0.5), (t2, 0.5)]  # (threshold, fraction to sell)
        elif batches == 3:
            targets = [(t1, 1/3), (t2, 1/3), (t2*1.5, 1/3)]
        elif batches == 4:
            targets = [(t1, 0.25), (t1+(t2-t1)/2, 0.25), (t2, 0.25), (t2*1.5, 0.25)]

        highest = ep; sold = [False] * len(targets); pnl_parts = []

        for j in range(1, min(max_hold+1, n-ei)):
            idx = ei + j
            if high[idx] > highest: highest = high[idx]

            for ti, (tgt, frac) in enumerate(targets):
                if not sold[ti] and high[idx] >= ep * (1 + tgt):
                    pnl_parts.append(tgt * frac)
                    sold[ti] = True

            trail_stop = highest * (1 - trail_pct)
            if low[idx] <= max(stop, trail_stop):
                remaining = 1.0 - sum(frac for tgt, frac in targets if False)  # NOT reached
                # Actually compute remaining fraction properly
                remaining_frac = 1.0
                for ti, (tgt, frac) in enumerate(targets):
                    if sold[ti]: remaining_frac -= frac
                remaining_pnl = (max(stop, trail_stop) - ep) / ep * remaining_frac
                pnl_parts.append(remaining_pnl)
                total_pnl = sum(pnl_parts)
                trades.append({'pnl': round(total_pnl*100,2), 'win': total_pnl>0,
                              'hold': j, 'year': str(df['date'].iloc[ei])[:4]})
                break
        else:
            # Time stop
            last = min(ei+max_hold, n-1)
            remaining_frac = 1.0
            for ti, (tgt, frac) in enumerate(targets):
                if sold[ti]: remaining_frac -= frac
            pnl_parts.append((close[last]-ep)/ep * remaining_frac)
            total_pnl = sum(pnl_parts)
            trades.append({'pnl': round(total_pnl*100,2), 'win': total_pnl>0,
                          'hold': max_hold, 'year': str(df['date'].iloc[ei])[:4]})

    return trades

def eval_trades(trades, label):
    df = __import__('pandas').DataFrame(trades)
    n = len(df); nw = df['win'].sum()
    wr = nw/n*100 if n>0 else 0
    aw = df[df['win']]['pnl'].mean() if nw>0 else 0
    al = abs(df[~df['win']]['pnl'].mean()) if n-nw>0 else 0
    ws = df[df['win']]['pnl'].sum(); ls = abs(df[~df['win']]['pnl'].sum())
    pf = ws/ls if ls>0 else 0
    df['year'] = df['year'].astype(str)
    yr = df.groupby('year').agg(n=('pnl','count'),wr=('win','mean'),ret=('pnl','sum'))
    yr['wr']*=100
    pos_yrs = sum(1 for _,r in yr.iterrows() if r['ret']>0)
    return {'label':label,'n':n,'wr':round(wr,1),'aw':round(aw,2),'al':round(al,2),
            'pf':round(pf,2),'ret':round(df['pnl'].sum(),2),'hold':round(df['hold'].mean(),1),
            'pos':pos_yrs,'total_yrs':len(yr)}

# ── Phase 1: 3-batch, vary t1/t2/trail ──
print("\n" + "="*90)
print("PHASE 1: 3-BATCH — optimize t1, t2, trail_pct")
print("="*90)

results_3b = []
for t1 in [0.08, 0.10, 0.12, 0.15, 0.18]:
    for t2 in [0.20, 0.25, 0.30, 0.35, 0.40]:
        for trail in [0.06, 0.08, 0.10, 0.12, 0.15]:
            if t2 <= t1: continue
            trades = sim_partial(t1, t2, trail, batches=3, max_hold=35)
            r = eval_trades(trades, f"t1={t1:.0%} t2={t2:.0%} tr={trail:.0%}")
            results_3b.append(r)

results_3b.sort(key=lambda x: x['pf'], reverse=True)
print(f"Tested {len(results_3b)} combos")

print(f"\n{'Rank':<5} {'Config':<30} {'PF':>6} {'WR%':>6} {'Ret%':>8} {'aW%':>7} {'aL%':>7} {'Hold':>5} {'+Yr':>5}")
print("-"*80)
for i, r in enumerate(results_3b[:15]):
    print(f"  {i+1:<5} {r['label']:<30} {r['pf']:>5.2f} {r['wr']:>5.1f}% {r['ret']:>+7.2f}% {r['aw']:>+6.2f}% {r['al']:>+6.2f}% {r['hold']:>4.1f}d {r['pos']:>4}/{r['total_yrs']}")

# ── Phase 2: 2-batch vs 3-batch best ──
print("\n" + "="*90)
print("PHASE 2: 2-BATCH vs 3-BATCH (top configs)")
print("="*90)

results_2b = []
for t1 in [0.10, 0.12, 0.15, 0.18, 0.20]:
    for t2 in [0.25, 0.30, 0.35, 0.40]:
        for trail in [0.08, 0.10, 0.12]:
            if t2 <= t1: continue
            trades = sim_partial(t1, t2, trail, batches=2, max_hold=35)
            r = eval_trades(trades, f"2B t1={t1:.0%} t2={t2:.0%} tr={trail:.0%}")
            results_2b.append(r)

results_2b.sort(key=lambda x: x['pf'], reverse=True)

for i, r in enumerate(results_2b[:10]):
    print(f"  {i+1:<5} {r['label']:<30} {r['pf']:>5.2f} {r['wr']:>5.1f}% {r['ret']:>+7.2f}% {r['aw']:>+6.2f}% {r['al']:>+6.2f}% {r['hold']:>4.1f}d {r['pos']:>4}/{r['total_yrs']}")

# ── Phase 3: Stability analysis of top config ──
print("\n" + "="*90)
print("PHASE 3: TOP CONFIG STABILITY (yearly breakdown)")
print("="*90)

# Best overall
best_3b = results_3b[0]
best_2b = results_2b[0] if results_2b else None

# Parse best config
def parse_run(t1, t2, trail, batches):
    trades = sim_partial(t1, t2, trail, batches=batches, max_hold=35)
    df = __import__('pandas').DataFrame(trades)
    df['year'] = df['year'].astype(str)
    return df

# Show yearly for top 3 combos
top_combos = [
    (0.12, 0.30, 0.10, 3, '3B t1=12% t2=30% tr=10%'),
    (0.10, 0.25, 0.10, 3, '3B t1=10% t2=25% tr=10%'),
    (0.15, 0.30, 0.10, 2, '2B t1=15% t2=30% tr=10%'),
]

for t1, t2, tr, bt, label in top_combos:
    df = parse_run(t1, t2, tr, bt)
    yr = df.groupby('year').agg(n=('pnl','count'),wr=('win','mean'),ret=('pnl','sum'))
    yr['wr']*=100
    total_ret = df['pnl'].sum()
    nw=df['win'].sum(); wr=nw/len(df)*100
    ws=df[df['win']]['pnl'].sum(); ls=abs(df[~df['win']]['pnl'].sum())
    pf=ws/ls if ls>0 else 0
    print(f"\n{label}: PF={pf:.2f} WR={wr:.1f}% Ret={total_ret:+.0f}%")
    for y, row in yr.iterrows():
        print(f"  {y}: n={int(row['n']):>3d} WR={row['wr']:>5.1f}% ret={row['ret']:>+7.1f}%")

# ── Phase 4: Profit factor surface ──
print("\n" + "="*90)
print("PHASE 4: OPTIMAL PARAMETER RANGES")
print("="*90)

# Find median and stability of top params
top20 = __import__('pandas').DataFrame(results_3b[:20])
# Parse t1, t2, trail from label
import re
t1s=[]; t2s=[]; trails=[]
for l in top20['label']:
    m = re.findall(r'(\d+)%', l)
    if len(m)>=3: t1s.append(int(m[0])); t2s.append(int(m[1])); trails.append(int(m[2]))
print(f"Top 20 — t1: median={np.median(t1s):.0f}% range=[{min(t1s)}-{max(t1s)}]%")
print(f"Top 20 — t2: median={np.median(t2s):.0f}% range=[{min(t2s)}-{max(t2s)}]%")
print(f"Top 20 — trail: median={np.median(trails):.0f}% range=[{min(trails)}-{max(trails)}]%")

print(f"\nTime: {time.time()-t0:.0f}s")
