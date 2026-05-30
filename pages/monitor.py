"""Live Strategy Monitor — running strategies, risk panel, real-time P&L."""
import sys
sys.path.insert(0, ".")

import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from datetime import datetime

st.set_page_config(page_title="Monitor", page_icon="📡", layout="wide")

st.title("📡 Live Strategy Monitor")
st.caption("实盘运行监控 · 持仓跟踪 · 风险仪表盘")

# ── Auto refresh ─────────────────────────────────
if st.button("🔄 刷新", use_container_width=False):
    st.rerun()

# ── Cached queries ───────────────────────────────
@st.cache_data(ttl=15, show_spinner=False)
def _get_monitor_data():
    from quant.xt_executor import get_asset, get_positions, get_orders, get_trades
    return {
        "asset": get_asset(),
        "positions": get_positions(),
        "orders": get_orders(),
        "trades": get_trades(),
    }

data = _get_monitor_data()

# ═══════════════════════════════════════════════════
# Row 1: Account Overview
# ═══════════════════════════════════════════════════
asset = data["asset"]
if asset:
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("总资产", f"¥{asset['total_asset']:,.0f}")
    c2.metric("可用资金", f"¥{asset['cash']:,.0f}")
    c3.metric("持仓市值", f"¥{asset['market_value']:,.0f}")

    # Position ratio
    pos_ratio = asset["market_value"] / asset["total_asset"] * 100 if asset["total_asset"] > 0 else 0
    c4.metric("仓位比例", f"{pos_ratio:.1f}%",
              "正常" if pos_ratio < 50 else "偏高" if pos_ratio < 80 else "⚠️重仓")

    positions = data["positions"]
    total_pnl = sum(p.get("profit_pct", 0) * p.get("market_value", 0) / 100 for p in positions) if positions else 0
    c5.metric("浮动盈亏", f"¥{total_pnl:+,.0f}",
              f"{total_pnl/asset['total_asset']*100:+.2f}%" if asset["total_asset"] > 0 else "")

    orders = data["orders"]
    c6.metric("今日委托", f"{len(orders)}笔")

st.divider()

# ═══════════════════════════════════════════════════
# Row 2: Positions + Trades
# ═══════════════════════════════════════════════════
col_l, col_r = st.columns([3, 2])

with col_l:
    st.subheader("📦 持仓明细")
    positions = data["positions"]
    if positions:
        pos_df = pd.DataFrame(positions)
        # Color P&L
        def _pnl_color(val):
            try:
                return "color: #ff4444" if float(val) > 0 else "color: #00ff88" if float(val) < 0 else ""
            except: return ""
        styled = pos_df.style.map(_pnl_color, subset=["profit_pct"])
        st.dataframe(styled, use_container_width=True, hide_index=True, height=300)

        # P&L pie
        if len(positions) > 1:
            fig = go.Figure(data=[go.Pie(
                labels=[p["code"] for p in positions],
                values=[abs(p["market_value"]) for p in positions],
                hole=0.4,
            )])
            fig.update_layout(height=250, paper_bgcolor="rgba(0,0,0,0)", font=dict(color="#c0c0c0"))
            st.plotly_chart(fig, use_container_width=True)
    else:
        st.caption("无持仓")

with col_r:
    st.subheader("📋 今日成交")
    trades = data["trades"]
    if trades:
        st.dataframe(pd.DataFrame(trades).tail(20), use_container_width=True, hide_index=True, height=300)
    else:
        st.caption("今日无成交")

    st.subheader("📝 委托记录")
    if data["orders"]:
        st.dataframe(pd.DataFrame(data["orders"]).tail(10), use_container_width=True, hide_index=True, height=200)
    else:
        st.caption("今日无委托")

# ═══════════════════════════════════════════════════
# Row 3: Risk Dashboard
# ═══════════════════════════════════════════════════
st.divider()
st.subheader("🛡️ 风控仪表盘")

if asset and positions:
    rc1, rc2, rc3, rc4, rc5 = st.columns(5)

    # Concentrated risk
    max_single = max((p["market_value"] / asset["total_asset"] * 100 for p in positions), default=0)
    rc1.metric("最大单票占比", f"{max_single:.1f}%",
               "⚠️ 超25%" if max_single > 25 else "✅")

    # Daily trade limit
    n_trades_today = len(trades)
    rc2.metric("今日交易次数", n_trades_today,
               "⚠️ 接近上限" if n_trades_today > 8 else "✅")

    # Drawdown
    max_pnl_pct = max((p.get("profit_pct", 0) for p in positions), default=0)
    min_pnl_pct = min((p.get("profit_pct", 0) for p in positions), default=0)
    rc3.metric("最大浮亏", f"{min_pnl_pct:+.1f}%",
               "⚠️ 超5%" if min_pnl_pct < -5 else "✅")

    # Cash reserve
    cash_pct = asset["cash"] / asset["total_asset"] * 100
    rc4.metric("现金储备", f"{cash_pct:.1f}%",
               "⚠️ 不足10%" if cash_pct < 10 else "✅")

    # Win rate today
    wins = [p for p in positions if p.get("profit_pct", 0) > 0]
    rc5.metric("盈利持仓", f"{len(wins)}/{len(positions)}",
               f"{len(wins)/len(positions)*100:.0f}%" if positions else "")

    # Alerts
    alerts = []
    if max_single > 25:
        alerts.append(f"⚠️ {max(positions, key=lambda p: p['market_value'])['code']} 仓位超25%")
    if min_pnl_pct < -5:
        alerts.append(f"⚠️ {min(positions, key=lambda p: p['profit_pct'])['code']} 浮亏超5%，考虑止损")
    if cash_pct < 10:
        alerts.append("⚠️ 现金储备低于10%，无法应对追保")

    if alerts:
        st.divider()
        for a in alerts:
            st.warning(a)
else:
    st.caption("无持仓数据，风控面板待激活")

# ── Bottom ───────────────────────────────────────
st.divider()
st.caption(f"MONITOR | QMT {'ON' if asset else 'OFF'} | {datetime.now():%H:%M:%S}")
