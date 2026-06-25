# -*- coding: utf-8 -*-
"""Retreat / TailMarket / TrendFollow independent backtest audit.

Sources: D:/stock-monitor/data/raw_akshare/ (daily + financial)
         E:/quant_data/raw/1m/ (minute for precise entry/exit)
"""
import sys, os, json, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd
from datetime import datetime

from src.data_layer.api import DataAPI
from src.strategies.registry import StrategyRegistry
from src.risk_control.stoploss import StopLossTakeProfit

START, END = '20240101', '20250601'
CAPITAL = 1_000_000.0
COMM = 0.0003; STAMP = 0.001; SLIPPAGE = 0.0005
SINGLE_PCT = 0.10

class BacktestAccount:
    def __init__(self, name, capital=CAPITAL):
        self.name = name; self.cash = capital; self.initial = capital
        self.positions = {}; self.trades = []
        self.equity_curve = [(START, capital)]

    def buy(self, code, price, date):
        mx = self.initial * SINGLE_PCT
        sh = int(mx / price / 100) * 100
        if sh < 100 or code in self.positions: return
        cost = sh * price * (1 + COMM + SLIPPAGE)
        if cost > self.cash: return
        self.cash -= cost
        self.positions[code] = {'shares': sh, 'cost': price, 'peak': price, 'entry_date': date}
        self.trades.append({'date': date, 'code': code, 'action': 'BUY', 'price': price, 'shares': sh})

    def sell(self, code, price, date, reason=''):
        if code not in self.positions: return
        p = self.positions[code]; sh = p['shares']
        amount = sh * price * (1 - COMM - STAMP - SLIPPAGE)
        pnl = (price - p['cost']) / p['cost'] * 100
        self.cash += amount; del self.positions[code]
        self.trades.append({'date': date, 'code': code, 'action': 'SELL', 'price': price, 'shares': sh, 'pnl_pct': pnl, 'reason': reason})

    def value(self, prices):
        pv = sum(pos['shares'] * prices.get(c, pos['cost']) for c, pos in self.positions.items())
        return self.cash + pv

    def update_peaks(self, prices):
        for c, pos in self.positions.items():
            px = prices.get(c)
            if px and px > pos['peak']: pos['peak'] = px


def load_data(n=300):
    """Load daily data for backtest stocks."""
    api = DataAPI()
    files = sorted(os.listdir('E:/quant_data/raw/1d'))
    codes = sorted(set(f.split('_')[0] for f in files if f.endswith('_1d.csv') and not f.split('_')[0].startswith(('8','4','9','2'))))[:n]
    all_data = {}
    for c in codes:
        try:
            df = api.get_daily_data(c, '20150101', END)
            if len(df) >= 40: all_data[c] = df
        except: pass
    return all_data


def run_strategy(strat_name, all_data, dates, stp):
    """Run a single strategy backtest."""
    cls = StrategyRegistry.get(strat_name)
    if cls is None: return None
    acct = BacktestAccount(strat_name)

    for di, date in enumerate(dates):
        day_data = {}; prices = {}
        for c, df in all_data.items():
            mask = df.index <= pd.Timestamp(date)
            sliced = df[mask]
            if len(sliced) >= 40:
                day_data[c] = sliced; prices[c] = sliced['close_price'].iloc[-1]
        if not day_data: continue

        strat = cls()
        signals = strat.scan(day_data)

        # Buy
        for s in signals:
            if getattr(s, 'action', 'BUY') != 'BUY': continue
            if s.code in acct.positions: continue
            px = prices.get(s.code)
            if px and px > 0: acct.buy(s.code, px, date)

        # Stop-loss / exit
        for c in list(acct.positions.keys()):
            px = prices.get(c)
            if not px: continue
            pos = acct.positions[c]
            if px > pos['peak']: pos['peak'] = px
            sig = stp.check_exit(c, strat_name, {'cost_price': pos['cost'], 'shares': pos['shares'], 'peak_price': pos['peak'], 'sold_50pct': False}, px)
            if sig: acct.sell(c, px, date, sig.reason)

        acct.update_peaks(prices)
        acct.equity_curve.append((date, acct.value(prices)))

    return acct


def calc_metrics(acct, prices):
    """Calculate all performance metrics."""
    vals = [e[1] for e in acct.equity_curve]
    rets = pd.Series(vals).pct_change().dropna()
    total_ret = (vals[-1] - CAPITAL) / CAPITAL
    annual = (1 + total_ret) ** (252 / len(vals)) - 1
    sr = rets.mean() / rets.std() * np.sqrt(252) if len(rets) > 1 and rets.std() > 0 else 0
    peak = pd.Series(vals).cummax()
    dd = ((pd.Series(vals) - peak) / peak).min()
    sells = [t for t in acct.trades if t['action'] == 'SELL']
    wr = sum(1 for t in sells if t.get('pnl_pct', 0) > 0) / len(sells) * 100 if sells else 0
    avg_pnl = np.mean([t.get('pnl_pct', 0) for t in sells]) if sells else 0
    pl_ratio = abs(np.mean([t.get('pnl_pct', 0) for t in sells if t.get('pnl_pct', 0) > 0])) / abs(np.mean([t.get('pnl_pct', 0) for t in sells if t.get('pnl_pct', 0) < 0])) if any(t.get('pnl_pct', 0) > 0 for t in sells) and any(t.get('pnl_pct', 0) < 0 for t in sells) else 0
    return {'total_signals': len(acct.trades), 'win_rate': round(wr, 1), 'sharpe': round(sr, 2), 'max_drawdown': round(abs(dd) * 100, 2), 'annual_return': round(annual * 100, 2), 'total_return': round(total_ret * 100, 2), 'profit_loss_ratio': round(pl_ratio, 2), 'final_value': round(vals[-1], 0)}


