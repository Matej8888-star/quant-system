"""Day-1 Guard Strategy: real-time post-breakout confirmation."""
import pickle, time
import numpy as np
import pandas as pd

t0 = time.time()
print("Loading...")
events = pd.read_pickle('quant/cache/signal_events.pkl')
events = events[(events['turnover'] > 0) & (events['atr_pct'] > 0)].copy()
with open('quant/cache/kline_all_bs.pkl', 'rb') as f:
    all_data = pickle.load(f)

# ── Tech pre-filter ──
tech_ok = (
    (events['market_cap'] >= 30) & (events['market_cap'] < 300) &
    (events['box_amp'] >= 12) & (events['box_amp'] <= 35) &
    (events['vol_ratio'] >= 1.0) & (events['vol_ratio'] < 2.5) &
    (events['breakout_gain'] >= 3.0) & (events['breakout_gain'] < 8.0) &
    (events['turnover'] >= 1.0) & (events['turnover'] < 8.0) &
    (events['pb_quality'] == 'ideal') &
    (events['regime'].isin(['sideways', 'bear']))
)
pool = events[tech_ok].copy()
print(f"Tech-filtered pool: {len(pool)} signals")

# ── Strategy variants ──
def simulate(event_df, config):
    """Simulate trades with day-1 guard and various exit rules."""
    trades = []
    for _, ev in event_df.iterrows():
        code = ev['code']; entry_date = str(ev['date']); entry_px = ev['entry_price']
        df = all_data.get(code)
        if df is None: continue
        df = df.copy(); df['date'] = df['date'].astype(str)
        matches = df[df['date'] == entry_date]
        if matches.empty: continue
        ei = matches.index[0]; n = len(df)
        if ei >= n-2: continue

        close = df['close'].values; high = df['high'].values
        low = df['low'].values; open_p = df['open'].values; volume = df['volume'].values

        # ── Day 1 Guard ──
        day1_close = close[ei+1] if ei+1 < n else close[ei]
        ret_d1 = (day1_close - entry_px) / entry_px

        if ret_d1 < config.get('day1_min_ret', -0.01):
            # Cut at Day 1 close
            exit_px = day1_close
            exit_reason = 'day1_cut'
            hold_days = 1
            pnl = (exit_px - entry_px) / entry_px
            trades.append({
                'entry_date': entry_date, 'pnl': round(pnl*100,2), 'win': pnl>0,
                'hold': hold_days, 'reason': exit_reason, 'year': entry_date[:4]
            })
            continue

        # ── Passed Day 1: continue with exit rules ──
        stop_pct = config.get('stop', 0.06)
        target_pct = config.get('target', 0.18)
        max_hold = config.get('max_hold', 12)
        trail_pct = config.get('trail', 0.99)  # 0.99 = never trigger

        stop = entry_px * (1 - stop_pct)
        target = entry_px * (1 + target_pct)
        highest = entry_px
        exit_idx = None
        exit_reason = 'time_stop'
        exit_px = None

        for j in range(1, min(max_hold+1, n-ei)):
            idx = ei + j
            if high[idx] > highest:
                highest = high[idx]

            # Trailing stop
            trail_stop = highest * (1 - trail_pct)

            if low[idx] <= max(stop, trail_stop):
                exit_idx = idx
                exit_px = max(stop, trail_stop)
                exit_reason = 'trail_stop' if trail_stop > stop else 'stop_loss'
                break

            if high[idx] >= target:
                exit_idx = idx
                exit_px = target
                exit_reason = 'target_hit'
                break

        if exit_idx is None:
            exit_idx = min(ei+max_hold, n-1)
            exit_px = close[exit_idx]
            exit_reason = 'time_stop'

        pnl = (exit_px - entry_px) / entry_px
        trades.append({
            'entry_date': entry_date, 'pnl': round(pnl*100,2), 'win': pnl>0,
            'hold': exit_idx-ei, 'reason': exit_reason, 'year': entry_date[:4]
        })

    df_t = pd.DataFrame(trades); n = len(df_t)
    if n == 0: return {'label': config.get('name','?'), 'n': 0}

    nw = df_t['win'].sum(); wr = nw/n*100
    aw = df_t[df_t['win']]['pnl'].mean() if nw>0 else 0
    al = abs(df_t[~df_t['win']]['pnl'].mean()) if n-nw>0 else 0
    ws = df_t[df_t['win']]['pnl'].sum(); ls = abs(df_t[~df_t['win']]['pnl'].sum())
    pf = ws/ls if ls>0 else 0
    reasons = df_t['reason'].value_counts().to_dict()
    avg_hold = df_t['hold'].mean()

    yearly = df_t.groupby('year').agg(n=('pnl','count'),wr=('win','mean'),ret=('pnl','sum'))
    yearly['wr'] *= 100

    return {
        'label': config.get('name','?'), 'n': n, 'wr': round(wr,1),
        'aw': round(aw,2), 'al': round(al,2), 'pf': round(pf,2),
        'ret': round(df_t['pnl'].sum(),2), 'hold': round(avg_hold,1),
        'reasons': reasons, 'yearly': yearly,
        'day1_cuts': int((df_t['reason']=='day1_cut').sum()),
    }

