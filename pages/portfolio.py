"""Backtest results viewer."""
import sys
sys.path.insert(0, ".")

import pickle
from pathlib import Path

import streamlit as st
import pandas as pd
import plotly.graph_objects as go

from quant.config import RESULTS_DIR

st.set_page_config(page_title="Portfolio", page_icon="💰", layout="wide")
st.title("Backtest Results")

result_dirs = sorted(RESULTS_DIR.glob("backtest_*"), reverse=True) if RESULTS_DIR.exists() else []
if not result_dirs:
    st.info("No backtest results yet. Run 'python cli.py backtest' first.")
    st.stop()

selected = st.selectbox("Select backtest run", result_dirs, format_func=lambda d: d.name)

indicator_file = selected / "indicator.pkl"
portfolio_file = selected / "portfolio_metric.pkl"

if not portfolio_file.exists():
    st.warning("No portfolio metrics found.")
    st.stop()

with open(portfolio_file, "rb") as f:
    metrics = pickle.load(f)

if isinstance(metrics, dict):
    for key, df in metrics.items():
        if isinstance(df, pd.DataFrame) and "value" in df.columns:
            st.subheader(f"{key} — Equity Curve")
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=df.index, y=df["value"],
                mode="lines", name=key,
                fill="tozeroy", fillcolor="rgba(50,150,255,0.15)",
            ))
            fig.update_layout(height=400, xaxis_title="Date", yaxis_title="Value")
            st.plotly_chart(fig, use_container_width=True)

            returns = df["value"].pct_change().dropna()
            ann_return = returns.mean() * 252
            ann_vol = returns.std() * (252 ** 0.5)
            sharpe = ann_return / ann_vol if ann_vol > 0 else 0
            max_dd = (df["value"] / df["value"].cummax() - 1).min()

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Annual Return", f"{ann_return:.2%}")
            c2.metric("Annual Vol", f"{ann_vol:.2%}")
            c3.metric("Sharpe Ratio", f"{sharpe:.2f}")
            c4.metric("Max Drawdown", f"{max_dd:.2%}")
else:
    st.write(metrics)
