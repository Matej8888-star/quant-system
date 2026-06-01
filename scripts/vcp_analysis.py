"""VCP detailed stratification analysis."""
import pickle, time, numpy as np, pandas as pd
from scipy import stats

t0 = time.time()
print("Loading...")
with open('quant/cache/kline_all_bs.pkl', 'rb') as f: all_data = pickle.load(f)
with open('quant/cache/stock_meta.pkl', 'rb') as f: meta = pickle.load(f)
sh_idx = pd.read_pickle('quant/cache/sh_index.pkl')

from stock_monitor.strategy.vcp import detect_vcp, VCPConfig

# Market regime
sh_idx = sh_idx.sort_values('date')
ci = sh_idx['close'].values; di = sh_idx['date'].values
ma60 = np.full(len(ci), np.nan)
for i in range(59, len(ci)): ma60[i] = np.mean(ci[i-59:i+1])
regime = {}
for i in range(60, len(ci)):
    d = str(di[i])
    if not np.isnan(ma60[i]):
        if ci[i] > ma60[i] and np.mean(ci[i-4:i+1]) > np.mean(ci[i-9:i+1]):
            regime[d] = 'bull'
        elif ci[i] < ma60[i]:
            regime[d] = 'bear'
        else:
            regime[d] = 'sideways'

# Scan VCP
print("Scanning VCP...")
cfg = VCPConfig(cup_drop_min=0.15, cup_drop_max=0.45, vol_decline_min=0.20,
                breakout_vol_min=1.1, min_contraction_depth=0.02)
signals = []
for code, df in all_data.items():
    if len(df) < 150: continue
    df = df.copy(); df['date'] = df['date'].astype(str)
    mask = (df['date'] >= '20200101') & (df['date'] <= '20260501')
    df = df[mask].reset_index(drop=True)
    if len(df) < 150: continue
    m = meta.get(code, {})
    for i in range(150, len(df), 8):
        sub = df.iloc[:i+1]
        try:
            result = detect_vcp(sub, cfg)
            if result and result['score'] >= 30:
                fv = m.get('float_volume', 0)
                ep = result['entry_price']
                result['code'] = code
                result['name'] = m.get('name', '')
                result['date'] = str(df['date'].iloc[i])
                result['sector'] = m.get('sector', 'other')
                result['market_cap'] = float(ep * fv / 1e8) if fv > 0 else 0
                result['regime'] = regime.get(result['date'], 'unknown')
                result['turnover'] = float(df['volume'].iloc[i] / fv * 100) if fv > 0 else 0
                signals.append(result)
        except: pass

print(f"Found: {len(signals)} signals")

# Add forward returns
for sig in signals:
    code = sig['code']
    df = all_data.get(code)
    if df is None: continue
    df = df.copy(); df['date'] = df['date'].astype(str)
    matches = df[df['date'] == sig['date']]
    if matches.empty: continue
    ei = matches.index[0]; n = len(df)
    close = df['close'].values
    sig['fwd_5d'] = round((close[min(ei+5,n-1)]-sig['entry_price'])/sig['entry_price']*100,2) if ei+5<n else np.nan
    sig['fwd_10d'] = round((close[min(ei+10,n-1)]-sig['entry_price'])/sig['entry_price']*100,2) if ei+10<n else np.nan
    sig['fwd_20d'] = round((close[min(ei+20,n-1)]-sig['entry_price'])/sig['entry_price']*100,2) if ei+20<n else np.nan

sig_df = pd.DataFrame(signals).dropna(subset=['fwd_10d'])
print(f"Valid: {len(sig_df)}")

def analyze(df, label):
    n = len(df)
    if n < 3: return None
    wr = (df['fwd_10d'] > 0).mean()*100
    avg = df['fwd_10d'].mean()
    wins = df[df['fwd_10d']>0]['fwd_10d'].sum()
    losses = abs(df[df['fwd_10d']<=0]['fwd_10d'].sum())
    pf = wins/losses if losses>0 else 0
    t, p = stats.ttest_1samp(df['fwd_10d'].dropna(), 0)
    return {'label':label,'n':n,'wr':round(wr,1),'avg':round(avg,2),'pf':round(pf,2),'p':round(p,4)}

# Overall
r = analyze(sig_df, 'ALL')
print(f"\nOVERALL: n={r['n']} WR={r['wr']}% avg10d={r['avg']:+.2f}% PF={r['pf']} p={r['p']}")

# Dimensions
checks = [
    ('Sector', 'sector', sig_df['sector'].value_counts().index.tolist()),
    ('Contractions', 'contractions', list(range(2,7))),
    ('Cup Drop', 'cup_drop', ['15-20','20-25','25-30','30-40']),
    ('Score', 'score', [30,40,50,60]),
    ('Regime', 'regime', ['bull','sideways','bear']),
    ('Market Cap', 'market_cap', ['<50B','50-150B','150-500B','>500B']),
    ('Vol Decline', 'vol_decline', ['20-30','30-40','40-60','>60']),
]

for dim_name, col, categories in checks:
    print(f"\n--- By {dim_name} ---")
    for cat in categories:
        if col == 'cup_drop':
            parts = cat.split('-')
            mask = (sig_df[col]>=float(parts[0])) & (sig_df[col]<float(parts[1].replace('B','')))
        elif col == 'market_cap':
            parts = cat.replace('B','').split('-')
            low = float(parts[0].replace('<','0').replace('>','500'))
            high = float(parts[1]) if len(parts)>1 else 9999
            mask = (sig_df[col]>=low) & (sig_df[col]<high)
        elif col == 'vol_decline':
            parts = cat.split('-')
            low = float(parts[0])
            high = float(parts[1].replace('>','999'))
            mask = (sig_df[col]>=low) & (sig_df[col]<high)
        elif col == 'contractions':
            mask = sig_df[col] >= cat
        else:
            mask = sig_df[col] == cat
        r = analyze(sig_df[mask], str(cat))
        if r and r['n']>=3:
            print(f"  {r['label']:<15s} n={r['n']:>3d} WR={r['wr']:>5.1f}% avg10d={r['avg']:>+6.2f}% PF={r['pf']:>5.2f}")

# Yearly
sig_df['year'] = sig_df['date'].str[:4]
print(f"\n--- Yearly ---")
for yr in sorted(sig_df['year'].unique()):
    r = analyze(sig_df[sig_df['year']==yr], str(yr))
    if r: print(f"  {r['label']}: n={r['n']:>3d} WR={r['wr']:>5.1f}% avg10d={r['avg']:>+6.2f}% PF={r['pf']:>5.2f}")

# Top/bottom
print(f"\n--- Top 10 Winners ---")
for _, s in sig_df.nlargest(10, 'fwd_10d').iterrows():
    print(f"  {s['code']} {s['name']:<8s} {s['date'][:10]} {s['fwd_10d']:+.1f}% cup={s['cup_drop']}% contr={s['contractions']} score={s['score']} {s['sector']}")

print(f"\n--- Bottom 10 Losers ---")
for _, s in sig_df.nsmallest(10, 'fwd_10d').iterrows():
    print(f"  {s['code']} {s['name']:<8s} {s['date'][:10]} {s['fwd_10d']:+.1f}% cup={s['cup_drop']}% contr={s['contractions']} score={s['score']} {s['sector']}")

print(f"\nTime: {time.time()-t0:.0f}s")
