"""量价共振 — Production Dashboard"""
import sys; sys.path.insert(0, ".")
import streamlit as st
from datetime import datetime
from pathlib import Path
import json

st.set_page_config(page_title="量价共振", page_icon="📐", layout="wide")

from stock_monitor.ui.theme import apply_theme
apply_theme()

col1, col2 = st.columns([3, 1])
with col1:
    st.title("📐 量价共振")
    st.caption(f"VCP + Dragon | v2.0 | {datetime.now():%Y-%m-%d %H:%M}")
with col2:
    st.metric("系统", "🟢 在线")

st.divider()
st.subheader("策略引擎")

c1, c2 = st.columns(2)
with c1:
    st.markdown("""
    <div style="background:linear-gradient(135deg,#667eea,#764ba2);padding:24px;border-radius:16px;color:white">
    <h2>🏰 龙回潮</h2><p>涨停回踩 · 缩量确认 · 短线爆发</p>
    <table style="color:white;width:100%">
    <tr><td>PF</td><td><b>2.62</b></td><td>WR</td><td><b>62.5%</b></td></tr>
    <tr><td>/yr</td><td><b>54</b></td><td>持仓</td><td><b>2-10d</b></td></tr>
    </table></div>""", unsafe_allow_html=True)
with c2:
    st.markdown("""
    <div style="background:linear-gradient(135deg,#11998e,#38ef7d);padding:24px;border-radius:16px;color:white">
    <h2>📐 VCP</h2><p>杯柄形态 · 供给收缩 · 中线突破</p>
    <table style="color:white;width:100%">
    <tr><td>PF</td><td><b>1.70</b></td><td>WR</td><td><b>43.1%</b></td></tr>
    <tr><td>/yr</td><td><b>32</b></td><td>持仓</td><td><b>5-35d</b></td></tr>
    </table></div>""", unsafe_allow_html=True)

st.divider()
st.subheader("模拟盘")
try:
    from scripts.paper_trader import PaperTrader
    pt = PaperTrader(); s = pt.get_summary()
    m1,m2,m3,m4,m5 = st.columns(5)
    m1.metric("资金", f"¥{s['capital']:,.0f}"); m2.metric("收益", f"{s['total_return']:+.1f}%")
    m3.metric("持仓", s['positions']); m4.metric("已平", s['closed_trades']); m5.metric("胜率", f"{s['win_rate']}%")
    if pt.positions:
        for c,p in pt.positions.items():
            upnl = (p.get('close',p['entry_price'])-p['entry_price'])/p['entry_price']*100
            st.write(f"• {c} {p['name']} | {p['strategy']} | ¥{p['entry_price']:.2f} | 浮{upnl:+.1f}% | 止损¥{p['trail_stop']:.2f}")
except: st.warning("模拟盘未就绪")

st.divider()
st.subheader("最新信号")
sf = Path("results/scan_latest.json")
if sf.exists():
    try:
        data = json.loads(sf.read_text(encoding="utf-8"))
        ret = data.get('retreat',[]); vcp = data.get('vcp',[])
        t1,t2 = st.tabs([f"龙回潮({len(ret)})", f"VCP({len(vcp)})"])
        with t1:
            for s in ret[:10]: st.write(f"• {s['code']} {s['name']} Score:{s['score']} ¥{s.get('entry_price',0):.2f}")
            if not ret: st.info("暂无")
        with t2:
            for s in vcp[:5]: st.write(f"• {s['code']} {s['name']} Score:{s['score']:.0f} ¥{s.get('entry_price',0):.2f}")
            if not vcp: st.info("暂无")
        st.caption(data.get('scan_time','?'))
    except: st.info("加载失败")

if st.button("🚀 扫描", type="primary"):
    with st.spinner("扫描中..."):
        from scripts.vcp_scanner import scan
        sigs = scan(use_cache=True, min_score=30)
    st.success(f"{len(sigs)} 信号")
    st.rerun()

st.caption(f"量价共振 v2.0 | {datetime.now():%Y-%m-%d}")