# ── Configs ──
configs = [
    # Baseline (no day1 guard, fixed stop/target) - on tech-filtered pool
    {'name': 'Baseline (no guard)', 'day1_min_ret': -1.0, 'stop': 0.06, 'target': 0.18, 'max_hold': 12, 'trail': 0.99},

    # Day1 guard: cut if day1 red
    {'name': 'D1 guard: cut if red', 'day1_min_ret': -0.005, 'stop': 0.06, 'target': 0.18, 'max_hold': 12, 'trail': 0.99},

    # Day1 guard + trailing stop (5%)
    {'name': 'D1 guard + trail 5%', 'day1_min_ret': -0.005, 'stop': 0.08, 'target': 0.20, 'max_hold': 15, 'trail': 0.05},

    # Day1 guard + trailing stop (8%)
    {'name': 'D1 guard + trail 8%', 'day1_min_ret': -0.005, 'stop': 0.08, 'target': 0.20, 'max_hold': 15, 'trail': 0.08},

    # Day1 guard positive + trailing 5%
    {'name': 'D1>0% + trail 5%', 'day1_min_ret': 0.0, 'stop': 0.08, 'target': 0.22, 'max_hold': 15, 'trail': 0.05},

    # Day1 >1% + tight trail
    {'name': 'D1>1% + trail 5%', 'day1_min_ret': 0.01, 'stop': 0.08, 'target': 0.25, 'max_hold': 20, 'trail': 0.05},
]

# ── Run ──
print("\n" + "="*80)
print("DAY-1 GUARD STRATEGY BACKTEST (Tech-filtered pool: 418 signals)")
print("="*80)

results = []
for cfg in configs:
    r = simulate(pool, cfg)
    results.append(r)
    print(f"\n{r['label']}:")
    print(f"  Trades: {r['n']} (day1_cuts: {r.get('day1_cuts',0)})")
    print(f"  WR: {r['wr']}%  PF: {r['pf']}  Ret: {r['ret']:+.1f}%  avgW: {r['aw']}%  avgL: {r['al']}%  hold: {r['hold']}d")
    print(f"  Exits: {r['reasons']}")
    if 'yearly' in r:
        pos_yrs = sum(1 for _, row in r['yearly'].iterrows() if row['ret'] > 0)
        for yr, row in r['yearly'].iterrows():
            print(f"    {yr}: n={int(row['n']):>3d} WR={row['wr']:>5.1f}% ret={row['ret']:>+7.2f}%")
        print(f"  Positive years: {pos_yrs}/{len(r['yearly'])}")

# ── Also test on ALL 4933 signals (no tech pre-filter) ──
print("\n" + "="*80)
print("DAY-1 GUARD ON ALL SIGNALS (no pre-filter)")
print("="*80)

all_configs = [
    {'name': 'ALL: Baseline', 'day1_min_ret': -1.0, 'stop': 0.06, 'target': 0.18, 'max_hold': 12, 'trail': 0.99},
    {'name': 'ALL: D1 guard red cut', 'day1_min_ret': -0.005, 'stop': 0.06, 'target': 0.18, 'max_hold': 12, 'trail': 0.99},
    {'name': 'ALL: D1>0% + trail', 'day1_min_ret': 0.0, 'stop': 0.08, 'target': 0.22, 'max_hold': 15, 'trail': 0.05},
]

for cfg in all_configs:
    r = simulate(events, cfg)
    print(f"\n{r['label']}:")
    print(f"  Trades: {r['n']} (day1_cuts: {r.get('day1_cuts',0)})")
    print(f"  WR: {r['wr']}%  PF: {r['pf']}  Ret: {r['ret']:+.1f}%  avgW: {r['aw']}%  avgL: {r['al']}%  hold: {r['hold']}d")
    print(f"  Exits: {r['reasons']}")

# ── Summary ──
print("\n" + "="*80)
print("SUMMARY")
print("="*80)
print(f"{'Strategy':<35} {'n':>5} {'Cuts':>5} {'WR%':>6} {'PF':>6} {'Ret%':>8} {'Hold':>5} {'+Yrs':>5}")
print("-" * 80)
for r in results:
    print(f"  {r['label']:<35} {r['n']:>5} {r.get('day1_cuts',0):>5} {r['wr']:>5.1f}% {r['pf']:>5.2f} {r['ret']:>+7.2f}% {r['hold']:>4.1f}d {sum(1 for _,row in r['yearly'].iterrows() if row['ret']>0) if 'yearly' in r else 0:>5}")

print(f"\nTime: {time.time()-t0:.0f}s")
