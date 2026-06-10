"""CROWS 风控规则 — 22条规则完整实现 (14事前 + 8事中)"""
from dataclasses import dataclass, field
from datetime import datetime, time
from typing import Optional, Tuple, List
from enum import Enum


class Priority(Enum):
    P0 = 0  # 一票否决，不通过则拒绝执行
    P1 = 1  # 强制调整，缩减仓位
    P2 = 2  # 建议调整，可延迟执行


class RuleResult(Enum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    ADJUSTED = "ADJUSTED"


@dataclass
class CheckResult:
    rule_id: str
    priority: Priority
    result: RuleResult
    reason: str = ""
    adjusted_volume: int = 0
    adjusted_position_pct: float = 0.0


class BaseRule:
    """风控规则基类"""
    rule_id: str = ""
    priority: Priority = Priority.P2
    description: str = ""

    def check(self, context: dict) -> CheckResult:
        raise NotImplementedError


# ═══════════════════════ PRE-TRADE RULES (14) ═══════════════════════

class CheckTradingHours(BaseRule):
    rule_id = "RC-PRE-01"
    priority = Priority.P0
    description = "交易时段校验"

    def check(self, ctx: dict) -> CheckResult:
        now = ctx.get("current_time", datetime.now())
        t = now.time()
        morning = time(9, 30) <= t <= time(11, 30)
        afternoon = time(13, 0) <= t <= time(14, 45)  # 14:45后禁止开仓
        if morning or afternoon:
            return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)
        return CheckResult(self.rule_id, self.priority, RuleResult.REJECTED,
                           f"非交易时段: {t}")


class CheckST(BaseRule):
    rule_id = "RC-PRE-02"
    priority = Priority.P0
    description = "ST股票过滤"

    def check(self, ctx: dict) -> CheckResult:
        name = ctx.get("stock_name", "")
        code = ctx.get("stock_code", "")
        if "ST" in name.upper() or "*ST" in name.upper():
            return CheckResult(self.rule_id, self.priority, RuleResult.REJECTED,
                               f"ST股票: {code} {name}")
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


class CheckDelisting(BaseRule):
    rule_id = "RC-PRE-03"
    priority = Priority.P0
    description = "退市风险过滤"

    def check(self, ctx: dict) -> CheckResult:
        if ctx.get("is_delisting", False):
            return CheckResult(self.rule_id, self.priority, RuleResult.REJECTED,
                               f"退市整理期: {ctx.get('stock_code')}")
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


class CheckLiquidity(BaseRule):
    rule_id = "RC-PRE-04"
    priority = Priority.P0
    description = "流动性过滤 (日均成交额≥5000万)"

    def check(self, ctx: dict) -> CheckResult:
        avg_amount = ctx.get("avg_daily_amount", 0)
        if avg_amount < 50_000_000:
            return CheckResult(self.rule_id, self.priority, RuleResult.REJECTED,
                               f"流动性不足: {avg_amount/1e4:.0f}万 < 5000万")
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


class CheckSinglePosition(BaseRule):
    rule_id = "RC-PRE-05"
    priority = Priority.P1
    description = "单票仓位上限 (≤20%)"

    def check(self, ctx: dict) -> CheckResult:
        pct = ctx.get("current_single_position_pct", 0) + ctx.get("suggest_position_pct", 0)
        max_pct = ctx.get("max_single_position_pct", 20)
        if pct > max_pct:
            adj_pct = max_pct - ctx.get("current_single_position_pct", 0)
            return CheckResult(self.rule_id, self.priority, RuleResult.ADJUSTED,
                               f"单票仓位{pct:.1f}%>{max_pct}%", adjusted_position_pct=adj_pct)
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


class CheckSectorPosition(BaseRule):
    rule_id = "RC-PRE-06"
    priority = Priority.P1
    description = "板块仓位上限 (≤40%)"

    def check(self, ctx: dict) -> CheckResult:
        pct = ctx.get("current_sector_position_pct", 0) + ctx.get("suggest_position_pct", 0)
        max_pct = ctx.get("max_sector_position_pct", 40)
        if pct > max_pct:
            adj_pct = max_pct - ctx.get("current_sector_position_pct", 0)
            return CheckResult(self.rule_id, self.priority, RuleResult.ADJUSTED,
                               f"板块仓位{pct:.1f}%>{max_pct}%", adjusted_position_pct=adj_pct)
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


class CheckTotalPosition(BaseRule):
    rule_id = "RC-PRE-07"
    priority = Priority.P1
    description = "总仓位上限 (≤80%)"

    def check(self, ctx: dict) -> CheckResult:
        pct = ctx.get("current_total_position_pct", 0) + ctx.get("suggest_position_pct", 0)
        max_pct = ctx.get("max_total_position_pct", 80)
        if pct > max_pct:
            return CheckResult(self.rule_id, self.priority, RuleResult.REJECTED,
                               f"总仓位{pct:.1f}%>{max_pct}%")
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


