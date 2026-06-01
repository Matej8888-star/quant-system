"""Post-breakout volume-price interaction analysis.
Key question: What post-breakout patterns separate winners from losers?
"""
import pickle, time
import numpy as np
import pandas as pd
from scipy import stats

t0 = time.time()

print("Loading data...")
events = pd.read_pickle('quant/cache/signal_events.pkl')
events = events[(events['turnover'] > 0) & (events['atr_pct'] > 0)].copy()

with open('quant/cache/kline_all_bs.pkl', 'rb') as f:
    all_data = pickle.load(f)

# ── Extract post-breakout features from raw kline ──
print("Extracting post-breakout features from raw price paths...")

features = []
matched = 0
failed = 0

for _, ev in events.iterrows():
    code = ev['code']
    entry_date = str(ev['date'])
    entry_px = ev['entry_price']

    df = all_data.get(code)
    if df is None:
        failed += 1
        continue

    df = df.copy()
    df['date'] = df['date'].astype(str)
    matches = df[df['date'] == entry_date]
    if matches.empty:
        failed += 1
        continue

    entry_idx = matches.index[0]
    n = len(df)

    # ── Post-breakout features ──
    close = df['close'].values
    high = df['high'].values
    low = df['low'].values
    open_p = df['open'].values
    volume = df['volume'].values

    # Day 1-5 post-entry price and volume behavior
    def safe_get(arr, offset):
        idx = entry_idx + offset
        if 0 <= idx < n:
            return arr[idx]
        return np.nan

    # Price features
    ret_d1 = (safe_get(close, 1) - entry_px) / entry_px * 100 if not np.isnan(safe_get(close, 1)) else np.nan
    ret_d2 = (safe_get(close, 2) - entry_px) / entry_px * 100 if not np.isnan(safe_get(close, 2)) else np.nan
    ret_d3 = (safe_get(close, 3) - entry_px) / entry_px * 100 if not np.isnan(safe_get(close, 3)) else np.nan
    ret_d5 = (safe_get(close, 5) - entry_px) / entry_px * 100 if not np.isnan(safe_get(close, 5)) else np.nan

    # Max favorable excursion (how high did it go in first 5 days?)
    highs_5d = [safe_get(high, j) for j in range(1, 6)]
    highs_5d = [h for h in highs_5d if not np.isnan(h)]
    max_excursion = (max(highs_5d) - entry_px) / entry_px * 100 if highs_5d else np.nan

    # Max adverse excursion (how low did it go?)
    lows_5d = [safe_get(low, j) for j in range(1, 6)]
    lows_5d = [l for l in lows_5d if not np.isnan(l)]
    max_adverse = (min(lows_5d) - entry_px) / entry_px * 100 if lows_5d else np.nan

    # Volume features
    vol_entry = safe_get(volume, 0)
    vol_d1 = safe_get(volume, 1)
    vol_d2 = safe_get(volume, 2)
    vol_d3 = safe_get(volume, 3)
    vol_d5 = safe_get(volume, 5)

    # Volume persistence: avg of next 2 days / entry day volume
    if not np.isnan(vol_entry) and vol_entry > 0:
        vol_next_avg = np.nanmean([vol_d1, vol_d2])
        vol_persistence = vol_next_avg / vol_entry
    else:
        vol_persistence = np.nan

    # Volume trend: is volume increasing or decreasing post-breakout?
    if not np.isnan(vol_d1) and not np.isnan(vol_d3) and vol_d1 > 0:
        vol_trend = (vol_d3 - vol_d1) / vol_d1
    else:
        vol_trend = np.nan

    # Pre-breakout avg volume (20 days before entry)
    vol_pre = np.mean([safe_get(volume, -j) for j in range(1, 21) if not np.isnan(safe_get(volume, -j))]) if entry_idx >= 20 else np.nan

    # Volume ratio (entry vs pre-breakout)
    vol_ratio_entry = vol_entry / vol_pre if not np.isnan(vol_pre) and vol_pre > 0 else np.nan

    # Gap: did it gap up on entry day? (entry open vs previous close)
    prev_close = safe_get(close, -1)
    entry_open = safe_get(open_p, 0)
    if not np.isnan(prev_close) and prev_close > 0 and not np.isnan(entry_open):
        gap_pct = (entry_open - prev_close) / prev_close * 100
    else:
        gap_pct = np.nan

    # Intraday range on entry day
    entry_high = safe_get(high, 0)
    entry_low = safe_get(low, 0)
    if not np.isnan(entry_high) and not np.isnan(entry_low) and entry_px > 0:
        intraday_range = (entry_high - entry_low) / entry_px * 100
    else:
        intraday_range = np.nan

    # Close position within day's range on entry
    if not np.isnan(entry_high) and not np.isnan(entry_low) and entry_high > entry_low:
        close_position = (entry_px - entry_low) / (entry_high - entry_low)
    else:
        close_position = np.nan

    # Recovery speed: days to get back to entry price after any dip
    recovery_days = 0
    dipped = False
    for j in range(1, min(11, n - entry_idx)):
        if safe_get(close, j) < entry_px * 0.98:  # dipped more than 2%
            dipped = True
        if dipped and safe_get(close, j) >= entry_px:  # recovered
            recovery_days = j
            break
    if dipped and recovery_days == 0:
        recovery_days = 99  # never recovered

    # ── Outcome ──
    outcome_10d = ev['fwd_10d']
    is_winner = 1 if outcome_10d > 0 else 0
    is_big_winner = 1 if outcome_10d > 10 else 0

    features.append({
        'code': code, 'date': entry_date,
        # Price features
        'ret_d1': round(ret_d1, 2) if not np.isnan(ret_d1) else np.nan,
        'ret_d2': round(ret_d2, 2) if not np.isnan(ret_d2) else np.nan,
        'ret_d3': round(ret_d3, 2) if not np.isnan(ret_d3) else np.nan,
        'ret_d5': round(ret_d5, 2) if not np.isnan(ret_d5) else np.nan,
        'max_excursion_5d': round(max_excursion, 2) if not np.isnan(max_excursion) else np.nan,
        'max_adverse_5d': round(max_adverse, 2) if not np.isnan(max_adverse) else np.nan,
        # Volume features
        'vol_persistence': round(vol_persistence, 3) if not np.isnan(vol_persistence) else np.nan,
        'vol_trend': round(vol_trend, 3) if not np.isnan(vol_trend) else np.nan,
        'vol_ratio_entry': round(vol_ratio_entry, 2) if not np.isnan(vol_ratio_entry) else np.nan,
        # Gap & intraday
        'gap_pct': round(gap_pct, 2) if not np.isnan(gap_pct) else np.nan,
        'intraday_range': round(intraday_range, 2) if not np.isnan(intraday_range) else np.nan,
        'close_position': round(close_position, 2) if not np.isnan(close_position) else np.nan,
        # Recovery
        'recovery_days': recovery_days,
        # Outcomes
        'outcome_10d': outcome_10d,
        'is_winner': is_winner,
        'is_big_winner': is_big_winner,
        # Original features for reference
        'market_cap': ev['market_cap'],
        'box_amp': ev['box_amp'],
        'vol_ratio': ev['vol_ratio'],
        'breakout_gain': ev['breakout_gain'],
        'regime': ev['regime'],
        'sector': ev['sector'],
    })
    matched += 1

