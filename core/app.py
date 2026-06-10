"""量化交易信号面板 v4.0 — 10项全面优化."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime
import os

try:
    from streamlit_autorefresh import st_autorefresh
except ImportError:
    def st_autorefresh(*a, **kw): pass

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from config import SYSTEM_CONFIG, CACHE_FILE
from qmt_client import qmt_client
from scoring_engine import (
    enrich_signal_with_chokepoint, sort_signals_by_bottom_score,
    calculate_single_news_score, start_background_threads,
    check_background_threads, clean_expired_cache, logger,
)
from signal_generator import run_full_scan
from dashboard import render_dashboard
from history import render_history, save_scan_history

# ── Init ──
if "bg_started" not in st.session_state:
    start_background_threads()
    st.session_state.bg_started = True

st.set_page_config(page_title="AI量化选股·瓶颈理论", page_icon="🔍", layout="wide")

count = st_autorefresh(interval=SYSTEM_CONFIG["refresh_interval"] * 1000, limit=10000, key="ar")
if count % 10 == 0:
    check_background_threads()

for k, v in {"selected_signal": None, "selected_type": "dragon", "alerts": {},
              "dragon_signals": [], "vcp_signals": []}.items():
    if k not in st.session_state:
        st.session_state[k] = v

# ── Colors ──
COLORS = {
    "triggered":  {"bg": "#2d3a1f", "text": "#a7d129", "icon": "🟡", "label": "可入场"},
    "near_entry": {"bg": "#1f3d2a", "text": "#52c41a", "icon": "🟢", "label": "接近入场"},
    "pending":    {"bg": "#1f2a3d", "text": "#40a9ff", "icon": "🔵", "label": "待触发"},
    "expired":    {"bg": "#3d1f1f", "text": "#ff4d4f", "icon": "🔴", "label": "已失效"},
    "stopped":    {"bg": "#2d1f1f", "text": "#ff7875", "icon": "⚫", "label": "已止损"},
    "unknown":    {"bg": "#2a2a2a", "text": "#8c8c8c", "icon": "⏳", "label": "加载中"},
}

# ── Sidebar CSS ──
st.markdown("""
<style>
section[data-testid="stSidebar"] .stButton > button { margin-bottom: 6px; }
section[data-testid="stSidebar"] hr { margin: 16px 0; }
section[data-testid="stSidebar"] .stSelectbox { margin-bottom: 8px; }
section[data-testid="stSidebar"] .stMultiSelect { margin-bottom: 8px; }
section[data-testid="stSidebar"] label { margin-bottom: 2px; font-size: 13px; }
</style>""", unsafe_allow_html=True)


# ── Helpers ──
def get_signal_stars(bottom_score):
    if bottom_score >= 90: return "⭐⭐⭐⭐⭐"
    elif bottom_score >= 80: return "⭐⭐⭐⭐"
    elif bottom_score >= 70: return "⭐⭐⭐"
    elif bottom_score >= 60: return "⭐⭐"
    return "⭐"

def get_signal_status(signal, latest_price):
    try:
        latest_price = float(latest_price)
    except (ValueError, TypeError):
        return COLORS["unknown"]
    entry = float(signal["entry"]); stop = float(signal["stop"])
    if latest_price <= stop:
        return COLORS["stopped"]
    elif latest_price > entry * 1.05:
        return COLORS["expired"]
    elif entry * 0.99 <= latest_price <= entry * 1.01:
        return COLORS["triggered"]
    elif entry * 1.01 < latest_price <= entry * 1.05:
        s = COLORS["near_entry"].copy()
        s["label"] = f"距入场 +{((latest_price-entry)/entry)*100:.1f}%"
        return s
    else:
        s = COLORS["pending"].copy()
        s["label"] = f"距入场 -{((entry-latest_price)/latest_price)*100:.1f}%"
        return s


def send_feishu_alert(message):
    webhook = os.getenv("FEISHU_WEBHOOK", "")
    if not webhook:
        return False, "未配置飞书Webhook"
    try:
        import requests
        r = requests.post(webhook, json={"msg_type":"text","content":{"text":message}}, timeout=5)
        return r.status_code == 200, "发送成功" if r.status_code == 200 else f"失败:{r.status_code}"
    except Exception as e:
        return False, str(e)


def add_to_watchpool(signal, signal_type):
    code = signal["code"]; name = signal["name"]
    wp = Path(SYSTEM_CONFIG["watchpool_file"])
    if wp.exists():
        for line in wp.read_text(encoding="utf-8").strip().split("\n"):
            if line and line.split(",")[0] == code:
                return False, f"{code} 已在观察池中"
    with open(wp, "a", encoding="utf-8") as f:
        f.write(f"{code},{name},{signal['entry']:.2f},{signal['stop']:.2f},{signal_type},{datetime.now():%Y-%m-%d %H:%M:%S}\n")
    return True, "添加成功！"


def check_all_alerts(quotes):
    for code, a in st.session_state.alerts.items():
        if code not in quotes: continue
        try: px = float(quotes[code].get("最新价"))
        except (ValueError, TypeError): continue
        entry = a.get("entry_price", 0); stop = a.get("stop_price", 0)
        t1 = a.get("t1_price", 0); t2 = a.get("t2_price", 0)
        for key, target, icon, label in [
            ("entry", entry, "🚨", "入场预警"), ("stop", stop, "🔴", "止损预警"),
            ("t1", t1, "🟢", "T1止盈"), ("t2", t2, "🎯", "T2止盈"),
        ]:
            if a.get(key) and target > 0 and abs(px - target) / target < 0.005:
                msg = f"{icon} {label}\n{code} {a['name']}\n当前: ¥{px:.2f} 目标: ¥{target:.2f}"
                send_feishu_alert(msg)
                st.success(msg)
                st.session_state.alerts[code][key] = False


def render_signal_list(signals, signal_type, quotes):
    if not signals:
        st.info("暂无符合条件的信号")
        return
    for s in signals:
        code = s["code"]
        st_dict = get_signal_status(s, quotes.get(code, {}).get("最新价"))
        px_str = f"¥{quotes[code]['最新价']:.2f}" if quotes.get(code) else "---"
        stars = get_signal_stars(s.get("bottom_start_score", 70))
        label = f"{st_dict['icon']} {stars} {code} {s['name']} | 策略:{s.get('score',0):.0f} | 主线:{s.get('chokepoint_score',0):.0f} | {st_dict['label']}"
        btn_key = f"btn_{signal_type}_{code}"
        is_sel = (st.session_state.selected_signal or {}).get("code") == code
        border = f"2px solid {st_dict['text']}" if is_sel else f"1px solid {st_dict['bg']}"
        shadow = f"0 0 6px {st_dict['text']}" if is_sel else "none"
        st.markdown(f"""<style>
        div.stButton > button[key="{btn_key}"] {{
            background-color: {st_dict['bg']} !important; color: {st_dict['text']} !important;
            border: {border} !important; width: 100%; text-align: left;
            padding: 10px 14px; margin-bottom: 6px; border-radius: 6px;
            box-shadow: {shadow}; transition: all 0.15s;
        }}
        div.stButton > button[key="{btn_key}"]:hover {{
            border-color: {st_dict['text']} !important; box-shadow: 0 0 4px {st_dict['text']};
        }}</style>""", unsafe_allow_html=True)
        if st.button(label, key=btn_key, use_container_width=True,
                     type="primary" if is_sel else "secondary"):
            st.session_state.selected_signal = s
            st.session_state.selected_type = signal_type
            st.rerun()


# ═══════════════════════ Sidebar ═══════════════════════

quotes = qmt_client.get_realtime_quotes()
check_all_alerts(quotes)

with st.sidebar:
    st.markdown("<h2 style='text-align:center;margin-bottom:16px;'>📡 信号面板</h2>", unsafe_allow_html=True)

    # Scan with progress
    if st.button("🚀 全景扫描", type="primary", use_container_width=True):
        try:
            pbar = st.progress(0); stxt = st.empty()
            stxt.text("获取全市场股票列表..."); pbar.progress(10)
            dragon, vcp = run_full_scan()
            stxt.text("扫描龙回潮+VCP信号..."); pbar.progress(50)
            st.session_state.dragon_signals = sort_signals_by_bottom_score(
                [enrich_signal_with_chokepoint(s, fast=True) for s in dragon], quotes, fast=True)
            st.session_state.vcp_signals = sort_signals_by_bottom_score(
                [enrich_signal_with_chokepoint(s, fast=True) for s in vcp], quotes, fast=True)
            pbar.progress(100); stxt.text("")
            st.success(f"龙回潮 {len(dragon)} + VCP {len(vcp)} 信号")
            save_scan_history(dragon, vcp)
        except Exception as e:
            st.error(f"扫描失败: {e}")
            import traceback; st.code(traceback.format_exc())

    st.markdown("<hr style='margin:16px 0;'>", unsafe_allow_html=True)
    st.markdown("<h4 style='margin-bottom:10px;'>🔍 信号筛选</h4>", unsafe_allow_html=True)

    strategy_filter = st.multiselect("策略类型", ["龙回潮","VCP"], default=["龙回潮","VCP"])
    min_strat = st.slider("最低策略评分", 50, 100, 70)
    min_cp = st.slider("最低主线评分", 70, 100, 70)
    mcap_f = st.selectbox("市值区间", ["全部","小盘(≤50亿)","中盘(50-200亿)","大盘(≥200亿)"])
    status_f = st.multiselect("信号状态", ["待触发","可入场","已失效","已止损"], default=["待触发","可入场"])
    if st.button("🔄 重置筛选", use_container_width=True):
        st.rerun()

    st.markdown("<hr style='margin:16px 0;'>", unsafe_allow_html=True)
    st.markdown("<h4 style='margin-bottom:10px;'>💰 仓位监控</h4>", unsafe_allow_html=True)

    max_pos = st.slider("总仓位上限(%)", 0, 100, SYSTEM_CONFIG["max_position"])
    total_pos = 0
    for s in st.session_state.dragon_signals + st.session_state.vcp_signals:
        sd = get_signal_status(s, quotes.get(s["code"], {}).get("最新价"))
        if sd["label"] == "可入场":
            sc = s.get("score", 0)
            total_pos += 6.5 if sc >= 90 else (4.0 if sc >= 80 else (2.0 if sc >= 75 else 0))
    st.metric("总建议仓位", f"{total_pos:.1f}%")
    st.error(f"⚠️ 超过上限{max_pos}%") if total_pos > max_pos else st.success("✅ 仓位安全")

    st.markdown("<hr style='margin:16px 0;'>", unsafe_allow_html=True)
    st.markdown("<h4 style='margin-bottom:10px;'>🔔 预警列表</h4>", unsafe_allow_html=True)

    if st.button("🧪 测试飞书通知", use_container_width=True):
        ok, msg = send_feishu_alert("✅ 飞书通知测试成功！量化交易信号面板预警功能正常。")
        st.success(msg) if ok else st.error(msg)

    active = []
    for code, a in st.session_state.alerts.items():
        parts = [k for k in ["入场","止损","T1","T2"] if a.get({"入场":"entry","止损":"stop","T1":"t1","T2":"t2"}[k])]
        if parts: active.append(f"• {code} {a.get('name',code)}: {', '.join(parts)}")
    for a in active: st.caption(a)
    if not active: st.caption("无活跃预警 — 在信号详情中开启")

    st.markdown("<hr style='margin:16px 0;'>", unsafe_allow_html=True)
    st.markdown("<h4 style='margin-bottom:10px;'>⚙️ 系统工具</h4>", unsafe_allow_html=True)

    if st.button("🗑️ 清理缓存", use_container_width=True):
        clean_expired_cache()
        if os.path.exists(CACHE_FILE):
            os.remove(CACHE_FILE)
        st.success("缓存已清理！")
        st.rerun()

    st.caption(f"QMT: {'🟢在线' if qmt_client.available else '🟡Mock'}")


# ═══════════════════════ Main Layout ═══════════════════════

dragon = sort_signals_by_bottom_score(
    [s for s in st.session_state.dragon_signals if s.get("score",0) >= 70], quotes, fast=True)
vcp = sort_signals_by_bottom_score(
    [s for s in st.session_state.vcp_signals if s.get("score",0) >= 30], quotes, fast=True)

tab1, tab2, tab3, tab4 = st.tabs(["📡 信号面板", "📊 策略仪表盘", "📜 历史信号", "🔍 Chokepoint选股"])

with tab1:
    left_col, right_col = st.columns([35, 65])

    with left_col:
        st.subheader(f"🐉 龙回潮 ({len(dragon)})")
        render_signal_list(dragon, "dragon", quotes)
        st.divider()
        st.subheader(f"📐 VCP ({len(vcp)})")
        render_signal_list(vcp, "vcp", quotes)

    with right_col:
        sel = st.session_state.selected_signal
        if sel is None:
            st.info("👈 点击左侧信号查看详细信息")
        else:
            code = sel["code"]; name = sel["name"]; stype = st.session_state.selected_type
            st_dict = get_signal_status(sel, quotes.get(code, {}).get("最新价"))

            st.markdown(f"### {st_dict['icon']} {code} {name}")

            col1, col2 = st.columns(2)
            with col1:
                if st.button("🚀 加入观察池", type="primary", use_container_width=True):
                    ok, msg = add_to_watchpool(sel, stype)
                    st.success(msg) if ok else st.warning(msg)
            with col2:
                if st.button("🔔 开启全部预警", use_container_width=True):
                    st.session_state.alerts[code] = {
                        "name": name, "entry_price": sel["entry"], "stop_price": sel["stop"],
                        "t1_price": sel.get("t1",0), "t2_price": sel.get("t2",0),
                        "entry": True, "stop": True, "t1": True, "t2": True}
                    st.success("已开启全部预警")

            st.divider()
            st.subheader("📋 基础信息")
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("策略评分", sel.get("score", 0))
            c2.metric("主线评分", sel.get("chokepoint_score", 0))
            c3.metric("流通市值", f"{sel.get('market_cap', 0)}亿")
            c4.metric("所属行业", sel.get("industry", "未知"))
            stars = get_signal_stars(sel.get("bottom_start_score", 70))
            st.caption(f"综合星级: {stars} | Chokepoint环节: {sel.get('chokepoint','未知')}")

            px = quotes.get(code, {}).get("最新价")
            chg = quotes.get(code, {}).get("涨跌幅", 0)
            if isinstance(px, float):
                clr = "#ff4d4f" if chg > 0 else "#52c41a" if chg < 0 else "#8c8c8c"
                st.markdown(f"**最新价**: ¥{px:.2f} <span style='color:{clr}'>({chg:+.2f}%)</span>", unsafe_allow_html=True)

            st.divider()

            # ── Trade params with gradient cards ──
            st.subheader("💰 交易参数")
            entry = sel.get("entry", 0); stop = sel.get("stop", entry * 0.95)
            t1 = sel.get("t1", stop * 1.1); t2 = sel.get("t2", stop * 1.2)

            c1, c2, c3, c4 = st.columns(4)
            with c1:
                st.markdown(f"""<div style="background:linear-gradient(135deg,#1f3d2a,#1a3323);padding:14px;border-radius:8px;text-align:center;">
                    <div style="color:#52c41a;font-size:13px;">入场价</div>
                    <div style="color:#52c41a;font-size:22px;font-weight:bold;">¥{entry:.2f}</div></div>""", unsafe_allow_html=True)
            with c2:
                st.markdown(f"""<div style="background:linear-gradient(135deg,#3d1f1f,#331919);padding:14px;border-radius:8px;text-align:center;">
                    <div style="color:#ff7875;font-size:13px;">止损价</div>
                    <div style="color:#ff7875;font-size:22px;font-weight:bold;">¥{stop:.2f}</div></div>""", unsafe_allow_html=True)
            with c3:
                st.markdown(f"""<div style="background:linear-gradient(135deg,#2d3a1f,#263318);padding:14px;border-radius:8px;text-align:center;">
                    <div style="color:#a7d129;font-size:13px;">T1目标</div>
                    <div style="color:#a7d129;font-size:22px;font-weight:bold;">¥{t1:.2f}</div></div>""", unsafe_allow_html=True)
            with c4:
                st.markdown(f"""<div style="background:linear-gradient(135deg,#3a351f,#302c18);padding:14px;border-radius:8px;text-align:center;">
                    <div style="color:#faad14;font-size:13px;">T2目标</div>
                    <div style="color:#faad14;font-size:22px;font-weight:bold;">¥{t2:.2f}</div></div>""", unsafe_allow_html=True)

            risk = entry - stop
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("风险/股", f"¥{risk:.2f}")
            c2.metric("盈亏比T1", f"1:{(t1-entry)/risk:.1f}" if risk > 0 else "N/A")
            c3.metric("盈亏比T2", f"1:{(t2-entry)/risk:.1f}" if risk > 0 else "N/A")
            if isinstance(px, float):
                to_entry = (entry - px) / px * 100
                to_clr = "#52c41a" if to_entry > 0 else "#ff4d4f"
                c4.markdown(f"<span style='color:{to_clr}'>**距入场**</span><br>{to_entry:+.1f}%", unsafe_allow_html=True)
            else:
                c4.metric("距入场", "---")

            st.divider()

            # Risk control
            sc = sel.get("score", 0)
            pos, rlvl = ("5%-8%","低风险") if sc >= 90 else ("3%-5%","中风险") if sc >= 80 else ("1%-3%","高风险") if sc >= 75 else ("不建议","极高风险")
            c1, c2 = st.columns(2)
            c1.metric("建议仓位", pos); c2.metric("风险等级", rlvl)

            st.divider()

            # News
            st.subheader("📰 新闻动态")
            nl = sel.get("news_list", [])
            if nl:
                for n in nl[:3]:
                    ns = calculate_single_news_score(n, sel.get("industry",""), sel.get("chokepoint",""))
                    c1, c2 = st.columns([8,2])
                    with c1: st.write(f"**{n['title']}**"); st.caption(n["time"])
                    with c2:
                        if ns == -100: st.error("⚠️ 黑天鹅")
                        else: st.markdown(f"<span style='color:{'#52c41a' if ns>0 else '#ff4d4f'}'>{ns:+.1f}分</span>", unsafe_allow_html=True)
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("静态基础分", sel.get("base_chokepoint_score",0))
                c2.metric("自身新闻分", f"{sel.get('news_score',0):+.1f}")
                c3.metric("产业链传导分", f"{sel.get('transmitted_score',0):+.1f}")
                c4.metric("最终主线分", sel.get("chokepoint_score",0))
            else:
                st.info("暂无最近7天的重大新闻")

            # ── K-line chart with volume + gridlines ──
            st.divider()
            st.subheader("📈 K线图")
            try:
                kdf = qmt_client.get_kline_data(code, "1d", 60)
                fig = make_subplots(rows=2, cols=1, shared_xaxes=True,
                                    vertical_spacing=0.03, row_heights=[0.7, 0.3])

                fig.add_trace(go.Candlestick(
                    x=kdf["time"], open=kdf["open"], high=kdf["high"],
                    low=kdf["low"], close=kdf["close"],
                    increasing_line_color="#ff4d4f", decreasing_line_color="#52c41a",
                    name="K线",
                ), row=1, col=1)

                # Volume bars
                colors = ["#ff4d4f" if kdf["close"].iloc[i] >= kdf["open"].iloc[i] else "#52c41a"
                          for i in range(len(kdf))]
                fig.add_trace(go.Bar(x=kdf["time"], y=kdf["volume"], marker_color=colors,
                                     name="成交量"), row=2, col=1)

                # Reference lines
                for px_val, color, label in [(entry,"#52c41a","入场"),(stop,"#ff4d4f","止损"),
                                              (t1,"#a7d129","T1"),(t2,"#faad14","T2")]:
                    fig.add_hline(y=px_val, line_dash="dash", line_color=color,
                                  annotation_text=label, row=1, col=1)

                fig.update_layout(
                    xaxis_rangeslider_visible=False,
                    height=500, margin=dict(l=0, r=0, t=0, b=0),
                    xaxis2_title="", yaxis2_title="成交量",
                    plot_bgcolor="#0e1117", paper_bgcolor="#0e1117",
                    font_color="#e0e0e0",
                )
                fig.update_xaxes(showgrid=True, gridwidth=1, gridcolor="#1a1a2e", row=1, col=1)
                fig.update_xaxes(showgrid=True, gridwidth=1, gridcolor="#1a1a2e", row=2, col=1)
                fig.update_yaxes(showgrid=True, gridwidth=1, gridcolor="#1a1a2e", row=1, col=1)
                fig.update_yaxes(showgrid=True, gridwidth=1, gridcolor="#1a1a2e", row=2, col=1)

                st.plotly_chart(fig, use_container_width=True)
            except Exception:
                st.caption("K线数据暂不可用")

with tab2:
    render_dashboard()

with tab3:
    render_history()

with tab4:
    st.subheader("🔍 Chokepoint 产业链选股")
    try:
        import pandas as pd
        import akshare as ak
        fin_raw = ak.stock_yjbb_em(date='20260331')
        if fin_raw is not None and len(fin_raw) > 100:
            fin_codes = [str(int(fin_raw.iloc[i,1])).zfill(6) for i in range(min(200, len(fin_raw)))]
            show_cols = ['代码','股票简称','销售毛利率','净资产收益率','营业总收入-同比增长']
            cdf = fin_raw[[c for c in show_cols if c in fin_raw.columns]].head(50).copy()
            st.dataframe(cdf, use_container_width=True, hide_index=True,
                         column_config={'股票简称':'名称','销售毛利率':'毛利率%','净资产收益率':'ROE%','营业总收入-同比增长':'营收增速%'})
        else:
            st.info("财务数据暂不可用（akshare周末关闭）。请在交易日查看。")
    except Exception as e:
        st.warning(f"Chokepoint选股表加载失败: {e}")
# ── Entry ──
if __name__ == "__main__":
    if not st.session_state.dragon_signals and not st.session_state.vcp_signals:
        with st.spinner("首次扫描中..."):
            try:
                dragon, vcp = run_full_scan()
                st.session_state.dragon_signals = [enrich_signal_with_chokepoint(s, fast=True) for s in dragon]
                st.session_state.vcp_signals = [enrich_signal_with_chokepoint(s) for s in vcp]
            except Exception as e:
                st.error(f"首次扫描失败: {e}")

st.caption(f"量价共振 v5.0 | 全功能统一面板 | {datetime.now():%Y-%m-%d %H:%M}")
# v5.0.1 fast-scan