class CheckTradeFrequency(BaseRule):
    rule_id = "RC-PRE-08"
    priority = Priority.P2
    description = "交易频率限制 (≤5次/日)"

    def check(self, ctx: dict) -> CheckResult:
        if ctx.get("daily_trade_count", 0) >= ctx.get("max_daily_trades", 5):
            return CheckResult(self.rule_id, self.priority, RuleResult.REJECTED,
                               f"当日交易已达上限{ctx.get('max_daily_trades', 5)}次")
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


class CheckLimitUpBuy(BaseRule):
    rule_id = "RC-PRE-09"
    priority = Priority.P0
    description = "涨停板买入量限制 (≤卖一量10%)"

    def check(self, ctx: dict) -> CheckResult:
        if ctx.get("is_limit_up", False):
            sell_qty = ctx.get("limit_up_sell_qty", 0)
            max_buy = int(sell_qty * 0.1)
            order_vol = ctx.get("suggest_volume", 0)
            if order_vol > max_buy:
                return CheckResult(self.rule_id, self.priority, RuleResult.ADJUSTED,
                                   f"涨停板买入{order_vol}>{max_buy}(卖一10%)", adjusted_volume=max_buy)
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


class CheckLimitDownSell(BaseRule):
    rule_id = "RC-PRE-10"
    priority = Priority.P0
    description = "跌停板卖出量限制 (≤买一量10%)"

    def check(self, ctx: dict) -> CheckResult:
        if ctx.get("is_limit_down", False):
            buy_qty = ctx.get("limit_down_buy_qty", 0)
            max_sell = int(buy_qty * 0.1)
            order_vol = ctx.get("suggest_volume", 0)
            if order_vol > max_sell:
                return CheckResult(self.rule_id, self.priority, RuleResult.ADJUSTED,
                                   f"跌停板卖出{order_vol}>{max_sell}(买一10%)", adjusted_volume=max_sell)
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


class CheckLiquidityImpact(BaseRule):
    rule_id = "RC-PRE-11"
    priority = Priority.P0
    description = "流动性冲击限制 (单日买入≤20日均成交额1%)"

    def check(self, ctx: dict) -> CheckResult:
        avg_amount = ctx.get("avg_daily_amount", 0)
        buy_amount = ctx.get("suggest_buy_amount", 0)
        max_amount = avg_amount * 0.01
        if buy_amount > max_amount:
            adj_vol = int(max_amount / ctx.get("suggest_price", 1))
            return CheckResult(self.rule_id, self.priority, RuleResult.ADJUSTED,
                               f"冲击过大: {buy_amount/1e4:.0f}万 > {max_amount/1e4:.0f}万",
                               adjusted_volume=max(100, adj_vol))
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


class CheckTop3Concentration(BaseRule):
    rule_id = "RC-PRE-12"
    priority = Priority.P1
    description = "重仓集中度限制 (前3大重仓≤50%)"

    def check(self, ctx: dict) -> CheckResult:
        top3_pct = ctx.get("top3_position_pct", 0) + ctx.get("suggest_position_pct", 0)
        max_pct = ctx.get("max_top3_position_pct", 50)
        if top3_pct > max_pct:
            adj_pct = max_pct - ctx.get("top3_position_pct", 0)
            return CheckResult(self.rule_id, self.priority, RuleResult.ADJUSTED,
                               f"前3重仓{top3_pct:.1f}%>{max_pct}%", adjusted_position_pct=adj_pct)
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


class CheckOvernightRisk(BaseRule):
    rule_id = "RC-PRE-13"
    priority = Priority.P0
    description = "隔夜风险控制 (14:45后禁止新开仓)"

    def check(self, ctx: dict) -> CheckResult:
        now = ctx.get("current_time", datetime.now())
        if now.time() >= time(14, 45) and ctx.get("direction") == "BUY":
            return CheckResult(self.rule_id, self.priority, RuleResult.REJECTED,
                               "14:45后禁止新开仓")
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


class CheckStrategyCircuitBreaker(BaseRule):
    rule_id = "RC-PRE-14"
    priority = Priority.P1
    description = "策略级熔断 (单策略日亏≥3%)"

    def check(self, ctx: dict) -> CheckResult:
        pnl_pct = ctx.get("strategy_daily_pnl_pct", 0)
        if pnl_pct <= -3.0:
            return CheckResult(self.rule_id, self.priority, RuleResult.REJECTED,
                               f"策略日亏{pnl_pct:.1f}%≥3%，熔断")
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


# ═══════════════════════ INTRA-TRADE RULES (8) ═══════════════════════

class CheckSingleStopLoss(BaseRule):
    rule_id = "RC-INTRA-01"
    priority = Priority.P0
    description = "单笔止损 (浮亏≥5%，强制平仓)"

    def check(self, ctx: dict) -> CheckResult:
        pnl_pct = ctx.get("position_pnl_pct", 0)
        if pnl_pct <= -5.0:
            return CheckResult(self.rule_id, self.priority, RuleResult.REJECTED,
                               f"单笔止损触发: {pnl_pct:.1f}%", adjusted_volume=-1)  # -1 = full close
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


