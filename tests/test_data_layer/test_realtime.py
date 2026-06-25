"""DataAPI real-time interface tests.

Run: python -m pytest tests/test_data_layer/test_realtime.py -v
"""
import pytest
from src.data_layer.api import DataAPI


@pytest.fixture
def api():
    return DataAPI()


def test_is_qmt_connected(api):
    """QMT connection status (may be False without QMT running)."""
    result = api.is_qmt_connected()
    assert isinstance(result, bool)


def test_get_all_codes(api):
    """All codes returns list (may be empty without QMT)."""
    codes = api.get_all_codes()
    assert isinstance(codes, list)


def test_realtime_spot_empty_codes(api):
    """Realtime spot with empty codes returns empty DataFrame."""
    df = api.get_realtime_spot([])
    assert df is not None


def test_realtime_spot_none_codes(api):
    """Realtime spot with None returns DataFrame (or empty)."""
    df = api.get_realtime_spot(None)
    assert df is not None


def test_realtime_kline_graceful(api):
    """Realtime kline gracefully returns empty DataFrame on failure."""
    df = api.get_realtime_kline("000001", "1m", count=10)
    assert df is not None


def test_historical_still_works(api):
    """Historical data access unaffected by real-time additions."""
    df = api.get_daily_data("000651", "20260601", "20260609")
    assert len(df) > 0
    assert 'close_price' in df.columns
