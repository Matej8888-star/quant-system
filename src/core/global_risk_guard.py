# -*- coding: utf-8 -*-
"""Global Risk Guard — unified hard stop-loss constraints.

Applies after per-strategy exit logic, before order execution.
Three sub-modules, priority-ranked:
  1. OvernightGapGuard  — gap-down >= 5% at open → FORCE_EXIT
  2. GlobalStopLoss     — single-position >= 5% loss → FORCE_EXIT
  3. DailyLossCircuit   — daily total >= 3% loss → REDUCE_POSITION

All thresholds use <= (inclusive boundary).
PnL calculations rounded to 4 decimal places.
"""

import logging
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger("core.global_risk_guard")


class GlobalStopLoss:
    """Single-position -5% hard stop-loss.

    Enforces a unified hard cut across all strategies, overriding
    per-strategy stop levels when the position hits -5% from entry.
    """

    def __init__(self, threshold: float = -0.05):
        self.threshold = float(threshold)
        self.enabled = False

    def evaluate(self, buy_price: float, current_price: float) -> Dict[str, Any]:
        """Check if position has breached the hard stop threshold.

        Args:
            buy_price: Entry price.
            current_price: Latest market price.

        Returns:
            {"action": "HOLD" | "FORCE_EXIT", "reason": str, "exit_price": float | None}
        """
        if not self.enabled:
            return {"action": "HOLD", "reason": "", "exit_price": None}

        if buy_price <= 0 or current_price <= 0:
            return {"action": "HOLD", "reason": "", "exit_price": None}

        pnl_pct = round((current_price - buy_price) / buy_price, 4)

        if pnl_pct <= self.threshold:
            return {
                "action": "FORCE_EXIT",
                "reason": "全局硬止损-5% | 买入{:.2f} 现价{:.2f} 盈亏{:.2f}%".format(
                    buy_price, current_price, pnl_pct * 100),
                "exit_price": current_price,
            }
        return {"action": "HOLD", "reason": "", "exit_price": None}


class DailyLossCircuit:
    """Single-day -3% total loss circuit breaker.

    When total daily P&L across all positions reaches -3%,
    signals to reduce position sizes to the configured ratio.
    Does NOT force-sell — informs PositionSizer to scale down.
    """

    def __init__(self, threshold: float = -0.03, reduce_to_ratio: float = 0.30):
        self.threshold = float(threshold)
        self.reduce_to_ratio = float(reduce_to_ratio)
        self.enabled = False

    def evaluate(self, daily_total_pnl_pct: Optional[float] = None) -> Dict[str, Any]:
        """Check if daily loss circuit should activate.

        Args:
            daily_total_pnl_pct: Current day total P&L percentage (e.g. -0.035 for -3.5%).

        Returns:
            {"action": "HOLD" | "REDUCE_POSITION", "reason": str, "exit_price": None}
        """
        if not self.enabled:
            return {"action": "HOLD", "reason": "", "exit_price": None}

        if daily_total_pnl_pct is None:
            return {"action": "HOLD", "reason": "", "exit_price": None}

        pnl = round(float(daily_total_pnl_pct), 4)

        if pnl <= self.threshold:
            return {
                "action": "REDUCE_POSITION",
                "reason": "单日总亏损-3%降仓 | 当日盈亏{:.2f}% | 目标仓位降至{:.0f}%".format(
                    pnl * 100, self.reduce_to_ratio * 100),
                "exit_price": None,
            }
        return {"action": "HOLD", "reason": "", "exit_price": None}


class OvernightGapGuard:
    """Gap-down >= 5% at market open → immediate exit at open_price.

    Protects against overnight gap risk. If the opening price is
    5% or more below entry, execute at open_price (not current).
    """

    def __init__(self, threshold: float = -0.05):
        self.threshold = float(threshold)
        self.enabled = False

    def evaluate(self, buy_price: float, open_price: float) -> Dict[str, Any]:
        """Check for gap-down breach at market open.

        Args:
            buy_price: Entry price.
            open_price: Today's opening price.

        Returns:
            {"action": "HOLD" | "FORCE_EXIT", "reason": str, "exit_price": float | None}
        """
        if not self.enabled:
            return {"action": "HOLD", "reason": "", "exit_price": None}

        if buy_price <= 0 or open_price <= 0:
            return {"action": "HOLD", "reason": "", "exit_price": None}

        gap_pct = round((open_price - buy_price) / buy_price, 4)

        if gap_pct <= self.threshold:
            return {
                "action": "FORCE_EXIT",
                "reason": "隔夜跳空击穿-5% | 买入{:.2f} 开盘{:.2f} 跳空{:.2f}%".format(
                    buy_price, open_price, gap_pct * 100),
                "exit_price": open_price,
            }
        return {"action": "HOLD", "reason": "", "exit_price": None}


