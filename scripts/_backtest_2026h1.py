#!/usr/bin/env python3
"""Temporary: Combined 5-strategy backtest using latest parquet data.

Date range: 2026-01-01 to 2026-06-18
Data source: data/history/daily/{code}.parquet (NOT QMT CSV)
"""
import sys, os, json, logging
from pathlib import Path
import numpy as np
import pandas as pd
from datetime import datetime

# Suppress chokepoint stale-data warnings during backtest
for _name in ['src.strategies.chokepoint', 'chokepoint', 'ChokepointStrategy']:
    logging.getLogger(_name).setLevel(logging.ERROR)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.strategies.registry import StrategyRegistry
from src.strategies.aggregator import SignalAggregator
from src.risk_control.stoploss import StopLossTakeProfit

START = "20260101"
END = "20260618"
CAPITAL = 1_000_000.0
MAX_STOCKS = 500
COMM_RATE = 0.00025
STAMP_RATE = 0.001


class Account:
    def __init__(self, name, capital):
        self.name = name
        self.cash = capital
        self.initial = capital
        self.positions = {}
        self.trades = []
        self.equity = [(START, capital)]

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


def load_parquet_data(codes, data_dir):
    """Load daily data from parquet files. Returns {code: DataFrame with DatetimeIndex}."""
    data = {}
    for c in codes:
        fpath = data_dir / f"{c}.parquet"
        if not fpath.exists():
            continue
        try:
            df = pd.read_parquet(fpath)
            if len(df) < 40:
                continue
            if 'datetime' in df.columns:
                df['datetime'] = pd.to_datetime(df['datetime'])
                df = df.set_index('datetime')
            elif 'date' in df.columns:
                df['date'] = pd.to_datetime(df['date'])
                df = df.set_index('date')
            else:
                continue
            # Ensure standard columns
            for col in ['open_price', 'high_price', 'low_price', 'close_price', 'volume', 'amount']:
                if col not in df.columns:
                    df[col] = np.nan
            data[c] = df
        except Exception:
            pass
    return data


def run():
    print("=" * 60)
    print(f"Combined Backtest (parquet): {START} ~ {END}")
    print("=" * 60)

    data_dir = ROOT / "data" / "history" / "daily"
    all_files = sorted(data_dir.glob("*.parquet"))

    codes = []
    for f in all_files:
        code = f.stem
        # Use plain 6-digit codes, skip .SZ/.SH/.BJ suffixed duplicates
        if len(code) == 6 and code.isdigit():
            if code.startswith(('8', '4', '9', '2')):
                continue
            codes.append(code)
    codes = sorted(set(codes))[:MAX_STOCKS]
    print(f"Loaded {len(codes)} codes")

    all_data = load_parquet_data(codes, data_dir)
    print(f"Loaded data for {len(all_data)} stocks")

    # Build timeline
    timeline = set()
    for df in all_data.values():
        for d in df.index:
            if pd.Timestamp(START) <= d <= pd.Timestamp(END):
                timeline.add(d.strftime("%Y%m%d"))
    dates = sorted(timeline)
    print(f"Trading days: {len(dates)}")

    # Setup — register all strategies (some not in default auto_register)
    StrategyRegistry.auto_register()
    from src.strategies.retreat import RetreatStrategy
    from src.strategies.tail_market import TailMarketStrategy
    StrategyRegistry.register("retreat", RetreatStrategy)
    StrategyRegistry.register("tail_market", TailMarketStrategy)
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

    # Main loop
    for di, date in enumerate(dates):
        if di % 30 == 0:
            print(f"  {di}/{len(dates)} ({date})")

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

        # Single strategy scans
        for name in ['vcp', 'retreat', 'one_two', 'tail_market']:
            cls = StrategyRegistry.get(name)
            if cls is None:
                continue
            strat = cls()
            try:
                signals = strat.scan(day_data)
            except Exception:
                continue
            acct = accounts[name]

            for s in signals:
                if getattr(s, 'action', 'BUY') != 'BUY':
                    continue
                if s.code in acct.positions:
                    continue
                px = prices.get(s.code)
                if px and px > 0:
                    acct.buy(s.code, name, px, date)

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

        # Combined scan
        acct = accounts['combined']
        try:
            all_signals = agg.scan_all(day_data)
        except Exception:
            all_signals = []
        buy_sigs = [s for s in all_signals if getattr(s, 'action', 'BUY') == 'BUY']
        stats['signals'].append(len(buy_sigs))

        for s in buy_sigs:
            if '[beat:' in str(getattr(s, 'reason', '')):
                stats['conflicts'] += 1
            if 'Chokepoint' in str(getattr(s, 'reason', '')):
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

    # Report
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
    outpath = "reports/combined_backtest_2026h1.csv"
    df.to_csv(outpath, index=False, encoding='utf-8-sig')

    print("\n" + "=" * 70)
    print("Combined Backtest Report — 2026 H1")
    print(f"Period: {START} ~ {END}  |  Capital: {CAPITAL:,.0f}  |  Stocks: {len(all_data)}")
    print("=" * 70)
    print(df.to_string(index=False))
    print("=" * 70)

    comb = df[df['strategy'] == 'combined'].iloc[0]
    singles = df[df['strategy'] != 'combined']
    print(f"\n[Verification]")
    print(f"Combined Sharpe: {comb['sharpe']} | Avg Single Sharpe: {singles['sharpe'].mean():.2f}")
    print(f"Combined MaxDD: {comb['max_drawdown_pct']}% | Avg Single MaxDD: {singles['max_drawdown_pct'].mean():.2f}%")
    print(f"Conflicts resolved: {stats['conflicts']} | Chokepoint enhanced: {stats['enhanced']}")
    if stats['signals']:
        print(f"Avg daily signals: {np.mean(stats['signals']):.1f}")

    # Detailed trade stats
    print(f"\n[Trade Details]")
    for name, a in accounts.items():
        buys = [t for t in a.trades if t['action'] == 'BUY']
        sells = [t for t in a.trades if t['action'] == 'SELL']
        print(f"  {name}: {len(buys)} buys, {len(sells)} sells")

    print(f"\nSaved: {outpath}")
    return df


if __name__ == "__main__":
    run()
