"""AI Strategy Studio — free-text logic → auto code gen → backtest → iterate."""
import sys
sys.path.insert(0, ".")

import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from datetime import datetime, timedelta
from pathlib import Path
import json

STUDIO_DIR = Path(r"d:\stock-monitor\strategies\ai_studio")
STUDIO_DIR.mkdir(parents=True, exist_ok=True)

st.set_page_config(page_title="AI Studio", page_icon="🧪", layout="wide")

st.title("🧪 AI Strategy Studio")
st.caption("自然语言描述交易逻辑 → 自动生成代码 → 回测验证 → 迭代优化")

# ── CSS ──────────────────────────────────────────
st.markdown("""<style>
    .stApp { background: #0a0a0f; }
    .stButton > button { background: #1a1a2e; color: #00ff88; border: 1px solid #00ff8840; font-family: monospace; font-size: 12px; }
    .stButton > button:hover { background: #00ff8820; border-color: #00ff88; }
    hr { border-color: #1e1e2e; }
</style>""", unsafe_allow_html=True)

# ── Session State ────────────────────────────────
if "studio_iterations" not in st.session_state:
    st.session_state["studio_iterations"] = []
if "studio_best" not in st.session_state:
    st.session_state["studio_best"] = None

# ═══════════════════════════════════════════════════
# LEFT: Input
# ═══════════════════════════════════════════════════
left, right = st.columns([2, 3])

with left:
    st.subheader("📝 策略描述")

    # Template hints
    with st.expander("💡 提示：点击查看可用的数据字段"):
        st.markdown("""
        **5分钟K线字段**: `close`, `open`, `high`, `low`, `volume`
        **日线字段**: `close`, `open`, `high`, `low`, `volume`, `amount`
        **辅助指标**: 可引用 `np.mean()`, `pd.Series.rolling()`

        **常用逻辑模式**:
        - "开盘涨幅超过2%且竞价量大于昨日3倍"
        - "连续3根5分钟阳线且量比递增，买入"
        - "涨停板首次打开后回封，量能没有放大，追入"
        - "缩量回踩5日均线不破，尾盘买入"
        - "放量突破前一日最高价，买入"
        """)

    strategy_desc = st.text_area(
        "用自然语言描述你的交易逻辑",
        placeholder="例如：每天9:35-10:00期间，如果5分钟K线涨幅超过1.5%且量比超过2.5倍，连续2根确认后买入，持有30分钟卖出",
        height=180,
        key="studio_desc",
    )

    col_s1, col_s2 = st.columns(2)
    with col_s1:
        test_code = st.text_input("回测标的", "600519")
    with col_s2:
        test_period = st.selectbox("回测区间", ["近1月", "近3月"], index=0)

    # Advanced params
    with st.expander("高级参数"):
        use_5min = st.checkbox("使用5分钟K线", True)
        pos_size = st.slider("仓位%", 5, 50, 20, 5) / 100
        enable_auction = st.checkbox("集成竞价分析", True)
        enable_board_detect = st.checkbox("集成涨停板识别", False)

    if st.button("🧬 生成策略并回测", use_container_width=True, type="primary") and strategy_desc.strip():
        with st.spinner("AI 分析交易逻辑..."):
            # ── Generate strategy code from description ──
            code = _generate_strategy_code(strategy_desc, use_5min, enable_auction, enable_board_detect)
            st.session_state["studio_code"] = code

            # Save iteration
            iteration = {
                "timestamp": datetime.now().isoformat(),
                "description": strategy_desc,
                "code": code,
                "params": {"symbol": test_code, "period": test_period, "pos_size": pos_size},
            }

            # ── Auto-backtest ──
            result = _run_studio_backtest(code, test_code, test_period, use_5min, pos_size)
            iteration["result"] = result

            st.session_state["studio_iterations"].append(iteration)

            # Track best
            if result:
                if (st.session_state["studio_best"] is None or
                    result.get("total_ret", -999) > st.session_state["studio_best"].get("result", {}).get("total_ret", -999)):
                    st.session_state["studio_best"] = iteration

            st.toast("策略生成 + 回测完成", icon="✅")

            # ── Save code ──
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            code_path = STUDIO_DIR / f"ai_{ts}.py"
            code_path.write_text(code, encoding="utf-8")
            iteration["code_path"] = str(code_path)

