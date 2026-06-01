"""Adaptive position management based on post-breakout volume-price behavior.
Replaces fixed -6%/+18% with dynamic daily monitoring.
"""
import pickle, time
import numpy as np
import pandas as pd

t0 = time.time()

print("Loading data...")
events = pd.read_pickle('quant/cache/signal_events.pkl')
events = events[(events['turnover'] > 0) & (events['atr_pct'] > 0)].copy()

with open('quant/cache/kline_all_bs.pkl', 'rb') as f:
    all_data = pickle.load(f)

# ── Adaptive position manager ──
def adaptive_manage(df, entry_idx, entry_px, config):
    """
    Dynamic position management based on post-breakout behavior.

    Rules (checked daily):
      1. Day 1 guard: if close < entry * (1 + day1_min_return), CUT
      2. Volume check: if vol_persistence < vol_min, CUT
      3. Adverse excursion: if low < entry * (1 - max_adverse), CUT
      4. Trailing stop: after surviving 3 days, trail at recent swing low
      5. Momentum target: if close > entry * (1 + momentum_target), TAKE PROFIT
      6. Time stop: max_hold days
    """
    n = len(df)
    close = df['close'].values
    high = df['high'].values
    low = df['low'].values
    volume = df['volume'].values

    entry_vol = volume[entry_idx]
    lowest_since_entry = entry_px
    highest_since_entry = entry_px

    exit_idx = None
    exit_reason = 'time_stop'
    exit_px = None

    max_hold = config.get('max_hold', 15)
    day1_min_return = config.get('day1_min_return', -0.02)
    vol_min = config.get('vol_min', 0.5)
    max_adverse = config.get('max_adverse', 0.03)
    momentum_target = config.get('momentum_target', 0.15)
    trail_pct = config.get('trail_pct', 0.05)

    for j in range(1, min(max_hold + 1, n - entry_idx)):
        idx = entry_idx + j
        day_close = close[idx]
        day_high = high[idx]
        day_low = low[idx]
        day_vol = volume[idx]

        # Update tracking
        lowest_since_entry = min(lowest_since_entry, day_low)
        highest_since_entry = max(highest_since_entry, day_high)

        # Rule 1: Day 1 minimum return guard
        if j == 1:
            ret_d1 = (day_close - entry_px) / entry_px
            if ret_d1 < day1_min_return:
                exit_idx = idx
                exit_reason = 'day1_guard'
                exit_px = day_close
                break

        # Rule 2: Volume persistence check (days 2-3)
        if j in [2, 3] and entry_vol > 0:
            # Use average volume of post-entry days vs entry volume
            vols_so_far = [volume[entry_idx + k] for k in range(1, j+1) if entry_idx + k < n]
            avg_vol = np.mean(vols_so_far) if vols_so_far else day_vol
            vol_persist = avg_vol / entry_vol
            if vol_persist < vol_min:
                exit_idx = idx
                exit_reason = 'vol_dried_up'
                exit_px = day_close
                break

        # Rule 3: Adverse excursion guard (daily)
        adverse = (day_low - entry_px) / entry_px
        if adverse < -max_adverse:
            exit_idx = idx
            exit_reason = 'adverse_excursion'
            exit_px = entry_px * (1 - max_adverse)
            break

        # Rule 4: Trailing stop (after day 3)
        if j >= 3:
            trail_stop = highest_since_entry * (1 - trail_pct)
            if day_low <= trail_stop:
                exit_idx = idx
                exit_reason = 'trailing_stop'
                exit_px = trail_stop
                break

        # Rule 5: Momentum target
        if day_high >= entry_px * (1 + momentum_target):
            exit_idx = idx
            exit_reason = 'momentum_target'
            exit_px = entry_px * (1 + momentum_target)
            break

    if exit_idx is None:
        exit_idx = min(entry_idx + max_hold, n - 1)
        exit_px = close[exit_idx]
        exit_reason = 'time_stop'

    hold_days = exit_idx - entry_idx
    pnl = (exit_px - entry_px) / entry_px

    return {
        'exit_date': str(df['date'].values[exit_idx]),
        'exit_price': round(exit_px, 3),
        'exit_reason': exit_reason,
        'pnl_pct': round(pnl * 100, 2),
        'hold_days': hold_days,
        'is_win': pnl > 0,
        'max_favorable': round((highest_since_entry - entry_px) / entry_px * 100, 2),
        'max_adverse': round((lowest_since_entry - entry_px) / entry_px * 100, 2),
    }


