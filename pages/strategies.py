"""Strategy Manager — code editor, versioning, sync to QMT."""
import sys
sys.path.insert(0, ".")

import streamlit as st
import pandas as pd
from datetime import datetime
from pathlib import Path
import os
import json

QMT_STRATEGY_DIR = Path(r"D:\国金证券QMT交易端\python")
LOCAL_STRATEGY_DIR = Path(r"d:\stock-monitor\strategies")
LOCAL_STRATEGY_DIR.mkdir(parents=True, exist_ok=True)
VERSIONS_DIR = LOCAL_STRATEGY_DIR / ".versions"
VERSIONS_DIR.mkdir(exist_ok=True)

st.set_page_config(page_title="Strategy Manager", page_icon="📁", layout="wide")

st.title("📁 Strategy Manager")
st.caption("策略代码管理 · 版本控制 · 一键同步至 MiniQMT")

# ── Layout ───────────────────────────────────────
left, right = st.columns([2, 3])

with left:
    st.subheader("📋 策略列表")

    # List local strategies
    local_files = sorted(LOCAL_STRATEGY_DIR.glob("*.py"))
    qmt_files = sorted(QMT_STRATEGY_DIR.glob("*.py")) if QMT_STRATEGY_DIR.exists() else []

    strategy_names = []
    for f in local_files + qmt_files:
        if f.stem not in [s for s in strategy_names]:
            strategy_names.append(f.stem)

    selected_name = st.selectbox("选择策略", strategy_names + ["[新建策略]"],
                                 format_func=lambda x: x if x != "[新建策略]" else "+ 新建策略")

    # New strategy
    if selected_name == "[新建策略]":
        new_name = st.text_input("策略名称", placeholder="my_strategy")
        new_desc = st.text_input("描述", placeholder="双均线趋势策略")
        if st.button("创建", use_container_width=True) and new_name:
            template_code = f"# {new_name} — {new_desc}\n# Created: {datetime.now():%Y-%m-%d %H:%M}\n\nfrom xtquant import xtdata, xttrader\n\ndef init(context):\n    pass\n\ndef handle_bar(context, bar):\n    pass\n"
            (LOCAL_STRATEGY_DIR / f"{new_name}.py").write_text(template_code, encoding="utf-8")
            _save_version(new_name, template_code)
            st.rerun()
    else:
        # Show file info
        local_path = LOCAL_STRATEGY_DIR / f"{selected_name}.py"
        qmt_path = QMT_STRATEGY_DIR / f"{selected_name}.py"

        local_exists = local_path.exists()
        qmt_exists = qmt_path.exists()

        col_a, col_b = st.columns(2)
        col_a.caption(f"本地: {'✅' if local_exists else '❌'}")
        col_b.caption(f"QMT: {'✅' if qmt_exists else '❌'}")

        if local_exists:
            st.caption(f"修改时间: {datetime.fromtimestamp(local_path.stat().st_mtime):%Y-%m-%d %H:%M}")

        # Versions
        vdir = VERSIONS_DIR / selected_name
        if vdir.exists():
            versions = sorted(vdir.glob("*.py"), reverse=True)
            if len(versions) > 0:
                st.caption(f"历史版本: {len(versions)}")

        # Actions
        st.divider()
        col1, col2, col3 = st.columns(3)

        if col1.button("📤 同步至QMT", use_container_width=True, disabled=not local_exists):
            if local_exists:
                content = local_path.read_text(encoding="utf-8")
                QMT_STRATEGY_DIR.mkdir(parents=True, exist_ok=True)
                qmt_path.write_text(content, encoding="utf-8")
                st.toast(f"已同步 {selected_name} → QMT")

        if col2.button("📥 从QMT导入", use_container_width=True, disabled=not qmt_exists):
            if qmt_exists:
                content = qmt_path.read_text(encoding="utf-8")
                local_path.write_text(content, encoding="utf-8")
                st.toast(f"已导入 {selected_name}")

        if col3.button("📋 历史版本", use_container_width=True):
            vdir = VERSIONS_DIR / selected_name
            if vdir.exists():
                vs = sorted(vdir.glob("*.py"), reverse=True)[:10]
                st.session_state["show_versions"] = vs

        if "show_versions" in st.session_state:
            with st.expander("版本历史"):
                for v in st.session_state["show_versions"]:
                    st.caption(v.name)

with right:
    st.subheader("📝 代码编辑器")

    if selected_name != "[新建策略]":
        local_path = LOCAL_STRATEGY_DIR / f"{selected_name}.py"
        if local_path.exists():
            current_code = local_path.read_text(encoding="utf-8")
        else:
            current_code = f"# {selected_name} — not found locally\n"

        # Code editor
        edited_code = st.text_area(
            "策略代码",
            value=current_code,
            height=500,
            key="code_editor",
            label_visibility="collapsed",
        )

        col_s1, col_s2 = st.columns(2)
        if col_s1.button("💾 保存", use_container_width=True):
            local_path.write_text(edited_code, encoding="utf-8")
            _save_version(selected_name, edited_code)
            st.toast(f"已保存 {selected_name}")

        if col_s2.button("🔍 语法检查", use_container_width=True):
            try:
                compile(edited_code, f"{selected_name}.py", "exec")
                st.success("语法检查通过 ✅")
            except SyntaxError as e:
                st.error(f"语法错误: {e}")

        # Quick test: deploy to QMT and run
        st.divider()
        st.caption("部署到 MiniQMT 后，在QMT客户端中加载该策略即可运行")

    else:
        st.caption("选择或新建策略后编辑")


def _save_version(name: str, code: str):
    """Save a timestamped version of the strategy."""
    vdir = VERSIONS_DIR / name
    vdir.mkdir(exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    (vdir / f"{ts}.py").write_text(code, encoding="utf-8")
