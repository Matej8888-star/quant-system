"""AutoBacktestEngine unit tests.

Run: python -m pytest tests/test_data_ops/test_auto_backtest_engine.py -v
"""
import pytest
from src.data_ops.auto_backtest_engine import (
    AutoBacktestEngine,
    WIN_RATE_MIN,
    SHARPE_MIN,
    SHARPE_BLOCK,
)


@pytest.fixture
def engine():
    return AutoBacktestEngine()


def test_run_no_signals(engine):
    """Empty run returns no_signals status."""
    result = engine.run("20260616")
    assert result["status"] == "no_signals"
    assert result["date"] == "20260616"


def test_aggregate_empty(engine):
    """Empty trades returns empty strategies dict."""
    result = engine._aggregate_by_strategy([])
    assert result == {}


def test_aggregate_single_trade(engine):
    """Single trade computes correct metrics."""
    trades = [{
        "code": "000001", "strategy": "vcp",
        "pnl_pct": 0.05, "exit_type": "close",
        "entry_price": 10.0, "exit_price": 10.5,
        "entry_date": "20260617", "exit_date": "20260624",
        "score": 75,
    }]
    result = engine._aggregate_by_strategy(trades)
    assert "vcp" in result
    v = result["vcp"]
    assert v["trades"] == 1
    assert v["win_rate"] == 1.0
    assert v["avg_pnl"] == 0.05


def test_aggregate_win_and_loss(engine):
    """Mixed trades compute blended metrics."""
    trades = [
        {"code": "A", "strategy": "vcp", "pnl_pct": 0.10, "exit_type": "close",
         "entry_price": 10, "exit_price": 11, "entry_date": "d1", "exit_date": "d6", "score": 80},
        {"code": "B", "strategy": "vcp", "pnl_pct": -0.03, "exit_type": "stop_loss",
         "entry_price": 10, "exit_price": 9.7, "entry_date": "d1", "exit_date": "d3", "score": 60},
    ]
    result = engine._aggregate_by_strategy(trades)
    v = result["vcp"]
    assert v["trades"] == 2
    assert v["win_rate"] == 0.5
    assert v["avg_win"] == 0.10
    assert v["avg_loss"] == -0.03


def test_early_warnings_win_rate(engine):
    """Low win rate triggers ADVISORY warning."""
    per_strategy = {
        "vcp": {"win_rate": 0.30, "sharpe": 0.50, "trades": 20},
    }
    rolling = {"20d": {"win_rate": 0.45, "sharpe": 0.6}}
    warnings = engine._check_early_warnings(per_strategy, rolling)
    assert any(w["metric"] == "win_rate" for w in warnings)


def test_early_warnings_sharpe_block(engine):
    """Negative Sharpe triggers BLOCKING."""
    per_strategy = {
        "vcp": {"win_rate": 0.45, "sharpe": -0.50, "trades": 20},
    }
    rolling = {}
    warnings = engine._check_early_warnings(per_strategy, rolling)
    blocking = [w for w in warnings if w["level"] == "BLOCKING"]
    assert len(blocking) > 0


def test_rolling_stats_empty(engine):
    """No history yields None for all windows."""
    rolling = engine._rolling_stats("20260616", {})
    for w in engine.WINDOWS:
        assert rolling.get("{}d".format(w)) is None


def test_thresholds_defined():
    """All early-warning constants are properly defined."""
    assert WIN_RATE_MIN == 0.40
    assert SHARPE_MIN == 0.30
    assert SHARPE_BLOCK == 0.0
