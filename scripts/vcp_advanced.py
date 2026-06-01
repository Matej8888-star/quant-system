"""VCP advanced optimization: position sizing, quality tiering, volume confirmation."""
import pickle, time, numpy as np, pandas as pd

t0 = time.time()
print("Loading...")
with open('quant/cache/kline_all_bs.pkl', 'rb') as f: all_data = pickle.load(f)
with open('quant/cache/stock_meta.pkl', 'rb') as f: meta = pickle.load(f)
sh_idx = pd.read_pickle('quant/cache/sh_index.pkl')
sh_idx = sh_idx.sort_values('date')
ci = sh_idx['close'].values; di = sh_idx['date'].values
ma60 = np.full(len(ci), np.nan)
for i in range(59, len(ci)): ma60[i] = np.mean(ci[i-59:i+1])
# Regime
regime = {}
for i in range(60, len(ci)):
    d = str(di[i])
    if not np.isnan(ma60[i]):
        if ci[i] > ma60[i]: regime[d] = 'bull'
        elif ci[i] < ma60[i]: regime[d] = 'bear'
        else: regime[d] = 'sideways'

from stock_monitor.strategy.vcp import detect_vcp, VCPConfig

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
                r['regime'] = regime.get(r['date'], 'sideways')
                r['sector'] = m.get('sector', 'other')
                signals.append(r)
        except: pass

base = [s for s in signals if s['contractions']>=2 and s['cup_drop']>=20 and
        s['vol_decline']>=25 and s['market_cap']>=20 and s['market_cap']<=500]
print(f"Base signals: {len(base)}")

# ── Simulate with various advanced features ──
def simulate_advanced(signals, pos_mode='equal', vol_confirm=False, tier_pos=False, trail_pct=0.15):
    """pos_mode: 'equal', 'regime', 'atr'
       vol_confirm: require entry day vol > prev day vol * 1.2
       tier_pos: use VCP score to scale position (higher score = larger)"""
    trades = []
    skipped_vol = 0

    for sig in signals:
        code = sig['code']
        df = all_data.get(code)
        if df is None: continue
        df = df.copy(); df['date'] = df['date'].astype(str)
        matches = df[df['date'] == sig['date']]
        if matches.empty: continue
        si = matches.index[0]; n = len(df)
        if si >= n-3: continue

        close = df['close'].values; high = df['high'].values
        low = df['low'].values; open_p = df['open'].values; volume = df['volume'].values

        # T+1 entry
        if si+1 >= n: continue
        ei, ep = si+1, open_p[si+1]
        if ep <= 0: continue

        # Volume confirmation on entry day
        if vol_confirm:
            if si+1 < n and volume[si] > 0:
                entry_vol_ratio = volume[si+1] / volume[si]
                if entry_vol_ratio < 0.8:  # Volume too low vs signal day
                    skipped_vol += 1; continue

        # Position size
        if pos_mode == 'regime':
            reg = sig.get('regime', 'sideways')
            pos_frac = 0.4 if reg == 'bear' else (0.3 if reg == 'sideways' else 0.2)
        elif pos_mode == 'atr':
            hist = df.iloc[max(0,si-20):si+1]
            if len(hist) >= 14:
                h=hist['high'].values; l=hist['low'].values; c=hist['close'].values
                tr=[max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) for i in range(1,len(h))]
                atr_pct = np.mean(tr[-14:]) / ep
                pos_frac = min(0.5, max(0.15, 0.03 / max(atr_pct, 0.005)))
            else:
                pos_frac = 0.25
        elif tier_pos:
            sc = sig.get('score', 40)
            if sc >= 60: pos_frac = 0.40
            elif sc >= 50: pos_frac = 0.30
            elif sc >= 40: pos_frac = 0.20
            else: pos_frac = 0.15
        else:
            pos_frac = 0.25  # equal weight

        # ATR stop
        hist = df.iloc[max(0,si-20):si+1]
        if len(hist) >= 14:
            h=hist['high'].values; l=hist['low'].values; c=hist['close'].values
            tr=[max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) for i in range(1,len(h))]
            atr = np.mean(tr[-14:])
            stop = max(ep-atr*2.5, ep*0.92)
        else:
            stop = ep*0.92

        # Partial exit: 1/3 at +8%, 1/3 at +25%, 1/3 trail
        t1, t2 = 0.08, 0.25
        targets = [(t1, 1/3), (t2, 1/3)]
        highest = ep; sold = [False]*2; parts = []

        for j in range(1, min(36, n-ei)):
            idx = ei + j
            if high[idx] > highest: highest = high[idx]
            for ti, (tgt, frac) in enumerate(targets):
                if not sold[ti] and high[idx] >= ep*(1+tgt):
                    parts.append(tgt*frac*pos_frac); sold[ti] = True
            trail_stop = highest * (1 - trail_pct)
            if low[idx] <= max(stop, trail_stop):
                rem = 1.0 - sum(targets[i][1] for i in range(2) if sold[i])
                parts.append((max(stop,trail_stop)-ep)/ep*rem*pos_frac)
                total_pnl = sum(parts)
                trades.append(total_pnl * 100 / pos_frac)  # Normalize to full position
                break
        else:
            last = min(ei+35, n-1)
            rem = 1.0 - sum(targets[i][1] for i in range(2) if sold[i])
            parts.append((close[last]-ep)/ep*rem*pos_frac)
            total_pnl = sum(parts)
            trades.append(total_pnl * 100 / pos_frac)

    pnls = np.array(trades)
    n = len(pnls); nw = np.sum(pnls>0)
    wr = nw/n*100 if n>0 else 0
    aw = np.mean(pnls[pnls>0]) if nw>0 else 0
    al = abs(np.mean(pnls[pnls<=0])) if n-nw>0 else 0
    ws = np.sum(pnls[pnls>0]); ls = abs(np.sum(pnls[pnls<=0]))
    pf = ws/ls if ls>0 else 0
    return {'n':n, 'wr':round(wr,1), 'aw':round(aw,2), 'al':round(al,2),
            'pf':round(pf,2), 'ret':round(np.sum(pnls),2), 'ev':round(np.mean(pnls),2),
            'skipped_vol': skipped_vol}

# ── Test ──
configs = [
    ('Equal weight (baseline)', 'equal', False, False),
    ('Regime-weighted', 'regime', False, False),
    ('ATR-weighted', 'atr', False, False),
    ('Tier by VCP score', 'tier_pos', False, True),
    ('Vol confirm + Equal', 'equal', True, False),
    ('Vol confirm + Regime', 'regime', True, False),
    ('Vol confirm + Tier', 'tier_pos', True, True),
    ('Regime + Vol confirm', 'regime', True, False),
]

print(f"\n{'='*85}")
print("VCP ADVANCED OPTIMIZATION")
print(f"{'='*85}")
print(f"{'Strategy':<35} {'n':>5} {'Skip':>5} {'WR%':>6} {'PF':>6} {'Ret%':>8} {'aW%':>6} {'aL%':>6} {'EV':>7}")
print("-"*85)
for label, pos, vol, tier in configs:
    r = simulate_advanced(base, pos_mode=pos, vol_confirm=vol, tier_pos=tier)
    print(f"  {label:<35} {r['n']:>5} {r['skipped_vol']:>5} {r['wr']:>5.1f}% {r['pf']:>5.2f} {r['ret']:>+7.2f}% {r['aw']:>+5.2f}% {r['al']:>+5.2f}% {r['ev']:>+6.2f}%")

print(f"\nTime: {time.time()-t0:.0f}s")
