"""CROWS 回测引擎单元测试"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from src.backtest.engine import (
    BacktestEngine, CostCalculator, SlippageModel,
    BacktestRiskController, Account, Order, Trade, Position
)
from src.backtest.performance import PerformanceAnalyzer
from src.backtest.future_detector import FutureDetector, TimeGuard, FutureDataError
from src.backtest.overfit_detector import OverfitDetector
from src.backtest.optimizer import ParameterOptimizer


# ── Test Fixtures ──

def make_test_data(n_bars: int = 200, n_stocks: int = 3):
    """Generate synthetic OHLCV data"""
    np.random.seed(42)
    times = [datetime(2024, 1, 1) + timedelta(days=i) for i in range(n_bars)]
    data = {}
    for s in range(n_stocks):
        code = f"00000{s+1}"
        close = 10 + np.cumsum(np.random.normal(0.02, 0.5, n_bars))
        data[code] = pd.DataFrame({
            "time": times,
            "open": close + np.random.normal(0, 0.1, n_bars),
            "high": close + np.abs(np.random.normal(0.3, 0.1, n_bars)),
            "low": close - np.abs(np.random.normal(0.3, 0.1, n_bars)),
            "close": close,
            "volume": np.random.randint(10000, 100000, n_bars),
        })
    return data


def simple_strategy(engine, bar_dict):
    """Simple test strategy: buy on first bar, sell on last bar"""
    signals = []
    for code, bar in bar_dict.items():
        pos = engine.account.positions.get(code)
        if not pos or pos.volume == 0:
            signals.append({
                "stock_code": code, "direction": "BUY",
                "price": bar.close, "volume": 1000, "type": "MARKET",
            })
        elif bar.close > 12.0:
            signals.append({
                "stock_code": code, "direction": "SELL",
                "price": bar.close, "volume": pos.volume, "type": "MARKET",
            })
    return signals


# ── Engine Tests ──

class TestBacktestEngine:

    def test_load_data(self):
        engine = BacktestEngine()
        data = make_test_data(10)
        engine.load_data(data)
        assert len(engine._data) == 3

    def test_run_produces_trades(self):
        engine = BacktestEngine()
        engine.load_data(make_test_data(50, 1))
        engine.register_strategy(simple_strategy)
        trades = engine.run()
        assert len(trades) > 0

    def test_account_updates(self):
        engine = BacktestEngine(initial_capital=100000)
        engine.load_data(make_test_data(50, 1))
        engine.register_strategy(simple_strategy)
        engine.run()
        assert engine.account.total_value != 100000  # Changed due to trading

    def test_cost_calculation_buy(self):
        cost = CostCalculator.calc("600519", "BUY", 100000)
        assert cost > 0
        assert cost < 200  # Reasonable for 100k trade

    def test_cost_calculation_sell(self):
        cost_buy = CostCalculator.calc("600519", "BUY", 100000)
        cost_sell = CostCalculator.calc("600519", "SELL", 100000)
        assert cost_sell > cost_buy  # Stamp tax on sell

    def test_slippage_buy_increases_price(self):
        model = SlippageModel(0.1)
        slipped = model.apply(10.0, "BUY", 1000, 100000)
        assert slipped >= 10.0

    def test_slippage_sell_decreases_price(self):
        model = SlippageModel(0.1)
        slipped = model.apply(10.0, "SELL", 1000, 100000)
        assert slipped <= 10.0

    def test_risk_controller_rejects_consecutive_losses(self):
        risk = BacktestRiskController({"consecutive_loss_count": 3})
        acct = Account(initial_capital=100000, cash=100000)
        acct.consecutive_losses = 3
        ok, vol, reason = risk.check_open(acct, "000001", 10.0, 1000)
        assert not ok
        assert "CONSECUTIVE" in reason

    def test_risk_controller_max_trades(self):
        risk = BacktestRiskController({"max_daily_trades": 5})
        acct = Account(initial_capital=100000, cash=100000)
        acct.trade_count = 5
        ok, vol, reason = risk.check_open(acct, "000001", 10.0, 1000)
        assert not ok

    def test_risk_controller_stop_loss(self):
        risk = BacktestRiskController({"single_stop_loss_pct": 5.0})
        pos = Position(stock_code="000001", volume=1000, avg_cost=10.0)
        assert not risk.check_stop_loss(pos, 9.6)  # -4%, not triggered
        assert risk.check_stop_loss(pos, 9.4)       # -6%, triggered


# ── Performance Tests ──

class TestPerformance:

    def test_basic_metrics(self):
        trades = [
            Trade("T1", "000001", "SELL", 10.0, 100, 5.0, datetime(2024, 1, 10), pnl=500),
            Trade("T2", "000001", "SELL", 10.0, 100, 5.0, datetime(2024, 1, 20), pnl=-200),
        ]
        perf = PerformanceAnalyzer(trades, 100000)
        r = perf.report()
        assert r["total_return_pct"] == 0.3
        assert r["win_rate_pct"] == 50.0
        assert r["closed_trades"] == 2

    def test_sharpe_positive(self):
        np.random.seed(1)
        trades = []
        for i in range(100):
            trades.append(Trade(f"T{i}", "000001", "SELL", 10.0, 100, 1.0,
                                datetime(2024, 1, 1) + timedelta(days=i), pnl=np.random.normal(50, 100)))
        perf = PerformanceAnalyzer(trades, 100000)
        assert perf.sharpe_ratio() > 0


# ── Future Detector Tests ──

class TestFutureDetector:

    def test_time_isolation_passes(self):
        fd = FutureDetector()
        now = datetime(2024, 6, 1, 10, 0)
        assert fd.check_time_isolation(now, datetime(2024, 6, 1, 9, 59), "test")

    def test_time_isolation_fails_future(self):
        fd = FutureDetector()
        now = datetime(2024, 6, 1, 10, 0)
        assert not fd.check_time_isolation(now, datetime(2024, 6, 1, 10, 1), "test")
        assert len(fd.warnings) == 1

    def test_shuffle_validation_normal(self):
        fd = FutureDetector()
        np.random.seed(123)
        trades = []
        for i in range(20):
            trades.append(Trade(f"T{i}", "000001", "SELL", 10.0, 100, 1.0,
                                datetime(2024, 1, 1) + timedelta(days=i),
                                pnl=np.random.uniform(-500, 500)))
        result = fd.shuffle_validation(trades, [])
        # Random P&L with wide variance: shuffling should change totals enough
        assert not result.get("suspicious", True) or result.get("pnl_change_pct", 0) < 50

    def test_time_guard_raises_on_future(self):
        guard = TimeGuard()
        guard.set_time(datetime(2024, 6, 1, 10, 0))
        with pytest.raises(FutureDataError):
            guard.assert_no_future(datetime(2024, 6, 1, 10, 1), "test context")


# ── Overfit Detector Tests ──

class TestOverfitDetector:

    def test_check_split_basic(self):
        detector = OverfitDetector(train_ratio=0.7, min_trades_out=5)
        data = make_test_data(100, 1)
        result = detector.check_split(simple_strategy, data)
        assert result.sharpe_ratio >= 0  # Returns valid ratio

    def test_rolling_consistency(self):
        detector = OverfitDetector()
        data = make_test_data(200, 1)
        consistency = detector.check_rolling(data, simple_strategy, window_years=1, step_months=1)
        assert 0 <= consistency <= 1.5  # 1 - CV, could be slightly >1 with small samples


# ── Optimizer Tests ──

class TestOptimizer:

    def test_grid_search(self):
        opt = ParameterOptimizer()
        param_space = {"max_single_position_pct": [30, 50]}
        data = make_test_data(120, 1)

        def strat(engine, bar_dict):
            signals = []
            for code, bar in bar_dict.items():
                pos = engine.account.positions.get(code)
                if not pos or pos.volume == 0:
                    signals.append({"stock_code": code, "direction": "BUY",
                                    "price": bar.close, "volume": 500, "type": "MARKET"})
                elif bar.close > 11.0:
                    signals.append({"stock_code": code, "direction": "SELL",
                                    "price": bar.close, "volume": pos.volume, "type": "MARKET"})
            return signals

        result = opt.optimize(strat, data, param_space, method="grid")
        assert "best_params" in result



if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
