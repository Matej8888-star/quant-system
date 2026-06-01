"""VCP entry timing optimization — test 6 different entry strategies."""
import pickle, time, numpy as np, pandas as pd

t0 = time.time()
print("Loading and scanning VCP...")
with open('quant/cache/kline_all_bs.pkl', 'rb') as f: all_data = pickle.load(f)
with open('quant/cache/stock_meta.pkl', 'rb') as f: meta = pickle.load(f)

from stock_monitor.strategy.vcp import detect_vcp, VCPConfig
from stock_monitor.engine.backtest.trade import Trade
from stock_monitor.engine.backtest.simulator import simulate_trade
from stock_monitor.engine.backtest.metrics import build_equity, compute_metrics
from stock_monitor.engine.backtest.config import BacktestConfig

cfg = VCPConfig()
signals = []
for code, df in all_data.items():
    if len(df) < 150: continue
    df = df.copy(); df['date'] = df['date'].astype(str)
    mask = (df['date'] >= '20200101') & (df['date'] <= '20260501')
    df = df[mask].reset_index(drop=True)
    if len(df) < 150: continue
    m = meta.get(code, {}); fv = m.get('float_volume', 0)
    for i in range(150, len(df), 10):
        sub = df.iloc[:i+1]
        try:
            result = detect_vcp(sub, cfg)
            if result and result['score'] >= 30:
                ep = result['entry_price']
                result['code'] = code
                result['date'] = str(df['date'].iloc[i])
                result['market_cap'] = float(ep * fv / 1e8) if fv > 0 else 0
                result['entry_price'] = ep
                result['signal_idx'] = i
                signals.append(result)
        except: pass

# Apply Relaxed v1 filters
filtered = [s for s in signals if
    s['contractions'] >= 2 and s['cup_drop'] >= 20 and s['vol_decline'] >= 25 and
    s['market_cap'] >= 20 and s['market_cap'] <= 500]
print(f"Filtered signals: {len(filtered)}")

bt_cfg = BacktestConfig(initial_capital=100000, position_pct=0.33)

