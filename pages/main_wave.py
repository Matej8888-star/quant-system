"""Main Wave (主升浪) & Leading Stock screener."""
import sys
sys.path.insert(0, ".")

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from quant.main_wave import (
    scan_wave_candidates, analyze, WaveConfig,
)
from quant.qmt_reader import fetch_all_kline, get, get_stock_list

st.set_page_config(page_title="Main Wave", page_icon="🌊", layout="wide")
st.title("Main Wave + Leading Stock Detector")
st.caption("主升浪战法 · 龙头识别 · 趋势跟随")

# ── Sidebar ──────────────────────────────────────
st.sidebar.header("Detection Settings")

top_k = st.sidebar.slider("Top picks", 10, 40, 20, 5)
min_score = st.sidebar.slider("Min score", 30, 70, 45, 5)

st.sidebar.divider()
st.sidebar.subheader("Status Filter")
show_active = st.sidebar.checkbox("ACTIVE (confirmed wave)", True)
show_watch = st.sidebar.checkbox("WATCH (early breakout)", True)
show_pullback = st.sidebar.checkbox("PULLBACK (retesting)", True)
show_building = st.sidebar.checkbox("BUILDING (consolidating)", False)

status_filter = []
if show_active: status_filter.append("ACTIVE")
if show_watch: status_filter.append("WATCH")
if show_pullback: status_filter.append("PULLBACK")
if show_building: status_filter.append("BUILDING")

st.sidebar.divider()
st.sidebar.caption("ACTIVE = confirmed trend · WATCH = fresh breakout")
st.sidebar.caption("PULLBACK = retest entry zone (best entry)")
st.sidebar.caption("BUILDING = consolidating, potential setup")

scan_btn = st.sidebar.button("Scan Main Wave", type="primary", use_container_width=True)

# ── Run ──────────────────────────────────────────
if scan_btn:
    with st.spinner("Detecting main wave breakouts..."):
        progress = st.status("Scanning...", expanded=True)
        progress.write("Loading data...")
        data = fetch_all_kline()
        progress.write(f"Loaded {len(data)} stocks")

        progress.write("Detecting consolidation + breakout...")
        progress.write("Checking MA alignment...")
        progress.write("Scoring wave strength...")

        config = WaveConfig()
        results = scan_wave_candidates(data, config, top_k=top_k,
                                       min_score=min_score, status_filter=status_filter or None)
        progress.update(label=f"Found {len(results)} candidates", state="complete", expanded=False)

        st.session_state["wave_results"] = results
        st.session_state["wave_data"] = data

        # Push to Feishu
        if results:
            from quant.notify import send_screener_report
            report = {
                "timestamp": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S"),
                "total_screened": len(data),
                "risk_passed": len(results),
                "chan_analyzed": len(results),
                "candidates": len(results),
                "top_picks": [
                    {
                        "code": r["code"], "name": r.get("name", ""),
                        "score": r.get("summary", {}).get("composite_score", 0),
                        "close": r.get("exit_strategy", {}).get("entry", 0),
                        "change_pct": 0,
                        "chan_signal": {"type": r.get("summary", {}).get("status", ""), "confidence": 1.0},
                        "grid_params": {
                            "lower": r.get("exit_strategy", {}).get("stop_loss", 0),
                            "upper": r.get("exit_strategy", {}).get("target_1", 0),
                        },
                    }
                    for r in results[:10]
                ],
            }
            send_screener_report(report, "主升浪检测")

if "wave_results" not in st.session_state:
    st.info("Adjust settings and click **Scan Main Wave** to find breakout candidates.")
    st.markdown("""
    ### What this detects
    | Stage | Meaning | Action |
    |---|---|---|
    | **ACTIVE** | Confirmed uptrend, volume expanding | Enter on pullback to MA10 |
    | **WATCH** | Fresh breakout, needs confirmation | Wait 2-3 days, confirm holds |
    | **PULLBACK** | Retesting breakout level | Best entry zone |
    | **BUILDING** | Consolidating, potential setup | Monitor for breakout |

    ### Key Signals
    - Volume surge on breakout day (≥ 1.5x avg)
    - MA bull alignment (MA5 > MA10 > MA20)
    - Candle body quality (close near high)
    - Exit: trailing MA10 stop or ATR × 2
    """)
    st.stop()

results = st.session_state["wave_results"]
data = st.session_state.get("wave_data", {})

# ── Summary ──────────────────────────────────────
st.subheader("Main Wave Candidates")
c1, c2, c3, c4 = st.columns(4)
c1.metric("Candidates", len(results))
stages = {}
for r in results:
    s = r["summary"]["stage"]
    stages[s] = stages.get(s, 0) + 1