class GlobalRiskGuard:
    """Unified risk guard orchestrator.

    Priority: OvernightGapGuard > GlobalStopLoss > DailyLossCircuit.

    Usage:
        guard = GlobalRiskGuard("config/global_risk_guard.yaml")
        guard.stop_loss.enabled = True    # or set in YAML
        result = guard.evaluate(position, daily_total_pnl_pct)
        if result["action"] == "FORCE_EXIT":
            execute_sell(result["exit_price"])
    """

    def __init__(self, config_path: str = None):
        if config_path is None:
            import os
            config_path = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(
                    os.path.abspath(__file__)))),
                "config", "global_risk_guard.yaml")

        self.stop_loss = GlobalStopLoss()
        self.daily_circuit = DailyLossCircuit()
        self.gap_guard = OvernightGapGuard()
        self.alert_callback: Optional[Callable[[str], None]] = None

        self._load_config(config_path)

    def _load_config(self, config_path: str):
        """Load configuration from YAML file."""
        import os
        import yaml

        if not os.path.isfile(config_path):
            logger.warning("[RiskGuard] Config not found: %s — using defaults", config_path)
            return

        try:
            with open(config_path, "r", encoding="utf-8") as f:
                cfg = yaml.safe_load(f) or {}
        except Exception as e:
            logger.warning("[RiskGuard] Config load failed: %s — using defaults", e)
            return

        guard_cfg = cfg.get("global_risk_guard", {})

        # Global enabled
        global_enabled = bool(guard_cfg.get("enabled", False))

        # GlobalStopLoss
        sl_cfg = guard_cfg.get("global_stop_loss", {})
        self.stop_loss.enabled = global_enabled and bool(sl_cfg.get("enabled", False))
        self.stop_loss.threshold = float(sl_cfg.get("threshold", -0.05))

        # DailyLossCircuit
        dc_cfg = guard_cfg.get("daily_loss_circuit", {})
        self.daily_circuit.enabled = global_enabled and bool(dc_cfg.get("enabled", False))
        self.daily_circuit.threshold = float(dc_cfg.get("threshold", -0.03))
        self.daily_circuit.reduce_to_ratio = float(dc_cfg.get("reduce_to_ratio", 0.30))

        # OvernightGapGuard
        og_cfg = guard_cfg.get("overnight_gap_guard", {})
        self.gap_guard.enabled = global_enabled and bool(og_cfg.get("enabled", False))
        self.gap_guard.threshold = float(og_cfg.get("threshold", -0.05))

        logger.info(
            "[RiskGuard] Config loaded | global=%s | stop_loss=%s | circuit=%s | gap=%s",
            global_enabled, self.stop_loss.enabled,
            self.daily_circuit.enabled, self.gap_guard.enabled)

    def evaluate(self, position: Dict[str, Any],
                 daily_total_pnl_pct: float = None) -> Dict[str, Any]:
        """Evaluate all risk checks against a position.

        Priority: OvernightGap > GlobalStopLoss > DailyLossCircuit.

        Args:
            position: {
                'code': str,
                'buy_price': float,
                'current_price': float,
                'open_price': float,       # optional, defaults to current_price
                'holding_days': int,        # optional
                'pnl_pct': float,           # optional, auto-computed if missing
            }
            daily_total_pnl_pct: Current day total P&L percentage.

        Returns:
            {
                'action': 'HOLD' | 'FORCE_EXIT' | 'REDUCE_POSITION',
                'reason': str,
                'exit_price': float | None,
            }
        """
        code = position.get("code", "?")
        buy_price = float(position.get("buy_price", 0))
        current_price = float(position.get("current_price", 0))
        has_explicit_open = "open_price" in position
        open_price = float(position.get("open_price", current_price))

        # Priority 1: OvernightGapGuard (only when open_price explicitly provided)
        if has_explicit_open:
            result = self.gap_guard.evaluate(buy_price, open_price)
            if result["action"] == "FORCE_EXIT":
                result["reason"] = "[{}] {}".format(code, result["reason"])
                self._alert(result)
                return result

        # Priority 2: GlobalStopLoss
        result = self.stop_loss.evaluate(buy_price, current_price)
        if result["action"] == "FORCE_EXIT":
            result["reason"] = "[{}] {}".format(code, result["reason"])
            self._alert(result)
            return result

        # Priority 3: DailyLossCircuit (does not need per-position data)
        result = self.daily_circuit.evaluate(daily_total_pnl_pct)
        if result["action"] == "REDUCE_POSITION":
            result["reason"] = "[{}] {}".format(code, result["reason"])
            self._alert(result)
            return result

        return {"action": "HOLD", "reason": "", "exit_price": None}

    def _alert(self, result: Dict[str, Any]):
        """Send alert via callback if configured."""
        if self.alert_callback and result["action"] != "HOLD":
            try:
                msg = "【风控触发】{}".format(result["reason"])
                self.alert_callback(msg)
            except Exception as e:
                logger.warning("[RiskGuard] Alert callback failed: %s", e)
