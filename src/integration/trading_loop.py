"""交易主循环 — 按时间线调度 Codex → Hermes → Claude 全流程

时间线:
  09:00  Codex 盘前方案 (宏观/板块/Chokepoint选股)
  09:25  Hermes 竞价信号 + 龙头低吸扫描
  09:30  风控审批 → 执行开仓
  09:30-14:45  盘中实时风控巡检
  14:50  Claude 当日审计 + 信号质量评分
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import time
import threading
from datetime import datetime, time as dtime
from typing import Dict, List, Optional, Callable
from dataclasses import dataclass, field
from enum import Enum


class SessionPhase(Enum):
    PRE_MARKET = "pre_market"      # 09:00-09:25
    AUCTION = "auction"            # 09:25-09:30
    TRADING = "trading"            # 09:30-14:45
    PRE_CLOSE = "pre_close"        # 14:45-15:00
    POST_MARKET = "post_market"    # 15:00+
    CLOSED = "closed"


@dataclass
class SessionState:
    """交易会话状态"""
    phase: SessionPhase = SessionPhase.CLOSED
    total_position_pct: float = 0.0
    daily_trades: int = 0
    daily_pnl: float = 0.0
    signals_today: List[dict] = field(default_factory=list)
    trades_today: List[dict] = field(default_factory=list)
    risk_alerts: List[dict] = field(default_factory=list)


class TradingSession:
    """单个交易日会话 — 管理当天所有状态"""

    def __init__(self):
        self.state = SessionState()
        self.start_time: Optional[datetime] = None

    def reset(self):
        """重置当日状态 (新交易日)"""
        self.state = SessionState()
        self.start_time = datetime.now()

    def record_signal(self, signal: dict):
        self.state.signals_today.append(signal)

    def record_trade(self, trade: dict):
        self.state.trades_today.append(trade)
        self.state.daily_trades += 1

    def record_alert(self, alert: dict):
        self.state.risk_alerts.append(alert)


class TradingLoop:
    """交易主循环 — 按时间线调度全流程

    使用方式:
      loop = TradingLoop()
      loop.run(mode="mock")  # Mock测试
      loop.run(mode="live")  # 实盘
    """

    def __init__(self, mode: str = "mock"):
        self.mode = mode
        self.session = TradingSession()
        self._running = False
        self._thread: Optional[threading.Thread] = None

        # 组件 (惰性初始化)
        self._orchestrator = None
        self._signal_gen = None
        self._risk_monitor = None

        # 回调
        self.on_signal: Optional[Callable] = None
        self.on_trade: Optional[Callable] = None
        self.on_alert: Optional[Callable] = None

    @property
    def orchestrator(self):
        if self._orchestrator is None:
            from .agent_orchestrator import AgentOrchestrator
            self._orchestrator = AgentOrchestrator()
        return self._orchestrator

    @property
    def signal_gen(self):
        if self._signal_gen is None:
            from .signal_generator import SignalGenerator
            self._signal_gen = SignalGenerator()
        return self._signal_gen

    @property
    def risk_monitor(self):
        if self._risk_monitor is None:
            from src.risk.monitor import IntradayMonitor
            from src.risk.engine import RiskEngine
            self._risk_monitor = IntradayMonitor(RiskEngine())
        return self._risk_monitor

    # ── 主循环 (≤40行) ──

    def run(self, mode: str = "mock"):
        """执行一个完整交易日流程 (Mock/实盘)"""
        self.mode = mode
        self.session.reset()

        now = datetime.now()
        phase = self._current_phase(now)

        print(f"\n{'='*50}")
        print(f"  CROWS 交易循环启动 [{mode.upper()}]")
        print(f"  时间: {now:%Y-%m-%d %H:%M}  阶段: {phase.value}")
        print(f"{'='*50}\n")

        results = {}

        if phase == SessionPhase.PRE_MARKET or self.mode == "mock":
            results["pre_market"] = self._phase_pre_market()
            self.session.state.phase = SessionPhase.PRE_MARKET

        if phase.value <= SessionPhase.AUCTION.value or self.mode == "mock":
            results["auction"] = self._phase_auction()
            self.session.state.phase = SessionPhase.AUCTION

        if phase.value <= SessionPhase.TRADING.value or self.mode == "mock":
            results["trading"] = self._phase_trading()
            self.session.state.phase = SessionPhase.TRADING

        if self.mode == "mock" or phase in (SessionPhase.PRE_CLOSE, SessionPhase.POST_MARKET):
            results["post_market"] = self._phase_post_market()
            self.session.state.phase = SessionPhase.POST_MARKET

        self._print_summary(results)
        return results

    def _current_phase(self, now: datetime) -> SessionPhase:
        """根据当前时间判断交易阶段"""
        t = now.time()
        if now.weekday() >= 5: return SessionPhase.CLOSED
        if t < dtime(9, 0): return SessionPhase.PRE_MARKET
        if t < dtime(9, 25): return SessionPhase.AUCTION
        if t < dtime(14, 45): return SessionPhase.TRADING
        if t < dtime(15, 0): return SessionPhase.PRE_CLOSE
        return SessionPhase.POST_MARKET

    # ── 各阶段实现 (每阶段≤25行) ──

    def _phase_pre_market(self) -> dict:
        """盘前: Codex选股方案"""
        print("--- [09:00] Codex 盘前方案 ---")
        plan = self.orchestrator.codex_pre_market_plan()
        print(f"  宏观: {plan['macro']['outlook']}")
        print(f"  仓位: {plan['position_plan']['total_pct']}%")
        print(f"  标的: {len(plan['picks'])}只")
        return plan

    def _phase_auction(self) -> dict:
        """竞价: Hermes扫描信号"""
        print("--- [09:25] Hermes 竞价扫描 ---")

        # 获取标的池 (从盘前方案)
        plan = self.orchestrator.tasks[-1].output if self.orchestrator.tasks else {}
        picks = plan.get("picks", []) if plan else []

        # Mock竞价数据
        candidates = [{
            "stock_code": f"60{i:04d}", "stock_name": f"测试股{i}",
            "auction_vol_ratio": 2.5 + (i % 5) * 0.3,
            "open_pct": 2.0 + (i % 6) * 0.5,
            "is_limit_up": False, "price": 15.0 + i,
            "industry": p.get("chain", "AI算力"),
        } for i, p in enumerate(picks[:10] if picks else range(10))]

        auction_signals = self.signal_gen.scan_auction(candidates)
        dip_signals = self.signal_gen.scan_dip(
            [c["stock_code"] for c in candidates])

        total = len(auction_signals) + len(dip_signals)
        for s in auction_signals:
            self.session.record_signal({"type": "auction", **s.__dict__})
        for s in dip_signals:
            self.session.record_signal({"type": "dip", **s.__dict__})

        print(f"  竞价信号: {len(auction_signals)} 个")
        print(f"  低吸信号: {len(dip_signals)} 个")
        return {"auction": auction_signals, "dip": dip_signals, "total": total}

    def _phase_trading(self) -> dict:
        """盘中: 风控审批 → 执行"""
        print("--- [09:30] 风控审批+执行 ---")
        executed = 0
        for sig in self.session.state.signals_today:
            result = self.orchestrator.hermes_execute_signal(sig)
            if result.get("executed"):
                executed += 1
                self.session.record_trade({"signal": sig, "result": result,
                                           "time": datetime.now().isoformat()})

        # 启动风控监控 (Mock: 单次巡检)
        if self.mode == "mock":
            self.risk_monitor._tick()
        elif self.mode == "live":
            self.risk_monitor.start()

        print(f"  执行: {executed}/{len(self.session.state.signals_today)} 个信号")
        return {"executed": executed, "total": len(self.session.state.signals_today)}

    def _phase_post_market(self) -> dict:
        """盘后: Claude审计"""
        print("--- [15:00] Claude 审计 ---")
        audit = self.orchestrator.claude_audit_session(
            self.session.state.trades_today)
        print(f"  审计: {audit['stats']['total']}笔 胜率{audit['stats']['win_rate']}%")
        print(f"  质量: {audit['quality']['grade']} ({audit['quality']['score']}/100)")
        return audit

    # ── 工具方法 ──

    def _print_summary(self, results: dict):
        """打印交易日总结"""
        print(f"\n{'='*50}")
        print(f"  交易日结束 [{self.mode.upper()}]")
        print(f"  信号: {len(self.session.state.signals_today)}")
        print(f"  交易: {len(self.session.state.trades_today)}")
        print(f"{'='*50}\n")

    def get_status(self) -> dict:
        return {
            "phase": self.session.state.phase.value,
            "mode": self.mode,
            "daily_trades": self.session.state.daily_trades,
            "signals": len(self.session.state.signals_today),
            "alerts": len(self.session.state.risk_alerts),
        }


if __name__ == "__main__":
    # Mock测试运行
    loop = TradingLoop(mode="mock")
    results = loop.run()
    print("\n=== 各阶段输出 ===")
    for phase, data in results.items():
        if isinstance(data, dict):
            print(f"\n{phase}: {list(data.keys())}")
    print(f"\n{loop.orchestrator.get_task_log()}")
