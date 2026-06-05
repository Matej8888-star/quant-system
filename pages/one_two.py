"""一进二 · 首板评分参考面板"""
import sys; sys.path.insert(0, ".")
import streamlit as st
from datetime import datetime

st.set_page_config(page_title="一进二", page_icon="🎯", layout="wide")
from stock_monitor.ui.theme import apply_theme
apply_theme()

st.title("🎯 一进二 · 首板评分")
st.caption(f"首板次日接力参考 | {datetime.now():%Y-%m-%d %H:%M}")

st.info("一进二策略 PF 1.02（费前），作为选股参考而非自动交易。每日盘后扫描首板，按评分排序。")

# Quick scan
if st.button("🚀 扫描今日首板", type="primary"):
    with st.spinner("扫描中..."):
        import pickle, numpy as np
        from collections import defaultdict

        with open('quant/cache/kline_all_qmt.pkl', 'rb') as f: all_data = pickle.load(f)
        with open('quant/cache/stock_meta.pkl', 'rb') as f: meta = pickle.load(f)

        today = datetime.now().strftime("%Y%m%d")
        results = []

        for code, df in all_data.items():
            if len(df) < 100: continue
            df = df.copy(); df['date'] = df['date'].astype(str)
            dates = df['date'].values; close = df['close'].values; n = len(close)

            for i in range(max(0, n - 10), n):
                if i < 1 or close[i-1] <= 0: continue
                gain = (close[i] - close[i-1]) / close[i-1] * 100
                if gain < 9.5: continue
                date_str = str(dates[i])
                if date_str < today: continue

                mcap = float(close[i] * meta.get(code, {}).get('float_volume', 0) / 1e8)
                if mcap < 10 or mcap > 500: continue

                dk = df[df['date'] <= date_str].tail(80)
                if len(dk) < 60: continue
                clk = dk['close'].values; vok = dk['volume'].values; nm = len(clk)

                score = 40
                ma5 = np.mean(clk[-5:]); ma10 = np.mean(clk[-10:]); ma20 = np.mean(clk[-20:])
                if ma5 > ma10 > ma20: score += 15
                elif ma5 > ma20: score += 8

                uv = []; dv = []
                for k in range(-6, -1):
                    if clk[k] > clk[k-1]: uv.append(vok[k])
                    else: dv.append(vok[k])
                if uv and dv and np.mean(uv) > np.mean(dv) * 1.2: score += 10

                if df['high'].values[i] == close[i]: score += 15

                if nm >= 5 and clk[-5] > 0:
                    r3 = (clk[-2] - clk[-5]) / clk[-5] * 100
                    if r3 > 2: score += 10

                if nm >= 10:
                    vo = np.mean(vok[-8:-3]); vn = np.mean(vok[-3:])
                    if vn < vo * 0.8: score += 10

                if nm >= 20:
                    r20 = (clk[-1] - clk[-21]) / clk[-21] * 100
                    if r20 > 30: score -= 10

                tier = 'S' if score >= 85 else ('A' if score >= 70 else 'B')
                results.append({
                    'code': code, 'name': meta.get(code, {}).get('name', ''),
                    'score': score, 'tier': tier,
                    'price': round(float(close[i]), 2),
                    'gain': round(float(gain), 2),
                    'mcap': round(mcap),
                    'sector': meta.get(code, {}).get('sector', ''),
                    'sealed': 'Y' if df['high'].values[i] == close[i] else 'N',
                })
                break

        results.sort(key=lambda x: x['score'], reverse=True)
        st.session_state['ot_results'] = results
        st.success(f"找到 {len(results)} 个首板")
        st.rerun()

# Display results
if 'ot_results' in st.session_state:
    results = st.session_state['ot_results']
    st.subheader(f"今日首板 ({len(results)})")

    for r in results[:20]:
        color = '#d4edda' if r['tier'] == 'S' else ('#fff3cd' if r['tier'] == 'A' else '#f8f9fa')
        st.markdown(f"""
        <div style="background:{color};padding:8px;border-radius:8px;margin:4px 0">
        <b>{r['code']}</b> {r['name']} | Score:{r['score']} | {r['tier']}级 | ¥{r['price']} | +{r['gain']}% | {r['mcap']}亿 | {r['sector']}
        </div>
        """, unsafe_allow_html=True)

    if not results:
        st.info("今日无涨停股或非交易日")

st.divider()
st.caption("一进二 v2.0 | 首板评分仅供手动参考 | PF 1.02 费前 | 不自动交易")
