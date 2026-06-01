"""VCP 1-year backtest with detailed trade logs."""
import pickle, time, json, numpy as np, pandas as pd
from datetime import datetime
from pathlib import Path

t0 = time.time()
print("Loading data...")
with open('quant/cache/kline_all_bs.pkl', 'rb') as f: all_data = pickle.load(f)
with open('quant/cache/stock_meta.pkl', 'rb') as f: meta = pickle.load(f)
from stock_monitor.strategy.vcp import detect_vcp, VCPConfig

# Scan full history for VCP signals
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
            r = detect_vcp(sub, cfg)
            if r and r['score'] >= 30:
                r['code'] = code; r['date'] = str(df['date'].iloc[i])
                r['market_cap'] = float(r['entry_price']*fv/1e8) if fv>0 else 0
                r['name'] = m.get('name', '')
                r['sector'] = m.get('sector', '')
                signals.append(r)
        except: pass

# Relaxed filter (v2.0)
base = [s for s in signals if s['contractions']>=1 and s['cup_drop']>=15 and
        s['vol_decline']>=15 and s['market_cap']>=10 and s['market_cap']<=1000]

# Filter to last 12 months
recent = [s for s in base if s['date'] >= '20250601']
recent.sort(key=lambda x: x['date'])
print(f"Total VCP signals: {len(base)}, Last 12 months: {len(recent)}")

# Simulate with full trade logging
capital = 100000
base_pos_pct = 0.25
trades = []
equity_curve = [{'date': recent[0]['date'] if recent else '20250601', 'capital': capital}]
active_positions = {}  # code -> position tracking
trade_id = 0

for sig in recent:
    code = sig['code']
    df = all_data.get(code)
    if df is None: continue
    df = df.copy(); df['date'] = df['date'].astype(str)

    # Find signal and entry bars
    matches = df[df['date'] == sig['date']]
    if matches.empty: continue
    si = matches.index[0]; n = len(df)
    if si >= n - 5: continue

    close = df['close'].values; high = df['high'].values
    low = df['low'].values; open_p = df['open'].values; volume = df['volume'].values

    # T+1 entry
    ei = si + 1
    if ei >= n: continue
    ep = open_p[ei]
    if ep <= 0: continue

    # Max 3 concurrent positions
    if len(active_positions) >= 3:
        # Check if any active position should close first
        to_remove = []
        for c, pos in active_positions.items():
            if pos['days_held'] >= 35:
                # Time stop - close position
                pos_df = all_data.get(c)
                if pos_df is not None:
                    pos_df = pos_df.copy(); pos_df['date'] = pos_df['date'].astype(str)
                    # Find exit bar
                    p_matches = pos_df[pos_df['date'] == sig['date']]
                    if not p_matches.empty:
                        p_si = p_matches.index[0]
                        exit_px = pos_df['close'].values[min(p_si, len(pos_df)-1)]
                        pos['exit_price'] = exit_px
                        pos['exit_date'] = sig['date']
                        pos['exit_reason'] = 'time_stop'
                        pos['pnl_pct'] = (exit_px - pos['entry_price']) / pos['entry_price'] * 100
                        to_remove.append(c)
        for c in to_remove:
            active_positions.pop(c)

    if len(active_positions) >= 3:
        continue  # Still full

    # Check if this code already has an active position
    if code in active_positions:
        continue

    # D1 return for soft sizing
    ret_d1 = (close[ei] - ep) / ep * 100 if ei < n else 0
    soft_mult = 1.0 + ret_d1 / 6.0
    soft_mult = max(0.3, min(2.0, soft_mult))
    pos_pct = base_pos_pct * soft_mult

    # ATR stop
    hist = df.iloc[max(0, si-20):si+1]
    if len(hist) >= 14:
        h = hist['high'].values; l = hist['low'].values; c = hist['close'].values
        tr = [max(h[i]-l[i], abs(h[i]-c[i-1]), abs(l[i]-c[i-1])) for i in range(1, len(h))]
        atr = np.mean(tr[-14:])
        stop_px = max(ep - atr * 2.5, ep * 0.92)
    else:
        stop_px = ep * 0.92

    # Simulate forward day by day
    t1, t2 = 0.08, 0.25
    targets = [(t1, 1/3, 'T1'), (t2, 1/3, 'T2')]
    highest = ep
    sold_info = []
    exit_idx = None
    exit_px = None
    exit_reason = 'holding'

    for j in range(1, min(36, n - ei)):
        idx = ei + j
        if high[idx] > highest:
            highest = high[idx]

        # Check targets
        for tgt, frac, tname in targets:
            already_sold = any(s['target'] == tname for s in sold_info)
            if not already_sold and high[idx] >= ep * (1 + tgt):
                sold_info.append({
                    'target': tname,
                    'price': round(ep * (1 + tgt), 2),
                    'fraction': frac,
                    'date': str(df['date'].iloc[idx]),
                    'day': j,
                })

        # Trailing stop
        trail_stop = highest * (1 - 0.15)
        current_stop = max(stop_px, trail_stop)
        if low[idx] <= current_stop:
            exit_idx = idx
            exit_px = current_stop
            exit_reason = 'trail_stop' if trail_stop > stop_px else 'stop_loss'
            break

    if exit_idx is None:
        exit_idx = min(ei + 35, n - 1)
        exit_px = close[exit_idx]
        exit_reason = 'time_stop'

    # Calculate PnL with partial exits
    total_pnl = 0
    remaining_frac = 1.0
    for sold in sold_info:
        part_pnl = (sold['price'] - ep) / ep * sold['fraction']
        total_pnl += part_pnl
        remaining_frac -= sold['fraction']

    final_pnl = (exit_px - ep) / ep * remaining_frac
    total_pnl += final_pnl

    trade_id += 1
    trade_log = {
        'id': trade_id,
        'code': code,
        'name': sig.get('name', ''),
        'sector': sig.get('sector', ''),
        'signal_date': sig['date'],
        'entry_date': str(df['date'].iloc[ei]),
        'entry_price': round(ep, 3),
        'vcp_score': sig['score'],
        'contractions': sig['contractions'],
        'cup_drop': sig['cup_drop'],
        'vol_decline': sig['vol_decline'],
        'market_cap': sig['market_cap'],
        'd1_return': round(ret_d1, 2),
        'soft_mult': round(soft_mult, 2),
        'position_pct': round(pos_pct * 100, 2),
        'stop_loss': round(stop_px, 3),
        'exit_date': str(df['date'].iloc[exit_idx]),
        'exit_price': round(exit_px, 3),
        'exit_reason': exit_reason,
        'hold_days': exit_idx - ei,
        'highest_price': round(highest, 3),
        'max_favorable': round((highest - ep) / ep * 100, 2),
        'partial_exits': sold_info,
        'total_pnl_pct': round(total_pnl * 100, 2),
        'pnl_amount': round(capital * pos_pct * total_pnl, 2),
        'is_win': total_pnl > 0,
    }
    trades.append(trade_log)

    # Update capital
    capital += trade_log['pnl_amount']
    equity_curve.append({
        'date': trade_log['exit_date'],
        'capital': round(capital, 2),
        'trade_id': trade_id,
    })

    # Track position
    active_positions[code] = {
        'entry_price': ep,
        'entry_date': trade_log['entry_date'],
        'days_held': trade_log['hold_days'],
    }