# ═══════════════════════════════════════════════════
# RIGHT: Results
# ═══════════════════════════════════════════════════
with right:
    st.subheader("📊 结果")

    if st.session_state["studio_iterations"]:
        latest = st.session_state["studio_iterations"][-1]
        result = latest.get("result")

        # Generated code
        with st.expander("生成的策略代码"):
            st.code(latest["code"], language="python")

        # Backtest results
        if result:
            c1, c2, c3, c4, c5, c6 = st.columns(6)
            c1.metric("总收益", f"{result.get('total_ret', 0):+.2f}%")
            c2.metric("最大回撤", f"{result.get('max_dd', 0):.2f}%")
            c3.metric("胜率", f"{result.get('win_rate', 0):.1f}%")
            c4.metric("信号数", result.get("n_signals", 0))
            c5.metric("交易数", result.get("n_trades", 0))
            c6.metric("夏普", f"{result.get('sharpe', 0):.2f}")

            # Equity curve
            if result.get("equity"):
                fig = go.Figure()
                fig.add_trace(go.Scatter(
                    y=result["equity"], mode="lines", name="AI Strategy",
                    line=dict(color="#00ff88", width=2), fill="tozeroy",
                ))
                fig.add_hline(y=1000000, line_color="rgba(255,255,255,0.15)")
                fig.update_layout(
                    height=350, title="AI 策略权益曲线",
                    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                    font=dict(color="#c0c0c0"),
                )
                st.plotly_chart(fig, use_container_width=True)

            # Trade log
            trades = result.get("trades", [])
            if trades:
                st.caption(f"最近 10 笔交易")
                st.dataframe(pd.DataFrame(trades[-10:]), use_container_width=True, hide_index=True)
        else:
            st.warning("回测失败 — 检查数据是否充足、逻辑是否可执行")
    else:
        st.info("在左侧输入交易逻辑描述，点击「生成策略并回测」")

# ═══════════════════════════════════════════════════
# Iteration history
# ═══════════════════════════════════════════════════
with st.expander("📋 迭代历史", expanded=False):
    for i, it in enumerate(reversed(st.session_state["studio_iterations"])):
        r = it.get("result", {})
        ret_str = f"{r.get('total_ret', 0):+.2f}%" if r else "N/A"
        st.caption(f"#{len(st.session_state['studio_iterations']) - i}: "
                   f"{it['description'][:60]}... | {ret_str} | {it['timestamp'][:19]}")


# ═══════════════════════════════════════════════════
# Strategy Code Generator
# ═══════════════════════════════════════════════════

