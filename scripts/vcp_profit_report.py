"""VCP profitability report with realistic position sizing."""
import pickle, numpy as np

with open('quant/cache/kline_all_bs.pkl', 'rb') as f: all_data = pickle.load(f)
with open('quant/cache/stock_meta.pkl', 'rb') as f: meta = pickle.load(f)
from stock_monitor.strategy.vcp import detect_vcp, VCPConfig

cfg = VCPConfig()
signals = []
for code, df in all_data.items():
    if len(df) < 150: continue
    df = df.copy(); df['date'] = df['date'].astype(str)
    mask = (df['date']>='20200101') & (df['date']<='20260501')
    df = df[mask].reset_index(drop=True)
    if len(df) < 150: continue
    m = meta.get(code, {}); fv = m.get('float_volume', 0)
    for i in range(150, len(df), 10):
        sub = df.iloc[:i+1]
        try:
            r = detect_vcp(sub, cfg)
            if r and r['score']>=30:
                r['code']=code; r['date']=str(df['date'].iloc[i])
                r['market_cap']=float(r['entry_price']*fv/1e8) if fv>0 else 0
                signals.append(r)
        except: pass

base = [s for s in signals if s['contractions']>=2 and s['cup_drop']>=20 and
        s['vol_decline']>=25 and s['market_cap']>=20 and s['market_cap']<=500]

trades = []
for sig in base:
    code = sig['code']; df = all_data.get(code)
    if df is None: continue
    df = df.copy(); df['date'] = df['date'].astype(str)
    matches = df[df['date'] == sig['date']]
    if matches.empty: continue
    si = matches.index[0]; n = len(df)
    if si >= n-3: continue
    close=df['close'].values; high=df['high'].values
    low=df['low'].values; open_p=df['open'].values
    ei, ep = si+1, open_p[si+1]
    if ep <= 0: continue
    hist = df.iloc[max(0,si-20):si+1]
    if len(hist)>=14:
        h=hist['high'].values; l=hist['low'].values; c=hist['close'].values
        tr=[max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) for i in range(1,len(h))]
        stop = max(ep-np.mean(tr[-14:])*2.5, ep*0.92)
    else: stop = ep*0.92
    t1,t2=0.08,0.25; targets=[(t1,1/3),(t2,1/3)]
    highest=ep; sold=[False]*2; parts=[]
    for j in range(1,min(36,n-ei)):
        idx=ei+j
        if high[idx]>highest: highest=high[idx]
        for ti in range(2):
            if not sold[ti] and high[idx]>=ep*(1+targets[ti][0]):
                parts.append(targets[ti][0]*targets[ti][1]); sold[ti]=True
        if low[idx]<=max(stop,highest*(1-0.15)):
            rem=1.0-sum(targets[i][1] for i in range(2) if sold[i])
            parts.append((max(stop,highest*(1-0.15))-ep)/ep*rem)
            trades.append(sum(parts)); break
    else:
        last=min(ei+35,n-1)
        rem=1.0-sum(targets[i][1] for i in range(2) if sold[i])
        parts.append((close[last]-ep)/ep*rem)
        trades.append(sum(parts))

pnls = np.array(trades)
capital = 100000; pos_pct = 0.25
print("VCP System: 100k capital, 25% per trade, max 3 concurrent")
print("=" * 55)
yearly = {}
for i, sig in enumerate(base):
    yr = sig['date'][:4]
    yearly.setdefault(yr, []).append(trades[i])

cum = 1.0
for yr in sorted(yearly):
    ts = yearly[yr]
    port_ret = sum(ts) * pos_pct * 0.7
    cum *= (1 + port_ret)
    print(f" {yr}: {len(ts):>3d} trades  avg={np.mean(ts)*100:+.2f}%  port={port_ret*100:+.1f}%  cap={capital*cum:>10,.0f}")

final = capital * cum
print("-" * 45)
print(f" TOTAL: {len(trades)} trades  cumulative={cum*100-100:+.1f}%  final={final:,.0f}")
print(f" Annualized: {((final/capital)**(1/6.5)-1)*100:+.1f}%")
print(f" PF: {np.sum(pnls[pnls>0])/abs(np.sum(pnls[pnls<=0])):.2f}")
print(f" Max DD: {np.min(np.cumsum(pnls/100*pos_pct))*100:.1f}%")
