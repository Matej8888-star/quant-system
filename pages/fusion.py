"""融合引擎 — 主升浪 + 援军战法 双系统信号面板."""
import sys
sys.path.insert(0, ".")

import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from datetime import datetime

st.set_page_config(page_title="Fusion", page_icon="⚛️", layout="wide")

st.title("⚛️ 融合引擎 · 主升浪+援军战法")
st.caption("五层信号集成：情绪→评分→援军→盘中→资金管理")

# Sidebar
st.sidebar.header("扫描参数")
scan_size = st.sidebar.radio("扫描范围", ["100只(快)", "500只", "全市场"], index=1)
score_threshold = st.sidebar.slider("主升浪最低评分", 40, 80, 60, 5)
retreat_threshold = st.sidebar.slider("援军最低星级", 3, 5, 3, 1)

run_btn = st.sidebar.button("🔬 运行融合扫描", type="primary", use_container_width=True)

if run_btn:
    with st.spinner("加载数据..."):
        import pickle
        with open("quant/cache/kline_all_qmt.pkl", "rb") as f:
            data = pickle.load(f)

        n = {"100只(快)": 100, "500只": 500}.get(scan_size, len(data))
        subset = {k: v for k, v in list(data.items())[:n]}

    with st.spinner("融合引擎运行中..."):
        from quant.fusion_engine import run_fusion_scan
        from quant.fusion_config import DEFAULT_CONFIG as cfg
        cfg.main_wave_buy_threshold = score_threshold

        sigs = run_fusion_scan(subset, cfg)
        st.session_state["fusion_sigs"] = sigs
        st.session_state["fusion_data"] = subset
        st.success(f"扫描 {len(subset)} 只 → {len(sigs)} 个融合信号")

sigs = st.session_state.get("fusion_sigs", pd.DataFrame())

if sigs is not None and not sigs.empty:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("融合信号", len(sigs))
    c2.metric("平均评分", f"{sigs['score_total'].mean():.0f}")
    c3.metric("5星信号", int((sigs["layers"] >= 5).sum()))
    c4.metric("3星信号", int((sigs["layers"] >= 3).sum()))

    st.divider()

    for _, row in sigs.iterrows():
        layers = row["layers"]
        stars = "⭐" * layers
        lc = "#ff4444" if layers >= 5 else "#f59e0b" if layers >= 4 else "#3b82f6"

        with st.expander(f"{stars} {row['code']} {row['name']} — {row['retreat_strength']} "
                         f"(评分{row['score_total']:.0f}, {layers}层通过)"):
            c1, c2, c3 = st.columns(3)
            with c1:
                sd = row.get("score_detail", {})
                st.markdown(f"""
                **主升浪评分**: {row['score_total']:.0f}/120
                - 均线: {sd.get('ma',0):.0f} | MACD: {sd.get('macd',0):.0f}
                - 量能: {sd.get('vol',0):.0f} | K线: {sd.get('kline',0):.0f}
                - 趋势: {sd.get('trend',0):.0f} | 板块: {sd.get('sector',0):.0f}
                - 阶段: {sd.get('stage','')}
                """)
            with c2:
                rd = row.get("retreat_detail", {})
                conds = rd.get("conditions", {})
                st.markdown(f"""
                **援军信号**: {row['retreat_strength']}
                - 回调≤5%: {'✓' if conds.get('c1_pullback') else '✗'}
                - 缩量: {'✓' if conds.get('c2_vol_shrink') else '✗'}
                - 援军量: {'✓' if conds.get('c3_signal_vol') else '✗'}
                - 阳线突破: {'✓' if conds.get('c4_signal_break') else '✗'}
                - 收复涨停价: {'✓' if conds.get('c5_recover') else '✗'}
                - 主升浪通道: {'✓' if conds.get('c6_channel') else '✗'}
                """)
            with c3:
                st.markdown(f"""
                **交易参数**
                - 入场价: {row['entry_price']}
                - 止损价: {row['stop_loss']}
                - 目标价: {row['target']}
                - 建议仓位: {row['pos_pct']*100:.0f}%
                - 星级: {stars}
                """)

else:
    st.info("点击「🔬 运行融合扫描」启动融合引擎")
    st.markdown("""
    ### 融合引擎工作流
    1. 情绪过滤 → 判断市场周期，调节仓位
    2. 主升浪评分 → 120分七维度评分
    3. 援军战法 → 6核心+3增强条件
    4. 盘中确认 → T+1次日开盘确认
    5. 资金管理 → 按星级分配仓位
    """)

st.divider()
st.caption(f"Fusion Engine V1.0.0 | QMT xtquant | {datetime.now():%H:%M:%S}")
