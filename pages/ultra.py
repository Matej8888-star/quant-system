"""Ultra-Short Trading Desk — auction + limit-up board + intraday momentum."""
import sys
sys.path.insert(0, ".")

import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from datetime import datetime, time

from quant.ultra_short import (
    is_market_active, is_auction_period,
    get_call_auction_data, scan_limit_up_board, scan_intraday_momentum,
)

st.set_page_config(page_title="Ultra Short", page_icon="⚡", layout="wide")

# ── CSS ──────────────────────────────────────────
st.markdown("""<style>
    .stApp { background: #0a0a0f; }
    .stButton > button { background: #1a1a2e; color: #00ff88; border: 1px solid #00ff8840; font-family: monospace; font-size: 12px; }
    .stButton > button:hover { background: #00ff8820; border-color: #00ff88; }
    hr { border-color: #1e1e2e; }
</style>""", unsafe_allow_html=True)

# ── Header ───────────────────────────────────────
now = datetime.now()
market_status = "🟢 交易中" if is_market_active() else "🔴 已收盘" if now.weekday() < 5 else "⚫ 周末"
auction = is_auction_period()

st.title("⚡ Ultra-Short Trading Desk")
st.caption(f"{market_status} | {'🔔 竞价中' if auction else '盘中'} | {now:%H:%M:%S}")

# ── Controls ─────────────────────────────────────
col_a, col_b, col_c = st.columns(3)
with col_a:
    scan_mode = st.selectbox("扫描模式", ["竞价分析", "涨停板", "盘中动量"], index=1)
with col_b:
    top_n = st.slider("显示数量", 10, 50, 20, 5)
with col_c:
    refresh = st.button("🔄 刷新扫描", use_container_width=True)

st.divider()

# ═══════════════════════════════════════════════════
# Main Panel
# ═══════════════════════════════════════════════════

if scan_mode == "竞价分析":
    st.subheader("📊 集合竞价分析 (9:15-9:25)")

    if not auction and not refresh:
        st.info("竞价时间为 9:15-9:25。当前不在竞价时段，点刷新可查看今日竞价数据。")

    if refresh or auction:
        with st.spinner("加载竞价数据..."):
            auction_df = get_call_auction_data()
            if not auction_df.empty:
                # Summary
                strong = auction_df[auction_df["auction_strength"] >= 70]
                gap_up = auction_df[auction_df["gap_pct"] > 3]
                c1, c2, c3 = st.columns(3)
                c1.metric("强竞价信号", f"{len(strong)}只", "评分≥70")
                c2.metric("跳空高开", f"{len(gap_up)}只", ">3%")
                c3.metric("总扫描", f"{len(auction_df)}只")

                st.divider()

                # Top by auction strength
                display = auction_df.head(top_n)
                for _, row in display.iterrows():
                    strength = row["auction_strength"]
                    color = "#00ff88" if strength >= 70 else "#f59e0b" if strength >= 50 else "#888"
                    trend_icon = "↗" if row["trend"] > 0 else "↘" if row["trend"] < 0 else "→"

                    with st.container():
                        c1, c2, c3, c4 = st.columns([2, 2, 2, 1])
                        c1.markdown(f"<span style='font-size:14px'><b>{row['code']}</b></span>",
                                    unsafe_allow_html=True)
                        c2.caption(f"竞价涨跌: {row['auction_chg']:+.2f}%")
                        c3.caption(f"跳空: {row['gap_pct']:+.2f}%  {trend_icon}")
                        c4.markdown(f"<span style='color:{color};font-weight:bold;font-size:16px'>"
                                    f"{strength:.0f}</span>", unsafe_allow_html=True)
                    st.markdown("<hr style='margin:2px 0;border-color:#1e1e2e'>",
                                unsafe_allow_html=True)
            else:
                st.warning("暂无竞价数据。QMT连接正常？今日是否已开盘？")

