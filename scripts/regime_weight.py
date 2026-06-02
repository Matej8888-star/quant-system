"""Regime-weighted position sizing — bull favor Dragon, bear favor VCP."""
import pickle, time, numpy as np, pandas as pd
t0=time.time()
print("Loading...")
with open('quant/cache/kline_all_bs.pkl','rb') as f: all_data=pickle.load(f)
with open('quant/cache/stock_meta.pkl','rb') as f: meta=pickle.load(f)
from stock_monitor.strategy.vcp import detect_vcp, VCPConfig
from stock_monitor.strategy.retreat import detect_retreat_signal, RetreatConfig

cfg_v=VCPConfig(); cfg_r=RetreatConfig()
vcp_sigs=[]; ret_sigs=[]

for code,df in all_data.items():
    if len(df)<150: continue
    df=df.copy(); df['date']=df['date'].astype(str)
    mask=(df['date']>='20200101')&(df['date']<='20260501')
    df=df[mask].reset_index(drop=True)
    if len(df)<150: continue
    m=meta.get(code,{}); fv=m.get('float_volume',0)
    for i in range(150,len(df),15):
        sub=df.iloc[:i+1]
        try:
            r=detect_vcp(sub,cfg_v)
            if r and r['score']>=30 and r['contractions']>=1 and r['cup_drop']>=15 and r['vol_decline']>=15:
                ep=r['entry_price']; mcap=float(ep*fv/1e8) if fv>0 else 0
                if mcap>=10: vcp_sigs.append({'code':code,'date':str(df['date'].iloc[i]),'entry':ep,'score':r['score']})
        except: pass
        try:
            r2=detect_retreat_signal(sub,cfg_r)
            if r2 and r2['score']>=cfg_r.min_score_filter:
                mcap=float(sub['close'].values[-1]*fv/1e8) if fv>0 else 0
                pb=r2.get('pullback',{})
                if mcap>=10: ret_sigs.append({'code':code,'date':str(df['date'].iloc[i]),'entry':pb.get('entry_price',0),'score':r2['score']})
        except: pass

# Dedup retreat
ret_sigs.sort(key=lambda x: (x['code'],x.get('limit_up_date',x['date'])))
ret_uniq=[]; seen=set()
for s in ret_sigs:
    key=(s['code'],s.get('limit_up_date',s['date']))
    if key not in seen: seen.add(key); ret_uniq.append(s)

# Simulators
def sim_trade(sig,df,targets,trail,max_h):
    si=None
    for i in range(len(df)):
        if df['date'].astype(str).values[i]==sig['date']: si=i; break
    if si is None or si+2>=len(df): return None
    close=df['close'].values; high=df['high'].values; low=df['low'].values; open_p=df['open'].values
    ei,ep=si+1,open_p[si+1]
    if ep<=0: return None
    ret_d1=(close[ei]-ep)/ep*100 if ei<len(df) else 0
    sm=1.0+ret_d1/6.0; sm=max(0.3,min(2.0,sm))
    hist=df.iloc[max(0,si-20):si+1]
    if len(hist)>=14:
        h=hist['high'].values; l=hist['low'].values; c=hist['close'].values
        tr=[max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) for i in range(1,len(h))]
        stop_px=max(ep-np.mean(tr[-14:])*2.5,ep*0.92)
    else: stop_px=ep*0.92
    highest=ep; sold=[False]*len(targets); parts=[]
    for j in range(1,min(max_h,len(df)-ei)):
        idx=ei+j
        if high[idx]>highest: highest=high[idx]
        for ti in range(len(targets)):
            if not sold[ti] and high[idx]>=ep*(1+targets[ti][0]):
                parts.append(targets[ti][0]*targets[ti][1]); sold[ti]=True
        if low[idx]<=max(stop_px,highest*(1-trail)):
            rem=1.0-sum(targets[i][1] for i in range(len(targets)) if sold[i])
            parts.append((max(stop_px,highest*(1-trail))-ep)/ep*rem)
            break
    else:
        last=min(ei+max_h-1,len(df)-1)
        rem=1.0-sum(targets[i][1] for i in range(len(targets)) if sold[i])
        parts.append((close[last]-ep)/ep*rem)
    return sum(parts)*sm*100

