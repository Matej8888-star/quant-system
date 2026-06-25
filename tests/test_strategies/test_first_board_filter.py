"""FirstBoardFilter + LHJValuationEngine unit tests.

Run: python -m pytest tests/test_strategies/test_first_board_filter.py -v
"""
import pytest
from src.strategies.auction_one_two import FirstBoardFilter
from src.engines.lhj_valuation_engine import LHJValuationEngine


@pytest.fixture
def fbf():
    return FirstBoardFilter()


@pytest.fixture
def lhj():
    return LHJValuationEngine()


# ── Test data helpers ──

def _make_info(**kw):
    """Build a test board_info dict with defaults."""
    d = {
        'name': 'TestStock', 'close': 25.0, 'high': 26.0, 'low': 24.0,
        'open': 24.5, 'volume': 200000, 'prev_close': 24.0,
        'float_mcap': 50.0, 'total_shares': 5e8, 'float_shares': 3e8,
        'avg_vol_5d': 100000, 'board_time': '100000', 'sector': 'test',
    }
    d.update(kw)
    return d


_SECTOR = {'test': {'limit_ups': 5}}


# ── FirstBoardFilter tests ──

def test_solid_board_passes(fbf):
    info = _make_info(close=25.0, high=26.0)
    r = fbf.filter('000001', info, _SECTOR)
    assert r is not None
    assert r['score'] > 0


def test_one_word_board_rejected(fbf):
    info = _make_info(high=25.0, close=25.0, open=25.0)
    r = fbf.filter('000001', info, _SECTOR)
    assert r is None


def test_st_stock_rejected(fbf):
    info = _make_info(name='*ST_Test')
    r = fbf.filter('000001', info, _SECTOR)
    assert r is None


def test_chi_next_rejected(fbf):
    info = _make_info()
    r = fbf.filter('688001', info, _SECTOR)
    assert r is None


def test_large_float_cap_rejected(fbf):
    info = _make_info(float_mcap=500.0)
    r = fbf.filter('000001', info, _SECTOR)
    assert r is None


def test_float_cap_20_80_scores_5(fbf):
    info = _make_info(float_mcap=50.0)
    assert fbf._float_cap_score(50.0) == 5.0


def test_board_time_early_scores_15(fbf):
    info = _make_info(board_time='100000')
    assert fbf._board_time_score(info) == 15.0


# ── LHJ tests ──

def test_lhj_calculate_returns_dict(lhj):
    r = lhj.calculate('000001')
    assert 'lhj_value' in r
    assert 'rejected' in r
    assert 'score' in r


def test_lhj_loss_making_rejected(lhj):
    # Force BPS=0, EPS=0 → lhj_value=0 → rejected
    lhj._finance_cache['999999'] = {'bps': 0.0, 'eps': 0.0, 'net_profit': 0.0, 'total_shares': 0.0}
    r = lhj.calculate('999999')
    assert r['rejected'] is True
    assert r['score'] == 0
