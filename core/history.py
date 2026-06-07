"""Signal History — CSV record display + filter + export."""
import streamlit as st
import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta

HISTORY_FILE = Path(__file__).resolve().parent / "signal_history.csv"


def save_scan_history(dragon_list, vcp_list):
    """Append scan results to history CSV."""
    scan_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rows = []
    for s in dragon_list:
        rows.append({'scan_time': scan_time, 'code': s['code'], 'name': s['name'],
                     'strategy': '龙回潮', 'score': s.get('score',0),
                     'entry': s.get('entry',0), 'stop': s.get('stop',0),
                     't1': s.get('t1',0), 't2': s.get('t2',0),
                     'sector': s.get('industry',''), 'market_cap': s.get('market_cap',0)})
    for s in vcp_list:
        rows.append({'scan_time': scan_time, 'code': s['code'], 'name': s['name'],
                     'strategy': 'VCP', 'score': s.get('score',0),
                     'entry': s.get('entry',0), 'stop': s.get('stop',0),
                     't1': s.get('t1',0), 't2': s.get('t2',0),
                     'sector': s.get('industry',''), 'market_cap': s.get('market_cap',0)})
    df = pd.DataFrame(rows)
    if HISTORY_FILE.exists():
        df.to_csv(HISTORY_FILE, mode='a', header=False, index=False, encoding='utf-8-sig')
    else:
        df.to_csv(HISTORY_FILE, index=False, encoding='utf-8-sig')


def load_history():
    """Load history CSV, return DataFrame."""
    if not HISTORY_FILE.exists():
        return pd.DataFrame()
    df = pd.read_csv(HISTORY_FILE, encoding='utf-8-sig')
    df['scan_time'] = pd.to_datetime(df['scan_time'])
    return df


def render_history():
    """Render the signal history tab."""
    st.header("📜 历史信号")
    hdf = load_history()
    if hdf.empty:
        st.info("暂无历史记录。运行「全量扫描」后自动保存。")
        return

    c1, c2, c3 = st.columns(3)
    with c1:
        start_date = st.date_input("开始日期", value=datetime.now().date() - timedelta(days=30))
    with c2:
        end_date = st.date_input("结束日期", value=datetime.now().date())
    with c3:
        hist_strat = st.selectbox("策略", ["全部","龙回潮","VCP"], key="hs")

    mask = (hdf['scan_time'].dt.date >= start_date) & (hdf['scan_time'].dt.date <= end_date)
    if hist_strat != "全部":
        mask = mask & (hdf['strategy'] == hist_strat)
    filtered = hdf[mask].sort_values('scan_time', ascending=False)

    st.metric("记录数", len(filtered))
    if not filtered.empty:
        st.dataframe(filtered, use_container_width=True, hide_index=True,
                     column_config={'scan_time': '扫描时间', 'code': '代码', 'name': '名称',
                                    'strategy': '策略', 'score': '评分', 'entry': '入场价',
                                    'stop': '止损价', 'sector': '板块'})
        csv = filtered.to_csv(index=False, encoding='utf-8-sig')
        st.download_button("📥 导出历史CSV", csv,
                           f"信号历史_{start_date}_{end_date}.csv",
                           "text/csv", use_container_width=True)
