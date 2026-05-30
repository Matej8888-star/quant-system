"""System Configuration — QMT connection, paths, UI settings."""
import sys
sys.path.insert(0, ".")

import streamlit as st
import json
import os
from pathlib import Path

CONFIG_FILE = Path(r"d:\stock-monitor\config.json")

def _load_config():
    if CONFIG_FILE.exists():
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    return {}

def _save_config(cfg):
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

cfg = _load_config()

st.set_page_config(page_title="Config", page_icon="⚙️", layout="wide")
st.title("⚙️ System Configuration")

tab1, tab2, tab3 = st.tabs(["QMT连接", "路径设置", "UI偏好"])

with tab1:
    st.subheader("QMT 连接配置")
    qmt_path = st.text_input("QMT安装目录",
                              cfg.get("qmt_path", r"D:\国金证券QMT交易端"))
    data_port = st.number_input("行情端口", value=cfg.get("data_port", 58610))
    trade_port = st.number_input("交易端口", value=cfg.get("trade_port", 10001))
    trade_ip = st.text_input("交易IP", cfg.get("trade_ip", "127.0.0.1"))

    if st.button("测试连接", use_container_width=True):
        try:
            from xtquant import xtdata
            xtdata.connect()
            st.success("✅ 行情连接正常")
        except Exception as e:
            st.error(f"行情连接失败: {e}")

        try:
            from quant.xt_executor import get_asset
            asset = get_asset()
            if asset:
                st.success(f"✅ 交易连接正常 (资产 ¥{asset['total_asset']:,.0f})")
            else:
                st.warning("交易连接异常")
        except Exception as e:
            st.error(f"交易连接失败: {e}")

with tab2:
    st.subheader("路径设置")
    st.text_input("策略代码目录", str(Path(r"d:\stock-monitor\strategies")), disabled=True)
    st.text_input("QMT策略目录", cfg.get("qmt_strategy_dir", r"D:\国金证券QMT交易端\python"))
    st.text_input("回测结果目录", str(Path(r"d:\stock-monitor\results")), disabled=True)
    st.text_input("日志目录", str(Path(r"d:\stock-monitor\logs")), disabled=True)
    st.text_input("缓存目录", str(Path(r"d:\stock-monitor\quant\cache")), disabled=True)

with tab3:
    st.subheader("UI 偏好")
    theme = st.selectbox("主题", ["dark", "light"], index=0)
    refresh_interval = st.slider("自动刷新间隔(秒)", 5, 120, cfg.get("refresh", 30), 5)
    show_status_bar = st.checkbox("显示状态栏", cfg.get("show_status", True))
    monospace_font = st.checkbox("等宽字体", cfg.get("monospace", True))
    compact_mode = st.checkbox("紧凑模式", cfg.get("compact", False))

# ── Save ─────────────────────────────────────────
if st.button("💾 保存配置", use_container_width=True, type="primary"):
    cfg = {
        "qmt_path": qmt_path,
        "data_port": data_port,
        "trade_port": trade_port,
        "trade_ip": trade_ip,
        "qmt_strategy_dir": r"D:\国金证券QMT交易端\python",
        "theme": theme,
        "refresh": refresh_interval,
        "show_status": show_status_bar,
        "monospace": monospace_font,
        "compact": compact_mode,
    }
    _save_config(cfg)
    st.success("配置已保存")

# System info
st.divider()
st.caption(f"配置文件: {CONFIG_FILE}")
st.caption(f"Python: {sys.version}")
try:
    from xtquant import xtdata
    st.caption(f"xtquant: connected")
except:
    st.caption("xtquant: not connected")
