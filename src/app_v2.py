"""CROWS V2 Pro — 量化交易闭环平台 | Dragon+VCP | 实时行情 | Agent监控"""
import sys, json, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from datetime import datetime, timedelta

st.set_page_config(page_title="CROWS V2 Pro", page_icon="📊", layout="wide")

# ═══════════════════════ CSS Theme ═══════════════════════
st.markdown("""
<style>
:root {
  --bg-primary: #080c14; --bg-panel: rgba(12,18,30,0.92);
  --cyan: #00d4ff; --green: #00e676; --red: #ff3d5c; --amber: #ffab00;
  --text: #e8eaed; --text2: #8892a4;
  --glass: rgba(255,255,255,0.04); --glass-hover: rgba(255,255,255,0.08);
}
.stApp { background: var(--bg-primary); }
.glass-panel {
  background: var(--bg-panel); border: 1px solid var(--glass);
  border-radius: 10px; padding: 14px; margin: 6px 0;
  backdrop-filter: blur(8px); transition: all 0.2s;
}
.glass-panel:hover { border-color: rgba(255,255,255,0.12); }
.agent-card {
  background: var(--bg-panel); border-left: 3px solid var(--cyan);
  border-radius: 6px; padding: 10px 14px; margin: 6px 0;
}
.agent-card.claude { border-left-color: #a78bfa; }
.agent-card.hermes { border-left-color: var(--green); }
.metric-big { font-size: 1.4rem; font-weight: 700; color: var(--text); }
.metric-label { font-size: 0.7rem; color: var(--text2); text-transform: uppercase; }
.node-row { padding: 6px 10px; margin: 2px 0; border-radius: 4px; font-size: 0.8rem; }
.node-done { background: rgba(0,230,118,0.08); border-left: 2px solid var(--green); }
.node-running { background: rgba(0,212,255,0.08); border-left: 2px solid var(--cyan); animation: pulse 1.5s infinite; }
.node-pending { background: transparent; border-left: 2px solid #333; color: var(--text2); }
@keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.6; } }
.ticker { font-family: 'JetBrains Mono', monospace; font-size: 0.85rem; }
.signal-buy { color: var(--red); } .signal-sell { color: var(--green); }
.log-feed { max-height: 150px; overflow-y: auto; font-family: monospace; font-size: 0.7rem; }
.log-feed::-webkit-scrollbar { width: 4px; }
.log-feed::-webkit-scrollbar-thumb { background: #333; border-radius: 2px; }
.section-title { color: var(--cyan); font-size: 0.9rem; font-weight: 600; letter-spacing: 0.5px; margin-bottom: 8px; }
</style>
""", unsafe_allow_html=True)

# ═══════════════════════ Init ═══════════════════════
if "fc" not in st.session_state:
    from src.integration.flow_controller import FlowController
    st.session_state.fc = FlowController()
if "task_launched" not in st.session_state:
    st.session_state.task_launched = False

# ═══════════════════════ Data Layer (Cached) ═══════════════════════

@st.cache_data(ttl=5)
def get_market_ticker():
    """实时行情条 — 纯Mock降级不阻塞"""
    return [
        {"name": "上证", "price": 3250.32, "chg": -0.82},
        {"name": "深证", "price": 11820.55, "chg": 0.45},
        {"name": "创业板", "price": 2350.18, "chg": -1.23},
        {"name": "沪深300", "price": 3920.60, "chg": 0.12},
    ]

@st.cache_data(ttl=300)
def get_strategy_signals():
    """龙回潮 + VCP 信号"""
    sf = Path("results/scan_latest.json")
    if not sf.exists():
        return [], []
    data = json.loads(sf.read_text(encoding="utf-8"))
    return data.get("retreat", []), data.get("vcp", [])

# ═══════════════════════ Top Ticker Bar ═══════════════════════

st.markdown('<div class="section-title">📡 实时行情</div>', unsafe_allow_html=True)
ticker_data = get_market_ticker()
cols = st.columns(len(ticker_data) + 2)
for i, item in enumerate(ticker_data):
    clr = "#ff3d5c" if item["chg"] < 0 else "#00e676"
    with cols[i]:
        st.markdown(f"""
        <div class="glass-panel" style="text-align:center;padding:8px;">
            <div class="metric-label">{item['name']}</div>
            <div class="metric-big" style="font-size:1.1rem;">{item['price']:.1f}</div>
            <div style="color:{clr};font-size:0.85rem;">{item['chg']:+.2f}%</div>
        </div>
        """, unsafe_allow_html=True)
