"""量价共振 · 控制台 — scan, signal view, and bot test."""
import sys; sys.path.insert(0, ".")
import streamlit as st
import json, time
from pathlib import Path
from datetime import datetime
import requests

st.set_page_config(page_title="量价共振", page_icon="📐", layout="wide")
from stock_monitor.ui.theme import apply_theme
apply_theme()

st.title("📐 量价共振 · 控制台")
st.caption(f"VCP + Retreat 联合策略 | {datetime.now().strftime('%Y-%m-%d %H:%M')}")

# ── Row 1: Quick Actions ──
col1, col2, col3, col4 = st.columns(4)

with col1:
    if st.button("🚀 全市场扫描", use_container_width=True, type="primary"):
        with st.spinner("扫描中..."):
            from scripts.vcp_scanner import scan
            signals = scan(use_cache=True, min_score=30)
            st.session_state['scan_result'] = signals
        st.success(f"完成: {len(signals)} 信号")
        st.rerun()

with col2:
    if st.button("📊 查看活跃信号", use_container_width=True):
        scan_file = Path("results/scan_latest.json")
        if scan_file.exists():
            data = json.loads(scan_file.read_text(encoding='utf-8'))
            st.session_state['loaded_signals'] = data
            st.rerun()

with col3:
    if st.button("📤 推送飞书报告", use_container_width=True):
        try:
            from stock_monitor.broker.config import FEISHU_WEBHOOK
            card = {
                "msg_type": "interactive",
                "card": {
                    "header": {"title": {"tag": "plain_text", "content": "量价共振 · 状态报告"}, "template": "blue"},
                    "elements": [
                        {"tag": "div", "text": {"tag": "lark_md", "content": f"**系统状态**\n\n⏰ {datetime.now():%Y-%m-%d %H:%M}\n📊 上次扫描: 查看信号面板\n🟢 分时监控: 待启动"}},
                        {"tag": "hr"},
                        {"tag": "note", "elements": [{"tag": "plain_text", "content": "量价共振 v2.0"}]},
                    ],
                },
            }
            r = requests.post(FEISHU_WEBHOOK, json=card, timeout=10)
            if r.status_code == 200:
                st.success("飞书报告已发送")
            else:
                st.error(f"发送失败: {r.status_code}")
        except Exception as e:
            st.error(f"发送失败: {e}")

with col4:
    if st.button("🧪 测试飞书双向", use_container_width=True):
        try:
            from stock_monitor.broker.config import FEISHU_APP_ID, FEISHU_APP_SECRET
            resp = requests.post(
                'https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal',
                json={'app_id': FEISHU_APP_ID, 'app_secret': FEISHU_APP_SECRET}, timeout=10
            )
            token = resp.json().get('tenant_access_token', '')
            oid = 'ou_523914dec10843606848f1ad74222105'
            msg = json.dumps({"text": f"量价共振控制台测试\n时间: {datetime.now():%H:%M:%S}\n系统正常 ✅"})
            r2 = requests.post(
                'https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=open_id',
                headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
                json={'receive_id': oid, 'msg_type': 'text', 'content': msg}, timeout=10
            )
            if r2.json().get('code') == 0:
                st.success("飞书DM已发送，请查看飞书")
            else:
                st.error(f"发送失败: {r2.json()}")
        except Exception as e:
            st.error(f"失败: {e}")

st.divider()

# ── Row 2: Signal Display ──
tab1, tab2, tab3 = st.tabs(["📊 最新信号", "💼 模拟持仓", "📋 最近扫描"])

with tab1:
    signals = st.session_state.get('scan_result') or st.session_state.get('loaded_signals')
    if signals:
        if isinstance(signals, dict):
            vcp = signals.get('vcp', [])
            rets = signals.get('retreat', [])
            st.metric("总信号", len(vcp) + len(rets))
            if vcp:
                st.subheader(f"VCP 供给枯竭 ({len(vcp)})")
                for s in vcp[:10]:
                    st.write(f"• {s['code']} {s['name']} | Score:{s['score']:.0f} | ¥{s['entry_price']:.2f} | {s.get('sector','')}")
            if rets:
                st.subheader(f"Retreat 涨停回踩 ({len(rets)})")
                for s in rets[:10]:
                    st.write(f"• {s['code']} {s['name']} | Score:{s['score']:.0f} | {s.get('sector','')}")
        elif isinstance(signals, list):
            st.metric("VCP 信号", len(signals))
            for s in signals[:15]:
                st.write(f"• {s['code']} {s['name']} | Score:{s['score']:.0f} | ¥{s['entry_price']:.2f}")
    else:
        st.info("点击「全市场扫描」或「查看活跃信号」加载数据")

with tab2:
    try:
        from stock_monitor.strategy.vcp_tracker import VCPTracker
        tracker = VCPTracker()
        active = tracker.positions
        if active:
            st.metric("活跃持仓", len(active))
            for code, pos in active.items():
                st.write(f"• {code} {pos.name} | 入场¥{pos.entry_price:.2f} | T1:{'✅' if pos.t1_hit else '⏳'} T2:{'✅' if pos.t2_hit else '⏳'}")
        else:
            st.info("无活跃持仓")
    except Exception as e:
        st.warning(f"持仓追踪暂不可用: {e}")

with tab3:
    scan_dir = Path("results/vcp")
    if scan_dir.exists():
        scans = sorted(scan_dir.glob("scan_*.json"), reverse=True)[:10]
        for s in scans:
            ts = s.stem.replace("scan_", "")
            dt = f"{ts[:4]}-{ts[4:6]}-{ts[6:8]} {ts[9:11]}:{ts[11:13]}"
            st.caption(f"📂 {dt}")

st.divider()
st.caption("量价共振 v2.0 | VCP + Retreat | 飞书通知已配置 | 双向DM测试中")
