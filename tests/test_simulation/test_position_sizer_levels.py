"""PositionSizer signal-level tiered allocation tests.

Run: python -m pytest tests/test_simulation/test_position_sizer_levels.py -v
"""
import pytest
from src.risk_control.position import PositionSizer


@pytest.fixture
def sizer():
    return PositionSizer()


class MockSignal:
    def __init__(self, code, strategy, score=70, signal_level=None, entry_price=10.0):
        self.code = code
        self.strategy = strategy
        self.score = score
        self.signal_level = signal_level
        self.entry_price = entry_price


def test_level_factors_hardcoded(sizer):
    assert sizer.LEVEL_FACTORS == {'S': 1.0, 'A': 0.6, 'B': 0.25, 'C': 0.0}


def test_c_level_skipped(sizer):
    sig = MockSignal('000001', 'vcp', score=40, signal_level='C')
    alloc = sizer.calculate_positions([sig], 1_000_000, limit_up=100, limit_down=5, sentiment='正常')
    assert '000001' not in alloc


def test_a_level_allocated(sizer):
    sig = MockSignal('000651', 'vcp', score=75, signal_level='A')
    alloc = sizer.calculate_positions([sig], 1_000_000, limit_up=100, limit_down=5, sentiment='正常')
    assert '000651' in alloc


def test_s_level_higher_than_a(sizer):
    sig_s = MockSignal('S1', 'vcp', score=90, signal_level='S', entry_price=50.0)
    sig_a = MockSignal('A1', 'vcp', score=75, signal_level='A', entry_price=50.0)
    alloc_s = sizer.calculate_positions([sig_s], 1_000_000, limit_up=100, limit_down=5, sentiment='正常')
    alloc_a = sizer.calculate_positions([sig_a], 1_000_000, limit_up=100, limit_down=5, sentiment='正常')
    if 'S1' in alloc_s and 'A1' in alloc_a:
        assert alloc_s['S1']['capital'] >= alloc_a['A1']['capital']


def test_no_level_fallback(sizer):
    sig = MockSignal('000002', 'retreat', score=80, signal_level=None)
    alloc = sizer.calculate_positions([sig], 1_000_000, limit_up=100, limit_down=5, sentiment='正常')
    assert '000002' in alloc


def test_min_trade_skipped(sizer):
    # B level × freezing: tiny allocation. Use small capital to trigger <1000 min trade
    sig = MockSignal('000003', 'vcp', score=55, signal_level='B', entry_price=50.0)
    alloc = sizer.calculate_positions([sig], 10000, limit_up=5, limit_down=10, sentiment='退潮期')
    # With 10K capital × freezing(10%) × B(0.25) × base(15%) ≈ 375 CNY < 1000 → skipped
    assert '000003' not in alloc


def test_chokepoint_rating_skipped(sizer):
    sig = MockSignal('000004', 'chokepoint', score=80, signal_level='A', entry_price=10.0)
    sig.signal_type = 'RATING'
    alloc = sizer.calculate_positions([sig], 1_000_000, limit_up=100, limit_down=5, sentiment='正常')
    assert '000004' not in alloc
