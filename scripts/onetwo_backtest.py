"""一进二 · 回测 — using akshare historical limit-up data."""
import pickle, time, numpy as np, pandas as pd
from pathlib import Path
from collections import defaultdict

t0 = time.time()
print("Loading data...")
with open('quant/cache/kline_all_bs.pkl', 'rb') as f: all_data = pickle.load(f)
with open('quant/cache/stock_meta.pkl', 'rb') as f: meta = pickle.load(f)

from stock_monitor.strategy.one_two import score_board_quality, check_next_day_entry, OneTwoConfig

# Load downloaded limit-up data
lu_dir = Path("data/limit_up")
lu_files = sorted(lu_dir.glob("*.pkl"))  # Date-based pickle files from akshare
print(f"Akshare limit-up files: {len(lu_files)}")

# Map: date -> list of limit-up stock info
lu_by_date = {}
for fp in lu_files:
    try:
        df = pd.read_pickle(fp)
        date_str = fp.stem  # YYYYMMDD
        stocks = []
        for _, row in df.iterrows():
            stocks.append({
                'code': str(row.iloc[1]).zfill(6),
                'name': str(row.iloc[2]),
                'gain': float(row.iloc[3]) if len(row) > 3 else 9.5,
                'turnover': float(row.iloc[7]) if len(row) > 7 else 0,
                'mcap': float(row.iloc[8]) if len(row) > 8 else 0,
                'sector': str(row.iloc[15]) if len(row) > 15 else '',
                'board_time': str(row.iloc[10]) if len(row) > 10 else '100000',
                'break_count': int(row.iloc[12]) if len(row) > 12 else 0,
            })
        lu_by_date[date_str] = stocks
    except Exception:
        pass

print(f"Loaded limit-up data for {len(lu_by_date)} dates")

# Filter dates with kline data
valid_dates = sorted(d for d in lu_by_date if d >= '20200101')
print(f"Valid dates: {len(valid_dates)}")

# Backtest
cfg = OneTwoConfig()
all_trades = []

for date_str in valid_dates:
    lu_stocks = lu_by_date[date_str]
    if len(lu_stocks) < 10: continue

    # Compute sector counts for this date
    sector_counts = defaultdict(int)
    for s in lu_stocks:
        sector_counts[s['sector']] += 1

    for sig in lu_stocks:
        code = sig['code']
        df = all_data.get(code)
        if df is None or len(df) < 60: continue
        df = df.copy(); df['date'] = df['date'].astype(str)

        # Get data up to the limit-up date
        mask = df['date'] <= date_str
        kline = df[mask].tail(80)
        if len(kline) < 60: continue

        # Score the board quality
        score_r = score_board_quality(sig, kline, sector_counts, cfg)
        if score_r['tier'] == 'F': continue

        # Check next day entry
        full_df = df.copy()
        matches = full_df[full_df['date'] == date_str]
        if matches.empty: continue
        si = matches.index[0]
        if si + 2 >= len(full_df): continue

        next_open = full_df['open'].values[si + 1]
        prev_close = kline['close'].values[-1]
        next_vol = full_df['volume'].values[si + 1] if si + 1 < len(full_df) else 0

        if prev_close <= 0: continue
        entry = check_next_day_entry(score_r, next_open, prev_close, next_vol, cfg)
        if entry is None: continue

        # Simulate exit: T+2 close (max 2 day hold)
        exit_idx = min(si + 3, len(full_df) - 1)  # Entry day + 2 more
        exit_px = full_df['close'].values[exit_idx]

        # Check stop loss
        stop_px = entry['entry_price'] * (1 + cfg.stop_loss_pct)
        high_since = max(full_df['high'].values[si+1:exit_idx+1])
        low_since = min(full_df['low'].values[si+1:exit_idx+1])
        if low_since <= stop_px:
            exit_px = stop_px  # Stopped out
        elif high_since >= entry['entry_price'] * (1 + cfg.take_profit):
            exit_px = entry['entry_price'] * (1 + cfg.take_profit)

        pnl = (exit_px - entry['entry_price']) / entry['entry_price']
        all_trades.append({
            'pnl': pnl * entry['position_pct'] * 100,  # Portfolio-weighted PnL
            'pnl_pct': pnl * 100,
            'win': pnl > 0,
            'tier': score_r['tier'],
            'entry_type': entry['entry_type'],
            'year': date_str[:4],
        })

pnls = np.array([t['pnl'] for t in all_trades])
n = len(pnls)
if n == 0:
    print("No trades!")
else:
    nw = np.sum(pnls > 0); wr = nw / n * 100
    ws = np.sum(pnls[pnls > 0]); ls = abs(np.sum(pnls[pnls <= 0]))
    pf = ws / ls if ls > 0 else 0

    print(f"\n{'='*55}")
    print(f"一进二 · 策略回测 ({len(valid_dates)}个交易日)")
    print(f"{'='*55}")
    print(f"Trades: {n} ({n/len(valid_dates)*250:.0f}/yr) | WR: {wr:.1f}% | PF: {pf:.2f} | Avg: {np.mean(pnls):+.2f}%")

    # Per tier
    for tier in ['S', 'A', 'B']:
        tp = np.array([t['pnl'] for t in all_trades if t['tier'] == tier])
        if len(tp) < 5: continue
        print(f"  {tier}: n={len(tp)} WR={np.sum(tp>0)/len(tp)*100:.0f}% PF={np.sum(tp[tp>0])/abs(np.sum(tp[tp<=0])):.2f} Avg={np.mean(tp):+.2f}%")

    # Yearly
    yr_data = defaultdict(lambda: {'n': 0, 'w': 0, 's': 0.0})
    for t in all_trades:
        y = t['year']; yr_data[y]['n'] += 1
        if t['win']: yr_data[y]['w'] += 1
        yr_data[y]['s'] += t['pnl']
    print("\nYearly:")
    for y in sorted(yr_data):
        d = yr_data[y]
        print(f"  {y}: n={d['n']:>4} WR={d['w']/d['n']*100:.0f}% Total={d['s']:+.1f}%")

print(f"\nTime: {time.time()-t0:.0f}s")
