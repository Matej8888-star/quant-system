"""Chan theory + Grid trading screener — with K-line visualization & AI analysis."""
import sys
sys.path.insert(0, ".")

import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots
import json

from quant.screener import screen, load_last_scan, ScreenConfig, OUTPUT_DIR

st.set_page_config(page_title="缠论筛选器", page_icon="🔍", layout="wide")

# ── Helpers ───────────────────────────────────────

def _star_str(score, max_s=100):
    """Convert 0-100 score to star string."""
    s = score / max_s * 5
    full = int(s)
    half = 1 if s - full >= 0.5 else 0
    return "★" * full + "☆" * (5 - full - half) + ("½" if half else "")


def _score_color(score):
    if score >= 80: return "#10b981"
    if score >= 60: return "#f59e0b"
    return "#ef4444"


def make_annotated_kline(df, signal, factors, gp, sub_scores, code, name):
    """Build annotated K-line chart with pivot zones, buy points, entry zone."""
    chart_df = df.tail(120).reset_index(drop=True)

    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True,
        row_heights=[0.7, 0.3], vertical_spacing=0.04,
    )

    # Candlestick
    fig.add_trace(go.Candlestick(
        x=chart_df.index,
        open=chart_df["open"], high=chart_df["high"],
        low=chart_df["low"], close=chart_df["close"],
        name="K线", increasing_line_color="#ef4444", decreasing_line_color="#22c55e",
    ), row=1, col=1)

    close_vals = chart_df["close"].values
    last_price = close_vals[-1]

    # Pivot zone shading
    if isinstance(signal, dict) and signal.get("pivot_ref"):
        pv = signal["pivot_ref"]
        zg, zd = pv.get("zg"), pv.get("zd")
        if zg and zd:
            fig.add_hrect(
                y0=zd, y1=zg, fillcolor="#6366f1", opacity=0.12,
                line_width=0, row=1, col=1,
            )
            fig.add_hline(y=zg, line_dash="dash", line_color="#6366f1",
                          line_width=1.5, row=1, col=1,
                          annotation_text=f"ZG={zg:.2f}",
                          annotation_position="top right")
            fig.add_hline(y=zd, line_dash="dash", line_color="#6366f1",
                          line_width=1.5, row=1, col=1,
                          annotation_text=f"ZD={zd:.2f}",
                          annotation_position="bottom right")

    # Entry zone
    if isinstance(signal, dict) and signal.get("entry_zone"):
        ez = signal["entry_zone"]
        if isinstance(ez, list) and len(ez) >= 2:
            fig.add_hrect(
                y0=ez[0], y1=ez[1], fillcolor="#10b981", opacity=0.15,
                line_width=1, line_dash="dot", line_color="#10b981",
                row=1, col=1,
            )

    # Buy point marker
    sig_type = signal.get("type", "") if isinstance(signal, dict) else ""
    colors_bt = {"BP1": "#22c55e", "BP2": "#3b82f6", "BP3": "#ef4444"}
    labels_bt = {"BP1": "1买", "BP2": "2买", "BP3": "3买"}
    color = colors_bt.get(sig_type, "#f59e0b")
    label = labels_bt.get(sig_type, sig_type)

    if sig_type:
        fig.add_trace(go.Scatter(
            x=[len(chart_df) - 1], y=[last_price],
            mode="markers+text",
            marker=dict(size=14, color=color, symbol="triangle-up",
                        line=dict(width=2, color="white")),
            text=[label], textposition="top center",
            textfont=dict(size=12, color=color, family="sans-serif"),
            name=f"买点·{label}",
            showlegend=False,
        ), row=1, col=1)

    # Stop loss line
    if isinstance(gp, dict) and gp.get("lower"):
        sl = gp["lower"]
        fig.add_hline(y=sl, line_dash="dot", line_color="#ef4444",
                      line_width=1.5, row=1, col=1,
                      annotation_text=f"止损={sl:.2f}",
                      annotation_position="bottom right")

    # Volume bars
    colors_vol = ["#ef4444" if chart_df["close"].iloc[i] >= chart_df["open"].iloc[i]
                  else "#22c55e" for i in range(len(chart_df))]
    fig.add_trace(go.Bar(
        x=chart_df.index, y=chart_df["volume"],
        name="成交量", marker_color=colors_vol, opacity=0.6,
        showlegend=False,
    ), row=2, col=1)

    # Highlight breakout volume
    last_vol = chart_df["volume"].iloc[-1]
    avg_vol = chart_df["volume"].tail(20).mean()
    if last_vol > avg_vol * 1.5:
        fig.add_trace(go.Bar(
            x=[len(chart_df) - 1], y=[last_vol],
            marker_color="#f59e0b", opacity=0.9,
            name="放量", showlegend=False,
        ), row=2, col=1)

    fig.update_layout(
        title=f"<b>{code} {name}</b> — {sig_type} {label}",
        height=500,
        xaxis_rangeslider_visible=False,
        showlegend=False,
        margin=dict(l=0, r=0, t=40, b=0),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )
    fig.update_xaxes(title="", row=2, col=1)
    fig.update_yaxes(title="价格", row=1, col=1)
    fig.update_yaxes(title="量", row=2, col=1)

    return fig


