"""Shared backtest metrics — used by all backtest engines."""
import numpy as np
import pandas as pd


def build_equity(trades: list, initial_capital: float) -> pd.DataFrame:
    if not trades:
        return pd.DataFrame()
    all_dates = set()
    for t in trades:
        all_dates.add(str(t.entry_date)[:10])
        if t.exit_date:
            all_dates.add(str(t.exit_date)[:10])
    dates = sorted(all_dates)
    if not dates:
        return pd.DataFrame()
    equity_data = []
    capital = initial_capital
    peak = capital
    active_trades = []
    for d_str in dates:
        d = d_str[:10]
        for t in trades:
            if str(t.entry_date)[:10] == d:
                active_trades.append(t)
        still_active = []
        for t in active_trades:
            if t.exit_date and str(t.exit_date)[:10] == d:
                capital += t.pnl_amount
            else:
                still_active.append(t)
        active_trades = still_active
        peak = max(peak, capital)
        dd = (capital - peak) / peak if peak > 0 else 0
        equity_data.append({
            "date": d, "capital": round(capital, 2),
            "peak": round(peak, 2), "drawdown": round(dd, 4),
            "active_positions": len(active_trades),
        })
    return pd.DataFrame(equity_data)


def compute_metrics(trades: list, equity: pd.DataFrame | None = None, initial_capital: float = 1_000_000) -> dict:
    n = len(trades)
    if n == 0:
        return {"total_trades": 0}
    wins = [t for t in trades if t.is_win]
    losses = [t for t in trades if not t.is_win]
    n_win = len(wins)
    win_rate = n_win / n * 100 if n > 0 else 0
    avg_win = np.mean([t.pnl_pct for t in wins]) * 100 if wins else 0
    avg_loss = np.mean([abs(t.pnl_pct) for t in losses]) * 100 if losses else 0
    total_win = sum(t.pnl_pct for t in wins)
    total_loss = abs(sum(t.pnl_pct for t in losses))
    profit_factor = total_win / total_loss if losses and total_loss != 0 else 0
    total_return = sum(t.pnl_pct for t in trades) * 100
    total_amount = sum(t.pnl_amount for t in trades)
    exit_reasons = {}
    for t in trades:
        exit_reasons[t.exit_reason] = exit_reasons.get(t.exit_reason, 0) + 1
    max_dd = float(equity["drawdown"].min()) if equity is not None and not equity.empty else 0
    sharpe = 0
    if equity is not None and len(equity) >= 10:
        returns = equity["capital"].pct_change().dropna()
        if returns.std() > 0:
            sharpe = (returns.mean() / returns.std()) * np.sqrt(252)
    by_strategy = {}
    for t in trades:
        s = t.strategy
        if s not in by_strategy:
            by_strategy[s] = {"trades": 0, "wins": 0, "total_pnl": 0}
        by_strategy[s]["trades"] += 1
        if t.is_win:
            by_strategy[s]["wins"] += 1
        by_strategy[s]["total_pnl"] += t.pnl_pct * 100
    for s in by_strategy:
        st = by_strategy[s]
        st["win_rate"] = round(st["wins"] / st["trades"] * 100, 1) if st["trades"] > 0 else 0
        st["avg_pnl"] = round(st["total_pnl"] / st["trades"], 2) if st["trades"] > 0 else 0
    return {
        "total_trades": n, "win_count": n_win, "loss_count": len(losses),
        "win_rate": round(win_rate, 1), "avg_win_pct": round(avg_win, 2),
        "avg_loss_pct": round(avg_loss, 2), "profit_factor": round(profit_factor, 2),
        "total_return_pct": round(total_return, 2), "total_return_amount": round(total_amount, 2),
        "max_drawdown_pct": round(max_dd * 100, 2), "sharpe_ratio": round(sharpe, 2),
        "exit_reasons": exit_reasons, "by_strategy": by_strategy,
        "avg_hold_days": round(np.mean([t.hold_days for t in trades]), 1),
    }
