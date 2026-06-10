"""CROWS 事后审计模块 — 永久记录所有风控决策"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import json
from datetime import datetime, timedelta
from typing import List, Dict, Optional

from .checks import CheckResult, RuleResult
from .engine import RiskDecision
from src.database import db
from src.logger import risk_logger as logger


class AuditTrail:
    """风控审计追踪 — 所有决策永久记录"""

    def __init__(self):
        self._decisions: List[RiskDecision] = []

    def record(self, decision: RiskDecision):
        """记录风控决策到数据库和内存"""
        self._decisions.append(decision)

        # Persist to SQLite
        db.insert_risk_log(
            rule_id="COMPOSITE",
            result=decision.final_result.value,
            stock_code=decision.signal_id,
            params={
                "adjusted_volume": decision.adjusted_volume,
                "adjusted_pct": decision.adjusted_position_pct,
                "reject_reason": decision.reject_reason,
                "checks": [{
                    "rule_id": cr.rule_id,
                    "result": cr.result.value,
                    "reason": cr.reason,
                } for cr in decision.check_results],
            },
            reason=decision.reject_reason,
        )

        # Log to structured log
        if decision.final_result != RuleResult.APPROVED:
            logger.warning(json.dumps({
                "event": "risk_rejected",
                "signal_id": decision.signal_id,
                "result": decision.final_result.value,
                "reason": decision.reject_reason,
                "time": decision.decision_time.isoformat(),
            }, ensure_ascii=False))
        else:
            logger.info(json.dumps({
                "event": "risk_approved",
                "signal_id": decision.signal_id,
                "time": decision.decision_time.isoformat(),
            }, ensure_ascii=False))

    def record_rule_result(self, rule_id: str, result: RuleResult,
                           stock_code: str = None, reason: str = None):
        db.insert_risk_log(rule_id=rule_id, result=result.value,
                           stock_code=stock_code, reason=reason)

    def query(self, start: datetime = None, end: datetime = None,
              result_filter: str = None) -> List[dict]:
        """查询风控记录"""
        cursor = db.conn
        query = "SELECT * FROM risk_logs WHERE 1=1"
        params = []
        if start:
            query += " AND log_time >= ?"
            params.append(start)
        if end:
            query += " AND log_time <= ?"
            params.append(end)
        if result_filter:
            query += " AND result = ?"
            params.append(result_filter)
        query += " ORDER BY log_time DESC LIMIT 500"
        return [dict(r) for r in cursor.execute(query, params).fetchall()]

    def daily_report(self, date: datetime = None) -> dict:
        """每日风控报告"""
        date = date or datetime.now()
        start = date.replace(hour=0, minute=0, second=0)
        end = start + timedelta(days=1)
        logs = self.query(start, end)

        total = len(logs)
        rejected = sum(1 for l in logs if l["result"] == "REJECTED")
        adjusted = sum(1 for l in logs if l["result"] == "ADJUSTED")
        approved = sum(1 for l in logs if l["result"] == "APPROVED")

        # Top rejected rules
        from collections import Counter
        rule_counts = Counter(l["rule_id"] for l in logs if l["result"] == "REJECTED")

        return {
            "date": date.strftime("%Y-%m-%d"),
            "total_checks": total,
            "approved": approved,
            "rejected": rejected,
            "adjusted": adjusted,
            "rejection_rate_pct": round(rejected / max(total, 1) * 100, 1),
            "top_rejected_rules": rule_counts.most_common(5),
            "details": logs[:20],
        }

    def get_summary(self) -> dict:
        return {
            "total_decisions": len(self._decisions),
            "last_decision_time": self._decisions[-1].decision_time.isoformat()
            if self._decisions else "N/A",
        }


# Global instance
audit = AuditTrail()
