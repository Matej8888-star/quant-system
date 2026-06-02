"""尾盘策略 — multi-round backtest + self-optimization."""
import pickle, time, numpy as np
from itertools import product

t0 = time.time()
print("Loading data...")
with open('quant/cache/kline_all_bs.pkl', 'rb') as f: all_data = pickle.load(f)
with open('quant/cache/stock_meta.pkl', 'rb') as f: meta = pickle.load(f)

from stock_monitor.strategy.tail_market import (
    TailMarketConfig, detect_mode1, detect_mode2, detect_mode3
)

# ── Round 1: Baseline scan + exit optimization ──
print("\n" + "=" * 60)
print("ROUND 1: Signal generation + exit strategy scan")
print("=" * 60)

def scan_all(dates_to_scan):
    """Scan all stocks on specific dates for tail-market signals."""
    all_sigs = []
    for date_str in dates_to_scan:
        for code, df in all_data.items():
            if len(df) < 50: continue
            df = df.copy()
            df['date'] = df['date'].astype(str)
            mask = df['date'] <= date_str
            df = df[mask].tail(60)
            if len(df) < 30: continue
            m = meta.get(code, {})
            fv = m.get('float_volume', 0)
            cfg = TailMarketConfig()

            for detector in [detect_mode1, detect_mode2, detect_mode3]:
                try:
                    sig = detector(df, cfg)
                    if sig:
                        close = df['close'].values[-1]
                        mcap = float(close * fv / 1e8) if fv > 0 else 0
                        if mcap < 5: continue
                        sig['code'] = code
                        sig['name'] = m.get('name', '')
                        sig['date'] = date_str
                        sig['market_cap'] = mcap
                        all_sigs.append(sig)
                except:
                    pass
    return all_sigs

# Get dates: every 5th trading day for efficiency
all_dates = set()
for df in all_data.values():
    if len(df) > 200:
        all_dates.update(df['date'].astype(str).values)
scan_dates = sorted(all_dates)[300::5]  # Every 5 days, skip first 300
print(f"Scan dates: {len(scan_dates)}")

signals = scan_all(scan_dates)
print(f"Total signals: {len(signals)}")
mode_counts = {}
for s in signals:
    mode_counts[s['mode']] = mode_counts.get(s['mode'], 0) + 1
print(f"By mode: {mode_counts}")

# ── Simulate different exit strategies ──
def simulate_exit(signals, exit_mode, take_profit, stop_loss):
    trades = []
    for sig in signals:
        code = sig['code']
        df = all_data.get(code)
        if df is None: continue
        df = df.copy()
        df['date'] = df['date'].astype(str)

        # Find entry bar
        matches = df[df['date'] == sig['date']]
        if matches.empty: continue
        si = matches.index[0]
        n = len(df)

        entry_px = sig['entry_price']

        if exit_mode == 'next_open':
            if si + 1 >= n: continue
            exit_idx = si + 1
            exit_px = df['open'].values[exit_idx]
        elif exit_mode == 'next_close':
            if si + 1 >= n: continue
            exit_idx = si + 1
            exit_px = df['close'].values[exit_idx]
        elif exit_mode == 'intraday':
            # Simulate T+1 intraday: check stop/target on next day
            if si + 1 >= n: continue
            ei = si + 1
            day_high = df['high'].values[ei]
            day_low = df['low'].values[ei]
            day_open = df['open'].values[ei]

            # Check stop first
            if day_low <= entry_px * (1 + stop_loss):
                exit_px = entry_px * (1 + stop_loss)
            elif day_high >= entry_px * (1 + take_profit):
                exit_px = entry_px * (1 + take_profit)
            else:
                exit_px = df['close'].values[ei]
        else:
            continue

        pnl = (exit_px - entry_px) / entry_px
        trades.append({
            'code': code,
            'mode': sig['mode'],
            'score': sig['score'],
            'entry': entry_px,
            'exit': exit_px,
            'pnl': round(pnl * 100, 2),
            'is_win': pnl > 0,
            'date': sig['date'],
        })
    return trades

# Test exit combos
print("\nExit strategy sweep:")
results = []
for exit_mode in ['next_open', 'next_close', 'intraday']:
    for tp in [0.02, 0.03, 0.05]:
        for sl in [-0.02, -0.03, -0.05]:
            trades = simulate_exit(signals, exit_mode, tp, sl)
            if len(trades) < 20: continue
            n = len(trades)
            nw = sum(1 for t in trades if t['is_win'])
            wr = nw / n * 100
            aw = np.mean([t['pnl'] for t in trades if t['is_win']]) if nw > 0 else 0
            al = abs(np.mean([t['pnl'] for t in trades if not t['is_win']])) if n - nw > 0 else 0
            ws = sum(t['pnl'] for t in trades if t['is_win'])
            ls = abs(sum(t['pnl'] for t in trades if not t['is_win']))
            pf = ws / ls if ls > 0 else 0
            results.append({
                'exit': exit_mode, 'tp': tp, 'sl': sl, 'n': n, 'wr': round(wr, 1),
                'aw': round(aw, 2), 'al': round(al, 2), 'pf': round(pf, 2),
                'avg': round(np.mean([t['pnl'] for t in trades]), 2),
                'total': round(sum(t['pnl'] for t in trades), 2),
            })

results.sort(key=lambda x: x['pf'], reverse=True)
print(f"{'Exit':<12} {'TP':>5} {'SL':>5} {'n':>5} {'WR%':>6} {'PF':>6} {'Avg%':>8} {'Total%':>8}")
print("-" * 55)
for r in results[:10]:
    print(f"{r['exit']:<12} {r['tp']*100:>4.0f}% {abs(r['sl'])*100:>4.0f}% {r['n']:>5} {r['wr']:>5.1f}% {r['pf']:>5.2f} {r['avg']:>+7.2f}% {r['total']:>+7.2f}%")

