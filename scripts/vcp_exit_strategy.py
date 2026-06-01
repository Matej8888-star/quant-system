"""VCP exit strategy comparison: trailing stop vs partial take-profit."""
import pickle, time, numpy as np

t0 = time.time()
print("Loading and scanning VCP...")
with open('quant/cache/kline_all_bs.pkl', 'rb') as f: all_data = pickle.load(f)
with open('quant/cache/stock_meta.pkl', 'rb') as f: meta = pickle.load(f)

from stock_monitor.strategy.vcp import detect_vcp, VCPConfig, get_entry_price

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
                result['code'] = code
                result['date'] = str(df['date'].iloc[i])
                result['market_cap'] = float(result['entry_price'] * fv / 1e8) if fv > 0 else 0
                result['signal_idx'] = i
                signals.append(result)
        except: pass

# Filter
filtered = [s for s in signals if
    s['contractions'] >= 2 and s['cup_drop'] >= 20 and s['vol_decline'] >= 25 and
    s['market_cap'] >= 20 and s['market_cap'] <= 500]
print(f"Filtered signals: {len(filtered)}")

# ── Exit strategies ──
def extract_trade(code, sig):
    """Get trade with T+1 entry, common for all exit strategies."""
    df = all_data.get(code)
    if df is None: return None
    df = df.copy(); df['date'] = df['date'].astype(str)
    matches = df[df['date'] == sig['date']]
    if matches.empty: return None
    si = matches.index[0]; n = len(df)
    if si >= n-2: return None

    entry_info = get_entry_price(df, si, 'next_open')
    if entry_info is None: return None
    return df, entry_info['entry_idx'], entry_info['entry_price']

def simulate_trades(signals_in, exit_mode, **params):
    trades = []
    for sig in signals_in:
        result = extract_trade(sig['code'], sig)
        if result is None: continue
        df, ei, ep = result
        n = len(df)
        close, high, low = df['close'].values, df['high'].values, df['low'].values

        # Initial stop
        hist = df.iloc[max(0,ei-20):ei+1]
        if len(hist) >= 14:
            h,l,c = hist['high'].values, hist['low'].values, hist['close'].values
            tr = [max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) for i in range(1,len(h))]
            atr = np.mean(tr[-14:])
            init_stop = ep - atr * 2.5
        else:
            init_stop = ep * 0.92

        if exit_mode == 'fixed':
            # Baseline: fixed stop/target
            stop = max(init_stop, ep * 0.92)
            target = ep * 1.20
            exit_i, exit_r, exit_p = None, 'time', None
            for j in range(1, min(params.get('max_hold',25)+1, n-ei)):
                idx = ei + j
                if low[idx] <= stop:
                    exit_i, exit_r, exit_p = idx, 'stop', stop; break
                if high[idx] >= target:
                    exit_i, exit_r, exit_p = idx, 'target', target; break
            if exit_i is None:
                exit_i = min(ei+params.get('max_hold',25), n-1)
                exit_p = close[exit_i]; exit_r = 'time'
            pnl = (exit_p - ep) / ep
            trades.append({'pnl': round(pnl*100,2), 'win': pnl>0, 'hold': exit_i-ei,
                          'reason': exit_r, 'year': str(df['date'].iloc[ei])[:4]})

        elif exit_mode == 'trail':
            # Trailing stop: track highest, exit when drops trail_pct from peak
            trail_pct = params.get('trail_pct', 0.08)
            stop = max(init_stop, ep * 0.92)
            highest = ep
            exit_i, exit_r, exit_p = None, 'time', None
            for j in range(1, min(params.get('max_hold',25)+1, n-ei)):
                idx = ei + j
                if high[idx] > highest: highest = high[idx]
                trail_stop = highest * (1 - trail_pct)
                current_stop = max(stop, trail_stop)
                if low[idx] <= current_stop:
                    exit_i, exit_r, exit_p = idx, 'trail_stop', current_stop; break
            if exit_i is None:
                exit_i = min(ei+params.get('max_hold',25), n-1)
                exit_p = close[exit_i]; exit_r = 'time'
            pnl = (exit_p - ep) / ep
            trades.append({'pnl': round(pnl*100,2), 'win': pnl>0, 'hold': exit_i-ei,
                          'reason': exit_r, 'year': str(df['date'].iloc[ei])[:4],
                          'max_fav': round((highest-ep)/ep*100,2)})

        elif exit_mode == 'partial':
            # Partial: 1/3 at +10%, 1/3 at +20%, 1/3 with trailing stop
            t1, t2 = params.get('t1', 0.10), params.get('t2', 0.20)
            trail_pct = params.get('trail_pct', 0.08)
            stop = max(init_stop, ep * 0.92)
            highest = ep
            sold_t1, sold_t2 = False, False
            pnl_parts = []
            exit_i = None

            for j in range(1, min(params.get('max_hold',25)+1, n-ei)):
                idx = ei + j
                if high[idx] > highest: highest = high[idx]

                # Check T1
                if not sold_t1 and high[idx] >= ep * (1 + t1):
                    pnl_parts.append(t1 / 3)  # 1/3 at +10%
                    sold_t1 = True

                # Check T2
                if not sold_t2 and high[idx] >= ep * (1 + t2):
                    pnl_parts.append(t2 / 3)  # 1/3 at +20%
                    sold_t2 = True

                # Trailing stop for remaining 1/3
                trail_stop = highest * (1 - trail_pct)
                current_stop = max(stop, trail_stop)
                if low[idx] <= current_stop:
                    remaining_pnl = (current_stop - ep) / ep / 3  # 1/3 at trail
                    pnl_parts.append(remaining_pnl)
                    exit_i = idx; break

            if exit_i is None:
                exit_i = min(ei+params.get('max_hold',25), n-1)
                remaining_frac = 1.0 - (0.333 if sold_t1 else 0) - (0.333 if sold_t2 else 0)
                remaining_pnl = (close[exit_i] - ep) / ep * remaining_frac
                pnl_parts.append(remaining_pnl)

            total_pnl = sum(pnl_parts)
            trades.append({'pnl': round(total_pnl*100,2), 'win': total_pnl>0, 'hold': exit_i-ei,
                          'reason': 'partial', 'year': str(df['date'].iloc[ei])[:4],
                          'max_fav': round((highest-ep)/ep*100,2)})

    import pandas as pd
    df_t = pd.DataFrame(trades); n = len(df_t)
    if n == 0: return {'label': exit_mode, 'n': 0}
    nw = df_t['win'].sum(); wr = nw/n*100
    aw = df_t[df_t['win']]['pnl'].mean() if nw>0 else 0
    al = abs(df_t[~df_t['win']]['pnl'].mean()) if n-nw>0 else 0
    ws = df_t[df_t['win']]['pnl'].sum(); ls = abs(df_t[~df_t['win']]['pnl'].sum())
    pf = ws/ls if ls>0 else 0
    df_t['year'] = df_t['year'].astype(str)
    yr = df_t.groupby('year').agg(n=('pnl','count'),wr=('win','mean'),ret=('pnl','sum'))
    yr['wr'] *= 100
    pos_yrs = sum(1 for _,r in yr.iterrows() if r['ret']>0)
    reasons = df_t['reason'].value_counts().to_dict()
    max_fav = df_t['max_fav'].mean() if 'max_fav' in df_t.columns else 0
    return {'label': exit_mode, 'n': n, 'wr': round(wr,1), 'aw': round(aw,2),
            'al': round(al,2), 'pf': round(pf,2), 'ret': round(df_t['pnl'].sum(),2),
            'hold': round(df_t['hold'].mean(),1), 'reasons': reasons,
            'pos_yrs': pos_yrs, 'total_yrs': len(yr), 'max_fav': round(max_fav,2)}

