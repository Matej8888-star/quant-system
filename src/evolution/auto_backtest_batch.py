"""AutoBacktestBatch — parallel batch backtest wrapper.

Reuses existing backtest infrastructure (wraps, does not modify).
Runs N DNA candidates against the same stock pool in parallel processes.
"""

import sys
import multiprocessing
from pathlib import Path
from typing import List, Dict, Optional

import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))


def _run_single_backtest(args: dict) -> dict:
    """Single-process backtest runner. Called by multiprocessing Pool.

    Args:
        args: dict with keys:
            - dna_id: str
            - stock_pool_data: {code: df} (must be picklable)
            - start_date: str YYYYMMDD
            - end_date: str YYYYMMDD
            - entry_genes: dict
            - exit_genes: dict
            - filter_genes: dict

    Returns:
        dict with keys dna_id, win_rate, sharpe, max_drawdown, trades,
        total_return, final_value, avg_pnl_pct.
    """
    dna_id = args["dna_id"]
    stock_data = args["stock_pool_data"]
    start_date = args["start_date"]
    end_date = args["end_date"]
    entry_genes = args["entry_genes"]
    exit_genes = args["exit_genes"]
    filter_genes = args["filter_genes"]

    try:
        result = _simulate_dna_trades(
            stock_data, start_date, end_date,
            entry_genes, exit_genes, filter_genes,
        )
        result["dna_id"] = dna_id
        return result
    except Exception as e:
        return {
            "dna_id": dna_id, "error": str(e),
            "win_rate": 0, "sharpe": -10, "max_drawdown": 100,
            "trades": 0, "total_return": 0, "final_value": 0, "avg_pnl_pct": 0,
        }


