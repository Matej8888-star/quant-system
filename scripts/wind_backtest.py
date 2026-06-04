"""风口擒龙 — multi-round backtest with full-market data."""
import pickle, time, numpy as np
from collections import defaultdict

t0=time.time()
print("Loading data...")
with open('quant/cache/kline_all_bs.pkl','rb') as f: all_data=pickle.load(f)
with open('quant/cache/stock_meta.pkl','rb') as f: meta=pickle.load(f)

from stock_monitor.strategy.wind_chaser import (
    WindChaserConfig, compute_sector_momentum, compute_sentiment,
    select_stocks_in_sector, generate_signals
)

# Use 2000 stocks, every 3rd day, 2022-2026
np.random.seed(42)
codes=sorted(all_data.keys())
sampled=np.random.choice(codes,min(2000,len(codes)),replace=False)

all_dates=set()
for code in sampled:
    df=all_data[code]
    if len(df)>200:
        all_dates.update(df['date'].astype(str).values)
scan_dates=sorted(d for d in all_dates if d>='20220101')[::3]
print(f"Dates: {len(scan_dates)} | Stocks: {len(sampled)}")

# Build snapshot data once per date
def build_snapshot(date_str):
    snap={}
    for code in sampled:
        df=all_data[code].copy()
        df['date']=df['date'].astype(str)
        mask=df['date']<=date_str
        df=df[mask].tail(100)
        if len(df)>=60: snap[code]=df.reset_index(drop=True)
    return snap

# Round 1: Baseline with default config
cfg=WindChaserConfig()
all_trades=[]

for di,ds in enumerate(scan_dates):
    if di%50==0: print(f"  Scanning {di}/{len(scan_dates)}...")
    snapshot=build_snapshot(ds)
    if len(snapshot)<100: continue

    signals=generate_signals(snapshot,meta,cfg)
    for sig in signals:
        code=sig['code']; ep=sig['entry_price']
        df=all_data.get(code)
        if df is None: continue
        df=df.copy(); df['date']=df['date'].astype(str)
        m=df[df['date']==ds]
        if m.empty: continue
        si=m.index[0]; n=len(df)
        if si+2>=n: continue

        # T+1 open entry
        ei=si+1; entry_px=df['open'].values[ei]
        close=df['close'].values; high=df['high'].values; low=df['low'].values

        # Partial exit: 50%@+5%, 50%@+10%, trail 8%, max 10d
        t1,t2=0.05,0.10; trail=0.08; stop=entry_px*0.95; max_h=10
        highest=entry_px; sold=[False]*2; parts=[]
        for j in range(1,min(max_h+1,n-ei)):
            idx=ei+j
            if high[idx]>highest: highest=high[idx]
            if not sold[0] and high[idx]>=entry_px*(1+t1):
                parts.append(t1*0.5); sold[0]=True
            if not sold[1] and high[idx]>=entry_px*(1+t2):
                parts.append(t2*0.5); sold[1]=True
            if low[idx]<=max(stop,highest*(1-trail)):
                rem=1.0-0.5*sold[0]-0.5*sold[1]
                parts.append((max(stop,highest*(1-trail))-entry_px)/entry_px*rem)
                break
        else:
            last=min(ei+max_h,n-1)
            rem=1.0-0.5*sold[0]-0.5*sold[1]
            parts.append((close[last]-entry_px)/entry_px*rem)
        pnl=sum(parts)*100

        # D1 soft sizing
        ret_d1=(close[ei]-entry_px)/entry_px*100 if ei<n else 0
        sm=1.0+ret_d1/6.0; sm=max(0.3,min(2.0,sm))

        all_trades.append({'pnl':pnl*sm,'win':pnl>0,'sector':sig['sector'],
                          'sentiment':sig.get('sentiment_score',50),'year':ds[:4]})

pnls=np.array([t['pnl'] for t in all_trades])
n=len(pnls); nw=np.sum(pnls>0); wr=nw/n*100
ws=np.sum(pnls[pnls>0]); ls=abs(np.sum(pnls[pnls<=0]))
pf=ws/ls if ls>0 else 0

print(f"\n{'='*55}")
print(f"风口擒龙 — Baseline")
print(f"{'='*55}")
print(f"Trades: {n} ({n/4.5:.0f}/yr) | WR: {wr:.1f}% | PF: {pf:.2f} | Avg: {np.mean(pnls):+.2f}%")

# Round 2: Per-sector performance
print("\nPer sector:")
sector_pnls=defaultdict(list)
for t in all_trades:
    sector_pnls[t['sector']].append(t['pnl'])
for sec in sorted(sector_pnls,key=lambda x: np.mean(sector_pnls[x]),reverse=True):
    sp=np.array(sector_pnls[sec])
    if len(sp)<10: continue
    sws=np.sum(sp[sp>0]); sls=abs(np.sum(sp[sp<=0]))
    print(f"  {sec}: n={len(sp)} WR={np.sum(sp>0)/len(sp)*100:.0f}% PF={sws/sls:.2f} Avg={np.mean(sp):+.2f}%")