c2.metric("ACTIVE", stages.get("ACCELERATING", 0) + stages.get("CONFIRMED", 0))
c3.metric("PULLBACK", stages.get("PULLBACK", 0))
c4.metric("WATCH", stages.get("EARLY", 0))

# ── Main table ───────────────────────────────────
st.divider()

rows = []
for r in results:
    s = r["summary"]
    w = r.get("wave_strength", {})
    b = r.get("breakout", {})
    ex = r.get("exit_strategy", {})
    rs = r.get("relative_strength", {})
    ma = r.get("ma_alignment", {})

    rows.append({
        "Code": r["code"],
        "Name": r["name"],
        "Score": s["composite_score"],
        "Stage": s["stage"],
        "Status": s["status"],
        "Breakout ¥": f"{b.get('price', 0):.1f}" if b else "—",
        "Vol ×": f"{b.get('vol_ratio', 0):.1f}x" if b else "—",
        "Streak": w.get("streak", 0),
        "MA OK": "✓" if ma.get("alignment_ok") else "✗",
        "Stop ¥": f"{ex.get('stop_loss', 0):.2f}" if ex else "—",
        "T1 ¥": f"{ex.get('target_1', 0):.2f}" if ex else "—",
        "RR": f"{ex.get('risk_reward_1', 0):.1f}" if ex else "—",
    })

df = pd.DataFrame(rows)

def _color_status(val):
    colors = {"ACTIVE": "#d4edda", "WATCH": "#fff3cd", "PULLBACK": "#cce5ff", "BUILDING": "#f8f9fa"}
    return f"background-color: {colors.get(val, '')}"

styled = df.style.map(_color_status, subset=["Status"])
st.dataframe(styled, use_container_width=True, hide_index=True)

# ── Detail expander ──────────────────────────────
st.subheader("Top Picks Detail")
for r in results[:10]:
    s = r["summary"]
    ex = r.get("exit_strategy", {})
    b = r.get("breakout", {})
    cons = r.get("consolidation", {})
    w = r.get("wave_strength", {})
    rs = r.get("relative_strength", {})

    with st.expander(f"{r['code']} {r['name']} — {s['stage']} (Score: {s['composite_score']})"):
        c1, c2, c3 = st.columns(3)

        with c1:
            st.markdown(f"""
            **Status:** {s['status']}
            **Stage:** {s['stage']}
            **Entry:** {ex.get('entry', '—')}

            **Consolidation Zone:**
            - High: {cons.get('high', '—')}
            - Low: {cons.get('low', '—')}
            - Range: {cons.get('range_pct', '—')}%
            - Quality: {cons.get('quality', '—')}
            """)

        with c2:
            st.markdown(f"""
            **Breakout:**
            - Date: {b.get('date', '—')}
            - Price: {b.get('price', '—')}
            - Volume: {b.get('vol_ratio', '—')}×
            - Strength: {b.get('strength', '—')}

            **Wave:**
            - Streak: {w.get('streak', 0)} days
            - Vol expand: {w.get('vol_expand_ratio', '—')}×
            - Advance: {w.get('advance_pct', 0):.1f}%
            """)

        with c3:
            st.markdown(f"""
            **Exit Strategy:**
            - Stop Loss: **{ex.get('stop_loss', '—')}** ({ex.get('stop_pct', 0):.1f}%)
            - Target 1: {ex.get('target_1', '—')}
            - Target 2: {ex.get('target_2', '—')}
            - Risk/Reward: **1:{ex.get('risk_reward_1', 0):.1f}**
            - Trail: {ex.get('trailing_ma', 'MA10')} @ {ex.get('trailing_ref', '—')}

            **Relative Strength:** {rs.get('rs_score', 50):.0f}
            """)

        # Quick chart
        if r["code"] in data:
            df_chart = data[r["code"]].tail(120)
            if len(df_chart) > 0:
                fig = go.Figure()
                fig.add_trace(go.Candlestick(
                    x=df_chart.index if isinstance(df_chart.index, pd.DatetimeIndex) else list(range(len(df_chart))),
                    open=df_chart["open"], high=df_chart["high"],
                    low=df_chart["low"], close=df_chart["close"],
                    name=r["code"],
                ))
                if b:
                    bi = b.get("index", 0)
                    fig.add_hline(y=b.get("price", 0), line_dash="dash",
                                  line_color="green", annotation_text="Breakout")
                if ex:
                    fig.add_hline(y=ex.get("stop_loss", 0), line_dash="dot",
                                  line_color="red", annotation_text="Stop")
                fig.update_layout(height=350, xaxis_rangeslider_visible=False,
                                  showlegend=False, margin=dict(l=0, r=0, t=0, b=0))
                st.plotly_chart(fig, use_container_width=True)

st.sidebar.divider()
st.sidebar.caption("Model: wave-v1 · Source: baostock")
st.sidebar.caption("After QMT: add sector heat, intraday confirmation")
