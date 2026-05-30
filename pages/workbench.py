"""AI Strategy Workbench — visual config + template + one-click pipeline + compare."""
import sys
sys.path.insert(0, ".")

import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px
from datetime import datetime, timedelta
import json
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px
from datetime import datetime, timedelta
import json

st.set_page_config(page_title="Workbench", page_icon="🔧", layout="wide")

# ── CSS ──────────────────────────────────────────
st.markdown("""<style>
    .stApp { background: #0a0a0f; }
    .stButton > button { background: #1a1a2e; color: #00ff88; border: 1px solid #00ff8840;
        font-family: monospace; font-size: 12px; border-radius: 4px; }
    .stButton > button:hover { background: #00ff8820; border-color: #00ff88; }
    .big-btn > button { font-size: 16px !important; padding: 12px 24px !important; background: #00ff8820 !important; }
    hr { border-color: #1e1e2e; }
    section[data-testid="stSidebar"] { background: #0d0d14; }
</style>""", unsafe_allow_html=True)

# ── Title ────────────────────────────────────────
st.title("🔧 AI Strategy Workbench")
st.caption("可视化参数配置 → 一键全流程 → 结果回显 · 多策略对比")

# Mode selector
mode = st.radio("模式", ["单策略", "多策略对比", "超短回测"], horizontal=True)

st.divider()

