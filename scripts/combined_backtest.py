#!/usr/bin/env python3
"""Combined 5-strategy backtest — independent vs composite.

Compares single-strategy vs combined (conflict resolution + Chokepoint).
"""
import sys, os, json
from pathlib import Path
import numpy as np
import pandas as pd
from datetime import datetime

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.data_layer.api import DataAPI
from src.strategies.registry import StrategyRegistry
from src.strategies.aggregator import SignalAggregator
from src.risk_control.stoploss import StopLossTakeProfit

# ── Config ──
START = "20250101"
END = "20260601"
CAPITAL = 1_000_000.0
MAX_STOCKS = 300  # Limit for speed
COMM_RATE = 0.00025
STAMP_RATE = 0.001

# Dynamic sentiment config: RESERVED but DEACTIVATED in v3.1-stable.
# To activate, set DYNAMIC_SENTIMENT = True
DYNAMIC_SENTIMENT = False

SENTIMENT_CONFIG = {
    'deep_freeze': {'total_cap': 0.10, 'single_cap': 0.08, 'min_score': 75},
    'freezing':    {'total_cap': 0.15, 'single_cap': 0.10, 'min_score': 65},
    'cautious':    {'total_cap': 0.35, 'single_cap': 0.12, 'min_score': 55},
    'normal':      {'total_cap': 0.65, 'single_cap': 0.18, 'min_score': 50},
    'hot':         {'total_cap': 0.90, 'single_cap': 0.25, 'min_score': 45},
}

def calc_sentiment(limit_up, limit_down):
    if limit_down == 0:
        ratio = 50.0 if limit_up > 50 else float(limit_up or 1)
    else:
        ratio = limit_up / max(limit_down, 1)
    if ratio < 0.5:  return 'deep_freeze'
    if ratio < 2:    return 'freezing'
    if ratio < 5:    return 'cautious'
    if ratio < 10:   return 'normal'
    return 'hot'


class Account:
    def __init__(self, name, capital):
        self.name = name
        self.cash = capital
        self.initial = capital
        self.positions = {}
        self.trades = []
        self.equity = [(START, capital)]
        self.sentiment_history = []

    def buy(self, code, strategy, price, date, max_pct=None):
        max_amt = self.initial * (max_pct if max_pct else 0.10)
        shares = int(max_amt / price / 100) * 100
        if shares < 100 or code in self.positions:
            return
        cost = shares * price
        comm = max(cost * COMM_RATE, 5)
        if self.cash < cost + comm:
            return
        self.cash -= cost + comm
        self.positions[code] = {
            'strategy': strategy, 'shares': shares, 'cost': price,
            'peak': price, 'sold_50': False, 'date': date,
        }
        self.trades.append({'date': date, 'code': code, 'action': 'BUY',
                            'price': price, 'shares': shares})

    def sell(self, code, price, reason, date):
        if code not in self.positions:
            return
        p = self.positions[code]
        shares = p['shares']
        amt = shares * price
        comm = max(amt * COMM_RATE, 5)
        stamp = amt * STAMP_RATE
        pnl = (price - p['cost']) / p['cost'] * 100
        self.cash += amt - comm - stamp
        del self.positions[code]
        self.trades.append({'date': date, 'code': code, 'action': 'SELL',
                            'price': price, 'shares': shares, 'pnl_pct': pnl})

    def value(self, prices):
        pv = sum(pos['shares'] * prices.get(c, pos['cost'])
                 for c, pos in self.positions.items())
        return self.cash + pv


def load_codes(n=MAX_STOCKS):
    files = sorted(os.listdir("E:/quant_data/raw/1d/"))
    codes = []
    for f in files:
        if not f.endswith('_1d.csv'):
            continue
        c = f.split('_')[0]
        if c.startswith(('8','4','9','2')):
            continue
        codes.append(c)
    return codes[:n]


def load_data(codes, end_date):
    api = DataAPI()
    data = {}
    for c in codes:
        try:
            df = api.get_daily_data(c, "20150101", end_date)
            if len(df) >= 40:
                data[c] = df
        except Exception:
            pass
    return data