# ── Test ──
configs = [
    ('1. Fixed 20%/25d', 'fixed', {'max_hold': 25}),
    ('2. Trail 5%', 'trail', {'trail_pct': 0.05, 'max_hold': 25}),
    ('3. Trail 8%', 'trail', {'trail_pct': 0.08, 'max_hold': 25}),
    ('4. Trail 10%', 'trail', {'trail_pct': 0.10, 'max_hold': 30}),
    ('5. Trail 12%', 'trail', {'trail_pct': 0.12, 'max_hold': 30}),
    ('6. Partial 10/20 + trail8', 'partial', {'t1': 0.10, 't2': 0.20, 'trail_pct': 0.08, 'max_hold': 30}),
    ('7. Partial 15/30 + trail10', 'partial', {'t1': 0.15, 't2': 0.30, 'trail_pct': 0.10, 'max_hold': 30}),
    ('8. Partial 8/15 + trail5', 'partial', {'t1': 0.08, 't2': 0.15, 'trail_pct': 0.05, 'max_hold': 25}),
]

print(f"\n{'='*95}")
print("VCP EXIT STRATEGY COMPARISON (193 signals, T+1 entry)")
print(f"{'='*95}")
print(f"{'Strategy':<35} {'n':>5} {'WR%':>6} {'PF':>6} {'Ret%':>8} {'aW%':>7} {'aL%':>7} {'Hold':>5} {'MaxFav%':>8} {'+Yrs':>5} {'Exits'}")
print("-" * 120)

for label, mode, params in configs:
    r = simulate_trades(filtered, mode, **params)
    if r['n'] > 0:
        exit_str = ','.join(f"{k}={v}" for k,v in sorted(r['reasons'].items())[:3])
        print(f"  {label:<35} {r['n']:>5} {r['wr']:>5.1f}% {r['pf']:>5.2f} {r['ret']:>+7.2f}% {r['aw']:>+6.2f}% {r['al']:>+6.2f}% {r['hold']:>4.1f}d {r['max_fav']:>+7.2f}% {r['pos_yrs']:>4}/{r['total_yrs']}  {exit_str[:50]}")

print(f"\nTime: {time.time()-t0:.0f}s")
