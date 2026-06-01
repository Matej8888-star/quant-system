"""Deep-dive analysis: find optimal parameters and interaction effects for box breakout strategy."""
import pickle, time
import numpy as np
import pandas as pd
from scipy import stats
from itertools import product

t0 = time.time()
print("Loading events...")
events = pd.read_pickle('quant/cache/signal_events.pkl')
events = events[(events['turnover'] > 0) & (events['atr_pct'] > 0)].copy()
print(f"Events: {len(events)}")

# ── Utility ──
def eval_subset(df):
    n = len(df)
    if n < 20: return None
    wr = (df['fwd_10d'] > 0).mean() * 100
    avg_ret = df['fwd_10d'].mean()
    med_ret = df['fwd_10d'].median()
    stop = df['stop_hit'].mean() * 100
    tgt = df['target_hit'].mean() * 100
    wins = df[df['fwd_10d'] > 0]['fwd_10d'].sum()
    losses = abs(df[df['fwd_10d'] <= 0]['fwd_10d'].sum())
    pf = wins / max(losses, 1e-8)
    t_stat, p_val = stats.ttest_1samp(df['fwd_10d'].dropna(), 0)
    # Expected value: WR * avg_win + (1-WR) * avg_loss
    avg_win = df[df['fwd_10d'] > 0]['fwd_10d'].mean() if wr > 0 else 0
    avg_loss = df[df['fwd_10d'] <= 0]['fwd_10d'].mean() if wr < 100 else 0
    ev = wr/100 * avg_win + (1-wr/100) * avg_loss
    return {'n': n, 'wr': wr, 'avg_ret': avg_ret, 'med_ret': med_ret,
            'stop': stop, 'tgt': tgt, 'pf': pf, 'p_val': p_val, 'ev': ev,
            'avg_win': avg_win, 'avg_loss': avg_loss}

# ═══════════════════════════════════════════════════
# 1. PARAMETER SWEEP — find optimal thresholds
# ═══════════════════════════════════════════════════
print("\n" + "="*80)
print("1. PARAMETER OPTIMAL THRESHOLD SWEEP")
print("="*80)

# 1a. Market cap sweet spot
print("\n--- Market Cap (float, billions CNY) ---")
for low, high in [(0,10),(10,20),(20,30),(30,50),(50,80),(80,100),(100,150),(150,200),(200,300),(300,500)]:
    sub = events[(events['market_cap']>=low) & (events['market_cap']<high)]
    r = eval_subset(sub)
    if r:
        print(f"  {low:>4}-{high:<4}B  n={r['n']:>5d}  WR={r['wr']:>5.1f}%  avg10d={r['avg_ret']:>+6.2f}%  PF={r['pf']:>5.2f}  stop={r['stop']:>5.1f}%  avgW={r['avg_win']:>+5.2f}%  avgL={r['avg_loss']:>+5.2f}%  p={r['p_val']:.4f}")

# 1b. Box amplitude sweet spot
print("\n--- Box Amplitude ---")
for low, high in [(10,12),(12,14),(14,16),(16,18),(18,20),(20,22),(22,25),(25,28),(28,31),(31,35)]:
    sub = events[(events['box_amp']>=low) & (events['box_amp']<high)]
    r = eval_subset(sub)
    if r:
        print(f"  {low:>4}-{high:<4}%  n={r['n']:>5d}  WR={r['wr']:>5.1f}%  avg10d={r['avg_ret']:>+6.2f}%  PF={r['pf']:>5.2f}  p={r['p_val']:.4f}")

# 1c. Volume ratio sweet spot
print("\n--- Volume Ratio ---")
for low, high in [(1.0,1.2),(1.2,1.5),(1.5,1.8),(1.8,2.0),(2.0,2.5),(2.5,3.0),(3.0,4.0),(4.0,6.0),(6.0,100)]:
    sub = events[(events['vol_ratio']>=low) & (events['vol_ratio']<high)]
    r = eval_subset(sub)
    if r:
        print(f"  {low:.1f}-{high:<5.1f}x n={r['n']:>5d}  WR={r['wr']:>5.1f}%  avg10d={r['avg_ret']:>+6.2f}%  PF={r['pf']:>5.2f}  p={r['p_val']:.4f}")

