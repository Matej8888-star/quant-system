# -*- coding: utf-8 -*-
"""AuctionScheduler — 竞价定时任务调度。

Runs parallel to v3.1-stable 6-strategy simulation.
Does NOT interfere with existing production pipeline.
Scheduled tasks:
  09:15 — Fetch auction data
  09:20 — Run FirstBoardFilter + LHJ valuation
  09:23 — Generate signals (3 min before continuous auction)
  09:24 — Execute orders (1 min buffer)

Python 3.6 compatible.
"""
from typing import List, Dict, Optional, Callable
from datetime import datetime
import time


class AuctionScheduler:
    """竞价定时任务调度器。

    Runs alongside existing simulation loop without interference.
    Triggered by time checks in the main loop.
    """

    SCHEDULE = {
        'fetch_auction': '09:15',
        'run_filter': '09:20',
        'generate_signals': '09:23',
        'execute_orders': '09:24',
        'market_open': '09:25',
    }

    def __init__(self):
        self._tasks = {}     # {task_name: callback_fn}
        self._completed = set()  # Tasks already run today
        self._enabled = True

    # ── Registration ──

    def register(self, name: str, callback: Callable):
        """Register a scheduled task callback.

        Args:
            name: Task name from SCHEDULE keys.
            callback: Function to call at the scheduled time.
        """
        self._tasks[name] = callback

    # ── Main tick ──

    def tick(self, now_str: str = None) -> List[str]:
        """Check schedule and execute due tasks.

        Args:
            now_str: Current time in HH:MM format. Auto-detected if None.

        Returns:
            List of task names that were executed.
        """
        if not self._enabled:
            return []

        if now_str is None:
            now_str = datetime.now().strftime('%H:%M')

        executed = []
        for task_name, scheduled_time in self.SCHEDULE.items():
            if task_name in self._completed:
                continue
            if now_str >= scheduled_time and task_name in self._tasks:
                try:
                    self._tasks[task_name]()
                    self._completed.add(task_name)
                    executed.append(task_name)
                    print('[AuctionScheduler] {} executed at {}'.format(
                        task_name, now_str))
                except Exception as e:
                    print('[AuctionScheduler] {} FAILED: {}'.format(task_name, e))

        return executed

    # ── Lifecycle ──

    def reset_daily(self):
        """Reset completed tasks for a new trading day."""
        self._completed.clear()

    def is_market_time(self) -> bool:
        """Check if we're in the auction window (09:15-09:25)."""
        now = datetime.now().strftime('%H:%M')
        return '09:15' <= now <= '09:25'

    def disable(self):
        """Disable scheduler (e.g., on weekends)."""
        self._enabled = False

    def enable(self):
        """Enable scheduler."""
        self._enabled = True