def generate_ai_analysis(signal, factors, sub_scores, gp, row):
    """Generate natural-language AI analysis from structured signal data."""
    if not isinstance(signal, dict) or signal.get("type") == "NONE":
        return {"core": "未检测到有效缠论信号。", "position": "", "risk": ""}

    sig_type = signal.get("type", "")
    conf = signal.get("confidence", 0)
    reason = signal.get("reason", "")
    entry_zone = signal.get("entry_zone", [])
    pv = signal.get("pivot_ref", {})

    # Signal naming
    name_map = {"BP1": "第一类买点（中枢下方+底背驰）", "BP2": "第二类买点（回踩中枢支撑）",
                "BP3": "第三类买点（放量突破中枢上沿）", "BP3_LATE": "BP3延伸（已远离中枢）"}
    sig_name = name_map.get(sig_type, sig_type)

    # Confidence stars
    conf_stars = "★★★★★" if conf > 0.9 else "★★★★☆" if conf > 0.7 else "★★★☆☆" if conf > 0.5 else "★★☆☆☆"

    # Trend
    sq = factors.get("structure_quality", 50) if isinstance(factors, dict) else 50
    if sq >= 75: trend = "中枢结构清晰，多头占优，趋势向上"
    elif sq >= 55: trend = "中枢结构可识别，方向偏多，关注确认信号"
    else: trend = "中枢结构较弱，建议等待更明确信号"

    # Core logic
    close = row.get("close", 0)
    chg = row.get("change_pct", 0)
    core_parts = [reason]
    if isinstance(entry_zone, list) and len(entry_zone) >= 2:
        if entry_zone[0] <= close <= entry_zone[1]:
            core_parts.append(f"当前价 {close:.2f} 处于合理入场区间内。")
        elif close < entry_zone[0]:
            core_parts.append(f"当前价 {close:.2f} 低于入场区间，可等待反弹确认。")
        else:
            core_parts.append(f"当前价 {close:.2f} 高于入场区间，建议等待回调。")

    # Position advice
    score = row.get("score", 0)
    if score >= 70: pos = "30%-50%"
    elif score >= 50: pos = "20%-30%"
    else: pos = "10%-20% 试探仓位"

    # Targets
    target_info = ""
    if isinstance(gp, dict):
        upper = gp.get("upper", 0)
        lower = gp.get("lower", 0)
        if upper > close:
            pct = (upper - close) / close * 100
            target_info = f"第一目标: {upper:.2f} (+{pct:.1f}%)"

    # Risk
    risk_parts = []
    if pv:
        zd = pv.get("zd", 0)
        if zd > 0:
            risk_parts.append(f"⚠️ 若放量跌破 {zd:.2f}（中枢下轨），信号失效，应止损")
    risk_parts.append("⚠️ 关注大盘情绪，系统性风险可能拖累个股表现")
    risk_parts.append("⚠️ 网格交易需确保日内振幅≥2%方可做T")

    return {
        "sig_name": sig_name,
        "conf_stars": conf_stars,
        "trend": trend,
        "core": " ".join(core_parts),
        "position": pos,
        "entry_zone_str": f"{entry_zone[0]:.2f} - {entry_zone[1]:.2f}" if isinstance(entry_zone, list) and len(entry_zone) >= 2 else "—",
        "stop_loss": f"{gp.get('lower', 0):.2f}" if isinstance(gp, dict) else "—",
        "target_info": target_info,
        "risk": risk_parts,
    }


