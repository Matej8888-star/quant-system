"""VCP multi-factor optimization — improve WR and signal density."""
import pickle, time, numpy as np, pandas as pd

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
    mask = (df['date']>='20200101') & (df['date']<='20260501')
    df = df[mask].reset_index(drop=True)
    if len(df) < 150: continue
    m = meta.get(code, {}); fv = m.get('float_volume', 0)
    for i in range(150, len(df), 10):
        sub = df.iloc[:i+1]
        try:
            r = detect_vcp(sub, cfg)
            if r and r['score']>=30:
                r['code']=code; r['date']=str(df['date'].iloc[i])
                r['market_cap']=float(r['entry_price']*fv/1e8) if fv>0 else 0
                r['sector']=m.get('sector','other')
                signals.append(r)
        except: pass

# Base filter
base = [s for s in signals if s['contractions']>=2 and s['cup_drop']>=20 and
        s['vol_decline']>=25 and s['market_cap']>=20 and s['market_cap']<=500]

# Extract features and outcomes for each signal
print(f"Extracting features for {len(base)} signals...")
features = []
for sig in base:
    code = sig['code']; df = all_data.get(code)
    if df is None: continue
    df = df.copy(); df['date'] = df['date'].astype(str)
    matches = df[df['date'] == sig['date']]
    if matches.empty: continue
    si = matches.index[0]; n = len(df)
    if si >= n-3: continue

    close=df['close'].values; high=df['high'].values
    low=df['low'].values; open_p=df['open'].values; volume=df['volume'].values

    # Entry at T+1 open
    ei, ep = si+1, open_p[si+1]
    if ep <= 0: continue

    # ---- Confirmation Factors ----

    # F1: Day 1 return (end of entry day)
    ret_d1 = (close[ei] - ep) / ep * 100 if ei < n else 0

    # F2: Day 1 volume vs signal day volume
    vol_d1_ratio = volume[ei] / volume[si] if si < n and volume[si] > 0 else 1.0

    # F3: Day 1 intraday range %
    intraday_d1 = (high[ei] - low[ei]) / ep * 100 if ei < n else 0

    # F4: Day 1 close position (close-low)/(high-low)
    cp_d1 = (close[ei] - low[ei]) / (high[ei] - low[ei] + 1e-8) if ei < n else 0.5

    # F5: Days since signal (freshness) — how recent is the VCP pattern?
    # Signal bar is si, entry is ei=si+1. If pattern formed long ago, less reliable.
    # We use the number of bars since the last major contraction trough
    # Proxy: distance from signal bar to cup low
    # (We don't have cup_low_idx in the signal dict, skip this)

    # F6: Sector 5d momentum relative to market
    sector_codes = [c for c in all_data if meta.get(c,{}).get('sector','') == sig.get('sector','')]
    sector_rets = []
    for sc in sector_codes:
        sdf = all_data.get(sc)
        if sdf is None or len(sdf) < 30: continue
        sdf = sdf.copy(); sdf['date'] = sdf['date'].astype(str)
        mask = sdf['date'] <= sig['date']
        sdf = sdf[mask].tail(10)
        if len(sdf) >= 6:
            ret = (sdf['close'].values[-1]-sdf['close'].values[-6])/sdf['close'].values[-6]*100
            sector_rets.append(ret)
    sector_momentum = np.mean(sector_rets) if sector_rets else 0

    # F7: Market regime proxy — is the broad market trending?
    # Quick: count stocks in our base that are above their MA20
    # Skip for performance, use a simple proxy

    # F8: VCP score tier (already have it)
    vcp_score = sig['score']

    # F9: Contraction count (already have it)
    contractions = sig['contractions']

    # F10: Volume decline % (already have it)
    vol_decline = sig['vol_decline']

    # ---- OUTCOME ----
    # Simulate partial exit
    t1,t2=0.08,0.25; targets=[(t1,1/3),(t2,1/3)]
    hist = df.iloc[max(0,si-20):si+1]
    if len(hist)>=14:
        h=hist['high'].values; l=hist['low'].values; c=hist['close'].values
        tr=[max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) for i in range(1,len(h))]
        stop_px = max(ep-np.mean(tr[-14:])*2.5, ep*0.92)
    else: stop_px = ep*0.92

    highest=ep; sold=[False]*2; parts=[]
    for j in range(1,min(36,n-ei)):
        idx=ei+j
        if high[idx]>highest: highest=high[idx]
        for ti in range(2):
            if not sold[ti] and high[idx]>=ep*(1+targets[ti][0]):
                parts.append(targets[ti][0]*targets[ti][1]); sold[ti]=True
        if low[idx]<=max(stop_px,highest*(1-0.15)):
            rem=1.0-sum(targets[i][1] for i in range(2) if sold[i])
            parts.append((max(stop_px,highest*(1-0.15))-ep)/ep*rem)
            break
    else:
        last=min(ei+35,n-1)
        rem=1.0-sum(targets[i][1] for i in range(2) if sold[i])
        parts.append((close[last]-ep)/ep*rem)

    pnl = sum(parts) * 100  # PnL as % of full position

    features.append({
        'code': code, 'date': sig['date'],
        'ret_d1': round(ret_d1,2),
        'vol_d1_ratio': round(vol_d1_ratio,2),
        'intraday_d1': round(intraday_d1,2),
        'cp_d1': round(cp_d1,2),
        'sector_mom': round(sector_momentum,2),
        'vcp_score': vcp_score,
        'contractions': contractions,
        'vol_decline': vol_decline,
        'cup_drop': sig['cup_drop'],
        'market_cap': sig['market_cap'],
        'pnl': round(pnl,2),
        'is_win': pnl > 0,
        'is_big_win': pnl > 10,
    })

