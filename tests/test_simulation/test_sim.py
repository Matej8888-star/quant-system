"""Simulation module unit tests.

Run: python -m pytest tests/test_simulation/test_sim.py -v
"""
import pytest
from src.simulation.portfolio import VirtualPortfolio, Position
from src.simulation.runner import SimulationRunner


# ── Portfolio ──

def test_buy():
    pf = VirtualPortfolio(1_000_000)
    ok = pf.buy("000001", "PAB", "vcp", 10.0, 1000, "20260611")
    assert ok is True
    assert pf.cash < 1_000_000
    assert "000001" in pf.positions


def test_sell():
    pf = VirtualPortfolio()
    pf.buy("000001", "PAB", "vcp", 10.0, 1000, "20260611")
    ok = pf.sell("000001", 11.0, 1000, "TP", "20260611")
    assert ok is True
    assert len(pf.positions) == 0
    assert pf.cash > 1_000_000  # Profit + initial


def test_buy_insufficient_cash():
    pf = VirtualPortfolio(1000)
    ok = pf.buy("000001", "PAB", "vcp", 10.0, 10000, "20260611")
    assert ok is False


def test_daily_report():
    pf = VirtualPortfolio()
    pf.buy("000001", "PAB", "vcp", 10.0, 1000, "20260611")
    report = pf.get_daily_report({"000001": 11.0}, "20260611")
    assert report['positions'] == 1
    assert report['total_pnl_pct'] > 0


def test_peak_price_update():
    pf = VirtualPortfolio()
    pf.buy("000001", "PAB", "vcp", 10.0, 1000, "20260611")
    pf.update_prices({"000001": 12.0})
    assert pf.positions["000001"].peak_price == 12.0

    pf.update_prices({"000001": 9.0})
    assert pf.positions["000001"].peak_price == 12.0  # Peak preserved


def test_reset_daily():
    pf = VirtualPortfolio()
    pf.buy("000001", "PAB", "vcp", 10.0, 1000, "20260611")
    pf.reset_daily()
    assert len(pf.daily_trades) == 0


# ── Runner ──

def test_runner_init():
    runner = SimulationRunner(watchlist=["000001"])
    assert runner.watchlist == ["000001"]
    assert runner.portfolio.initial_capital == 1_000_000


def test_runner_run_once_no_qmt():
    """Run once without QMT — should skip gracefully."""
    runner = SimulationRunner()
    runner.run_once()  # Should print "QMT not connected, skip"


def test_stoploss_scan_empty():
    """No positions → no stop signals."""
    runner = SimulationRunner()
    signals = runner._scan_stoploss()
    assert len(signals) == 0


def test_risk_filter_blocks_buy_when_cannot_trade():
    """When global risk blocks trading, BUY signals filtered out."""
    from src.alert.filter import AlertSignal
    runner = SimulationRunner()
    runner.global_risk.daily_pnl_history = [-0.06]  # >5% daily loss
    runner.global_risk.current_capital = 940000
    runner.global_risk.initial_capital = 1000000

    signals = [
        AlertSignal(code="A", name="a", strategy="vcp", action="BUY",
                    price=10.0, reason="test"),
        AlertSignal(code="B", name="b", strategy="vcp", action="SELL",
                    price=9.0, reason="VCP硬止损"),
    ]
    filtered = runner._check_risk(signals)
    assert len(filtered) == 1
    assert filtered[0].action == "SELL"