def run():
    print("=" * 60)
    print("Combined Backtest: {} ~ {}".format(START, END))
    print("=" * 60)

    codes = load_codes()
    print("Loaded {} codes".format(len(codes)))

    # Load all data up to end
    all_data = load_data(codes, END)
    print("Loaded data for {} stocks".format(len(all_data)))

    # Build timeline
    timeline = set()
    for df in all_data.values():
        for d in df.index:
            if pd.Timestamp(START) <= d <= pd.Timestamp(END):
                timeline.add(d.strftime("%Y%m%d"))
    dates = sorted(timeline)
    print("Trading days: {}".format(len(dates)))

    # Setup
    StrategyRegistry.auto_register()
    agg = SignalAggregator()
    stp = StopLossTakeProfit()

    accounts = {
        'vcp': Account('vcp', CAPITAL),
        'retreat': Account('retreat', CAPITAL),
        'one_two': Account('one_two', CAPITAL),
        'tail_market': Account('tail_market', CAPITAL),
        'combined': Account('combined', CAPITAL),
    }
    stats = {'conflicts': 0, 'enhanced': 0, 'signals': []}

    # ── Loop ──
    for di, date in enumerate(dates):
        if di % 30 == 0:
            print("  {}/{} ({})".format(di, len(dates), date))

        # Slice data up to current date
        day_data = {}
        prices = {}
        for c, df in all_data.items():
            mask = df.index <= pd.Timestamp(date)
            sliced = df[mask]
            if len(sliced) >= 40:
                day_data[c] = sliced
                prices[c] = sliced['close_price'].iloc[-1]

        if not day_data:
            continue

        # ── Single strategy scans ──
        for name in ['vcp', 'retreat', 'one_two', 'tail_market']:
            cls = StrategyRegistry.get(name)
            if cls is None:
                continue
            strat = cls()
            signals = strat.scan(day_data)
            acct = accounts[name]

            # Buy signals
            for s in signals:
                if getattr(s, 'action', 'BUY') != 'BUY':
                    continue
                if s.code in acct.positions:
                    continue
                px = prices.get(s.code)
                if px and px > 0:
                    acct.buy(s.code, name, px, date)

            # Stop-loss
            for c in list(acct.positions.keys()):
                px = prices.get(c)
                if not px:
                    continue
                pos = acct.positions[c]
                if px > pos['peak']:
                    pos['peak'] = px
                sig = stp.check_exit(c, pos['strategy'], {
                    'cost_price': pos['cost'], 'shares': pos['shares'],
                    'peak_price': pos['peak'], 'sold_50pct': pos['sold_50'],
                }, px)
                if sig:
                    acct.sell(c, px, sig.reason, date)

        # ── Combined scan ──
        acct = accounts['combined']
        all_signals = agg.scan_all(day_data)
        buy_sigs = [s for s in all_signals if getattr(s, 'action', 'BUY') == 'BUY']
        stats['signals'].append(len(buy_sigs))

        for s in buy_sigs:
            if '[beat:' in s.reason:
                stats['conflicts'] += 1
            if 'Chokepoint' in s.reason:
                stats['enhanced'] += 1
            if s.code in acct.positions:
                continue
            px = prices.get(s.code)
            if px and px > 0:
                acct.buy(s.code, s.strategy, px, date)

        for c in list(acct.positions.keys()):
            px = prices.get(c)
            if not px:
                continue
            pos = acct.positions[c]
            if px > pos['peak']:
                pos['peak'] = px
            sig = stp.check_exit(c, pos['strategy'], {
                'cost_price': pos['cost'], 'shares': pos['shares'],
                'peak_price': pos['peak'], 'sold_50pct': pos['sold_50'],
            }, px)
            if sig:
                acct.sell(c, px, sig.reason, date)

        # Record equity
        for name, a in accounts.items():
            a.equity.append((date, a.value(prices)))

    # ── Report ──
    results = []
    for name, a in accounts.items():
        sells = [t for t in a.trades if t['action'] == 'SELL']
        wins = sum(1 for t in sells if t.get('pnl_pct', 0) > 0)
        wr = wins / len(sells) * 100 if sells else 0
        avg_pnl = np.mean([t.get('pnl_pct', 0) for t in sells]) if sells else 0

        vals = [e[1] for e in a.equity]
        ret = (vals[-1] - CAPITAL) / CAPITAL * 100
        rets = pd.Series(vals).pct_change().dropna()
        sr = rets.mean() / rets.std() * np.sqrt(252) if len(rets) > 1 and rets.std() > 0 else 0
        peak = pd.Series(vals).cummax()
        dd = ((pd.Series(vals) - peak) / peak).min()

        results.append({
            'strategy': name,
            'final_value': round(vals[-1], 0),
            'total_return_pct': round(ret, 2),
            'sharpe': round(sr, 2),
            'max_drawdown_pct': round(abs(dd) * 100, 2),
            'trades': len(a.trades),
            'win_rate_pct': round(wr, 1),
            'avg_pnl_pct': round(avg_pnl, 2),
        })

    df = pd.DataFrame(results)

    os.makedirs("reports", exist_ok=True)
    df.to_csv("reports/combined_backtest_2025_2026.csv", index=False, encoding='utf-8-sig')

    print("\n" + "=" * 70)
    print("Combined Backtest Report")
    print("=" * 70)
    print(df.to_string(index=False))
    print("=" * 70)

    comb = df[df['strategy'] == 'combined'].iloc[0]
    singles = df[df['strategy'] != 'combined']
    print("\n[Verification]")
    print("Combined Sharpe: {} | Avg Single Sharpe: {:.2f}".format(
        comb['sharpe'], singles['sharpe'].mean()))
    print("Combined MaxDD: {}% | Avg Single MaxDD: {:.2f}%".format(
        comb['max_drawdown_pct'], singles['max_drawdown_pct'].mean()))
    print("Conflicts resolved: {} | Chokepoint enhanced: {}".format(
        stats['conflicts'], stats['enhanced']))
    if stats['signals']:
        print("Avg daily signals: {:.1f}".format(np.mean(stats['signals'])))
    print("\nSaved: reports/combined_backtest_2025_2026.csv")


if __name__ == "__main__":
    run()
