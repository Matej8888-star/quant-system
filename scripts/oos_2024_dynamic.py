"""OOS 2024 backtest with v2.0-dynamic-stable."""
import os, json, numpy as np, pandas as pd
from src.data_layer.api import DataAPI
from src.strategies.registry import StrategyRegistry
from src.strategies.aggregator import SignalAggregator
from src.risk_control.stoploss import StopLossTakeProfit

START, END = '20240101', '20241231'
CAPITAL, COMM, STAMP = 1_000_000.0, 0.00025, 0.001

SENTIMENT_CONFIG = {
    'deep_freeze': {'total_cap': 0.10, 'single_cap': 0.08, 'min_score': 75},
    'freezing': {'total_cap': 0.15, 'single_cap': 0.10, 'min_score': 65},
    'cautious': {'total_cap': 0.35, 'single_cap': 0.12, 'min_score': 55},
    'normal': {'total_cap': 0.65, 'single_cap': 0.18, 'min_score': 50},
    'hot': {'total_cap': 0.90, 'single_cap': 0.25, 'min_score': 45},
}

def calc_sentiment(lu, ld):
    if ld == 0: ratio = 50.0 if lu > 50 else float(lu or 1)
    else: ratio = lu / max(ld, 1)
    if ratio < 0.5: return 'deep_freeze'
    if ratio < 2: return 'freezing'
    if ratio < 5: return 'cautious'
    if ratio < 10: return 'normal'
    return 'hot'

class Account:
    def __init__(s, n, c): s.name=n; s.cash=c; s.initial=c; s.positions={}; s.trades=[]
    def buy(s, code, strategy, price, date):
        cfg = SENTIMENT_CONFIG.get(getattr(s,'_sentiment','normal'), SENTIMENT_CONFIG['normal'])
        mx = s.initial * cfg['single_cap']; sh = int(mx / price / 100) * 100
        if sh < 100 or code in s.positions: return
        cst = sh * price; cm = max(cst * COMM, 5)
        if s.cash < cst+cm: return
        s.cash -= cst+cm
        s.positions[code] = {'strategy':strategy,'shares':sh,'cost':price,'peak':price,'sold_50':False}
        s.trades.append({'date':date,'code':code,'action':'BUY','price':price,'shares':sh})
    def sell(s, code, price, reason, date):
        if code not in s.positions: return
        p = s.positions[code]; sh = p['shares']; amt = sh * price
        cm = max(amt * COMM, 5); st = amt * STAMP
        pnl = (price - p['cost']) / p['cost'] * 100
        s.cash += amt - cm - st; del s.positions[code]
        s.trades.append({'date':date,'code':code,'action':'SELL','price':price,'shares':sh,'pnl_pct':pnl})
    def value(s, px): return s.cash + sum(pos['shares'] * px.get(c, pos['cost']) for c, pos in s.positions.items())

api = DataAPI(); StrategyRegistry.auto_register()
agg = SignalAggregator(); stp = StopLossTakeProfit()

files = sorted(os.listdir('E:/quant_data/raw/1d/'))
codes = sorted(set(f.split('_')[0] for f in files if f.endswith('_1d.csv') and not f.split('_')[0].startswith(('8','4','9','2'))))[:200]

all_data = {}
for c in codes:
    try:
        df = api.get_daily_data(c, '20150101', END)
        if len(df) >= 40: all_data[c] = df
    except: pass

timeline = set()
for df in all_data.values():
    for d in df.index:
        if pd.Timestamp(START) <= d <= pd.Timestamp(END): timeline.add(d.strftime('%Y%m%d'))
dates = sorted(timeline)
print(f'Loaded {len(all_data)} stocks, {len(dates)} trading days')

accts = {n: Account(n, CAPITAL) for n in ['vcp','retreat','one_two','tail_market','combined']}
sentiment_counts = {'deep_freeze':0,'freezing':0,'cautious':0,'normal':0,'hot':0}
prices = {}

