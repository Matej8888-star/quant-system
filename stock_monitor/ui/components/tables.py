"""Reusable table components."""
import streamlit as st
import pandas as pd


def render_trade_table(trades_df: pd.DataFrame):
    if trades_df.empty:
        st.info("No trades.")
        return
    display = trades_df[["code", "name", "strategy", "entry_date", "entry_price", "exit_date", "exit_price", "exit_reason", "pnl_pct", "hold_days", "is_win"]].copy()
    display["entry_date"] = display["entry_date"].str[:10]
    display["exit_date"] = display["exit_date"].str[:10]
    display["pnl_pct"] = display["pnl_pct"].apply(lambda x: f"{x:+.2f}%")
    st.dataframe(display, use_container_width=True, hide_index=True)
