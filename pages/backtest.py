"""Strategy Backtesting — validate signals with historical simulation."""
import sys
sys.path.insert(0, ".")

import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px

from stock_monitor.engine.backtest.engine import BacktestConfig
from stock_monitor.data.qmt_reader import fetch_all_kline

st.set_page_config(page_title="Backtest", page_icon="📊", layout="wide")
st.title("Strategy Backtesting")
st.caption("验证历史信号表现 | 胜率 · 盈亏比 · 最大回撤 · 夏普比率")

# ── Sidebar ──────────────────────────────────────
st.sidebar.header("Backtest Settings")

strategies = st.sidebar.multiselect(
    "Strategies to test",
    ["retreat", "main_wave", "chan_grid", "fusion"],
    default=["retreat", "main_wave"],
)

st.sidebar.divider()
st.sidebar.subheader("Walk-Forward Settings")

col1, col2 = st.sidebar.columns(2)
with col1:
    start_date = st.date_input("Start", value=pd.Timestamp("2023-01-01"))
with col2:
    end_date = st.date_input("End", value=pd.Timestamp("2026-01-01"))

step_months = st.sidebar.selectbox("Window step", [1, 2, 3, 6], index=2, format_func=lambda x: f"{x} months")

st.sidebar.divider()
initial_capital = st.sidebar.number_input("Initial Capital (¥)", 10000, 10000000, 1000000, 100000)
position_pct = st.sidebar.slider("Position per trade %", 5, 30, 15, 5)
test_mode = st.sidebar.radio("Stock universe", ["Quick (300 stocks)", "Medium (1000)", "Full (all)"], index=0)

st.sidebar.divider()
st.sidebar.subheader("Stock Filter")
min_float_mv = st.sidebar.selectbox(
    "Min Float Market Cap",
    [0, 10, 20, 50, 100],
    index=0,
    format_func=lambda x: f"≥{x}亿" if x > 0 else "No cap filter",
)
exclude_st = st.sidebar.checkbox("Exclude ST & Delisted", value=True)
exclude_beijing = st.sidebar.checkbox("Exclude Beijing Exchange (8/9xxx)", value=True)
min_amount = st.sidebar.selectbox(
    "Min Daily Turnover",
    [0, 1000, 3000, 5000, 10000],
    index=2,
    format_func=lambda x: f"≥{x}万" if x > 0 else "No filter",
)

st.sidebar.divider()
st.sidebar.caption("Walk-forward: at each window,")
st.sidebar.caption("signals are generated using ONLY")
st.sidebar.caption("data available at that point in time.")
st.sidebar.caption("This is TRUE out-of-sample backtesting.")

run_btn = st.sidebar.button("Run Walk-Forward Backtest", type="primary", use_container_width=True)

# ── Tabs ─────────────────────────────────────────
tab1, tab2, tab3, tab4 = st.tabs(["Performance", "Trade Log", "Strategy Compare", "Windows"])

# ── Run ──────────────────────────────────────────
if run_btn:
    with st.spinner("Loading data..."):
        data = fetch_all_kline()

        if test_mode == "Quick (300 stocks)":
            keys = list(data.keys())[:300]
            data = {k: data[k] for k in keys}
        elif test_mode == "Medium (1000)":
            keys = list(data.keys())[:1000]
            data = {k: data[k] for k in keys}

        st.info(f"Backtesting on {len(data)} stocks | "
                f"{start_date} → {end_date} | step={step_months}m")

    config = BacktestConfig(
        initial_capital=initial_capital,
        position_pct=position_pct / 100,
    )

    strategies_list = [s for s in strategies]

    # ── Run walk-forward backtest ──
    from stock_monitor.engine.backtest.engine import run_walkforward_backtest

    with st.spinner(f"Walk-forward backtest: {start_date} → {end_date}..."):
        result = run_walkforward_backtest(
            data=data,
            start_date=str(start_date),
            end_date=str(end_date),
            step_months=step_months,
            config=config,
            strategies=strategies_list,
            verbose=True,
            min_float_mv=min_float_mv * 1e8,
            min_daily_amount=min_amount * 1e4,
        )

    st.session_state["bt_result"] = result
    n_trades = result["metrics"]["total_trades"]
    n_windows = result["metrics"].get("total_windows", 0)
    st.success(f"Backtest complete: {n_trades} trades across {n_windows} windows")

