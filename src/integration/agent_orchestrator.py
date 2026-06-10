"""Agent协作编排 — Codex(设计) → Hermes(执行) → Claude(审计) 三Agent流水线

工作流:
  盘前(9:00):  Codex 宏观研判 + 板块排序 + Chokepoint选股方案
  盘中(9:25):  Hermes 竞价信号 + 龙头低吸信号计算
  盘中(9:30):  风控审批 → 执行
  盘中(14:50): Claude 当日交易审计 + 信号质量评分
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from datetime import datetime, time
from typing import List, Dict, Optional
from dataclasses import dataclass, field
from enum import Enum

from src.utils.cache import cached, agent_cache


class AgentRole(Enum):
    CODEX = "codex"      # 盘前设计
    HERMES = "hermes"    # 盘中执行
    CLAUDE = "claude"    # 风控审计


@dataclass
class AgentTask:
    """Agent任务定义"""
    task_id: str
    role: AgentRole
    description: str
    input_data: dict = field(default_factory=dict)
    output: Optional[dict] = None
    status: str = "PENDING"  # PENDING → RUNNING → DONE → FAILED
    logs: List[str] = field(default_factory=list)


class TaskRouter:
    """任务路由器 — 根据时段和任务类型自动分派Agent"""

    @staticmethod
    def route(task_desc: str, current_time: datetime = None) -> AgentRole:
        """根据任务描述和时间自动选择Agent"""
        now = current_time or datetime.now()
        t = now.time()
        desc_lower = task_desc.lower()

        # 盘前(9:00-9:25): Codex负责设计
        if time(9, 0) <= t <= time(9, 25):
            return AgentRole.CODEX

        # 盘中(9:25-14:50): Hermes负责执行
        if time(9, 25) < t < time(14, 50):
            if any(kw in desc_lower for kw in ("信号", "计算", "扫描", "数据", "执行", "下单")):
                return AgentRole.HERMES

        # 盘后/审计: Claude负责
        if any(kw in desc_lower for kw in ("审计", "复核", "审查", "检查", "质量")):
            return AgentRole.CLAUDE

        # 默认: Hermes执行
        return AgentRole.HERMES

    @staticmethod
    def pre_market_tasks() -> List[str]:
        """盘前任务清单 (Codex负责)"""
        return [
            "宏观环境研判: 美股隔夜/外盘期货/人民币汇率/央行政策",
            "板块强度排序: 涨跌家数比/连板高度/资金流向/量能分布",
            "Chokepoint选股: 主线评分排序 → Top10标的池",
            "仓位方案: 根据市场温度设定总仓位上限",
        ]

    @staticmethod
    def intraday_tasks() -> List[str]:
        """盘中任务清单 (Hermes负责)"""
        return [
            "竞价信号: 9:25竞价量比>2.0 + 高开2-5% + 未涨停",
            "龙头低吸: 强势股回踩5日线 + 缩量 + 未破前低",
            "实时风控: 每5秒巡检持仓止损线",
            "信号执行: 通过风控审批后QMT下单",
        ]

    @staticmethod
    def post_market_tasks() -> List[str]:
        """盘后任务清单 (Claude负责)"""
        return [
            "交易复盘: 当日所有成交记录审计",
            "信号质量: 计算命中率/盈亏比/信号衰减",
            "风控报告: 当日风控触发记录汇总",
            "策略参数: 评估是否需要调整权重",
        ]


class AgentOrchestrator:
    """三Agent协同编排器 — 按时段自动调度Codex/Hermes/Claude"""

    def __init__(self):
        self.tasks: List[AgentTask] = []
        self.router = TaskRouter()
        self._task_counter = 0

    # ── Codex: 盘前选股方案 (≤40行) ──

    @cached(agent="codex", task_type="pre_market_plan", ttl=300)
    def codex_pre_market_plan(self, market_data: dict = None) -> dict:
        """Codex盘前方案: 宏观→板块→Chokepoint→仓位 (缓存5分钟)"""
        data = market_data or self._mock_market_data()
        task = AgentTask(f"CODEX-{self._next_id()}", AgentRole.CODEX,
                         "盘前选股方案设计", data)
        task.status = "RUNNING"

        # 1. 宏观研判
        macro = self._assess_macro(data)
        task.logs.append(f"宏观: {macro['outlook']} (温度:{macro['temperature']}/100)")

        # 2. 板块排序
        sectors = self._rank_sectors(data)
        top3_names = [s["name"] for s in sectors[:3]]
        task.logs.append(f"板块Top3: {top3_names}")

        # 3. Chokepoint选股 (调用已有框架)
        from config import CHOKEPOINT_FRAMEWORK
        picks = self._chokepoint_top_picks(CHOKEPOINT_FRAMEWORK, top_n=10)
        task.logs.append(f"Chokepoint标的: {len(picks)}只")

        # 4. 仓位方案
        position_plan = self._position_plan(macro["temperature"])
        task.logs.append(f"仓位: {position_plan['total_pct']}%")

        task.output = {
            "macro": macro, "sectors": sectors[:5],
            "picks": picks, "position_plan": position_plan,
        }
        task.status = "DONE"
        self.tasks.append(task)
        return task.output

    def _assess_macro(self, data: dict) -> dict:
        """宏观环境研判 (≤15行)"""
        temp = data.get("market_temperature", 50)
        if temp >= 70: outlook = "强势市场，积极做多"
        elif temp >= 50: outlook = "震荡偏强，精选个股"
        elif temp >= 30: outlook = "震荡偏弱，控制仓位"
        else: outlook = "弱势市场，防御为主"
        return {"outlook": outlook, "temperature": temp}

    def _rank_sectors(self, data: dict) -> List[dict]:
        """板块强度排序 (≤15行)"""
        sectors = data.get("sector_data", [])
        ranked = sorted(sectors, key=lambda s: (
            s.get("up_down_ratio", 0) * 0.3 +
            s.get("money_flow_score", 0) * 0.4 +
            s.get("volume_score", 0) * 0.3
        ), reverse=True)
        return ranked

    def _chokepoint_top_picks(self, framework: dict, top_n: int = 10) -> List[dict]:
        """从Chokepoint框架选出Top N标的 (≤15行)"""
        picks = []
        for chain, positions in framework.items():
            for pos_name, info in positions.items():
                score = info.get("score", info) if isinstance(info, dict) else info
                picks.append({"chain": chain, "position": pos_name, "score": score})
        picks.sort(key=lambda x: x["score"], reverse=True)
        return picks[:top_n]

    def _position_plan(self, temperature: float) -> dict:
        """根据市场温度定仓位 (≤10行)"""
        if temperature >= 80: total_pct, single_pct = 80, 20
        elif temperature >= 60: total_pct, single_pct = 60, 15
        elif temperature >= 40: total_pct, single_pct = 40, 10
        else: total_pct, single_pct = 20, 5
        return {"total_pct": total_pct, "single_pct": single_pct}

    # ── Hermes: 盘中信号执行 (≤40行) ──

    @cached(agent="hermes", task_type="execute_signal", ttl=60)
    def hermes_execute_signal(self, signal: dict, quotes: dict = None) -> dict:
        """Hermes执行信号: 计算 → 风控 → 下单 (缓存60秒)"""
        task = AgentTask(f"HERMES-{self._next_id()}", AgentRole.HERMES,
                         f"执行信号: {signal.get('stock_code')}", signal)
        task.status = "RUNNING"

        # 1. 补充实时数据
        enriched = self._enrich_signal(signal, quotes or {})
        task.logs.append(f"数据补充完成: {list(enriched.keys())}")

        # 2. 风控审批 (调用T4引擎)
        from src.risk.engine import RiskEngine
        engine = RiskEngine()
        ctx = {"current_time": datetime.now(),
               "avg_daily_amount": enriched.get("avg_daily_amount", 5e9),
               "current_total_position_pct": enriched.get("current_total_position_pct", 0)}
        decision = engine.pre_trade_check(signal, ctx)
        task.logs.append(f"风控: {decision.final_result.value} {decision.reject_reason}")

        # 3. 执行 (Mock/实盘)
        from src.risk.checks import RuleResult
        executed = decision.final_result != RuleResult.REJECTED
        task.logs.append(f"执行: {'已下单' if executed else '已拒绝'}")

        task.output = {"enriched": enriched, "decision": decision.final_result.value,
                       "executed": executed}
        task.status = "DONE"
        self.tasks.append(task)
        return task.output

    def _enrich_signal(self, signal: dict, quotes: dict) -> dict:
        """补充信号数据 (≤10行)"""
        code = signal.get("stock_code", "")
        return {**signal,
                "latest_price": quotes.get(code, {}).get("最新价", signal.get("price", 0)),
                "volume_ratio": quotes.get(code, {}).get("量比", 1.0),
                "avg_daily_amount": signal.get("avg_daily_amount", 5e9),
                "current_total_position_pct": 0}

    # ── Claude: 风控审计 (≤40行) ──

    def claude_audit_session(self, trades: List[dict] = None) -> dict:
        """Claude审计: 当日交易复盘 + 信号质量评分"""
        task = AgentTask(f"CLAUDE-{self._next_id()}", AgentRole.CLAUDE,
                         "当日交易审计", {"trade_count": len(trades or [])})
        task.status = "RUNNING"

        trades = trades or []
        # 1. 交易统计
        stats = self._trade_stats(trades)
        task.logs.append(f"交易: {stats['total']}笔 胜率:{stats['win_rate']}%")

        # 2. 信号质量评分
        quality = self._signal_quality(trades)
        task.logs.append(f"信号质量: {quality['grade']} ({quality['score']}/100)")

        # 3. 风控审计
        from src.risk.audit import audit
        report = audit.daily_report()
        task.logs.append(f"风控: {report['total_checks']}次检查 "
                         f"拒绝率:{report['rejection_rate_pct']}%")

        # 4. 策略建议
        suggestion = self._strategy_advice(stats, quality)
        task.logs.append(f"建议: {suggestion}")

        task.output = {"stats": stats, "quality": quality,
                       "risk_report": report, "suggestion": suggestion}
        task.status = "DONE"
        self.tasks.append(task)
        return task.output

    def _trade_stats(self, trades: List[dict]) -> dict:
        """交易统计 (≤12行)"""
        if not trades: return {"total": 0, "win_rate": 0, "avg_pnl": 0}
        total = len(trades)
        wins = sum(1 for t in trades if t.get("pnl", 0) > 0)
        avg_pnl = sum(t.get("pnl", 0) for t in trades) / max(total, 1)
        return {"total": total, "win_rate": round(wins / max(total, 1) * 100, 1),
                "avg_pnl": round(avg_pnl, 2), "best": max((t.get("pnl", 0) for t in trades), default=0),
                "worst": min((t.get("pnl", 0) for t in trades), default=0)}

    def _signal_quality(self, trades: List[dict]) -> dict:
        """信号质量评分 (≤12行)"""
        if len(trades) < 5: return {"score": 60, "grade": "C (数据不足)"}
        wr = sum(1 for t in trades if t.get("pnl", 0) > 0) / len(trades) * 100
        avg = sum(t.get("pnl", 0) for t in trades) / len(trades)
        score = min(100, wr * 0.5 + max(0, avg / 10) * 50)
        grade = "A" if score >= 80 else ("B" if score >= 60 else "C")
        return {"score": round(score, 1), "grade": grade, "win_rate": round(wr, 1)}

    def _strategy_advice(self, stats: dict, quality: dict) -> str:
        """策略调整建议 (≤8行)"""
        if quality["score"] >= 80: return "策略表现优秀，维持当前参数"
        if quality["score"] >= 60: return "建议微调因子权重，关注回撤"
        return "建议暂停策略，重新回测验证参数"

    # ── 工具方法 ──

    def _next_id(self) -> int:
        self._task_counter += 1
        return self._task_counter

    def _mock_market_data(self) -> dict:
        """Mock市场数据 (可测)"""
        return {
            "market_temperature": 65,
            "sector_data": [
                {"name": "AI算力", "up_down_ratio": 0.75, "money_flow_score": 80, "volume_score": 70},
                {"name": "半导体", "up_down_ratio": 0.68, "money_flow_score": 75, "volume_score": 65},
                {"name": "新能源车", "up_down_ratio": 0.55, "money_flow_score": 60, "volume_score": 55},
            ],
            "index_data": {"sh000001": 3250.0, "sz399001": 11800.0, "hs300": 3950.0},
        }

    def get_task_log(self) -> str:
        return "\n".join(f"[{t.role.value.upper()}] {t.status}: {t.description}"
                         for t in self.tasks[-20:])
