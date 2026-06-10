"""CROWS 风险控制单元测试 — 22条规则全覆盖"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from datetime import datetime, time

from src.risk.engine import RiskEngine, RiskDecision
from src.risk.checks import (
    CheckTradingHours, CheckST, CheckDelisting, CheckLiquidity,
    CheckSinglePosition, CheckSectorPosition, CheckTotalPosition,
    CheckTradeFrequency, CheckLimitUpBuy, CheckLimitDownSell,
    CheckLiquidityImpact, CheckTop3Concentration, CheckOvernightRisk,
    CheckStrategyCircuitBreaker,
    CheckSingleStopLoss, CheckDailyStopLoss, CheckConsecutiveLosses,
    CheckIndexMeltdownLight, CheckBlackSwan, CheckDataDisconnect,
    CheckAbnormalVolatility, CheckStrategyTimeout,
    RuleResult, Priority, PRE_TRADE_RULES, INTRA_TRADE_RULES, ALL_RULES,
)
from src.risk.monitor import IntradayMonitor
from src.risk.audit import AuditTrail


# ═══════════════════════ Pre-Trade Rule Tests (14) ═══════════════════════

class TestPreTradeRules:

    def test_01_trading_hours_approved(self):
        rule = CheckTradingHours()
        ctx = {"current_time": datetime(2026, 6, 8, 10, 0)}  # Monday 10am
        result = rule.check(ctx)
        assert result.result == RuleResult.APPROVED

    def test_01_trading_hours_rejected_afternoon(self):
        rule = CheckTradingHours()
        ctx = {"current_time": datetime(2026, 6, 8, 15, 0)}  # After close
        result = rule.check(ctx)
        assert result.result == RuleResult.REJECTED

    def test_02_st_filter(self):
        rule = CheckST()
        assert rule.check({"stock_name": "*ST华泽"}).result == RuleResult.REJECTED
        assert rule.check({"stock_name": "ST康美"}).result == RuleResult.REJECTED
        assert rule.check({"stock_name": "贵州茅台"}).result == RuleResult.APPROVED

    def test_03_delisting(self):
        rule = CheckDelisting()
        assert rule.check({"is_delisting": True}).result == RuleResult.REJECTED
        assert rule.check({}).result == RuleResult.APPROVED

    def test_04_liquidity(self):
        rule = CheckLiquidity()
        assert rule.check({"avg_daily_amount": 10_000_000}).result == RuleResult.REJECTED
        assert rule.check({"avg_daily_amount": 100_000_000}).result == RuleResult.APPROVED

    def test_05_single_position(self):
        rule = CheckSinglePosition()
        ctx = {"current_single_position_pct": 15, "suggest_position_pct": 10,
               "max_single_position_pct": 20}
        assert rule.check(ctx).result == RuleResult.ADJUSTED  # 15+10=25 > 20

    def test_05_single_position_ok(self):
        rule = CheckSinglePosition()
        ctx = {"current_single_position_pct": 5, "suggest_position_pct": 5,
               "max_single_position_pct": 20}
        assert rule.check(ctx).result == RuleResult.APPROVED

    def test_06_sector_position(self):
        rule = CheckSectorPosition()
        ctx = {"current_sector_position_pct": 35, "suggest_position_pct": 10}
        assert rule.check(ctx).result == RuleResult.ADJUSTED

    def test_07_total_position(self):
        rule = CheckTotalPosition()
        ctx = {"current_total_position_pct": 75, "suggest_position_pct": 10}
        assert rule.check(ctx).result == RuleResult.REJECTED

    def test_08_trade_frequency(self):
        rule = CheckTradeFrequency()
        assert rule.check({"daily_trade_count": 5, "max_daily_trades": 5}).result == RuleResult.REJECTED
        assert rule.check({"daily_trade_count": 2, "max_daily_trades": 5}).result == RuleResult.APPROVED

    def test_09_limit_up_buy(self):
        rule = CheckLimitUpBuy()
        ctx = {"is_limit_up": True, "limit_up_sell_qty": 1000, "suggest_volume": 200}
        assert rule.check(ctx).result == RuleResult.ADJUSTED  # 200 > 1000*0.1=100

    def test_10_limit_down_sell(self):
        rule = CheckLimitDownSell()
        ctx = {"is_limit_down": True, "limit_down_buy_qty": 500, "suggest_volume": 100}
        assert rule.check(ctx).result == RuleResult.ADJUSTED  # 100 > 50

    def test_11_liquidity_impact(self):
        rule = CheckLiquidityImpact()
        ctx = {"avg_daily_amount": 10_000_000, "suggest_buy_amount": 200_000,
               "suggest_price": 10.0}
        assert rule.check(ctx).result == RuleResult.ADJUSTED  # 20万 > 10万(1%)

    def test_12_top3_concentration(self):
        rule = CheckTop3Concentration()
        ctx = {"top3_position_pct": 45, "suggest_position_pct": 10}
        assert rule.check(ctx).result == RuleResult.ADJUSTED  # 45+10=55 > 50

    def test_13_overnight_risk(self):
        rule = CheckOvernightRisk()
        ctx = {"current_time": datetime(2026, 6, 8, 14, 50), "direction": "BUY"}
        assert rule.check(ctx).result == RuleResult.REJECTED
        ctx2 = {"current_time": datetime(2026, 6, 8, 14, 50), "direction": "SELL"}
        assert rule.check(ctx2).result == RuleResult.APPROVED  # Sell allowed

    def test_14_strategy_circuit_breaker(self):
        rule = CheckStrategyCircuitBreaker()
        assert rule.check({"strategy_daily_pnl_pct": -4.0}).result == RuleResult.REJECTED
        assert rule.check({"strategy_daily_pnl_pct": -1.0}).result == RuleResult.APPROVED


# ═══════════════════════ Intra-Trade Rule Tests (8) ═══════════════════════

class TestIntraTradeRules:

    def test_15_single_stop_loss(self):
        rule = CheckSingleStopLoss()
        assert rule.check({"position_pnl_pct": -6.0}).result == RuleResult.REJECTED
        assert rule.check({"position_pnl_pct": -2.0}).result == RuleResult.APPROVED

    def test_16_daily_stop_loss(self):
        rule = CheckDailyStopLoss()
        assert rule.check({"daily_pnl_pct": -6.0}).result == RuleResult.REJECTED

    def test_17_consecutive_losses(self):
        rule = CheckConsecutiveLosses()
        assert rule.check({"consecutive_losses": 3}).result == RuleResult.REJECTED
        assert rule.check({"consecutive_losses": 1}).result == RuleResult.APPROVED

    def test_18_index_meltdown_light(self):
        rule = CheckIndexMeltdownLight()
        ctx = {"hs300_drop_pct": -4.0, "current_total_position_pct": 80}
        result = rule.check(ctx)
        assert result.result == RuleResult.ADJUSTED

    def test_19_black_swan(self):
        rule = CheckBlackSwan()
        assert rule.check({"hs300_drop_pct": -6.0, "limit_down_count": 50}).result == RuleResult.REJECTED
        assert rule.check({"hs300_drop_pct": -2.0, "limit_down_count": 150}).result == RuleResult.REJECTED
        assert rule.check({"hs300_drop_pct": -1.0, "limit_down_count": 20}).result == RuleResult.APPROVED

    def test_20_data_disconnect(self):
        rule = CheckDataDisconnect()
        assert rule.check({"data_disconnected_seconds": 60}).result == RuleResult.REJECTED
        assert rule.check({"data_disconnected_seconds": 10}).result == RuleResult.APPROVED

    def test_21_abnormal_volatility(self):
        rule = CheckAbnormalVolatility()
        assert rule.check({"volatility_1min_pct": 7.0}).result == RuleResult.REJECTED

    def test_22_strategy_timeout(self):
        rule = CheckStrategyTimeout()
        assert rule.check({"strategy_elapsed_seconds": 45}).result == RuleResult.REJECTED
        assert rule.check({"strategy_elapsed_seconds": 10}).result == RuleResult.APPROVED


# ═══════════════════════ Engine Integration Tests ═══════════════════════

class TestRiskEngine:

    def setup_method(self):
        self.engine = RiskEngine()

    def test_pre_trade_rejects_st(self):
        signal = {"signal_id": "S001", "stock_code": "000001", "stock_name": "*ST测试",
                  "volume": 1000, "price": 10.0, "suggest_position_pct": 5}
        decision = self.engine.pre_trade_check(signal, {"current_time": datetime(2026, 6, 8, 10, 0)})
        assert decision.final_result == RuleResult.REJECTED

    def test_pre_trade_approves_normal(self):
        signal = {"signal_id": "S002", "stock_code": "600519", "stock_name": "贵州茅台",
                  "volume": 100, "price": 1500.0, "suggest_position_pct": 5}
        ctx = {
            "current_time": datetime(2026, 6, 8, 10, 0),
            "avg_daily_amount": 5e9,
            "current_single_position_pct": 0,
            "current_total_position_pct": 10,
        }
        decision = self.engine.pre_trade_check(signal, ctx)
        assert decision.final_result in (RuleResult.APPROVED, RuleResult.ADJUSTED)

    def test_engine_has_all_rules(self):
        rules = self.engine.get_all_rules()
        assert len(rules) == 22

    def test_chain_stops_at_p0_reject(self):
        """P0拒绝时责任链应该立即停止"""
        signal = {"signal_id": "S003", "stock_code": "000001", "stock_name": "*ST华泽",
                  "volume": 100, "price": 10.0, "suggest_position_pct": 1}
        decision = self.engine.pre_trade_check(signal, {"current_time": datetime(2026, 6, 8, 10, 0)})
        # After ST reject (P0), shouldn't process further P1/P2 rules
        p1_rules_checked = [c for c in decision.check_results if c.priority in (Priority.P1, Priority.P2)]
        assert len(p1_rules_checked) == 0


# ═══════════════════════ Monitor Tests ═══════════════════════

class TestMonitor:

    def test_monitor_init(self):
        engine = RiskEngine()
        monitor = IntradayMonitor(engine, check_interval=10)
        assert not monitor._running
        assert monitor.interval == 10

    def test_monitor_market_update(self):
        engine = RiskEngine()
        monitor = IntradayMonitor(engine)
        monitor.update_market_data(-2.5, 30)
        assert monitor.hs300_drop_pct == -2.5
        assert monitor.limit_down_count == 30
        assert monitor.data_disconnected_seconds == 0.0


# ═══════════════════════ Audit Tests ═══════════════════════

class TestAudit:

    def test_audit_record(self):
        trail = AuditTrail()
        decision = RiskDecision(signal_id="S001", final_result=RuleResult.REJECTED,
                                reject_reason="ST_FILTER")
        trail.record(decision)
        assert len(trail._decisions) == 1

    def test_audit_daily_report(self):
        trail = AuditTrail()
        decision = RiskDecision(signal_id="S002", final_result=RuleResult.APPROVED)
        trail.record(decision)
        report = trail.daily_report()
        assert report["total_checks"] > 0


# ═══════════════════════ Rule Count Verification ═══════════════════════

def test_22_rules_total():
    assert len(PRE_TRADE_RULES) == 14
    assert len(INTRA_TRADE_RULES) == 8
    assert len(ALL_RULES) == 22


def test_all_rules_have_priority():
    for rule in ALL_RULES:
        assert rule.priority in (Priority.P0, Priority.P1, Priority.P2)
        assert rule.rule_id.startswith("RC-")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