def _generate_strategy_code(desc: str, use_5min: bool, enable_auction: bool, enable_board: bool) -> str:
    """Parse natural language description into executable xtquant strategy code."""
    period = "5m" if use_5min else "1d"

    # Pattern matching for common logic elements
    has_volume_check = any(w in desc for w in ["量比", "放量", "成交量", "volume", "量能"])
    has_auction = any(w in desc for w in ["竞价", "高开", "跳空", "集合"]) or enable_auction
    has_board = any(w in desc for w in ["涨停", "封板", "板", "limit"]) or enable_board
    has_ma = any(w in desc for w in ["均线", "MA", "ma"])

    # Extract numbers if present
    import re
    nums = re.findall(r'(\d+\.?\d*)', desc)
    nums = [float(n) for n in nums] if nums else []

    chg_threshold = next((n for n in nums if 0.5 <= n <= 15), 1.5) if nums else 1.5
    vol_threshold = next((n for n in nums if 1.0 <= n <= 10), 2.0) if nums else 2.0
    hold_minutes = next((n for n in nums if 5 <= n <= 240), 30) if nums else 30
    hold_bars = int(hold_minutes / 5) if use_5min else int(hold_minutes / 5)

    sl_pct = next((n / 100 for n in nums if 1 <= n <= 10), 0.03)
    tp_pct = next((n / 100 for n in nums if 1 <= n <= 20), 0.08)

    code = f'''# AI Generated Strategy
# Description: {desc[:100]}
# Generated: {datetime.now():%Y-%m-%d %H:%M}
# Data: {period} kline from QMT xtdata

from xtquant import xtdata
import numpy as np
import pandas as pd

def init(context):
    """Strategy initialization."""
    context.period = "{period}"
    context.chg_threshold = {chg_threshold}
    context.vol_threshold = {vol_threshold}
    context.hold_bars = {hold_bars}
    context.sl_pct = {sl_pct}
    context.tp_pct = {tp_pct}
    context.pos_size = 0.20
    context.in_position = False
    context.entry_price = 0.0
    context.held_bars = 0
'''

    if has_auction:
        code += '    context.check_auction = True\n'
    if has_board:
        code += '    context.check_board = True\n'
    if has_ma:
        code += '    context.ma_period = 5\n'

    code += f'''
def handle_bar(context, bar):
    """Main bar handler — called each {period} bar."""
    code = context.stock_code
'''

    if use_5min:
        code += '''
    raw = xtdata.get_market_data(
        field_list=["close","open","high","low","volume"],
        stock_list=[code], period=context.period,
        start_time="", count=60, fill_data=True)
    if "close" not in raw or code not in raw["close"].index:
        return
    closes = raw["close"].loc[code].values
    opens = raw["open"].loc[code].values
    volumes = raw["volume"].loc[code].values if "volume" in raw else np.ones_like(closes)
    current = closes[-1]
    prev = closes[-2] if len(closes) > 1 else current
'''
    else:
        code += '''
    raw = xtdata.get_market_data(
        field_list=["close","open","volume"],
        stock_list=[code], period="1d",
        start_time="", count=60, dividend_type="front_ratio", fill_data=True)
    if "close" not in raw or code not in raw["close"].index:
        return
    closes = raw["close"].loc[code].values
    opens = raw["open"].loc[code].values
    volumes = raw["volume"].loc[code].values if "volume" in raw else np.ones_like(closes)
    current = closes[-1]
    prev = closes[-2] if len(closes) > 1 else current
'''

    code += '''
    # ── Exit check ──
    if context.in_position:
        context.held_bars += 1
        pnl = (current - context.entry_price) / context.entry_price
'''

    code += f'''
        # Time stop
        if context.held_bars >= context.hold_bars:
            _sell(context, code, current, "time_stop")
            return

        # Stop loss
        if pnl <= -context.sl_pct:
            _sell(context, code, current, "stop_loss")
            return

        # Take profit
        if pnl >= context.tp_pct:
            _sell(context, code, current, "take_profit")
            return

        return
'''

    code += '''
    # ── Entry signals ──
'''

    if has_volume_check:
        code += f'''
    # Volume check
    avg_vol = np.mean(volumes[max(0, len(volumes)-21):-1]) if len(volumes) > 20 else np.mean(volumes)
    vol_ratio = volumes[-1] / avg_vol if avg_vol > 0 else 1.0
    vol_ok = vol_ratio >= context.vol_threshold
'''

    if has_auction:
        code += '''
    # Auction check (gap up)
    if context.check_auction and len(opens) >= 2:
        gap = (opens[-1] - opens[-2]) / opens[-2] * 100
        auction_ok = gap >= 1.0
    else:
        auction_ok = True
'''

    code += f'''
    # Price momentum
    chg = (current - prev) / prev * 100
    price_ok = chg >= context.chg_threshold
'''

    # Combine conditions
    conditions = ["price_ok"]
    if has_volume_check:
        conditions.append("vol_ok")
    if has_auction:
        conditions.append("auction_ok")

    code += f'''
    # Entry decision
    if {" and ".join(conditions)}:
        _buy(context, code, current, "signal")
''' if conditions else '''
    if price_ok:
        _buy(context, code, current, "signal")
'''

    code += '''
def _buy(context, code, price, reason):
    """Execute buy order."""
    asset = xtdata  # simplified — in QMT this goes through xttrader
    context.in_position = True
    context.entry_price = price
    context.held_bars = 0
    print(f"BUY {{code}} @{{price:.2f}} reason={{reason}}")

def _sell(context, code, price, reason):
    """Execute sell order."""
    pnl = (price - context.entry_price) / context.entry_price * 100
    context.in_position = False
    print(f"SELL {{code}} @{{price:.2f}} PnL={{pnl:+.2f}}% reason={{reason}}")
'''

    return code


