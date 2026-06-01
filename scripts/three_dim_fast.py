"""3D Resonance — optimized: sector rankings only for signal dates, from events stocks."""
import pickle, time
import numpy as np
import pandas as pd

t0 = time.time()

# ── Load ──
print("Loading...")
events = pd.read_pickle('quant/cache/signal_events.pkl')
events = events[(events['turnover'] > 0) & (events['atr_pct'] > 0)].copy()
with open('quant/cache/kline_all_bs.pkl', 'rb') as f:
    all_data = pickle.load(f)
with open('quant/cache/stock_meta.pkl', 'rb') as f:
    meta = pickle.load(f)

# ── Fundamental filter ──
print("Building fundamental filter...")
try:
    financials = pd.read_pickle('quant/cache/financials_latest.pkl')
    fin_set = set()
    for _, row in financials.iterrows():
        try:
            code = str(row.iloc[1])  # Column 1 is typically stock code
            # Find ROE and revenue growth columns
            roe_val, rev_val = None, None
            for i, col in enumerate(financials.columns):
                if '收益率' in str(col):
                    roe_val = float(row.iloc[i])
                if '营业收入' in str(col) and '同比' in str(col):
                    rev_val = float(row.iloc[i])
            if roe_val is not None and rev_val is not None:
                if roe_val >= 10 and rev_val >= 20:
                    fin_set.add(code)
        except:
            pass
    print(f"  ROE>=10 & Rev>=20: {len(fin_set)} stocks")
except:
    fin_set = set(all_data.keys())
    print(f"  Fallback: all {len(fin_set)} stocks")

# ── Pre-compute: for all signal stocks, build {code: {date: 5d_ret}} ──
print("Building stock return lookup (signal stocks only)...")
signal_codes = set(events['code'].unique())
print(f"  Unique signal stocks: {len(signal_codes)}")

# Build sector map
sector_map = {}
for code in signal_codes:
    m = meta.get(code, {})
    sector_map[code] = m.get('sector', 'other')

# For each signal stock, pre-compute 5d returns for all dates
stock_5d_ret = {}  # code -> {date_str -> ret_5d}
for code in signal_codes:
    df = all_data.get(code)
    if df is None or len(df) < 30:
        continue
    df = df.copy()
    df['date'] = df['date'].astype(str)
    ret_dict = {}
    close = df['close'].values
    dates_arr = df['date'].values
    for i in range(6, len(close)):
        if close[i-6] > 0:
            ret_dict[str(dates_arr[i])] = (close[i] - close[i-6]) / close[i-6] * 100
    stock_5d_ret[code] = ret_dict

print(f"  Computed returns for {len(stock_5d_ret)} stocks")

# ── Compute sector rankings per signal date ──
print("Computing sector rankings for signal dates...")
signal_dates = sorted(events['date'].unique())
print(f"  Unique signal dates: {len(signal_dates)}")

sector_top10 = {}  # date -> set of top10 sectors
for di, date_str in enumerate(signal_dates):
    sector_rets = {}
    for code, ret_dict in stock_5d_ret.items():
        ret = ret_dict.get(str(date_str))
        if ret is not None:
            sec = sector_map.get(code, 'other')
            if sec not in sector_rets:
                sector_rets[sec] = []
            sector_rets[sec].append(ret)

    sector_avg = {}
    for sec, rets in sector_rets.items():
        if len(rets) >= 3:
            sector_avg[sec] = np.mean(rets)

    ranked = sorted(sector_avg, key=sector_avg.get, reverse=True)
    sector_top10[date_str] = set(ranked[:10])

print(f"  Computed rankings for {len(sector_top10)} dates")

# ── Apply 3D filters ──
print("\nApplying filters...")

# D1: Technical
d1 = (
    (events['market_cap'] >= 30) & (events['market_cap'] < 300) &
    (events['box_amp'] >= 12) & (events['box_amp'] <= 35) &
    (events['vol_ratio'] >= 1.0) & (events['vol_ratio'] < 2.5) &
    (events['breakout_gain'] >= 3.0) & (events['breakout_gain'] < 8.0) &
    (events['turnover'] >= 1.0) & (events['turnover'] < 8.0) &
    (events['pb_quality'] == 'ideal') &
    (events['regime'].isin(['sideways', 'bear']))
)

# D2: Sector
d2_sector = pd.Series(False, index=events.index)
for idx in events[d1].index:
    ev = events.loc[idx]
    top10 = sector_top10.get(str(ev['date']), set())
    sec = ev.get('sector', 'other')
    if sec in top10:
        d2_sector[idx] = True

