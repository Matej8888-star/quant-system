"""QMT status check with caching."""
import streamlit as st


@st.cache_data(ttl=30)
def get_qmt_status() -> dict:
    try:
        from xtquant import xtdata
        xtdata.connect()
        codes = xtdata.get_stock_list_in_sector("沪深A股")
        from stock_monitor.broker.qmt.executor import get_asset
        asset = get_asset()
        return {
            "connected": True,
            "qmt_label": "🟢 已接入" if asset else "🟡 行情",
            "qmt_detail": f"¥{asset['total_asset']:,.0f}" if asset else "交易待连",
            "total_stocks": len(codes),
        }
    except Exception:
        return {"connected": False, "qmt_label": "🔴 未接入", "qmt_detail": "请启动QMT", "total_stocks": 0}
