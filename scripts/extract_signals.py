"""Full-market box breakout signal extraction for multi-dimensional analysis."""
import pickle, time
import numpy as np
import pandas as pd

t0 = time.time()

# ── Load Data ──
print("Loading data...")
with open('quant/cache/kline_all_bs.pkl', 'rb') as f:
    all_data = pickle.load(f)
with open('quant/cache/stock_meta.pkl', 'rb') as f:
    meta = pickle.load(f)
sh_idx = pd.read_pickle('quant/cache/sh_index.pkl')
print(f"Stocks: {len(all_data)}, Meta: {len(meta)}, SH Index: {len(sh_idx)} rows")

# ── Market Regime ──
print("Classifying market regimes...")
sh_idx = sh_idx.sort_values('date')
close_idx = sh_idx['close'].values
dates_idx = sh_idx['date'].values
n_idx = len(close_idx)

ma20_idx = np.full(n_idx, np.nan)
ma60_idx = np.full(n_idx, np.nan)
for i in range(n_idx):
    if i >= 19:
        ma20_idx[i] = np.mean(close_idx[i-19:i+1])
    if i >= 59:
        ma60_idx[i] = np.mean(close_idx[i-59:i+1])

regime_map = {}
for i in range(60, n_idx):
    d = str(dates_idx[i])
    if not np.isnan(ma20_idx[i]) and not np.isnan(ma60_idx[i]):
        ret_20d = (close_idx[i] - close_idx[i-20]) / close_idx[i-20] if i >= 20 else 0
        if close_idx[i] > ma60_idx[i] and ma20_idx[i] > ma20_idx[i-5] and ret_20d > 0.03:
            regime_map[d] = 'bull'
        elif close_idx[i] < ma60_idx[i] and ma20_idx[i] < ma20_idx[i-5] and ret_20d < -0.03:
            regime_map[d] = 'bear'
        else:
            regime_map[d] = 'sideways'

bull_d = sum(1 for v in regime_map.values() if v == 'bull')
bear_d = sum(1 for v in regime_map.values() if v == 'bear')
side_d = sum(1 for v in regime_map.values() if v == 'sideways')
print(f"Regimes: Bull={bull_d}d, Bear={bear_d}d, Sideways={side_d}d")

# ── Signal Extraction ──
print("Extracting box breakout signals (this will take minutes)...")

events = []
stock_count = 0
signal_count = 0

