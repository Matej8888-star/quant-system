"""Optimized box breakout strategy backtest based on data-driven parameter adjustments."""
import pickle, time
import numpy as np
import pandas as pd

t0 = time.time()

# ── Load Data ──
print("Loading data...")
events = pd.read_pickle('quant/cache/signal_events.pkl')
events = events[(events['turnover'] > 0) & (events['atr_pct'] > 0)].copy()
print(f"Total signals available: {len(events)}")

with open('quant/cache/kline_all_bs.pkl', 'rb') as f:
    all_data = pickle.load(f)

# ── Apply Optimized Filters ──
print("\nApplying data-driven filters...")

# Baseline (strategy manual)
manual = events[
    (events['box_amp'] >= 10) & (events['box_amp'] <= 25) &
    (events['vol_ratio'] >= 1.0) &
    (events['breakout_gain'] >= 3.0) &
    (events['pb_quality'] == 'ideal')
].copy()

# Optimized version 1 (broad)
opt_v1 = events[
    (events['market_cap'] >= 30) & (events['market_cap'] < 300) &
    (events['box_amp'] >= 15) & (events['box_amp'] <= 35) &
    (events['vol_ratio'] >= 1.0) & (events['vol_ratio'] < 2.5) &
    (events['breakout_gain'] >= 3.0) & (events['breakout_gain'] < 8.0) &
    (events['turnover'] >= 1.0) & (events['turnover'] < 8.0) &
    (events['atr_pct'] >= 2.0) & (events['atr_pct'] < 5.0) &
    (events['regime'].isin(['sideways', 'bear'])) &
    (events['pb_quality'] == 'ideal')
].copy()

# Optimized version 2 (strict - highest confidence)
opt_v2 = events[
    (events['market_cap'] >= 50) & (events['market_cap'] < 200) &
    (events['box_amp'] >= 15) & (events['box_amp'] <= 30) &
    (events['vol_ratio'] >= 1.2) & (events['vol_ratio'] < 1.8) &
    (events['breakout_gain'] >= 3.0) & (events['breakout_gain'] < 6.0) &
    (events['turnover'] >= 1.5) & (events['turnover'] < 5.0) &
    (events['atr_pct'] >= 2.0) & (events['atr_pct'] < 4.0) &
    (events['regime'].isin(['sideways', 'bear'])) &
    (events['pb_quality'] == 'ideal')
].copy()

print(f"Manual (original):    {len(manual)} signals")
print(f"Optimized v1 (broad): {len(opt_v1)} signals")
print(f"Optimized v2 (strict):{len(opt_v2)} signals")

