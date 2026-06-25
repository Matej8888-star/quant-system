"""Risk control module unit tests.

Run: python -m pytest tests/test_risk_control/test_risk.py -v
"""
import pytest
from src.risk_control.position import PositionSizer
from src.risk_control.stoploss import StopLossTakeProfit
from src.risk_control.global_risk import GlobalRiskManager


# ── Position Sizer ──

def test_sentiment_freezing():
    sizer = PositionSizer()
    assert sizer.calculate_market_sentiment(10, 10) == 'freezing'
    assert sizer.get_total_position_limit('freezing') == 0.10


def test_sentiment_hot():
    sizer = PositionSizer()
    assert sizer.calculate_market_sentiment(100, 5) == 'hot'
    # 2026-06-15: aligned with sentiment_quant (hot=90%)
    assert sizer.get_total_position_limit('hot') == 0.90


def test_sentiment_normal():
    sizer = PositionSizer()
    assert sizer.calculate_market_sentiment(40, 5) == 'normal'
    assert sizer.get_total_position_limit('normal') == 0.60


# ── StopLoss/TakeProfit ──

def test_vcp_hard_stop():
    stp = StopLossTakeProfit()
    pos = {'cost_price': 100.0, 'shares': 1000, 'peak_price': 100.0, 'sold_50pct': False}
    sig = stp.check_exit("TEST", "vcp", pos, 91.0)  # -9%
    assert sig is not None
    assert sig.action == "SELL"
    assert sig.volume == 1000


def test_retreat_tp1():
    stp = StopLossTakeProfit()
    pos = {'cost_price': 100.0, 'shares': 1000, 'peak_price': 100.0, 'sold_50pct': False}
    sig = stp.check_exit("TEST", "retreat", pos, 106.0)  # +6%
    assert sig is not None
    assert sig.volume == 500  # 50%
    assert pos['sold_50pct'] is True


def test_one_two_full_liquidate():
    stp = StopLossTakeProfit()
    pos = {'cost_price': 100.0, 'shares': 1000, 'peak_price': 100.0, 'sold_50pct': False}
    sig = stp.check_exit("TEST", "one_two", pos, 106.0)  # +6%
    assert sig is not None
    assert sig.volume == 1000  # 100%


def test_no_exit_needed():
    stp = StopLossTakeProfit()
    pos = {'cost_price': 100.0, 'shares': 1000, 'peak_price': 100.0, 'sold_50pct': False}
    sig = stp.check_exit("TEST", "vcp", pos, 102.0)  # +2%, normal
    assert sig is None


# ── Global Risk Manager ──

def test_daily_loss_blocks_trading():
    grm = GlobalRiskManager()
    grm.update(-0.06, 940000.0)
    assert grm.can_trade() is False


def test_drawdown_triggers_liquidation():
    grm = GlobalRiskManager()
    grm.initial_capital = 1_000_000.0
    grm.current_capital = 790_000.0
    grm.total_drawdown = 0.21
    assert grm.should_clear_all() is True


def test_consecutive_losses_reduce_limit():
    grm = GlobalRiskManager()
    grm.update(-0.01, 990000.0)
    grm.update(-0.02, 970000.0)
    grm.update(-0.01, 960000.0)
    assert grm.consecutive_loss_days == 3
    assert grm.get_position_limit() == 0.10


def test_profit_day_resets_loss_streak():
    grm = GlobalRiskManager()
    grm.update(-0.01, 990000.0)
    grm.update(-0.01, 980000.0)
    grm.update(+0.02, 1_000_000.0)
    assert grm.consecutive_loss_days == 0
