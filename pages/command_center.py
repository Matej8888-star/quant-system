"""控制台 — Paper Trading + Manual Ops"""
import sys; sys.path.insert(0, ".")
import streamlit as st
import json, requests
from pathlib import Path
from datetime import datetime

st.set_page_config(page_title="控制台", page_icon="🎛️", layout="wide")
from stock_monitor.ui.theme import apply_theme
apply_theme()

st.title("🎛️ 控制台")
st.caption(f"{datetime.now():%Y-%m-%d %H:%M}")

# ── Paper Trading ──
st.subheader("模拟盘")
try:
    from scripts.paper_trader import PaperTrader
    pt = PaperTrader()
    s = pt.get_summary()

    c1,c2,c3,c4 = st.columns(4)
    c1.metric("总资金", f"¥{s['capital']:,.0f}")
    c2.metric("总收益", f"{s['total_return']:+.1f}%")
    c3.metric("未实现", f"¥{s.get('unrealized_pnl',0):+,.0f}")
    c4.metric("胜率", f"{s['win_rate']}% ({s['closed_trades']}笔)")

    if pt.positions:
        st.subheader("活跃持仓")
        for c,p in pt.positions.items():
            upnl=(p.get('close',p['entry_price'])-p['entry_price'])/p['entry_price']*100
            c1,c2,c3=st.columns(3)
            c1.metric(f"{c} {p['name']}", f"¥{p['entry_price']:.2f}")
            c2.metric("浮盈", f"{upnl:+.1f}%")
            c3.metric("止损", f"¥{p['trail_stop']:.2f}")
    else:
        st.info("无活跃持仓")

    if pt.history:
        st.subheader("最近平仓")
        for t in pt.history[-5:]:
            emoji="🟢" if t['pnl_amount']>0 else "🔴"
            st.write(f"{emoji} {t['code']} {t['name']} | {t['strategy']} | {t['entry']}→{t['exit']} | {t['pnl_pct']:+.2f}% | {t.get('exit_date','?')}")
except Exception as e:
    st.warning(f"模拟盘未就绪: {e}")

# ── Manual Operations ──
st.divider()
st.subheader("操作")

col1, col2, col3 = st.columns(3)
with col1:
    if st.button("🚀 扫描全市场", use_container_width=True):
        with st.spinner("..."):
            from scripts.vcp_scanner import scan
            sigs=scan(use_cache=True, min_score=30)
        st.success(f"{len(sigs)} 信号")
        st.rerun()
with col2:
    if st.button("📤 推送到飞书", use_container_width=True):
        try:
            from stock_monitor.broker.config import FEISHU_WEBHOOK
            card={"msg_type":"interactive","card":{"header":{"title":{"tag":"plain_text","content":"手动推送"},"template":"blue"},"elements":[{"tag":"div","text":{"tag":"lark_md","content":f"时间: {datetime.now():%H:%M}\n状态: 正常"}}]}}
            r=requests.post(FEISHU_WEBHOOK,json=card,timeout=10)
            st.success("已推送" if r.status_code==200 else f"失败:{r.status_code}")
        except Exception as e: st.error(str(e))
with col3:
    if st.button("📊 模拟盘日报", use_container_width=True):
        pt._notify_summary()
        st.success("已推送")

st.divider()
st.caption("量价共振 v2.0")
