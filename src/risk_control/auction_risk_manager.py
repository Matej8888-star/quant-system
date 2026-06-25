# -*- coding: utf-8 -*-
"""AuctionRiskManager — 竞价超短线风控（硬编码，不可配置化）。

Lifeline for ultra-short-term auction trading.
All rules are HARDCODED — not configurable.
Python 3.6 compatible.
"""
from typing import Dict, Optional, Tuple


class AuctionRiskManager:
    """竞价超短线风控引擎。

    Hardcoded rules (non-configurable):
      1. Hard stop: -3% from entry price → immediate liquidate
      2. Take profit: +5% → full liquidate (T+1 overnight)
      3. Position cap: single stock max 10% of capital
      4. Max daily trades: 3 (auction signals are rare)
      5. Max concurrent positions: 2 (ultra-short-term focus)
      6. Daily loss limit: -5% of capital → stop trading
      7. Consecutive loss limit: 3 → stop for the day
    """

    HARD_STOP_PCT = -0.03       # -3%
    TAKE_PROFIT_PCT = 0.05      # +5%
    MAX_SINGLE_PCT = 0.10       # 10% single stock
    MAX_DAILY_TRADES = 3        # Max 3 trades/day
    MAX_POSITIONS = 2           # Max 2 concurrent positions
    DAILY_LOSS_LIMIT = -0.05    # -5% daily loss
    MAX_CONSECUTIVE_LOSSES = 3  # 3 consecutive losses → stop

    def __init__(self, initial_capital: float = 1000000.0):
        self.initial_capital = initial_capital
        self.daily_trade_count = 0
        self.consecutive_losses = 0
        self.daily_pnl = 0.0
        self.daily_pnl_pct = 0.0

    # ── Entry checks ──

    def can_open(self, current_positions: int,
                 position_pct: float) -> Tuple[bool, str]:
        """Check if a new position can be opened.

        Returns:
            (allowed, reason)
        """
        if self.daily_trade_count >= self.MAX_DAILY_TRADES:
            return False, 'MAX_DAILY_TRADES: {} reached'.format(self.MAX_DAILY_TRADES)

        if self.consecutive_losses >= self.MAX_CONSECUTIVE_LOSSES:
            return False, 'CONSECUTIVE_LOSSES: {} reached'.format(self.MAX_CONSECUTIVE_LOSSES)

        if self.daily_pnl_pct <= self.DAILY_LOSS_LIMIT:
            return False, 'DAILY_LOSS_LIMIT: {:.1f}%'.format(abs(self.daily_pnl_pct) * 100)

        if current_positions >= self.MAX_POSITIONS:
            return False, 'MAX_POSITIONS: {} reached'.format(self.MAX_POSITIONS)

        if position_pct > self.MAX_SINGLE_PCT:
            return False, 'SINGLE_PCT exceeded: {:.1f}% > {:.1f}%'.format(
                position_pct * 100, self.MAX_SINGLE_PCT * 100)

        return True, 'OK'

    # ── Exit checks ──

    def check_exit(self, entry_price: float, current_price: float,
                   peak_price: float = None) -> Optional[Dict]:
        """Check if position should be exited.

        Args:
            entry_price: Buy price.
            current_price: Current market price.
            peak_price: Highest price since entry.

        Returns:
            {'action': 'SELL', 'reason': str, 'urgency': int} or None.
        """
        pnl_pct = (current_price - entry_price) / entry_price

        # Rule 1: Hard stop -3%
        if pnl_pct <= self.HARD_STOP_PCT:
            return {
                'action': 'SELL',
                'reason': 'HARD_STOP: {:.1f}%'.format(abs(pnl_pct) * 100),
                'urgency': 2,
            }

        # Rule 2: Take profit +5%
        if pnl_pct >= self.TAKE_PROFIT_PCT:
            return {
                'action': 'SELL',
                'reason': 'TAKE_PROFIT: +{:.1f}%'.format(pnl_pct * 100),
                'urgency': 1,
            }

        return None

    # ── Position sizing ──

    def calc_position(self, score: float, total_capital: float,
                      entry_price: float) -> Tuple[int, float]:
        """Calculate position size based on signal score.

        Returns:
            (shares, capital_allocated)
        """
        # Score → position multiplier
        if score >= 85:
            pct = self.MAX_SINGLE_PCT
        elif score >= 75:
            pct = 0.08
        elif score >= 65:
            pct = 0.05
        else:
            pct = 0.03

        capital = total_capital * pct
        shares = int(capital / entry_price / 100) * 100
        if shares < 100:
            return 0, 0.0
        return shares, shares * entry_price

    # ── Daily reset ──

    def reset_daily(self):
        """Reset daily counters (call at start of each trading day)."""
        self.daily_trade_count = 0
        self.consecutive_losses = 0
        self.daily_pnl = 0.0
        self.daily_pnl_pct = 0.0

    def record_trade(self, pnl_pct: float):
        """Record a completed trade."""
        self.daily_trade_count += 1
        if pnl_pct < 0:
            self.consecutive_losses += 1
        else:
            self.consecutive_losses = 0
        self.daily_pnl_pct += pnl_pct
