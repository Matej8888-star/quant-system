"""CROWS V2 闭环流程控制器

闭环: 04_审计 → 05_裁决 → 06_修复 → 07_复审 → 08_归档
特点: 最大3轮迭代、Agent间JSON通信、人工干预入口
"""
import json
import time
import threading
from datetime import datetime
from typing import Dict, List, Optional
from dataclasses import dataclass, field
from enum import Enum


class StepStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    SKIPPED = "skipped"


class Verdict(Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    NEEDS_HUMAN = "NEEDS_HUMAN"


@dataclass
class FlowStep:
    """单个流程步骤"""
    step_id: str           # 04_audit, 05_judge, 06_fix, 07_reaudit, 08_archive
    name: str              # 显示名称
    agent: str             # 负责Agent (codex/hermes/claude)
    status: StepStatus = StepStatus.PENDING
    input_json: dict = field(default_factory=dict)
    output_json: dict = field(default_factory=dict)
    thinking: str = ""     # Agent思考摘要
    started_at: str = ""
    finished_at: str = ""
    iteration: int = 0


@dataclass
class FlowState:
    """闭环流程完整状态"""
    task_id: str
    description: str
    steps: List[FlowStep] = field(default_factory=list)
    current_step: str = ""
    iteration: int = 0
    max_iterations: int = 3
    human_feedback: List[dict] = field(default_factory=list)
    final_result: Optional[dict] = None
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    status: str = "PENDING"  # PENDING → RUNNING → DONE/FAILED


class FlowController:
    """闭环流程控制器"""

    def __init__(self, max_iterations: int = 3):
        self.max_iterations = max_iterations
        self.state: Optional[FlowState] = None
        self._lock = threading.Lock()
        self._callbacks: Dict[str, callable] = {}

    def register_agent(self, agent_name: str, callback: callable):
        """注册Agent回调函数"""
        self._callbacks[agent_name] = callback

    def run_full_loop(self, task_desc: str, task_id: str = None) -> FlowState:
        """执行完整闭环: 04→05→06→07→08"""
        import uuid
        tid = task_id or str(uuid.uuid4())[:8]

        self.state = FlowState(
            task_id=tid, description=task_desc,
            steps=[
                FlowStep("04_audit", "审计", "claude"),
                FlowStep("05_judge", "裁决", "codex"),
                FlowStep("06_fix", "修复", "hermes"),
                FlowStep("07_reaudit", "复审", "claude"),
                FlowStep("08_archive", "归档", "claude"),
            ]
        )

        for iteration in range(1, self.max_iterations + 1):
            self.state.iteration = iteration

            # Step 04: 审计 (Claude)
            result = self._run_step("04_audit", {
                "task": task_desc, "iteration": iteration,
                "human_feedback": [f["text"] for f in self.state.human_feedback],
                "previous_verdict": self.state.steps[1].output_json.get("verdict") if iteration > 1 else None,
                "previous_fixes": self.state.steps[2].output_json.get("fixes") if iteration > 1 else None,
            })
            if result.get("status") == "error":
                return self.state

            # Step 05: 裁决 (Codex)
            verdict = self._run_step("05_judge", {
                "audit_result": self.state.steps[0].output_json,
                "iteration": iteration,
            })
            v = verdict.get("verdict", "FAIL")

            if v == "PASS":
                self._run_step("08_archive", {"all_steps": [s.output_json for s in self.state.steps]})
                self.state.final_result = {"verdict": "PASS", "iteration": iteration}
                self.state.status = "DONE"
                return self.state

            if v == "NEEDS_HUMAN":
                self.state.status = "WAITING_HUMAN"
                return self.state

            # Step 06: 修复 (Hermes)
            self._run_step("06_fix", {
                "audit_issues": self.state.steps[0].output_json.get("issues", []),
                "verdict_reason": verdict.get("reason", ""),
                "iteration": iteration,
            })

            # Step 07: 复审 (Claude)
            re_audit = self._run_step("07_reaudit", {
                "original_audit": self.state.steps[0].output_json,
                "fixes_applied": self.state.steps[2].output_json,
                "iteration": iteration,
            })
            if re_audit.get("all_fixed", False):
                self._run_step("08_archive", {"all_steps": [s.output_json for s in self.state.steps]})
                self.state.final_result = {"verdict": "PASS", "iteration": iteration}
                self.state.status = "DONE"
                return self.state

        # 超过最大迭代
        self.state.status = "FAILED"
        self.state.final_result = {"verdict": "FAIL", "reason": f"超过{self.max_iterations}轮迭代"}
        return self.state

    def _run_step(self, step_id: str, input_data: dict) -> dict:
        """执行单个步骤"""
        step = next((s for s in self.state.steps if s.step_id == step_id), None)
        if step is None:
            return {"status": "error", "reason": f"未知步骤: {step_id}"}

        step.status = StepStatus.RUNNING
        step.iteration = self.state.iteration
        step.input_json = input_data
        step.started_at = datetime.now().isoformat()
        self.state.current_step = step_id

        # 调用对应Agent
        agent = step.agent
        if agent in self._callbacks:
            try:
                output = self._callbacks[agent](step_id, input_data)
                step.output_json = output
                step.thinking = output.get("thinking", f"{agent} completed {step_id}")
                step.status = StepStatus.DONE
            except Exception as e:
                step.output_json = {"error": str(e)}
                step.thinking = f"Error: {e}"
                step.status = StepStatus.FAILED
        else:
            # Mock agent (测试用)
            step.output_json = self._mock_agent(agent, step_id, input_data)
            step.thinking = step.output_json.get("thinking", f"[MOCK] {agent} processed {step_id}")
            step.status = StepStatus.DONE

        step.finished_at = datetime.now().isoformat()
        return step.output_json

    def _mock_agent(self, agent: str, step_id: str, data: dict) -> dict:
        """Mock Agent响应 (可测试)"""
        iteration = data.get("iteration", 1)
        if step_id == "04_audit":
            issues = [
                {"severity": "一般", "desc": "代码缺少异常处理", "file": "main.py:42"},
                {"severity": "建议", "desc": "添加日志记录", "file": "main.py:55"},
            ] if iteration == 1 else [
                {"severity": "建议", "desc": "变量命名可优化", "file": "main.py:10"},
            ]
            return {"thinking": f"审计发现{len(issues)}个问题", "issues": issues,
                    "total_issues": len(issues), "pass_threshold": 3}
        elif step_id == "05_judge":
            issues = self.state.steps[0].output_json.get("issues", [])
            severe = [i for i in issues if i["severity"] == "严重"]
            if severe:
                return {"thinking": "存在严重问题，需修复", "verdict": "FAIL",
                        "reason": f"严重问题{len(severe)}个"}
            if len(issues) <= 1:
                return {"thinking": "问题已解决，通过", "verdict": "PASS", "reason": "仅剩建议级"}
            return {"thinking": "需要人工判断", "verdict": "FAIL" if iteration >= 2 else "FAIL",
                    "reason": f"一般问题{len(issues)}个"}
        elif step_id == "06_fix":
            return {"thinking": "修复了审计标出的问题", "fixes": [
                {"file": i["file"], "desc": f"修复: {i['desc']}"}
                for i in data.get("audit_issues", [])
            ]}
        elif step_id == "07_reaudit":
            return {"thinking": "复审通过", "all_fixed": iteration >= 1,
                    "remaining_issues": [] if iteration >= 1 else ["未完全修复"]}
        elif step_id == "08_archive":
            return {"thinking": "归档完成", "archive_path": f"results/{self.state.task_id}/"}
        return {"thinking": f"{agent} processed {step_id}"}

    def submit_human_feedback(self, text: str) -> dict:
        """人工干预入口 — 在裁决为NEEDS_HUMAN时调用"""
        if self.state is None:
            return {"error": "流程未启动"}
        self.state.human_feedback.append({
            "text": text, "time": datetime.now().isoformat(),
            "step": self.state.current_step,
        })
        # 修改当前裁决为PASS/FAIL
        fb_lower = text.lower()
        if any(w in fb_lower for w in ["通过", "pass", "批准", "可以"]):
            self.state.steps[1].output_json["verdict"] = "PASS"
            self.state.steps[1].output_json["reason"] += f" [人工批准: {text}]"
        elif any(w in fb_lower for w in ["拒绝", "fail", "不行", "重做"]):
            self.state.steps[1].output_json["verdict"] = "FAIL"
            self.state.steps[1].output_json["reason"] += f" [人工否决: {text}]"
        return {"status": "ok", "feedback_recorded": text}

    def get_ui_state(self) -> dict:
        """前端轮询：返回当前流程状态"""
        if self.state is None:
            return {"status": "IDLE"}

        agents = []
        for agent_name in ["codex", "hermes", "claude"]:
            agent_steps = [s for s in self.state.steps if s.agent == agent_name]
            active = any(s.status == StepStatus.RUNNING for s in agent_steps)
            done_count = sum(1 for s in agent_steps if s.status == StepStatus.DONE)
            agents.append({
                "name": agent_name.upper(),
                "status": "running" if active else ("done" if done_count > 0 else "idle"),
                "progress": min(100, done_count * 25),
                "thinking": agent_steps[-1].thinking if agent_steps else "待命中",
            })

        nodes = []
        for s in self.state.steps:
            nodes.append({
                "id": s.step_id, "name": s.name, "agent": s.agent.upper(),
                "status": s.status.value,
                "thinking": s.thinking[:100] if s.thinking else "",
                "iteration": s.iteration,
            })

        return {
            "status": self.state.status,
            "task_id": self.state.task_id,
            "description": self.state.description,
            "current_step": self.state.current_step,
            "iteration": f"{self.state.iteration}/{self.state.max_iterations}",
            "agents": agents,
            "nodes": nodes,
            "human_feedback": self.state.human_feedback,
            "final_result": self.state.final_result,
        }