class CheckDailyStopLoss(BaseRule):
    rule_id = "RC-INTRA-02"
    priority = Priority.P0
    description = "单日止损 (日亏≥5%，停止交易)"

    def check(self, ctx: dict) -> CheckResult:
        pnl_pct = ctx.get("daily_pnl_pct", 0)
        if pnl_pct <= -5.0:
            return CheckResult(self.rule_id, self.priority, RuleResult.REJECTED,
                               f"单日止损触发: {pnl_pct:.1f}%，停止当日交易")
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


class CheckConsecutiveLosses(BaseRule):
    rule_id = "RC-INTRA-03"
    priority = Priority.P1
    description = "连续亏损 (3连亏，停止交易1天)"

    def check(self, ctx: dict) -> CheckResult:
        if ctx.get("consecutive_losses", 0) >= 3:
            return CheckResult(self.rule_id, self.priority, RuleResult.REJECTED,
                               f"连续{ctx['consecutive_losses']}次亏损，暂停交易1天")
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


class CheckIndexMeltdownLight(BaseRule):
    rule_id = "RC-INTRA-04"
    priority = Priority.P1
    description = "大盘熔断初级 (沪深300跌≥3%，减仓至30%)"

    def check(self, ctx: dict) -> CheckResult:
        drop = ctx.get("hs300_drop_pct", 0)
        if drop <= -3.0:
            return CheckResult(self.rule_id, self.priority, RuleResult.ADJUSTED,
                               f"大盘跌{drop:.1f}%，减仓至30%",
                               adjusted_position_pct=30 - ctx.get("current_total_position_pct", 0))
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


class CheckBlackSwan(BaseRule):
    rule_id = "RC-INTRA-05"
    priority = Priority.P0
    description = "黑天鹅保护 (沪深300跌≥5% 或 100家跌停，清仓)"

    def check(self, ctx: dict) -> CheckResult:
        hs300 = ctx.get("hs300_drop_pct", 0)
        limit_down_count = ctx.get("limit_down_count", 0)
        if hs300 <= -5.0 or limit_down_count >= 100:
            return CheckResult(self.rule_id, self.priority, RuleResult.REJECTED,
                               f"黑天鹅! 沪深300:{hs300:.1f}% 跌停:{limit_down_count}家 → 清仓",
                               adjusted_position_pct=-100)  # Full liquidation
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


class CheckDataDisconnect(BaseRule):
    rule_id = "RC-INTRA-06"
    priority = Priority.P1
    description = "行情断连 (>30秒，暂停开仓)"

    def check(self, ctx: dict) -> CheckResult:
        if ctx.get("data_disconnected_seconds", 0) > 30:
            return CheckResult(self.rule_id, self.priority, RuleResult.REJECTED,
                               f"行情断连{ctx['data_disconnected_seconds']}秒")
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


class CheckAbnormalVolatility(BaseRule):
    rule_id = "RC-INTRA-07"
    priority = Priority.P2
    description = "异常波动 (1分钟涨跌>5%，暂停该股)"

    def check(self, ctx: dict) -> CheckResult:
        if ctx.get("volatility_1min_pct", 0) > 5.0:
            return CheckResult(self.rule_id, self.priority, RuleResult.REJECTED,
                               f"异常波动: {ctx['volatility_1min_pct']:.1f}%/分钟")
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


class CheckStrategyTimeout(BaseRule):
    rule_id = "RC-INTRA-08"
    priority = Priority.P2
    description = "策略超时 (>30秒，暂停本轮)"

    def check(self, ctx: dict) -> CheckResult:
        if ctx.get("strategy_elapsed_seconds", 0) > 30:
            return CheckResult(self.rule_id, self.priority, RuleResult.REJECTED,
                               f"策略耗时{ctx['strategy_elapsed_seconds']:.0f}秒>30秒")
        return CheckResult(self.rule_id, self.priority, RuleResult.APPROVED)


# ═══════════════════════ Rule Registry ═══════════════════════

PRE_TRADE_RULES = [
    CheckTradingHours(), CheckST(), CheckDelisting(), CheckLiquidity(),
    CheckSinglePosition(), CheckSectorPosition(), CheckTotalPosition(),
    CheckTradeFrequency(), CheckLimitUpBuy(), CheckLimitDownSell(),
    CheckLiquidityImpact(), CheckTop3Concentration(),
    CheckOvernightRisk(), CheckStrategyCircuitBreaker(),
]

INTRA_TRADE_RULES = [
    CheckSingleStopLoss(), CheckDailyStopLoss(), CheckConsecutiveLosses(),
    CheckIndexMeltdownLight(), CheckBlackSwan(), CheckDataDisconnect(),
    CheckAbnormalVolatility(), CheckStrategyTimeout(),
]

ALL_RULES = PRE_TRADE_RULES + INTRA_TRADE_RULES