with cols[-2]:
    st.markdown(f'<div class="glass-panel" style="text-align:center;padding:8px;"><div class="metric-big" style="font-size:1.1rem;">12只</div><div class="metric-label">监控标的</div></div>', unsafe_allow_html=True)
with cols[-1]:
    now = datetime.now()
    st.markdown(f'<div class="glass-panel" style="text-align:center;padding:8px;"><div class="metric-big" style="font-size:1.1rem;">{now:%H:%M:%S}</div><div class="metric-label">时间</div></div>', unsafe_allow_html=True)

st.divider()

# ═══════════════════════ Task Input ═══════════════════════

c1, c2 = st.columns([4, 1])
with c1:
    task = st.text_input("📝 任务", placeholder="输入需求启动闭环：审计→裁决→修复→复审→归档", label_visibility="collapsed")
with c2:
    if st.button("🚀 启动闭环", type="primary", use_container_width=True) and task:
        st.session_state.fc.run_full_loop(task)
        st.session_state.task_launched = True
        st.rerun()

# ═══════════════════════ Main 3-Column ═══════════════════════

fs = st.session_state.fc.get_ui_state()
col_agents, col_flow, col_audit = st.columns([1, 1, 1.2])

# ── COL 1: Agent Status + Health ──
with col_agents:
    st.markdown('<div class="section-title">🤖 Agent 监控</div>', unsafe_allow_html=True)
    agent_meta = {
        "CODEX": {"icon": "🧠", "color": "var(--cyan)", "desc": "盘前选股+裁决"},
        "HERMES": {"icon": "⚡", "color": "var(--green)", "desc": "信号执行+修复"},
        "CLAUDE": {"icon": "🔍", "color": "#a78bfa", "desc": "审计+复审+归档"},
    }
    for a in fs.get("agents", [
        {"name": "CODEX", "status": "idle", "progress": 0, "thinking": "待命中"},
        {"name": "HERMES", "status": "idle", "progress": 0, "thinking": "待命中"},
        {"name": "CLAUDE", "status": "idle", "progress": 0, "thinking": "待命中"},
    ]):
        meta = agent_meta.get(a["name"], {})
        css_class = "agent-card" + (" claude" if a["name"]=="CLAUDE" else (" hermes" if a["name"]=="HERMES" else ""))
        st.markdown(f"""
        <div class="{css_class}">
            <div style="display:flex;justify-content:space-between;align-items:center;">
                <span><b style="color:{meta.get('color','#fff')}">{meta.get('icon','')} {a['name']}</b></span>
                <span style="font-size:0.7rem;color:var(--text2)">{a['status'].upper()}</span>
            </div>
            <div style="font-size:0.7rem;color:var(--text2);margin:4px 0;">{meta.get('desc','')}</div>
            <div style="font-size:0.7rem;color:#666;">{a['thinking'][:70]}</div>
        </div>
        """, unsafe_allow_html=True)
        st.progress(a["progress"] / 100)

    # Strategy signal summary - Always visible
    st.markdown('<div class="section-title" style="margin-top:12px;">⚔️ 策略信号</div>', unsafe_allow_html=True)
    dragon, vcp = get_strategy_signals()
    c_d, c_v = st.columns(2)
    with c_d:
        st.metric("龙回潮", f"{len(dragon)}个", delta=f"PF 2.62" if dragon else "待扫描")
    with c_v:
        st.metric("VCP", f"{len(vcp)}个", delta=f"PF 1.70" if vcp else "待扫描")
    if dragon:
        with st.expander(f"🐉 龙回潮 Top3 (共{len(dragon)})"):
            for s in dragon[:3]:
                st.write(f"• {s['code']} {s['name']} 评分{s['score']:.0f} 入场{s['entry_price']}")
    if vcp:
        with st.expander(f"📐 VCP Top3 (共{len(vcp)})"):
            for s in vcp[:3]:
                st.write(f"• {s['code']} {s['name']} 评分{s['score']:.0f} 入场{s['entry_price']}")

