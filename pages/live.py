"""TERMINAL v3 — async scan + templates + risk control + logging + auto-refresh."""
import sys
sys.path.insert(0, ".")

import streamlit as st
import pandas as pd
from datetime import datetime
from streamlit_autorefresh import st_autorefresh

# Auto-refresh every 30s (won't block — only re-renders when idle)
st_autorefresh(interval=30000, key="terminal_refresh")

st.set_page_config(page_title="TERMINAL", page_icon="▊", layout="wide")

# ── CSS ──────────────────────────────────────────
st.markdown("""<style>
    .stApp { background: #0a0a0f; }
    .stButton > button { background: #1a1a2e; color: #00ff88; border: 1px solid #00ff8840; font-family: monospace; font-size: 11px; border-radius: 3px; }
    .stButton > button:hover { background: #00ff8820; border-color: #00ff88; }
    div[data-testid="stDataFrame"] { font-size: 10px; }
    hr { border-color: #1e1e2e; margin: 4px 0; }
    .status-dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 4px; }
    .dot-green { background: #00ff88; }
    .dot-red { background: #ff4444; }
    .dot-yellow { background: #f59e0b; }
    section[data-testid="stSidebar"] { background: #0d0d14; }
    section[data-testid="stSidebar"] .stMarkdown { font-size: 11px; }
</style>""", unsafe_allow_html=True)

# ── Cached queries ───────────────────────────────
@st.cache_data(ttl=30, show_spinner=False)
def _fast_bre():
    from quant.rt_data import get_market_breadth
    return get_market_breadth()

@st.cache_data(ttl=15, show_spinner=False)
def _fast_asset():
    from quant.xt_executor import get_asset
    return get_asset()

@st.cache_data(ttl=15, show_spinner=False)
def _fast_pos():
    from quant.xt_executor import get_positions
    return get_positions()

# ── Global state ─────────────────────────────────
if "risk_mode" not in st.session_state:
    st.session_state["risk_mode"] = "readonly"  # readonly | trading
if "term_scan_done" not in st.session_state:
    st.session_state["term_scan_done"] = False

# ── SIDEBAR: Controls ────────────────────────────
with st.sidebar:
    st.markdown("**TERMINAL CTL**")

    # Risk mode toggle
    rm = st.radio("风控模式", ["readonly", "trading"], index=0,
                  format_func=lambda x: "🔒 只读" if x == "readonly" else "🔓 交易",
                  horizontal=True)
    st.session_state["risk_mode"] = rm

    st.divider()
    st.markdown("**策略模板**")
    from quant.strategy_templates import get_all_templates
    templates = get_all_templates()
    tpl_names = [t["name"] for t in templates]
    selected_tpl = st.selectbox("选择模板", tpl_names)

    if selected_tpl:
        tpl = next(t for t in templates if t["name"] == selected_tpl)
        st.caption(tpl["description"])

        # Param inputs
        tpl_params = {}
        for p in tpl["params"]:
            if p["type"] == "float":
                tpl_params[p["name"]] = st.number_input(
                    p["label"], value=float(p["default"]),
                    min_value=float(p["min"] or 0), step=float(p["step"] or 0.01), key=f"tp_{p['name']}")
            elif p["type"] == "int":
                tpl_params[p["name"]] = st.number_input(
                    p["label"], value=int(p["default"]),
                    min_value=int(p["min"] or 1), step=int(p["step"] or 1), key=f"tp_{p['name']}")
            elif p["type"] == "str":
                tpl_params[p["name"]] = st.text_area(p["label"], value=str(p["default"]), key=f"tp_{p['name']}")
            st.caption(p.get("description", ""))

        if st.button("生成策略代码", use_container_width=True):
            from quant.strategy_templates import generate_code
            code = generate_code(tpl["id"], tpl_params)
            st.session_state["gen_code"] = code
            st.success("代码已生成")

        if "gen_code" in st.session_state:
            with st.expander("生成的代码"):
                st.code(st.session_state["gen_code"], language="python")

    st.divider()
    st.markdown("**日志**")
    if st.button("刷新日志", use_container_width=True):
        from quant.logger import get_recent_logs
        st.session_state["recent_logs"] = get_recent_logs("system", 20)

    logs = st.session_state.get("recent_logs", [])
    if logs:
        for l in logs[-8:]:
            st.caption(l[:100])
    else:
        st.caption("--")

