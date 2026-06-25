# -*- coding: utf-8 -*-
"""Simulation Runner — standalone version for QMT Python 3.6.

Start:
    "D:/国金证券QMT交易端/bin.x64/python.exe" run_simulation_standalone.py
"""
import sys, os, json, time
from datetime import datetime

# Python 2/3 compat for urllib
try:
    from urllib.request import Request, urlopen
except ImportError:
    from urllib2 import Request, urlopen

FEISHU_WEBHOOK = "https://open.feishu.cn/open-apis/bot/v2/hook/a1a0f54b-e873-40f6-9dcd-1ab915912096"

# ── QMT Setup ──
sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64\Lib\site-packages")
from xtquant import xtdata

# ── Portfolio ──
INITIAL_CAPITAL = 1000000.0
cash = INITIAL_CAPITAL
positions = {}       # {code: {name, strategy, shares, cost, peak, sold_50pct, entry_date}}
daily_trades = []
total_commission = 0.0
consecutive_loss_days = 0
daily_pnl_history = []

WATCHLIST = [
    '000001', '000651', '600519', '300750', '300985', '002971',
    '001337', '300346', '300497', '300552', '600897', '688117',
    '002046', '001400', '002194', '002941', '603280', '600803',
    '002864', '601900',
]

STOP_RULES = {
    'vcp': {'hard_stop': -0.08, 'tp1': 0.25, 'tp1_sell': 0.50, 'trail': -0.15},
    'retreat': {'hard_stop': -0.05, 'tp1': 0.05, 'tp1_sell': 0.50, 'tp2': 0.12},
    'one_two': {'hard_stop': -0.03, 'tp1': 0.05, 'tp1_sell': 1.0},
    'tail_market': {'hard_stop': -0.03, 'tp1': 0.03, 'tp1_sell': 1.0},
}

# ── Helpers ──

def to_qmt_code(code):
    """'000001' -> '000001.SZ'"""
    return code + ('.SH' if code.startswith(('6','5','9')) else '.SZ')

def now_str():
    return datetime.now().strftime("%H:%M:%S")

def today_str():
    return datetime.now().strftime("%Y%m%d")

def get_prices(codes):
    """Fetch real-time prices via QMT."""
    qmt_codes = [to_qmt_code(c) for c in codes]
    try:
        ticks = xtdata.get_full_tick(qmt_codes)
        result = {}
        for qc, tick in ticks.items():
            code = qc.split('.')[0]
            px = tick.get('lastPrice', 0)
            if px and px > 0:
                result[code] = px
        return result
    except Exception:
        return {}

# ── Trade Execution ──

def buy(code, name, strategy, price, shares, date):
    global cash, total_commission
    amount = price * shares
    comm = max(amount * 0.00025, 5.0)
    total = amount + comm
    if total > cash or code in positions:
        return False
    cash -= total
    total_commission += comm
    positions[code] = {
        'name': name, 'strategy': strategy, 'shares': shares,
        'cost': price, 'peak': price, 'sold_50pct': False, 'entry_date': date
    }
    daily_trades.append({'action': 'BUY', 'code': code, 'price': price,
                         'shares': shares, 'time': now_str()})
    return True

def sell(code, price, shares, reason):
    global cash, total_commission
    if code not in positions:
        return False
    pos = positions[code]
    if shares > pos['shares']:
        shares = pos['shares']
    amount = price * shares
    comm = max(amount * 0.00025, 5.0)
    stamp = amount * 0.001
    cash += amount - comm - stamp
    total_commission += comm
    pos['shares'] -= shares
    if pos['shares'] == 0:
        del positions[code]
    else:
        pos['sold_50pct'] = True
    daily_trades.append({'action': 'SELL', 'code': code, 'price': price,
                         'shares': shares, 'reason': reason, 'time': now_str()})
    return True

# ── Stop-Loss Scan ──

def scan_stoploss(prices):
    signals = []
    for code, pos in positions.items():
        px = prices.get(code)
        if not px:
            continue
        if px > pos['peak']:
            pos['peak'] = px
        pnl_pct = (px - pos['cost']) / pos['cost']
        rules = STOP_RULES.get(pos['strategy'], STOP_RULES['vcp'])

        # Hard stop
        if pnl_pct <= rules['hard_stop']:
            signals.append(('SELL', code, pos['shares'],
                           'HardStop {:.1f}%'.format(abs(pnl_pct)*100)))
            continue

        # TP1
        if not pos['sold_50pct'] and pnl_pct >= rules['tp1']:
            vol = int(pos['shares'] * rules['tp1_sell'])
            if vol > 0:
                pos['sold_50pct'] = True
                signals.append(('SELL', code, vol,
                               'TP1 +{:.1f}%'.format(pnl_pct*100)))

        # VCP trailing
        if pos['strategy'] == 'vcp' and pos['sold_50pct']:
            peak_drop = (px - pos['peak']) / pos['peak']
            if peak_drop <= rules['trail']:
                signals.append(('SELL', code, pos['shares'],
                               'Trail peak={:.2f} drop={:.1f}%'.format(
                                   pos['peak'], abs(peak_drop)*100)))
    return signals

