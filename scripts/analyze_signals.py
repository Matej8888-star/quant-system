"""Multi-dimensional stratification analysis of box breakout signals."""
import pickle, time
import numpy as np
import pandas as pd
from scipy import stats

t0 = time.time()
print("Loading events...")
events = pd.read_pickle('quant/cache/signal_events.pkl')
print(f"Total events: {len(events)}")

# Filter valid events
events = events[events['turnover'] > 0].copy()
events = events[events['atr_pct'] > 0].copy()
print(f"Valid events: {len(events)}")

# Helper function
def analyze_stratum(df, label):
    n = len(df)
    if n < 10:
        return None
    wr = (df['fwd_10d'] > 0).mean() * 100
    avg_ret = df['fwd_10d'].mean()
    med_ret = df['fwd_10d'].median()
    std_ret = df['fwd_10d'].std()
    target_rate = df['target_hit'].mean() * 100
    stop_rate = df['stop_hit'].mean() * 100
    avg_ret_5d = df['fwd_5d'].mean()
    avg_ret_20d = df['fwd_20d'].mean()

    t_stat, p_val = stats.ttest_1samp(df['fwd_10d'].dropna(), 0)

    vals = df['fwd_10d'].dropna().values
    if len(vals) >= 20:
        boot_means = [np.mean(np.random.choice(vals, len(vals), replace=True)) for _ in range(1000)]
        ci_low, ci_high = np.percentile(boot_means, [2.5, 97.5])
    else:
        ci_low, ci_high = np.nan, np.nan

    wins = df[df['fwd_10d'] > 0]['fwd_10d'].sum()
    losses = abs(df[df['fwd_10d'] <= 0]['fwd_10d'].sum())
    pf = wins / losses if losses > 0 else 0

    return {'label': label, 'n': n, 'wr': round(wr,1), 'avg_ret': round(avg_ret,2),
            'med_ret': round(med_ret,2), 'std_ret': round(std_ret,2),
            'target_rate': round(target_rate,1), 'stop_rate': round(stop_rate,1),
            'avg_ret_5d': round(avg_ret_5d,2), 'avg_ret_20d': round(avg_ret_20d,2),
            'pf': round(pf,2), 'p_value': round(p_val,4),
            'ci_low': round(ci_low,2), 'ci_high': round(ci_high,2),
            'significant': p_val < 0.05 and avg_ret > 0}

# Create stratum groups
events['cap_group'] = pd.cut(events['market_cap'],
    bins=[0, 30, 100, 300, 1000, 10000],
    labels=['<30B', '30-100B', '100-300B', '300B-1T', '>1T'])

events['to_group'] = pd.cut(events['turnover'],
    bins=[0, 1, 3, 5, 10, 100],
    labels=['<1%', '1-3%', '3-5%', '5-10%', '>10%'])

events['vol_group'] = pd.cut(events['atr_pct'],
    bins=[0, 2, 3, 4, 6, 100],
    labels=['<2%', '2-3%', '3-4%', '4-6%', '>6%'])

events['box_group'] = pd.cut(events['box_amp'],
    bins=[10, 15, 20, 25, 35],
    labels=['10-15%', '15-20%', '20-25%', '25-35%'])

events['vr_group'] = pd.cut(events['vol_ratio'],
    bins=[1.0, 1.5, 2.0, 3.0, 100],
    labels=['1.0-1.5x', '1.5-2.0x', '2.0-3.0x', '>3.0x'])

events['year'] = events['date'].str[:4]

# ── 1. Overall ──
print("\n" + "="*80)
print("1. OVERALL: Box Breakout + Pullback on ALL A-stocks 2020-2026")
print("="*80)
r = analyze_stratum(events, 'ALL')
for k, v in r.items():
    print(f"  {k}: {v}")

