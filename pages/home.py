"""Home page — command center body."""
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from datetime import datetime


def render():
    # ── Header ───────────────────────────────────────
    col_title, col_time = st.columns([4, 1])
    with col_title:
        st.title("🐵 大圣AI交易团队 · Command Center")
        st.caption(f"三层架构 · 五虎将协作 · {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    with col_time:
        try:
            from xtquant import xtdata; xtdata.connect()
            codes = xtdata.get_stock_list_in_sector('沪深A股')
            from stock_monitor.broker.qmt.executor import get_asset as _ga
            a = _ga()
            qmt_status = "🟢 QMT已接入" if a else "🟡 行情已连"
            qmt_delta = f"{len(codes)}只"
        except:
            qmt_status = "🔴 QMT未接入"
            qmt_delta = "请启动QMT"
        st.metric("系统状态", qmt_status, qmt_delta)

    st.divider()

    # ── Row 1: 五虎将 Role Cards ─────────────────────
    st.subheader("🏰 第一层 · 大圣五虎将")

    # Check QMT connectivity once (avoid repeated queries)
    qmt_ok = False
    try:
        from xtquant import xtdata
        xtdata.connect()
        _test = xtdata.get_stock_list_in_sector('沪深A股')
        qmt_ok = len(_test) > 0
    except:
        pass

    # Fetch live market data for 观潮
    if qmt_ok:
        try:
            from stock_monitor.engine.live.realtime import get_market_breadth
            bre = get_market_breadth()
            up_cnt = bre.get("up", 0); dn_cnt = bre.get("down", 0)
            lim_up = bre.get("limit_up", 0); lim_dn = bre.get("limit_down", 0)
            mood = bre.get("boom_bust", 50)
            mood_label = "贪婪" if mood > 70 else "正常" if mood > 45 else "恐慌" if mood > 20 else "冰点"
            mood_status = '实时' if bre.get('total',0) > 0 else '等待首笔'
        except:
            up_cnt = dn_cnt = lim_up = lim_dn = 0; mood = 50
            mood_label = "加载中"; mood_status = '等待数据'
    else:
        up_cnt = dn_cnt = lim_up = lim_dn = 0; mood = 50
        mood_label = "QMT未连"; mood_status = '请启动QMT'

    # Fetch position/account for 守正
    if qmt_ok:
        try:
            from stock_monitor.broker.qmt.executor import get_asset, get_positions
            asset = get_asset()
            pos = get_positions()
            if asset:
                risk_status = f"{asset['total_asset']:,.0f} | {len(pos)}持仓"
            else:
                risk_status = '模拟盘'
        except:
            risk_status = "交易待连"
    else:
        risk_status = "QMT未连"

    roles = st.columns(5)

    with roles[0]:
        st.markdown(f"""
        <div class="role-card" style="cursor:pointer" onclick="window.location.href='/live'">
          <div class="role-icon">🌊</div>
          <div class="role-title">观潮 · 情绪大师</div>
          <div class="role-desc">涨{up_cnt} 跌{dn_cnt} | 涨停{lim_up}</div>
          <div class="role-desc">跌停{lim_dn} | {mood_label}</div>
          <br><small>{'✅ ' + mood_status if qmt_ok else '🔴 ' + mood_status}</small>
        </div>
        """, unsafe_allow_html=True)

    with roles[1]:
        st.markdown(f"""
        <div class="role-card" style="cursor:pointer" onclick="window.location.href='/ultra'">
          <div class="role-icon">🔍</div>
          <div class="role-title">追踪 · 游资猎手</div>
          <div class="role-desc">龙虎榜 · 涨停板监控</div>
          <div class="role-desc">盘中动量 · 异动预警</div>
          <br><small>{'✅ 超短已就绪' if qmt_ok else '🔴 QMT未连'}</small>
        </div>
        """, unsafe_allow_html=True)

    with roles[2]:
        st.markdown(f"""
        <div class="role-card" style="border:2px solid #6366f1;cursor:pointer" onclick="window.location.href='/command'">
          <div class="role-icon">📐</div>
          <div class="role-title">观澜 · 技术军师</div>
          <div class="role-desc">缠论中枢 · 主升浪</div>
          <div class="role-desc">援军战法 · 网格交易</div>
          <br><small>✅ 三策略 · 8游资战法</small>
        </div>
        """, unsafe_allow_html=True)

    try:
        from quant.policy_data import get_impact_summary
        ps = get_impact_summary()
        policy_text = f"高影响{ps['high_impact']}条 | {ps['total']}条"
        policy_latest = ps['latest'][:30] + ('...' if len(ps['latest']) > 30 else '')
        policy_status = '✅ 已接入' if ps['total'] > 0 else '🟡 采集中'
    except:
        policy_text = "宏观政策 · 行业新闻"
        policy_latest = "事件驱动 · 影响评估"
        policy_status = '🟡 采集中'

    with roles[3]:
        st.markdown(f"""
        <div class="role-card" style="cursor:pointer" onclick="window.location.href='/policy'">
          <div class="role-icon">📡</div>
          <div class="role-title">听风 · 政策风向</div>
          <div class="role-desc">{policy_text}</div>
          <div class="role-desc" style="font-size:11px;color:#888">{policy_latest}</div>
          <br><small>{policy_status}</small>
        </div>
        """, unsafe_allow_html=True)

    with roles[4]:
        st.markdown(f"""
        <div class="role-card" style="border:2px solid #10b981;cursor:pointer" onclick="window.location.href='/monitor'">
          <div class="role-icon">🛡️</div>
          <div class="role-title">守正 · 风控官</div>
          <div class="role-desc">仓位管理 · 止损止盈</div>
          <div class="role-desc">{risk_status}</div>
          <br><small>✅ 风控+回测已就绪</small>
        </div>
        """, unsafe_allow_html=True)

    st.divider()

    # ── Row 2: 观澜 — Strategy Quick Launch ──────────
    st.subheader("📐 观澜 · 策略工坊")

    strat_cols = st.columns(4)

    with strat_cols[0]:
        st.markdown("""
        <div class="role-card" style="border-left: 4px solid #6366f1;">
          <div class="role-title">🏰 援军战法</div>
          <div class="role-desc">连板断板追踪<br>撤军线三档管理<br>盈亏比 ≥ 2.0</div>
        </div>
        """, unsafe_allow_html=True)
        if st.button("进入援军战法", key="btn_retreat", use_container_width=True):
            st.switch_page("pages/retreat.py")

    with strat_cols[1]:
        st.markdown("""
        <div class="role-card" style="border-left: 4px solid #10b981;">
          <div class="role-title">🌊 主升浪</div>
          <div class="role-desc">盘整突破检测<br>放量确认 & MA排列<br>出场策略内置</div>
        </div>
        """, unsafe_allow_html=True)
        if st.button("进入主升浪", key="btn_wave", use_container_width=True):
            st.switch_page("pages/main_wave.py")

    with strat_cols[2]:
        st.markdown("""
        <div class="role-card" style="border-left: 4px solid #f59e0b;">
          <div class="role-title">🔍 缠论筛选器</div>
          <div class="role-desc">中枢识别 + 买卖点<br>四维评分引擎<br>网格参数生成</div>
        </div>
        """, unsafe_allow_html=True)
        if st.button("进入筛选器", key="btn_screen", use_container_width=True):
            st.switch_page("pages/screener.py")

    with strat_cols[3]:
        st.markdown("""
        <div class="role-card" style="border-left: 4px solid #ef4444;">
          <div class="role-title">🎯 指挥中心</div>
          <div class="role-desc">三策略信号汇总<br>统一信号面板<br>一键对比决策</div>
        </div>
        """, unsafe_allow_html=True)
        if st.button("进入指挥中心", key="btn_cmd", use_container_width=True):
            st.switch_page("pages/command.py")

    st.divider()

    # ── Row 3: 守正 — Risk & Performance ─────────────
    st.subheader("🛡️ 守正 · 风控 & 绩效")

    risk_cols = st.columns(3)

    with risk_cols[0]:
        st.markdown("""
        <div class="role-card" style="border-left: 4px solid #06b6d4;">
          <div class="role-title">📊 策略回测</div>
          <div class="role-desc">Walk-Forward 历史验证<br>胜率 · 盈亏比 · 夏普<br>三策略对比分析</div>
        </div>
        """, unsafe_allow_html=True)
        if st.button("进入回测", key="btn_backtest", use_container_width=True):
            st.switch_page("pages/backtest.py")

    with risk_cols[1]:
        st.markdown("""
        <div class="role-card" style="border-left: 4px solid #8b5cf6;">
          <div class="role-title">📈 市场概览</div>
          <div class="role-desc">全市场股票列表<br>市值分布 · 交易所分布<br>数据源: baostock</div>
        </div>
        """, unsafe_allow_html=True)
        if st.button("进入概览", key="btn_dash", use_container_width=True):
            st.switch_page("pages/dashboard.py")

    with risk_cols[2]:
        st.markdown("""
        <div class="role-card" style="border-left: 4px solid #ec4899;">
          <div class="role-title">🤖 模型训练</div>
          <div class="role-desc">LightGBM 滚动训练<br>24因子 · 3标签<br>Walk-Forward 优化</div>
        </div>
        """, unsafe_allow_html=True)
        if st.button("进入训练", key="btn_train", use_container_width=True):
            st.switch_page("pages/training.py")

    # ── Row 4: System Status ─────────────────────────
    st.divider()
    st.subheader("📡 系统状态")

    status_cols = st.columns(4)
    try:
        from xtquant import xtdata; xtdata.connect()
        from stock_monitor.broker.qmt.executor import get_asset as _ga2
        asset = _ga2()
        qmt_label = "🟢 已接入" if asset else "🟡 行情"
        qmt_detail = f"¥{asset['total_asset']:,.0f}" if asset else "交易待连"
    except:
        qmt_label = "🔴 未接入"
        qmt_detail = "请启动QMT"

    with status_cols[0]:
        st.metric("数据源", "QMT xtdata", "日线+5min+1min")
    with status_cols[1]:
        st.metric("QMT状态", qmt_label, qmt_detail)
    with status_cols[2]:
        st.metric("活跃策略", "3个", "Retreat/Wave/Chan")
    with status_cols[3]:
        st.metric("回测引擎", "v2 · Walk-Forward", "True OOS")

    # ── Footer ───────────────────────────────────────
    st.divider()
    st.caption("大圣AI交易团队 · 三层架构 · QMT就绪 | 数据: baostock | 引擎: Qlib + LightGBM | UI: Streamlit")