df = pd.DataFrame(features)
print(f"Features extracted: {len(df)}")
print(f"Baseline: WR={df['is_win'].mean()*100:.1f}% PF={df[df['is_win']]['pnl'].sum()/abs(df[~df['is_win']]['pnl'].sum()):.2f}")

# ---- Test each confirmation factor ----
print(f"\n{'='*70}")
print("CONFIRMATION FACTOR ANALYSIS — Impact on Win Rate")
print(f"{'='*70}")

factors = [
    ('Day1 ret > 0', df['ret_d1'] > 0),
    ('Day1 ret > 1%', df['ret_d1'] > 1),
    ('Day1 vol > 0.8x signal', df['vol_d1_ratio'] > 0.8),
    ('Day1 vol > 1.0x signal', df['vol_d1_ratio'] > 1.0),
    ('Day1 close > 50% of range', df['cp_d1'] > 0.5),
    ('Day1 close > 70% of range', df['cp_d1'] > 0.7),
    ('Intraday range < 5%', df['intraday_d1'] < 5),
    ('Intraday range < 3%', df['intraday_d1'] < 3),
    ('Sector mom > 0', df['sector_mom'] > 0),
    ('Sector mom top 50%', df['sector_mom'] > df['sector_mom'].median()),
    ('VCP score >= 50', df['vcp_score'] >= 50),
    ('VCP score >= 60', df['vcp_score'] >= 60),
    ('Contractions >= 3', df['contractions'] >= 3),
    ('Vol decline >= 35%', df['vol_decline'] >= 35),
    ('Cup drop 25-35%', (df['cup_drop']>=25) & (df['cup_drop']<=35)),
    ('Market cap 50-200B', (df['market_cap']>=50) & (df['market_cap']<=200)),
]

print(f"{'Filter':<35} {'Pass':>5} {'WR%':>6} {'PF':>6} {'AvgPnL':>8} {'BigW%':>6} {'Change':>8}")
print("-" * 80)
baseline_wr = df['is_win'].mean()*100
for label, mask in factors:
    sub = df[mask]
    if len(sub) < 15: continue
    wr = sub['is_win'].mean()*100
    pf = sub[sub['is_win']]['pnl'].sum()/abs(sub[~sub['is_win']]['pnl'].sum()) if sub['is_win'].sum()>0 and (~sub['is_win']).sum()>0 else 0
    avg_pnl = sub['pnl'].mean()
    big_w = sub['is_big_win'].mean()*100
    wr_chg = wr - baseline_wr
    print(f"{label:<35} {len(sub):>5} {wr:>5.1f}% {pf:>5.2f} {avg_pnl:>+7.2f}% {big_w:>5.1f}% {wr_chg:>+7.1f}%")

