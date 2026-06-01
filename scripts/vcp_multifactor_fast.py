"""VCP multi-factor — fast version, no sector momentum."""
import pickle, time, numpy as np, pandas as pd
t0=time.time()
print("Loading...")
with open('quant/cache/kline_all_bs.pkl','rb') as f: all_data=pickle.load(f)
with open('quant/cache/stock_meta.pkl','rb') as f: meta=pickle.load(f)
from stock_monitor.strategy.vcp import detect_vcp, VCPConfig

cfg=VCPConfig()
signals=[]
for code,df in all_data.items():
    if len(df)<150: continue
    df=df.copy(); df['date']=df['date'].astype(str)
    mask=(df['date']>='20200101')&(df['date']<='20260501')
    df=df[mask].reset_index(drop=True)
    if len(df)<150: continue
    m=meta.get(code,{}); fv=m.get('float_volume',0)
    for i in range(150,len(df),10):
        sub=df.iloc[:i+1]
        try:
            r=detect_vcp(sub,cfg)
            if r and r['score']>=30:
                r['code']=code; r['date']=str(df['date'].iloc[i])
                r['market_cap']=float(r['entry_price']*fv/1e8) if fv>0 else 0
                signals.append(r)
        except: pass

base=[s for s in signals if s['contractions']>=2 and s['cup_drop']>=20 and s['vol_decline']>=25 and s['market_cap']>=20 and s['market_cap']<=500]
print(f"Strict VCP: {len(base)} signals")

def extract_features(sig_list):
    feats=[]
    for sig in sig_list:
        code=sig['code']; df=all_data.get(code)
        if df is None: continue
        df=df.copy(); df['date']=df['date'].astype(str)
        matches=df[df['date']==sig['date']]
        if matches.empty: continue
        si=matches.index[0]; n=len(df)
        if si>=n-3: continue
        close=df['close'].values; high=df['high'].values
        low=df['low'].values; open_p=df['open'].values; volume=df['volume'].values
        ei,ep=si+1,open_p[si+1]
        if ep<=0: continue

        ret_d1=(close[ei]-ep)/ep*100
        vol_d1_ratio=volume[ei]/volume[si] if volume[si]>0 else 1.0
        intraday_d1=(high[ei]-low[ei])/ep*100
        cp_d1=(close[ei]-low[ei])/(high[ei]-low[ei]+1e-8)
        gap_d1=(open_p[ei]-close[ei-1])/close[ei-1]*100 if ei>0 and close[ei-1]>0 else 0

        ma5=np.mean(close[max(0,si-4):si+1])
        ma20=np.mean(close[max(0,si-19):si+1])
        above_ma20=(close[si]-ma20)/ma20*100

        vol_5d=np.mean(volume[max(0,si-4):si+1])
        vol_20d=np.mean(volume[max(0,si-19):si+1])
        vol_trend=vol_5d/vol_20d if vol_20d>0 else 1.0

        t1,t2=0.08,0.25; targets=[(t1,1/3),(t2,1/3)]
        hist=df.iloc[max(0,si-20):si+1]
        if len(hist)>=14:
            h=hist['high'].values; l=hist['low'].values; c=hist['close'].values
            tr=[max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) for i in range(1,len(h))]
            stop_px=max(ep-np.mean(tr[-14:])*2.5,ep*0.92)
        else: stop_px=ep*0.92
        highest=ep; sold=[False]*2; parts=[]
        for j in range(1,min(36,n-ei)):
            idx=ei+j
            if high[idx]>highest: highest=high[idx]
            for ti in range(2):
                if not sold[ti] and high[idx]>=ep*(1+targets[ti][0]):
                    parts.append(targets[ti][0]*targets[ti][1]); sold[ti]=True
            if low[idx]<=max(stop_px,highest*(1-0.15)):
                rem=1.0-sum(targets[i][1] for i in range(2) if sold[i])
                parts.append((max(stop_px,highest*(1-0.15))-ep)/ep*rem)
                break
        else:
            last=min(ei+35,n-1)
            rem=1.0-sum(targets[i][1] for i in range(2) if sold[i])
            parts.append((close[last]-ep)/ep*rem)
        pnl=sum(parts)*100

        feats.append({
            'ret_d1':round(ret_d1,2),'vol_d1_ratio':round(vol_d1_ratio,2),
            'intraday_d1':round(intraday_d1,2),'cp_d1':round(cp_d1,2),
            'gap_d1':round(gap_d1,2),'above_ma20':round(above_ma20,2),
            'vol_trend':round(vol_trend,2),
            'vcp_score':sig['score'],'contractions':sig['contractions'],
            'vol_decline':sig['vol_decline'],'cup_drop':sig['cup_drop'],
            'pnl':round(pnl,2),'is_win':pnl>0,'is_big_win':pnl>10,
        })
    return pd.DataFrame(feats)

