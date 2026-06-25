"""Signal filter — dedup, throttle, sentiment-aware gate."""

import time
from typing import Dict, Optional
from dataclasses import dataclass


@dataclass
class AlertSignal:
    code: str
    name: str
    strategy: str
    action: str      # "BUY" | "SELL"
    price: float
    reason: str
    timestamp: float = None
    priority: int = 0  # 0=normal, 1=high, 2=urgent

    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = time.time()


class SignalFilter:
    """Gate signals before push.

    Rules:
      1. Same stock + action: max once per 5 minutes
      2. Stop-loss signals get urgent priority
      3. Freezing market: suppress BUY, allow SELL only
      4. Max 3 alerts per stock per day
    """

    def __init__(self):
        self._history: Dict[tuple, float] = {}     # {(code, action): last_ts}
        self._daily_count: Dict[tuple, int] = {}   # {(code, date_key): count}

    def filter(self, signal: AlertSignal,
               market_sentiment: str = 'normal') -> Optional[AlertSignal]:
        key = (signal.code, signal.action)
        now = signal.timestamp
        date_key = time.strftime("%Y%m%d", time.localtime(now))
        daily_key = (signal.code, date_key)

        # 1. Freezing market: suppress BUY, allow SELL
        if market_sentiment == 'freezing' and signal.action == 'BUY':
            return None

        # 2. Stop-loss → urgent priority
        if '止损' in signal.reason or '清仓' in signal.reason:
            signal.priority = 2

        # 3. 5-minute dedup
        last = self._history.get(key, 0)
        if now - last < 300:
            return None

        # 4. Daily throttle: max 3 per stock
        count = self._daily_count.get(daily_key, 0)
        if count >= 3:
            return None

        self._history[key] = now
        self._daily_count[daily_key] = count + 1
        return signal
