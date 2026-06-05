"""信号面板 — Dragon + VCP signals"""
import sys; sys.path.insert(0, ".")
import streamlit as st
import json
from pathlib import Path
from datetime import datetime

st.set_page_config(page_title="信号面板", page_icon="📊", layout="wide")
from stock_monitor.ui.theme import apply_theme
apply_theme()

st.title("📊 信号面板")
st.caption(f"Dragon + VCP | {datetime.now():%Y-%m-%d %H:%M}")

sf = Path("results/scan_latest.json")

# Scan controls
col1, col2 = st.columns([1, 3])
with col1:
    if st.button("🚀 全量扫描", type="primary", use_container_width=True):
        with st.spinner("扫描中..."):
            from scripts.vcp_scanner import scan
            sigs = scan(use_cache=True, min_score=30)
            st.session_state['scan_done'] = len(sigs)
        st.rerun()
with col2:
    if 'scan_done' in st.session_state:
        st.success(f"上次扫描: {st.session_state['scan_done']} 个VCP信号")

if not sf.exists():
    st.info("暂无扫描数据。点击扫描按钮。")
    st.stop()

data = json.loads(sf.read_text(encoding="utf-8"))
retreat = data.get('retreat', [])
vcp = data.get('vcp', [])

col1, col2 = st.columns(2)

with col1:
    st.subheader(f"🏰 龙回潮 ({len(retreat)})")
    if retreat:
        for s in retreat:
            with st.expander(f"{s['code']} {s['name']} | Score:{s['score']}"):
                st.write(f"入场: ¥{s.get('entry_price', '?')}")
                st.write(f"止损: ¥{s.get('stop', '?')} | T1: ¥{s.get('t1', '?')} | T2: ¥{s.get('t2', '?')}")
                st.write(f"涨停: {s.get('lu_date','?')} +{s.get('lu_gain','?')}%")
                st.write(f"回踩: -{s.get('pb_pct','?')}% | 缩量: {s.get('vol_shrink','?')}%")
    else:
        st.info("暂无")

with col2:
    st.subheader(f"📐 VCP ({len(vcp)})")
    if vcp:
        for s in vcp:
            with st.expander(f"{s['code']} {s['name']} | Score:{s['score']:.0f}"):
                st.write(f"入场: ¥{s.get('entry_price', '?')}")
                st.write(f"收缩: {s.get('contr','?')}次 | 杯深: {s.get('cup','?')}% | 量缩: {s.get('vol_dec','?')}%")
    else:
        st.info("暂无")

st.caption(f"扫描时间: {data.get('scan_time','?')}")
