#!/usr/bin/env python
"""Agent Orchestrator — Codex + Hermes + Claude Code 协同调度

Usage:
    python scripts/agent_orchestrator.py <task> [--agent codex|hermes|claude|auto]

Examples:
    python scripts/agent_orchestrator.py "修复 app.py 的语法错误" --agent auto
    python scripts/agent_orchestrator.py "实现一个新API端点" --agent codex
    python scripts/agent_orchestrator.py "审查最近的git改动" --agent claude
    python scripts/agent_orchestrator.py "监控飞书消息并回复" --agent hermes
"""
import subprocess, sys, os, json
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
HERMES_EXE = PROJECT / "hermes_env" / "Scripts" / "hermes.exe"
CODEX_EXE = Path(os.environ.get("APPDATA", "")) / "npm" / "codex.cmd"

AGENTS = {
    "codex": {
        "description": "OpenAI Codex — 快速代码生成、终端Agent",
        "strengths": ["代码生成", "Bug修复", "重构", "Shell命令"],
        "command": [str(CODEX_EXE), "exec"],
    },
    "hermes": {
        "description": "Hermes Agent — 多模型自进化Agent、消息网关",
        "strengths": ["自主任务", "工具调用", "飞书/微信集成", "多步编排"],
        "command": [str(HERMES_EXE), "chat", "-z"],
    },
    "claude": {
        "description": "Claude Code — 深度推理、架构设计、代码审查",
        "strengths": ["架构设计", "代码审查", "复杂调试", "需求分析"],
        "command": ["claude"],
    },
}

AUTO_ROUTING = {
    # Keywords -> agent
    "修复 bug 改bug 修bug 报错 error 崩溃 异常 crash": "codex",
    "实现 新增 添加 创建 开发 feature": "codex",
    "审查 review 检查 重构 refactor 优化 设计 architect": "claude",
    "监控 飞书 微信 telegram discord 消息 通知 定时 cron": "hermes",
    "分析 调研 建议 方案 规划 总结": "claude",
}


def route_task(task):
    """Auto-route task to the best agent based on keywords."""
    task_lower = task.lower()
    scores = {}
    for keywords, agent in AUTO_ROUTING.items():
        score = sum(1 for kw in keywords.split() if kw in task_lower)
        if score > 0:
            scores[agent] = scores.get(agent, 0) + score
    if scores:
        return max(scores, key=scores.get)
    return "codex"  # default


def run_agent(agent, task):
    """Execute task with specified agent."""
    if agent not in AGENTS:
        print(f"Unknown agent: {agent}. Available: {list(AGENTS.keys())}")
        return 1

    info = AGENTS[agent]
    print(f"\n{'='*60}")
    print(f"Agent: {agent.upper()} — {info['description']}")
    print(f"Task: {task[:100]}...")
    print(f"{'='*60}\n")

    cmd = info["command"] + [task]
    return subprocess.run(cmd, cwd=str(PROJECT)).returncode


def show_status():
    """Show agent availability."""
    print("\n=== Agent Status ===\n")

    # Check Codex
    try:
        r = subprocess.run([str(CODEX_EXE), "--version"], capture_output=True, text=True, timeout=5)
        print(f"  Codex CLI:   {r.stdout.strip()}")
    except Exception as e:
        print(f"  Codex CLI:   NOT FOUND ({e})")

    # Check Hermes
    try:
        r = subprocess.run([str(HERMES_EXE), "--version"], capture_output=True, text=True, timeout=5)
        line = r.stdout.strip().split('\n')[0] if r.stdout else 'unknown'
        print(f"  Hermes Agent: {line}")
    except Exception as e:
        print(f"  Hermes Agent: NOT FOUND ({e})")

    # Check Claude
    try:
        r = subprocess.run(["claude", "--version"], capture_output=True, text=True, timeout=5)
        print(f"  Claude Code:  {r.stdout.strip()}")
    except Exception:
        print(f"  Claude Code:  (running in IDE)")

    print("")


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] in ("--help", "-h", "help"):
        print(__doc__)
        print("\n=== Available Agents ===\n")
        for name, info in AGENTS.items():
            print(f"  {name}: {info['description']}")
            print(f"    擅长: {', '.join(info['strengths'])}")
            print()
        show_status()
        sys.exit(0)

    if sys.argv[1] == "status":
        show_status()
        sys.exit(0)

    task = sys.argv[1]
    agent = "auto"

    # Parse --agent flag
    for i, arg in enumerate(sys.argv):
        if arg == "--agent" and i + 1 < len(sys.argv):
            agent = sys.argv[i + 1]

    if agent == "auto":
        agent = route_task(task)
        print(f"[Auto-routed to {agent}]")

    sys.exit(run_agent(agent, task))