# ═══════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════

# ── Status Bar ───────────────────────────────────
now = datetime.now()

# Check QMT connections
from quant.cache_manager import cache
qmt_data_ok = False
qmt_trade_ok = False
try:
    from xtquant import xtdata
    xtdata.connect()
    qmt_data_ok = True
except: pass
try:
    from quant.xt_executor import get_asset
    a = _fast_asset()
    qmt_trade_ok = a is not None
except: pass

s1, s2, s3, s4, s5, s6, s7 = st.columns([0.5, 0.5, 0.5, 2, 1.5, 1, 1])
s1.markdown(f"<span class='status-dot {'dot-green' if qmt_data_ok else 'dot-red'}'></span>",
            unsafe_allow_html=True)
s1.caption("DATA")
s2.markdown(f"<span class='status-dot {'dot-green' if qmt_trade_ok else 'dot-yellow'}'></span>",
            unsafe_allow_html=True)
s2.caption("TRADE")
mode_icon = "🔒" if st.session_state["risk_mode"] == "readonly" else "🔓"
s3.caption(f"{mode_icon} {st.session_state['risk_mode'].upper()}")

bre = _fast_bre()
if bre:
    s4.caption(f"UP {bre.get('up',0)} DN {bre.get('down',0)} L+ {bre.get('limit_up',0)} L- {bre.get('limit_down',0)} LB{bre.get('lianban_height',0)}")

asset = _fast_asset()
if asset:
    s5.caption(f"¥{asset['total_asset']:,.0f}")
    s6.caption(f"CASH ¥{asset['cash']:,.0f}")

cache_stats = cache.stats()
s7.caption(f"CACHE {sum(cache_stats.values())}")

st.divider()

# ── Three Panel Layout ────────────────────────────
left, mid, right = st.columns([1.5, 3, 2])

# ── LEFT: Watchlist ──────────────────────────────
with left:
    st.caption("WATCHLIST")

    scan_result = st.session_state.get("scan_result", {})
    wl_codes = [p["code"] for p in scan_result.get("top_picks", [])[:10]] if scan_result else []

    if wl_codes:
        from quant.rt_data import get_stock_snapshot
        snap = get_stock_snapshot(wl_codes)
        if not snap.empty:
            for _, s in snap.iterrows():
                chg = s["chg_pct"]
                c = "#f44" if chg > 0 else "#0f8" if chg < 0 else "#888"
                st.markdown(f"<span style='font-family:monospace;font-size:11px'>"
                            f"{s['code']}</span> "
                            f"<span style='font-family:monospace;font-size:11px;color:{c}'>"
                            f"{s['price']:.2f} {chg:+.2f}%</span>", unsafe_allow_html=True)
    else:
        st.caption("scan first >")

    st.divider()
    st.caption("POSITIONS")
    pos = _fast_pos()
    if pos:
        for p in pos:
            pnl = p["profit_pct"]
            c = "#f44" if pnl > 0 else "#0f8" if pnl < 0 else "#888"
            st.markdown(f"<span style='font-family:monospace;font-size:10px'>"
                        f"{p['code']} {p['volume']}sh "
                        f"<span style='color:{c}'>{pnl:+.1f}%</span></span>", unsafe_allow_html=True)
    else:
        st.caption("--")

