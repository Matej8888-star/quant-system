"""CROWS Backend - FastAPI Agent Platform"""
import os, uuid, logging, re
from datetime import datetime
from pathlib import Path
from fastapi import FastAPI, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn

# 配置
API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
BASE_URL = "https://api.deepseek.com/v1"
MODEL = "deepseek-coder"

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
logger = logging.getLogger("crows")

app = FastAPI(title="CROWS Agent Platform", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

class TaskReq(BaseModel):
    description: str

tasks = {}
for d in ["src", "results", "logs"]:
    Path(f"D:/stock-monitor/{d}").mkdir(parents=True, exist_ok=True)

def now():
    return datetime.now().strftime("%H:%M:%S")

def call_deepseek(prompt: str) -> str:
    try:
        from openai import OpenAI
        client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
        r = client.chat.completions.create(model=MODEL, messages=[{"role": "user", "content": prompt}], temperature=0.7, max_tokens=4096)
        return r.choices[0].message.content
    except Exception as e:
        logger.warning(f"API失败({e})，Mock回退")
        return f"[MOCK] {prompt[:100]}..."

def agent_codex_design(task_id: str, desc: str):
    tasks[task_id]["logs"].append(f"[{now()}] Codex 设计中...")
    result = call_deepseek(f"为以下需求生成技术设计方案：\n\n{desc}\n\n输出：系统架构、模块划分、文件清单")
    Path(f"D:/stock-monitor/results/{task_id}_design.md").write_text(result, encoding='utf-8')
    tasks[task_id]["logs"].append(f"[{now()}] 设计完成")
    return result

def agent_hermes_code(task_id: str, design: str, desc: str):
    tasks[task_id]["logs"].append(f"[{now()}] Hermes 编码中...")
    result = call_deepseek(f"根据设计方案编写完整Python代码：\n\n设计方案：{design[:1500]}\n\n原始需求：{desc}\n\n要求：完整可运行、保存到D:/stock-monitor/src/")
    blocks = re.findall(r'```python\n(.*?)\n```', result, re.DOTALL)
    for i, code in enumerate(blocks):
        Path(f"D:/stock-monitor/src/generated_{i+1}.py").write_text(code, encoding='utf-8')
        tasks[task_id]["logs"].append(f"[{now()}] 代码保存: generated_{i+1}.py")
    if not blocks:
        Path("D:/stock-monitor/src/main.py").write_text(result, encoding='utf-8')
    return result

def agent_claude_audit(task_id: str):
    tasks[task_id]["logs"].append(f"[{now()}] Claude 审计中...")
    codes = ""
    for f in Path("D:/stock-monitor/src").glob("*.py"):
        codes += f"\n# === {f.name} ===\n" + f.read_text(encoding='utf-8')[:2000]
    result = call_deepseek(f"审计以下代码，输出[严重]/[一般]/[建议]问题，最后给PASS/FAIL：\n\n{codes[:4000]}")
    Path(f"D:/stock-monitor/results/{task_id}_audit.md").write_text(result, encoding='utf-8')
    passed = "[严重]" not in result and "FAIL" not in result.upper()
    tasks[task_id]["logs"].append(f"[{now()}] 审计: {'通过' if passed else '未通过'}")
    return result, passed

def agent_hermes_fix(task_id: str, audit: str):
    tasks[task_id]["logs"].append(f"[{now()}] Hermes 修复中...")
    result = call_deepseek(f"根据审计报告修复代码：\n\n{audit[:3000]}")
    blocks = re.findall(r'```python\n(.*?)\n```', result, re.DOTALL)
    for i, code in enumerate(blocks):
        Path(f"D:/stock-monitor/src/fixed_{i+1}.py").write_text(code, encoding='utf-8')
    tasks[task_id]["logs"].append(f"[{now()}] 修复完成")
    return result

def run_workflow(task_id: str, desc: str):
    try:
        tasks[task_id]["status"] = "running"
        tasks[task_id]["current_step"] = "codex_design"
        tasks[task_id]["progress"] = 5

        design = agent_codex_design(task_id, desc)
        tasks[task_id]["progress"] = 30
        tasks[task_id]["current_step"] = "hermes_implement"

        code = agent_hermes_code(task_id, design, desc)
        tasks[task_id]["progress"] = 60
        tasks[task_id]["current_step"] = "claude_audit"

        audit, passed = agent_claude_audit(task_id)
        tasks[task_id]["progress"] = 80
        tasks[task_id]["current_step"] = "judgement"

        if not passed:
            tasks[task_id]["current_step"] = "hermes_fix"
            agent_hermes_fix(task_id, audit)
            audit, passed = agent_claude_audit(task_id)

        tasks[task_id]["status"] = "completed"
        tasks[task_id]["current_step"] = "deliver"
        tasks[task_id]["progress"] = 100
        tasks[task_id]["result_path"] = "D:/stock-monitor/src/"
        tasks[task_id]["logs"].append(f"[{now()}] 任务完成！")

    except Exception as e:
        tasks[task_id]["status"] = "failed"
        tasks[task_id]["logs"].append(f"[{now()}] 错误: {str(e)}")

@app.post("/api/task/create")
def create_task(req: TaskReq, bg: BackgroundTasks):
    tid = str(uuid.uuid4())[:8]
    tasks[tid] = {"task_id": tid, "description": req.description, "status": "pending",
                  "current_step": "waiting", "progress": 0, "logs": [f"[{now()}] 任务创建"], "result_path": None}
    bg.add_task(run_workflow, tid, req.description)
    return {"task_id": tid, "status": "started"}

@app.get("/api/task/{tid}/status")
def get_status(tid: str):
    return tasks.get(tid, {"error": "任务不存在"})

@app.get("/api/task/{tid}/logs")
def get_logs(tid: str, since: int = 0):
    t = tasks.get(tid, {})
    logs = t.get("logs", [])
    return {"logs": logs[since:], "total": len(logs)}

@app.get("/api/agents/status")
def agents_status():
    return {"codex": "ready", "hermes": "ready", "claude": "ready", "api_connected": bool(API_KEY)}

@app.get("/api/health")
def health():
    return {"status": "ok", "time": now()}

# ── CROWS V2 闭环API ──

flow_tasks = {}

@app.post("/api/launch_task")
def launch_task(req: TaskReq, bg: BackgroundTasks):
    """启动闭环任务"""
    import uuid
    tid = str(uuid.uuid4())[:8]
    try:
        from src.integration.flow_controller import FlowController
        fc = FlowController(max_iterations=3)
        flow_tasks[tid] = fc
        bg.add_task(fc.run_full_loop, req.description, tid)
        return {"task_id": tid, "status": "RUNNING"}
    except Exception as e:
        return {"task_id": tid, "status": "ERROR", "error": str(e)}

@app.get("/api/flow_state")
def flow_state(task_id: str = ""):
    """前端轮询状态"""
    fc = flow_tasks.get(task_id)
    if fc is None:
        return {"status": "NOT_FOUND"}
    return fc.get_ui_state()

@app.post("/api/human_feedback")
def human_feedback(req: dict):
    """接收人工干预"""
    tid = req.get("task_id", "")
    text = req.get("text", "")
    fc = flow_tasks.get(tid)
    if fc is None:
        return {"error": "任务不存在"}
    result = fc.submit_human_feedback(text)
    # 如果反馈导致裁决变更，继续执行剩余步骤
    if result.get("status") == "ok":
        import threading
        threading.Thread(target=fc.run_full_loop,
                         args=(fc.state.description, fc.state.task_id), daemon=True).start()
    return result

if __name__ == "__main__":
    print("=" * 50)
    print("  CROWS Backend 启动")
    print("  API: http://localhost:2101")
    print("=" * 50)
    uvicorn.run(app, host="0.0.0.0", port=2101, log_level="warning")
