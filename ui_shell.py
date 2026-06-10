"""UI组件"""
import streamlit as st
import plotly.express as px
from config import DISPLAY_COLS

def inject_style():
    st.markdown("""
    <style>
    .main-title {font-size:1.5rem!important;font-weight:700!important;color:#1a1a1a!important}
    .sub-title {font-size:0.875rem!important;color:#6c757d!important}
    </style>
    """, unsafe_allow_html=True)

def render_sidebar():
    with st.sidebar:
        st.title("📈 导航")
        st.markdown("---")
        st.subheader("观察池控制")
        if st.button("🔄 刷新数据", use_container_width=True): st.rerun()
        st.markdown("---")
        st.subheader("设置")
        top_n = st.slider("显示数量", 5, 50, 20, key="top_n")
        st.markdown("---")
        st.subheader("策略参数")
        st.slider("低位阈值", 50, 100, 80, key="low_min")
        st.slider("量比最小", 1.0, 3.0, 1.2, 0.1, key="vr_min")
        st.slider("最大涨幅%", 3.0, 10.0, 5.0, 0.5, key="chg_max")
        st.markdown("---")
        st.info("📡 数据源: QMT/Mock")
    return {"top_n": top_n}

def render_header(source: str = "Mock"):
    st.markdown(f'<div class="main-title">🌱 已启动低位准爆发观察池 <span style="background:linear-gradient(135deg,#667eea,#764ba2);color:white;padding:2px 8px;border-radius:4px;font-size:0.7rem">{source}</span></div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-title">偏向：低位、量比放大、刚启动、未大幅拉高、主线和资金共振。</div>', unsafe_allow_html=True)
    st.markdown("---")

def render_metrics(df):
    if df.empty: return
    cols = st.columns(5)
    metrics = [("观察标的数", len(df)), ("平均启动分", f"{df['底部启动分'].mean():.1f}"),
               ("平均AI得分", f"{df['建议买入AI得分'].mean():.1f}"),
               ("试盘启动", int((df['启动类型']=='低位试盘启动').sum())), ("平均量比", f"{df['量比'].mean():.2f}")]
    for c, (l, v) in zip(cols, metrics):
        with c: st.metric(l, v)

def _style(styler):
    if "观察逻辑" in styler.columns: styler = styler.map(lambda x: 'color:#dc3545;font-weight:500', subset=["观察逻辑"])
    if "主力价格（买入价格）" in styler.columns: styler = styler.map(lambda x: 'background:#fff3cd;font-weight:600;color:#856404', subset=["主力价格（买入价格）"])
    if "仓位建议" in styler.columns: styler = styler.map(lambda x: 'color:#fd7e14;font-weight:600' if '轻仓' in str(x) else 'color:#6c757d', subset=["仓位建议"])
    return styler

def render_table(df):
    st.subheader("📋 观察池列表")
    if df.empty: return st.warning("暂无数据")
    from streamlit.column_config import NumberColumn
    cols = [c for c in DISPLAY_COLS if c in df.columns]
    disp = df[cols].copy()
    conf = {}
    for c in ["底部启动分","建议买入AI得分","主力价格（买入价格）","最新价"]:
        if c in disp: conf[c] = NumberColumn(format="%.2f")
    if "涨跌幅" in disp: conf["涨跌幅"] = NumberColumn(format="%.3f")
    if "量比" in disp: conf["量比"] = NumberColumn(format="%.2f")
    try:
        st.dataframe(disp.style.pipe(_style), column_config=conf, use_container_width=True, height=min(600, 45+len(disp)*38), hide_index=True)
    except:
        st.dataframe(disp, column_config=conf, use_container_width=True, height=min(600, 45+len(disp)*38), hide_index=True)

def render_download(df):
    from datetime import datetime
    c1, c2 = st.columns(2)
    with c1:
        csv = df.to_csv(index=False).encode("utf-8-sig")
        st.download_button("📥 下载CSV", csv, f"watch_pool_{datetime.now():%Y%m%d_%H%M}.csv", "text/csv", use_container_width=True)
    with c2:
        st.button("🧠 自学习", disabled=True, help="Phase2", use_container_width=True)

def render_charts(df):
    st.markdown("---"); st.subheader("📊 数据分析")
    c1, c2 = st.columns(2)
    with c1:
        if "名称" in df.columns and "底部启动分" in df.columns and len(df) > 0:
            fig = px.bar(df.head(min(10, len(df))), x="名称", y="底部启动分", title="Top10 底部启动分", color="底部启动分", color_continuous_scale="RdYlGn", text_auto=".1f")
            fig.update_layout(height=350, showlegend=False, xaxis_tickangle=-30)
            st.plotly_chart(fig, use_container_width=True, key="bar")
    with c2:
        if all(c in df.columns for c in ["量比","涨跌幅","底部启动分"]):
            fig = px.scatter(df, x="量比", y="涨跌幅", size="底部启动分", color="建议买入AI得分" if "建议买入AI得分" in df.columns else None, hover_data=["名称","产业链"] if "产业链" in df.columns else ["名称"], title="量比 vs 涨跌幅", color_continuous_scale="Viridis")
            fig.update_layout(height=350)
            st.plotly_chart(fig, use_container_width=True, key="scatter")

def render_cp_summary(df):
    if "产业链" not in df.columns or df.empty: return
    st.markdown("---"); st.subheader("🔗 Chokepoint分布")
    c1, c2 = st.columns([1, 2])
    with c1:
        cp = df["产业链"].value_counts().head(8)
        fig = px.pie(values=cp.values, names=cp.index, title="产业链占比", hole=0.4)
        fig.update_layout(height=300, showlegend=False)
        fig.update_traces(textposition="inside", textinfo="label+percent")
        st.plotly_chart(fig, use_container_width=True, key="pie")
    with c2:
        avg = df.groupby("产业链")["底部启动分"].mean().sort_values(ascending=False).head(8)
        fig = px.bar(x=avg.index, y=avg.values, title="各产业链平均启动分", color=avg.values, color_continuous_scale="RdYlGn")
        fig.update_layout(height=300, showlegend=False)
        st.plotly_chart(fig, use_container_width=True, key="cpbar")
