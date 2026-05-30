"""援军战法 — Retreat Strategy screener."""
import sys
sys.path.insert(0, ".")

import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import numpy as np

from quant.limit_up_tracker import (
    scan_lianban_pool, get_active_pool_stats, DEFAULT_TRACKER_CONFIG,
    find_latest_lianban_break,
)
from quant.retreat_line import (
    scan_retreat_signals, analyze_retreat,
    RetreatConfig, DEFAULT_RETREAT_CONFIG,
)
from quant.qmt_reader import fetch_all_kline

st.set_page_config(page_title="援军战法", page_icon="🏰", layout="wide")
st.title("援军战法 — Retreat Strategy")
st.caption("连板断板追踪 · 撤军线三档管理 · 点位交易前置")

# ── Sidebar ──────────────────────────────────────
st.sidebar.header("Scan Settings")

min_lianban = st.sidebar.slider("最低连板数", 2, 5, 3, 1)
max_pullback_days = st.sidebar.slider("断板后追踪天数", 10, 40, 20, 5)

st.sidebar.divider()
st.sidebar.subheader("Entry Filters")
min_signal = st.sidebar.selectbox("最低信号强度", ["STANDARD", "STRONG", "WEAK"], index=0)
min_rr = st.sidebar.slider("最低盈亏比", 1.5, 3.0, 2.0, 0.1)

st.sidebar.divider()
st.sidebar.caption("撤军线是整个体系的生命线")
st.sidebar.caption("L1=硬底 L2=移动 L3=保本")

scan_btn = st.sidebar.button("Scan Retreat Signals", type="primary", use_container_width=True)

# ── Tabs ─────────────────────────────────────────
tab1, tab2, tab3 = st.tabs(["Signal Board", "撤军线 Detail", "Battlefield Overview"])