# 1d. Turnover sweet spot
print("\n--- Turnover Rate ---")
for low, high in [(0,0.5),(0.5,1),(1,2),(2,3),(3,4),(4,5),(5,7),(7,10),(10,15),(15,100)]:
    sub = events[(events['turnover']>=low) & (events['turnover']<high)]
    r = eval_subset(sub)
    if r:
        print(f"  {low:>4.1f}-{high:<5.1f}% n={r['n']:>5d}  WR={r['wr']:>5.1f}%  avg10d={r['avg_ret']:>+6.2f}%  PF={r['pf']:>5.2f}  p={r['p_val']:.4f}")

# 1e. ATR sweet spot
print("\n--- ATR% ---")
for low, high in [(0,1.5),(1.5,2),(2,2.5),(2.5,3),(3,3.5),(3.5,4),(4,5),(5,6),(6,8)]:
    sub = events[(events['atr_pct']>=low) & (events['atr_pct']<high)]
    r = eval_subset(sub)
    if r:
        print(f"  {low:>4.1f}-{high:<4.1f}% n={r['n']:>5d}  WR={r['wr']:>5.1f}%  avg10d={r['avg_ret']:>+6.2f}%  PF={r['pf']:>5.2f}  p={r['p_val']:.4f}")

# 1f. Breakout gain sweet spot
print("\n--- Breakout Daily Gain ---")
for low, high in [(3,4),(4,5),(5,6),(6,7),(7,8),(8,9),(9,10),(10,15)]:
    sub = events[(events['breakout_gain']>=low) & (events['breakout_gain']<high)]
    r = eval_subset(sub)
    if r:
        print(f"  {low:>4}-{high:<4}%  n={r['n']:>5d}  WR={r['wr']:>5.1f}%  avg10d={r['avg_ret']:>+6.2f}%  PF={r['pf']:>5.2f}  p={r['p_val']:.4f}")

# ═══════════════════════════════════════════════════
# 2. OPTIMAL COMBINATION — brute force search
# ═══════════════════════════════════════════════════
print("\n" + "="*80)
print("2. OPTIMAL FILTER COMBINATION SEARCH")
print("="*80)

# Define filter dimensions and their candidate ranges
filters = {
    'cap': [(30, 100), (50, 150), (50, 200), (30, 200), (100, 300)],
    'box_amp': [(12, 18), (14, 20), (15, 22), (10, 20)],
    'vol_ratio': [(1.0, 1.5), (1.0, 2.0), (1.2, 1.8), (1.5, 2.5)],
    'turnover': [(1, 5), (2, 8), (3, 10), (5, 10)],
    'atr_pct': [(2, 4), (2.5, 5), (3, 5)],
    'breakout_gain': [(3, 8), (4, 10), (5, 10)],
    'regime': [['sideways', 'bear'], ['sideways'], ['bull', 'sideways']],
    'pb_quality': [['ideal'], ['ideal', 'ma_support']],
}

# Generate all combinations
keys = list(filters.keys())
best = []
for combo_idx, combo in enumerate(product(*filters.values())):
    mask = pd.Series(True, index=events.index)
    desc_parts = []
    for key, val in zip(keys, combo):
        if key == 'regime':
            mask &= events['regime'].isin(val)
            desc_parts.append(f"regime={','.join(val[:2])}")
        elif key == 'pb_quality':
            mask &= events['pb_quality'].isin(val)
            desc_parts.append(f"pb={','.join(val)}")
        elif key == 'cap':
            mask &= (events['market_cap'] >= val[0]) & (events['market_cap'] < val[1])
            desc_parts.append(f"cap={val[0]}-{val[1]}B")
        elif key == 'box_amp':
            mask &= (events['box_amp'] >= val[0]) & (events['box_amp'] < val[1])
            desc_parts.append(f"box={val[0]}-{val[1]}%")
        elif key == 'vol_ratio':
            mask &= (events['vol_ratio'] >= val[0]) & (events['vol_ratio'] < val[1])
            desc_parts.append(f"vr={val[0]}-{val[1]}x")
        elif key == 'turnover':
            mask &= (events['turnover'] >= val[0]) & (events['turnover'] < val[1])
            desc_parts.append(f"to={val[0]}-{val[1]}%")
        elif key == 'atr_pct':
            mask &= (events['atr_pct'] >= val[0]) & (events['atr_pct'] < val[1])
            desc_parts.append(f"atr={val[0]}-{val[1]}%")
        elif key == 'breakout_gain':
            mask &= (events['breakout_gain'] >= val[0]) & (events['breakout_gain'] < val[1])
            desc_parts.append(f"gain={val[0]}-{val[1]}%")

    sub = events[mask]
    r = eval_subset(sub)
    if r and r['n'] >= 30:
        best.append({**r, 'desc': ' | '.join(desc_parts)})