# ── Sidebar ───────────────────────────────────────
st.sidebar.header("筛选参数")
col1, col2 = st.sidebar.columns(2)
with col1:
    top_k = st.slider("信号数量", 10, 50, 20, 5)
    min_score = st.slider("最低评分", 20, 60, 35, 5)
with col2:
    max_price = st.number_input("最高股价", 2.0, 500.0, 200.0, 10.0)
    min_price = st.number_input("最低股价", 1.0, 50.0, 2.0, 1.0)

st.sidebar.divider()
st.sidebar.caption("评分权重（合计须=1.0）")
w_chan = st.sidebar.slider("缠论信号", 0.0, 0.6, 0.4, 0.05)
w_grid = st.sidebar.slider("网格适配", 0.0, 0.5, 0.3, 0.05)
w_mom = st.sidebar.slider("量价动量", 0.0, 0.4, 0.2, 0.05)
w_risk = round(1.0 - w_chan - w_grid - w_mom, 2)
st.sidebar.caption(f"风控: {w_risk}  {'⚠️ 须≥0' if w_risk < 0 else ''}")

scan_btn = st.sidebar.button("🔍 运行扫描", type="primary", use_container_width=True)

auto_refresh = st.sidebar.checkbox("🔄 自动刷新 (5分钟)", value=False)
feishu_push = st.sidebar.checkbox("📤 推送到飞书", value=True)
if auto_refresh:
    from streamlit_autorefresh import st_autorefresh
    st_autorefresh(interval=300_000, key="screener_autorefresh")

# ── Run ──────────────────────────────────────────
if scan_btn:
    if w_risk < 0:
        st.error("权重之和须 ≤ 1.0")
    else:
        with st.spinner("正在扫描全市场..."):
            from quant.qmt_reader import fetch_all_kline, get_stock_list

            data = fetch_all_kline()
            stock_list = get_stock_list()

            config = ScreenConfig(top_k=top_k, min_score=min_score,
                                  max_price=max_price, min_price=min_price)
            config.score.w_chan = w_chan
            config.score.w_grid = w_grid
            config.score.w_momentum = w_mom
            config.score.w_risk = w_risk

            result = screen(data, stock_list, config, verbose=False)
            st.session_state["scan_result"] = result
            st.session_state["scan_data"] = data
            st.success(f"扫描 {result['total_screened']} 只 → {result['candidates']} 个候选")

            # Push to Feishu
            if feishu_push and result.get("top_picks"):
                from quant.notify import send_screener_report
                ok = send_screener_report(result, "缠论+网格筛选器")
                if ok:
                    st.toast("📤 已推送到飞书", icon="✅")
                else:
                    st.toast("飞书推送失败", icon="⚠️")

elif "scan_result" not in st.session_state:
    last = load_last_scan()
    if last:
        st.session_state["scan_result"] = last
        st.info(f"显示上次扫描: {last['timestamp']}")
    else:
        st.info("调整参数后点击 **🔍 运行扫描**")
        st.stop()

result = st.session_state.get("scan_result", {})
picks_df = pd.DataFrame(result.get("top_picks", []))
full_data = st.session_state.get("scan_data", {})

if picks_df.empty:
    st.warning("无信号。降低最低评分或扩大范围。")
    st.stop()

# ── Tabs ──────────────────────────────────────────
tab1, tab2, tab3, tab4 = st.tabs(["📊 信号面板", "📐 K线+AI分析", "🏗️ 通道结构", "📤 QMT导出"])