# ── 2. Market Cap ──
print("\n" + "="*80)
print("2. BY MARKET CAP (float market cap in billions CNY)")
print("="*80)
for g in ['<30B', '30-100B', '100-300B', '300B-1T', '>1T']:
    r = analyze_stratum(events[events['cap_group']==g], g)
    if r:
        sig = ' *** SIG' if r['significant'] else ''
        print(f"  {r['label']:12s} n={r['n']:>5d} WR={r['wr']:>5.1f}%  avg10d={r['avg_ret']:>+6.2f}%  pf={r['pf']:>5.2f}  p={r['p_value']:.4f}{sig}")

# ── 3. Turnover ──
print("\n" + "="*80)
print("3. BY TURNOVER RATE")
print("="*80)
for g in ['<1%', '1-3%', '3-5%', '5-10%', '>10%']:
    r = analyze_stratum(events[events['to_group']==g], g)
    if r:
        sig = ' *** SIG' if r['significant'] else ''
        print(f"  {r['label']:12s} n={r['n']:>5d} WR={r['wr']:>5.1f}%  avg10d={r['avg_ret']:>+6.2f}%  pf={r['pf']:>5.2f}  p={r['p_value']:.4f}{sig}")

# ── 4. Volatility ──
print("\n" + "="*80)
print("4. BY VOLATILITY (ATR as % of price)")
print("="*80)
for g in ['<2%', '2-3%', '3-4%', '4-6%', '>6%']:
    r = analyze_stratum(events[events['vol_group']==g], g)
    if r:
        sig = ' *** SIG' if r['significant'] else ''
        print(f"  {r['label']:12s} n={r['n']:>5d} WR={r['wr']:>5.1f}%  avg10d={r['avg_ret']:>+6.2f}%  pf={r['pf']:>5.2f}  p={r['p_value']:.4f}{sig}")

# ── 5. Market Regime ──
print("\n" + "="*80)
print("5. BY MARKET REGIME")
print("="*80)
for g in ['bull', 'sideways', 'bear']:
    r = analyze_stratum(events[events['regime']==g], g)
    if r:
        sig = ' *** SIG' if r['significant'] else ''
        print(f"  {r['label']:12s} n={r['n']:>5d} WR={r['wr']:>5.1f}%  avg10d={r['avg_ret']:>+6.2f}%  pf={r['pf']:>5.2f}  p={r['p_value']:.4f}{sig}")

# ── 6. Sector ──
print("\n" + "="*80)
print("6. BY SECTOR (sorted by avg return)")
print("="*80)
sector_results = {}
for sec in events['sector'].unique():
    sub = events[events['sector']==sec]
    r = analyze_stratum(sub, sec)
    if r and r['n'] >= 10:
        sector_results[sec] = r
for s in sorted(sector_results.values(), key=lambda x: x['avg_ret'], reverse=True):
    sig = ' *** SIG' if s['significant'] else ''
    print(f"  {s['label']:12s} n={s['n']:>5d} WR={s['wr']:>5.1f}%  avg10d={s['avg_ret']:>+6.2f}%  pf={s['pf']:>5.2f}  p={s['p_value']:.4f}{sig}")

# ── 7. Pullback Quality ──
print("\n" + "="*80)
print("7. BY PULLBACK QUALITY")
print("="*80)
for g in ['ideal', 'box_floor', 'ma_support']:
    r = analyze_stratum(events[events['pb_quality']==g], g)
    if r:
        sig = ' *** SIG' if r['significant'] else ''
        print(f"  {r['label']:12s} n={r['n']:>5d} WR={r['wr']:>5.1f}%  avg10d={r['avg_ret']:>+6.2f}%  pf={r['pf']:>5.2f}  p={r['p_value']:.4f}{sig}")

