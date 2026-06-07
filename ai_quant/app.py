"""AI Quant System — Chokepoint Theory Stock Screener.

Run: streamlit run app.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime

from config import DISPLAY_COLUMNS, TIER_THRESHOLDS
from data_fetcher import DataFetcher
from stock_screener import StockScreener

# ── Page Config ──
st.set_page_config(
    page_title="AI量化 · Chokepoint选股",
    page_icon="🔍",
    layout="wide",
)

st.title("🔍 AI量化选股系统 · Chokepoint Theory")
st.caption(f"产业链瓶颈评分 | QMT + Mock 双模式 | {datetime.now():%Y-%m-%d %H:%M}")

# ── Initialize ──
@st.cache_resource
def init_system():
    fetcher = DataFetcher()
    screener = StockScreener()

    # Try loading financials for Chokepoint scoring
    try:
        fin = fetcher.get_financials()
        mock_codes = list(range(600000, 600500))
        if fin is not None and len(fin) > 100:
            screener.load_scoring_data(fin, {}, mock_codes)
        else:
            screener.load_mock_scores()
    except Exception:
        screener.load_mock_scores()

    return fetcher, screener

fetcher, screener = init_system()

# ── Sidebar Controls ──
st.sidebar.header("筛选条件")

data_mode = st.sidebar.radio("数据源", ["QMT实盘", "Mock模拟"], index=0)
use_mock = data_mode == "Mock模拟"

min_score = st.sidebar.slider("主线评分下限", 0, 100, 30)
tier_filter = st.sidebar.multiselect(
    "护城河等级",
    ["S-深护城河", "A-宽护城河", "B-窄护城河", "C-无护城河", "D-普通"],
    default=["S-深护城河", "A-宽护城河", "B-窄护城河"],
)

st.sidebar.divider()
st.sidebar.metric("QMT状态", "🟢 在线" if fetcher.qmt_available else "🟡 Mock")
st.sidebar.caption("QMT不可用时自动回退Mock数据")

refresh = st.sidebar.button("🔄 刷新数据", type="primary", use_container_width=True)

# ── Main Content ──
st.divider()

# Load data
if use_mock or not fetcher.qmt_available:
    screener.load_mock_scores()  # Inject mock Chokepoint scores
    stock_data = screener.get_mock_data()
else:
    stock_data = fetcher.load_data()

# Score and screen
df = screener.screen(stock_data)

# Apply filters
tier_map = {"S-深护城河": "S", "A-宽护城河": "A", "B-窄护城河": "B", "C-无护城河": "C", "D-普通": "D"}
allowed_tiers = [tier_map[t] for t in tier_filter]
df = df[df["_tier"].isin(allowed_tiers)]
df = df[df["_score"] >= min_score]

# ── Display Table ──
st.subheader(f"选股结果 ({len(df)} 只)")

# Color styling function
def color_tier(val):
    """Color code by Chokepoint tier."""
    colors = {
        "S": "background-color: #ff6b6b; color: white; font-weight: bold",
        "A": "background-color: #ffa502; color: white",
        "B": "background-color: #ffd43b",
        "C": "background-color: #f0f0f0",
        "D": "background-color: #fafafa",
    }
    return colors.get(val, "")

def color_observation(val):
    """Red highlight for key observation patterns."""
    if "超跌" in str(val) or "低位" in str(val):
        return "color: #ff4444; font-weight: bold"
    if "高位" in str(val):
        return "color: #ff8888"
    return ""

# Build display DataFrame
display_cols = [c for c in DISPLAY_COLUMNS if c in df.columns]
display_df = df[display_cols].copy()

# Style the table
styled = display_df.style

# Color the 主线评分 column by tier
tier_col_idx = display_cols.index("主线评分") if "主线评分" in display_cols else -1
if tier_col_idx >= 0:
    styled = styled.applymap(
        lambda x: "",  # Default
        subset=["主线评分"],
    )

# Apply red color to observation logic column
if "观察逻辑" in display_cols:
    styled = styled.map(color_observation, subset=["观察逻辑"])

# Show main score as bar chart
st.bar_chart(df.set_index("代码")["_score"].head(30), height=200)

# ── Data Table ──
st.dataframe(
    display_df,
    use_container_width=True,
    hide_index=True,
    height=600,
    column_config={
        "代码": st.column_config.TextColumn(width="small"),
        "名称": st.column_config.TextColumn(width="small"),
        "主线评分": st.column_config.NumberColumn(width="small", format="%d"),
        "观察逻辑": st.column_config.TextColumn(width="large"),
    },
)

# ── Tier Legend ──
st.divider()
st.subheader("护城河等级说明")
cols = st.columns(5)
legend = [
    ("S 深护城河", "≥75分", "#ff6b6b"),
    ("A 宽护城河", "60-74分", "#ffa502"),
    ("B 窄护城河", "45-59分", "#ffd43b"),
    ("C 无护城河", "30-44分", "#e0e0e0"),
    ("D 普通公司", "<30分", "#f5f5f5"),
]
for col, (name, score_range, color) in zip(cols, legend):
    col.markdown(
        f"<div style='background:{color};padding:8px;border-radius:8px;text-align:center'>"
        f"<b>{name}</b><br>{score_range}</div>",
        unsafe_allow_html=True,
    )

# ── Scoring Formula ──
st.divider()
st.subheader("Chokepoint Theory 评分公式")
st.code("""
主线评分 = 毛利率分 + ROE分 + 行业排名分 + 营收增速分

毛利率:  ≥80%→30  ≥60%→25  ≥40%→20  ≥30%→15  ≥20%→10  ≥10%→5
ROE:      ≥30%→25  ≥20%→20  ≥15%→15  ≥10%→10  ≥5%→5
行业排名: Top5%→25  Top10%→20  Top20%→15  Top50%→10
营收增速: ≥50%→20  ≥30%→15  ≥20%→10  ≥10%→5  ≥0%→3

满分100。按照Chokepoint Theory查表打分，非随机数。
""", language=None)

st.caption(f"AI量化选股系统 v1.0 | QMT {'在线' if fetcher.qmt_available else 'Mock模式'} | {datetime.now():%Y-%m-%d %H:%M}")