# ── Buy Signal (placeholder) ──

def scan_buy(prices):
    """Placeholder: scan all watchlist stocks for simple MA crossover."""
    signals = []
    for code in WATCHLIST:
        if code in positions:
            continue
        qc = to_qmt_code(code)
        try:
            data = xtdata.get_market_data(
                ['close'], [qc], '1d', '', '', count=10, fill_data=True)
            if 'close' not in data or qc not in data['close'].index:
                continue
            closes = data['close'].loc[qc].values
            if len(closes) < 10:
                continue
            ma3 = closes[-3:].mean()
            ma10 = closes.mean()
            px = prices.get(code)
            if px and ma3 > ma10 * 1.01 and px > closes[-2]:
                signals.append(('BUY', code, 'MA_CROSS'))
        except Exception:
            pass
    return signals

# ── Risk ──

def can_trade():
    if daily_pnl_history and daily_pnl_history[-1] <= -0.05:
        return False
    total_dd = (INITIAL_CAPITAL - total_value(prices_cache)) / INITIAL_CAPITAL
    if total_dd >= 0.20:
        return False
    return True

def total_value(prices):
    pos_val = sum(pos['shares'] * prices.get(c, pos['cost'])
                  for c, pos in positions.items())
    return cash + pos_val

# ── Feishu Push ──

def push_feishu(text):
    """Push message to Feishu bot via webhook."""
    try:
        data = json.dumps({"msg_type": "text", "content": {"text": text}},
                          ensure_ascii=False).encode('utf-8')
        req = Request(FEISHU_WEBHOOK, data=data,
                      headers={'Content-Type': 'application/json'})
        resp = urlopen(req, timeout=5)
        if resp.getcode() == 200:
            print('  [FEISHU] Pushed OK')
        else:
            print('  [FEISHU] Failed: HTTP {}'.format(resp.getcode()))
    except Exception as e:
        print('  [FEISHU] Error: {}'.format(e))

# ── Main Loop ──

print('=' * 55)
print('Simulation Runner | Capital: {:,.0f} CNY'.format(INITIAL_CAPITAL))
print('Watchlist: {} stocks | Interval: 60s'.format(len(WATCHLIST)))
print('Start: {}'.format(now_str()))
print('=' * 55)

prices_cache = {}

while True:
    t = now_str()
    if t >= "15:05:00":
        print('[{}] Market closed.'.format(t))
        break

    print('\n[{}] Scan...'.format(t))

    # Fetch prices
    all_codes = list(positions.keys()) + WATCHLIST
    prices_cache = get_prices(all_codes)
    print('  Prices fetched: {} stocks'.format(len(prices_cache)))

    # Update peaks
    for code, pos in positions.items():
        if code in prices_cache and prices_cache[code] > pos['peak']:
            pos['peak'] = prices_cache[code]

    # Scan stop-loss
    stops = scan_stoploss(prices_cache)
    for action, code, shares, reason in stops:
        px = prices_cache.get(code, 0)
        if px > 0:
            sell(code, px, shares, reason)
            print('  [SELL] {} x{} @ {:.2f} — {}'.format(code, shares, px, reason))

    # Scan buy (if risk allows)
    if can_trade():
        buys = scan_buy(prices_cache)
        for action, code, reason in buys:
            px = prices_cache.get(code, 0)
            if px > 0:
                shares = int(10000 / px / 100) * 100
                if shares >= 100 and buy(code, code, 'MA_CROSS', px, shares, today_str()):
                    print('  [BUY]  {} x{} @ {:.2f} — {}'.format(code, shares, px, reason))

    # Status
    val = total_value(prices_cache)
    pnl = (val - INITIAL_CAPITAL) / INITIAL_CAPITAL * 100
    print('  Value: {:,.0f} | P&L: {:+.2f}% | Pos: {} | Cash: {:,.0f}'.format(
        val, pnl, len(positions), cash))

    # Daily report at 15:00
    if "15:00" <= t <= "15:02":
        report = {
            'date': today_str(), 'cash': round(cash, 2),
            'total_value': round(val, 2), 'pnl_pct': round(pnl, 2),
            'positions': len(positions), 'trades': len(daily_trades),
            'commission': round(total_commission, 2),
        }
        os.makedirs('logs/simulation', exist_ok=True)
        fname = 'logs/simulation/report_{}.json'.format(today_str())
        with open(fname, 'w') as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print('  [REPORT] Saved: {}'.format(fname))

        # Push to Feishu
        pos_list = ', '.join(positions.keys()) if positions else 'none'
        msg = (
            '[Sim Report] {}\n'
            'Value: {:,.0f} | P&L: {:+.2f}%\n'
            'Positions({}): {}\n'
            'Trades today: {} | Commission: {:,.0f}'
        ).format(today_str(), val, pnl, len(positions), pos_list,
                 len(daily_trades), total_commission)
        push_feishu(msg)

    time.sleep(60)
