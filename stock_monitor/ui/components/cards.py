"""Reusable card components."""
import streamlit as st


def render_role_card(icon: str, title: str, desc_lines: list[str], status: str, border_color: str = "", on_click: str = ""):
    border_style = f"border:2px solid {border_color};" if border_color else ""
    onclick_attr = f'onclick="window.location.href=\'{on_click}\'"' if on_click else ""
    desc_html = "<br>".join(f'<div class="role-desc">{d}</div>' for d in desc_lines)
    st.markdown(f"""
    <div class="role-card" style="{border_style}cursor:pointer" {onclick_attr}>
      <div class="role-icon">{icon}</div>
      <div class="role-title">{title}</div>
      {desc_html}
      <br><small>{status}</small>
    </div>
    """, unsafe_allow_html=True)