if mode == "多策略对比":
    # ── Lookback selector ──
    lookback_opts = {"近1周": 7, "近1月": 30, "近3月": 90, "近1年": 252, "近3年": 756}
    lookback_label = st.selectbox("回测区间", list(lookback_opts.keys()), index=2)

    compare_symbol = st.text_input("对比标的", "600519")

    col_ca, col_cb = st.columns(2)
    with col_ca:
        st.caption("策略 A")
        from quant.strategy_templates import get_all_templates
        templates = get_all_templates()
        tpl_a = st.selectbox("模板A", [t["name"] for t in templates], key="cmp_a")
        fast_a = st.slider("快线 A", 2, 20, 5, key="fa")
        slow_a = st.slider("慢线 A", 10, 60, 20, key="sa")
        sl_a = st.slider("止损% A", 1, 10, 3, key="sla") / 100
        tp_a = st.slider("止盈% A", 3, 30, 8, key="tpa") / 100

    with col_cb:
        st.caption("策略 B")
        tpl_b = st.selectbox("模板B", [t["name"] for t in templates], key="cmp_b", index=min(1, len(templates)-1))
        fast_b = st.slider("快线 B", 2, 20, 8, key="fb")
        slow_b = st.slider("慢线 B", 10, 60, 30, key="sb")
        sl_b = st.slider("止损% B", 1, 10, 3, key="slb") / 100
        tp_b = st.slider("止盈% B", 3, 30, 8, key="tpb") / 100

    # ── Run button with loading state ──
    run_placeholder = st.empty()
    if run_placeholder.button("🔬 运行对比", use_container_width=True, type="primary", key="run_cmp"):
        run_placeholder.empty()
        status_bar = st.progress(0, "初始化...")
        status_text = st.empty()

        # Step 1: Load data
        status_text.info("正在从 QMT 加载行情数据...")
        status_bar.progress(10)

        from xtquant import xtdata
        xtdata.connect()

        qc = f"{compare_symbol}.SH" if compare_symbol.startswith(("6","5")) else f"{compare_symbol}.SZ"
        end_dt = datetime.now()
        lookback_days = lookback_opts[lookback_label]
        start_dt = end_dt - timedelta(days=lookback_days * 2)  # Extra for MA warmup

        xtdata.download_history_data(qc, "1d", start_dt.strftime("%Y%m%d"), end_dt.strftime("%Y%m%d"))
        raw = xtdata.get_market_data(
            field_list=["close","open","high","low"],
            stock_list=[qc], period="1d",
            start_time=start_dt.strftime("%Y%m%d"), end_time=end_dt.strftime("%Y%m%d"),
            dividend_type="front_ratio", fill_data=True,
        )
        status_bar.progress(25)

        if "close" not in raw or qc not in raw["close"].index:
            st.error("无法获取行情数据")
            st.stop()

        closes_full = raw["close"].loc[qc].values
        dates_full = raw["close"].columns.tolist()

        # Trim to lookback window
        trim = min(lookback_days, len(closes_full))
        closes = closes_full[-trim:]
        dates = dates_full[-trim:] if len(dates_full) >= trim else dates_full
        n_bars = len(closes)

        # ── Backtest function (guaranteed 1 equity point per bar) ──
        def run_backtest(closes, fast, slow, sl_pct, tp_pct, label):
            mf = pd.Series(closes).rolling(fast).mean().values
            ms = pd.Series(closes).rolling(slow).mean().values

            equity = [1000000.0]
            peak = equity[0]
            trades = []
            in_pos = False
            entry_px = 0.0
            pos_size = 0.2

            for i in range(1, len(closes)):
                px = closes[i]
                eq = equity[-1]
                peak = max(peak, eq)

                # Buy: golden cross
                if not in_pos and i > slow + 1:
                    if mf[i-1] <= ms[i-1] and mf[i] > ms[i]:
                        entry_px = px
                        in_pos = True
                        trades.append({"type": "buy", "idx": i, "price": px})

                # Sell: death cross or SL/TP
                elif in_pos:
                    death_cross = (mf[i-1] >= ms[i-1] and mf[i] < ms[i])
                    stop_hit = px <= entry_px * (1 - sl_pct)
                    profit_hit = px >= entry_px * (1 + tp_pct)

                    if death_cross or stop_hit or profit_hit:
                        pnl = (px - entry_px) / entry_px
                        reason = "death_cross" if death_cross else "stop_loss" if stop_hit else "take_profit"
                        trades.append({"type": "sell", "idx": i, "price": px, "pnl_pct": pnl * 100, "reason": reason})
                        eq = eq * (1 + pnl * pos_size)
                        in_pos = False

                # CRITICAL: always append equity once per bar
                equity.append(eq)

            # Close open position at end
            if in_pos:
                final_pnl = (closes[-1] - entry_px) / entry_px
                equity[-1] = equity[-2] * (1 + final_pnl * pos_size)
                trades.append({"type": "sell", "idx": len(closes)-1, "price": closes[-1],
                               "pnl_pct": final_pnl * 100, "reason": "end_of_period"})

            # Metrics
            sell_trades = [t for t in trades if t["type"] == "sell"]
            n_sells = len(sell_trades)
            wins = [t for t in sell_trades if t["pnl_pct"] > 0]
            n_wins = len(wins)
            win_rate = n_wins / n_sells * 100 if n_sells > 0 else 0
            avg_win = np.mean([t["pnl_pct"] for t in wins]) if wins else 0
            avg_loss = np.mean([abs(t["pnl_pct"]) for t in sell_trades if t["pnl_pct"] <= 0]) if n_sells - n_wins > 0 else 0
            total_ret = (equity[-1] - equity[0]) / equity[0] * 100
            eq_arr = np.array(equity)
            running_max = np.maximum.accumulate(eq_arr)
            dd_series = (eq_arr - running_max) / running_max * 100
            max_dd = float(np.min(dd_series))

            return {
                "equity": equity, "trades": trades, "total_ret": total_ret,
                "max_dd": max_dd, "win_rate": win_rate, "n_signals": n_sells,
                "final_equity": equity[-1], "avg_win": avg_win, "avg_loss": avg_loss,
            }

        # Step 2: Run strategy A
        status_text.info("正在回测 策略A...")
        status_bar.progress(40)
        result_a = run_backtest(closes, fast_a, slow_a, sl_a, tp_a, "A")

        # Step 3: Run strategy B
        status_text.info("正在回测 策略B...")
        status_bar.progress(70)
        result_b = run_backtest(closes, fast_b, slow_b, sl_b, tp_b, "B")

        status_bar.progress(90)
        status_text.info("生成图表 + 计算指标...")

        # Store in session
        st.session_state["cmp_result_a"] = result_a
        st.session_state["cmp_result_b"] = result_b
        st.session_state["cmp_closes"] = closes
        st.session_state["cmp_dates"] = dates
        st.session_state["cmp_n_bars"] = n_bars
        st.session_state["cmp_params"] = {
            "symbol": compare_symbol, "fast_a": fast_a, "slow_a": slow_a,
            "fast_b": fast_b, "slow_b": slow_b, "sl_a": sl_a, "sl_b": sl_b,
            "tp_a": tp_a, "tp_b": tp_b, "lookback": lookback_label,
        }

        status_bar.progress(100)
        status_text.empty()
        status_bar.empty()
        st.toast("对比完成，已自动更新结果", icon="✅")

    # ── Display results (if cached) ──
    if "cmp_result_a" in st.session_state:
        result_a = st.session_state["cmp_result_a"]
        result_b = st.session_state["cmp_result_b"]
        closes = st.session_state["cmp_closes"]
        dates = st.session_state["cmp_dates"]
        n_bars = st.session_state["cmp_n_bars"]

        # ── Chart with full annotations ──
        n_trade_days = n_bars

        # Build hover text
        eq_a = result_a["equity"]
        eq_b = result_b["equity"]
        bh = closes / closes[0] * 1000000

        hover_a = [f"策略A<br>权益: ¥{v:,.0f}<br>初始 ¥1,000,000<br>变化: {(v-1000000)/10000:+.2f}万" for v in eq_a[:min(len(eq_a), n_bars)]]
        hover_b = [f"策略B<br>权益: ¥{v:,.0f}<br>初始 ¥1,000,000<br>变化: {(v-1000000)/10000:+.2f}万" for v in eq_b[:min(len(eq_b), n_bars)]]
        hover_bh = [f"买入持有<br>权益: ¥{v:,.0f}" for v in bh[:min(len(bh), n_bars)]]

        fig = go.Figure()
        # Strategy A: green solid
        fig.add_trace(go.Scatter(
            y=eq_a, mode="lines", name=f"A (快{fast_a}/慢{slow_a}, 止{int(sl_a*100)}%/盈{int(tp_a*100)}%)",
            line=dict(color="#00ff88", width=2.5, dash="solid"),
            hovertext=hover_a, hoverinfo="text",
        ))
        # Strategy B: orange dashed
        fig.add_trace(go.Scatter(
            y=eq_b, mode="lines", name=f"B (快{fast_b}/慢{slow_b}, 止{int(sl_b*100)}%/盈{int(tp_b*100)}%)",
            line=dict(color="#ff8800", width=2.5, dash="dash"),
            hovertext=hover_b, hoverinfo="text",
        ))
        # Buy & hold: gray dotted
        fig.add_trace(go.Scatter(
            y=bh, mode="lines", name="买入持有",
            line=dict(color="#888888", width=1, dash="dot"),
            hovertext=hover_bh, hoverinfo="text",
        ))
        # Initial capital reference
        fig.add_hline(y=1000000, line_dash="solid", line_color="rgba(255,255,255,0.15)", line_width=1)
        fig.update_layout(
            height=450,
            title=dict(text="权益曲线对比", font=dict(color="#c0c0c0", size=16)),
            xaxis=dict(title=f"K线序号 (共{n_bars}根, ~{n_trade_days}个交易日)", color="#888"),
            yaxis=dict(title="账户权益 (万元, 初始100万)", color="#888",
                       tickformat=",.0f", ticksuffix="万", tickprefix="¥",
                       tickvals=[1000000, 1100000, 1200000, 1300000, 1400000],
                       ticktext=["100", "110", "120", "130", "140"]),
            paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
            font=dict(color="#c0c0c0"), hovermode="x unified",
            legend=dict(orientation="h", yanchor="bottom", y=1.02),
        )
        st.plotly_chart(fig, use_container_width=True)

        # ── Metrics table (5 required fields) ──
        metrics_df = pd.DataFrame({
            "指标": ["总收益%", "最大回撤%", "胜率%", "信号数", "最终权益"],
            "策略A": [
                f"{result_a['total_ret']:+.2f}%",
                f"{result_a['max_dd']:.2f}%",
                f"{result_a['win_rate']:.1f}%",
                result_a['n_signals'],
                f"¥{result_a['final_equity']:,.0f}",
            ],
            "策略B": [
                f"{result_b['total_ret']:+.2f}%",
                f"{result_b['max_dd']:.2f}%",
                f"{result_b['win_rate']:.1f}%",
                result_b['n_signals'],
                f"¥{result_b['final_equity']:,.0f}",
            ],
        })
        st.dataframe(metrics_df, use_container_width=True, hide_index=True)

        # ── Winner ──
        ra, rb = result_a["total_ret"], result_b["total_ret"]
        winner = "A" if ra > rb else "B"
        w_color = "#00ff88" if max(ra, rb) > 0 else "#ff4444"
        st.markdown(
            f"<span style='color:{w_color};font-size:20px;font-family:monospace'>"
            f"🏆 策略{winner}胜出: {max(ra,rb):+.2f}% vs {min(ra,rb):+.2f}%</span>",
            unsafe_allow_html=True,
        )

        # ── Action buttons ──
        st.divider()
        st.subheader("📋 落地操作")

        col_act1, col_act2 = st.columns(2)
        with col_act1:
            deploy_choice = st.radio("选择要部署的策略", ["策略A", "策略B"], horizontal=True)
        with col_act2:
            st.caption("")  # spacer

        col_btn1, col_btn2 = st.columns(2)
        with col_btn1:
            if st.button("🚀 一键部署选中策略到模拟盘", use_container_width=True):
                if deploy_choice == "策略A":
                    deploy_params = {"fast": fast_a, "slow": slow_a, "sl": sl_a, "tp": tp_a}
                else:
                    deploy_params = {"fast": fast_b, "slow": slow_b, "sl": sl_b, "tp": tp_b}

                from quant.strategy_templates import generate_code, get_template
                tid = "dual_ma"
                code = generate_code(tid, {
                    "fast_period": deploy_params["fast"],
                    "slow_period": deploy_params["slow"],
                    "stop_loss_pct": deploy_params["sl"],
                    "take_profit_pct": deploy_params["tp"],
                    "position_pct": 0.2,
                })

                # Write to QMT strategy dir
                from pathlib import Path
                qmt_dir = Path(r"D:\国金证券QMT交易端\python")
                qmt_dir.mkdir(parents=True, exist_ok=True)
                fname = f"deploy_{compare_symbol}_{deploy_params['fast']}_{deploy_params['slow']}.py"
                (qmt_dir / fname).write_text(code, encoding="utf-8")
                st.toast(f"已部署: {fname} → MiniQMT", icon="✅")

        with col_btn2:
            if st.button("📋 保存本次对比报告", use_container_width=True):
                import json
                report = {
                    "timestamp": datetime.now().isoformat(),
                    "symbol": compare_symbol,
                    "lookback": lookback_label,
                    "strategy_a": {
                        "params": {"fast": fast_a, "slow": slow_a, "sl": sl_a, "tp": tp_a},
                        "metrics": {"total_ret": result_a["total_ret"], "max_dd": result_a["max_dd"],
                                    "win_rate": result_a["win_rate"], "signals": result_a["n_signals"],
                                    "final_equity": result_a["final_equity"]},
                    },
                    "strategy_b": {
                        "params": {"fast": fast_b, "slow": slow_b, "sl": sl_b, "tp": tp_b},
                        "metrics": {"total_ret": result_b["total_ret"], "max_dd": result_b["max_dd"],
                                    "win_rate": result_b["win_rate"], "signals": result_b["n_signals"],
                                    "final_equity": result_b["final_equity"]},
                    },
                    "winner": winner,
                }
                report_dir = Path(r"d:\stock-monitor\results\reports")
                report_dir.mkdir(parents=True, exist_ok=True)
                fname = f"compare_{compare_symbol}_{datetime.now():%Y%m%d_%H%M%S}.json"
                (report_dir / fname).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
                st.toast(f"报告已保存: {fname}", icon="📋")

    st.stop()

