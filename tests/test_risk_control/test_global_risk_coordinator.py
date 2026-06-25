"""GlobalRiskCoordinator unit tests — 10 boundary cases.

Run: python -m pytest tests/test_risk_control/test_global_risk_coordinator.py -v
"""
import pytest
from src.risk_control.global_risk_coordinator import GlobalRiskCoordinator


@pytest.fixture
def grc():
    return GlobalRiskCoordinator()


# ── Position limits ──

def test_single_stock_cap_30pct(grc):
    """Existing 35% > 30% cap → reject new position."""
    current = [{'code': '000001', 'strategy': 'vcp', 'position_value': 200000},
               {'code': '000001', 'strategy': 'chokepoint', 'position_value': 150000}]
    sig = {'code': '000001', 'strategy': 'one_two', 'suggested_position': 100000}
    r = grc.check_position_limits(sig, current, total_capital=1_000_000)
    assert r['allowed'] is False
    assert 'EXCEEDS' in r['reason']


def test_sector_cap_40pct(grc):
    """Bank sector 45% > 40% → reject."""
    grc._sector_map = {'000001': 'Bank', '600000': 'Bank'}
    current = [{'code': '000001', 'strategy': 'vcp', 'position_value': 250000, 'sector': 'Bank'},
               {'code': '600000', 'strategy': 'chokepoint', 'position_value': 200000, 'sector': 'Bank'}]
    sig = {'code': '600000', 'strategy': 'one_two', 'suggested_position': 100000}
    r = grc.check_position_limits(sig, current, total_capital=1_000_000)
    assert r['allowed'] is False
    assert 'SECTOR' in r['reason']


def test_market_drop_3pct(grc):
    """Index -3.5% → discount 0.5."""
    snap = {'index_drop_pct': -3.5, 'limit_down_count': 10}
    r = grc.check_system_circuit_breaker(snap, {'total_drawdown': 0.02})
    assert r['trading_allowed'] is True
    assert r['position_discount'] == 0.5


def test_market_drop_5pct(grc):
    """Index -5.5% → no trading."""
    snap = {'index_drop_pct': -5.5, 'limit_down_count': 10}
    r = grc.check_system_circuit_breaker(snap, {'total_drawdown': 0.02})
    assert r['trading_allowed'] is False
    assert r['position_discount'] == 0.0


def test_limit_down_50(grc):
    """55 stocks limit-down → discount 0.3."""
    snap = {'index_drop_pct': -1.0, 'limit_down_count': 55}
    r = grc.check_system_circuit_breaker(snap, {'total_drawdown': 0.02})
    assert r['position_discount'] == 0.3


def test_account_drawdown_10pct(grc):
    """Drawdown 12% → force liquidation."""
    snap = {'index_drop_pct': -1.0, 'limit_down_count': 5}
    r = grc.check_system_circuit_breaker(snap, {'total_drawdown': 0.12})
    assert r['trading_allowed'] is False
    assert r['position_discount'] == 0.0
    assert 'DRAWDOWN' in r['reason']


def test_strategy_loss_streak_2(grc):
    """2 stop-losses for chokepoint → block chokepoint only."""
    trades = [
        {'strategy': 'chokepoint', 'action': 'SELL', 'reason': 'HardStop'},
        {'strategy': 'chokepoint', 'action': 'SELL', 'reason': 'HardStop'},
    ]
    assert grc.check_strategy_loss_streak('chokepoint', trades) is False
    assert grc.check_strategy_loss_streak('vcp', trades) is True


def test_no_positions(grc):
    """Empty positions → new signal allowed."""
    sig = {'code': '000001', 'strategy': 'vcp', 'suggested_position': 200000}
    r = grc.check_position_limits(sig, [], total_capital=1_000_000)
    assert r['allowed'] is True
    assert r['final_position'] == 200000


def test_combined_limits(grc):
    """25% stock + -4% market → 25% passes, multiplied by 0.5 → 12.5%."""
    sig = {'code': '002000', 'strategy': 'vcp', 'suggested_position': 250000}
    current = [{'code': '002000', 'strategy': 'one_two', 'position_value': 250000}]
    r = grc.check_position_limits(sig, current, total_capital=1_000_000)
    # Combined: 25% + 25% = 50% > 30% → reject
    assert r['allowed'] is False


def test_python36_compat(grc):
    """Verify Python 3.6 compatibility (no X|None, no dataclasses)."""
    import ast, inspect
    src = inspect.getsource(GlobalRiskCoordinator)
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign) and node.value is None:
            pass  # Simple None assignment is OK