# ── Display ──────────────────────────────────────
result = st.session_state.get("bt_result")
if not result:
    st.info("Select strategies and click **Run Backtest**.")
    st.markdown("""
    ### What this does
    Takes each strategy's entry signals and simulates what would have happened:
    1. Buy at signal entry price on signal date
    2. Walk forward day-by-day checking stop loss, target, and time limit
    3. Record exit date, exit reason, and P&L
    4. Aggregate into performance metrics

    ### Metrics explained
    - **Win Rate**: % of trades that closed in profit
    - **Profit Factor**: gross profit / gross loss (want > 1.5)
    - **Max Drawdown**: largest peak-to-trough decline
    - **Sharpe Ratio**: risk-adjusted return (want > 1.0)
    - **Avg Hold Days**: how long trades stay open
    """)
    st.stop()

metrics = result["metrics"]
trades_df = pd.DataFrame(result["trades"])
equity = result.get("equity_curve")

# ── Tab 1: Performance ───────────────────────────
with tab1:
    if metrics.get("total_trades", 0) == 0:
        st.warning("No trades to display.")
    else:
        c1, c2, c3, c4, c5, c6 = st.columns(6)
        c1.metric("Total Trades", metrics["total_trades"])
        c2.metric("Win Rate", f"{metrics['win_rate']:.1f}%")
        c3.metric("Profit Factor", f"{metrics['profit_factor']:.2f}")
        c4.metric("Total Return", f"{metrics['total_return_pct']:.2f}%")
        c5.metric("Max Drawdown", f"{metrics['max_drawdown_pct']:.2f}%")
        c6.metric("Sharpe", f"{metrics['sharpe_ratio']:.2f}")

        st.divider()

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Avg Win", f"{metrics['avg_win_pct']:.2f}%")
        c2.metric("Avg Loss", f"{metrics['avg_loss_pct']:.2f}%")
        c3.metric("Avg Hold Days", f"{metrics['avg_hold_days']:.1f}")
        c4.metric("Total ¥", f"¥{metrics['total_return_amount']:,.0f}")

        # Equity curve
        if equity is not None and not equity.empty:
            st.subheader("Equity Curve")
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=equity["date"], y=equity["capital"],
                mode="lines", name="Capital",
                fill="tozeroy", fillcolor="rgba(0,128,0,0.1)",
                line=dict(color="green", width=2),
            ))
            fig.add_trace(go.Scatter(
                x=equity["date"], y=equity["peak"],
                mode="lines", name="Peak",
                line=dict(color="gray", dash="dash"),
            ))
            fig.update_layout(height=400, xaxis_title="", yaxis_title="Capital (¥)")

            # Drawdown overlay
            fig2 = go.Figure()
            fig2.add_trace(go.Scatter(
                x=equity["date"], y=equity["drawdown"] * 100,
                mode="lines", name="Drawdown %",
                fill="tozeroy", fillcolor="rgba(255,0,0,0.15)",
                line=dict(color="red"),
            ))
            fig2.update_layout(height=200, xaxis_title="", yaxis_title="Drawdown %")

            st.plotly_chart(fig, use_container_width=True)
            st.plotly_chart(fig2, use_container_width=True)

        # Exit reasons pie
        st.subheader("Exit Reasons")
        exit_reasons = metrics.get("exit_reasons", {})
        if exit_reasons:
            fig = px.pie(
                names=list(exit_reasons.keys()),
                values=list(exit_reasons.values()),
                title="Why trades closed",
            )
            fig.update_layout(height=300)
            st.plotly_chart(fig, use_container_width=True)

