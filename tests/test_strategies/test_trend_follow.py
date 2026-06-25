"""Trend Follow strategy unit tests.

Run: python -m pytest tests/test_strategies/test_trend_follow.py -v
"""
import pytest
import pandas as pd
import numpy as np
from src.strategies.trend_follow import TrendFollowStrategy, StrategyConfig


@pytest.fixture
def strategy():
    return TrendFollowStrategy(StrategyConfig(name="trend_follow", min_score=50))


def _make_uptrend(n=150):
    """Generate a steady uptrend with MA20>MA60>MA120."""
    np.random.seed(1)
    close = 10 + np.cumsum(np.random.normal(0.05, 0.15, n))
    close = np.maximum(close, 1)  # No negative prices
    dates = pd.date_range('2025-01-01', periods=n, freq='B')
    df = pd.DataFrame({
        'open_price': close * 0.99,
        'high_price': close * 1.02,
        'low_price': close * 0.98,
        'close_price': close,
        'volume': [100000] * n,
    }, index=dates)
    return df


def test_trend_identify_uptrend(strategy):
    df = _make_uptrend(150)
    assert strategy.trend_identify(df) is True


def test_trend_identify_downtrend(strategy):
    # Reverse: downtrend
    df = _make_uptrend(150)
    df['close_price'] = df['close_price'].iloc[::-1].values
    assert strategy.trend_identify(df) is False


def test_trend_identify_short_data(strategy):
    df = _make_uptrend(50)
    assert strategy.trend_identify(df) is False


def test_volume_confirm(strategy):
    df = _make_uptrend(150)
    # Last bar: high volume + bullish candle
    df.loc[df.index[-1], 'volume'] = 200000  # 2x avg
    df.loc[df.index[-1], 'open_price'] = 10.0
    df.loc[df.index[-1], 'close_price'] = 10.3  # +3% body
    assert strategy.volume_confirm(df) is True


def test_volume_confirm_low_volume(strategy):
    df = _make_uptrend(150)
    df.loc[df.index[-1], 'volume'] = 50000  # 0.5x avg
    assert strategy.volume_confirm(df) is False


def test_pullback_entry_near_ma20(strategy):
    df = _make_uptrend(150)
    # Force price to be near MA20
    ma20 = df['close_price'].rolling(20).mean().iloc[-1]
    df.loc[df.index[-1], 'low_price'] = ma20 * 0.99  # within 1% of MA20
    entry = strategy.pullback_entry(df)
    assert entry is not None


def test_band_stop(strategy):
    df = _make_uptrend(150)
    stop = strategy.band_stop(df, 12.0)
    assert stop < 12.0
    assert stop > 0


def test_score_uptrend(strategy):
    df = _make_uptrend(150)
    s = strategy.trend_score(df)
    assert s >= 30  # At minimum gets MA alignment
