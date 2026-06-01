"""Full 3D Resonance Backtest: Technical + Sector Momentum + Fundamental Filters"""
import pickle, time
import numpy as np
import pandas as pd

t0 = time.time()

# ── Load all data ──
print("Loading data...")
events = pd.read_pickle('quant/cache/signal_events.pkl')
events = events[(events['turnover'] > 0) & (events['atr_pct'] > 0)].copy()
with open('quant/cache/kline_all_bs.pkl', 'rb') as f:
    all_data = pickle.load(f)
with open('quant/cache/stock_meta.pkl', 'rb') as f:
    meta = pickle.load(f)
financials = pd.read_pickle('quant/cache/financials_latest.pkl')

print(f"Events: {len(events)}, Stocks in kline: {len(all_data)}, Meta: {len(meta)}")

# ── Parse financial data ──
print("\nParsing financial data...")
fin_cols = financials.columns.tolist()
print(f"Columns: {fin_cols}")

# Map Chinese column names
col_map = {}
for c in fin_cols:
    if '代码' in c or 'code' in c.lower():
        col_map['code'] = c
    elif '营业收入' in c and '同比' in c:
        col_map['revenue_growth'] = c
    elif '净资产收益率' in c or 'ROE' in c.lower():
        col_map['roe'] = c
    elif '名称' in c or '简称' in c:
        col_map['name'] = c

# Build fundamental filter
fin_filter = set()
if 'code' in col_map and 'roe' in col_map and 'revenue_growth' in col_map:
    for _, row in financials.iterrows():
        try:
            code = str(row[col_map['code']])
            roe = float(row[col_map['roe']])
            rev_growth = float(row[col_map['revenue_growth']])
            if roe >= 10 and rev_growth >= 20:
                fin_filter.add(code)
        except (ValueError, KeyError):
            pass
    print(f"Fundamental filter: {len(fin_filter)} stocks pass (ROE>=10% & RevGrowth>=20%)")
else:
    # Fallback: use all stocks
    fin_filter = set(all_data.keys())
    print(f"Fundamental filter: using all {len(fin_filter)} stocks (column mapping failed)")

# ── Sector momentum computation function ──
print("\nComputing sector momentum (point-in-time)...")

# Pre-compute sector daily returns for all stocks
# Build: stock -> sector mapping
sector_map = {}
for code, m in meta.items():
    sector_map[code] = m.get('sector', 'other')

# For each event date, compute sector rankings
# We'll compute this on-the-fly during event filtering
# Cache: date -> {sector: avg_5d_return}
date_sector_cache = {}

def get_top_sectors(date_str, top_n=10):
    """Get top-N sectors by 5-day average return on a given date."""
    if date_str in date_sector_cache:
        return date_sector_cache[date_str]

    sector_returns = {}
    sector_counts = {}

    for code, df in all_data.items():
        if len(df) < 30:
            continue
        df = df.copy()
        df['date'] = df['date'].astype(str)
        mask = df['date'] <= date_str
        df = df[mask].tail(10)
        if len(df) < 6:
            continue

        ret_5d = (df['close'].values[-1] - df['close'].values[-6]) / df['close'].values[-6] * 100
        sec = sector_map.get(code, 'other')
        if sec not in sector_returns:
            sector_returns[sec] = []
        sector_returns[sec].append(ret_5d)
        sector_counts[sec] = sector_counts.get(sec, 0) + 1

    # Compute average return per sector (min 5 stocks)
    sector_avg = {}
    for sec, rets in sector_returns.items():
        if len(rets) >= 5:
            sector_avg[sec] = np.mean(rets)

    # Rank and get top N
    ranked = sorted(sector_avg, key=sector_avg.get, reverse=True)
    top_sectors = set(ranked[:top_n])

    date_sector_cache[date_str] = top_sectors
    return top_sectors


# ── Apply filters and backtest ──
print("\nApplying 3D filters...")

# Dimension 1: Technical (optimized from earlier analysis)
tech_filter = (
    (events['market_cap'] >= 30) & (events['market_cap'] < 300) &
    (events['box_amp'] >= 12) & (events['box_amp'] <= 35) &
    (events['vol_ratio'] >= 1.0) & (events['vol_ratio'] < 2.5) &
    (events['breakout_gain'] >= 3.0) & (events['breakout_gain'] < 8.0) &
    (events['turnover'] >= 1.0) & (events['turnover'] < 8.0) &
    (events['pb_quality'] == 'ideal') &
    (events['regime'].isin(['sideways', 'bear']))
)

# Dimension 2: Sector momentum (computed per-event)
print("Computing sector rankings for each signal date...")
event_dates = events.loc[tech_filter, 'date'].unique()
print(f"Unique dates to compute: {len(event_dates)}")
for i, d in enumerate(sorted(event_dates)):
    if i % 50 == 0:
        print(f"  Sector ranking: {i}/{len(event_dates)} dates...")
    get_top_sectors(d, top_n=10)

# Apply sector filter
sector_filter = pd.Series(False, index=events.index)
for idx in events[tech_filter].index:
    ev = events.loc[idx]
    top_secs = get_top_sectors(str(ev['date']), top_n=10)
    if ev['sector'] in top_secs:
        sector_filter[idx] = True

# Dimension 3: Fundamental
fund_filter = events['code'].isin(fin_filter)

# Combined filters
d1_only = tech_filter
d2_only = tech_filter & sector_filter
d3_full = tech_filter & sector_filter & fund_filter

print(f"\nFilter results:")
print(f"  D1 (Technical only):     {d1_only.sum()} signals")
print(f"  D2 (Tech + Sector):      {d2_only.sum()} signals")
print(f"  D3 (Tech + Sector + Fundamental): {d3_full.sum()} signals")