def _simulate_dna_trades(
    stock_data: Dict[str, pd.DataFrame],
    start_date: str,
    end_date: str,
    entry_genes: dict,
    exit_genes: dict,
    filter_genes: dict,
) -> dict:
    """Run a simplified backtest for a single DNA.

    This is a lightweight simulation that applies gene parameters
    as signal filters on top of the existing strategy scan pipeline.
    """
    from src.strategies.registry import StrategyRegistry
    from src.strategies.aggregator import SignalAggregator
    from src.risk_control.stoploss import StopLossTakeProfit

    StrategyRegistry.auto_register()
    from src.strategies.retreat import RetreatStrategy
    from src.strategies.tail_market import TailMarketStrategy
    StrategyRegistry.register("retreat", RetreatStrategy)
    StrategyRegistry.register("tail_market", TailMarketStrategy)

    agg = SignalAggregator()
    stp = StopLossTakeProfit()

    capital = 1_000_000.0
    comm_rate = 0.00025
    stamp_rate = 0.001
    min_score = filter_genes.get("config.min_score", 50)
    hard_stop = exit_genes.get("exit.hard_stop_multiplier", 0.92)
    tp1 = exit_genes.get("exit.take_profit_1_multiplier", 1.25)
    trailing = exit_genes.get("exit.trailing_stop_multiplier", 0.85)
    min_price = filter_genes.get("prefilter.min_close_price", 5)

    cash = capital
    positions = {}
    trades = []
    equity_curve = [(start_date, capital)]

    # Build unified timeline
    timeline = set()
    for df in stock_data.values():
        for d in df.index:
            if pd.Timestamp(start_date) <= d <= pd.Timestamp(end_date):
                timeline.add(d.strftime("%Y%m%d"))
    dates = sorted(timeline)

    for date in dates:
        day_data = {}
        prices = {}
        for c, df in stock_data.items():
            mask = df.index <= pd.Timestamp(date)
            sliced = df[mask]
            if len(sliced) >= 40:
                last_close = sliced['close_price'].iloc[-1]
                if last_close >= min_price:
                    day_data[c] = sliced
                    prices[c] = last_close

        if not day_data:
            continue

        # Buy signals via aggregator
        try:
            all_signals = agg.scan_all(day_data)
        except Exception:
            all_signals = []

        buy_sigs = [s for s in all_signals
                    if getattr(s, 'action', 'BUY') == 'BUY' and s.score >= min_score]

        for s in buy_sigs:
            if s.code in positions:
                continue
            px = prices.get(s.code)
            if px and px > 0:
                max_amt = capital * 0.10
                shares = int(max_amt / px / 100) * 100
                if shares < 100:
                    continue
                cost = shares * px
                comm = max(cost * comm_rate, 5)
                if cash < cost + comm:
                    continue
                cash -= cost + comm
                positions[s.code] = {
                    'cost': px, 'shares': shares, 'peak': px, 'sold_50': False,
                }
                trades.append({'date': date, 'code': s.code, 'action': 'BUY',
                               'price': px, 'shares': shares})

        # Exit checks
        for c in list(positions.keys()):
            px = prices.get(c)
            if not px:
                continue
            pos = positions[c]
            if px > pos['peak']:
                pos['peak'] = px

            exit_reason = None
            sell_volume = pos['shares']

            # Hard stop
            if px <= pos['cost'] * hard_stop:
                exit_reason = "hard_stop"
            # Take profit 1
            elif not pos['sold_50'] and px >= pos['cost'] * tp1:
                exit_reason = "tp1"
                sell_volume = pos['shares'] // 2
                pos['sold_50'] = True
            # Trailing stop
            elif pos['sold_50'] and px <= pos['peak'] * trailing:
                exit_reason = "trailing_stop"

            if exit_reason:
                amt = px * sell_volume
                comm = max(amt * comm_rate, 5)
                stamp = amt * stamp_rate
                pnl_pct = (px - pos['cost']) / pos['cost'] * 100
                cash += amt - comm - stamp
                if exit_reason != "tp1":
                    del positions[c]
                trades.append({'date': date, 'code': c, 'action': 'SELL',
                               'price': px, 'shares': sell_volume, 'pnl_pct': pnl_pct})

        # Time stop
        for c in list(positions.keys()):
            pos = positions[c]
            buy_date = next((t['date'] for t in reversed(trades)
                            if t['code'] == c and t['action'] == 'BUY'), date)
            hold_days = (pd.Timestamp(date) - pd.Timestamp(buy_date)).days
            max_hold = exit_genes.get("exit.max_hold_days", 10)
            if hold_days >= max_hold:
                px = prices.get(c, pos['cost'])
                amt = px * pos['shares']
                comm = max(amt * comm_rate, 5)
                stamp = amt * stamp_rate
                pnl_pct = (px - pos['cost']) / pos['cost'] * 100
                cash += amt - comm - stamp
                del positions[c]
                trades.append({'date': date, 'code': c, 'action': 'SELL',
                               'price': px, 'shares': pos['shares'], 'pnl_pct': pnl_pct})

        # Equity
        pv = sum(pos['shares'] * prices.get(c, pos['cost']) for c, pos in positions.items())
        equity_curve.append((date, cash + pv))

    # Compute metrics
    sells = [t for t in trades if t['action'] == 'SELL']
    wins = sum(1 for t in sells if t.get('pnl_pct', 0) > 0)
    wr = wins / len(sells) * 100 if sells else 0
    avg_pnl = np.mean([t.get('pnl_pct', 0) for t in sells]) if sells else 0

    vals = [e[1] for e in equity_curve]
    ret = (vals[-1] - capital) / capital * 100
    rets = pd.Series(vals).pct_change().dropna()
    sr = rets.mean() / rets.std() * np.sqrt(252) if len(rets) > 1 and rets.std() > 0 else 0
    peak = pd.Series(vals).cummax()
    dd = ((pd.Series(vals) - peak) / peak).min()

    return {
        "win_rate": round(wr, 1),
        "sharpe": round(sr, 2),
        "max_drawdown": round(abs(dd) * 100, 2),
        "trades": len(trades),
        "total_return_pct": round(ret, 2),
        "final_value": round(vals[-1], 0),
        "avg_pnl_pct": round(avg_pnl, 2),
    }


def batch_backtest(
    dna_list: List,
    stock_pool_data: Dict[str, pd.DataFrame],
    start_date: str,
    end_date: str,
    n_workers: int = 4,
) -> List[dict]:
    """Run backtest for multiple DNA candidates in parallel.

    Args:
        dna_list: List of StrategyDNA objects.
        stock_pool_data: {code: DataFrame with DatetimeIndex}.
        start_date: YYYYMMDD.
        end_date: YYYYMMDD.
        n_workers: Number of parallel processes.

    Returns:
        List of result dicts (same order as dna_list).
    """
    args_list = []
    for dna in dna_list:
        args_list.append({
            "dna_id": dna.dna_id,
            "stock_pool_data": stock_pool_data,
            "start_date": start_date,
            "end_date": end_date,
            "entry_genes": dna.entry_genes,
            "exit_genes": dna.exit_genes,
            "filter_genes": dna.filter_genes,
        })

    # Serial fallback when multiprocessing has pickling issues
    if n_workers <= 1 or len(dna_list) <= 1:
        results = [_run_single_backtest(a) for a in args_list]
    else:
        try:
            with multiprocessing.Pool(processes=min(n_workers, len(dna_list))) as pool:
                results = pool.map(_run_single_backtest, args_list)
        except Exception:
            results = [_run_single_backtest(a) for a in args_list]

    return results
