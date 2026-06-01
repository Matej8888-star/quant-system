"""Fast sector momentum pre-computation — single pass through all data."""
import pickle, time
import numpy as np
import pandas as pd

t0 = time.time()
print("Loading...")
with open('quant/cache/kline_all_bs.pkl', 'rb') as f:
    all_data = pickle.load(f)
with open('quant/cache/stock_meta.pkl', 'rb') as f:
    meta = pickle.load(f)

# Build sector map
sector_map = {}
for code, m in meta.items():
    sector_map[code] = m.get('sector', 'other')

# Pre-compute: for each stock, for each date, compute 5d return
# Then aggregate by sector+date
print("Computing sector daily returns (single pass)...")
# Key optimization: only compute for ~500 trading dates (monthly snapshots)
all_dates = set()
for df in all_data.values():
    if len(df) > 200:
        dates = pd.to_datetime(df['date'].astype(str)).dt.strftime('%Y%m%d')
        # Take every 10th date as snapshot
        for d in list(dates)[200::20]:
            all_dates.add(d)

all_dates = sorted(all_dates)
print(f"Snapshot dates: {len(all_dates)}")

# For each snapshot date, compute sector avg 5d return
sector_rankings = {}  # date -> set of top-10 sectors

for di, date_str in enumerate(all_dates):
    if di % 100 == 0:
        print(f"  {di}/{len(all_dates)} dates... ({time.time()-t0:.0f}s)")

    sector_rets = {}
    for code, df in all_data.items():
        if len(df) < 30:
            continue
        df_dates = pd.to_datetime(df['date'].astype(str)).dt.strftime('%Y%m%d')
        dates_arr = df_dates.values
        idx = np.searchsorted(dates_arr, date_str)
        if idx < 6 or idx >= len(dates_arr):
            continue
        if dates_arr[idx] != date_str:
            # Find nearest
            for offset in [-1, 1, -2, 2]:
                ni = idx + offset
                if 0 <= ni < len(dates_arr) and dates_arr[ni] == date_str:
                    idx = ni
                    break
            else:
                continue

        close = df['close'].values
        if idx >= 6 and close[idx-6] > 0:
            ret_5d = (close[idx] - close[idx-6]) / close[idx-6] * 100
            sec = sector_map.get(code, 'other')
            if sec not in sector_rets:
                sector_rets[sec] = []
            sector_rets[sec].append(ret_5d)

    # Rank sectors
    sector_avg = {}
    for sec, rets in sector_rets.items():
        if len(rets) >= 5:
            sector_avg[sec] = np.mean(rets)

    ranked = sorted(sector_avg, key=sector_avg.get, reverse=True)
    sector_rankings[date_str] = set(ranked[:10])

    # Also store all sector scores for reference
    # sector_rankings[date_str + '_scores'] = {sec: round(v,2) for sec, v in sector_avg.items()}

print(f"\nComputed rankings for {len(sector_rankings)} dates")
print(f"Sample top-10 on {all_dates[-1]}: {sector_rankings.get(all_dates[-1], set())}")

# Save
with open('quant/cache/sector_rankings.pkl', 'wb') as f:
    pickle.dump(sector_rankings, f)
print(f"Saved. Time: {time.time()-t0:.0f}s")