# ---- Best combinations ----
print(f"\n{'='*70}")
print("BEST COMBINATIONS (min 20 signals)")
print(f"{'='*70}")

combos = [
    ('D1 ret>0 + Vol>0.8', (df['ret_d1']>0) & (df['vol_d1_ratio']>0.8)),
    ('D1 ret>0 + ClosePos>0.5', (df['ret_d1']>0) & (df['cp_d1']>0.5)),
    ('D1 ret>0 + Sector>0', (df['ret_d1']>0) & (df['sector_mom']>0)),
    ('D1 ret>1 + Vol>1.0', (df['ret_d1']>1) & (df['vol_d1_ratio']>1.0)),
    ('D1 ret>0 + ClosePos>0.7 + Vol>0.8', (df['ret_d1']>0) & (df['cp_d1']>0.7) & (df['vol_d1_ratio']>0.8)),
    ('D1 ret>0 + VCP>=50 + Sector>0', (df['ret_d1']>0) & (df['vcp_score']>=50) & (df['sector_mom']>0)),
    ('ALL: D1ret>1 + Vol>1 + Close>0.7 + Sector>0 + VCP>=50', (df['ret_d1']>1) & (df['vol_d1_ratio']>1.0) & (df['cp_d1']>0.7) & (df['sector_mom']>0) & (df['vcp_score']>=50)),
    ('ALL loose: D1ret>0 + Vol>0.8 + Close>0.5 + Sector>0', (df['ret_d1']>0) & (df['vol_d1_ratio']>0.8) & (df['cp_d1']>0.5) & (df['sector_mom']>0)),
]

print(f"{'Combo':<55} {'Pass':>5} {'WR%':>6} {'PF':>6} {'AvgPnL':>8} {'BigW%':>6}")
print("-" * 90)
for label, mask in combos:
    sub = df[mask]
    if len(sub) < 15: continue
    wr = sub['is_win'].mean()*100
    pf = sub[sub['is_win']]['pnl'].sum()/abs(sub[~sub['is_win']]['pnl'].sum()) if sub['is_win'].sum()>0 and (~sub['is_win']).sum()>0 else 0
    avg_pnl = sub['pnl'].mean()
    big_w = sub['is_big_win'].mean()*100
    print(f"{label:<55} {len(sub):>5} {wr:>5.1f}% {pf:>5.2f} {avg_pnl:>+7.2f}% {big_w:>5.1f}%")

# ---- Signal expansion: relaxed VCP + confirmation ----
print(f"\n{'='*70}")
print("SIGNAL EXPANSION: Relaxed VCP + Confirmation = Higher Density")
print(f"{'='*70}")

# Relax VCP filter
relaxed = [s for s in signals if s['contractions']>=1 and s['cup_drop']>=15 and
           s['vol_decline']>=15 and s['market_cap']>=10 and s['market_cap']<=1000]

rel_features = []
for sig in relaxed:
    code = sig['code']; df = all_data.get(code)
    if df is None: continue
    df = df.copy(); df['date'] = df['date'].astype(str)
    matches = df[df['date'] == sig['date']]
    if matches.empty: continue
    si = matches.index[0]; n = len(df)
    if si >= n-3: continue
    close=df['close'].values; high=df['high'].values; low=df['low'].values
    open_p=df['open'].values; volume=df['volume'].values
    ei, ep = si+1, open_p[si+1]
    if ep <= 0: continue

    ret_d1 = (close[ei] - ep) / ep * 100
    vol_d1_ratio = volume[ei] / volume[si] if volume[si] > 0 else 1.0
    cp_d1 = (close[ei] - low[ei]) / (high[ei] - low[ei] + 1e-8)

    # Simulate exit
    t1,t2=0.08,0.25; targets=[(t1,1/3),(t2,1/3)]
    hist = df.iloc[max(0,si-20):si+1]
    if len(hist)>=14:
        h=hist['high'].values; l=hist['low'].values; c=hist['close'].values
        tr=[max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) for i in range(1,len(h))]
        stop_px = max(ep-np.mean(tr[-14:])*2.5, ep*0.92)
    else: stop_px = ep*0.92
    highest=ep; sold=[False]*2; parts=[]
    for j in range(1,min(36,n-ei)):
        idx=ei+j
        if high[idx]>highest: highest=high[idx]
        for ti in range(2):
            if not sold[ti] and high[idx]>=ep*(1+targets[ti][0]):
                parts.append(targets[ti][0]*targets[ti][1]); sold[ti]=True
        if low[idx]<=max(stop_px,highest*(1-0.15)):
            rem=1.0-sum(targets[i][1] for i in range(2) if sold[i])
            parts.append((max(stop_px,highest*(1-0.15))-ep)/ep*rem)
            break
    else:
        last=min(ei+35,n-1)
        rem=1.0-sum(targets[i][1] for i in range(2) if sold[i])
        parts.append((close[last]-ep)/ep*rem)
    pnl = sum(parts)*100

    rel_features.append({
        'code':code, 'ret_d1':round(ret_d1,2), 'vol_d1_ratio':round(vol_d1_ratio,2),
        'cp_d1':round(cp_d1,2), 'pnl':round(pnl,2), 'is_win':pnl>0, 'is_big_win':pnl>10,
        'vcp_score':sig['score'], 'contractions':sig['contractions'],
    })