# ═══════════════════════════════════════════════════
# TAB 1: Signal Panel
# ═══════════════════════════════════════════════════
with tab1:
    # ── Header: time + source ──
    hcol1, hcol2, hcol3 = st.columns([3, 1, 1])
    with hcol1:
        st.caption(f"🕐 扫描时间: **{result.get('timestamp', '—')}**  |  数据源: baostock  |  股票池: {result.get('total_screened', 0)} 只")
    with hcol2:
        st.metric("信号数", result.get("candidates", 0))
    with hcol3:
        st.metric("均分", f"{picks_df['score'].mean():.0f}")

    st.divider()

    # ── Signal cards: one card per pick ──
    signal_order = {"BP3": 0, "BP3_LATE": 1, "BP2": 2, "BP1": 3, "NONE": 99}
    signal_label = {"BP3": "三买·突破", "BP2": "二买·回踩", "BP1": "一买·背驰", "BP3_LATE": "三买·延伸", "NONE": "无信号"}
    signal_color = {"BP3": "#ef4444", "BP2": "#3b82f6", "BP1": "#22c55e", "BP3_LATE": "#f59e0b", "NONE": "#9ca3af"}

    for _, row in picks_df.iterrows():
        sig = row.get("chan_signal", {}) if isinstance(row.get("chan_signal"), dict) else {}
        gp = row.get("grid_params", {}) if isinstance(row.get("grid_params"), dict) else {}
        ss = row.get("sub_scores", {}) if isinstance(row.get("sub_scores"), dict) else {}

        sig_type = sig.get("type", "NONE")
        conf = sig.get("confidence", 0)
        entry = sig.get("entry_zone", [])
        pv = sig.get("pivot_ref", {})
        score = row["score"]

        # Position suggestion
        if score >= 70: pos, pos_color = "30%-50%", "#10b981"
        elif score >= 55: pos, pos_color = "20%-30%", "#f59e0b"
        elif score >= 35: pos, pos_color = "10%-20%", "#3b82f6"
        else: pos, pos_color = "观望", "#9ca3af"

        # Stop loss & target from grid_params
        stop_loss = gp.get("lower", 0)
        target = gp.get("upper", 0)
        stop_ref = gp.get("stop_ref", 0)

        sl_color = signal_color.get(sig_type, "#6366f1")

        with st.container():
            cols = st.columns([0.8, 2, 0.8, 0.9, 0.9, 0.7, 0.9, 1.0, 0.8], gap="small")

            # Code + name (hover for full name)
            with cols[0]:
                name_str = str(row.get("name", ""))
                display_name = name_str[:6] + "…" if len(name_str) > 6 else name_str
                st.markdown(f"**{row['code']}**")
                st.caption(display_name, help=name_str)  # tooltip shows full name

            # Signal type + confidence
            with cols[1]:
                st.markdown(f"<span style='color:{sl_color};font-weight:bold;font-size:15px'>"
                            f"{signal_label.get(sig_type, sig_type)}</span> "
                            f"<small>{conf:.0%}</small>",
                            unsafe_allow_html=True)

            # Score
            with cols[2]:
                sc_color = _score_color(score)
                st.markdown(f"<span style='font-size:20px;font-weight:bold;color:{sc_color}'>{int(score)}</span>"
                            f"<small style='color:#999'>分</small>", unsafe_allow_html=True)

            # Price + change
            with cols[3]:
                chg = row.get("change_pct", 0)
                chg_color = "#ef4444" if chg > 0 else "#22c55e" if chg < 0 else "#999"
                st.markdown(f"¥{row['close']:.2f}")
                st.caption(f"<span style='color:{chg_color}'>{chg:+.1f}%</span>",
                           unsafe_allow_html=True)

            # Entry zone
            with cols[4]:
                if isinstance(entry, list) and len(entry) >= 2:
                    st.markdown(f"<small>入场</small><br>{entry[0]:.2f}-{entry[1]:.2f}",
                                unsafe_allow_html=True)
                else:
                    st.markdown("—")

            # Stop loss
            with cols[5]:
                if stop_loss > 0:
                    st.markdown(f"<small style='color:#ef4444'>止损</small><br>"
                                f"<span style='color:#ef4444;font-weight:bold'>{stop_loss:.2f}</span>",
                                unsafe_allow_html=True)
                    if stop_ref > 0:
                        st.caption(f"基准 {stop_ref:.2f}")
                else:
                    st.markdown("—")

            # Target
            with cols[6]:
                if target > 0:
                    pct = (target - row['close']) / row['close'] * 100
                    st.markdown(f"<small style='color:#10b981'>目标</small><br>"
                                f"<span style='color:#10b981;font-weight:bold'>{target:.2f}</span>",
                                unsafe_allow_html=True)
                    st.caption(f"+{pct:.1f}%")
                else:
                    st.markdown("—")

            # Position
            with cols[7]:
                st.markdown(f"<small>建议仓位</small><br>"
                            f"<span style='font-size:16px;font-weight:bold;color:{pos_color}'>{pos}</span>",
                            unsafe_allow_html=True)

            # Quick actions
            with cols[8]:
                btn_key = f"detail_{row['code']}"
                if st.button("📐 查看详情", key=btn_key, use_container_width=True):
                    # Find index and switch to tab2
                    idx = picks_df[picks_df["code"] == row["code"]].index[0]
                    st.session_state["detail_idx"] = idx
                    st.rerun()

                # Mini scores inline
                with st.container():
                    c_text = f"C{int(ss.get('chan', 0))}" if ss.get("chan") else "—"
                    g_text = f"G{int(ss.get('grid', 0))}" if ss.get("grid") else "—"
                    m_text = f"M{int(ss.get('momentum', 0))}" if ss.get('momentum') else "—"
                    st.caption(f"{c_text} {g_text} {m_text}")

            st.markdown("<hr style='margin:4px 0;border-color:#f0f0f0'>", unsafe_allow_html=True)

    # ── Bottom: stats ──
    st.divider()
    col_a, col_b, col_c = st.columns(3)
    with col_a:
        sig_counts = {}
        for _, r in picks_df.iterrows():
            s = r.get("chan_signal", {})
            t = s.get("type", "NONE") if isinstance(s, dict) else "NONE"
            sig_counts[signal_label.get(t, t)] = sig_counts.get(signal_label.get(t, t), 0) + 1
        if sig_counts:
            fig = px.pie(names=list(sig_counts.keys()), values=list(sig_counts.values()),
                         title="信号分布", hole=0.4)
            fig.update_layout(height=260, margin=dict(l=20, r=20, t=40, b=20))
            st.plotly_chart(fig, use_container_width=True)
    with col_b:
        scores_list = [r["score"] for _, r in picks_df.iterrows()]
        fig = px.histogram(x=scores_list, nbins=15, title="评分分布",
                           labels={"x": "评分"})
        fig.update_layout(height=260, margin=dict(l=20, r=20, t=40, b=20))
        st.plotly_chart(fig, use_container_width=True)
    with col_c:
        # Risk/Reward scatter
        rr_data = []
        for _, r in picks_df.iterrows():
            gp = r.get("grid_params", {}) if isinstance(r.get("grid_params"), dict) else {}
            stop = gp.get("lower", 0)
            target = gp.get("upper", 0)
            if stop > 0 and r["close"] > stop:
                risk = (r["close"] - stop) / r["close"] * 100
                reward = (target - r["close"]) / r["close"] * 100 if target > r["close"] else 0
                rr = reward / risk if risk > 0 else 0
                rr_data.append({"代码": r["code"], "风险%": risk, "收益%": reward, "R:R": rr})
        if rr_data:
            rr_df = pd.DataFrame(rr_data)
            fig = px.scatter(rr_df, x="风险%", y="收益%", text="代码",
                             title="风险 vs 收益", labels={"风险%": "下行风险 %", "收益%": "上行空间 %"})
            x_max = max(rr_df["风险%"].max() * 1.3, 5)
            y_max = max(rr_df["收益%"].max() * 1.3, 5)
            fig.update_xaxes(range=[0, x_max])
            fig.update_yaxes(range=[0, y_max])
            # Diagonal: reward = risk → fair line
            diag_max = min(x_max, y_max)
            fig.add_trace(go.Scatter(x=[0, diag_max], y=[0, diag_max],
                                     mode="lines", line=dict(color="gray", dash="dash"),
                                     name="1:1线", showlegend=False))
            fig.update_layout(height=280, margin=dict(l=20, r=20, t=40, b=20))
            fig.update_traces(textposition="top center", selector=dict(mode="markers+text"))
            st.plotly_chart(fig, use_container_width=True)

