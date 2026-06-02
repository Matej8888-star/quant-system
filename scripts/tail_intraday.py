"""尾盘策略 — 5分钟K线实盘回测"""
import sys; sys.path.insert(0,r"D:\国金证券QMT交易端\bin.x64")
from xtquant import xtdata
import pickle, time, numpy as np

t0=time.time()
xtdata.connect()

print("Loading stocks...")
with open('quant/cache/kline_all_qmt.pkl','rb') as f: all_data=pickle.load(f)
np.random.seed(42)
sampled=list(all_data.keys())[:500]
qcodes=[]
for c in sampled:
    qcodes.append(f"{c}.SH" if c.startswith(("6","5")) else f"{c}.SZ")

# Build trading day list from daily data
print("Building trading calendar...")
calendar=set()
for code in sampled[:50]:
    df=all_data.get(code)
    if df is None: continue
    df=df.copy(); df['date']=df['date'].astype(str)
    for d in df['date'].values:
        if d>='20260301' and d<='20260602':
            calendar.add(d)
calendar=sorted(calendar)
print(f"Trading days: {len(calendar)} ({calendar[0]}-{calendar[-1]})")

# ── Pattern detection on intraday data ──
def detect_tail_patterns(bars_5m_all_day, prev_close):
    """bars_5m: dict with 'close','open','high','low','volume' arrays for the day.
    Returns list of pattern signals found."""
    if len(bars_5m_all_day['close'])<40: return []

    # Focus on last 6 bars (14:30-15:00)
    closes=bars_5m_all_day['close']
    opens=bars_5m_all_day['open']
    highs=bars_5m_all_day['high']
    lows=bars_5m_all_day['low']
    vols=bars_5m_all_day['volume']
    n=len(closes)

    last6_close=closes[-6:]
    last6_open=opens[-6:]
    last6_high=highs[-6:]
    last6_low=lows[-6:]
    last6_vol=vols[-6:]

    day_high=max(highs[-6:])
    day_low=min(lows[-6:])
    day_vwap=np.average(closes[-6:],weights=vols[-6:]) if sum(vols[-6:])>0 else np.mean(closes[-6:])

    signals=[]

    # M1: 尾盘放量拉升
    # Conditions: last 30min gain>=1.5%, vol>=1.5x prev 30min, price near high
    prev_30min_vol=np.mean(vols[-12:-6]) if n>=12 else np.mean(vols[:-6])
    last_30min_vol=np.mean(last6_vol)
    vol_ratio=last_30min_vol/prev_30min_vol if prev_30min_vol>0 else 1

    tail_gain=(closes[-1]-closes[-7])/closes[-7]*100 if n>=7 else 0
    close_pos=(closes[-1]-day_low)/(day_high-day_low) if day_high>day_low else 0.5

    if tail_gain>=1.0 and vol_ratio>=1.3 and close_pos>=0.7:
        score=min(tail_gain*10,40)+min(vol_ratio*15,30)+close_pos*30
        signals.append({'pattern':'M1_breakout','score':round(score,1),
                       'entry_price':round(float(closes[-1]),3),
                       'detail':f"gain={tail_gain:.1f}% vol={vol_ratio:.1f}x pos={close_pos*100:.0f}%"})

    # M2: 尾盘缩量回踩支撑
    # Conditions: volume shrinking, price near VWAP/dipped-recovered
    if n>=12:
        vol_prev_hour=np.mean(vols[-18:-6]) if n>=18 else np.mean(vols[:-6])
        vol_shrink=last_30min_vol/vol_prev_hour if vol_prev_hour>0 else 1

        near_vwap=abs(closes[-1]-day_vwap)/day_vwap<0.01
        dipped=min(lows[-6:])<opens[-6]*0.99
        recovered=closes[-1]>day_vwap

        if vol_shrink<0.7 and near_vwap and dipped and recovered:
            score=(1-vol_shrink)*50+30
            signals.append({'pattern':'M2_pullback','score':round(score,1),
                           'entry_price':round(float(closes[-1]),3),
                           'detail':f"vol_shrink={vol_shrink:.0%} near_vwap"})

    # M3: 全天强势尾盘横盘
    # Conditions: all day above MA(5min), last 30min tight range
    if n>=40:
        all_day_strong=closes[-1]>np.mean(closes[-40:])
        last30_range=(max(last6_high)-min(last6_low))/closes[-1]*100
        vol_stable=np.std(last6_vol)/np.mean(last6_vol) if np.mean(last6_vol)>0 else 1

        if all_day_strong and last30_range<2.0 and vol_stable<0.5:
            score=(1-last30_range/5)*50+(1-vol_stable)*30+20
            signals.append({'pattern':'M3_strong','score':round(score,1),
                           'entry_price':round(float(closes[-1]),3),
                           'detail':f"range={last30_range:.1f}% vol_stable={vol_stable:.2f}"})

    return signals