rdf = pd.DataFrame(rel_features)

scenarios = [
    ('A: Relaxed only (no confirm)', rdf, slice(None)),
    ('B: Relaxed + D1 ret>0', rdf, rdf['ret_d1']>0),
    ('C: Relaxed + D1 ret>0 + Vol>0.8', rdf, (rdf['ret_d1']>0)&(rdf['vol_d1_ratio']>0.8)),
    ('D: Relaxed + D1 ret>0 + Vol>0.8 + Close>0.5', rdf, (rdf['ret_d1']>0)&(rdf['vol_d1_ratio']>0.8)&(rdf['cp_d1']>0.5)),
]

print(f"\n{'Scenario':<45} {'Signals':>7} {'WR%':>6} {'PF':>6} {'AvgPnL':>8} {'/yr':>5} {'BigW%':>6}")
print("-" * 85)
for label, rdf_data, mask in scenarios:
    sub = rdf_data[mask]
    if len(sub) < 10: continue
    wr = sub['is_win'].mean()*100
    pf = sub[sub['is_win']]['pnl'].sum()/abs(sub[~sub['is_win']]['pnl'].sum()) if sub['is_win'].sum()>0 and (~sub['is_win']).sum()>0 else 0
    avg_pnl = sub['pnl'].mean()
    big_w = sub['is_big_win'].mean()*100
    print(f"{label:<45} {len(sub):>7} {wr:>5.1f}% {pf:>5.2f} {avg_pnl:>+7.2f}% {len(sub)/6:>5.0f} {big_w:>5.1f}%")

# ---- Original (strict) vs Best Expanded ----
print(f"\n{'='*70}")
print("FINAL COMPARISON: Original vs Best Improved")
print(f"{'='*70}")
orig_best = df[(df['ret_d1']>0)&(df['vol_d1_ratio']>0.8)&(df['cp_d1']>0.5)]
exp_best = rdf[(rdf['ret_d1']>0)&(rdf['vol_d1_ratio']>0.8)&(rdf['cp_d1']>0.5)]

print(f"{'':<30} {'Signals':>7} {'WR%':>6} {'PF':>6} {'AvgPnL':>8} {'/yr':>5} {'BigW%':>6}")
print("-" * 70)
for label, sub in [('Original (strict filter)', df),
                    ('Original + D1 confirm', orig_best),
                    ('Relaxed + D1 confirm', exp_best)]:
    if len(sub) < 5: continue
    wr = sub['is_win'].mean()*100
    pf = sub[sub['is_win']]['pnl'].sum()/abs(sub[~sub['is_win']]['pnl'].sum()) if sub['is_win'].sum()>0 and (~sub['is_win']).sum()>0 else 0
    avg_pnl = sub['pnl'].mean()
    print(f"{label:<30} {len(sub):>7} {wr:>5.1f}% {pf:>5.2f} {avg_pnl:>+7.2f}% {len(sub)/6:>5.0f} {sub['is_big_win'].mean()*100:>5.1f}%")

print(f"\nTime: {time.time()-t0:.0f}s")