# ── Ultra-short backtest mode ────────────────────
if mode == "超短回测":
    st.subheader("⚡ 超短回测 (5分钟K线)")

    ultra_symbol = st.text_input("回测标的", "600519")
    col_u1, col_u2 = st.columns(2)

    with col_u1:
        strat_type = st.selectbox("策略类型", ["打板策略", "盘中动量"])
        if strat_type == "打板策略":
            hold_bars = st.slider("持仓K线数", 5, 48, 10, 1, help="打板后持有多久（5min/根）")
        else:
            vol_th = st.slider("量比阈值", 1.5, 5.0, 2.0, 0.5)
            bar_chg = st.slider("最小涨幅%", 0.5, 5.0, 1.0, 0.2)
            hold_bars = st.slider("持仓K线数", 3, 24, 6, 1)

    with col_u2:
        lookback_ultra = st.selectbox("回测区间", ["近1月", "近3月"], index=0)
        pos_size = st.slider("仓位%", 5, 50, 20, 5) / 100
        capital = st.number_input("初始资金", 10000, 10000000, 1000000, 100000)

    if st.button("🚀 运行超短回测", use_container_width=True, type="primary"):
        from quant.ultra_backtest import backtest_board, backtest_momentum

        end_d = datetime.now()
        days = 22 if lookback_ultra == "近1月" else 66
        start_d = end_d - timedelta(days=days + 10)

        with st.spinner(f"回测 {ultra_symbol} ({strat_type})..."):
            if strat_type == "打板策略":
                result = backtest_board(ultra_symbol, start_d.strftime("%Y-%m-%d"),
                                        end_d.strftime("%Y-%m-%d"), capital, pos_size)
            else:
                result = backtest_momentum(ultra_symbol, start_d.strftime("%Y-%m-%d"),
                                           end_d.strftime("%Y-%m-%d"), capital,
                                           vol_th, bar_chg, hold_bars, pos_size)

            if result:
                st.session_state["ultra_result"] = result

                # Metrics
                c1, c2, c3, c4, c5, c6 = st.columns(6)
                c1.metric("总收益", f"{result['total_ret']:+.2f}%")
                c2.metric("最大回撤", f"{result['max_dd']:.2f}%")
                c3.metric("胜率", f"{result['win_rate']:.1f}%")
                c4.metric("信号数", result["n_signals"])
                c5.metric("交易数", result["n_trades"])
                c6.metric("均持仓", f"{result['avg_hold_bars']:.0f}根")

                # Equity curve
                fig = go.Figure()
                fig.add_trace(go.Scatter(
                    y=result["equity"], mode="lines", name="Equity",
                    line=dict(color="#00ff88", width=2), fill="tozeroy",
                ))
                fig.add_hline(y=capital, line_dash="solid",
                              line_color="rgba(255,255,255,0.15)", line_width=1)
                fig.update_layout(
                    height=400, title=f"{ultra_symbol} · {strat_type} 权益曲线",
                    xaxis=dict(title="5分钟K线序号", color="#888"),
                    yaxis=dict(title="账户权益", color="#888"),
                    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                    font=dict(color="#c0c0c0"),
                )
                st.plotly_chart(fig, use_container_width=True)

                # Trade list
                trades_df = pd.DataFrame(result["trades"])
                if not trades_df.empty:
                    st.dataframe(trades_df.tail(20), use_container_width=True, hide_index=True)
            else:
                st.error("数据不足，无法回测。请确认分钟数据已下载。")

    st.stop()