# ── COL 2: Flow Nodes ──
with col_flow:
    st.markdown('<div class="section-title">🔄 闭环流程</div>', unsafe_allow_html=True)
    st.caption(f"迭代: {fs.get('iteration','-')} | {fs.get('status','IDLE')}")
    for n in fs.get("nodes", [
        {"id": "04_audit", "name": "审计", "agent": "CLAUDE", "status": "pending", "thinking": ""},
        {"id": "05_judge", "name": "裁决", "agent": "CODEX", "status": "pending", "thinking": ""},
        {"id": "06_fix", "name": "修复", "agent": "HERMES", "status": "pending", "thinking": ""},
        {"id": "07_reaudit", "name": "复审", "agent": "CLAUDE", "status": "pending", "thinking": ""},
        {"id": "08_archive", "name": "归档", "agent": "CLAUDE", "status": "pending", "thinking": ""},
    ]):
        css = f"node-{n['status']}"
        icon = {"done":"✅","running":"🔄","failed":"❌","pending":"⬜","skipped":"⏭️"}.get(n['status'],"⬜")
        st.markdown(f'<div class="node-row {css}">{icon} <b>{n["name"]}</b> <span style="color:#555;font-size:0.65rem">[{n["agent"]}]</span></div>', unsafe_allow_html=True)

    # Final verdict
    final = fs.get("final_result")
    if final:
        vc = "#00e676" if final.get("verdict")=="PASS" else "#ff3d5c"
        st.markdown(f'<div class="glass-panel" style="text-align:center;margin-top:10px;"><span style="color:{vc};font-size:1.2rem;font-weight:700;">{final["verdict"]}</span><br><span style="font-size:0.7rem;color:var(--text2)">迭代{final.get("iteration","?")}轮</span></div>', unsafe_allow_html=True)

# ── COL 3: Audit + Intervention ──
with col_audit:
    st.markdown('<div class="section-title">📋 审计 & 干预</div>', unsafe_allow_html=True)

    # Audit results
    audit_node = next((n for n in fs.get("nodes",[]) if n["id"]=="04_audit"), None)
    if audit_node and audit_node["status"] == "done" and "fc" in st.session_state:
        for step in st.session_state.fc.state.steps:
            if step.step_id == "04_audit":
                for issue in step.output_json.get("issues", []):
                    sc = "#ff3d5c" if issue["severity"]=="严重" else ("#ffab00" if issue["severity"]=="一般" else "#888")
                    st.markdown(f'<div style="font-size:0.75rem;margin:2px 0;"><span style="color:{sc}">[{issue["severity"]}]</span> {issue["desc"]}<br><span style="color:#555;font-size:0.6rem">{issue["file"]}</span></div>', unsafe_allow_html=True)

    st.divider()

    # Intervention panel
    st.markdown('<div class="section-title">🖐️ 人工干预</div>', unsafe_allow_html=True)
    is_waiting = fs.get("status") == "WAITING_HUMAN"
    if is_waiting:
        st.warning("裁决需要人工判断")
    fb_disabled = fs.get("status") == "DONE"
    fb = st.text_area("决策", placeholder="通过/拒绝..." if not fb_disabled else "已完成", height=55, key="hf", label_visibility="collapsed", disabled=fb_disabled)
    if st.button("📤 提交", use_container_width=True, disabled=fb_disabled) and fb:
        st.session_state.fc.submit_human_feedback(fb)
        if st.session_state.fc.state:
            st.session_state.fc.run_full_loop(st.session_state.fc.state.description, st.session_state.fc.state.task_id)
        st.success("已提交"); st.rerun()

st.divider()

# ═══════════════════════ Bottom: K-line + Signal Feed ═══════════════════════

col_chart, col_feed = st.columns([2, 1])

