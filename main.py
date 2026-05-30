"""大圣AI交易团队 — Command Center."""
import sys
sys.path.insert(0, ".")
import streamlit as st

st.set_page_config(
    page_title="大圣AI · Command Center",
    page_icon="🐵",
    layout="wide",
    initial_sidebar_state="expanded",
)

from stock_monitor.ui.theme import apply_theme
apply_theme()

# Delegate to home page
from pages.home import render
render()
