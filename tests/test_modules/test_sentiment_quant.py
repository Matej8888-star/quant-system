"""Sentiment Quantifier unit tests.

Run: python -m pytest tests/test_modules/test_sentiment_quant.py -v
"""
import pytest
from src.modules.sentiment_quant import (
    calculate_sentiment, get_limit_up_down, get_zt_ratio,
    get_position_cap_for_sentiment, SENTIMENT_TIERS,
)


def test_hot_sentiment():
    r = calculate_sentiment(100, 5)
    assert r['tier'] == 'hot'
    assert r['position_cap'] == 0.90


def test_normal_sentiment():
    r = calculate_sentiment(40, 5)
    assert r['tier'] == 'normal'
    assert r['position_cap'] == 0.60


def test_cautious_sentiment():
    r = calculate_sentiment(15, 5)
    assert r['tier'] == 'cautious'
    assert r['position_cap'] == 0.30


def test_freezing_sentiment():
    r = calculate_sentiment(4, 5)
    assert r['tier'] == 'freezing'
    assert r['position_cap'] == 0.10


def test_deep_freeze_sentiment():
    r = calculate_sentiment(2, 10)
    assert r['tier'] == 'deep_freeze'
    assert r['position_cap'] == 0.05


def test_no_limit_down():
    r = calculate_sentiment(50, 0)
    assert r['tier'] == 'hot'
    assert r['ratio'] == 999.0


def test_break_rate_downgrade():
    r = calculate_sentiment(100, 5, break_rate=0.4)
    assert r['tier'] == 'normal'  # downgraded from hot
    assert r.get('break_adjusted') is True


def test_zt_ratio():
    assert get_zt_ratio(50, 10) == 5.0
    assert get_zt_ratio(10, 0) == 10.0
    assert get_zt_ratio(0, 0) == 1.0


def test_get_limit_up_down_no_data():
    lu, ld = get_limit_up_down()
    assert lu == 0
    assert ld == 0


def test_position_cap_hook():
    r = calculate_sentiment(40, 5)
    assert get_position_cap_for_sentiment(r) == 0.60


def test_tiers_complete():
    assert len(SENTIMENT_TIERS) == 5
    for name, cfg in SENTIMENT_TIERS.items():
        assert 'position_cap' in cfg
        assert 'label' in cfg