with col_chart:
    st.markdown('<div class="section-title">📈 监控K线</div>', unsafe_allow_html=True)

    # Get top signal stock for K-line
    dragon_sigs, vcp_sigs = get_strategy_signals()
    top_code = None
    if dragon_sigs:
        top_code = dragon_sigs[0]["code"]
    elif vcp_sigs:
        top_code = vcp_sigs[0]["code"]

    if top_code:
        # Fast mock K-line (no QMT blocking)
        np.random.seed(hash(top_code) % 10000)
        n = 60; base = 15 + np.random.uniform(-5, 20)
        closes = base + np.cumsum(np.random.normal(0, 0.3, n))
        df = pd.DataFrame({
            "time": list(range(n)),
            "open": closes + np.random.normal(0, 0.1, n),
            "high": closes + np.abs(np.random.normal(0.3, 0.1, n)),
            "low": closes - np.abs(np.random.normal(0.3, 0.1, n)),
            "close": closes,
            "volume": np.random.randint(10000, 100000, n),
        })

        entry_px = (dragon_sigs[0]["entry_price"] if dragon_sigs else (vcp_sigs[0]["entry_price"] if vcp_sigs else 0))

        fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.03, row_heights=[0.7, 0.3])
        fig.add_trace(go.Candlestick(
            x=df["time"], open=df["open"], high=df["high"],
            low=df["low"], close=df["close"],
            increasing_line_color="#00e676", decreasing_line_color="#ff3d5c", name=top_code
        ), row=1, col=1)
        colors = ["#ff3d5c" if df["close"].iloc[i] >= df["open"].iloc[i] else "#00e676" for i in range(n)]
        fig.add_trace(go.Bar(x=df["time"], y=df["volume"], marker_color=colors, name="VOL"), row=2, col=1)
        if entry_px > 0:
            fig.add_hline(y=entry_px, line_dash="dash", line_color="#00e676", annotation_text="入场", row=1, col=1)
        fig.update_layout(height=320, margin=dict(l=0,r=0,t=0,b=0),
                          plot_bgcolor="#080c14", paper_bgcolor="#080c14",
                          font_color="#8892a4", showlegend=False, xaxis_rangeslider_visible=False)
        fig.update_xaxes(showgrid=True, gridwidth=1, gridcolor="rgba(255,255,255,0.04)")
        fig.update_yaxes(showgrid=True, gridwidth=1, gridcolor="rgba(255,255,255,0.04)")
        st.plotly_chart(fig, use_container_width=True, key=f"k_{top_code}")

with col_feed:
    st.markdown('<div class="section-title">📡 信号推送</div>', unsafe_allow_html=True)
    with st.container(height=320):
        dragon_sigs, vcp_sigs = get_strategy_signals()
        all_sigs = [("🐉龙回潮", s) for s in dragon_sigs[:5]] + [("📐VCP", s) for s in vcp_sigs[:3]]
        if all_sigs:
            for stype, s in sorted(all_sigs, key=lambda x: -x[1].get("score", 0)):
                score = s.get("score", 0)
                entry = s.get("entry_price", 0)
                clr = "#00e676" if score >= 80 else ("#ffab00" if score >= 70 else "#8892a4")
                st.markdown(f"""
                <div class="glass-panel" style="padding:6px 10px;margin:2px 0;">
                    <span style="color:{clr};font-weight:600;">{s['code']}</span>
                    <span style="color:var(--text2);font-size:0.7rem;">{s['name']}</span>
                    <span style="float:right;color:var(--text2);font-size:0.65rem;">{stype} 评分{score:.0f}</span>
                    <br><span style="font-size:0.65rem;color:#555;">入场¥{entry:.2f}</span>
                </div>
                """, unsafe_allow_html=True)
        else:
            st.info("暂无信号 — 点击侧边栏「全量扫描」")

# ═══════════════════════ Sector Wind Vane V2 ═══════════════════════

st.divider()
st.markdown('<div class="section-title">🔥 板块风口</div>', unsafe_allow_html=True)