# ═══════════════════════════════════════════════════
# TAB 2: K-line + AI Analysis (核心升级)
# ═══════════════════════════════════════════════════
with tab2:
    st.subheader("📐 K线可视化 + AI综合分析")

    selected_idx = st.selectbox(
        "选择标的查看详情", range(len(picks_df)),
        format_func=lambda i: f"{picks_df.iloc[i]['code']} {picks_df.iloc[i]['name']} — "
                              f"{picks_df.iloc[i].get('chan_signal', {}).get('type', '—') if isinstance(picks_df.iloc[i].get('chan_signal'), dict) else '—'}"
    )

    row = picks_df.iloc[selected_idx]
    code = row["code"]
    signal = row.get("chan_signal", {})
    factors = row.get("factors", {})
    gp = row.get("grid_params", {})
    sub_scores = row.get("sub_scores", {})

    df_stock = full_data.get(code)
    if df_stock is not None:
        # ── K-line + AI side-by-side ──
        left, right = st.columns([6, 4])

        with left:
            fig = make_annotated_kline(df_stock, signal, factors, gp, sub_scores, code, row["name"])
            st.plotly_chart(fig, use_container_width=True)

        with right:
            ai = generate_ai_analysis(signal, factors, sub_scores, gp, row)

            st.markdown(f"""
            <div style="background:linear-gradient(135deg,#f8f9fa,#ffffff);border-radius:12px;padding:16px;
                        border-left:4px solid #6366f1;margin-bottom:12px">
            <h3 style="margin:0 0 8px 0;color:#1a1a2e">🧠 AI综合分析</h3>
            <p><b>信号类型：</b>{ai['sig_name']}</p>
            <p><b>置信度：</b><span style="color:#6366f1;font-size:18px">{ai['conf_stars']}</span> ({signal.get('confidence', 0):.0%})</p>
            <p><b>趋势判断：</b>{ai['trend']}</p>
            </div>
            """, unsafe_allow_html=True)

            st.markdown(f"""
            <div style="background:#f0fdf4;border-radius:12px;padding:16px;border-left:4px solid #10b981;margin-bottom:12px">
            <h4 style="margin:0 0 8px 0;color:#166534">📝 核心逻辑</h4>
            <p style="line-height:1.7">{ai['core']}</p>
            </div>
            """, unsafe_allow_html=True)

            st.markdown(f"""
            <div style="background:#eff6ff;border-radius:12px;padding:16px;border-left:4px solid #3b82f6;margin-bottom:12px">
            <h4 style="margin:0 0 8px 0;color:#1e40af">🎯 操作建议</h4>
            <table style="width:100%;border-collapse:collapse">
            <tr><td style="padding:4px 0">✅ 建议仓位</td><td style="font-weight:bold;color:#10b981">{ai['position']}</td></tr>
            <tr><td style="padding:4px 0">✅ 入场区间</td><td style="font-weight:bold">{ai['entry_zone_str']}</td></tr>
            <tr><td style="padding:4px 0">✅ 止损位</td><td style="font-weight:bold;color:#ef4444">{ai['stop_loss']}</td></tr>
            <tr><td style="padding:4px 0">✅ {ai['target_info']}</td></tr>
            </table>
            </div>
            """, unsafe_allow_html=True)

            risk_html = "<br>".join(ai["risk"])
            st.markdown(f"""
            <div style="background:#fef2f2;border-radius:12px;padding:16px;border-left:4px solid #ef4444;margin-bottom:12px">
            <h4 style="margin:0 0 8px 0;color:#991b1b">⚠️ 风险提示</h4>
            <p style="line-height:1.7;font-size:13px">{risk_html}</p>
            </div>
            """, unsafe_allow_html=True)

        # ── Scoring Cards (below K-line + AI) ──
        st.divider()
        st.subheader("📊 多维度评分卡")

        sc_cols = st.columns(4)
        scores_map = {
            "🔬 技术面": factors.get("structure_quality", 50) if isinstance(factors, dict) else 50,
            "💰 资金面": int(min(100, (factors.get("volume_intensity", 1) if isinstance(factors, dict) else 1) * 35)),
            "📡 情绪面": 68,  # placeholder until QMT
            "⭐ 综合": int(row["score"]),
        }

        for i, (label, sval) in enumerate(scores_map.items()):
            with sc_cols[i]:
                color = _score_color(sval)
                st.markdown(f"""
                <div style="text-align:center;padding:16px;border-radius:12px;background:white;
                            border:2px solid {color};margin:4px">
                <div style="font-size:13px;color:#666;margin-bottom:4px">{label}</div>
                <div style="font-size:28px;font-weight:bold;color:{color}">{sval}<span style="font-size:14px">分</span></div>
                <div style="font-size:16px;color:{color}">{_star_str(sval)}</div>
                </div>
                """, unsafe_allow_html=True)

        # ── Factor Panel ──
        st.divider()
        st.subheader("🔬 量化因子面板")

        factor_items = [
            ("结构质量", factors.get("structure_quality", 0) if isinstance(factors, dict) else 0,
             "中枢清晰度+笔规范性+背驰明确度+级别一致性", 100),
            ("波动率适配", factors.get("volatility_score", 0) if isinstance(factors, dict) else 0,
             "ATR在网格舒适区(2%-6%)", 100),
            ("量能强度", int(min(100, (factors.get("volume_intensity", 1) if isinstance(factors, dict) else 1) * 40)),
             f"{factors.get('volume_intensity', '?' )}x 20日均量" if isinstance(factors, dict) else "", 100),
            ("5日动量", int(min(100, max(0, (factors.get("momentum_5d", 0) if isinstance(factors, dict) else 0) + 50))),
             f"{factors.get('momentum_5d', '?') }%" if isinstance(factors, dict) else "", 100),
        ]

        fcols = st.columns(len(factor_items))
        for i, (fname, fval, fdesc, fmax) in enumerate(factor_items):
            with fcols[i]:
                color = _score_color(fval)
                st.markdown(f"""
                <div style="text-align:center;padding:12px;border-radius:10px;background:white;
                            border:1px solid #e5e7eb;margin:4px">
                <div style="font-size:13px;font-weight:600;margin-bottom:4px">{fname}</div>
                <div style="font-size:22px;font-weight:bold;color:{color}">{fval}<span style="font-size:11px;color:#999">
                    {f'/ {fmax}' if fmax != 100 else ''}</span></div>
                <div style="font-size:14px;color:{color}">{_star_str(fval, fmax)}</div>
                <div style="font-size:10px;color:#999;margin-top:4px">{fdesc}</div>
                </div>
                """, unsafe_allow_html=True)