# ── Scan all days ──
print("Scanning tail-market patterns...")
all_signals=[]
for di,date_str in enumerate(calendar):
    if di%10==0: print(f"  {di}/{len(calendar)}...")

    for code,qc in zip(sampled,qcodes):
        try:
            # Get 5-min data for this day
            raw=xtdata.get_market_data(['close','open','high','low','volume'],
                [qc],'5m',date_str,date_str,fill_data=True)
            if 'close' not in raw or qc not in raw['close'].index: continue

            bars={k:raw[k].loc[qc].values for k in ['close','open','high','low','volume']}

            # Get prev close
            daily=xtdata.get_market_data(['close'],[qc],'1d','',date_str,count=2,fill_data=True)
            prev_close=None
            if 'close' in daily and qc in daily['close'].index:
                cvals=daily['close'].loc[qc].values
                if len(cvals)>=2: prev_close=float(cvals[-2])
            if prev_close is None: continue

            patterns=detect_tail_patterns(bars,prev_close)
            for p in patterns:
                p['code']=code; p['date']=date_str
                all_signals.append(p)
        except: pass

print(f"\nSignals: {len(all_signals)}")
for p in ['M1','M2','M3']:
    print(f"  {p}: {sum(1 for s in all_signals if s['pattern'].startswith(p))}")

# ── Simulate T+1 exit ──
print("\nExit simulation...")
trades=[]
for sig in all_signals:
    code=sig['code']
    df=all_data.get(code)
    if df is None: continue
    df=df.copy(); df['date']=df['date'].astype(str)

    # Find next trading day
    matches=df[df['date']==sig['date']]
    if matches.empty: continue
    si=matches.index[0]
    if si+1>=len(df): continue

    ep=sig['entry_price']
    # T+1 open exit (尾盘买入，次日开盘卖出)
    exit_px=df['open'].values[si+1]
    pnl=(exit_px-ep)/ep*100

    trades.append({
        'pnl':round(pnl,2),'win':pnl>0,'pattern':sig['pattern'],
        'score':sig['score'],'date':sig['date']
    })

pnls=np.array([t['pnl'] for t in trades])
n=len(pnls); nw=np.sum(pnls>0); wr=nw/n*100
ws=np.sum(pnls[pnls>0]); ls=abs(np.sum(pnls[pnls<=0]))
pf=ws/ls if ls>0 else 0

print(f"\n{'='*50}")
print(f"尾盘策略 5分钟回测 ({len(sampled)}只, {len(calendar)}天)")
print(f"{'='*50}")
print(f"Signals: {n} | WR: {wr:.1f}% | PF: {pf:.2f} | Avg: {np.mean(pnls):+.2f}%")

# Per-pattern
for p in ['M1_breakout','M2_pullback','M3_strong']:
    pt=[t for t in trades if t['pattern']==p]
    if len(pt)<10: continue
    p_pnl=np.array([t['pnl'] for t in pt])
    pn=len(p_pnl); pnw=np.sum(p_pnl>0)
    pws=np.sum(p_pnl[p_pnl>0]); pls=abs(np.sum(p_pnl[p_pnl<=0]))
    ppf=pws/pls if pls>0 else 0
    print(f"  {p}: n={pn} WR={pnw/pn*100:.1f}% PF={ppf:.2f} Avg={np.mean(p_pnl):+.2f}%")

# Score filter
for th in [50,60,70]:
    high=[t for t in trades if t['score']>=th]
    if len(high)<20: continue
    hp=np.array([t['pnl'] for t in high])
    hn=len(hp); hnw=np.sum(hp>0)
    hws=np.sum(hp[hp>0]); hls=abs(np.sum(hp[hp<=0]))
    hpf=hws/hls if hls>0 else 0
    print(f"  Score>={th}: n={hn} WR={hnw/hn*100:.1f}% PF={hpf:.2f} Avg={np.mean(hp):+.2f}%")

print(f"\nTime: {time.time()-t0:.0f}s")
