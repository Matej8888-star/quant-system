"""Adaptive polling — adjusts refresh interval based on system activity.

Usage in any page:
    from quant.polling import get_interval, is_time_to_refresh
    interval = get_interval()  # Returns seconds to wait

States:
  idle     — 5s  (no tasks running, user not interacting)
  watching — 3s  (user viewing live data, market open)
  scanning — 1s  (strategy scan or backtest in progress)
  trading  — 0.5s (active trading session)
"""
import time
from datetime import datetime
from stock_monitor.core.tasks import runner

_last_refresh = {}
_state = "idle"
_state_changed_at = time.time()


def set_state(state: str):
    """Set the current polling state. Call from UI when user triggers actions."""
    global _state, _state_changed_at
    valid = ("idle", "watching", "scanning", "trading")
    if state in valid:
        _state = state
        _state_changed_at = time.time()


def get_interval() -> float:
    """Get recommended polling interval in seconds."""
    intervals = {"idle": 5.0, "watching": 3.0, "scanning": 1.0, "trading": 0.5}
    return intervals.get(_state, 5.0)


def should_refresh(key: str, force_interval: float = None) -> bool:
    """Check if enough time has passed since last refresh for this key."""
    interval = force_interval or get_interval()
    now = time.time()
    last = _last_refresh.get(key, 0)
    if now - last >= interval:
        _last_refresh[key] = now
        return True
    return False


def is_market_open() -> bool:
    """Check if A-stock market is currently open (9:30-11:30, 13:00-15:00)."""
    now = datetime.now()
    morning = (9, 30), (11, 30)
    afternoon = (13, 0), (15, 0)
    t = (now.hour, now.minute)

    def in_range(start, end):
        return start <= t < end

    if now.weekday() >= 5:  # Weekend
        return False
    return in_range(morning[0], morning[1]) or in_range(afternoon[0], afternoon[1])


def auto_state():
    """Auto-detect polling state based on task activity and market hours."""
    if runner.active_count() > 0:
        set_state("scanning")
    elif is_market_open():
        set_state("watching")
    else:
        set_state("idle")
