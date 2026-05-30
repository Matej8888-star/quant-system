"""Individual stock K-line chart and factor analysis."""
import sys
sys.path.insert(0, ".")

import streamlit as st
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from quant.qmt_reader import get, codes, get_stock_list

st.set_page_config(page_title="Stock Detail", page_icon="📉", layout="wide")
st.title("Stock Detail")

stocks = get_stock_list()
if stocks is None or stocks.empty:
    st.warning("No stock data available.")
    st.stop()

name_map = dict(zip(stocks["code"].astype(str), stocks["name"].astype(str)))
all_codes = codes()
if not all_codes:
    st.warning("No kline data. Run 'python cli.py convert' first.")
    st.stop()

selected = st.selectbox(
    "Select stock",
    all_codes,
    format_func=lambda c: f"{c} — {name_map.get(c, '?')}",
)

df = get(selected)
if df is None:
    st.warning(f"No data for {selected}")
    st.stop()

ma_periods = st.multiselect("Moving Averages", [5, 10, 20, 60], default=[5, 20])

fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.7, 0.3], vertical_spacing=0.05)

fig.add_trace(go.Candlestick(
    x=df["date"], open=df["open"], high=df["high"],
    low=df["low"], close=df["close"], name="Price",
), row=1, col=1)

for p in ma_periods:
    ma = df["close"].rolling(p).mean()
    fig.add_trace(go.Scatter(x=df["date"], y=ma, name=f"MA{p}", line=dict(width=1)), row=1, col=1)

fig.add_trace(go.Bar(
    x=df["date"], y=df["volume"], name="Volume",
    marker=dict(color="rgba(100,100,100,0.5)"),
), row=2, col=1)

fig.update_layout(
    title=f"{selected} — {name_map.get(selected, '')}",
    xaxis_rangeslider_visible=False, height=700, showlegend=True,
)
fig.update_xaxes(title="", row=2, col=1)
fig.update_yaxes(title="Price", row=1, col=1)
fig.update_yaxes(title="Volume", row=2, col=1)

st.plotly_chart(fig, use_container_width=True)

col1, col2, col3 = st.columns(3)
latest = df.iloc[-1]
col1.metric("Latest Close", f"{latest['close']:.2f}")
col2.metric("Volume", f"{latest['volume']:.0f}")
col3.metric("Amount", f"{latest['amount']:.0f}")
