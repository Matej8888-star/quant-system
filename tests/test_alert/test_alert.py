"""Alert module unit tests.

Run: python -m pytest tests/test_alert/test_alert.py -v
"""
import pytest
from src.alert.filter import SignalFilter, AlertSignal
from src.alert.pusher import AlertPusher
from src.alert.manager import AlertManager


# ── Filter ──

def test_normal_buy_passes():
    sf = SignalFilter()
    s = AlertSignal(code="000001", name="test", strategy="vcp",
                    action="BUY", price=10.5, reason="VCP breakout")
    assert sf.filter(s, "normal") is not None


def test_freezing_blocks_buy():
    sf = SignalFilter()
    s = AlertSignal(code="000001", name="test", strategy="vcp",
                    action="BUY", price=10.5, reason="VCP breakout")
    assert sf.filter(s, "freezing") is None


def test_freezing_allows_sell():
    sf = SignalFilter()
    s = AlertSignal(code="000001", name="test", strategy="vcp",
                    action="SELL", price=9.5, reason="VCP硬止损")
    result = sf.filter(s, "freezing")
    assert result is not None
    assert result.priority == 2  # Stop-loss = urgent


def test_dedup_5min():
    sf = SignalFilter()
    s = AlertSignal(code="000002", name="test", strategy="retreat",
                    action="BUY", price=15.0, reason="retreat signal")
    sf.filter(s, "normal")       # First pass
    assert sf.filter(s, "normal") is None  # Immediate repeat blocked


def test_daily_limit():
    sf = SignalFilter()
    for i in range(4):
        s = AlertSignal(code="000003", name="test", strategy="tail_market",
                        action="BUY", price=20.0, reason=f"signal {i}",
                        timestamp=1000 + i * 400)  # >5min apart
        if i < 3:
            assert sf.filter(s, "normal") is not None
        else:
            assert sf.filter(s, "normal") is None  # 4th blocked


# ── Pusher ──

def test_format():
    p = AlertPusher()
    s = AlertSignal(code="000001", name="test", strategy="vcp",
                    action="SELL", price=9.5, reason="VCP硬止损",
                    priority=2, timestamp=1000000)
    msg = p._format(s)
    assert "000001" in msg
    assert "SELL" in msg
    assert "URGENT" in msg


def test_local_log(monkeypatch):
    """Local log fallback works (no WeChat/email configured)."""
    p = AlertPusher()
    s = AlertSignal(code="000001", name="test", strategy="vcp",
                    action="BUY", price=10.0, reason="test")
    # Should not raise
    p.push(s)


# ── Manager ──

def test_manager_filter_and_push():
    mgr = AlertManager()
    signals = [
        AlertSignal(code="A", name="a", strategy="vcp",
                    action="BUY", price=10.0, reason="test"),
        AlertSignal(code="B", name="b", strategy="retreat",
                    action="SELL", price=9.0, reason="硬止损"),
    ]
    pushed = mgr.filter_and_push(signals, "normal")
    assert len(pushed) == 2


def test_manager_urgent():
    mgr = AlertManager()
    s = AlertSignal(code="X", name="x", strategy="vcp",
                    action="SELL", price=5.0, reason="清仓")
    mgr.push_urgent(s)
    assert s.priority == 2