# ── MID: Signal Feed ─────────────────────────────
with mid:
    st.caption("SIGNAL FEED")

    if st.button("RUN ASYNC SCAN", key="ascan", use_container_width=True):
        with st.spinner("scanning (non-blocking)..."):
            from quant.qmt_reader import fetch_all_kline
            from quant.cache_manager import cache

            # Use cached kline
            data = cache.get("kline", "all")
            if data is None:
                data = fetch_all_kline()
                cache.set("kline", "all", data)

            from quant.limit_up_tracker import scan_lianban_pool, TrackerConfig
            from quant.retreat_line import scan_retreat_signals, RetreatConfig
            pool = scan_lianban_pool(data, TrackerConfig(min_lianban=2, max_pullback_days=30))
            retreat = scan_retreat_signals(pool, data, RetreatConfig(), min_signal="STANDARD")
            st.session_state["t_ret"] = retreat

            from quant.main_wave import scan_wave_candidates
            st.session_state["t_wave"] = scan_wave_candidates(data, top_k=15, min_score=40,
                                                               status_filter=["ACTIVE","WATCH","PULLBACK"])

            from quant.screener import screen, ScreenConfig
            scr = screen(data, None, ScreenConfig(top_k=15, min_score=30), verbose=False)
            st.session_state["t_chan"] = scr.get("top_picks", [])
            st.session_state["scan_result"] = scr
            st.session_state["term_scan_done"] = True

        from quant.logger import log_signal
        log_signal("terminal", "scan", "done", 0)

    if st.session_state["term_scan_done"]:
        tabs = st.tabs(["RETREAT", "WAVE", "CHAN", "ULTRA"])

        with tabs[0]:
            retreat = st.session_state.get("t_ret", pd.DataFrame())
            if isinstance(retreat, pd.DataFrame) and not retreat.empty:
                for _, r in retreat.head(10).iterrows():
                    ez = r.get("entry_zone", [0,0])
                    ez_s = f"{ez[0]:.2f}-{ez[1]:.2f}" if isinstance(ez, (list,tuple)) and len(ez) >= 2 else "?"
                    st.markdown(f"<span style='font-family:monospace;font-size:11px'>"
                                f"<b>{r['code']}</b> {str(r.get('name',''))[:6]} "
                                f"RR 1:{r.get('rr_ratio',0):.1f} ENT {ez_s}</span>",
                                unsafe_allow_html=True)
            else:
                st.caption("--")

        with tabs[1]:
            for s in st.session_state.get("t_wave", [])[:10]:
                sm, ex = s.get("summary",{}), s.get("exit_strategy",{})
                st.markdown(f"<span style='font-family:monospace;font-size:11px'>"
                            f"<b>{s['code']}</b> {str(s.get('name',''))[:6]} "
                            f"{sm.get('stage','?')} SCR{sm.get('composite_score',0):.0f}</span>",
                            unsafe_allow_html=True)

        with tabs[2]:
            for p in st.session_state.get("t_chan", [])[:10]:
                cs = p.get("chan_signal",{})
                st.markdown(f"<span style='font-family:monospace;font-size:11px'>"
                            f"<b>{p['code']}</b> {str(p.get('name',''))[:6]} "
                            f"{cs.get('type','?') if isinstance(cs,dict) else '?'} SCR{p.get('score',0):.0f}</span>",
                            unsafe_allow_html=True)
        with tabs[3]:
            if refresh_btn or st.button("SCAN ULTRA", key="uscan", use_container_width=True):
                with st.spinner("scanning intraday..."):
                    from quant.ultra_short import scan_limit_up_board
                    board = scan_limit_up_board()
                    st.session_state["t_ultra"] = board

            ultra = st.session_state.get("t_ultra", pd.DataFrame())
            if isinstance(ultra, pd.DataFrame) and not ultra.empty:
                for _, r in ultra.head(15).iterrows():
                    q = r.get("quality", 0)
                    qc = "#0f8" if q >= 80 else "#f80" if q >= 60 else "#f44"
                    bt = f"{int(r.get('board_time',0))}min" if r.get("board_time", 0) > 0 else "..."
                    nm = str(r.get('name', ''))
                    st.markdown(f"<span style='font-family:monospace;font-size:11px'>"
                                f"<b>{r['code']}</b> {nm[:4]} {r['chg_pct']:+.1f}% {bt} "
                                f"<span style='color:{qc}'>Q{q}</span></span>",
                                unsafe_allow_html=True)
            else:
                st.caption("no intraday data --")
                st.caption("(trading hours only)")

    else:
        st.caption("click RUN ASYNC SCAN >")