# Round 3: Parameter optimization
print("\n--- Param grid ---")
best_pf=0; best_params=None
for top_n in [2,3,5]:
    for lookback in [3,5,10]:
        for pullback_range in [0.02,0.03,0.05]:
            for vol_contr in [0.6,0.7,0.8]:
                cfg=WindChaserConfig(top_sectors=top_n,sector_lookback=lookback,
                    ma_pullback_range=pullback_range,vol_contraction=vol_contr)
                trades=[]
                for ds in scan_dates:
                    snap=build_snapshot(ds)
                    if len(snap)<100: continue
                    sigs=generate_signals(snap,meta,cfg)
                    for sig in sigs:
                        code=sig['code']; ep=sig['entry_price']
                        df=all_data.get(code)
                        if df is None: continue
                        df=df.copy(); df['date']=df['date'].astype(str)
                        m=df[df['date']==ds]
                        if m.empty: continue
                        si=m.index[0]; n=len(df)
                        if si+2>=n: continue
                        ei=si+1; entry_px=df['open'].values[ei]
                        if entry_px<=0: continue
                        pnl=(df['close'].values[min(ei+5,n-1)]-entry_px)/entry_px*100
                        trades.append(pnl)
                if len(trades)<30: continue
                p=np.array(trades); nw=np.sum(p>0); wr=nw/len(p)*100
                ws=np.sum(p[p>0]); ls=abs(np.sum(p[p<=0]))
                pf=ws/ls if ls>0 else 0
                if pf>best_pf:
                    best_pf=pf; best_params=(top_n,lookback,pullback_range,vol_contr,len(p),wr,pf,np.mean(p))

print(f"Best: sectors={best_params[0]} lookback={best_params[1]} pullback={best_params[2]*100:.0f}% vol<{best_params[3]*100:.0f}%")
print(f"  n={best_params[4]} WR={best_params[5]:.1f}% PF={best_params[6]:.2f} Avg={best_params[7]:+.2f}%")

# Round 4: Yearly with best params
best_cfg=WindChaserConfig(top_sectors=best_params[0],sector_lookback=best_params[1],
    ma_pullback_range=best_params[2],vol_contraction=best_params[3])
best_trades=[]
for ds in scan_dates:
    snap=build_snapshot(ds)
    if len(snap)<100: continue
    sigs=generate_signals(snap,meta,best_cfg)
    for sig in sigs:
        code=sig['code']; ep=sig['entry_price']
        df=all_data.get(code)
        if df is None: continue
        df=df.copy(); df['date']=df['date'].astype(str)
        m=df[df['date']==ds]
        if m.empty: continue
        si=m.index[0]; n=len(df)
        if si+2>=n: continue
        ei=si+1; entry_px=df['open'].values[ei]
        if entry_px<=0: continue
        close=df['close'].values; high=df['high'].values; low=df['low'].values
        t1,t2=0.05,0.10; trail=0.08; stop=entry_px*0.95; max_h=10
        highest=entry_px; sold=[False]*2; parts=[]
        for j in range(1,min(max_h+1,n-ei)):
            idx=ei+j
            if high[idx]>highest: highest=high[idx]
            if not sold[0] and high[idx]>=entry_px*(1+t1):
                parts.append(t1*0.5); sold[0]=True
            if not sold[1] and high[idx]>=entry_px*(1+t2):
                parts.append(t2*0.5); sold[1]=True
            if low[idx]<=max(stop,highest*(1-trail)):
                rem=1.0-0.5*sold[0]-0.5*sold[1]
                parts.append((max(stop,highest*(1-trail))-entry_px)/entry_px*rem)
                break
        else:
            last=min(ei+max_h,n-1)
            rem=1.0-0.5*sold[0]-0.5*sold[1]
            parts.append((close[last]-entry_px)/entry_px*rem)
        pnl=sum(parts)*100
        ret_d1=(close[ei]-entry_px)/entry_px*100 if ei<n else 0
        sm=1.0+ret_d1/6.0; sm=max(0.3,min(2.0,sm))
        best_trades.append({'pnl':pnl*sm,'win':pnl>0,'year':ds[:4]})

yearly=defaultdict(lambda: {'n':0,'wins':0,'pnl':0})
for t in best_trades:
    yr=t['year']; yearly[yr]['n']+=1
    if t['win']: yearly[yr]['wins']+=1
    yearly[yr]['pnl']+=t['pnl']

print(f"\nYearly (best config):")
for yr in sorted(yearly):
    y=yearly[yr]
    wr=y['wins']/y['n']*100 if y['n']>0 else 0
    avg=y['pnl']/y['n'] if y['n']>0 else 0
    print(f"  {yr}: n={y['n']:>4} WR={wr:>5.1f}% Avg={avg:>+.2f}% Total={y['pnl']:>+.1f}%")

total_n=sum(y['n'] for y in yearly.values())
total_w=sum(y['wins'] for y in yearly.values())
total_pnl=sum(y['pnl'] for y in yearly.values())
print(f"  TOTAL: n={total_n} WR={total_w/total_n*100:.1f}% PF=... Avg={total_pnl/total_n:+.2f}%")

print(f"\nTime: {time.time()-t0:.0f}s")