# Strict VCP features
df=extract_features(base)
bw=df['is_win'].mean()*100
print(f"Baseline: WR={bw:.1f}% PF={df[df['is_win']]['pnl'].sum()/abs(df[~df['is_win']]['pnl'].sum()):.2f}")

# Relaxed VCP
relaxed=[s for s in signals if s['contractions']>=1 and s['cup_drop']>=15 and s['vol_decline']>=15 and s['market_cap']>=10]
print(f"Relaxed VCP: {len(relaxed)} signals")
rdf=extract_features(relaxed)

# ---- Single factor analysis ----
print(f"\n{'='*60}")
print("SINGLE FACTOR IMPACT")
print(f"{'='*60}")
print(f"{'Filter':<30} {'Pass':>5} {'WR%':>6} {'PF':>6} {'Avg%':>8}")
print("-"*55)
for label,mask in [
    ('D1 ret > 0', df['ret_d1']>0), ('D1 ret > 1%', df['ret_d1']>1),
    ('D1 vol > 0.8x', df['vol_d1_ratio']>0.8), ('D1 vol > 1.0x', df['vol_d1_ratio']>1.0),
    ('D1 close pos > 0.5', df['cp_d1']>0.5), ('D1 close pos > 0.7', df['cp_d1']>0.7),
    ('D1 intraday < 4%', df['intraday_d1']<4), ('D1 gap > -1%', df['gap_d1']>-1),
    ('Above MA20', df['above_ma20']>0), ('Vol trend > 1.0', df['vol_trend']>1.0),
    ('VCP score >= 50', df['vcp_score']>=50), ('VCP score >= 60', df['vcp_score']>=60),
    ('Contractions >= 3', df['contractions']>=3), ('Vol decline >= 35%', df['vol_decline']>=35),
]:
    sub=df[mask]
    if len(sub)<10: continue
    wr=sub['is_win'].mean()*100
    pf=sub[sub['is_win']]['pnl'].sum()/abs(sub[~sub['is_win']]['pnl'].sum()) if (~sub['is_win']).sum()>0 else 0
    print(f"{label:<30} {len(sub):>5} {wr:>5.1f}% {pf:>5.2f} {sub['pnl'].mean():>+7.2f}%")