# ═══════════════════════════════════════════════════
# TAB 3: Chan Structure
# ═══════════════════════════════════════════════════
with tab3:
    st.subheader("🏗️ 通道结构全景")

    for _, row in picks_df.head(10).iterrows():
        signal = row.get("chan_signal", {})
        if not isinstance(signal, dict) or signal.get("type") == "NONE":
            continue

        df_s = full_data.get(row["code"])
        if df_s is None:
            continue

        with st.expander(f"{row['code']} {row['name']} — {signal.get('type','')} "
                         f"(置信 {signal.get('confidence',0):.0%})"):
            # Full K-line with extended history
            chart_df = df_s.tail(200).reset_index(drop=True)

            fig = make_subplots(rows=2, cols=1, shared_xaxes=True,
                                row_heights=[0.7, 0.3], vertical_spacing=0.04)

            fig.add_trace(go.Candlestick(
                x=chart_df.index, open=chart_df["open"], high=chart_df["high"],
                low=chart_df["low"], close=chart_df["close"],
                name="K线", increasing_line_color="#ef4444", decreasing_line_color="#22c55e",
            ), row=1, col=1)

            # Pivot zone
            pv = signal.get("pivot_ref", {})
            if pv:
                zg, zd = pv.get("zg"), pv.get("zd")
                if zg and zd:
                    fig.add_hrect(y0=zd, y1=zg, fillcolor="#6366f1", opacity=0.15,
                                  line_width=0, row=1, col=1)

            # Entry + stop
            gp = row.get("grid_params", {})
            if isinstance(gp, dict):
                fig.add_hline(y=gp.get("lower", 0), line_dash="dot",
                              line_color="#ef4444", line_width=1, row=1, col=1)
                fig.add_hline(y=gp.get("upper", 0), line_dash="dot",
                              line_color="#10b981", line_width=1, row=1, col=1)

            # Volume
            colors_v = ["#ef4444" if chart_df["close"].iloc[i] >= chart_df["open"].iloc[i]
                        else "#22c55e" for i in range(len(chart_df))]
            fig.add_trace(go.Bar(x=chart_df.index, y=chart_df["volume"],
                                 marker_color=colors_v, opacity=0.6, showlegend=False),
                          row=2, col=1)

            fig.update_layout(height=450, xaxis_rangeslider_visible=False,
                              showlegend=False, margin=dict(l=0, r=0, t=0, b=0))
            st.plotly_chart(fig, use_container_width=True)

            # Pivot table
            if pv:
                st.markdown(f"""
                | 级别 | 上轨(ZG) | 下轨(ZD) | 宽度 | 状态 |
                |------|---------|---------|------|------|
                | 日线 | {pv.get('zg', '—'):.2f} | {pv.get('zd', '—'):.2f} | {pv.get('width', 0)*100:.1f}% | 活跃中 |
                """)