# D3: Fundamental
d3_fund = events['code'].isin(fin_set)

print(f"  D1 (Tech): {d1.sum()}")
print(f"  D2 (Tech+Sector): {d2_sector.sum()}")
print(f"  D3 (Tech+Sector+Fund): {(d1 & d2_sector & d3_fund).sum()}")

# ── Simulate ──
def simulate(event_df, label, stop_pct=0.06, target_pct=0.18, max_hold=12):
    trades = []
    for _, ev in event_df.iterrows():
        code = ev['code']; entry_date = str(ev['date']); entry_px = ev['entry_price']
        df = all_data.get(code)
        if df is None: continue
        df = df.copy(); df['date'] = df['date'].astype(str)
        matches = df[df['date'] == entry_date]
        if matches.empty: continue
        ei = matches.index[0]
        if ei >= len(df)-1: continue

        stop = entry_px * (1-stop_pct); target = entry_px * (1+target_pct)
        exit_idx = None; exit_reason = 'time_stop'; exit_px = None

        for j in range(1, min(max_hold+1, len(df)-ei)):
            idx = ei + j
            if df['low'].values[idx] <= stop:
                exit_idx = idx; exit_reason = 'stop'; exit_px = stop; break
            if df['high'].values[idx] >= target:
                exit_idx = idx; exit_reason = 'target'; exit_px = target; break

        if exit_idx is None:
            exit_idx = min(ei+max_hold, len(df)-1)
            exit_px = df['close'].values[exit_idx]

        pnl = (exit_px - entry_px)/entry_px
        trades.append({'code': code, 'entry_date': entry_date, 'pnl_pct': round(pnl*100,2),
                       'is_win': pnl>0, 'hold_days': exit_idx-ei, 'exit_reason': exit_reason})

    df_t = pd.DataFrame(trades); n = len(df_t)
    if n == 0: return {'label': label, 'n': 0, 'signals': len(event_df)}
    nw = df_t['is_win'].sum()
    wr = nw/n*100
    aw = df_t[df_t['is_win']]['pnl_pct'].mean() if nw>0 else 0
    al = abs(df_t[~df_t['is_win']]['pnl_pct'].mean()) if n-nw>0 else 0
    ws = df_t[df_t['is_win']]['pnl_pct'].sum(); ls = abs(df_t[~df_t['is_win']]['pnl_pct'].sum())
    pf = ws/ls if ls>0 else 0
    df_t['year'] = df_t['entry_date'].str[:4]
    yearly = df_t.groupby('year').agg(n=('pnl_pct','count'), wr=('is_win','mean'), ret=('pnl_pct','sum'))
    yearly['wr'] *= 100
    reasons = df_t['exit_reason'].value_counts().to_dict()
    return {'label': label, 'n': n, 'signals': len(event_df), 'wr': round(wr,1),
            'avg_win': round(aw,2), 'avg_loss': round(al,2), 'pf': round(pf,2),
            'total_ret': round(df_t['pnl_pct'].sum(),2), 'avg_hold': round(df_t['hold_days'].mean(),1),
            'reasons': reasons, 'yearly': yearly}

# ── Run ──
print("\n" + "="*80)
print("3D RESONANCE BACKTEST RESULTS")
print("="*80)

variants = [
    ('ALL (no filter)', events),
    ('D1 Tech only', events[d1]),
    ('D2 Tech+Sector', events[d1 & d2_sector]),
    ('D3 Tech+Sector+Fund', events[d1 & d2_sector & d3_fund]),
]

for label, subset in variants:
    print(f"\n{'─'*60}")
    r = simulate(subset, label)
    print(f"{r['label']}: signals={r.get('signals', r['n'])} -> trades={r['n']}")
    if r['n'] > 0:
        print(f"  WR={r['wr']}%  PF={r['pf']}  Ret={r['total_ret']:+.1f}%  avgW={r['avg_win']}%  avgL={r['avg_loss']}%  hold={r['avg_hold']}d")
        print(f"  Exits: {r['reasons']}")
        if 'yearly' in r:
            for yr, row in r['yearly'].iterrows():
                print(f"    {yr}: n={int(row['n']):>3d} WR={row['wr']:>5.1f}% ret={row['ret']:>+7.2f}%")

print(f"\nTotal: {time.time()-t0:.0f}s")
