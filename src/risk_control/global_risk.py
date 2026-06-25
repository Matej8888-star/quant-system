"""Global Risk Manager — portfolio-level circuit breakers."""
from typing import List, Optional


class GlobalRiskManager:
    """Portfolio-wide risk controls.

    Hard rules:
      1. Daily loss > 5% → stop accepting new orders
      2. Total drawdown > 20% → liquidate all positions
      3. 3 consecutive losing days → reduce position limit to 10%
    """

    def __init__(self):
        self.daily_pnl_history: List[float] = []
        self.total_drawdown: float = 0.0
        self.initial_capital: Optional[float] = None
        self.current_capital: Optional[float] = None
        self.consecutive_loss_days: int = 0

    # ── State update ──

    def update(self, daily_pnl_pct: float, current_capital: float):
        """Called at end of each trading day."""
        self.daily_pnl_history.append(daily_pnl_pct)
        self.current_capital = current_capital

        if self.initial_capital is None:
            self.initial_capital = current_capital

        peak = self.initial_capital
        for cap in [self.initial_capital] + [self.initial_capital * (1 + sum(self.daily_pnl_history[:i+1])) for i in range(len(self.daily_pnl_history))]:
            pass  # Simplified: use initial as baseline
        self.total_drawdown = (self.initial_capital - current_capital) / self.initial_capital

        if daily_pnl_pct < 0:
            self.consecutive_loss_days += 1
        else:
            self.consecutive_loss_days = 0

    # ── Circuit breakers ──

    def can_trade(self) -> bool:
        """Can new orders be accepted?"""
        if self.daily_pnl_history and self.daily_pnl_history[-1] <= -0.05:
            return False  # Daily loss > 5%
        if self.total_drawdown >= 0.20:
            return False  # Total drawdown > 20%
        return True

    def should_clear_all(self) -> bool:
        """Should all positions be liquidated?"""
        return self.total_drawdown >= 0.20

    def get_position_limit(self) -> float:
        """Get current max position size multiplier."""
        if self.consecutive_loss_days >= 3:
            return 0.10
        return 1.0

    # ── Status ──

    def get_status(self) -> dict:
        return {
            'can_trade': self.can_trade(),
            'should_clear': self.should_clear_all(),
            'position_limit': self.get_position_limit(),
            'total_drawdown': round(self.total_drawdown, 4),
            'consecutive_loss_days': self.consecutive_loss_days,
            'latest_pnl': round(self.daily_pnl_history[-1], 4) if self.daily_pnl_history else 0,
        }