# ═══════════════════════════════════════════════════
# TAB 4: QMT Export
# ═══════════════════════════════════════════════════
with tab4:
    st.subheader("📤 QMT策略导出")

    # Export confirmation panel
    for _, row in picks_df.head(5).iterrows():
        sig = row.get("chan_signal", {})
        gp = row.get("grid_params", {})

        with st.expander(f"📋 {row['code']} {row['name']} — 策略参数确认"):
            c1, c2 = st.columns(2)
            with c1:
                st.markdown(f"""
                **标的信息**
                - 代码: {row['code']}
                - 名称: {row['name']}
                - 最新价: {row['close']:.2f}
                - 信号: {sig.get('type', '—') if isinstance(sig, dict) else '—'}
                """)
            with c2:
                st.markdown(f"""
                **策略参数**
                - 入场区间: {sig.get('entry_zone', ['—','—'])[0] if isinstance(sig, dict) else '—'} - {sig.get('entry_zone', ['—','—'])[1] if isinstance(sig, dict) and len(sig.get('entry_zone',[])) >= 2 else '—'}
                - 止损价: {gp.get('lower', '—') if isinstance(gp, dict) else '—'}
                - 目标价: {gp.get('upper', '—') if isinstance(gp, dict) else '—'}
                - 建议仓位: {'30%-50%' if row['score'] >= 70 else '20%-30%' if row['score'] >= 50 else '10%-20%'}
                """)

    st.divider()
    st.subheader("批量导出")

    qmt_data = {"timestamp": result["timestamp"], "top_picks": result["top_picks"],
                "meta": result["meta"]}

    col_a, col_b = st.columns(2)
    with col_a:
        json_str = json.dumps(qmt_data, ensure_ascii=False, indent=2, default=str)
        st.download_button("📥 导出 QMT JSON", json_str,
                           f"qmt_scan_{result['timestamp'][:10]}.json", "application/json")
    with col_b:
        csv_rows = []
        for p in picks_df.to_dict("records"):
            gp = p.get("grid_params", {})
            sig = p.get("chan_signal", {})
            csv_rows.append({
                "code": p["code"], "name": p["name"], "score": p["score"],
                "signal": sig.get("type", "") if isinstance(sig, dict) else "",
                "entry_low": sig.get("entry_zone", ["", ""])[0] if isinstance(sig, dict) and sig.get("entry_zone") else "",
                "entry_high": sig.get("entry_zone", ["", ""])[1] if isinstance(sig, dict) and len(sig.get("entry_zone", [])) >= 2 else "",
                "stop_loss": gp.get("lower", "") if isinstance(gp, dict) else "",
                "target": gp.get("upper", "") if isinstance(gp, dict) else "",
                "grid_interval": gp.get("interval", "") if isinstance(gp, dict) else "",
            })
        st.download_button("📥 导出 CSV", pd.DataFrame(csv_rows).to_csv(index=False),
                           f"grid_orders_{result['timestamp'][:10]}.csv", "text/csv")

    st.caption("""
    **导入说明**: JSON 用于 QMT 程序化策略设置，CSV 用于手动网格委托。
    导出前请确认: 止损价、目标价、仓位比例已在策略参数确认面板中检查。
    """)

st.sidebar.divider()
st.sidebar.caption(f"模型: chan-v2 · 数据: baostock")
if result.get("timestamp"):
    st.sidebar.caption(f"扫描时间: {result['timestamp']}")