print(f"Matched: {matched}, Failed: {failed}")

# ── Analysis ──
feat_df = pd.DataFrame(features).dropna(subset=['vol_persistence', 'max_adverse_5d', 'max_excursion_5d', 'ret_d1', 'gap_pct'])
winners = feat_df[feat_df['is_winner'] == 1]
losers = feat_df[feat_df['is_winner'] == 0]

print(f"\nValid events with full features: {len(feat_df)}")
print(f"Winners: {len(winners)}, Losers: {len(losers)}")

# ── 1. Feature comparison: winners vs losers ──
print("\n" + "="*80)
print("1. POST-BREAKOUT FEATURES: WINNERS vs LOSERS")
print("="*80)

compare_features = [
    ('ret_d1', 'Day 1 return (%)'),
    ('ret_d2', 'Day 2 return (%)'),
    ('ret_d3', 'Day 3 return (%)'),
    ('ret_d5', 'Day 5 return (%)'),
    ('max_excursion_5d', 'Max upside in 5 days (%)'),
    ('max_adverse_5d', 'Max drawdown in 5 days (%)'),
    ('vol_persistence', 'Vol persistence (D1-2/D0)'),
    ('vol_trend', 'Vol trend (D3-D1)/D1'),
    ('vol_ratio_entry', 'Entry vol ratio'),
    ('gap_pct', 'Gap at entry (%)'),
    ('intraday_range', 'Intraday range (%)'),
    ('close_position', 'Close position in range'),
    ('recovery_days', 'Recovery days'),
]

print(f"\n{'Feature':<30} {'Winners':>10} {'Losers':>10} {'Diff':>10} {'t-stat':>8} {'p-val':>8}")
print("-" * 80)
for col, name in compare_features:
    w_mean = winners[col].mean()
    l_mean = losers[col].mean()
    diff = w_mean - l_mean
    t_stat, p_val = stats.ttest_ind(winners[col].dropna(), losers[col].dropna())
    sig = ' ***' if p_val < 0.001 else ' **' if p_val < 0.01 else ' *' if p_val < 0.05 else ''
    print(f"{name:<30} {w_mean:>9.2f} {l_mean:>9.2f} {diff:>+9.2f} {t_stat:>7.2f} {p_val:>7.4f}{sig}")

