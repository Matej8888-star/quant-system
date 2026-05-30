"""听风·政策风向 — Policy & News Dashboard."""
import sys
sys.path.insert(0, ".")

import streamlit as st
import pandas as pd
from datetime import datetime

st.set_page_config(page_title="听风", page_icon="📡", layout="wide")

st.title("📡 听风 · 政策风向")
st.caption("宏观政策 · 行业新闻 · 事件驱动 · 影响评估")

# Collect button
if st.button("🔄 采集最新数据", use_container_width=False):
    with st.spinner("采集政策/新闻数据..."):
        from quant.policy_data import collect_all
        result = collect_all()
        st.toast(f"采集完成: QMT{result['qmt']}条 + 新闻{result['news']}条")

# Summary
from quant.policy_data import get_impact_summary, get_recent_events
summary = get_impact_summary()

c1, c2, c3, c4 = st.columns(4)
c1.metric("近期事件", summary["total"])
c2.metric("高影响", summary["high_impact"], delta_color="inverse")
c3.metric("负面事件", summary["negative"], delta_color="inverse")
c4.metric("热门行业", summary["top_sectors"][0][0] if summary["top_sectors"] else "暂无",
          f"{summary['top_sectors'][0][1]}条" if summary["top_sectors"] else "")

st.divider()

# Event list
tab1, tab2 = st.tabs(["全部事件", "高影响"])

for tab, impact_filter in [(tab1, "all"), (tab2, "high")]:
    with tab:
        events = get_recent_events(days=7, limit=50, impact_filter=impact_filter if impact_filter != "all" else None)
        if not events:
            st.caption("暂无数据 — 点刷新采集")
            continue

        for e in events:
            impact_emoji = {"high": "🔴", "medium": "🟡", "low": "⚪", "negative": "⚠️"}
            emoji = impact_emoji.get(e["impact"], "⚪")

            with st.container():
                c1, c2 = st.columns([4, 1])
                with c1:
                    st.markdown(f"{emoji} **{e['title']}**")
                    if e.get("sectors"):
                        st.caption(f"相关行业: {e['sectors']} | {e.get('published_at','')} | 来源: {e['source']}")
                with c2:
                    if e.get("url"):
                        st.markdown(f"[查看原文]({e['url']})")
            st.markdown("<hr style='margin:2px 0;border-color:#1e1e2e'>", unsafe_allow_html=True)

st.divider()
st.caption(f"数据源: QMT公告 + 财联社 · 更新于 {datetime.now():%H:%M:%S}")
