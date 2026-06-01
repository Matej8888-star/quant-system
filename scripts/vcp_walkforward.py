"""VCP walk-forward backtest — strict out-of-sample, optimized filters."""
import pickle, time
import numpy as np
import pandas as pd

t0 = time.time()

print("Loading...")
with open('quant/cache/kline_all_bs.pkl', 'rb') as f:
    all_data = pickle.load(f)
with open('quant/cache/stock_meta.pkl', 'rb') as f:
    meta = pickle.load(f)
sh_idx = pd.read_pickle('quant/cache/sh_index.pkl')

from stock_monitor.strategy.vcp import detect_vcp, VCPConfig
from stock_monitor.engine.backtest.config import BacktestConfig
from stock_monitor.engine.backtest.trade import Trade
from stock_monitor.engine.backtest.simulator import simulate_trade
from stock_monitor.engine.backtest.metrics import build_equity, compute_metrics

# ── Market regime (point-in-time) ──
sh_idx = sh_idx.sort_values('date')
ci = sh_idx['close'].values
di = sh_idx['date'].values
n_idx = len(ci)
ma20 = np.full(n_idx, np.nan); ma60 = np.full(n_idx, np.nan)
for i in range(n_idx):
    if i >= 19: ma20[i] = np.mean(ci[i-19:i+1])
    if i >= 59: ma60[i] = np.mean(ci[i-59:i+1])

def get_regime(date_str):
    """Point-in-time regime (no look-ahead)."""
    idx = np.searchsorted(di, date_str)
    if idx >= n_idx: idx = n_idx - 1
    for offset in [0, -1, 1, -2]:
        oi = idx + offset
        if 0 <= oi < n_idx and str(di[oi]) == date_str:
            idx = oi; break
    if idx < 60: return 'sideways'
    if np.isnan(ma20[idx]) or np.isnan(ma60[idx]): return 'sideways'
    if ci[idx] > ma60[idx] and ma20[idx] > ma20[idx-5]:
        return 'bull'
    elif ci[idx] < ma60[idx] and ma20[idx] < ma20[idx-5]:
        return 'bear'
    return 'sideways'

# ── Walk-forward setup ──
all_dates = set()
for df in all_data.values():
    if len(df) > 200:
        all_dates.update(pd.to_datetime(df['date'].astype(str)).dt.strftime('%Y%m%d'))
all_dates = sorted(all_dates)
print(f"Date range: {all_dates[0]} - {all_dates[-1]}, {len(all_dates)} days")

# Windows: 2yr train, quarterly forward, quarterly roll
train_bars = 500; test_bars = 63; roll_bars = 63
windows = []
si = 0
while si + train_bars + test_bars <= len(all_dates):
    windows.append((
        all_dates[si + train_bars - 1],
        all_dates[si + train_bars],
        all_dates[min(si + train_bars + test_bars - 1, len(all_dates)-1)]
    ))
    si += roll_bars
print(f"Walk-forward windows: {len(windows)}")

# ── Run VCP scan per window ──
bt_cfg = BacktestConfig(initial_capital=100000, position_pct=0.15)

# Configs to test
vcp_configs = [
    ('VCP Standard', VCPConfig()),
    ('VCP Relaxed', VCPConfig(cup_drop_min=0.15, cup_drop_max=0.45,
                               vol_decline_min=0.20, breakout_vol_min=1.1,
                               min_contraction_depth=0.02)),
]

all_results = {}