# ── Run backtests ──
def run_strategy(event_df, config, label):
    trades = []
    failed = 0
    for _, ev in event_df.iterrows():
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
        if entry_idx >= len(df) - 1:
            failed += 1
            continue

        result = adaptive_manage(df, entry_idx, entry_px, config)
        trades.append({
            'code': code,
            'entry_date': entry_date,
            'entry_price': entry_px,
            **result,
            'regime': ev.get('regime', ''),
            'sector': ev.get('sector', ''),
        })

    df_t = pd.DataFrame(trades)
    n = len(df_t)
    if n == 0:
        return {'label': label, 'n': 0, 'failed': failed}

    n_win = df_t['is_win'].sum()
    wr = n_win / n * 100
    avg_win = df_t[df_t['is_win']]['pnl_pct'].mean() if n_win > 0 else 0
    avg_loss = abs(df_t[~df_t['is_win']]['pnl_pct'].mean()) if n - n_win > 0 else 0
    total_ret = df_t['pnl_pct'].sum()
    wins_sum = df_t[df_t['is_win']]['pnl_pct'].sum()
    losses_sum = abs(df_t[~df_t['is_win']]['pnl_pct'].sum())
    pf = wins_sum / losses_sum if losses_sum > 0 else 0

    df_t['year'] = df_t['entry_date'].str[:4]
    yearly = df_t.groupby('year').agg(n=('pnl_pct','count'), wr=('is_win','mean'), ret=('pnl_pct','sum'))
    yearly['wr'] = yearly['wr'] * 100

    reasons = df_t['exit_reason'].value_counts().to_dict()

    return {
        'label': label, 'n': n, 'failed': failed,
        'wr': round(wr, 1), 'avg_win': round(avg_win, 2),
        'avg_loss': round(avg_loss, 2), 'pf': round(pf, 2),
        'total_ret': round(total_ret, 2), 'avg_hold': round(df_t['hold_days'].mean(), 1),
        'reasons': reasons, 'yearly': yearly,
        'avg_max_fav': round(df_t['max_favorable'].mean(), 2),
        'avg_max_adv': round(df_t['max_adverse'].mean(), 2),
    }

# ── Configuration variants ──
# Use ALL 4933 signals (no pre-filtering) to test pure position management
print(f"\nTesting adaptive management on ALL {len(events)} signals")
print("="*80)

configs = [
    # Baseline: fixed -6% / +18% / 12d
    ('Baseline (fixed -6%/+18%)', {
        'max_hold': 12, 'day1_min_return': -1.0,  # never trigger
        'vol_min': 0.0, 'max_adverse': 0.07,       # essentially -7%
        'momentum_target': 0.18, 'trail_pct': 0.99  # never trigger
    }),

    # Adaptive v1: tight day-1 guard, moderate volume
    ('Adaptive v1', {
        'max_hold': 15, 'day1_min_return': -0.03,
        'vol_min': 0.5, 'max_adverse': 0.05,
        'momentum_target': 0.18, 'trail_pct': 0.08
    }),

    # Adaptive v2: very tight adverse, high volume requirement
    ('Adaptive v2 (tight)', {
        'max_hold': 15, 'day1_min_return': -0.02,
        'vol_min': 0.7, 'max_adverse': 0.03,
        'momentum_target': 0.15, 'trail_pct': 0.05
    }),

    # Adaptive v3: moderate everything, longer hold
    ('Adaptive v3 (balanced)', {
        'max_hold': 20, 'day1_min_return': -0.03,
        'vol_min': 0.5, 'max_adverse': 0.04,
        'momentum_target': 0.20, 'trail_pct': 0.06
    }),

    # Adaptive v4: very aggressive - let winners run
    ('Adaptive v4 (let run)', {
        'max_hold': 25, 'day1_min_return': -0.04,
        'vol_min': 0.4, 'max_adverse': 0.06,
        'momentum_target': 0.25, 'trail_pct': 0.07
    }),
]