# ── Two-column layout (single strategy mode) ──────
left, right = st.columns([2, 3])

# ═══════════════════════════════════════════════════
# LEFT: Configuration Form
# ═══════════════════════════════════════════════════
with left:
    st.subheader("📋 策略配置")

    with st.expander("基础参数", expanded=True):
        col_a, col_b = st.columns(2)
        with col_a:
            symbol = st.text_input("标的代码", "600519", placeholder="600519")
        with col_b:
            period = st.selectbox("K线周期", ["1d", "1h", "30m", "15m", "5m", "1m"], index=0)

        col_c, col_d = st.columns(2)
        with col_c:
            bt_start = st.date_input("回测开始", value=datetime(2023, 1, 1))
        with col_d:
            bt_end = st.date_input("回测结束", value=datetime.now())

    with st.expander("战法模板", expanded=True):
        from quant.strategy_templates import get_all_templates, generate_code, get_template
        templates = get_all_templates()
        tpl_names = [f"{t['name']} ({t['category']})" for t in templates]
        tpl_idx = st.selectbox("选择策略模板", range(len(tpl_names)),
                               format_func=lambda i: tpl_names[i], index=0)
        selected = templates[tpl_idx]
        st.caption(selected["description"])

        # Dynamic params
        tpl_params = {}
        for p in selected["params"]:
            key = f"wb_{p['name']}"
            if p["type"] == "float":
                tpl_params[p["name"]] = st.slider(
                    p["label"], float(p["min"] or 0.0), float(p["max"] or 100.0),
                    float(p["default"]), float(p["step"] or 0.01), key=key)
            elif p["type"] == "int":
                tpl_params[p["name"]] = st.slider(
                    p["label"], int(p["min"] or 1), int(p["max"] or 200),
                    int(p["default"]), int(p["step"] or 1), key=key)
            elif p["type"] == "str":
                tpl_params[p["name"]] = st.text_area(p["label"], value=str(p["default"]), key=key)
            st.caption(p.get("description", ""))

    with st.expander("风控 & 仓位", expanded=True):
        col_e, col_f, col_g = st.columns(3)
        with col_e:
            position_pct = st.slider("单票仓位%", 5, 50, 20, 5) / 100
        with col_f:
            stop_loss = st.slider("止损%", 1, 15, 3, 1) / 100
        with col_g:
            take_profit = st.slider("止盈%", 3, 50, 8, 1) / 100

        col_h, col_i = st.columns(2)
        with col_h:
            max_daily_trades = st.number_input("日最大交易次数", 1, 100, 10)
        with col_i:
            max_positions = st.number_input("最大持仓数", 1, 20, 5)

    with st.expander("执行任务", expanded=True):
        do_generate = st.checkbox("生成策略代码", True)
        do_backtest = st.checkbox("运行历史回测", True)
        do_optimize = st.checkbox("参数优化", False)
        do_live = st.checkbox("部署模拟盘", False)

    st.divider()
    execute = st.button("🚀 一键全流程", use_container_width=True, type="primary")