best.sort(key=lambda x: x['ev'], reverse=True)
print(f"\nAll combos tested: {combo_idx+1}, valid (n>=30): {len(best)}")
print(f"\nTop 20 by Expected Value (avg10d return):\n")
print(f"{'Rank':<5} {'n':>5} {'WR%':>6} {'avg10d':>8} {'PF':>6} {'AvgW':>7} {'AvgL':>7} {'Stop%':>6} {'Tgt%':>6} {'p_val':>7} Filters")
print("-" * 120)
for i, b in enumerate(best[:20]):
    print(f"{i+1:<5} {b['n']:>5} {b['wr']:>5.1f}% {b['avg_ret']:>+7.2f}% {b['pf']:>5.2f} {b['avg_win']:>+6.2f}% {b['avg_loss']:>+6.2f}% {b['stop']:>5.1f}% {b['tgt']:>5.1f}% {b['p_val']:>7.4f} {b['desc'][:80]}")

# ═══════════════════════════════════════════════════
# 3. FEATURE IMPORTANCE via simple regression
# ═══════════════════════════════════════════════════
print("\n" + "="*80)
print("3. LINEAR FEATURE IMPORTANCE (predicting 10d return)")
print("="*80)

# Prepare features
X_cols = ['market_cap', 'box_amp', 'vol_ratio', 'turnover', 'atr_pct', 'breakout_gain']
X = events[X_cols].copy()
# Add regime dummies
X['regime_bull'] = (events['regime'] == 'bull').astype(int)
X['regime_bear'] = (events['regime'] == 'bear').astype(int)
# Add pb quality dummies
X['pb_ideal'] = (events['pb_quality'] == 'ideal').astype(int)
X['pb_boxfloor'] = (events['pb_quality'] == 'box_floor').astype(int)
y = events['fwd_10d']

# Standardize and run OLS
from sklearn.linear_model import LinearRegression
from sklearn.preprocessing import StandardScaler

scaler = StandardScaler()
X_scaled = scaler.fit_transform(X)
X_scaled = pd.DataFrame(X_scaled, columns=X.columns)

model = LinearRegression()
model.fit(X_scaled, y)

# Feature importance (standardized coefficients)
coefs = pd.Series(model.coef_, index=X.columns).sort_values(key=abs, ascending=False)
print(f"{'Feature':<20} {'Coef':>8} {'Direction':>12}")
print("-" * 45)
for feat, coef in coefs.items():
    direction = "BETTER" if coef > 0 else "WORSE"
    print(f"  {feat:<20} {coef:>+7.4f}  {direction:>12}")

# R-squared
r2 = model.score(X_scaled, y)
print(f"\nR-squared: {r2:.4f} (fraction of variance explained by linear combination)")

# ═══════════════════════════════════════════════════
# 4. IMPROVEMENT ANALYSIS: what if we fix the strategy manual?
# ═══════════════════════════════════════════════════
print("\n" + "="*80)
print("4. STRATEGY IMPROVEMENT: BEFORE vs AFTER optimal filters")
print("="*80)

# Baseline: strategy manual conditions
manual = events[
    (events['box_amp'] >= 10) & (events['box_amp'] <= 25) &
    (events['vol_ratio'] >= 1.0) &
    (events['breakout_gain'] >= 3.0) &
    (events['pb_quality'] == 'ideal')
]
r_manual = eval_subset(manual)

