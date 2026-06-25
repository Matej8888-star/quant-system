"""Alert Manager — unified entry point: filter → push."""

from .filter import SignalFilter, AlertSignal
from typing import List
from .pusher import AlertPusher


class AlertManager:
    """Orchestrate signal filtering and multi-channel push.

    Usage:
        mgr = AlertManager()
        pushed = mgr.filter_and_push(signals, market_sentiment='normal')
    """

    def __init__(self, wechat_webhook: str = None):
        self.filter = SignalFilter()
        self.pusher = AlertPusher(wechat_webhook=wechat_webhook)

    def filter_and_push(self, signals: List[AlertSignal],
                        market_sentiment: str = 'normal') -> List[AlertSignal]:
        pushed: List[AlertSignal] = []
        for s in signals:
            filtered = self.filter.filter(s, market_sentiment)
            if filtered:
                self.pusher.push(filtered)
                pushed.append(filtered)
        return pushed

    def push_urgent(self, signal: AlertSignal):
        """Force-push an urgent signal (bypasses filter)."""
        signal.priority = 2
        self.pusher.push(signal)
