"""Signal Aggregator unit tests.

Run: python -m pytest tests/test_strategies/test_aggregator.py -v
"""
import pytest
from src.strategies.aggregator import SignalAggregator
from stock_monitor.strategy.base import Signal


@pytest.fixture
def agg():
    return SignalAggregator()


def test_empty_data(agg):
    result = agg.scan_all({})
    assert len(result) == 0


def test_resolve_conflict_retreat_wins_over_vcp(agg):
    """Same stock: retreat priority 2 beats vcp priority 4."""
    signals = [
        Signal(code="TEST001", strategy="vcp", score=75, action="BUY",
               reason="VCP信号"),
        Signal(code="TEST001", strategy="retreat", score=80, action="BUY",
               reason="Retreat信号"),
    ]
    resolved = agg._resolve_conflicts(signals)
    assert len(resolved) == 1
    assert resolved[0].strategy == "retreat"


def test_resolve_conflict_one_two_wins(agg):
    """one_two (priority 1) beats everything."""
    signals = [
        Signal(code="X", strategy="vcp", score=90, action="BUY", reason=""),
        Signal(code="X", strategy="one_two", score=70, action="BUY", reason=""),
    ]
    resolved = agg._resolve_conflicts(signals)
    assert resolved[0].strategy == "one_two"


def test_no_conflict_different_codes(agg):
    signals = [
        Signal(code="A", strategy="vcp", score=80, action="BUY", reason=""),
        Signal(code="B", strategy="one_two", score=70, action="BUY", reason=""),
        Signal(code="C", strategy="retreat", score=75, action="BUY", reason=""),
    ]
    resolved = agg._resolve_conflicts(signals)
    assert len(resolved) == 3


def test_score_to_grade(agg):
    assert agg._score_to_grade(90) == 'S'
    assert agg._score_to_grade(75) == 'A'
    assert agg._score_to_grade(60) == 'B'
    assert agg._score_to_grade(45) == 'C'
    assert agg._score_to_grade(20) == 'D'


def test_generate_report(agg):
    signals = [
        Signal(code="000001", strategy="vcp", score=80, action="BUY",
               reason="VCP breakout"),
        Signal(code="600519", strategy="retreat", score=75, action="BUY",
               reason="Retreat pullback"),
    ]
    report = agg.generate_report(signals)
    assert "Daily Signal Report" in report
    assert "000001" in report
    assert "600519" in report