# ---- Results ----
print(f"\n{'='*65}")
print(f"VCP v2.0 — 1-YEAR BACKTEST ({recent[0]['date'][:10] if recent else '?'} to 2026-06-01)")
print(f"{'='*65}")
n = len(trades)
if n == 0:
    print("No trades in this period")
else:
    wins = sum(1 for t in trades if t['is_win'])
    wr = wins / n * 100
    total_ret = sum(t['total_pnl_pct'] for t in trades)
    avg_w = np.mean([t['total_pnl_pct'] for t in trades if t['is_win']]) if wins > 0 else 0
    avg_l = abs(np.mean([t['total_pnl_pct'] for t in trades if not t['is_win']])) if n - wins > 0 else 0
    ws = sum(t['total_pnl_pct'] for t in trades if t['is_win'])
    ls = abs(sum(t['total_pnl_pct'] for t in trades if not t['is_win']))
    pf = ws / ls if ls > 0 else 0
    total_pnl_amount = sum(t['pnl_amount'] for t in trades)

    print(f"Initial capital: 100,000")
    print(f"Final capital:   {capital:,.0f}")
    print(f"Total P&L:       {total_pnl_amount:+,.0f}")
    print(f"Return:          {(capital/100000-1)*100:+.1f}%")
    print(f"Trades:          {n}")
    print(f"Win rate:        {wr:.1f}%")
    print(f"Profit factor:   {pf:.2f}")
    print(f"Avg win:         +{avg_w:.2f}%")
    print(f"Avg loss:        -{avg_l:.2f}%")
    print(f"T1 hit rate:     {sum(1 for t in trades if any(s['target']=='T1' for s in t['partial_exits']))/n*100:.1f}%")
    print(f"T2 hit rate:     {sum(1 for t in trades if any(s['target']=='T2' for s in t['partial_exits']))/n*100:.1f}%")

    # Exit reasons
    reasons = {}
    for t in trades:
        reasons[t['exit_reason']] = reasons.get(t['exit_reason'], 0) + 1
    print(f"Exit reasons:    {reasons}")

# ---- Save trade log ----
log_dir = Path("results/vcp")
log_dir.mkdir(parents=True, exist_ok=True)
log_file = log_dir / f"backtest_1year_{datetime.now().strftime('%Y%m%d_%H%M')}.json"
with open(log_file, 'w', encoding='utf-8') as f:
    json.dump({
        'config': {
            'filter': 'relaxed v2.0',
            'min_contractions': 1, 'min_cup_drop': 15, 'min_vol_decline': 15,
            'entry': 'T+1 open', 'exit': 'partial 8/25 + trail 15%',
            'sizing': 'soft D1-based',
        },
        'summary': {
            'initial_capital': 100000, 'final_capital': round(capital, 2),
            'trades': n, 'win_rate': round(wr, 1), 'profit_factor': round(pf, 2),
            'total_return_pct': round((capital/100000-1)*100, 1),
        },
        'trades': trades,
        'equity_curve': equity_curve,
    }, f, ensure_ascii=False, indent=2, default=str)

print(f"\nTrade log saved to: {log_file}")
print(f"Time: {time.time()-t0:.0f}s")