for di, date in enumerate(dates):
    if di % 50 == 0: print(f'  {di}/{len(dates)} ({date})')
    day_data={}; prices={}
    for c, df in all_data.items():
        m = df.index <= pd.Timestamp(date); sliced = df[m]
        if len(sliced) >= 40: day_data[c] = sliced; prices[c] = sliced['close_price'].iloc[-1]
    if not day_data: continue

    lu = sum(1 for px in prices.values() if px > 0)
    ld = max(1, int(len(day_data) * 0.05))
    sentiment = calc_sentiment(lu // 10, ld)
    sentiment_counts[sentiment] += 1
    cfg = SENTIMENT_CONFIG[sentiment]

    for name in ['vcp','retreat','one_two','tail_market']:
        cls = StrategyRegistry.get(name)
        if cls is None: continue
        sigs = cls().scan(day_data); a = accts[name]
        for s in sigs:
            if getattr(s, 'action', 'BUY') != 'BUY': continue
            if s.code in a.positions: continue
            if s.score < cfg['min_score']: continue
            cpv = sum(pos['shares'] * prices.get(c, pos['cost']) for c, pos in a.positions.items())
            if (cpv / a.initial) >= cfg['total_cap']: break
            px = prices.get(s.code)
            if px and px > 0: a._sentiment = sentiment; a.buy(s.code, name, px, date)
        for c in list(a.positions.keys()):
            px = prices.get(c)
            if not px: continue
            pos = a.positions[c]
            if px > pos['peak']: pos['peak'] = px
            sig = stp.check_exit(c, pos['strategy'], {'cost_price':pos['cost'],'shares':pos['shares'],'peak_price':pos['peak'],'sold_50pct':pos['sold_50']}, px)
            if sig: a.sell(c, px, sig.reason, date)

    a = accts['combined']
    for s in agg.scan_all(day_data):
        if getattr(s, 'action', 'BUY') != 'BUY': continue
        if s.code in a.positions: continue
        if s.score < cfg['min_score']: continue
        cpv = sum(pos['shares'] * prices.get(c, pos['cost']) for c, pos in a.positions.items())
        if (cpv / a.initial) >= cfg['total_cap']: break
        px = prices.get(s.code)
        if px and px > 0: a._sentiment = sentiment; a.buy(s.code, s.strategy, px, date)
    for c in list(a.positions.keys()):
        px = prices.get(c)
        if not px: continue
        pos = a.positions[c]
        if px > pos['peak']: pos['peak'] = px
        sig = stp.check_exit(c, pos['strategy'], {'cost_price':pos['cost'],'shares':pos['shares'],'peak_price':pos['peak'],'sold_50pct':pos['sold_50']}, px)
        if sig: a.sell(c, px, sig.reason, date)

results = []
for n, a in accts.items():
    sells = [t for t in a.trades if t['action'] == 'SELL']
    w = sum(1 for t in sells if t.get('pnl_pct', 0) > 0)
    wr = w / len(sells) * 100 if sells else 0
    ap = np.mean([t.get('pnl_pct', 0) for t in sells]) if sells else 0
    ret = (a.value(prices) - CAPITAL) / CAPITAL * 100
    results.append({'strategy': n, 'return_pct': round(ret, 2), 'trades': len(a.trades), 'win_rate': round(wr, 1), 'avg_pnl': round(ap, 2)})

df_r = pd.DataFrame(results)
print('\n=== OOS 2024 Dynamic ===')
print(df_r.to_string(index=False))
df_r.to_csv('reports/out_of_sample_2024_dynamic.csv', index=False)

comb = df_r[df_r['strategy'] == 'combined'].iloc[0]
vc = df_r[df_r['strategy'] == 'vcp'].iloc[0]

total_d = sum(sentiment_counts.values())
print(f'\n=== Sentiment (2024) ===')
for tier in ['deep_freeze','freezing','cautious','normal','hot']:
    d = sentiment_counts[tier]; c = SENTIMENT_CONFIG[tier]
    cap_pct = c["total_cap"] * 100
    print(f"  {tier:<12}: {d:>4}d ({d/total_d*100:.1f}%) cap={cap_pct:.0f}%")

gap = abs(30.49 - comb['return_pct'])
print(f'\n=== Verdict ===')
print(f'2025-2026: +30.49% | 2024: {comb["return_pct"]:+.2f}% | Decay: {gap:.1f}%')
if comb['return_pct'] >= 10:
    print('VALID (not overfit)')
elif comb['return_pct'] >= 0:
    print('PARTIAL (use with caution)')
else:
    print('OVERFIT (need rollback)')

json.dump({
    '2025_return': 30.49, '2025_sharpe': 1.95, '2025_maxdd': 6.19,
    '2024_return': comb['return_pct'], '2024_trades': comb['trades'],
    '2024_winrate': comb['win_rate'], 'vcp_2024': vc['return_pct'],
    'sentiment_dist': sentiment_counts, 'decay': round(gap, 1),
    'verdict': 'valid' if comb['return_pct'] >= 10 else ('partial' if comb['return_pct'] >= 0 else 'overfit'),
}, open('reports/out_of_sample_comparison.json', 'w'), indent=2)
print('Saved.')
