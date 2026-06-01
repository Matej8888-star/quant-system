"""VCP Signal Dashboard — real-time VCP pattern monitoring."""
import sys
sys.path.insert(0, ".")

import streamlit as st
import pandas as pd
import json
from pathlib import Path
from datetime import datetime

st.set_page_config(page_title="VCP Signals", page_icon="📐", layout="wide")

from stock_monitor.ui.theme import apply_theme
apply_theme()

st.title("📐 VCP 波动率收缩 · 信号面板")
st.caption("Mark Minervini Volatility Contraction Pattern — 全市场每日扫描")

# ── Sidebar controls ──
st.sidebar.header("Scan Controls")
min_score = st.sidebar.slider("Minimum VCP Score", 20, 70, 30, 5)
run_scan = st.sidebar.button("🚀 Run VCP Scan", type="primary", use_container_width=True)

st.sidebar.divider()
st.sidebar.subheader("Active Filters")
st.sidebar.markdown("""
- Contractions: ≥ 2
- Cup drop: 20-45%
- Volume decline: ≥ 25%
- Market cap: 20-500B
""")

# ── Run scan ──
if run_scan:
    with st.spinner("Scanning VCP patterns across all A-stocks..."):
        from scripts.vcp_scanner import scan
        signals = scan(use_cache=True, min_score=min_score)
        st.session_state['vcp_signals'] = signals
    st.success(f"Found {len(signals)} signals")
    st.rerun()

# ── Display ──
signals = st.session_state.get('vcp_signals', [])

if not signals:
    st.info("Click 'Run VCP Scan' to scan for VCP patterns, or load a previous scan.")

    # Load recent scans
    scan_dir = Path("results/vcp")
    if scan_dir.exists():
        scans = sorted(scan_dir.glob("scan_*.json"), reverse=True)[:5]
        if scans:
            st.subheader("Recent Scans")
            for s in scans:
                ts = s.stem.replace("scan_", "")
                dt = f"{ts[:4]}-{ts[4:6]}-{ts[6:8]} {ts[9:11]}:{ts[11:13]}"
                if st.button(f"📂 {dt}", key=f"load_{s.stem}"):
                    with open(s) as f:
                        st.session_state['vcp_signals'] = json.load(f)
                    st.rerun()
    st.stop()

# ── Signal table ──
st.subheader(f"📊 Signals ({len(signals)})")

df = pd.DataFrame(signals)
if not df.empty:
    # Format columns
    display = df[[
        'code', 'name', 'score', 'contractions', 'cup_drop', 'vol_decline',
        'entry_price', 'market_cap', 'sector', 'rsi_bottom'
    ]].copy()

    display.columns = ['Code', 'Name', 'Score', 'Contractions', 'Cup Drop%',
                       'Vol Decline%', 'Entry Price', 'Mcap(B)', 'Sector', 'RSI@Bottom']

    # Color score column
    def color_score(val):
        if val >= 60: return 'background-color: #d4edda; color: #155724'
        elif val >= 45: return 'background-color: #fff3cd; color: #856404'
        return ''

    styled = display.style.map(color_score, subset=['Score'])
    st.dataframe(styled, use_container_width=True, hide_index=True, height=600)

    # ── Top pick detail ──
    st.divider()
    st.subheader("🏆 Top Signal Detail")

    top = signals[0]
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Code", f"{top['code']} {top['name']}")
    col2.metric("VCP Score", top['score'])
    col3.metric("Entry Price", f"{top['entry_price']:.2f}")
    col4.metric("Sector", top.get('sector', 'N/A'))

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Contractions", top['contractions'])
    col2.metric("Cup Drop", f"{top['cup_drop']}%")
    col3.metric("Volume Decline", f"{top['vol_decline']}%")
    col4.metric("RSI @ Bottom", f"{top.get('rsi_bottom', 'N/A')}")

    if 'contraction_depths' in top:
        st.caption(f"Contraction depths: {top['contraction_depths']}")

# ── Position tracker ──
st.divider()
st.subheader("💼 Active Positions")

try:
    from stock_monitor.strategy.vcp_tracker import VCPTracker
    tracker = VCPTracker()
    active = tracker.positions

    if active:
        pos_data = []
        for code, pos in active.items():
            pos_data.append({
                'Code': code, 'Name': pos.name, 'Entry': pos.entry_date,
                'Entry Price': f"{pos.entry_price:.2f}",
                'T1 (+8%)': '✅' if pos.t1_hit else '⏳',
                'T2 (+25%)': '✅' if pos.t2_hit else '⏳',
                'Stop': f"{pos.current_stop:.2f}",
                'Highest': f"{pos.highest_price:.2f}" if pos.highest_price > 0 else '-',
                'Days': pos.hold_days,
                'Remaining': f"{pos.remaining_frac*100:.0f}%",
            })
        st.dataframe(pd.DataFrame(pos_data), use_container_width=True, hide_index=True)
    else:
        st.info("No active positions. Run a scan and select signals to enter.")
except Exception as e:
    st.warning(f"Position tracker not available: {e}")

# ── Footer ──
st.divider()
st.caption(f"VCP Strategy v1.4 | Entry: T+1 Open | Exit: 3-Batch Partial | Last update: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