# ── 8. Box Amplitude ──
print("\n" + "="*80)
print("8. BY BOX AMPLITUDE")
print("="*80)
for g in ['10-15%', '15-20%', '20-25%', '25-35%']:
    r = analyze_stratum(events[events['box_group']==g], g)
    if r:
        sig = ' *** SIG' if r['significant'] else ''
        print(f"  {r['label']:12s} n={r['n']:>5d} WR={r['wr']:>5.1f}%  avg10d={r['avg_ret']:>+6.2f}%  pf={r['pf']:>5.2f}  p={r['p_value']:.4f}{sig}")

# ── 9. Volume Ratio ──
print("\n" + "="*80)
print("9. BY BREAKOUT VOLUME RATIO")
print("="*80)
for g in ['1.0-1.5x', '1.5-2.0x', '2.0-3.0x', '>3.0x']:
    r = analyze_stratum(events[events['vr_group']==g], g)
    if r:
        sig = ' *** SIG' if r['significant'] else ''
        print(f"  {r['label']:12s} n={r['n']:>5d} WR={r['wr']:>5.1f}%  avg10d={r['avg_ret']:>+6.2f}%  pf={r['pf']:>5.2f}  p={r['p_value']:.4f}{sig}")

# ── 10. Cross-section: top segments ──
print("\n" + "="*80)
print("10. TOP PERFORMING CROSS-SECTIONS (Cap x Regime x PB x Vol, min 20 events)")
print("="*80)
segments = []
for cap in ['<30B', '30-100B', '100-300B']:
    for reg in ['bull', 'sideways']:
        for pb in ['ideal', 'box_floor']:
            for vol in ['3-5%', '5-10%']:
                sub = events[(events['cap_group']==cap) & (events['regime']==reg) &
                            (events['pb_quality']==pb) & (events['to_group']==vol)]
                if len(sub) >= 20:
                    s = analyze_stratum(sub, cap + '/' + reg + '/' + pb + '/' + vol)
                    if s:
                        segments.append(s)

segments.sort(key=lambda x: x['avg_ret'], reverse=True)
for s in segments[:25]:
    sig = ' *** SIG' if s['significant'] else ''
    print(f"  {s['label']:<40s} n={s['n']:>3d} WR={s['wr']:>5.1f}% avg10d={s['avg_ret']:>+6.2f}% pf={s['pf']:>5.2f} [{s['ci_low']:+.1f}..{s['ci_high']:+.1f}]{sig}")

# ── 11. Distribution ──
print("\n" + "="*80)
print("11. RETURN DISTRIBUTION & STATISTICAL PROPERTIES")
print("="*80)
print(f"Mean 10d return: {events['fwd_10d'].mean():.2f}%")
print(f"Median 10d return: {events['fwd_10d'].median():.2f}%")
print(f"Std dev: {events['fwd_10d'].std():.2f}%")
print(f"Skewness: {events['fwd_10d'].skew():.2f}")
print(f"Kurtosis: {events['fwd_10d'].kurtosis():.2f}")
print()
for low, high, label in [(-100,-10,'<-10%'), (-10,-3,'-10 to -3%'), (-3,0,'-3 to 0%'),
                           (0,3,'0 to +3%'), (3,10,'+3 to +10%'), (10,20,'+10 to +20%'), (20,100,'>+20%')]:
    cnt = ((events['fwd_10d'] > low) & (events['fwd_10d'] <= high)).sum()
    pct = cnt/len(events)*100
    bar = '#' * int(pct)
    print(f"  {label:>12s}: {cnt:>5d} ({pct:>5.1f}%) {bar}")

# ── 12. Yearly ──
print("\n" + "="*80)
print("12. YEARLY BREAKDOWN")
print("="*80)
for yr in sorted(events['year'].unique()):
    sub = events[events['year']==yr]
    r = analyze_stratum(sub, str(yr))
    if r:
        print(f"  {yr}: n={r['n']:>4d} WR={r['wr']:>5.1f}% avg10d={r['avg_ret']:>+6.2f}% target={r['target_rate']:>4.1f}% stop={r['stop_rate']:>4.1f}%")

print(f"\nTime: {time.time()-t0:.0f}s")