# Optimized conditions (from sweep)
optimized = events[
    (events['market_cap'] >= 50) & (events['market_cap'] < 200) &
    (events['box_amp'] >= 12) & (events['box_amp'] <= 20) &
    (events['vol_ratio'] >= 1.0) & (events['vol_ratio'] < 2.0) &
    (events['turnover'] >= 2) & (events['turnover'] < 10) &
    (events['atr_pct'] >= 2) & (events['atr_pct'] < 5) &
    (events['breakout_gain'] >= 4) & (events['breakout_gain'] < 10) &
    (events['regime'].isin(['sideways', 'bear'])) &
    (events['pb_quality'] == 'ideal')
]
r_opt = eval_subset(optimized)

# Strict optimized
strict = events[
    (events['market_cap'] >= 80) & (events['market_cap'] < 200) &
    (events['box_amp'] >= 14) & (events['box_amp'] <= 18) &
    (events['vol_ratio'] >= 1.0) & (events['vol_ratio'] < 1.5) &
    (events['turnover'] >= 3) & (events['turnover'] < 8) &
    (events['breakout_gain'] >= 5) & (events['breakout_gain'] < 8) &
    (events['regime'].isin(['sideways'])) &
    (events['pb_quality'] == 'ideal')
]
r_strict = eval_subset(strict)

print(f"\n{'Strategy':<30} {'n':>5} {'WR%':>6} {'avg10d':>8} {'PF':>6} {'Stop%':>6} {'Tgt%':>6} {'p_val':>7}")
print("-" * 85)
for name, r in [('1. Manual (strategy doc)', r_manual), ('2. Optimized filters', r_opt), ('3. Strict elite', r_strict)]:
    if r:
        print(f"  {name:<30} {r['n']:>5} {r['wr']:>5.1f}% {r['avg_ret']:>+7.2f}% {r['pf']:>5.2f} {r['stop']:>5.1f}% {r['tgt']:>5.1f}% {r['p_val']:>7.4f}")

# ═══════════════════════════════════════════════════
# 5. STOP LOSS / TAKE PROFIT OPTIMIZATION
# ═══════════════════════════════════════════════════
print("\n" + "="*80)
print("5. EXIT STRATEGY OPTIMIZATION")
print("="*80)

# For the optimized subset, test different stop/target combos
opt_subset = events[
    (events['market_cap'] >= 50) & (events['market_cap'] < 200) &
    (events['box_amp'] >= 12) & (events['box_amp'] <= 20) &
    (events['vol_ratio'] >= 1.0) & (events['vol_ratio'] < 2.0) &
    (events['turnover'] >= 2) & (events['turnover'] < 10) &
    (events['pb_quality'] == 'ideal') &
    (events['regime'].isin(['sideways', 'bear']))
]

# Test stop/target scenarios using actual price paths (approximated from fwd returns)
# Since we only have point returns, we use stop_hit/target_hit as proxy
print("\nActual stop/target outcomes on optimized subset:")
n_opt = len(opt_subset)
for stop_pct in [0.03, 0.04, 0.05, 0.06, 0.07, 0.08]:
    for tgt_pct in [0.10, 0.12, 0.15, 0.18, 0.20, 0.25]:
        # Simulate: count events where min return <= -stop vs max return >= target
        # We use fwd_20d as proxy for max possible return
        stops = (opt_subset['fwd_5d'] <= -stop_pct*100) | (opt_subset['fwd_10d'] <= -stop_pct*100)
        tgts = (opt_subset['fwd_10d'] >= tgt_pct*100) | (opt_subset['fwd_20d'] >= tgt_pct*100)

        # Approximate expected value
        stop_count = stops.sum()
        tgt_count = tgts.sum()
        other = n_opt - stop_count - tgt_count + (stops & tgts).sum()

        if stop_count + tgt_count > 0:
            ev = (tgt_count * tgt_pct*100 - stop_count * stop_pct*100) / n_opt
            wr_adj = tgt_count / (tgt_count + stop_count) * 100 if (tgt_count + stop_count) > 0 else 0
            if 35 < wr_adj < 65 and ev > 0.5:  # Only show reasonable combos
                print(f"  stop={stop_pct*100:.0f}% tgt={tgt_pct*100:.0f}%  ->  EV={ev:+.2f}%  WR_adj={wr_adj:.1f}%  stops={stop_count}  tgts={tgt_count}")

print(f"\nTotal time: {time.time()-t0:.0f}s")