for code, df in all_data.items():
    if len(df) < 150:
        continue

    df = df.copy()
    df['date'] = df['date'].astype(str)
    mask = (df['date'] >= '20200101') & (df['date'] <= '20260501')
    df = df[mask].reset_index(drop=True)
    if len(df) < 150:
        continue

    stock_count += 1
    if stock_count % 500 == 0:
        print(f"  {stock_count} stocks, {signal_count} signals... ({time.time()-t0:.0f}s)")

    close = df['close'].values
    high = df['high'].values
    low = df['low'].values
    open_p = df['open'].values
    volume = df['volume'].values
    dates = df['date'].values
    n = len(df)

    # Pre-compute MAs
    ma5 = np.full(n, np.nan)
    ma10 = np.full(n, np.nan)
    for i in range(n):
        if i >= 4: ma5[i] = np.mean(close[i-4:i+1])
        if i >= 9: ma10[i] = np.mean(close[i-9:i+1])

    # Pre-compute ATR(14)
    atr = np.full(n, np.nan)
    for i in range(14, n):
        tr_sum = 0
        for j in range(i-13, i+1):
            if j > 0:
                tr_sum += max(high[j]-low[j], abs(high[j]-close[j-1]), abs(low[j]-close[j-1]))
            else:
                tr_sum += high[j] - low[j]
        atr[i] = tr_sum / 14

    # Stock metadata
    m = meta.get(code, {})
    float_vol = m.get('float_volume', 0)
    sector = m.get('sector', 'other')
    sw_ind = m.get('sw_industry', '')

    # Scan every 5 bars for box breakout
    for i in range(150, n - 25, 5):
        # Box: 35 bars before i
        box_start = max(0, i - 35)
        box_high = np.max(high[box_start:i-3])
        box_low = np.min(low[box_start:i-3])

        if box_low <= 0:
            continue
        box_amp = (box_high - box_low) / box_low
        if box_amp < 0.10 or box_amp > 0.35:
            continue

        # Touch count
        touch_h = sum(1 for j in range(box_start, i-3) if high[j] >= box_high * 0.985)
        touch_l = sum(1 for j in range(box_start, i-3) if low[j] <= box_low * 1.015)
        if touch_h < 3 or touch_l < 3:
            continue

        # Breakout conditions
        tc, to, tv = close[i], open_p[i], volume[i]
        if tc < box_high * 1.005:
            continue
        if i < 1 or close[i-1] <= 0:
            continue
        daily_gain = (tc - close[i-1]) / close[i-1]
        if daily_gain < 0.03:
            continue

        vol_20 = np.mean(volume[max(0,i-20):i])
        vol_ratio = tv / vol_20 if vol_20 > 0 else 1.0
        if vol_ratio < 1.0:
            continue
        if tc <= to:
            continue
        if not np.isnan(ma5[i]) and not np.isnan(ma10[i]):
            if ma5[i] < ma10[i] * 0.995:
                continue

        # MACD: DIF in positive territory
        if i >= 35:
            ema12 = close[i-25]
            ema26 = close[i-25]
            k12, k26 = 2/13, 2/27
            for j in range(i-24, i+1):
                ema12 = close[j] * k12 + ema12 * (1 - k12)
                ema26 = close[j] * k26 + ema26 * (1 - k26)
            if ema12 - ema26 <= 0:
                continue

        # Pullback scan forward 1-7 days
        pb_found = False
        pb_quality = None
        entry_idx = None

        for pb_day in range(1, min(8, n - i)):
            pb_idx = i + pb_day
            pb_c = close[pb_idx]

            if abs(pb_c - tc) / tc <= 0.04:
                pb_quality = 'ideal'
                entry_idx = pb_idx
                pb_found = True
            elif pb_c >= box_high * 0.97:
                pb_quality = 'box_floor'
                entry_idx = pb_idx
                pb_found = True
            elif not np.isnan(ma5[pb_idx]) and abs(pb_c - ma5[pb_idx]) / ma5[pb_idx] <= 0.02:
                pb_quality = 'ma_support'
                entry_idx = pb_idx
                pb_found = True

            if pb_found:
                break

        if not pb_found:
            continue

        # Forward returns
        entry_px = close[entry_idx]
        end_idx = min(n - 1, entry_idx + 20)
        fwd5 = (close[min(entry_idx+5, n-1)] - entry_px) / entry_px * 100 if entry_idx + 5 < n else np.nan
        fwd10 = (close[min(entry_idx+10, n-1)] - entry_px) / entry_px * 100 if entry_idx + 10 < n else np.nan
        fwd20 = (close[min(entry_idx+20, n-1)] - entry_px) / entry_px * 100 if entry_idx + 20 < n else np.nan

        # Stop/Target simulation
        stop_hit = False
        target_hit = False
        exit_day = 12
        for j in range(1, min(13, n - entry_idx)):
            ret_j = (close[entry_idx + j] - entry_px) / entry_px
            if ret_j <= -0.06:
                stop_hit = True; exit_day = j; break
            if ret_j >= 0.18:
                target_hit = True; exit_day = j; break

        # Turnover
        turnover = float(tv / float_vol * 100) if float_vol > 0 else np.nan

        # Collect
        entry_date = str(dates[entry_idx])
        events.append({
            'code': code,
            'name': m.get('name', ''),
            'date': entry_date,
            'sector': sector,
            'sw_industry': sw_ind,
            'market_cap': round(float(float_vol * entry_px / 1e8), 1),
            'box_amp': round(float(box_amp * 100), 2),
            'breakout_gain': round(float(daily_gain * 100), 2),
            'vol_ratio': round(float(vol_ratio), 2),
            'turnover': round(float(turnover), 2) if not np.isnan(turnover) else -1,
            'atr_pct': round(float(atr[i] / close[i] * 100), 2) if not np.isnan(atr[i]) else -1,
            'pb_quality': pb_quality,
            'entry_price': round(float(entry_px), 3),
            'fwd_5d': round(float(fwd5), 2),
            'fwd_10d': round(float(fwd10), 2),
            'fwd_20d': round(float(fwd20), 2),
            'stop_hit': stop_hit,
            'target_hit': target_hit,
            'exit_day': exit_day,
            'regime': regime_map.get(entry_date, 'unknown'),
        })
        signal_count += 1

print(f"\nScan complete: {stock_count} stocks, {signal_count} signals")
print(f"Time: {time.time()-t0:.0f}s")

# Save
events_df = pd.DataFrame(events)
events_df.to_pickle('quant/cache/signal_events.pkl')
print(f"Saved: {len(events_df)} events")