# Market regime
sh_idx=pd.read_pickle('quant/cache/sh_index.pkl')
sh_idx=sh_idx.sort_values('date')
ci=sh_idx['close'].values; di=sh_idx['date'].values
ma60=np.full(len(ci),np.nan)
for i in range(59,len(ci)): ma60[i]=np.mean(ci[i-59:i+1])

def regime(date_str):
    idx=np.searchsorted(di,date_str)
    for o in [0,-1,1,-2]:
        oi=idx+o
        if 0<=oi<len(ci) and str(di[oi])==date_str: idx=oi; break
    if idx<60 or np.isnan(ma60[idx]): return 'unknown'
    return 'bull' if ci[idx]>ma60[idx] else 'bear'

# Simulate all
all_trades=[]
for sig in ret_uniq:
    df=all_data.get(sig['code'])
    if df is None: continue
    pnl=sim_trade(sig,df,[(0.05,0.5),(0.12,0.5)],0.12,11)
    if pnl is not None:
        all_trades.append({'s':'Dragon','pnl':pnl,'reg':regime(sig['date']),'yr':sig['date'][:4]})

for sig in vcp_sigs:
    df=all_data.get(sig['code'])
    if df is None: continue
    pnl=sim_trade(sig,df,[(0.08,1/3),(0.25,1/3)],0.15,36)
    if pnl is not None:
        all_trades.append({'s':'VCP','pnl':pnl,'reg':regime(sig['date']),'yr':sig['date'][:4]})

print(f"Dragon: {sum(1 for t in all_trades if t['s']=='Dragon')} | VCP: {sum(1 for t in all_trades if t['s']=='VCP')}")

# Equal weight vs regime-weighted (normalized to same total exposure)
eq=[t['pnl'] for t in all_trades]
rw=[]
for t in all_trades:
    if t['s']=='Dragon':
        w=1.3 if t['reg']=='bull' else 0.7 if t['reg']=='bear' else 1.0
    else:
        w=0.7 if t['reg']=='bull' else 1.3 if t['reg']=='bear' else 1.0
    rw.append(t['pnl']*w)

def stats(pnls):
    p=np.array(pnls); n=len(p); nw=np.sum(p>0)
    return n,nw/n*100,np.sum(p[p>0])/abs(np.sum(p[p<=0])) if np.sum(p[p<=0])!=0 else 0,np.mean(p),np.sum(p)

en,ewr,epf,eavg,etot=stats(eq)
wn,wwr,wpf,wavg,wtot=stats(rw)

print(f"\n{'='*50}")
print(f"Regime-weighted vs Equal-weight")
print(f"{'='*50}")
print(f"{'':<20} {'n':>5} {'WR%':>6} {'PF':>6} {'Avg%':>8} {'Total%':>8}")
print(f"  Equal           {en:>5} {ewr:>5.1f}% {epf:>5.2f} {eavg:>+7.2f}% {etot:>+7.2f}%")
print(f"  Regime-weighted {wn:>5} {wwr:>5.1f}% {wpf:>5.2f} {wavg:>+7.2f}% {wtot:>+7.2f}%")

# Per-strategy regime analysis
for s in ['Dragon','VCP']:
    st=[t for t in all_trades if t['s']==s]
    for r in ['bull','bear']:
        rt=[t for t in st if t['reg']==r]
        if len(rt)<5: continue
        pnls=[t['pnl'] for t in rt]
        n=nw=0; n=len(pnls); nw=np.sum(np.array(pnls)>0)
        print(f"  {s} in {r}: n={n} WR={nw/n*100:.0f}% Avg={np.mean(pnls):+.2f}%")

print(f"\nTime: {time.time()-t0:.0f}s")
