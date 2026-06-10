"""CROWS 事中监控模块 — 实时持仓+市场+系统监控"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import threading
import time
from datetime import datetime
from typing import Dict, Callable, Optional

from .engine import RiskEngine, RiskDecision
from .checks import RuleResult
from src.logger import risk_logger as logger


class IntradayMonitor:
    """事中实时监控 — 独立线程持续巡检"""

    def __init__(self, risk_engine: RiskEngine, check_interval: float = 5.0):
        self.engine = risk_engine
        self.interval = check_interval
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._on_alert: Optional[Callable] = None

        # Market state
        self.hs300_drop_pct: float = 0.0
        self.limit_down_count: int = 0
        self.data_disconnected_seconds: float = 0.0
        self._last_data_time: Optional[datetime] = None

        # Position tracking
        self._positions: Dict[str, dict] = {}
        self._daily_alerts: int = 0

    def set_alert_handler(self, handler: Callable):
        self._on_alert = handler

    def update_market_data(self, hs300_drop: float, limit_down_count: int):
        self.hs300_drop_pct = hs300_drop
        self.limit_down_count = limit_down_count
        self._last_data_time = datetime.now()
        self.data_disconnected_seconds = 0.0
        self.engine.update_market(hs300_drop, limit_down_count)

    def update_position(self, code: str, snapshot: dict):
        self._positions[code] = snapshot

    def start(self):
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True, name="risk_monitor")
        self._thread.start()
        logger.info("Intraday risk monitor started")

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=5)

    def _loop(self):
        while self._running:
            try:
                self._tick()
            except Exception as e:
                logger.error(f"Monitor tick error: {e}")
            time.sleep(self.interval)

    def _tick(self):
        now = datetime.now()

        # Check data disconnect
        if self._last_data_time:
            self.data_disconnected_seconds = (now - self._last_data_time).total_seconds()
        else:
            self.data_disconnected_seconds = 999

        # Check each position
        for code, pos in list(self._positions.items()):
            market = {
                "hs300_drop_pct": self.hs300_drop_pct,
                "limit_down_count": self.limit_down_count,
                "data_disconnected_seconds": self.data_disconnected_seconds,
                "strategy_elapsed_seconds": pos.get("strategy_elapsed_seconds", 0),
            }
            decision = self.engine.intra_trade_check(pos, market)

            if decision.final_result != RuleResult.APPROVED:
                self._daily_alerts += 1
                self._handle_alert(code, decision)

    def _handle_alert(self, code: str, decision: RiskDecision):
        alert_msg = (
            f"RISK ALERT | {code} | {decision.final_result.value} | "
            f"{decision.reject_reason}"
        )
        logger.warning(alert_msg)

        if self._on_alert:
            try:
                self._on_alert({
                    "type": "risk_alert",
                    "stock_code": code,
                    "decision": decision.final_result.value,
                    "reason": decision.reject_reason,
                    "time": decision.decision_time.isoformat(),
                })
            except Exception as e:
                logger.error(f"Alert handler error: {e}")

    def get_status(self) -> dict:
        return {
            "running": self._running,
            "positions_tracked": len(self._positions),
            "daily_alerts": self._daily_alerts,
            "hs300_drop_pct": round(self.hs300_drop_pct, 2),
            "limit_down_count": self.limit_down_count,
            "data_connected": self.data_disconnected_seconds < 30,
            "last_check": datetime.now().isoformat(),
        }
