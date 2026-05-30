"""Log Viewer — search, filter, export system/trade/strategy/error logs."""
import sys
sys.path.insert(0, ".")

import streamlit as st
import pandas as pd
from datetime import datetime

st.set_page_config(page_title="Logs", page_icon="📋", layout="wide")
st.title("📋 Log Viewer")

# ── Controls ─────────────────────────────────────
col1, col2, col3, col4 = st.columns([2, 1, 1, 1])
with col1:
    log_type = st.selectbox("日志类型", ["system", "trade", "strategy", "error"],
                            format_func=lambda x: {"system":"系统","trade":"交易","strategy":"策略","error":"错误"}[x])
with col2:
    level_filter = st.selectbox("级别", ["ALL", "INFO", "WARNING", "ERROR"])
with col3:
    n_lines = st.selectbox("行数", [50, 100, 200, 500], index=1)
with col4:
    search = st.text_input("搜索", placeholder="关键词...")

# ── Load logs ────────────────────────────────────
from quant.logger import get_recent_logs, LOG_DIR

logs = get_recent_logs(log_type, n_lines)

# Filter
if level_filter != "ALL":
    logs = [l for l in logs if f"[{level_filter}]" in l or f" {level_filter} " in l]
if search:
    logs = [l for l in logs if search.lower() in l.lower()]

# ── Display ──────────────────────────────────────
st.caption(f"{log_type}.log — {len(logs)} 条")

# Color-code by level
html_lines = []
for l in logs[-200:]:
    color = "#888"
    if "ERROR" in l or "error" in l:
        color = "#ff4444"
    elif "WARNING" in l or "WARN" in l:
        color = "#f59e0b"
    elif "INFO" in l:
        color = "#c0c0c0"
    html_lines.append(f"<span style='color:{color};font-family:monospace;font-size:11px'>{l}</span>")

st.markdown("<br>".join(html_lines), unsafe_allow_html=True)

# ── Export ───────────────────────────────────────
st.divider()
col_a, col_b, col_c = st.columns(3)
with col_a:
    if logs:
        st.download_button("📥 导出当前视图",
                           "\n".join(logs),
                           f"{log_type}_{datetime.now():%Y%m%d_%H%M}.log",
                           "text/plain")
with col_b:
    st.caption(f"日志目录: {LOG_DIR}")
with col_c:
    total_size = sum(f.stat().st_size for f in LOG_DIR.glob("*.log")) / 1024
    st.caption(f"总大小: {total_size:.0f} KB")