# ── Tab 2: Trade Log ─────────────────────────────
with tab2:
    if trades_df.empty:
        st.info("No trades.")
    else:
        st.subheader("Trade Log")
        display = trades_df[[
            "code", "name", "strategy", "entry_date", "entry_price",
            "exit_date", "exit_price", "exit_reason",
            "pnl_pct", "hold_days", "is_win",
        ]].copy()

        display["entry_date"] = display["entry_date"].str[:10]
        display["exit_date"] = display["exit_date"].str[:10]
        display["pnl_pct"] = display["pnl_pct"].apply(lambda x: f"{x:+.2f}%")

        def _color_pnl(val):
            if val.startswith("+"):
                return "color: green"
            elif val.startswith("-"):
                return "color: red"
            return ""

        styled = display.style.map(_color_pnl, subset=["pnl_pct"])
        st.dataframe(styled, use_container_width=True, hide_index=True)

        # P&L distribution
        pnl_values = trades_df["pnl_pct"].dropna()
        if len(pnl_values) > 0:
            fig = px.histogram(pnl_values, nbins=30, title="P&L Distribution (%)")
            fig.update_layout(height=300)
            st.plotly_chart(fig, use_container_width=True)

# ── Tab 3: Strategy Compare ──────────────────────
with tab3:
    by_strategy = metrics.get("by_strategy", {})
    if not by_strategy:
        st.info("No per-strategy data.")
    else:
        st.subheader("Strategy Comparison")

        comp = []
        for name, stats in by_strategy.items():
            comp.append({
                "Strategy": name,
                "Trades": stats["trades"],
                "Win Rate": f"{stats['win_rate']:.1f}%",
                "Avg PnL": f"{stats['avg_pnl']:.2f}%",
                "Total PnL": f"{stats['total_pnl']:.2f}%",
            })
        st.dataframe(pd.DataFrame(comp), use_container_width=True, hide_index=True)

        if not trades_df.empty:
            # Per-strategy P&L boxplot
            fig = px.box(
                trades_df, x="strategy", y="pnl_pct",
                title="P&L Distribution by Strategy (%)",
                color="strategy",
            )
            fig.update_layout(height=400)
            st.plotly_chart(fig, use_container_width=True)

            # Win rate bar
            win_rates = []
            for name, stats in by_strategy.items():
                win_rates.append({"Strategy": name, "Win Rate": stats["win_rate"]})
            if win_rates:
                fig = px.bar(
                    pd.DataFrame(win_rates), x="Strategy", y="Win Rate",
                    title="Win Rate by Strategy (%)",
                    color="Strategy", text="Win Rate",
                )
                fig.update_layout(height=300)
                st.plotly_chart(fig, use_container_width=True)


st.sidebar.divider()
# ── Tab 4: Windows ────────────────────────────────
with tab4:
    window_summary = result.get("window_summary", [])
    if not window_summary:
        st.info("No window data.")
    else:
        st.subheader("Per-Window Summary")
        win_df = pd.DataFrame(window_summary)
        win_df.columns = ["Date", "Stocks Available", "Signals Generated"]
        st.dataframe(win_df, use_container_width=True, hide_index=True)

        fig = go.Figure()
        fig.add_trace(go.Bar(x=win_df["Date"], y=win_df["Signals Generated"], name="Signals"))
        fig.add_trace(go.Scatter(x=win_df["Date"], y=win_df["Stocks Available"],
                                  name="Stocks", yaxis="y2", line=dict(color="green")))
        fig.update_layout(
            title="Signals & Stocks per Window",
            height=300,
            yaxis=dict(title="Signals"),
            yaxis2=dict(title="Stocks", overlaying="y", side="right"),
        )
        st.plotly_chart(fig, use_container_width=True)

st.sidebar.caption("Costs: commission 0.03% + stamp 0.1% + slippage 0.1%")
st.sidebar.caption("Walk-forward v2 · True OOS backtesting")


