"""Market overview dashboard."""
import sys
sys.path.insert(0, ".")

import streamlit as st
import pandas as pd

from quant.qmt_reader import get_stock_list

st.set_page_config(page_title="Dashboard", page_icon="📊", layout="wide")
st.title("Market Overview")

stocks = get_stock_list()
if stocks is None or stocks.empty:
    st.warning("No stock data available. Run data fetch first.")
    st.stop()

total = len(stocks)
has_mv = "total_mv" in stocks.columns and stocks["total_mv"].notna().any()
total_mv = stocks["total_mv"].sum() / 1e12 if has_mv else None

col1, col2, col3 = st.columns(3)
col1.metric("Total Stocks", f"{total:,}")
if total_mv:
    col2.metric("Total Market Cap", f"{total_mv:.2f}T CNY")
    col3.metric("Avg Market Cap", f"{stocks['total_mv'].mean()/1e8:.1f}B CNY")
else:
    col2.metric("Data Source", "baostock")

if "name" in stocks.columns:
    st.subheader("Stock List")
    show_cols = ["code", "name"]
    if has_mv:
        show_cols.extend(["total_mv", "float_mv"])
    top = stocks.nlargest(20, "total_mv") if has_mv else stocks.head(20)
    top = top[show_cols]
    if has_mv:
        top["total_mv"] = (top["total_mv"] / 1e8).round(1)
        top["float_mv"] = (top["float_mv"] / 1e8).round(1)
    top.columns = ["Code", "Name", "Total MV (B)", "Float MV (B)"][:len(show_cols)]
    st.dataframe(top, use_container_width=True, hide_index=True)

if "code" in stocks.columns:
    st.subheader("Exchange Distribution")
    sh_count = sum(1 for c in stocks["code"].astype(str) if c[:1] == "6")
    sz_count = total - sh_count
    st.bar_chart(pd.DataFrame({"Shanghai": [sh_count], "Shenzhen": [sz_count]}, index=["Stocks"]))