# ── Run ──────────────────────────────────────────
if scan_btn:
    with st.spinner("Scanning market for 援军 candidates..."):
        progress = st.status("Phase 1: Finding lianban breaks...")
        data = fetch_all_kline()

        tracker_cfg = DEFAULT_TRACKER_CONFIG
        tracker_cfg.min_lianban = min_lianban
        tracker_cfg.max_pullback_days = max_pullback_days

        pool = scan_lianban_pool(data, tracker_cfg)
        progress.update(label=f"Phase 1 complete: {len(pool)} stocks in pool", state="complete")

        progress2 = st.status("Phase 2: Computing retreat lines...")
        retreat_cfg = DEFAULT_RETREAT_CONFIG
        signals = scan_retreat_signals(pool, data, retreat_cfg, min_signal=min_signal)

        # Apply RR filter
        if not signals.empty:
            signals = signals[signals["rr_ratio"] >= min_rr]

        progress2.update(label=f"Phase 2 complete: {len(signals)} entry signals", state="complete")

        st.session_state["retreat_pool"] = pool
        st.session_state["retreat_signals"] = signals
        st.session_state["retreat_data"] = data
        st.session_state["retreat_cfg"] = retreat_cfg

        # Push to Feishu
        if not signals.empty:
            from quant.notify import send_retreat_report
            from datetime import datetime
            send_retreat_report(signals, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

if "retreat_signals" not in st.session_state:
    st.info("Click **Scan Retreat Signals** to find 援军战法 candidates.")
    st.markdown("""
    ### What this does
    1. Scans market for stocks with ≥3 consecutive limit-up boards (连板追踪)
    2. Tracks their pullback after streak breaks (断板回撤)
    3. Computes three-tier retreat line (三档撤军线: L1→L2→L3)
    4. Generates entry signals with risk/reward validation

    ### Key Rules
    - Entry: 0-2% above 撤军线, with stop-loss K-line pattern
    - Stop: Retreat line × 0.97 (iron rule)
    - Target: Pre-break high / MA resistance
    - RR ≥ 2.0 required (点位交易前置)
    """)
    st.stop()

signals = st.session_state["retreat_signals"]
pool = st.session_state["retreat_pool"]
data = st.session_state["retreat_data"]
retreat_cfg = st.session_state.get("retreat_cfg", DEFAULT_RETREAT_CONFIG)

# ── Tab 1: Signal Board ──────────────────────────
with tab1:
    if signals.empty:
        st.warning("No entry signals found. Try lowering the minimum signal or RR threshold.")
    else:
        pool_stats = get_active_pool_stats(pool)
        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Pool Size", pool_stats.get("total", 0))
        c2.metric("Avg Boards", pool_stats.get("avg_board_count", 0))
        c3.metric("Avg Pullback", f"{pool_stats.get('avg_pullback', 0):.1f}%")
        c4.metric("Entry Signals", len(signals))
        strong_count = int((signals["signal"] == "STRONG").sum())
        c5.metric("STRONG", strong_count)

        st.divider()
        st.subheader("Entry Signals")

        display = []
        for _, row in signals.iterrows():
            entry_zone = row["entry_zone"]
            display.append({
                "Code": row["code"],
                "Name": row["name"],
                "Boards": int(row["board_count"]),
                "Pullback": f"{row['pullback_pct']:.1f}%",
                "Signal": row["signal"],
                "Level": row["retreat_level"],
                "Retreat Line": f"{row['retreat_line']:.2f}",
                "Entry Zone": f"{entry_zone[0]:.2f}-{entry_zone[1]:.2f}",
                "Price ¥": f"{row['current_price']:.2f}",
                "Dist%": f"{row['proximity_pct']:+.1f}%",
                "RR": f"1:{row['rr_ratio']:.1f}",
                "Stop ¥": f"{row['stop_loss']:.2f}",
                "Pattern": row["kline_pattern"],
            })

        df_display = pd.DataFrame(display)

        def _color_signal(val):
            if val == "STRONG": return "background-color: #006600; color: white"
            if val == "STANDARD": return "background-color: #28a745; color: white"
            return "background-color: #ffc107"

        styled = df_display.style.map(_color_signal, subset=["Signal"])
        st.dataframe(styled, use_container_width=True, hide_index=True)

# ── Tab 2: Detail ────────────────────────────────
with tab2:
    if signals.empty:
        st.info("No signals to display.")
    else:
        st.subheader("Signal Deep Dive")

        for _, row in signals.head(10).iterrows():
            code = row["code"]
            df = data.get(code)
            if df is None:
                continue

            with st.expander(
                f"{code} {row['name']} — {row['signal']} "
                f"(连{int(row['board_count'])}板, 回撤{row['pullback_pct']:.1f}%, RR=1:{row['rr_ratio']:.1f})"
            ):
                c1, c2, c3 = st.columns(3)

                with c1:
                    st.markdown(f"""
                    **Entry Signal:** {row['signal']}
                    **Active Level:** {row['retreat_level']}
                    **Retreat Line:** ¥{row['retreat_line']}

                    **Conditions:**
                    - Entry zone: {"✓" if row['conditions'].get('in_entry_zone') else "✗"}
                    - No new low 3d: {"✓" if row['conditions'].get('no_new_low_3d') else "✗"}
                    - Vol shrunk: {"✓" if row['conditions'].get('vol_shrunk') else "✗"}
                    - RR ≥ 2.0: {"✓" if row['conditions'].get('rr_ok') else "✗"}
                    - K-line pattern: {"✓" if row['conditions'].get('pattern_ok') else "✗"}
                    """)

                with c2:
                    st.markdown(f"""
                    **Position Plan:**
                    - Entry Zone: ¥{row['entry_zone'][0]} - ¥{row['entry_zone'][1]}
                    - Stop Loss: **¥{row['stop_loss']}** (iron rule)
                    - Target: ¥{row['target']}
                    - Risk/Reward: **1:{row['rr_ratio']:.1f}**
                    - Max Hold: {retreat_cfg.max_hold_days} days

                    **Money Management:**
                    - Suggested position: 10-15%
                    - Single max risk: ≤ 1.5% total capital
                    - Cooling period after stop: {retreat_cfg.cooling_period}d
                    """)

                with c3:
                    st.markdown(f"""
                    **Volume Check:**
                    - Vol ratio: {row['vol_ratio']}×
                    - K-line: {row['kline_pattern']}

                    **撤军线 Status:**
                    - L1 valid: {"✓" if row['l1_valid'] else "✗"}
                    - L2 activated: {"✓" if row['l2_activated'] else "✗"}
                    """)

                # Chart
                chart_df = df.tail(120)
                fig = go.Figure()

                fig.add_trace(go.Candlestick(
                    x=list(range(len(chart_df))),
                    open=chart_df["open"], high=chart_df["high"],
                    low=chart_df["low"], close=chart_df["close"],
                    name=code,
                ))

                # Retreat line
                fig.add_hline(y=row["retreat_line"], line_dash="dash",
                              line_color="red", line_width=2,
                              annotation_text=f"撤军线 L{row['retreat_level'][-1]}={row['retreat_line']}")

                # Entry zone band
                fig.add_hrect(y0=row["entry_zone"][0], y1=row["entry_zone"][1],
                              fillcolor="green", opacity=0.1,
                              annotation_text="Entry Zone")

                # Stop loss
                fig.add_hline(y=row["stop_loss"], line_dash="dot",
                              line_color="orange",
                              annotation_text=f"Stop={row['stop_loss']}")

                fig.update_layout(height=400, xaxis_rangeslider_visible=False,
                                  showlegend=False, margin=dict(l=0, r=0, t=0, b=0))
                st.plotly_chart(fig, use_container_width=True)

# ── Tab 3: Battlefield Overview ──────────────────
with tab3:
    st.subheader("连板断板池全景")
    if pool.empty:
        st.info("No stocks with lianban breaks found.")
    else:
        st.dataframe(pool, use_container_width=True, hide_index=True)

        # Distribution charts
        c1, c2 = st.columns(2)
        with c1:
            board_dist = pool["board_count"].value_counts().sort_index()
            fig = go.Figure(data=[go.Bar(x=board_dist.index.astype(str), y=board_dist.values)])
            fig.update_layout(title="连板数分布", xaxis_title="连板数", yaxis_title="股票数", height=300)
            st.plotly_chart(fig, use_container_width=True)

        with c2:
            fig = go.Figure(data=[go.Histogram(x=pool["pullback_pct"], nbinsx=20)])
            fig.update_layout(title="回撤幅度分布", xaxis_title="回撤%", yaxis_title="股票数", height=300)
            st.plotly_chart(fig, use_container_width=True)

st.sidebar.divider()
st.sidebar.caption("Model: retreat-v1 · 狙盘手援军战法")
st.sidebar.caption("Iron rule: 跌破撤军线 = 无条件止损")