# ── Round 2: Per-mode optimization ──
print("\n" + "=" * 60)
print("ROUND 2: Per-mode breakdown (best exit: next_open)")
print("=" * 60)

trades = simulate_exit(signals, 'next_open', 0.03, -0.03)
for mode in ['M1_breakout', 'M2_pullback', 'M3_consolidation']:
    mode_trades = [t for t in trades if t['mode'] == mode]
    if len(mode_trades) < 10: continue
    n = len(mode_trades)
    nw = sum(1 for t in mode_trades if t['is_win'])
    wr = nw / n * 100
    ws = sum(t['pnl'] for t in mode_trades if t['is_win'])
    ls = abs(sum(t['pnl'] for t in mode_trades if not t['is_win']))
    pf = ws / ls if ls > 0 else 0
    avg_ret = np.mean([t['pnl'] for t in mode_trades])
    print(f"  {mode}: n={n} WR={wr:.1f}% PF={pf:.2f} Avg={avg_ret:+.2f}%")

# ── Round 3: Score threshold optimization ──
print("\n" + "=" * 60)
print("ROUND 3: Score threshold sweep")
print("=" * 60)

for min_score in [30, 40, 50, 60, 70]:
    filtered = [s for s in signals if s['score'] >= min_score]
    if len(filtered) < 20: continue
    trades = simulate_exit(filtered, 'next_open', 0.03, -0.03)
    n = len(trades)
    nw = sum(1 for t in trades if t['is_win'])
    wr = nw / n * 100
    ws = sum(t['pnl'] for t in trades if t['is_win'])
    ls = abs(sum(t['pnl'] for t in trades if not t['is_win']))
    pf = ws / ls if ls > 0 else 0
    print(f"  Score>={min_score}: n={n:>5} WR={wr:>5.1f}% PF={pf:>5.2f} Avg={np.mean([t['pnl'] for t in trades]):>+.2f}%")

# ── Round 4: Parameter grid for M1 (best mode) ──
print("\n" + "=" * 60)
print("ROUND 4: Mode 1 parameter optimization")
print("=" * 60)

best_params = None; best_pf = 0
for gain_min in [1.0, 1.5, 2.0]:
    for gain_max in [5.0, 7.0, 9.0]:
        for vol_r in [1.2, 1.5, 1.8]:
            for close_pos in [0.6, 0.7, 0.8]:
                cfg = TailMarketConfig(
                    m1_gain_min=gain_min, m1_gain_max=gain_max,
                    m1_vol_ratio=vol_r, m1_close_position=close_pos
                )

                # Re-scan mode1 only
                m1_sigs = []
                for date_str in scan_dates:
                    for code, df in all_data.items():
                        if len(df) < 50: continue
                        df = df.copy(); df['date'] = df['date'].astype(str)
                        mask = df['date'] <= date_str
                        df = df[mask].tail(60)
                        if len(df) < 30: continue
                        m = meta.get(code, {}); fv = m.get('float_volume', 0)
                        try:
                            sig = detect_mode1(df, cfg)
                            if sig:
                                close = df['close'].values[-1]
                                mcap = float(close * fv / 1e8) if fv > 0 else 0
                                if mcap < 5: continue
                                sig['code'] = code; sig['date'] = date_str
                                m1_sigs.append(sig)
                        except: pass

                if len(m1_sigs) < 20: continue
                trades = simulate_exit(m1_sigs, 'next_open', 0.03, -0.03)
                n = len(trades); nw = sum(1 for t in trades if t['is_win'])
                ws = sum(t['pnl'] for t in trades if t['is_win'])
                ls = abs(sum(t['pnl'] for t in trades if not t['is_win']))
                pf = ws / ls if ls > 0 else 0

                if pf > best_pf:
                    best_pf = pf
                    best_params = (gain_min, gain_max, vol_r, close_pos, n, nw / n * 100, pf)

print(f"Best M1: gain={best_params[0]}-{best_params[1]}% vol>{best_params[2]}x close>{best_params[3]}")
print(f"  n={best_params[4]} WR={best_params[5]:.1f}% PF={best_params[6]:.2f}")

# ── Yearly consistency ──
print("\n" + "=" * 60)
print("ROUND 5: Yearly consistency (best config)")
print("=" * 60)

best_trades = simulate_exit(signals, 'next_open', 0.03, -0.03)
yearly = {}
for t in best_trades:
    yr = t['date'][:4]
    if yr not in yearly:
        yearly[yr] = {'n': 0, 'wins': 0, 'pnl': 0}
    yearly[yr]['n'] += 1
    if t['is_win']: yearly[yr]['wins'] += 1
    yearly[yr]['pnl'] += t['pnl']

print(f"{'Year':<8} {'Trades':>6} {'WR':>6} {'Avg%':>8} {'Total%':>10}")
print("-" * 40)
for yr in sorted(yearly):
    y = yearly[yr]
    wr = y['wins'] / y['n'] * 100 if y['n'] > 0 else 0
    avg = y['pnl'] / y['n'] if y['n'] > 0 else 0
    print(f" {yr:<8} {y['n']:>6} {wr:>5.1f}% {avg:>+7.2f}% {y['pnl']:>+9.2f}%")

total_n = sum(y['n'] for y in yearly.values())
total_w = sum(y['wins'] for y in yearly.values())
total_pnl = sum(y['pnl'] for y in yearly.values())
print("-" * 40)
print(f" {'TOTAL':<8} {total_n:>6} {total_w/total_n*100:>5.1f}% {total_pnl/total_n:>+7.2f}% {total_pnl:>+9.2f}%")

print(f"\nTime: {time.time()-t0:.0f}s")