# ── Simulate trades ──
def simulate_trades(event_df, label, stop_pct=0.06, target_pct=0.18, max_hold=12):
    trades = []
    for _, ev in event_df.iterrows():
        code = ev['code']
        entry_date = str(ev['date'])
        entry_px = ev['entry_price']
        df = all_data.get(code)
        if df is None:
            continue
        df = df.copy()
        df['date'] = df['date'].astype(str)
        matches = df[df['date'] == entry_date]
        if matches.empty:
            continue
        entry_idx = matches.index[0]
        if entry_idx >= len(df) - 1:
            continue

        stop = entry_px * (1 - stop_pct)
        target = entry_px * (1 + target_pct)
        exit_idx = None
        exit_reason = 'time_stop'
        exit_px = None

        for j in range(1, min(max_hold+1, len(df)-entry_idx)):
            idx = entry_idx + j
            if df['low'].values[idx] <= stop:
                exit_idx = idx; exit_reason = 'stop_loss'; exit_px = stop; break
            if df['high'].values[idx] >= target:
                exit_idx = idx; exit_reason = 'target_hit'; exit_px = target; break

        if exit_idx is None:
            exit_idx = min(entry_idx+max_hold, len(df)-1)
            exit_px = df['close'].values[exit_idx]

        pnl = (exit_px - entry_px) / entry_px
        trades.append({
            'code': code, 'entry_date': entry_date, 'entry_price': entry_px,
            'exit_price': round(exit_px, 3), 'exit_reason': exit_reason,
            'pnl_pct': round(pnl*100, 2), 'hold_days': exit_idx-entry_idx,
            'is_win': pnl > 0, 'sector': ev.get('sector',''), 'regime': ev.get('regime',''),
        })

    df_t = pd.DataFrame(trades)
    n = len(df_t)
    if n == 0: return {'label': label, 'n': 0}

    n_win = df_t['is_win'].sum()
    wr = n_win/n*100 if n>0 else 0
    avg_win = df_t[df_t['is_win']]['pnl_pct'].mean() if n_win>0 else 0
    avg_loss = abs(df_t[~df_t['is_win']]['pnl_pct'].mean()) if n-n_win>0 else 0
    wins_sum = df_t[df_t['is_win']]['pnl_pct'].sum()
    losses_sum = abs(df_t[~df_t['is_win']]['pnl_pct'].sum())
    pf = wins_sum/losses_sum if losses_sum>0 else 0
    reasons = df_t['exit_reason'].value_counts().to_dict()

    df_t['year'] = df_t['entry_date'].str[:4]
    yearly = df_t.groupby('year').agg(n=('pnl_pct','count'), wr=('is_win','mean'), ret=('pnl_pct','sum'))
    yearly['wr'] *= 100

    return {'label': label, 'n': n, 'wr': round(wr,1), 'avg_win': round(avg_win,2),
            'avg_loss': round(avg_loss,2), 'pf': round(pf,2),
            'total_ret': round(df_t['pnl_pct'].sum(), 2),
            'avg_hold': round(df_t['hold_days'].mean(),1), 'reasons': reasons, 'yearly': yearly}

# ── Run all variants ──
print("\n" + "="*80)
print("RUNNING BACKTESTS")
print("="*80)

variants = [
    ('1. ALL signals (no filter)', events, {}),
    ('2. D1 Technical only', events[d1_only], {}),
    ('3. D2 Tech + Sector Top10', events[d2_only], {}),
    ('4. D3 Tech + Sector + Fundamental', events[d3_full], {}),
    # Also test with stricter technical
    ('5. D3 + Stricter Tech', events[d3_full &
        (events['vol_ratio'] >= 1.2) & (events['vol_ratio'] < 1.8) &
        (events['breakout_gain'] >= 3) & (events['breakout_gain'] < 6)], {}),
]

results = []
for label, ev_subset, extra_cfg in variants:
    print(f"\nRunning: {label} ({len(ev_subset)} signals)...")
    r = simulate_trades(ev_subset, label)
    results.append(r)
    if r['n'] > 0:
        print(f"  Trades: {r['n']}  WR: {r['wr']}%  PF: {r['pf']}  Ret: {r['total_ret']:+.1f}%")
        print(f"  AvgWin: +{r['avg_win']}%  AvgLoss: -{r['avg_loss']}%  Hold: {r['avg_hold']}d")
        print(f"  Exits: {r['reasons']}")
        if 'yearly' in r and len(r['yearly']) > 0:
            print(f"  Yearly:")
            for yr, row in r['yearly'].iterrows():
                print(f"    {yr}: n={int(row['n']):>3d}  WR={row['wr']:>5.1f}%  ret={row['ret']:>+7.2f}%")

# ── Final comparison ──
print("\n" + "="*80)
print("THREE-DIMENSION RESONANCE — FINAL COMPARISON")
print("="*80)
print(f"{'Strategy':<45} {'n':>5} {'WR%':>6} {'PF':>6} {'Ret%':>8} {'avgW':>7} {'avgL':>7} {'Hold':>5}")
print("-" * 90)
# Add baseline for comparison
baseline_all = simulate_trades(events, '0. Baseline (all 4933 signals)')
all_results = [baseline_all] + results
for r in all_results:
    if r['n'] > 0:
        print(f"  {r['label']:<45} {r['n']:>5} {r['wr']:>5.1f}% {r['pf']:>5.2f} {r['total_ret']:>+7.2f}% {r['avg_win']:>+6.2f}% {r['avg_loss']:>+6.2f}% {r['avg_hold']:>4.1f}d")

print(f"\nTotal time: {time.time()-t0:.0f}s")