# ── Simulate trades with full kline data ──
def simulate_trades(event_df, label, stop_pct=0.06, target_pct=0.18, max_hold=12):
    """Simulate every signal with full price path data."""
    trades = []
    simulated = 0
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

        # Find entry bar
        matches = df[df['date'] == entry_date]
        if matches.empty:
            # Find nearest date
            df_dates = df['date'].values
            idx = np.searchsorted(df_dates, entry_date)
            if idx >= len(df):
                failed += 1
                continue
            entry_idx = idx
        else:
            entry_idx = matches.index[0]

        if entry_idx >= len(df) - 1:
            failed += 1
            continue

        # Walk forward day by day
        stop = entry_px * (1 - stop_pct)
        target = entry_px * (1 + target_pct)
        exit_idx = None
        exit_reason = 'time_stop'
        exit_px = None

        for j in range(1, min(max_hold + 1, len(df) - entry_idx)):
            idx = entry_idx + j
            day_low = df['low'].values[idx]
            day_high = df['high'].values[idx]
            day_close = df['close'].values[idx]
            day_open = df['open'].values[idx]

            # Check stop (intraday low)
            if day_low <= stop:
                exit_idx = idx
                exit_reason = 'stop_loss'
                exit_px = stop
                break

            # Check target (intraday high)
            if day_high >= target:
                exit_idx = idx
                exit_reason = 'target_hit'
                exit_px = target
                break

        if exit_idx is None:
            # Time stop: exit at close of last day
            exit_idx = min(entry_idx + max_hold, len(df) - 1)
            exit_px = df['close'].values[exit_idx]
            exit_reason = 'time_stop'

        hold_days = exit_idx - entry_idx
        pnl = (exit_px - entry_px) / entry_px
        is_win = pnl > 0

        trades.append({
            'code': code,
            'name': ev.get('name', ''),
            'entry_date': entry_date,
            'entry_price': entry_px,
            'exit_date': str(df['date'].values[exit_idx]),
            'exit_price': round(exit_px, 3),
            'exit_reason': exit_reason,
            'pnl_pct': round(pnl * 100, 2),
            'hold_days': hold_days,
            'is_win': is_win,
            'sector': ev.get('sector', ''),
            'regime': ev.get('regime', ''),
            'box_amp': ev.get('box_amp', 0),
            'vol_ratio': ev.get('vol_ratio', 0),
            'signal_score': ev.get('breakout_gain', 0),
        })
        simulated += 1

    trades_df = pd.DataFrame(trades)

    # Compute metrics
    n = len(trades_df)
    if n == 0:
        return {'label': label, 'n_signals': len(event_df), 'n_trades': 0, 'sim_failed': failed}

    n_win = trades_df['is_win'].sum()
    n_loss = n - n_win
    wr = n_win / n * 100 if n > 0 else 0
    avg_win = trades_df[trades_df['is_win']]['pnl_pct'].mean() if n_win > 0 else 0
    avg_loss = abs(trades_df[~trades_df['is_win']]['pnl_pct'].mean()) if n_loss > 0 else 0

    total_ret = trades_df['pnl_pct'].sum()
    total_wins = trades_df[trades_df['is_win']]['pnl_pct'].sum()
    total_losses = abs(trades_df[~trades_df['is_win']]['pnl_pct'].sum())
    pf = total_wins / total_losses if total_losses > 0 else 0

    exit_reasons = trades_df['exit_reason'].value_counts().to_dict()
    avg_hold = trades_df['hold_days'].mean()

    # By year
    trades_df['year'] = trades_df['entry_date'].str[:4]
    yearly = trades_df.groupby('year').agg(
        n=('pnl_pct', 'count'),
        wr=('is_win', 'mean'),
        total_ret=('pnl_pct', 'sum')
    )
    yearly['wr'] = yearly['wr'] * 100

    # Equity curve (time-ordered)
    trades_df = trades_df.sort_values('entry_date')
    trades_df['cum_ret'] = trades_df['pnl_pct'].cumsum()

    return {
        'label': label,
        'n_signals': len(event_df),
        'n_trades': n,
        'sim_failed': failed,
        'win_rate': round(wr, 1),
        'avg_win': round(avg_win, 2),
        'avg_loss': round(avg_loss, 2),
        'profit_factor': round(pf, 2),
        'total_return': round(total_ret, 2),
        'avg_hold': round(avg_hold, 1),
        'exit_reasons': exit_reasons,
        'yearly': yearly,
        'trades': trades_df,
    }

# ── Run Backtests ──
print("\n" + "="*80)
print("SIMULATING TRADES WITH FULL PRICE PATH DATA")
print("="*80)

results = {}
for events_subset, label in [(manual, '1. Manual (original doc rules)'),
                               (opt_v1, '2. Optimized v1 (broad)'),
                               (opt_v2, '3. Optimized v2 (strict)')]:
    print(f"\nRunning: {label} ({len(events_subset)} signals)...")
    r = simulate_trades(events_subset, label)
    results[label] = r

# ── Report ──
print("\n" + "="*80)
print("BACKTEST RESULTS — 2020-2026 Full A-Share Market")
print("="*80)

for label, r in results.items():
    print(f"\n{'─'*60}")
    print(f"{r['label']}")
    print(f"{'─'*60}")
    print(f"  Signals: {r['n_signals']} -> Executed: {r['n_trades']} (failed: {r['sim_failed']})")
    print(f"  Win Rate:     {r['win_rate']}%")
    print(f"  Profit Factor:{r['profit_factor']}")
    print(f"  Total Return: {r['total_return']:+.2f}%")
    print(f"  Avg Win:      +{r['avg_win']}%")
    print(f"  Avg Loss:     -{r['avg_loss']}%")
    print(f"  Avg Hold:     {r['avg_hold']} days")
    print(f"  Exit Reasons: {r['exit_reasons']}")

    if 'yearly' in r and len(r['yearly']) > 0:
        print(f"  Yearly:")
        for yr, row in r['yearly'].iterrows():
            print(f"    {yr}: n={int(row['n']):>3d}  WR={row['wr']:>5.1f}%  ret={row['total_ret']:>+7.2f}%")

# ── Head-to-head comparison ──
print("\n" + "="*80)
print("HEAD-TO-HEAD COMPARISON")
print("="*80)
print(f"{'Metric':<25} {'Manual':>12} {'Opt v1':>12} {'Opt v2':>12}")
print("-" * 65)
metrics = ['n_trades', 'win_rate', 'profit_factor', 'total_return', 'avg_win', 'avg_loss', 'avg_hold']
labels = ['1. Manual (original doc rules)', '2. Optimized v1 (broad)', '3. Optimized v2 (strict)']
for m in metrics:
    vals = [f"{results[l][m]}" if isinstance(results[l][m], (int, float)) else str(results[l][m]) for l in labels]
    print(f"{m:<25} {vals[0]:>12} {vals[1]:>12} {vals[2]:>12}")

print(f"\nTotal time: {time.time()-t0:.0f}s")