for cfg_name, vcp_cfg in vcp_configs:
    print(f"\n{'='*60}")
    print(f"Running: {cfg_name}")
    print(f"{'='*60}")

    all_trades = []
    window_stats = []

    for wi, (train_end, test_start, test_end) in enumerate(windows):
        # Build snapshot at train_end
        snapshot = {}
        for code, df in all_data.items():
            if len(df) < 200: continue
            df_copy = df.copy()
            df_copy['date'] = df_copy['date'].astype(str)
            mask = df_copy['date'] <= train_end
            hist = df_copy[mask]
            if len(hist) >= 150:
                snapshot[code] = hist.reset_index(drop=True)

        if len(snapshot) < 200: continue

        # Scan for VCP signals (point-in-time)
        signals = []
        for code, df in snapshot.items():
            try:
                result = detect_vcp(df, vcp_cfg)
                if result and result['score'] >= 40:  # Filter by score
                    m = meta.get(code, {})
                    fv = m.get('float_volume', 0)
                    ep = result['entry_price']
                    signal = {
                        'code': code, 'name': m.get('name', ''),
                        'entry_price': ep,
                        'score': result['score'],
                        'contractions': result['contractions'],
                        'cup_drop': result['cup_drop'],
                        'vol_decline': result['vol_decline'],
                        'market_cap': float(ep * fv / 1e8) if fv > 0 else 0,
                        'sector': m.get('sector', 'other'),
                    }
                    signals.append(signal)
            except Exception: pass

        # Sort by score, take top 5
        signals.sort(key=lambda x: x['score'], reverse=True)

        for sig in signals[:5]:
            # Check basic filters
            if sig['market_cap'] < 10 or sig['market_cap'] > 1000: continue
            if sig['contractions'] < 2: continue

            # ATR-based dynamic stop
            df = all_data.get(sig['code'])
            if df is None: continue
            df_copy = df.copy()
            df_copy['date'] = df_copy['date'].astype(str)
            mask = df_copy['date'] <= train_end
            hist = df_copy[mask].tail(20)
            if len(hist) < 14: continue

            # Compute ATR
            h = hist['high'].values; l = hist['low'].values; c = hist['close'].values
            tr = [max(h[i]-l[i], abs(h[i]-c[i-1]), abs(l[i]-c[i-1])) for i in range(1, len(h))]
            atr = np.mean(tr[-14:]) if len(tr) >= 14 else sig['entry_price'] * 0.03

            stop_loss = sig['entry_price'] - atr * 2.5
            target = sig['entry_price'] + atr * 5.0
            stop_loss = max(stop_loss, sig['entry_price'] * 0.85)
            target = min(target, sig['entry_price'] * 1.35)

            t = Trade(
                code=sig['code'], name=sig.get('name', ''),
                strategy=f'VCP_{cfg_name}',
                entry_date=test_start, entry_price=sig['entry_price'],
                stop_loss=stop_loss, target=target,
                max_hold=25, signal_score=sig['score']
            )
            all_trades.append(t)

        window_stats.append({
            'window': wi, 'train_end': train_end[:10],
            'stocks': len(snapshot),
            'signals': len(signals),
            'trades': min(len(signals), 5),
        })

    # Simulate
    results = []
    for t in all_trades:
        df = all_data.get(t.code)
        if df is None: continue
        result = simulate_trade(t, df, bt_cfg)
        results.append(result)

    results.sort(key=lambda r: str(r.entry_date))
    seen = set()
    unique = []
    for r in results:
        key = (r.code, str(r.entry_date)[:10], r.strategy)
        if key not in seen:
            seen.add(key)
            unique.append(r)

    equity = build_equity(unique, bt_cfg.initial_capital)
    metrics = compute_metrics(unique, equity, bt_cfg.initial_capital)

    print(f"\n  Windows: {len(windows)}, Windows with signals: {sum(1 for w in window_stats if w['signals']>0)}")
    print(f"  Total signals found: {sum(w['signals'] for w in window_stats)}")
    print(f"  Trades executed: {metrics['total_trades']}")
    print(f"  Win Rate: {metrics['win_rate']}%")
    print(f"  Profit Factor: {metrics['profit_factor']}")
    print(f"  Total Return: {metrics['total_return_pct']}%")
    print(f"  Max Drawdown: {metrics['max_drawdown_pct']}%")
    print(f"  Sharpe: {metrics['sharpe_ratio']}")
    print(f"  Avg Win: {metrics['avg_win_pct']}% | Avg Loss: {metrics['avg_loss_pct']}%")
    print(f"  Avg Hold: {metrics['avg_hold_days']}d")
    print(f"  Exit Reasons: {metrics.get('exit_reasons', {})}")

    # Yearly
    if unique:
        yearly = {}
        for r in unique:
            yr = str(r.entry_date)[:4]
            yearly[yr] = yearly.get(yr, {'n':0,'wins':0,'pnl':0})
            yearly[yr]['n'] += 1
            if r.is_win: yearly[yr]['wins'] += 1
            yearly[yr]['pnl'] += r.pnl_pct * 100
        print(f"  Yearly:")
        for yr in sorted(yearly):
            y = yearly[yr]
            wr = y['wins']/y['n']*100 if y['n']>0 else 0
            print(f"    {yr}: n={y['n']:>3d} WR={wr:>5.1f}% ret={y['pnl']:>+7.2f}%")

    all_results[cfg_name] = metrics

# ── Head-to-head ──
print(f"\n{'='*60}")
print("VCP WALK-FORWARD — FINAL")
print(f"{'='*60}")
print(f"{'Config':<20} {'Trades':>6} {'WR%':>6} {'PF':>6} {'Ret%':>8} {'DD%':>6} {'Sharpe':>7}")
print("-" * 60)
for name, m in all_results.items():
    print(f"  {name:<20} {m['total_trades']:>6} {m['win_rate']:>5.1f}% {m['profit_factor']:>5.2f} {m['total_return_pct']:>+7.2f}% {m['max_drawdown_pct']:>5.1f}% {m['sharpe_ratio']:>6.2f}")

print(f"\nTotal time: {time.time()-t0:.0f}s")
