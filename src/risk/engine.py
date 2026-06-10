"""CROWS 风控引擎核心 — 责任链模式，一票否决制"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from datetime import datetime
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass, field

from .checks import (
    Priority, RuleResult, CheckResult, BaseRule,
    PRE_TRADE_RULES, INTRA_TRADE_RULES, ALL_RULES,
)
from src.logger import risk_logger as logger


@dataclass
class RiskDecision:
    """风控决策结果"""
    signal_id: str
    final_result: RuleResult  # APPROVED | REJECTED | ADJUSTED
    adjusted_volume: int = 0
    adjusted_position_pct: float = 0.0
    reject_reason: str = ""
    check_results: List[CheckResult] = field(default_factory=list)
    decision_time: datetime = field(default_factory=datetime.now)


class RiskEngine:
    """风控引擎 — 所有交易指令的最终审批者"""

    def __init__(self, config: dict = None):
        cfg = config or {}
        self.max_single_position_pct = cfg.get("max_single_position_pct", 20)
        self.max_sector_position_pct = cfg.get("max_sector_position_pct", 40)
        self.max_total_position_pct = cfg.get("max_total_position_pct", 80)
        self.max_top3_position_pct = cfg.get("max_top3_position_pct", 50)
        self.max_daily_trades = cfg.get("max_daily_trades", 5)
        self.consecutive_loss_count = cfg.get("consecutive_loss_count", 3)
        self.single_stop_loss_pct = cfg.get("single_stop_loss_pct", 5.0)
        self.daily_stop_loss_pct = cfg.get("daily_stop_loss_pct", 5.0)
        self.strategy_stop_loss_pct = cfg.get("strategy_stop_loss_pct", 3.0)

        # State
        self._positions: Dict[str, dict] = {}
        self._sector_positions: Dict[str, float] = {}
        self._daily_trade_count: int = 0
        self._consecutive_losses: int = 0
        self._daily_pnl: float = 0.0
        self._daily_start_equity: float = 0.0
        self._hs300_drop: float = 0.0
        self._limit_down_count: int = 0
        self._data_disconnected_seconds: float = 0.0

    def pre_trade_check(self, signal: dict, context: dict = None) -> RiskDecision:
        """事前风控 — 开仓前14条规则检查"""
        ctx = self._build_context(signal, "BUY", context or {})
        return self._run_chain(signal.get("signal_id", "UNKNOWN"),
                               PRE_TRADE_RULES, ctx, Priority.P0)

    def pre_trade_sell_check(self, signal: dict, context: dict = None) -> RiskDecision:
        """卖出前检查 (仅需要部分规则)"""
        ctx = self._build_context(signal, "SELL", context or {})
        sell_rules = [r for r in PRE_TRADE_RULES if r.rule_id in
                      ("RC-PRE-01", "RC-PRE-09", "RC-PRE-10", "RC-PRE-13")]
        return self._run_chain(signal.get("signal_id", "UNKNOWN"),
                               sell_rules, ctx, Priority.P0)

    def intra_trade_check(self, position_snapshot: dict, market_snapshot: dict) -> RiskDecision:
        """事中风控 — 持仓中8条规则监控"""
        ctx = {
            "position_pnl_pct": position_snapshot.get("pnl_pct", 0),
            "daily_pnl_pct": self._daily_pnl / max(self._daily_start_equity, 1) * 100,
            "consecutive_losses": self._consecutive_losses,
            "hs300_drop_pct": market_snapshot.get("hs300_drop_pct", 0),
            "limit_down_count": market_snapshot.get("limit_down_count", 0),
            "data_disconnected_seconds": self._data_disconnected_seconds,
            "volatility_1min_pct": position_snapshot.get("volatility_1min_pct", 0),
            "strategy_elapsed_seconds": market_snapshot.get("strategy_elapsed_seconds", 0),
            "current_total_position_pct": position_snapshot.get("current_total_position_pct", 0),
            "stock_code": position_snapshot.get("stock_code", ""),
        }
        return self._run_chain(position_snapshot.get("signal_id", "UNKNOWN"),
                               INTRA_TRADE_RULES, ctx, Priority.P0)

    def update_state(self, positions: dict, daily_trades: int, consecutive_losses: int,
                     daily_pnl: float, daily_start_equity: float):
        self._positions = positions
        self._daily_trade_count = daily_trades
        self._consecutive_losses = consecutive_losses
        self._daily_pnl = daily_pnl
        self._daily_start_equity = daily_start_equity

    def update_market(self, hs300_drop: float, limit_down_count: int,
                      data_disconnected_seconds: float = 0.0):
        self._hs300_drop = hs300_drop
        self._limit_down_count = limit_down_count
        self._data_disconnected_seconds = data_disconnected_seconds

    def _build_context(self, signal: dict, direction: str, extra: dict) -> dict:
        return {
            "current_time": extra.get("current_time", datetime.now()),
            "stock_code": signal.get("stock_code", ""),
            "stock_name": signal.get("stock_name", ""),
            "direction": direction,
            "is_limit_up": extra.get("is_limit_up", False),
            "is_limit_down": extra.get("is_limit_down", False),
            "limit_up_sell_qty": extra.get("limit_up_sell_qty", 0),
            "limit_down_buy_qty": extra.get("limit_down_buy_qty", 0),
            "is_delisting": extra.get("is_delisting", False),
            "avg_daily_amount": extra.get("avg_daily_amount", 0),
            "current_single_position_pct": extra.get("current_single_position_pct", 0),
            "current_sector_position_pct": extra.get("current_sector_position_pct", 0),
            "current_total_position_pct": extra.get("current_total_position_pct", 0),
            "top3_position_pct": extra.get("top3_position_pct", 0),
            "suggest_position_pct": signal.get("suggest_position_pct", 0),
            "suggest_volume": signal.get("volume", 0),
            "suggest_price": signal.get("price", 0),
            "suggest_buy_amount": signal.get("volume", 0) * signal.get("price", 0),
            "daily_trade_count": self._daily_trade_count,
            "strategy_daily_pnl_pct": extra.get("strategy_daily_pnl_pct", 0),
            "max_single_position_pct": self.max_single_position_pct,
            "max_sector_position_pct": self.max_sector_position_pct,
            "max_total_position_pct": self.max_total_position_pct,
            "max_top3_position_pct": self.max_top3_position_pct,
            "max_daily_trades": self.max_daily_trades,
        }

    def _run_chain(self, signal_id: str, rules: List[BaseRule], ctx: dict,
                   min_priority: Priority) -> RiskDecision:
        """责任链执行 — 按优先级顺序执行规则，直到遇到P0 REJECTED"""
        decision = RiskDecision(signal_id=signal_id, final_result=RuleResult.APPROVED)
        adjusted_volume = ctx.get("suggest_volume", 0)
        adjusted_pct = ctx.get("suggest_position_pct", 0)

        for rule in sorted(rules, key=lambda r: r.priority.value):
            try:
                result = rule.check(ctx)
                decision.check_results.append(result)

                if result.result == RuleResult.APPROVED:
                    continue

                if result.adjusted_volume != 0:
                    adjusted_volume = result.adjusted_volume
                if result.adjusted_position_pct != 0:
                    adjusted_pct = result.adjusted_position_pct

                if result.result == RuleResult.REJECTED:
                    if rule.priority == Priority.P0:
                        # P0 REJECTED → 一票否决
                        decision.final_result = RuleResult.REJECTED
                        decision.reject_reason = f"{rule.rule_id}: {result.reason}"
                        logger.warning(
                            f"Risk REJECTED | signal={signal_id} | rule={rule.rule_id} | "
                            f"reason={result.reason}"
                        )
                        return decision
                    elif rule.priority == Priority.P1:
                        decision.final_result = RuleResult.ADJUSTED
                        if not decision.reject_reason:
                            decision.reject_reason = f"{rule.rule_id}: {result.reason}"

            except Exception as e:
                logger.error(f"Risk rule {rule.rule_id} error: {e}")
                decision.check_results.append(
                    CheckResult(rule.rule_id, rule.priority, RuleResult.APPROVED,
                                f"Rule error (passed): {e}")
                )

        decision.adjusted_volume = adjusted_volume
        decision.adjusted_position_pct = adjusted_pct

        if decision.final_result == RuleResult.REJECTED:
            decision.adjusted_volume = 0
            decision.adjusted_position_pct = 0

        logger.info(
            f"Risk decision: {decision.final_result.value} | signal={signal_id} | "
            f"adj_vol={decision.adjusted_volume} | adj_pct={decision.adjusted_position_pct:.1f}%"
        )
        return decision

    def get_all_rules(self) -> List[dict]:
        return [{"rule_id": r.rule_id, "priority": r.priority.name,
                 "description": r.description} for r in ALL_RULES]
