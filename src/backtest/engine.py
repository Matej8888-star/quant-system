"""CROWS 事件驱动回测核心引擎 — 严格逐bar推进，模拟真实交易时序"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from datetime import datetime, timedelta
from typing import Optional, List, Dict, Callable
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
import pandas as pd


# ═══════════════════════ Data Classes ═══════════════════════

@dataclass
class Order:
    order_id: str
    stock_code: str
    direction: str          # BUY or SELL
    price: float
    volume: int
    order_type: str = "LIMIT"
    status: str = "PENDING"  # PENDING → FILLED → CANCELLED
    filled_price: float = 0.0
    filled_volume: int = 0
    created_time: datetime = None
    filled_time: datetime = None


@dataclass
class Position:
    stock_code: str
    volume: int = 0
    available_shares: int = 0   # T+1: shares sellable today (released at market open)
    avg_cost: float = 0.0
    market_value: float = 0.0
    unrealized_pnl: float = 0.0
    realized_pnl: float = 0.0


@dataclass
class Account:
    initial_capital: float = 100000.0
    cash: float = 100000.0
    positions: Dict[str, Position] = field(default_factory=dict)
    total_value: float = 100000.0
    total_pnl: float = 0.0
    daily_pnl: float = 0.0
    trade_count: int = 0
    consecutive_losses: int = 0

    def update(self, current_prices: Dict[str, float]):
        total_mv = 0.0
        total_upnl = 0.0
        for code, pos in list(self.positions.items()):
            px = current_prices.get(code, pos.avg_cost)
            pos.market_value = pos.volume * px
            pos.unrealized_pnl = (px - pos.avg_cost) * pos.volume
            total_mv += pos.market_value
            total_upnl += pos.unrealized_pnl
        self.total_value = self.cash + total_mv
        self.total_pnl = self.total_value - self.initial_capital
        self.daily_pnl = total_upnl


@dataclass
class Trade:
    trade_id: str
    stock_code: str
    direction: str
    price: float
    volume: int
    cost: float
    time: datetime
    pnl: float = 0.0


# ═══════════════════════ Order Queue (Min-heap by time) ═══════════════════════

class OrderQueue:
    """按时间排序的订单队列"""

    def __init__(self):
        self._orders: List[Order] = []

    def push(self, order: Order):
        self._orders.append(order)

    def pop_ready(self, current_time: datetime) -> List[Order]:
        ready = [o for o in self._orders if o.status == "PENDING"]
        self._orders = [o for o in self._orders if o.status != "FILLED"]
        return ready

    def cancel_all(self):
        for o in self._orders:
            if o.status == "PENDING":
                o.status = "CANCELLED"
        self._orders.clear()

    def __len__(self):
        return len([o for o in self._orders if o.status == "PENDING"])


# ═══════════════════════ Trading Costs ═══════════════════════

class CostCalculator:
    """A股交易成本精确计算"""

    STAMP_TAX = 0.001        # 印花税(卖出)
    COMMISSION = 0.00025     # 佣金(买卖双向)
    TRANSFER_FEE = 0.00001   # 过户费(沪市)
    EXCHANGE_FEE = 0.0000487 # 经手费
    REGULATORY_FEE = 0.00002 # 证管费

    @classmethod
    def calc(cls, stock_code: str, direction: str, amount: float) -> float:
        cost = 0.0
        # 佣金 (双向, 最低5元)
        commission = max(amount * cls.COMMISSION, 5.0)
        cost += commission * (2 if direction in ("BUY", "SELL") else 1)
        # 印花税 (仅卖出)
        if direction == "SELL":
            cost += amount * cls.STAMP_TAX
        # 过户费 (仅沪市)
        if stock_code.startswith(("6", "9")):
            cost += amount * cls.TRANSFER_FEE * (2 if direction in ("BUY", "SELL") else 1)
        # 经手费 + 证管费 (双向)
        cost += amount * (cls.EXCHANGE_FEE + cls.REGULATORY_FEE) * (2 if direction in ("BUY", "SELL") else 1)
        return round(cost, 2)


# ═══════════════════════ A-Share Trading Rules ═══════════════════════

class AShareRules:
    """A股 T+1 / 涨跌停 / 停牌 规则"""

    @staticmethod
    def is_suspended(bar: 'Bar') -> bool:
        """停牌检测：成交量为0 或 OHLC 全相等且无波动"""
        if bar.volume <= 0:
            return True
        if bar.open == bar.high == bar.low == bar.close and bar.volume < 100:
            return True
        return False

    @staticmethod
    def limit_up_price(prev_close: float, is_st: bool = False) -> float:
        """涨停价"""
        rate = 0.05 if is_st else 0.10
        return round(prev_close * (1 + rate), 2)

    @staticmethod
    def limit_down_price(prev_close: float, is_st: bool = False) -> float:
        """跌停价"""
        rate = 0.05 if is_st else 0.10
        return round(prev_close * (1 - rate), 2)

    @staticmethod
    def is_limit_up(bar: 'Bar', prev_close: float, is_st: bool = False) -> bool:
        """涨停判定：当前价触及涨停价"""
        limit = AShareRules.limit_up_price(prev_close, is_st)
        return bar.close >= limit and bar.high >= limit

    @staticmethod
    def is_limit_down(bar: 'Bar', prev_close: float, is_st: bool = False) -> bool:
        """跌停判定：当前价触及跌停价"""
        limit = AShareRules.limit_down_price(prev_close, is_st)
        return bar.close <= limit and bar.low <= limit


# ═══════════════════════ Slippage Model ═══════════════════════

class SlippageModel:
    """成交量比例滑点模型"""

    def __init__(self, volume_factor: float = 0.1):
        self.factor = volume_factor

    def apply(self, price: float, direction: str, order_volume: int, market_volume: int) -> float:
        if market_volume <= 0:
            return price
        ratio = min(1.0, order_volume / (market_volume * self.factor))
        spread = price * 0.001  # Estimate 0.1% spread
        slip = spread * ratio
        return price + slip if direction == "BUY" else price - slip


# ═══════════════════════ Risk Controller (Backtest) ═══════════════════════

class BacktestRiskController:
    """回测风险控制 — 模拟实盘风控规则"""

    def __init__(self, config: dict = None):
        cfg = config or {}
        self.max_single_position_pct = cfg.get("max_single_position_pct", 20) / 100
        self.max_total_position_pct = cfg.get("max_total_position_pct", 80) / 100
        self.single_stop_loss_pct = cfg.get("single_stop_loss_pct", 5.0) / 100
        self.daily_stop_loss_pct = cfg.get("daily_stop_loss_pct", 5.0) / 100
        self.consecutive_loss_count = cfg.get("consecutive_loss_count", 3)
        self.max_daily_trades = cfg.get("max_daily_trades", 5)

    def check_open(self, account: Account, stock_code: str, price: float,
                   suggest_volume: int, market_volume: int = None) -> tuple:
        """检查开仓条件。返回 (approved, adjusted_volume, reason)"""
        # 交易频率
        if account.trade_count >= self.max_daily_trades:
            return False, 0, "MAX_DAILY_TRADES"
        # 连续亏损
        if account.consecutive_losses >= self.consecutive_loss_count:
            return False, 0, "CONSECUTIVE_LOSSES"
        # 单日亏损
        if abs(account.daily_pnl) >= account.initial_capital * self.daily_stop_loss_pct:
            return False, 0, "DAILY_STOP_LOSS"
        # 总仓位
        target_amount = suggest_volume * price
        max_allowed_amount = account.initial_capital * self.max_total_position_pct
        current_mv = sum(p.market_value for p in account.positions.values())
        available = max_allowed_amount - current_mv
        if target_amount > available:
            suggest_volume = max(0, int(available / price))
            if suggest_volume == 0:
                return False, 0, "TOTAL_POSITION_FULL"
        # 单票仓位
        max_single_amount = account.initial_capital * self.max_single_position_pct
        if target_amount > max_single_amount:
            suggest_volume = min(suggest_volume, int(max_single_amount / price))

        return True, suggest_volume, "APPROVED"

    def check_stop_loss(self, position: Position, current_price: float) -> bool:
        """检查单笔止损"""
        if position.volume <= 0:
            return False
        pnl_pct = (current_price - position.avg_cost) / position.avg_cost
        return pnl_pct <= -self.single_stop_loss_pct


# ═══════════════════════ Event-Driven Engine ═══════════════════════

@dataclass
class Bar:
    """单根K线数据"""
    time: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int


class BacktestEngine:
    """事件驱动回测核心引擎"""

    def __init__(self, initial_capital: float = 100000.0, config: dict = None):
        self.initial_capital = initial_capital
        self.config = config or {}
        self.account = Account(initial_capital=initial_capital, cash=initial_capital)
        cfg = config or {}
        self.risk = BacktestRiskController(cfg.get("risk_control", {}))
        self.slippage = SlippageModel(cfg.get("slippage", {}).get("volume_factor", 0.1))
        self.orders = OrderQueue()
        self.trades: List[Trade] = []
        self.trade_id_counter = 0

        # State
        self._current_time: Optional[datetime] = None
        self._current_bar: Optional[Bar] = None
        self._data: Dict[str, pd.DataFrame] = {}
        self._bar_iterators: Dict[str, int] = {}
        self._signals: List[dict] = []
        self._strategy: Optional[Callable] = None
        self._daily_reset_date: Optional[datetime] = None

        # Future function guard
        self._max_allowed_time: Optional[datetime] = None

    def load_data(self, data: Dict[str, pd.DataFrame]):
        """加载K线数据 {code: DataFrame with time,open,high,low,close,volume}"""
        self._data = {}
        for code, df in data.items():
            if df is None or df.empty:
                continue
            df = df.sort_values("time").reset_index(drop=True)
            if not isinstance(df["time"].iloc[0], datetime):
                df["time"] = pd.to_datetime(df["time"])
            self._data[code] = df
            self._bar_iterators[code] = 0

    def register_strategy(self, strategy_fn: Callable):
        """注册策略函数。策略接收 (engine, bar_dict) 返回 signals"""
        self._strategy = strategy_fn

    def run(self, start_date: str = None, end_date: str = None) -> List[Trade]:
        """执行回测"""
        # Build unified timeline
        all_times = set()
        for code, df in self._data.items():
            for t in df["time"]:
                all_times.add(t)
        timeline = sorted(all_times)
        if start_date:
            timeline = [t for t in timeline if t >= pd.Timestamp(start_date)]
        if end_date:
            timeline = [t for t in timeline if t <= pd.Timestamp(end_date)]

        for current_time in timeline:
            self._current_time = current_time
            self._max_allowed_time = current_time  # Must NOT access data after this

            # Daily reset (T+1 release + counter reset)
            if self._daily_reset_date is None or current_time.date() > self._daily_reset_date:
                self.account.trade_count = 0
                self.account.daily_pnl = 0.0
                self._daily_reset_date = current_time.date()
                # T+1: release shares bought yesterday for selling today
                for pos in self.account.positions.values():
                    pos.available_shares = pos.volume

            # Collect current bar for each stock
            bar_dict = {}
            for code, df in self._data.items():
                idx = self._bar_iterators.get(code, 0)
                if idx < len(df) and df["time"].iloc[idx] == current_time:
                    bar = Bar(
                        time=current_time,
                        open=df["open"].iloc[idx],
                        high=df["high"].iloc[idx],
                        low=df["low"].iloc[idx],
                        close=df["close"].iloc[idx],
                        volume=int(df["volume"].iloc[idx]),
                    )
                    self._bar_iterators[code] = idx + 1
                    # Skip suspended stocks
                    if not AShareRules.is_suspended(bar):
                        bar_dict[code] = bar

            if not bar_dict:
                continue

            # Execute pending orders with current bar's close price
            self._execute_pending_orders(bar_dict)

            # Run strategy
            if self._strategy:
                signals = self._strategy(self, bar_dict)
                if signals:
                    for sig in signals:
                        self._process_signal(sig, bar_dict)

            # Update account with current prices
            prices = {code: bar.close for code, bar in bar_dict.items()}
            self.account.update(prices)

        return self.trades

    def _process_signal(self, signal: dict, bar_dict: Dict[str, Bar]):
        """处理交易信号"""
        code = signal["stock_code"]
        direction = signal.get("direction", "BUY")
        price = signal.get("price", bar_dict[code].close if code in bar_dict else 0)
        volume = signal.get("volume", 100)
        sig_type = signal.get("type", "MARKET")

        if direction == "BUY":
            # Limit-up check: reject buy at limit-up (cannot buy at ceiling)
            if code in bar_dict:
                bar = bar_dict[code]
                # Estimate prev_close from open (simplified; real impl would track it)
                if bar.close >= bar.open * 1.09 and bar.high >= bar.open * 1.09:
                    return  # Likely limit-up, skip

            approved, adj_vol, reason = self.risk.check_open(
                self.account, code, price, volume,
                bar_dict[code].volume if code in bar_dict else None
            )
            if not approved:
                return

            volume = adj_vol
            # Apply slippage
            market_vol = bar_dict[code].volume if code in bar_dict else volume * 10
            exec_price = self.slippage.apply(price, "BUY", volume, market_vol)

            # Calculate cost
            amount = exec_price * volume
            cost = CostCalculator.calc(code, "BUY", amount)
            total = amount + cost

            if self.account.cash < total:
                max_vol = int(self.account.cash / (exec_price * 1.001))
                if max_vol <= 0:
                    return
                volume = max_vol
                amount = exec_price * volume
                cost = CostCalculator.calc(code, "BUY", amount)
                total = amount + cost

            # Execute buy
            if code not in self.account.positions:
                self.account.positions[code] = Position(stock_code=code)
            pos = self.account.positions[code]
            new_total_cost = pos.avg_cost * pos.volume + exec_price * volume
            pos.volume += volume
            pos.avg_cost = new_total_cost / pos.volume if pos.volume > 0 else 0
            self.account.cash -= total
            self.account.trade_count += 1

            self.trade_id_counter += 1
            self.trades.append(Trade(
                trade_id=f"T{self.trade_id_counter:06d}",
                stock_code=code, direction="BUY", price=exec_price,
                volume=volume, cost=cost, time=self._current_time,
            ))

        elif direction == "SELL":
            if code not in self.account.positions:
                return
            pos = self.account.positions[code]
            if pos.volume <= 0:
                return

            # T+1 check: only sell shares that were bought before today
            if pos.available_shares <= 0:
                return  # All shares bought today, cannot sell

            # Limit-down check: reject sell at limit-down (cannot sell at floor)
            if code in bar_dict:
                bar = bar_dict[code]
                if bar.close <= bar.open * 0.91 and bar.low <= bar.open * 0.91:
                    return  # Likely limit-down, skip

            sell_vol = min(volume, pos.volume)
            # T+1: further restrict to available (unlocked) shares
            sell_vol = min(sell_vol, pos.available_shares)

            market_vol = bar_dict[code].volume if code in bar_dict else sell_vol * 10
            exec_price = self.slippage.apply(price, "SELL", sell_vol, market_vol)

            amount = exec_price * sell_vol
            cost = CostCalculator.calc(code, "SELL", amount)

            pnl = (exec_price - pos.avg_cost) * sell_vol
            pos.volume -= sell_vol
            pos.available_shares -= sell_vol
            pos.realized_pnl += pnl
            self.account.cash += amount - cost
            self.account.consecutive_losses = 0 if pnl > 0 else self.account.consecutive_losses + 1

            if pos.volume == 0:
                del self.account.positions[code]

            self.trade_id_counter += 1
            self.trades.append(Trade(
                trade_id=f"T{self.trade_id_counter:06d}",
                stock_code=code, direction="SELL", price=exec_price,
                volume=sell_vol, cost=cost, time=self._current_time,
                pnl=pnl - cost,
            ))

    def _execute_pending_orders(self, bar_dict: Dict[str, Bar]):
        pass  # Market orders execute immediately; limit orders would be checked here

    def get_equity_curve(self) -> pd.DataFrame:
        """从交易记录推算权益曲线"""
        if not self.trades:
            return pd.DataFrame(columns=["time", "equity"])
        equity = self.initial_capital
        rows = [{"time": self.trades[0].time, "equity": equity}]
        for t in self.trades:
            equity += t.pnl if t.direction == "SELL" else 0
            rows.append({"time": t.time, "equity": equity})
        return pd.DataFrame(rows)

    def get_summary(self) -> dict:
        return {
            "total_trades": len(self.trades),
            "final_equity": self.account.total_value,
            "total_return_pct": (self.account.total_value - self.initial_capital) / self.initial_capital * 100,
            "win_rate": sum(1 for t in self.trades if t.pnl > 0) / max(1, len([t for t in self.trades if t.direction == "SELL"])) * 100,
        }
