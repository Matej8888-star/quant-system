"""AuctionDataAdapter unit tests.

Run: python -m pytest tests/test_data_layer/test_auction_data_adapter.py -v
"""
import pytest
from src.data_layer.auction_data_adapter import AuctionDataAdapter


@pytest.fixture
def ada():
    return AuctionDataAdapter()


def test_qmt_not_available_defaults_false(ada):
    assert ada.is_qmt_available() is False
    assert ada.has_l2() is False


def test_fetch_auction_ticks_empty_no_qmt(ada):
    ticks = ada.fetch_auction_ticks(['000001', '600519'])
    assert ticks == {}


def test_fetch_prev_close_returns_float(ada):
    px = ada.fetch_prev_close('000001')
    assert isinstance(px, float)


def test_fetch_vol_5d_avg_returns_float(ada):
    vol = ada.fetch_vol_5d_avg('000001')
    assert isinstance(vol, float)


def test_get_level2_cancel_returns_none(ada):
    assert ada.get_level2_cancel_data(['000001']) is None


def test_get_dragon_tiger_returns_none(ada):
    assert ada.get_dragon_tiger_data('20260615') is None


def test_degradation_logic_price_stability(ada):
    """No L2 → price stability proxy."""
    result = ada.degradation_price_stability(
        auction_open=10.5, yesterday_close=10.0
    )
    assert result > 0
    assert result <= 10.0
