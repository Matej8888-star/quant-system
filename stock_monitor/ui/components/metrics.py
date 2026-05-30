"""Reusable metrics display."""
import streamlit as st


def render_metrics_row(metrics: dict, columns: int = 6):
    cols = st.columns(columns)
    items = list(metrics.items())
    for i, col in enumerate(cols):
        if i < len(items):
            k, v = items[i]
            col.metric(k, v)
