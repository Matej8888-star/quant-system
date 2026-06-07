"""Strategy Dashboard — Plotly charts + KPI cards."""
import streamlit as st
import pandas as pd
from datetime import datetime


def render_dashboard():
    """Render the strategy performance dashboard tab."""
    st.header("📊 策略统计仪表盘")

    time_range = st.selectbox("时间范围", ["近1个月","近3个月","近6个月","近1年","全部"], key="tr")

    from history import load_history
    hdf = load_history()
    if hdf.empty:
        st.info("暂无历史数据。运行一次全量扫描后自动生成统计图表。")
        return

    now = pd.Timestamp.now()
    tr_map = {"近1个月": 30, "近3个月": 90, "近6个月": 180, "近1年": 365}
    if time_range in tr_map:
        cutoff = now - pd.Timedelta(days=tr_map[time_range])
        hdf = hdf[hdf['scan_time'] >= cutoff]

    total = len(hdf)
    dragon_df = hdf[hdf['strategy'] == '龙回潮']
    vcp_df = hdf[hdf['strategy'] == 'VCP']

    # KPI cards
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("总信号数", total)
    c2.metric("龙回潮", len(dragon_df))
    c3.metric("VCP", len(vcp_df))
    avg_score = hdf['score'].mean() if not hdf.empty else 0
    c4.metric("平均评分", f"{avg_score:.1f}")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("龙回潮均分", f"{dragon_df['score'].mean():.1f}" if not dragon_df.empty else "N/A")
    c2.metric("VCP均分", f"{vcp_df['score'].mean():.1f}" if not vcp_df.empty else "N/A")
    c3.metric("最大市值", f"{hdf['market_cap'].max():.0f}亿" if not hdf.empty else "N/A")
    c4.metric("最小市值", f"{hdf['market_cap'].min():.0f}亿" if not hdf.empty else "N/A")

    # Monthly chart
    st.subheader("月度信号数量")
    hdf['month'] = hdf['scan_time'].dt.strftime('%Y-%m')
    monthly = hdf.groupby(['month','strategy']).size().unstack(fill_value=0)
    if not monthly.empty:
        import plotly.express as px
        monthly = monthly.reset_index()
        cols = [c for c in ['龙回潮','VCP'] if c in monthly.columns]
        if cols:
            fig = px.bar(monthly, x='month', y=cols, barmode='group',
                         title="月度信号分布", labels={'value':'信号数','month':'月份','variable':'策略'})
            st.plotly_chart(fig, use_container_width=True)

    # Score distribution
    st.subheader("评分分布")
    if not hdf.empty:
        import plotly.express as px
        fig = px.histogram(hdf, x='score', color='strategy', nbins=20,
                           title="信号评分分布", labels={'score':'评分','count':'数量'})
        st.plotly_chart(fig, use_container_width=True)

    # Score trend
    st.subheader("评分趋势")
    hdf['date'] = hdf['scan_time'].dt.date
    daily_score = hdf.groupby(['date','strategy'])['score'].mean().unstack(fill_value=0).reset_index()
    y_cols = [c for c in ['龙回潮','VCP'] if c in daily_score.columns]
    if y_cols:
        import plotly.express as px
        fig = px.line(daily_score, x='date', y=y_cols,
                      title="每日平均评分趋势", labels={'date':'日期','value':'平均评分','variable':'策略'})
        fig.add_hline(y=70, line_dash="dash", line_color="gray", annotation_text="70分线")
        st.plotly_chart(fig, use_container_width=True)