results = []
for label, cfg in configs:
    print(f"\nRunning: {label}...")
    r = run_strategy(events, cfg, label)
    results.append(r)
    print(f"  n={r['n']}  WR={r['wr']}%  PF={r['pf']}  Ret={r['total_ret']:+.1f}%  "
          f"avgW={r['avg_win']}%  avgL={r['avg_loss']}%  hold={r['avg_hold']}d")
    print(f"  maxFav={r['avg_max_fav']}%  maxAdv={r['avg_max_adv']}%")
    print(f"  exits: {r['reasons']}")

# ── Also test: apply optimized pre-filter THEN adaptive management ──
print("\n" + "="*80)
print("COMBINED: Pre-filter + Adaptive Management")
print("="*80)

prefiltered = events[
    (events['market_cap'] >= 30) & (events['market_cap'] < 300) &
    (events['box_amp'] >= 15) & (events['box_amp'] <= 35) &
    (events['vol_ratio'] >= 1.0) & (events['vol_ratio'] < 2.5) &
    (events['breakout_gain'] >= 3.0) & (events['breakout_gain'] < 8.0) &
    (events['regime'].isin(['sideways', 'bear'])) &
    (events['pb_quality'] == 'ideal')
]

print(f"Pre-filtered signals: {len(prefiltered)}")

combo_configs = [
    ('Pre-filter + Baseline', {
        'max_hold': 12, 'day1_min_return': -1.0, 'vol_min': 0.0,
        'max_adverse': 0.07, 'momentum_target': 0.18, 'trail_pct': 0.99
    }),
    ('Pre-filter + Adaptive v2', {
        'max_hold': 15, 'day1_min_return': -0.02,
        'vol_min': 0.7, 'max_adverse': 0.03,
        'momentum_target': 0.15, 'trail_pct': 0.05
    }),
    ('Pre-filter + Adaptive v3', {
        'max_hold': 20, 'day1_min_return': -0.03,
        'vol_min': 0.5, 'max_adverse': 0.04,
        'momentum_target': 0.20, 'trail_pct': 0.06
    }),
]

for label, cfg in combo_configs:
    print(f"\nRunning: {label}...")
    r = run_strategy(prefiltered, cfg, label)
    print(f"  n={r['n']}  WR={r['wr']}%  PF={r['pf']}  Ret={r['total_ret']:+.1f}%  "
          f"avgW={r['avg_win']}%  avgL={r['avg_loss']}%  hold={r['avg_hold']}d")
    print(f"  exits: {r['reasons']}")

# ── Summary ──
print("\n" + "="*80)
print("FINAL COMPARISON")
print("="*80)
print(f"{'Strategy':<35} {'n':>5} {'WR%':>6} {'PF':>6} {'Ret%':>8} {'avgW%':>7} {'avgL%':>7} {'Hold':>5}")
print("-" * 85)
all_results = results + [
    run_strategy(prefiltered, cfg, label) for label, cfg in combo_configs
]
for r in all_results:
    if r['n'] > 0:
        print(f"  {r['label']:<35} {r['n']:>5} {r['wr']:>5.1f}% {r['pf']:>5.2f} {r['total_ret']:>+7.2f}% {r['avg_win']:>+6.2f}% {r['avg_loss']:>+6.2f}% {r['avg_hold']:>4.1f}d")

print(f"\nTotal time: {time.time()-t0:.0f}s")
