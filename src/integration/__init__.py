"""CROWS 实战集成层 — Codex + Hermes + Claude 三Agent协同交易系统

分工:
  Codex:  盘前选股方案设计 (宏观/板块/Chokepoint排序)
  Hermes: 盘中信号计算 + 数据执行
  Claude: 风控审计 + 信号质量复核
"""
from .agent_orchestrator import AgentOrchestrator, TaskRouter
from .signal_generator import SignalGenerator, AuctionSignal, DipSignal
from .trading_loop import TradingLoop, TradingSession