# ── RIGHT: Alerts + Execute ──────────────────────
with right:
    st.caption("ALERTS")

    retreat = st.session_state.get("t_ret", pd.DataFrame())
    wl = []
    if isinstance(retreat, pd.DataFrame) and not retreat.empty:
        for _, r in retreat.head(8).iterrows():
            ez = r.get("entry_zone", [0,0])
            wl.append({"code": r.get("code",""), "name": r.get("name",""),
                       "entry_low": ez[0] if isinstance(ez,(list,tuple)) and len(ez)>=2 else 0,
                       "entry_high": ez[1] if isinstance(ez,(list,tuple)) and len(ez)>=2 else 0,
                       "stop_loss": r.get("stop_loss",0), "signal_type": "RT"})

    if wl:
        from quant.rt_data import check_entry_alerts
        alerts = check_entry_alerts(wl)
        for a in alerts[:8]:
            if a["status"] == "IN_ZONE":
                st.success(f"IN: {a['code']} @{a['price']:.2f}")
                trading = st.session_state["risk_mode"] == "trading"
                if trading:
                    if st.button(f"EXEC {a['code']}", key=f"ex_{a['code']}"):
                        from quant.xt_executor import place_signal_order
                        sig = {"code": a["code"], "close": a["price"],
                               "entry_zone": [a["entry_low"], a["entry_high"]],
                               "stop_loss": a["stop_loss"], "score": 70}
                        oid = place_signal_order(sig)
                        if oid:
                            from quant.logger import log_trade
                            log_trade("buy", a["code"], a["price"], 100, oid)
                            st.toast(f"OK id={oid}")
                else:
                    st.caption("[readonly mode]")
            elif a["distance_pct"] < 3:
                st.warning(f"{a['code']} {a['distance_pct']:.1f}% away")
    else:
        st.caption("--")

# ── Bottom ───────────────────────────────────────
st.divider()
st.caption(f"TERMINAL v3 | QMT {'ON' if qmt_data_ok else 'OFF'} | CACHE {sum(cache_stats.values())} | {now:%H:%M:%S}")

# ── AutoTrader Status ─────────────────────────────
st.divider()
st.subheader("🤖 AutoTrader 状态")

import json
from pathlib import Path
log_path = Path(r"d:\stock-monitor\logs\autotrader.jsonl")
if log_path.exists():
    lines = log_path.read_text(encoding="utf-8").strip().split("\n")[-30:]
    events = [json.loads(l) for l in lines if l.strip()]
    events.reverse()

    if events:
        # Stats
        today = datetime.now().strftime("%Y-%m-%d")
        today_buys = [e for e in events if e["type"] == "buy" and e["time"][:10] == today]
        today_sells = [e for e in events if e["type"] == "sell" and e["time"][:10] == today]

        c1, c2, c3 = st.columns(3)
        c1.metric("今日买入", len(today_buys))
        c2.metric("今日卖出", len(today_sells))
        c3.metric("最后活动", events[0]["time"][11:19] if events else "--")

        # Last 5 events
        for e in events[:5]:
            emoji = "🟢" if e["type"] == "buy" else "🔴" if e["type"] == "sell" else "⚪"
            st.caption(f"{emoji} {e['time']} | {e['type'].upper()} {e.get('code','')} "
                       f"{e.get('volume','')}sh @{e.get('price','')} [{e.get('strategy','')}]")
    else:
        st.caption("日志为空 — AutoTrader 等待开盘信号")
else:
    st.caption("AutoTrader 未启动或未产生日志 — 运行: python quant/auto_trader.py")
