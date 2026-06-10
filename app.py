"""AI自动化学习系统 - Chokepoint Theory + QMT"""
import streamlit as st
from datetime import datetime

from ui_shell import inject_style, render_sidebar, render_header, render_metrics, render_table, render_download, render_charts, render_cp_summary
from qmt_client import fetch_spot, QMT_AVAILABLE
from strategy_engine import run_pipeline

st.set_page_config(page_title="AI自动化学习系统", page_icon="📈", layout="wide", initial_sidebar_state="expanded")
inject_style()

# ── QMT 初始化 ──
from config import QMT_CONFIG

DATA_MODE = QMT_CONFIG.get("DATA_MODE", "mock")
qmt_connected = False

if DATA_MODE in ("qmt", "mixed"):
    try:
        from src.qmt_real_client import qmt_real
        if qmt_real.connected:
            qmt_connected = True
            if QMT_CONFIG.get("SUBSCRIBE_ON_START"):
                codes = qmt_real.fetch_all_stocks()[:500]
                qmt_real.subscribe(codes)
        elif DATA_MODE == "qmt":
            st.sidebar.error("QMT连接失败，请确认XtMiniQmt.exe已启动")
    except Exception as e:
        if DATA_MODE == "qmt":
            st.sidebar.error(f"QMT初始化异常: {e}")

DATA_SOURCE_LABEL = "QMT" if qmt_connected else ("混合" if DATA_MODE == "mixed" else "Mock")

def main():
    tab1, tab2 = st.tabs(["📡 选股面板", "📊 策略回测"])

    with tab1:
        params = render_sidebar()
        source = DATA_SOURCE_LABEL
        render_header(source)

        @st.cache_data(ttl=60, show_spinner=False)
        def _get(): return fetch_spot()

        with st.spinner(f"从{source}获取数据..."): raw = _get()
        if raw is None or raw.empty:
            st.error("❌ 数据获取失败"); st.info("💡 无需QMT，Mock模式自动运行"); return

        with st.spinner("计算Chokepoint评分..."): scored = run_pipeline(raw)
        if scored.empty: st.warning("评分后为空"); return

        display = scored.head(params["top_n"])
        render_metrics(display)
        st.markdown("---")
        render_table(display)
        st.markdown("---")
        render_download(display)
        render_charts(display)
        render_cp_summary(display)

    with tab2:
        st.subheader("📊 策略回测验证")
        st.caption("龙头低吸 + 竞价弱转强 | Mock数据回测")
        if st.button("🚀 运行回测", type="primary"):
            with st.spinner("回测中 (80只股票 x 180天)..."):
                from backtest_run import generate_mock_data, BacktestEngine, dip_strategy, auction_strategy
                data = generate_mock_data(80, 180)
                e1 = BacktestEngine(); r1 = e1.run(data, dip_strategy)
                e2 = BacktestEngine(); r2 = e2.run(data, auction_strategy)

                c1, c2 = st.columns(2)
                with c1:
                    st.metric("龙头低吸 胜率", f"{r1['win_rate']}%")
                    st.metric("交易笔数", r1['sell_trades'])
                    st.metric("总盈亏", f"{r1['total_pnl']:+,.0f}")
                with c2:
                    st.metric("竞价弱转强 胜率", f"{r2['win_rate']}%")
                    st.metric("交易笔数", r2['sell_trades'])
                    st.metric("总盈亏", f"{r2['total_pnl']:+,.0f}")

                dip_ok = 55 <= r1['win_rate'] <= 80
                auc_ok = 60 <= r2['win_rate'] <= 75
                if dip_ok and auc_ok:
                    st.success("✅ 双策略胜率达标")
                else:
                    st.warning("⚠ 需调整策略参数")
        else:
            st.info("点击按钮运行180天Mock回测")

    st.markdown("---")
    st.caption(f"AI自动化学习系统 v2.0 | Chokepoint Theory | 数据:{DATA_SOURCE_LABEL} | 更新:{datetime.now():%Y-%m-%d %H:%M:%S}")

if __name__ == "__main__":
    main()