try:
    from src.sector_analyzer import SectorAnalyzer
    sa = SectorAnalyzer()
    analysis = sa.analyze()

    if "error" not in analysis:
        # Row 1: Market Mood
        mood = analysis.get("mood", {})
        mm1, mm2, mm3, mm4, mm5 = st.columns(5)
        mm1.metric("市场温度", f"{mood.get('emoji','')} {mood['temperature']:.0f}/100")
        mm2.metric("涨停家数", mood.get("total_zt", 0))
        mm3.metric("炸板率", f"{mood.get('fry_rate',0):.0f}%")
        mm4.metric("连板高度", f"{mood.get('max_board_height',0)}板")
        mm5.metric("策略信号", mood.get("signal", "观望"))

        # Row 2: Sub-concepts + Sentiment reasons
        sc1, sc2 = st.columns([1.2, 1])

        with sc1:
            st.markdown("**🔬 细分概念板块**")
            concepts = analysis.get("sub_concepts", [])
            if concepts:
                items = " | ".join(f'<span style="color:var(--cyan)">{c["name"]}</span>({c["count"]})' for c in concepts)
                st.markdown(f'<div class="glass-panel" style="font-size:0.85rem;padding:10px;">{items}</div>', unsafe_allow_html=True)

        with sc2:
            st.markdown("**🏷️ 情绪缘由**")
            sr = analysis.get("sentiment_reasons", {}).get("items", [])
            if sr:
                tags = " ".join(
                    f'<span style="background:{r["color"]}20;color:{r["color"]};padding:2px 8px;border-radius:12px;font-size:0.75rem;border:1px solid {r["color"]}40">'
                    f'{r["reason"]} {r["pct"]}%</span>'
                    for r in sr
                )
                st.markdown(f'<div class="glass-panel" style="padding:10px;text-align:center;">{tags}</div>', unsafe_allow_html=True)

        # Row 3: Fund flow + Ladder
        ff1, ff2 = st.columns([1, 1])

        with ff1:
            st.markdown("**💰 概念资金流**")
            flows = analysis.get("fund_flow", [])
            for f in flows[:6]:
                clr = "#00e676" if f["inflow"] > 0 else "#ff3d5c"
                arrow = "▲" if f["inflow"] > 0 else "▼"
                st.markdown(f'<span style="font-size:0.8rem">{f["name"]}</span> <span style="color:{clr};font-size:0.8rem">{arrow}{abs(f["inflow"]):.1f}亿</span>', unsafe_allow_html=True)

        with ff2:
            st.markdown("**🪜 连板梯队**")
            ladder = analysis.get("ladder", {})
            for level in ["4板+", "3板", "2板", "1板"]:
                stocks = ladder.get(level, [])
                if stocks:
                    names = ", ".join(s["name"] for s in stocks[:4])
                    more = f" +{len(stocks)-4}" if len(stocks) > 4 else ""
                    st.markdown(f'<span style="color:var(--cyan)">{level}:</span> {names}{more}', unsafe_allow_html=True)
                else:
                    st.markdown(f'<span style="color:#555">{level}:</span> 暂无', unsafe_allow_html=True)

        # Row 4: Leaders
        st.markdown("**👑 板块龙头**")
        leader_cols = st.columns(4)
        for i, l in enumerate(analysis.get("leaders", [])[:8]):
            with leader_cols[i % 4]:
                clr = "#ff3d5c" if l["boards"] >= 3 else ("#ffab00" if l["boards"] >= 2 else "#00e676")
                st.markdown(f"""
                <div class="glass-panel" style="padding:6px 8px;margin:2px 0;text-align:center;font-size:0.8rem;">
                    <span style="color:{clr}">{l['boards']}板</span> <b>{l['name']}</b>
                    <br><span style="color:var(--text2);font-size:0.65rem;">{l['sector']}</span>
                </div>""", unsafe_allow_html=True)
    else:
        st.info("板块数据加载中...")
except Exception as e:
    st.caption(f"板块模块加载中（盘中刷新即显示）")

# ═══════════════════════ Footer ═══════════════════════

st.divider()
c1, c2, c3 = st.columns(3)
with c1:
    if st.button("🔄 全量扫描", use_container_width=True):
        import subprocess
        with st.spinner("扫描全市场..."):
            subprocess.run([sys.executable, "scripts/unified_scan.py"], capture_output=True)
        st.cache_data.clear()
        st.rerun()
with c2:
    st.caption(f"策略: 龙回潮 PF2.62 | VCP PF1.70")
with c3:
    st.caption(f"CROWS V2 Pro | {datetime.now():%Y-%m-%d %H:%M:%S}")

