"""Command Center — unified signal board across all strategies."""
import sys
sys.path.insert(0, ".")

import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px

from stock_monitor.data.qmt_reader import fetch_all_kline

st.set_page_config(page_title="Command Center", page_icon="🎯", layout="wide")
st.title("🎯 Command Center · 统一信号面板")
st.caption("三策略信号汇总 | 一目了然 | 快速决策")

# ── Sidebar ──────────────────────────────────────
st.sidebar.header("Scan Config")
universe_size = st.sidebar.radio("扫描范围", ["100只(快扫)", "300只", "全市场"], index=1)
st.sidebar.divider()
st.sidebar.caption("一次扫描，三策略并行输出")
scan_all = st.sidebar.button("🚀 一键扫描三策略", type="primary", use_container_width=True)

# ── Run ──────────────────────────────────────────
if scan_all:
    with st.spinner("加载数据..."):
        data = fetch_all_kline()
        if "100只" in universe_size:
            data = {k: v for k, v in list(data.items())[:100]}
        elif "300只" in universe_size:
            data = {k: v for k, v in list(data.items())[:300]}

    # ── Strategy 1: Retreat ──
    with st.spinner("🏰 援军战法扫描..."):
        from quant.limit_up_tracker import scan_lianban_pool, TrackerConfig
        from quant.retreat_line import scan_retreat_signals, RetreatConfig
        pool = scan_lianban_pool(data, TrackerConfig(min_lianban=2, max_pullback_days=30))
        retreat_sigs = scan_retreat_signals(pool, data, RetreatConfig(), min_signal="STANDARD")
        if not retreat_sigs.empty:
            retreat_sigs = retreat_sigs[retreat_sigs["rr_ratio"] >= 1.5]
        st.session_state["cmd_retreat"] = retreat_sigs

    # ── Strategy 2: Main Wave ──
    with st.spinner("🌊 主升浪扫描..."):
        from quant.main_wave import scan_wave_candidates
        mw = scan_wave_candidates(data, top_k=20, min_score=40,
                                   status_filter=["ACTIVE", "WATCH", "PULLBACK"])
        st.session_state["cmd_wave"] = mw

    # ── Strategy 3: Chan ──
    with st.spinner("🔍 缠论筛选..."):
        from stock_monitor.engine.screening.screener import screen, ScreenConfig
        scr = screen(data, None, ScreenConfig(top_k=20, min_score=25), verbose=False)
        st.session_state["cmd_chan"] = scr.get("top_picks", [])

    st.success("三策略扫描完成！")
    st.rerun()

# ── Display ──────────────────────────────────────
retreat_sigs = st.session_state.get("cmd_retreat", pd.DataFrame())
mw_signals = st.session_state.get("cmd_wave", [])
chan_picks = st.session_state.get("cmd_chan", [])

if retreat_sigs is None:
    retreat_sigs = pd.DataFrame()

# ── Summary Row ──────────────────────────────────
col1, col2, col3 = st.columns(3)
with col1:
    n_retreat = len(retreat_sigs) if not isinstance(retreat_sigs, pd.DataFrame) or not retreat_sigs.empty else 0
    n_retreat = len(retreat_sigs) if hasattr(retreat_sigs, '__len__') else 0
    st.metric("🏰 援军战法", f"{n_retreat} 信号",
              "连板断板+撤军线" if n_retreat > 0 else "无信号")
with col2:
    st.metric("🌊 主升浪", f"{len(mw_signals)} 信号",
              "盘整突破" if len(mw_signals) > 0 else "无信号")
with col3:
    st.metric("🔍 缠论筛选", f"{len(chan_picks)} 信号",
              "中枢买卖点" if len(chan_picks) > 0 else "无信号")

st.divider()

# ── Unified Signal Table ─────────────────────────
all_signals = []

# Retreat signals
if not isinstance(retreat_sigs, pd.DataFrame) or not retreat_sigs.empty:
    for _, row in (retreat_sigs if hasattr(retreat_sigs, 'iterrows') else pd.DataFrame()).iterrows():
        entry_z = row.get("entry_zone", [0, 0])
        ez_str = f"{entry_z[0]:.2f}-{entry_z[1]:.2f}" if isinstance(entry_z, (list, tuple)) and len(entry_z) >= 2 else "?"
        all_signals.append({
            "策略": "🏰 援军",
            "代码": row.get("code", ""),
            "名称": row.get("name", ""),
            "信号强度": row.get("signal", "?"),
            "入场区间": ez_str,
            "止损": f"{row.get('stop_loss', 0):.2f}",
            "目标": f"{row.get('target', 0):.2f}",
            "盈亏比": f"1:{row.get('rr_ratio', 0):.1f}",
            "连板数": int(row.get("board_count", 0)) if row.get("board_count") else 0,
            "回撤%": f"{row.get('pullback_pct', 0):.1f}%",
        })