def main():
    print('=' * 55)
    print('Retreat / Tail / TrendFollow Audit Backtest')
    print('Period: {} ~ {}'.format(START, END))
    print('=' * 55)

    StrategyRegistry.auto_register()
    stp = StopLossTakeProfit()
    all_data = load_data(200)
    print('Loaded {} stocks'.format(len(all_data)))

    # Build timeline
    timeline = set()
    for df in all_data.values():
        for d in df.index:
            if pd.Timestamp(START) <= d <= pd.Timestamp(END): timeline.add(d.strftime('%Y%m%d'))
    dates = sorted(timeline)
    print('{} trading days'.format(len(dates)))

    results = {}
    prices_last = {}
    for c, df in all_data.items():
        mask = df.index <= pd.Timestamp(dates[-1])
        prices_last[c] = df[mask]['close_price'].iloc[-1]

    for name in ['retreat', 'tail_market', 'trend_follow']:
        print('\n--- {} ---'.format(name))
        t0 = time.time()
        acct = run_strategy(name, all_data, dates, stp)
        if acct is None:
            print('  Strategy not found in registry')
            continue
        m = calc_metrics(acct, prices_last)
        m['strategy'] = name
        m['elapsed_s'] = round(time.time() - t0, 1)
        results[name] = m
        print('  Total: {}% | Sharpe: {} | DD: {}% | WR: {}% | Signals: {}'.format(
            m['total_return'], m['sharpe'], m['max_drawdown'], m['win_rate'], m['total_signals']))

    # ── Verdict ──
    verdicts = {}
    for name, m in results.items():
        reasons = []
        keep = True
        if m['sharpe'] < 0.3: reasons.append('Sharpe={:.2f}<0.3'.format(m['sharpe'])); keep = False
        if m['win_rate'] < 40: reasons.append('WinRate={:.1f}%<40%'.format(m['win_rate'])); keep = False
        if m['max_drawdown'] > 15: reasons.append('MaxDD={:.1f}%>15%'.format(m['max_drawdown'])); keep = False
        if m['annual_return'] <= 0: reasons.append('AnnualReturn={:.2f}%<=0'.format(m['annual_return'])); keep = False
        verdicts[name] = 'KEEP' if keep else ('TUNE' if m['sharpe'] > 0 and m['annual_return'] > -5 else 'REMOVE')
        m['verdict'] = verdicts[name]
        m['reason'] = '; '.join(reasons) if reasons else 'All gates passed'

    # ── Output ──
    print('\n=== Final Verdict ===')
    for name, v in verdicts.items():
        print('  {}: {}'.format(name, v))

    os.makedirs('reports', exist_ok=True)
    with open('reports/backtest_retreat_tail_trend_2024_2025.json', 'w') as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print('Saved: reports/backtest_retreat_tail_trend_2024_2025.json')

    # ── Markdown doc ──
    lines = [
        '# Strategy Audit: Retreat / TailMarket / TrendFollow',
        '',
        'Period: {} ~ {}'.format(START, END),
        'Samples: {} stocks, {} trading days'.format(len(all_data), len(dates)),
        '',
        '## Results',
        '',
        '| Strategy | Return | Sharpe | MaxDD | WinRate | Signals | Verdict |',
        '|----------|--------|--------|-------|---------|---------|---------|',
    ]
    for name in ['retreat', 'tail_market', 'trend_follow']:
        m = results.get(name, {})
        if m:
            lines.append('| {} | {}% | {} | {}% | {}% | {} | {} |'.format(
                name, m.get('total_return','?'), m.get('sharpe','?'),
                m.get('max_drawdown','?'), m.get('win_rate','?'),
                m.get('total_signals','?'), m.get('verdict','?')))
    lines.append('')
    lines.append('## Verdicts')
    for name, v in verdicts.items():
        lines.append('- **{}**: {}'.format(name, v))
    lines.append('')
    lines.append('## Recommendations')
    lines.append('- KEEP strategies unchanged in v3.1-stable')
    lines.append('- REMOVE strategies reduce from 6 to fewer, freeing compute for Chokepoint/VCP')
    lines.append('- TUNE strategies need parameter optimization before production')

    with open('docs/strategy_audit_retreat_tail_trend.md', 'w') as f:
        f.write('\n'.join(lines))
    print('Saved: docs/strategy_audit_retreat_tail_trend.md')


if __name__ == '__main__':
    main()