def simulate_entry(signals_in, entry_mode, label):
    trades = []
    skipped = 0
    entry_diffs = []

    for sig in signals_in:
        code = sig['code']
        df = all_data.get(code)
        if df is None: continue
        df = df.copy(); df['date'] = df['date'].astype(str)
        matches = df[df['date'] == sig['date']]
        if matches.empty: continue
        si = matches.index[0]; n = len(df)
        if si >= n-5: continue

        close = df['close'].values; high = df['high'].values
        low = df['low'].values; open_p = df['open'].values
        signal_close = close[si]

        entry_idx = None; entry_px = None

        if entry_mode == 'signal_day':
            entry_idx = si; entry_px = signal_close

        elif entry_mode == 'next_open':
            if si+1 >= n: continue
            entry_idx = si+1; entry_px = open_p[si+1]

        elif entry_mode == 'next_close':
            if si+1 >= n: continue
            entry_idx = si+1; entry_px = close[si+1]

        elif entry_mode == 'pullback_3d':
            found = False
            for j in range(1, 4):
                if si+j >= n: break
                if low[si+j] <= signal_close * 0.99 and close[si+j] >= signal_close * 0.96:
                    entry_idx = si+j; entry_px = close[si+j]; found = True; break
            if not found: skipped += 1; continue

        elif entry_mode == 'red_day':
            found = False
            for j in range(1, 4):
                if si+j >= n: break
                if close[si+j] < close[si+j-1] and close[si+j] >= signal_close * 0.95:
                    entry_idx = si+j; entry_px = close[si+j]; found = True; break
            if not found: skipped += 1; continue

        elif entry_mode == 'strict_pb':
            found = False
            for j in range(1, 5):
                if si+j >= n: break
                if low[si+j] <= signal_close * 0.98 and close[si+j] >= signal_close * 0.94:
                    entry_idx = si+j; entry_px = close[si+j]; found = True; break
            if not found: skipped += 1; continue

        elif entry_mode == 'dip_2d_or_skip':
            # Check if next 2 days have any dip below signal close
            best_entry = None; best_px = signal_close * 1.01
            for j in range(1, 3):
                if si+j >= n: break
                day_entry = min(close[si+j], low[si+j] * 1.005)
                if day_entry < best_px and day_entry >= signal_close * 0.96:
                    best_entry = si+j; best_px = day_entry
            if best_entry is None: skipped += 1; continue
            entry_idx = best_entry; entry_px = best_px

        elif entry_mode == 'any_green_first':
            # Enter on the first green day within 3 days (momentum confirmation)
            found = False
            for j in range(1, 4):
                if si+j >= n: break
                if close[si+j] > open_p[si+j] and close[si+j] >= signal_close * 0.97:
                    entry_idx = si+j; entry_px = close[si+j]; found = True; break
            if not found: skipped += 1; continue

        if entry_px is None or entry_px <= 0: continue

        # Track price difference
        diff = (entry_px - signal_close) / signal_close * 100
        entry_diffs.append(diff)

        # ATR stop/target
        hist = df.iloc[max(0,si-20):si+1]
        if len(hist) >= 14:
            h=hist['high'].values; l=hist['low'].values; c=hist['close'].values
            tr=[max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) for i in range(1,len(h))]
            atr=np.mean(tr[-14:])
            sp=min(0.08,max(0.04,atr*2.5/entry_px))
            tp=min(0.30,max(0.10,atr*5.0/entry_px))
        else:
            sp=0.06; tp=0.18

        t = Trade(code=code, name='', strategy=f'VCP_{label}',
                  entry_date=str(df['date'].iloc[entry_idx]),
                  entry_price=entry_px,
                  stop_loss=entry_px*(1-sp), target=entry_px*(1+tp),
                  max_hold=25, signal_score=sig['score'])
        trades.append(t)

    if len(trades) == 0:
        return {'label':label,'trades':0,'skipped':skipped}

    results = []
    for t in trades:
        df = all_data.get(t.code)
        if df is None: continue
        results.append(simulate_trade(t, df, bt_cfg))

    results.sort(key=lambda r: str(r.entry_date))
    seen=set(); unique=[]
    for r in results:
        key=(r.code, str(r.entry_date)[:10])
        if key not in seen: seen.add(key); unique.append(r)

    eq=build_equity(unique, bt_cfg.initial_capital)
    m=compute_metrics(unique, eq, bt_cfg.initial_capital)

    return {
        'label':label,'trades':m['total_trades'],'skipped':skipped,
        'wr':m['win_rate'],'pf':m['profit_factor'],'ret':m['total_return_pct'],
        'dd':m['max_drawdown_pct'],'sharpe':m['sharpe_ratio'],
        'aw':m['avg_win_pct'],'al':m['avg_loss_pct'],
        'hold':m['avg_hold_days'],
        'tgt_hits':m.get('exit_reasons',{}).get('target_hit',0),
        'tgt_rate':round(m.get('exit_reasons',{}).get('target_hit',0)/max(m['total_trades'],1)*100,1),
        'entry_diff':round(np.mean(entry_diffs),2) if entry_diffs else 0,
    }

# Test
modes = [
    ('signal_day', '1. Signal day close (baseline)'),
    ('next_open', '2. Next day open (T+1 market)'),
    ('next_close', '3. Next day close'),
    ('pullback_3d', '4. Pullback -1~-4% within 3d'),
    ('red_day', '5. First red day within 3d'),
    ('strict_pb', '6. Strict PB -2~-5% within 4d'),
    ('dip_2d_or_skip', '7. Any dip within 2d or skip'),
    ('any_green_first', '8. First green day within 3d'),
]

print(f"\n{'='*95}")
print("VCP ENTRY TIMING SWEEP")
print(f"{'='*95}")
print(f"{'Strategy':<40} {'Trd':>5} {'Skip':>5} {'WR%':>6} {'PF':>6} {'Ret%':>8} {'Shp':>6} {'aW%':>6} {'aL%':>6} {'Tgt%':>6} {'EntΔ':>6}")
print("-" * 95)

for mode, label in modes:
    r = simulate_entry(filtered, mode, label)
    if r['trades'] > 0:
        print(f"  {label:<40} {r['trades']:>5} {r['skipped']:>5} {r['wr']:>5.1f}% {r['pf']:>5.2f} {r['ret']:>+7.2f}% {r['sharpe']:>5.2f} {r['aw']:>+5.2f}% {r['al']:>+5.2f}% {r['tgt_rate']:>5.1f}% {r['entry_diff']:>+5.2f}%")
    else:
        print(f"  {label:<40} (no trades)")

print(f"\nTime: {time.time()-t0:.0f}s")