# ═══════════════════════════════════════════════════
# RIGHT: Results
# ═══════════════════════════════════════════════════
with right:
    st.subheader("📊 执行结果")

    if execute:
        progress_bar = st.progress(0, "初始化...")
        status_text = st.empty()
        result_tabs = st.tabs(["代码", "回测", "日志", "交易"])

        # ── Step 1: Generate Code ──
        if do_generate:
            progress_bar.progress(10, "生成策略代码...")
            status_text.info("正在基于模板生成代码...")

            code = generate_code(selected["id"], tpl_params)
            st.session_state["wb_code"] = code

            with result_tabs[0]:
                st.code(code, language="python")
                st.download_button("下载代码", code, f"{selected['id']}_{symbol}.py", "text/x-python")

            progress_bar.progress(30, "代码生成完成")
            status_text.success("策略代码已生成")

        # ── Step 2: Backtest ──
        if do_backtest:
            progress_bar.progress(35, "加载历史数据...")
            status_text.info("正在从QMT加载K线数据...")

            qmt_code = f"{symbol}.SH" if symbol.startswith(("6","5")) else f"{symbol}.SZ"
            from xtquant import xtdata
            xtdata.connect()

            try:
                xtdata.download_history_data(qmt_code, period, bt_start.strftime("%Y%m%d"),
                                             bt_end.strftime("%Y%m%d"))
            except: pass

            raw = xtdata.get_market_data(
                field_list=["close","open","high","low","volume"],
                stock_list=[qmt_code], period=period,
                start_time=bt_start.strftime("%Y%m%d"), end_time=bt_end.strftime("%Y%m%d"),
                dividend_type="front_ratio", fill_data=True,
            )

            if "close" in raw and qmt_code in raw["close"].index:
                closes = raw["close"].loc[qmt_code].values
                dates = raw["close"].columns.tolist()

                progress_bar.progress(50, "运行回测...")
                status_text.info("正在运行向量化回测...")

                # Simple backtest logic based on template type
                # For demo: simulate with moving average crossover
                fast = int(tpl_params.get("fast_period", 5))
                slow = int(tpl_params.get("slow_period", 20))

                if len(closes) > slow:
                    ma_fast = pd.Series(closes).rolling(fast).mean().values
                    ma_slow = pd.Series(closes).rolling(slow).mean().values

                    signals = np.zeros(len(closes))
                    for i in range(slow + 1, len(closes)):
                        if ma_fast[i-1] <= ma_slow[i-1] and ma_fast[i] > ma_slow[i]:
                            signals[i] = 1  # Buy
                        elif ma_fast[i-1] >= ma_slow[i-1] and ma_fast[i] < ma_slow[i]:
                            signals[i] = -1  # Sell

                    # Simulate trades
                    trades = []
                    in_position = False
                    entry_price = 0
                    equity = [1000000]
                    peak = equity[0]

                    for i in range(len(closes)):
                        if signals[i] == 1 and not in_position:
                            entry_price = closes[i]
                            in_position = True
                        elif signals[i] == -1 and in_position:
                            pnl = (closes[i] - entry_price) / entry_price
                            trades.append({
                                "entry_date": str(dates[i-len(closes)+i]) if i < len(dates) else str(i),
                                "exit_date": str(dates[i-len(closes)+i]) if i < len(dates) else str(i),
                                "entry": round(float(entry_price), 2),
                                "exit": round(float(closes[i]), 2),
                                "pnl_pct": round(float(pnl * 100), 2),
                                "win": pnl > 0,
                            })
                            in_position = False
                            equity.append(equity[-1] * (1 + pnl * position_pct))
                        elif not in_position:
                            equity.append(equity[-1])
                        peak = max(peak, equity[-1])

                    progress_bar.progress(80, "计算指标...")
                    status_text.info("正在计算绩效指标...")

                    n_trades = len(trades)
                    wins = sum(1 for t in trades if t["win"])
                    win_rate = wins / n_trades * 100 if n_trades > 0 else 0
                    avg_win = np.mean([t["pnl_pct"] for t in trades if t["win"]]) if wins > 0 else 0
                    avg_loss = np.mean([abs(t["pnl_pct"]) for t in trades if not t["win"]]) if n_trades - wins > 0 else 0
                    total_return = (equity[-1] - equity[0]) / equity[0] * 100
                    max_dd = min((e - p) / p * 100 for e, p in zip(equity, [equity[0]] + equity[:-1])) if len(equity) > 1 else 0

                    with result_tabs[1]:
                        col_m1, col_m2, col_m3, col_m4, col_m5, col_m6 = st.columns(6)
                        col_m1.metric("交易次数", n_trades)
                        col_m2.metric("胜率", f"{win_rate:.1f}%")
                        col_m3.metric("平均盈利", f"{avg_win:.2f}%")
                        col_m4.metric("平均亏损", f"{avg_loss:.2f}%")
                        col_m5.metric("总收益", f"{total_return:.2f}%")
                        col_m6.metric("最大回撤", f"{max_dd:.2f}%")

                        # Equity curve
                        if len(equity) > 1:
                            fig_eq = go.Figure()
                            fig_eq.add_trace(go.Scatter(
                                y=equity, mode="lines", name="Equity",
                                fill="tozeroy", line=dict(color="#00ff88", width=2),
                            ))
                            fig_eq.update_layout(
                                height=300, title="权益曲线",
                                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                                font=dict(color="#c0c0c0"),
                            )
                            st.plotly_chart(fig_eq, use_container_width=True)

                        # Trade log
                        if trades:
                            st.dataframe(pd.DataFrame(trades).tail(20), use_container_width=True)

                    progress_bar.progress(100, "回测完成")
                    status_text.success(f"回测完成: {n_trades}笔交易, 胜率{win_rate:.1f}%")

                else:
                    status_text.warning("数据不足，无法回测")

            else:
                status_text.error(f"无法获取 {symbol} 的行情数据")

        # ── Step 3: Optimization ──
        if do_optimize and do_backtest and len(closes) > slow:
            progress_bar.progress(82, "参数优化...")
            status_text.info("正在运行网格搜索优化...")

            # Grid search over key params
            fast_range = range(max(2, int(tpl_params.get("fast_period", 5)) - 3),
                              min(30, int(tpl_params.get("fast_period", 5)) + 4))
            slow_range = range(max(5, int(tpl_params.get("slow_period", 20)) - 10),
                               min(60, int(tpl_params.get("slow_period", 20)) + 11), 3)
            sl_range = np.arange(max(0.01, float(tpl_params.get("stop_loss_pct", 0.03)) - 0.02),
                                 min(0.08, float(tpl_params.get("stop_loss_pct", 0.03)) + 0.03), 0.01)

            best_sharpe = -999
            best_params = {}
            best_equity = []
            best_trades = []
            total_combos = len(list(fast_range)) * len(list(slow_range))
            combo_done = 0

            for f in fast_range:
                for s in slow_range:
                    if s <= f:
                        continue
                    combo_done += 1

                    # Vectorized backtest for this param set
                    mf = pd.Series(closes).rolling(f).mean().values
                    ms = pd.Series(closes).rolling(s).mean().values
                    sigs = np.zeros(len(closes))
                    for i in range(s + 1, len(closes)):
                        if mf[i-1] <= ms[i-1] and mf[i] > ms[i]:
                            sigs[i] = 1
                        elif mf[i-1] >= ms[i-1] and mf[i] < ms[i]:
                            sigs[i] = -1

                    eq = [1000000]
                    in_pos = False
                    entry_px = 0

                    for i in range(len(closes)):
                        sl_price = entry_px * (1 - float(tpl_params.get("stop_loss_pct", 0.03))) if in_pos else 0
                        if sigs[i] == 1 and not in_pos:
                            entry_px = closes[i]
                            in_pos = True
                        elif in_pos and (sigs[i] == -1 or closes[i] <= sl_price):
                            pnl = (closes[i] - entry_px) / entry_px
                            eq.append(eq[-1] * (1 + pnl * position_pct))
                            in_pos = False
                        elif not in_pos:
                            eq.append(eq[-1])

                    if len(eq) > 20:
                        returns = pd.Series(eq).pct_change().dropna()
                        sharpe = (returns.mean() / returns.std() * np.sqrt(252)) if returns.std() > 0 else 0
                        total_ret = (eq[-1] - eq[0]) / eq[0]
                        dd = min((e - max(eq[:i+1])) / max(eq[:i+1]) for i, e in enumerate(eq)) if eq else 0
                        score = sharpe * 0.4 + total_ret * 0.4 - abs(dd) * 0.2

                        if score > best_sharpe:
                            best_sharpe = score
                            best_params = {"fast": f, "slow": s}
                            best_equity = eq
                            best_trades = []  # simplified

            with result_tabs[1]:
                st.subheader("🔧 最优参数")
                st.json(best_params)

                if best_equity:
                    fig_opt = go.Figure()
                    fig_opt.add_trace(go.Scatter(
                        y=best_equity, mode="lines", name="Optimized",
                        line=dict(color="#00ff88", width=2), fill="tozeroy",
                    ))
                    fig_opt.update_layout(
                        height=250, title=f"最优组合权益曲线 (fast={best_params['fast']}, slow={best_params['slow']})",
                        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                        font=dict(color="#c0c0c0"),
                    )
                    st.plotly_chart(fig_opt, use_container_width=True)

            status_text.success(f"优化完成: {combo_done}个组合, 最优 fast={best_params['fast']} slow={best_params['slow']}")

        # ── Step 4: Logs ──
        with result_tabs[2]:
            from quant.logger import get_recent_logs
            logs = get_recent_logs("strategy", 20) + get_recent_logs("system", 10)
            for l in logs[-15:]:
                st.caption(l[:120])
            if not logs:
                st.caption("--")

        # ── Step 5: Trade confirmation ──
        with result_tabs[3]:
            if do_live:
                st.warning("模拟盘部署: 需在交易模式下运行")
                st.caption("切换到 TERMINAL 页面，开启交易模式后执行")
            else:
                st.caption("未启用模拟盘部署")

    else:
        st.info("在左侧配置策略参数，点击 🚀 一键全流程 开始")
        st.caption("工作流程: 生成代码 → 加载数据 → 向量化回测 → 输出结果")

# ── Bottom bar ────────────────────────────────────
st.divider()
try:
    from quant.cache_manager import cache
    from xtquant import xtdata
    xtdata.connect()
    qmt_ok = True
except:
    qmt_ok = False
st.caption(f"QMT {'ON' if qmt_ok else 'OFF'} | Templates: {len(templates)} | Cache: {sum(cache.stats().values())} | {datetime.now():%H:%M:%S}")