# ── 2. Volume persistence as a filter ──
print("\n" + "="*80)
print("2. VOLUME PERSISTENCE — single best post-breakout filter?")
print("="*80)

for low, high, label in [(0, 0.3, 'Vol dries up <30%'), (0.3, 0.5, 'Vol 30-50%'),
                           (0.5, 0.7, 'Vol 50-70%'), (0.7, 1.0, 'Vol 70-100%'),
                           (1.0, 1.5, 'Vol sustained 100-150%'), (1.5, 10, 'Vol expanding >150%')]:
    sub = feat_df[(feat_df['vol_persistence'] >= low) & (feat_df['vol_persistence'] < high)]
    if len(sub) >= 20:
        wr = sub['is_winner'].mean() * 100
        avg_ret = sub['outcome_10d'].mean()
        print(f"  {label:<25s} n={len(sub):>5d}  WR={wr:>5.1f}%  avg10d={avg_ret:>+6.2f}%  bigW={sub['is_big_winner'].mean()*100:>4.1f}%")

# ── 3. Combined filter: low adverse excursion + vol persistence ──
print("\n" + "="*80)
print("3. COMBINED POST-BREAKOUT FILTERS")
print("="*80)

combos = [
    ('max_adverse_5d > -3%', feat_df['max_adverse_5d'] > -3),
    ('max_adverse_5d > -5%', feat_df['max_adverse_5d'] > -5),
    ('vol_persistence > 0.7', feat_df['vol_persistence'] > 0.7),
    ('vol_persistence > 1.0', feat_df['vol_persistence'] > 1.0),
    ('gap_pct > 0', feat_df['gap_pct'] > 0),
    ('close_position > 0.5', feat_df['close_position'] > 0.5),
    ('intraday_range < 5%', feat_df['intraday_range'] < 5),
    ('ret_d1 > 0', feat_df['ret_d1'] > 0),
    ('ret_d1 > 1%', feat_df['ret_d1'] > 1),
    # Combined
    ('adv<3% AND vol>0.7', (feat_df['max_adverse_5d'] > -3) & (feat_df['vol_persistence'] > 0.7)),
    ('adv<5% AND vol>1.0', (feat_df['max_adverse_5d'] > -5) & (feat_df['vol_persistence'] > 1.0)),
    ('ret_d1>0 AND vol>0.7', (feat_df['ret_d1'] > 0) & (feat_df['vol_persistence'] > 0.7)),
    ('ret_d1>1 AND vol>1.0', (feat_df['ret_d1'] > 1) & (feat_df['vol_persistence'] > 1.0)),
    ('ALL: adv<3% & vol>0.7 & ret_d1>0 & gap>0',
     (feat_df['max_adverse_5d'] > -3) & (feat_df['vol_persistence'] > 0.7) &
     (feat_df['ret_d1'] > 0) & (feat_df['gap_pct'] > 0)),
    ('ALL strict: adv<3% & vol>1.0 & ret_d1>1 & close>0.5',
     (feat_df['max_adverse_5d'] > -3) & (feat_df['vol_persistence'] > 1.0) &
     (feat_df['ret_d1'] > 1) & (feat_df['close_position'] > 0.5)),
]

print(f"\n{'Filter':<40s} {'n':>5} {'WR%':>6} {'avg10d':>8} {'bigW%':>6} {'p_val':>7}")
print("-" * 75)
for name, mask in combos:
    sub = feat_df[mask]
    if len(sub) >= 20:
        wr = sub['is_winner'].mean() * 100
        avg_ret = sub['outcome_10d'].mean()
        big_w = sub['is_big_winner'].mean() * 100
        t_stat, p_val = stats.ttest_1samp(sub['outcome_10d'].dropna(), 0)
        print(f"  {name:<40s} {len(sub):>5} {wr:>5.1f}% {avg_ret:>+7.2f}% {big_w:>5.1f}% {p_val:>7.4f}")

# ── 4. Forward-looking filter: how good can it get? ──
print("\n" + "="*80)
print("4. FORWARD-LOOKING CEILING (best theoretically possible)")
print("="*80)
print("If we could perfectly predict winners using post-breakout features...")
print("(These use FUTURE data to show theoretical ceiling, NOT tradable)")

# Perfect hindsight: filter by actual 10d outcome
for threshold in [0, 3, 5, 10]:
    sub = feat_df[feat_df['outcome_10d'] > threshold]
    print(f"  outcome_10d > {threshold:>+3}%: n={len(sub):>5}  WR={sub['is_winner'].mean()*100:.0f}%  avg10d={sub['outcome_10d'].mean():+.2f}%")

print(f"\nTotal time: {time.time()-t0:.0f}s")