# ---- Best combinations ----
print(f"\n{'='*60}")
print("BEST COMBINATIONS")
print(f"{'='*60}")
print(f"{'Combo':<50} {'n':>5} {'WR%':>6} {'PF':>6} {'Avg%':>8}")
print("-"*75)
combos = [
    ('D1 ret>0 + Vol>0.8', (df['ret_d1']>0)&(df['vol_d1_ratio']>0.8)),
    ('D1 ret>0 + Close>0.5', (df['ret_d1']>0)&(df['cp_d1']>0.5)),
    ('D1 ret>0 + Vol>0.8 + Close>0.5', (df['ret_d1']>0)&(df['vol_d1_ratio']>0.8)&(df['cp_d1']>0.5)),
    ('ret>0.5 + Vol>1.0 + Close>0.7', (df['ret_d1']>0.5)&(df['vol_d1_ratio']>1.0)&(df['cp_d1']>0.7)),
    ('ret>0 + Vol>0.8 + Close>0.5 + VCP>=50', (df['ret_d1']>0)&(df['vol_d1_ratio']>0.8)&(df['cp_d1']>0.5)&(df['vcp_score']>=50)),
    ('ALL: ret>0.5 + Vol>1 + Close>0.7 + VCP>=50 + MA>0', (df['ret_d1']>0.5)&(df['vol_d1_ratio']>1.0)&(df['cp_d1']>0.7)&(df['vcp_score']>=50)&(df['above_ma20']>0)),
]
for label,mask in combos:
    sub=df[mask]
    if len(sub)<10: continue
    wr=sub['is_win'].mean()*100
    pf=sub[sub['is_win']]['pnl'].sum()/abs(sub[~sub['is_win']]['pnl'].sum()) if (~sub['is_win']).sum()>0 else 0
    print(f"{label:<50} {len(sub):>5} {wr:>5.1f}% {pf:>5.2f} {sub['pnl'].mean():>+7.2f}%")

# ---- Expansion ----
print(f"\n{'='*60}")
print("SIGNAL EXPANSION: Relaxed VCP + D1 Confirmation")
print(f"{'='*60}")
print(f"{'Scenario':<45} {'n':>5} {'WR%':>6} {'PF':>6} {'Avg%':>8} {'/yr':>5}")
print("-"*70)
for label,mask in [
    ('R1: Relaxed only', slice(None)),
    ('R2: + D1 ret>0', rdf['ret_d1']>0),
    ('R3: + D1 ret>0 + Vol>0.8', (rdf['ret_d1']>0)&(rdf['vol_d1_ratio']>0.8)),
    ('R4: + D1 ret>0 + Vol>0.8 + Close>0.5', (rdf['ret_d1']>0)&(rdf['vol_d1_ratio']>0.8)&(rdf['cp_d1']>0.5)),
]:
    sub=rdf[mask] if not isinstance(mask,slice) else rdf
    if len(sub)<10: continue
    wr=sub['is_win'].mean()*100
    pf=sub[sub['is_win']]['pnl'].sum()/abs(sub[~sub['is_win']]['pnl'].sum()) if (~sub['is_win']).sum()>0 else 0
    print(f"{label:<45} {len(sub):>5} {wr:>5.1f}% {pf:>5.2f} {sub['pnl'].mean():>+7.2f}% {len(sub)/6:>5.0f}")

# ---- FINAL ----
orig_best=df[(df['ret_d1']>0)&(df['vol_d1_ratio']>0.8)&(df['cp_d1']>0.5)]
exp_best=rdf[(rdf['ret_d1']>0)&(rdf['vol_d1_ratio']>0.8)&(rdf['cp_d1']>0.5)]

print(f"\n{'='*60}")
print("FINAL SYSTEM COMPARISON")
print(f"{'='*60}")
print(f"{'System':<40} {'n':>5} {'WR%':>6} {'PF':>6} {'Avg%':>8} {'/yr':>5} {'BigW%':>6}")
print("-"*75)
for label,sub in [('1. Original strict VCP', df), ('2. + D1 confirmation', orig_best), ('3. Relaxed + D1 confirm', exp_best)]:
    wr=sub['is_win'].mean()*100
    pf=sub[sub['is_win']]['pnl'].sum()/abs(sub[~sub['is_win']]['pnl'].sum()) if (~sub['is_win']).sum()>0 else 0
    print(f"{label:<40} {len(sub):>5} {wr:>5.1f}% {pf:>5.2f} {sub['pnl'].mean():>+7.2f}% {len(sub)/6:>5.0f} {sub['is_big_win'].mean()*100:>5.1f}%")
print(f"\nTime: {time.time()-t0:.0f}s")
