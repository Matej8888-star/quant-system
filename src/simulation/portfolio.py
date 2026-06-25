"""Virtual Portfolio — paper-trading account with P&L tracking."""

from dataclasses import dataclass, field
from typing import Dict, List, Optional
from datetime import datetime


@dataclass
class Position:
    code: str
    name: str
    strategy: str
    shares: int
    cost_price: float
    peak_price: float
    sold_50pct: bool = False
    entry_date: str = ""

    def market_value(self, current_price: Optional[float] = None) -> float:
        px = current_price if current_price is not None else self.cost_price
        return self.shares * px

    def pnl_pct(self, current_price: float) -> float:
        return (current_price - self.cost_price) / self.cost_price


class VirtualPortfolio:
    """Paper-trading account with commission, stamp tax, daily reporting.

    Initial capital: 1,000,000 CNY.
    """

    def __init__(self, initial_capital: float = 1_000_000.0):
        self.initial_capital = initial_capital
        self.cash = initial_capital
        self.positions: Dict[str, Position] = {}
        self.daily_trades: List[dict] = []
        self.total_commission: float = 0.0

    # ── Trade ──

    def buy(self, code: str, name: str, strategy: str,
            price: float, shares: int, date: str) -> bool:
        """Buy shares. Returns True if executed."""
        amount = price * shares
        commission = max(amount * 0.00025, 5.0)  # 万2.5 佣金，最低5元
        total = amount + commission
        if total > self.cash:
            return False

        self.cash -= total
        self.total_commission += commission

        if code in self.positions:
            return False  # No averaging for simplicity

        self.positions[code] = Position(
            code=code, name=name, strategy=strategy,
            shares=shares, cost_price=price,
            peak_price=price, entry_date=date,
        )
        self.daily_trades.append({
            'date': date, 'code': code, 'action': 'BUY',
            'price': price, 'shares': shares, 'commission': commission,
        })
        return True

    def sell(self, code: str, price: float, shares: int,
             reason: str, date: str) -> bool:
        """Sell shares. Returns True if executed."""
        if code not in self.positions:
            return False

        pos = self.positions[code]
        if shares > pos.shares:
            shares = pos.shares

        amount = price * shares
        commission = max(amount * 0.00025, 5.0)
        stamp = amount * 0.001  # 印花税 0.1%
        total_fee = commission + stamp

        self.cash += amount - total_fee
        self.total_commission += commission

        pos.shares -= shares
        if pos.shares == 0:
            del self.positions[code]
        else:
            pos.sold_50pct = True

        self.daily_trades.append({
            'date': date, 'code': code, 'action': 'SELL',
            'price': price, 'shares': shares,
            'commission': commission, 'stamp': stamp, 'reason': reason,
        })
        return True

    # ── Price Update ──

    def update_prices(self, price_dict: Dict[str, float]):
        for code, pos in self.positions.items():
            if code in price_dict:
                px = price_dict[code]
                if px > pos.peak_price:
                    pos.peak_price = px

    # ── Valuation ──

    def total_value(self, price_dict: Optional[Dict[str, float]] = None) -> float:
        pos_value = 0.0
        if price_dict:
            for code, pos in self.positions.items():
                pos_value += pos.shares * price_dict.get(code, pos.cost_price)
        else:
            for pos in self.positions.values():
                pos_value += pos.shares * pos.cost_price
        return self.cash + pos_value

    def total_pnl_pct(self, price_dict: Optional[Dict[str, float]] = None) -> float:
        value = self.total_value(price_dict)
        return (value - self.initial_capital) / self.initial_capital

    # ── Report ──

    def get_daily_report(self, price_dict: Dict[str, float], date: str) -> dict:
        value = self.total_value(price_dict)
        pnl = value - self.initial_capital
        return {
            'date': date,
            'cash': round(self.cash, 2),
            'position_value': round(value - self.cash, 2),
            'total_value': round(value, 2),
            'total_pnl': round(pnl, 2),
            'total_pnl_pct': round(self.total_pnl_pct(price_dict) * 100, 2),
            'positions': len(self.positions),
            'trades': len(self.daily_trades),
            'commission': round(self.total_commission, 2),
        }

    def reset_daily(self):
        self.daily_trades = []
