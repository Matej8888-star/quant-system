"""CROWS Frontend - Streamlit可视化界面"""
import streamlit as st
import requests
import time
from datetime import datetime
from pathlib import Path

st.set_page_config(page_title="CROWS 多Agent协同闭环平台", page_icon="🤖", layout="wide")

API_BASE = "http://localhost:2101"

# ========== CSS ==========
st.markdown("""
<style>
.title { font-size: 2rem; font-weight: 700; color: #1a1a2e; }
.subtitle { font-size: 0.9rem; color: #666; margin-bottom: 1rem; }
.agent-card { background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white;
    padding: 15px; border-radius: 10px; margin: 5px 0; text-align: center; }
.agent-ready { background: linear-gradient(135deg, #11998e 0%, #38ef7d 100%) !important; }
.agent-busy { background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%) !important; }
.step-box { padding: 10px 15px; border-radius: 8px; margin: 3px 0;
    background: #f8f9fa; border-left: 4px solid #dee2e6; }
.step-done { background: #d4edda !important; border-left-color: #28a745 !important; }
.step-running { background: #fff3cd !important; border-left-color: #ffc107 !important; }
.log-line { font-family: monospace; font-size: 12px; padding: 1px 0; }
</style>
""", unsafe_allow_html=True)

# ========== 状态初始化 ==========
if "task_id" not in st.session_state:
    st.session_state.task_id = None
if "auto_refresh" not in st.session_state:
    st.session_state.auto_refresh = True

# ========== 侧边栏 ==========
with st.sidebar:
    st.title("🤖 CROWS 平台")
    st.markdown("---")

    # Agent状态
    st.subheader("Agent 状态")
    try:
        resp = requests.get(f"{API_BASE}/api/agents/status", timeout=2)
        agents = resp.json()
        for name in ["codex", "hermes", "claude"]:
            info = agents.get(name, {})
            emoji = "🟢" if info == "ready" or (isinstance(info, dict) and info.get("status") == "ready") else "🔴"
            st.markdown(f"{emoji} **{name.upper()}**")
    except:
        st.error("❌ 后端未连接")
        st.info("请先启动: python backend/main.py")

    st.markdown("---")
    st.session_state.auto_refresh = st.toggle("自动刷新", value=True)
    st.markdown("---")
    st.info("📡 API: http://localhost:2101")

# ========== 主界面 ==========
st.markdown('<div class="title">🎯 中文多Agent协同闭环平台</div>', unsafe_allow_html=True)
st.markdown('<div class="subtitle">输入需求 → 多Agent协同 → 自动审计修复 → 交付可运行代码</div>', unsafe_allow_html=True)
st.markdown("---")

# ========== 任务输入 ==========
col1, col2 = st.columns([3, 1])

with col1:
    task_input = st.text_area("📝 自然语言任务入口",
        placeholder="描述你的开发需求，例如：基于Chokepoint Theory开发AI量化选股系统...",
        height=100)

with col2:
    st.markdown("<br>", unsafe_allow_html=True)
    if st.button("🚀 启动闭环", use_container_width=True, type="primary"):
        if task_input.strip():
            try:
                resp = requests.post(f"{API_BASE}/api/task/create",
                    json={"description": task_input}, timeout=10)
                result = resp.json()
                st.session_state.task_id = result["task_id"]
                st.success(f"任务启动: {result['task_id']}")
                time.sleep(1)
                st.rerun()
            except Exception as e:
                st.error(f"启动失败: {e}")
        else:
            st.warning("请输入任务描述")

st.markdown("---")

# ========== 进度监控 ==========
if st.session_state.task_id:
    tid = st.session_state.task_id

    try:
        resp = requests.get(f"{API_BASE}/api/task/{tid}/status", timeout=3)
        task = resp.json()

        # 进度条
        progress = task.get("progress", 0)
        status = task.get("status", "unknown")
        st.progress(progress / 100, text=f"进度: {progress}% | 状态: {status}")

        # 三列布局
        c1, c2, c3 = st.columns(3)

        # Agent进度
        with c1:
            st.subheader("🔧 Agent 进度")
            steps = [("codex_design", "Codex 设计"), ("hermes_implement", "Hermes 编码"),
                     ("claude_audit", "Claude 审计"), ("judgement", "Codex 裁决"),
                     ("hermes_fix", "Hermes 修复"), ("deliver", "交付成果")]
            for sid, sname in steps:
                current = task.get("current_step", "")
                if current == sid and status == "running":
                    st.markdown(f'<div class="agent-card agent-busy">⏳ {sname}</div>', unsafe_allow_html=True)
                elif progress > 0 and (sid == "codex_design" or
                       (sid == "hermes_implement" and progress >= 30) or
                       (sid == "claude_audit" and progress >= 60) or
                       (sid == "deliver" and progress >= 95)):
                    st.markdown(f'<div class="agent-card agent-ready">✅ {sname}</div>', unsafe_allow_html=True)
                else:
                    st.markdown(f'<div class="agent-card">⏸️ {sname}</div>', unsafe_allow_html=True)

        # 流程步骤
        with c2:
            st.subheader("📋 闭环流程")
            for i, (sid, sname, pct) in enumerate([
                ("codex_design", "1. 需求解析", 10), ("hermes_implement", "2. 代码生成", 40),
                ("claude_audit", "3. 代码审计", 70), ("judgement", "4. 质量裁决", 85),
                ("hermes_fix", "5. 自动修复", 95), ("deliver", "6. 成果交付", 100)
            ]):
                if progress >= pct:
                    css, icon = "step-done", "✅"
                elif task.get("current_step") == sid:
                    css, icon = "step-running", "🔄"
                else:
                    css, icon = "", "⏳"
                st.markdown(f'<div class="step-box {css}">{icon} {sname}</div>', unsafe_allow_html=True)

        # 日志
        with c3:
            st.subheader("📜 执行日志")
            try:
                log_resp = requests.get(f"{API_BASE}/api/task/{tid}/logs", timeout=3)
                logs = log_resp.json().get("logs", [])
                for log in logs[-15:]:
                    st.markdown(f'<div class="log-line">{log}</div>', unsafe_allow_html=True)
            except:
                st.write("加载日志中...")

        # 交付成果
        if status == "completed" and task.get("result_path"):
            st.markdown("---")
            st.subheader("🎉 任务完成")
            st.markdown(f"**代码位置:** `{task['result_path']}`")

            src_path = Path(task["result_path"])
            if src_path.exists():
                files = list(src_path.glob("*.py"))
                st.markdown(f"**生成文件 ({len(files)}个):**")
                for f in files:
                    st.markdown(f"- `{f.name}`")

            audit_path = Path(f"D:/stock-monitor/results/{tid}_audit.md")
            if audit_path.exists():
                st.markdown(f"**审计报告:** `results/{tid}_audit.md`")

        # 自动刷新
        if st.session_state.auto_refresh and status == "running":
            time.sleep(2)
            st.rerun()

    except Exception as e:
        st.error(f"获取状态失败: {e}")

st.markdown("---")
st.caption(f"CROWS v1.0 | DeepSeek API | {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