# Main Wave signals
for s in mw_signals:
    sm = s.get("summary", {})
    ex = s.get("exit_strategy", {})
    b = s.get("breakout", {})
    all_signals.append({
        "策略": "🌊 主升浪",
        "代码": s.get("code", ""),
        "名称": s.get("name", ""),
        "信号强度": sm.get("stage", "?"),
        "入场区间": f"{ex.get('entry', 0):.2f}",
        "止损": f"{ex.get('stop_loss', 0):.2f}",
        "目标": f"{ex.get('target_1', 0):.2f}",
        "盈亏比": f"1:{ex.get('risk_reward_1', 0):.1f}",
        "连板数": 0,
        "回撤%": f"{sm.get('composite_score', 0):.1f}分",
    })

# Chan signals
for p in chan_picks:
    cs = p.get("chan_signal", {})
    gp = p.get("grid_params", {})
    if not isinstance(cs, dict):
        continue
    all_signals.append({
        "策略": "🔍 缠论",
        "代码": p.get("code", ""),
        "名称": p.get("name", ""),
        "信号强度": cs.get("type", "?"),
        "入场区间": f"{cs.get('entry_zone', [0,0])[0]:.2f}" if cs.get('entry_zone') else "?",
        "止损": f"{gp.get('lower', 0):.2f}" if isinstance(gp, dict) else "?",
        "目标": f"{gp.get('upper', 0):.2f}" if isinstance(gp, dict) else "?",
        "盈亏比": "—",
        "连板数": 0,
        "回撤%": f"{p.get('score', 0):.1f}分",
    })

if all_signals:
    st.subheader(f"📋 统一信号面板 ({len(all_signals)} 条)")

    df = pd.DataFrame(all_signals)

    def _color_strategy(val):
        colors = {
            "🏰 援军": "background-color: #e8e0ff",
            "🌊 主升浪": "background-color: #d4fceb",
            "🔍 缠论": "background-color: #fff3cd",
        }
        return colors.get(val, "")

    styled = df.style.map(_color_strategy, subset=["策略"])
    st.dataframe(styled, use_container_width=True, hide_index=True)

    # ── Overlap Analysis ──
    st.subheader("🎯 策略共振检测")

    # Find codes that appear in multiple strategies
    retreat_codes = set()
    if not isinstance(retreat_sigs, pd.DataFrame) or not retreat_sigs.empty:
        if hasattr(retreat_sigs, 'iterrows'):
            retreat_codes = set(retreat_sigs["code"].values)
    wave_codes = {s.get("code", "") for s in mw_signals}
    chan_codes = {p.get("code", "") for p in chan_picks}

    rw = retreat_codes & wave_codes
    rc = retreat_codes & chan_codes
    wc = wave_codes & chan_codes
    all3 = retreat_codes & wave_codes & chan_codes

    res_cols = st.columns(4)
    res_cols[0].metric("援军 ∩ 主升浪", len(rw), "双重确认" if rw else "无")
    res_cols[1].metric("援军 ∩ 缠论", len(rc), "双重确认" if rc else "无")
    res_cols[2].metric("主升浪 ∩ 缠论", len(wc), "双重确认" if wc else "无")
    res_cols[3].metric("三策略共振 🔥", len(all3), "⭐⭐⭐ 最强信号" if all3 else "无")

    if all3:
        st.success(f"🔥 三策略共振: {', '.join(all3)}")
    if rw:
        st.info(f"援军+主升浪: {', '.join(rw)}")

    # ── Strategy distribution ──
    strat_counts = df["策略"].value_counts()
    fig = px.pie(names=strat_counts.index, values=strat_counts.values,
                 title="策略信号分布", color=strat_counts.index)
    fig.update_layout(height=300)
    st.plotly_chart(fig, use_container_width=True)

elif scan_all:
    st.warning("当前范围内无信号。扩大扫描范围或降低阈值。")

# ── Footer ───────────────────────────────────────
st.divider()
st.caption("Command Center v1 · 三策略并行 · QMT就绪")
