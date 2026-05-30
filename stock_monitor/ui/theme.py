"""Unified CSS theme for Streamlit."""
import streamlit as st


def apply_theme():
    st.markdown("""
    <style>
        .role-card {
            border: 1px solid #e0e0e0; border-radius: 12px;
            padding: 20px; margin: 8px 0;
            background: linear-gradient(135deg, #f8f9fa 0%, #ffffff 100%);
            transition: transform 0.2s;
        }
        .role-card:hover { transform: translateY(-2px); box-shadow: 0 4px 12px rgba(0,0,0,0.08); }
        .role-icon { font-size: 32px; margin-bottom: 8px; }
        .role-title { font-weight: 700; font-size: 18px; margin-bottom: 4px; }
        .role-desc { color: #666; font-size: 13px; }
        .metric-good { color: #28a745; font-weight: 700; }
        .metric-warn { color: #ffc107; font-weight: 700; }
        .metric-bad { color: #dc3545; font-weight: 700; }
        .section-divider { margin: 24px 0 12px 0; border-top: 2px solid #f0f0f0; }
    </style>
    """, unsafe_allow_html=True)