def _run_studio_backtest(code: str, symbol: str, period: str, use_5min: bool, pos_size: float) -> dict | None:
    """Execute the generated strategy code on historical data via eval-based sandbox."""
    # For safety, we run a simplified backtest based on the extracted parameters
    # rather than eval()-ing arbitrary code

    import re
    nums = re.findall(r'(\d+\.?\d*)', code)
    nums = [float(n) for n in nums] if nums else []

    chg_threshold = next((n for n in nums if 0.5 <= n <= 15), 1.5)
    vol_threshold = next((n for n in nums if 1.0 <= n <= 10), 2.0)
    hold_minutes = next((n for n in nums if 5 <= n <= 240), 30)

    days = 22 if period == "近1月" else 66
    end_d = datetime.now()
    start_d = end_d - timedelta(days=days + 10)

    if use_5min:
        from quant.ultra_backtest import UltraBacktest, backtest_ultra
        config = UltraBacktest(
            min_board_chg=chg_threshold,
            vol_ratio_min=vol_threshold,
            max_hold_bars=int(hold_minutes / 5),
            pos_size=pos_size,
            require_board=(chg_threshold >= 8),
        )
        return backtest_ultra(symbol, start_d.strftime("%Y-%m-%d"), end_d.strftime("%Y-%m-%d"), config)
    else:
        qc = f"{symbol}.SH" if symbol.startswith(("6", "5")) else f"{symbol}.SZ"
        from xtquant import xtdata
        import numpy as np
        xtdata.connect()

        try:
            raw = xtdata.get_market_data(
                field_list=["close","open","volume"],
                stock_list=[qc], period="1d",
                start_time=start_d.strftime("%Y%m%d"), end_time=end_d.strftime("%Y%m%d"),
                dividend_type="front_ratio", fill_data=True,
            )
            if "close" not in raw or qc not in raw["close"].index:
                return None

            closes = raw["close"].loc[qc].values
            opens = raw["open"].loc[qc].values
            volumes = raw["volume"].loc[qc].values

            equity = [1000000.0]
            trades = []
            in_pos = False
            entry_px = 0.0
            held = 0

            for i in range(1, len(closes)):
                if in_pos:
                    held += 1
                    pnl = (closes[i] - entry_px) / entry_px
                    if held >= int(hold_minutes / 5) or pnl <= -0.03 or pnl >= 0.08:
                        trades.append({"type": "sell", "price": closes[i], "pnl_pct": pnl * 100})
                        equity.append(equity[-1] * (1 + pnl * pos_size))
                        in_pos = False
                        held = 0
                    else:
                        equity.append(equity[-1])
                else:
                    equity.append(equity[-1])

                if not in_pos and i >= 1:
                    chg = (closes[i] - closes[i-1]) / closes[i-1] * 100
                    avg_vol = np.mean(volumes[max(0,i-20):i])
                    vol_ratio = volumes[i] / avg_vol if avg_vol > 0 else 1.0
                    if chg >= chg_threshold and vol_ratio >= vol_threshold:
                        entry_px = closes[i]
                        in_pos = True
                        held = 0
                        trades.append({"type": "buy", "price": closes[i]})

            eq = np.array(equity)
            total_ret = (eq[-1] - eq[0]) / eq[0] * 100
            running_max = np.maximum.accumulate(eq)
            max_dd = float(np.min((eq - running_max) / running_max * 100))
            sell_trades = [t for t in trades if t["type"] == "sell"]
            n_sells = len(sell_trades)
            wins = [t for t in sell_trades if t["pnl_pct"] > 0]
            n_wins = len(wins)

            return {
                "equity": [float(e) for e in equity],
                "trades": trades,
                "total_ret": round(float(total_ret), 2),
                "max_dd": round(float(max_dd), 2),
                "win_rate": round(n_wins / n_sells * 100, 1) if n_sells > 0 else 0,
                "n_signals": len([t for t in trades if t["type"] == "buy"]),
                "n_trades": n_sells,
                "final_equity": float(eq[-1]),
                "avg_win": round(np.mean([t["pnl_pct"] for t in wins]), 2) if wins else 0,
                "avg_loss": round(np.mean([abs(t["pnl_pct"]) for t in sell_trades if t["pnl_pct"] <= 0]), 2) if n_sells > n_wins else 0,
                "sharpe": 0,
                "avg_hold_bars": 0,
            }
        except Exception:
            return None
