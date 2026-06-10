"""CROWS 绩效分析 — 完整的投资绩效指标计算"""
import numpy as np
import pandas as pd
from typing import List
from .engine import Trade


class PerformanceAnalyzer:
    """绩效指标计算器"""

    def __init__(self, trades: List[Trade], initial_capital: float = 100000.0,
                 benchmark_returns: pd.Series = None):
        self.trades = trades
        self.initial_capital = initial_capital
        self.benchmark_returns = benchmark_returns

    def total_return(self) -> float:
        if not self.trades:
            return 0.0
        total_pnl = sum(t.pnl for t in self.trades if t.direction == "SELL")
        return total_pnl / self.initial_capital * 100

    def annualized_return(self) -> float:
        if not self.trades:
            return 0.0
        first = self.trades[0].time
        last = self.trades[-1].time
        days = max((last - first).days, 1)
        total_ret = self.total_return() / 100
        return ((1 + total_ret) ** (365 / days) - 1) * 100

    def sharpe_ratio(self, risk_free: float = 0.025) -> float:
        daily_returns = self._daily_returns()
        if len(daily_returns) < 2 or daily_returns.std() == 0:
            return 0.0
        return (daily_returns.mean() * 252 - risk_free) / (daily_returns.std() * np.sqrt(252))

    def sortino_ratio(self, risk_free: float = 0.025) -> float:
        daily_returns = self._daily_returns()
        downside = daily_returns[daily_returns < 0]
        if len(downside) < 2 or downside.std() == 0:
            return 0.0
        return (daily_returns.mean() * 252 - risk_free) / (downside.std() * np.sqrt(252))

    def max_drawdown(self) -> float:
        equity = self._equity_curve()
        if equity.empty:
            return 0.0
        peak = equity["equity"].expanding().max()
        drawdown = (equity["equity"] - peak) / peak * 100
        return abs(drawdown.min())

    def max_drawdown_duration(self) -> int:
        """最大回撤持续天数"""
        equity = self._equity_curve()
        if equity.empty:
            return 0
        peak = equity["equity"].expanding().max()
        drawdown = equity["equity"] < peak
        # Find longest consecutive underwater period
        max_days = 0
        current_days = 0
        for u in drawdown:
            if u:
                current_days += 1
            else:
                max_days = max(max_days, current_days)
                current_days = 0
        return max(max_days, current_days)

    def win_rate(self) -> float:
        sell_trades = [t for t in self.trades if t.direction == "SELL"]
        if not sell_trades:
            return 0.0
        return sum(1 for t in sell_trades if t.pnl > 0) / len(sell_trades) * 100

    def profit_loss_ratio(self) -> float:
        """盈亏比"""
        sell_trades = [t for t in self.trades if t.direction == "SELL"]
        winners = [t.pnl for t in sell_trades if t.pnl > 0]
        losers = [abs(t.pnl) for t in sell_trades if t.pnl <= 0]
        if not losers or not winners:
            return 0.0
        return np.mean(winners) / np.mean(losers)

    def avg_win(self) -> float:
        sell_trades = [t for t in self.trades if t.direction == "SELL"]
        winners = [t.pnl for t in sell_trades if t.pnl > 0]
        return np.mean(winners) if winners else 0.0

    def avg_loss(self) -> float:
        sell_trades = [t for t in self.trades if t.direction == "SELL"]
        losers = [t.pnl for t in sell_trades if t.pnl <= 0]
        return abs(np.mean(losers)) if losers else 0.0

    def trade_frequency(self) -> float:
        """日均交易次数"""
        if not self.trades:
            return 0.0
        first = self.trades[0].time
        last = self.trades[-1].time
        days = max((last - first).days, 1)
        return len(self.trades) / days

    def total_closed_trades(self) -> int:
        return len([t for t in self.trades if t.direction == "SELL"])

    def total_cost(self) -> float:
        return sum(t.cost for t in self.trades)

    def report(self) -> dict:
        return {
            "total_return_pct": round(self.total_return(), 2),
            "annualized_return_pct": round(self.annualized_return(), 2),
            "sharpe_ratio": round(self.sharpe_ratio(), 3),
            "sortino_ratio": round(self.sortino_ratio(), 3),
            "max_drawdown_pct": round(self.max_drawdown(), 2),
            "max_drawdown_days": self.max_drawdown_duration(),
            "win_rate_pct": round(self.win_rate(), 2),
            "profit_loss_ratio": round(self.profit_loss_ratio(), 2),
            "avg_win": round(self.avg_win(), 2),
            "avg_loss": round(self.avg_loss(), 2),
            "total_trades": len(self.trades),
            "closed_trades": self.total_closed_trades(),
            "trade_frequency_per_day": round(self.trade_frequency(), 3),
            "total_cost": round(self.total_cost(), 2),
            "final_equity": round(self.initial_capital + sum(t.pnl for t in self.trades if t.direction == "SELL"), 2),
        }

    def _daily_returns(self) -> pd.Series:
        equity = self._equity_curve()
        if equity.empty or len(equity) < 2:
            return pd.Series(dtype=float)
        equity = equity.set_index("time")
        daily = equity["equity"].resample("1D").last().ffill()
        return daily.pct_change().dropna()

    def _equity_curve(self) -> pd.DataFrame:
        if not self.trades:
            return pd.DataFrame(columns=["time", "equity"])
        equity = self.initial_capital
        rows = [{"time": self.trades[0].time, "equity": equity}]
        for t in self.trades:
            if t.direction == "SELL":
                equity += t.pnl
                rows.append({"time": t.time, "equity": equity})
        return pd.DataFrame(rows)