elif scan_mode == "涨停板":
    st.subheader("🔥 涨停板监控")

    if refresh or is_market_active():
        with st.spinner("扫描涨停板..."):
            board_df = scan_limit_up_board()
            if not board_df.empty:
                at_limit = board_df[board_df["at_limit"]]
                near_limit = board_df[~board_df["at_limit"]]

                c1, c2, c3, c4 = st.columns(4)
                c1.metric("已涨停", f"{len(at_limit)}只")
                c2.metric("逼近涨停", f"{len(near_limit)}只", "5%-9.5%")
                c3.metric("早盘涨停", f"{len(at_limit[at_limit['board_time']<=60])}只", "1h内封板")
                avg_q = at_limit["quality"].mean() if len(at_limit) > 0 else 0
                c4.metric("平均质量", f"{avg_q:.0f}分")

                st.divider()

                display = board_df.head(top_n)
                for _, row in display.iterrows():
                    q = row["quality"]
                    btime = row["board_time"]
                    btime_str = f"{btime}min" if btime > 0 else "估算中"
                    board_text = "🔒 封板" if row["at_limit"] else f"📈 {row['chg_pct']:.1f}%"

                    q_color = "#00ff88" if q >= 80 else "#f59e0b" if q >= 60 else "#ff4444"

                    with st.container():
                        c1, c2, c3, c4 = st.columns([1.5, 1.5, 1.5, 1])
                        nm = str(row.get('name', ''))
                        c1.markdown(f"<span style='font-size:14px'><b>{row['code']}</b> {nm[:6]}</span> "
                                    f"<span style='font-size:11px;color:#888'>{board_text}</span>",
                                    unsafe_allow_html=True)
                        c2.caption(f"涨幅: {row['chg_pct']:+.1f}%")
                        c3.caption(f"封板时间: {btime_str} | 量: {row['volume']/10000:.0f}万")
                        c4.markdown(f"<span style='color:{q_color};font-weight:bold;font-size:16px'>"
                                    f"{q}</span> <small style='color:#888'>分</small>",
                                    unsafe_allow_html=True)
                    st.markdown("<hr style='margin:2px 0;border-color:#1e1e2e'>",
                                unsafe_allow_html=True)
            else:
                st.warning("当前无涨停/逼近涨停的股票。")
    else:
        st.info("涨停板监控需在交易时段运行。盘中时间段: 9:30-11:30, 13:00-15:00")

else:
    st.subheader("🚀 盘中动量扫描 (5分钟K线)")

    if refresh or is_market_active():
        with st.spinner("扫描日内动量突破..."):
            mom_df = scan_intraday_momentum(top_n)
            if not mom_df.empty:
                hot = mom_df[mom_df["score"] >= 60]

                c1, c2 = st.columns(2)
                c1.metric("动量信号", f"{len(mom_df)}只")
                c2.metric("强烈信号", f"{len(hot)}只", "≥60分")

                st.divider()

                for _, row in mom_df.iterrows():
                    score = row["score"]
                    color = "#ff4444" if score >= 60 else "#f59e0b" if score >= 40 else "#888"
                    nm = str(row.get('name', ''))
                    rt_chg = row.get('realtime_chg', row.get('bar_chg', 0))

                    with st.container():
                        c1, c2, c3 = st.columns([2, 2, 1])
                        c1.markdown(f"<span style='font-size:14px'><b>{row['code']}</b> {nm[:6]}</span>",
                                    unsafe_allow_html=True)
                        c2.caption(f"5min: {row['bar_chg']:+.2f}% | 实时: {rt_chg:+.2f}% | 量比: {row['vol_ratio']:.1f}x")
                        c3.markdown(f"<span style='color:{color};font-weight:bold;font-size:18px'>"
                                    f"{score}</span>", unsafe_allow_html=True)
                    st.markdown("<hr style='margin:2px 0;border-color:#1e1e2e'>",
                                unsafe_allow_html=True)
            else:
                st.warning("当前无动量信号。可能市场整体偏弱或数据未加载。")
    else:
        st.info("盘中动量扫描需在交易时段运行。")

# ── Bottom ───────────────────────────────────────
st.divider()
st.caption(f"Ultra-Short Desk | QMT xtdata | {scan_mode} | {now:%H:%M:%S}")
