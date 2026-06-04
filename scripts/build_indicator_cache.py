"""Precompute all technical indicators into a single numpy file for fast backtesting."""
import pickle, time, numpy as np

t0 = time.time()
print("Loading data...")
with open('quant/cache/kline_all_bs.pkl', 'rb') as f: all_data = pickle.load(f)
with open('quant/cache/stock_meta.pkl', 'rb') as f: meta = pickle.load(f)

# Use 2000 stocks for manageable size
np.random.seed(42)
codes = sorted(all_data.keys())
sampled = np.random.choice(codes, min(2000, len(codes)), replace=False)

# Collect all unique dates
all_dates = set()
for c in sampled:
    df = all_data[c]
    df['date'] = df['date'].astype(str)
    all_dates.update(df['date'].values)
all_dates = sorted(all_dates)
date_to_idx = {d: i for i, d in enumerate(all_dates)}
n_dates = len(all_dates)

print(f"Dates: {n_dates}, Stocks: {len(sampled)}")

# Precompute indicators as structured numpy arrays
# Each row: date_idx, stock_code_hash, close, ma20_dist, vol_ratio, rsi, ma5_up, mcap, sector_hash
rows = []
stock_idx = {}

for si, code in enumerate(sampled):
    if si % 200 == 0:
        print(f"  Computing {si}/{len(sampled)}... ({time.time()-t0:.0f}s)")

    df = all_data[code]
    if len(df) < 100: continue

    df = df.copy()
    df['date'] = df['date'].astype(str)
    close = df['close'].values
    volume = df['volume'].values
    dates = df['date'].values
    n = len(close)

    m = meta.get(code, {})
    fv = m.get('float_volume', 0)
    sector = hash(m.get('sector', 'other')) % 1000  # Hashed sector

    stock_idx[code] = si

    for i in range(60, n):
        if close[i] <= 0: continue
        mcap = float(close[i] * fv / 1e8) if fv > 0 else 0
        if mcap < 5: continue

        # Indicators
        ma20 = np.mean(close[i-19:i+1])
        ma20_dist = (close[i] - ma20) / ma20 * 100

        v20 = np.mean(volume[i-19:i+1])
        vol_ratio = volume[i] / v20 if v20 > 0 else 1.0

        ma5 = np.mean(close[i-4:i+1])
        ma5_prev = np.mean(close[i-9:i+1]) if i >= 9 else ma5
        ma5_up = ma5 > ma5_prev

        # RSI
        deltas = np.diff(close[i-14:i+1]) / close[i-14:i] * 100
        gains = np.maximum(deltas, 0)
        losses = np.maximum(-deltas, 0)
        avg_gain = np.mean(gains)
        avg_loss = np.mean(losses)
        rsi = 50.0 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss)

        # Next day return (for backtesting)
        if i + 1 < n and close[i] > 0:
            next_day_ret = (close[i+1] - close[i]) / close[i] * 100  # Signal day close -> next close
        else:
            next_day_ret = np.nan

        date_str = str(dates[i])
        rows.append((
            date_to_idx[date_str], si,
            round(close[i], 3), round(ma20_dist, 3), round(vol_ratio, 3),
            round(rsi, 2), int(ma5_up), round(mcap, 1), sector
        ))

# Convert to numpy
dtype = np.dtype([
    ('date_idx', 'i4'), ('stock_idx', 'i2'),
    ('close', 'f4'), ('ma20_dist', 'f4'), ('vol_ratio', 'f4'),
    ('rsi', 'f4'), ('ma5_up', 'i1'), ('mcap', 'f4'), ('sector', 'i2')
])
data = np.array(rows, dtype=dtype)
np.save('data/indicators.npy', data)

# Also save stock list and date list
np.save('data/indicator_stocks.npy', np.array(sampled))
np.save('data/indicator_dates.npy', np.array(all_dates))

print(f"\nSaved: {len(data)} rows to data/indicators.npy")
print(f"Shape: {data.shape}, Size: {data.nbytes/1024/1024:.0f}MB")
print(f"Time: {time.time()-t0:.0f}s")
