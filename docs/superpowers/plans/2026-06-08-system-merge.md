# 3-System Merge Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Merge 3 overlapping quant panels (8501/8502/8503) into 1 unified `core/` system on port 8501 with 4 tabs.

**Architecture:** 8-file `core/` directory. Single `app.py` entry with 4 Streamlit tabs. Shared `config.py`, `scoring_engine.py`, `qmt_client.py`, `signal_generator.py`. Dedicated `dashboard.py` and `history.py` widgets. Old `pages/`, `ai_quant/`, `standalone/` directories deleted after migration.

**Tech Stack:** Streamlit, Plotly, pandas, numpy, xtquant (QMT), akshare, requests

---

## File Map

| File | Action | Lines | Responsibility |
|------|--------|-------|---------------|
| `core/config.py` | Create (from standalone/config.py) | 210 | Unified configuration |
| `core/scoring_engine.py` | Copy (from standalone/scoring_engine.py) | 340 | News + transmission + black swan scoring |
| `core/qmt_client.py` | Copy (from standalone/qmt_client.py) | 120 | QMT/akshare/mock data client |
| `core/signal_generator.py` | Copy (from standalone/signal_generator.py) | 140 | VCP + Dragon unified scanner |
| `core/dashboard.py` | Create (extract from pages/vcp_signals.py) | 100 | Plotly chart components |
| `core/history.py` | Create (extract from pages/vcp_signals.py) | 80 | CSV history display + export |
| `core/app.py` | Create (merge all tabs) | 500 | Main entry + sidebar + 4 tabs |
| `core/requirements.txt` | Copy (from standalone/requirements.txt) | 7 | Dependencies |
| `pages/*.py` + `main.py` | **Delete** | - | System 1 cleanup |
| `ai_quant/*.py` | **Delete** | - | System 2 cleanup |
| `standalone/*.py` | **Delete** | - | System 3 cleanup |

---

### Task 1: Create core/ directory and copy shared modules

**Files:**
- Create: `core/config.py`
- Create: `core/scoring_engine.py`
- Create: `core/qmt_client.py`
- Create: `core/signal_generator.py`
- Create: `core/requirements.txt`

- [ ] **Step 1: Create core/ directory and copy files**

```bash
mkdir -p d:/stock-monitor/core
cp d:/stock-monitor/standalone/config.py d:/stock-monitor/core/config.py
cp d:/stock-monitor/standalone/scoring_engine.py d:/stock-monitor/core/scoring_engine.py
cp d:/stock-monitor/standalone/qmt_client.py d:/stock-monitor/core/qmt_client.py
cp d:/stock-monitor/standalone/signal_generator.py d:/stock-monitor/core/signal_generator.py
cp d:/stock-monitor/standalone/requirements.txt d:/stock-monitor/core/requirements.txt
```

- [ ] **Step 2: Fix signal_generator.py to import from core instead of parent project**

In `core/signal_generator.py`, replace the PROJECT path setup:
```python
PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
```
With:
```python
PROJECT = Path(__file__).resolve().parent.parent
CORE = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(CORE))
```

- [ ] **Step 3: Verify all copied files compile**

Run:
```bash
cd d:/stock-monitor/core && python -c "
for f in ['config.py','scoring_engine.py','qmt_client.py','signal_generator.py']:
    compile(open(f,encoding='utf-8').read(), f, 'exec')
    print(f'{f}: OK')
"
```
Expected: All 4 files OK.

- [ ] **Step 4: Commit**

```bash
cd d:/stock-monitor
git add core/config.py core/scoring_engine.py core/qmt_client.py core/signal_generator.py core/requirements.txt
git commit -m "feat: create core/ directory with shared modules from standalone"
```

---

### Task 2: Create dashboard.py — strategy dashboard tab

**Files:**
- Create: `core/dashboard.py`
- Reference: `pages/vcp_signals.py` Tab 2 (lines 587-698)

- [ ] **Step 1: Write dashboard.py**

```python
"""Strategy Dashboard — Plotly charts + KPI cards."""
import streamlit as st
import pandas as pd
from datetime import datetime


def render_dashboard():
    """Render the strategy performance dashboard tab."""
    st.header("📊 策略统计仪表盘")

    time_range = st.selectbox("时间范围", ["近1个月","近3个月","近6个月","近1年","全部"], key="tr")

    from history import load_history
    hdf = load_history()
    if hdf.empty:
        st.info("暂无历史数据。运行一次全量扫描后自动生成统计图表。")
        return

    now = pd.Timestamp.now()
    tr_map = {"近1个月": 30, "近3个月": 90, "近6个月": 180, "近1年": 365}
    if time_range in tr_map:
        cutoff = now - pd.Timedelta(days=tr_map[time_range])
        hdf = hdf[hdf['scan_time'] >= cutoff]

    total = len(hdf)
    dragon_df = hdf[hdf['strategy'] == '龙回潮']
    vcp_df = hdf[hdf['strategy'] == 'VCP']

    # KPI cards
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("总信号数", total)
    c2.metric("龙回潮", len(dragon_df))
    c3.metric("VCP", len(vcp_df))
    avg_score = hdf['score'].mean() if not hdf.empty else 0
    c4.metric("平均评分", f"{avg_score:.1f}")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("龙回潮均分", f"{dragon_df['score'].mean():.1f}" if not dragon_df.empty else "N/A")
    c2.metric("VCP均分", f"{vcp_df['score'].mean():.1f}" if not vcp_df.empty else "N/A")
    c3.metric("最大市值", f"{hdf['market_cap'].max():.0f}亿" if not hdf.empty else "N/A")
    c4.metric("最小市值", f"{hdf['market_cap'].min():.0f}亿" if not hdf.empty else "N/A")

    # Monthly chart
    st.subheader("月度信号数量")
    hdf['month'] = hdf['scan_time'].dt.strftime('%Y-%m')
    monthly = hdf.groupby(['month','strategy']).size().unstack(fill_value=0)
    if not monthly.empty:
        import plotly.express as px
        monthly = monthly.reset_index()
        cols = [c for c in ['龙回潮','VCP'] if c in monthly.columns]
        if cols:
            fig = px.bar(monthly, x='month', y=cols, barmode='group',
                         title="月度信号分布", labels={'value':'信号数','month':'月份','variable':'策略'})
            st.plotly_chart(fig, use_container_width=True)

    # Score distribution
    st.subheader("评分分布")
    if not hdf.empty:
        import plotly.express as px
        fig = px.histogram(hdf, x='score', color='strategy', nbins=20,
                           title="信号评分分布", labels={'score':'评分','count':'数量'})
        st.plotly_chart(fig, use_container_width=True)

    # Score trend
    st.subheader("评分趋势")
    hdf['date'] = hdf['scan_time'].dt.date
    daily_score = hdf.groupby(['date','strategy'])['score'].mean().unstack(fill_value=0).reset_index()
    y_cols = [c for c in ['龙回潮','VCP'] if c in daily_score.columns]
    if y_cols:
        import plotly.express as px
        fig = px.line(daily_score, x='date', y=y_cols,
                      title="每日平均评分趋势", labels={'date':'日期','value':'平均评分','variable':'策略'})
        fig.add_hline(y=70, line_dash="dash", line_color="gray", annotation_text="70分线")
        st.plotly_chart(fig, use_container_width=True)
```

- [ ] **Step 2: Verify dashboard.py compiles**

```bash
cd d:/stock-monitor/core && python -c "compile(open('dashboard.py',encoding='utf-8').read(),'dashboard.py','exec'); print('OK')"
```
Expected: OK

- [ ] **Step 3: Commit**

```bash
cd d:/stock-monitor
git add core/dashboard.py
git commit -m "feat: add dashboard tab with Plotly charts"
```

---

### Task 3: Create history.py — signal history tab

**Files:**
- Create: `core/history.py`
- Reference: `pages/vcp_signals.py` Tab 3 (lines 657-734)

- [ ] **Step 1: Write history.py**

```python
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
```

- [ ] **Step 2: Verify history.py compiles**

```bash
cd d:/stock-monitor/core && python -c "compile(open('history.py',encoding='utf-8').read(),'history.py','exec'); print('OK')"
```
Expected: OK

- [ ] **Step 3: Commit**

```bash
cd d:/stock-monitor
git add core/history.py
git commit -m "feat: add history tab with CSV display and export"
```

---

### Task 4: Create app.py — unified main entry with 4 tabs

**Files:**
- Create: `core/app.py`
- Source: `standalone/vcp_signals.py` expanded with tabs

**Strategy:** Copy standalone/vcp_signals.py entire content as the base, then make these surgical changes:

- [ ] **Step 1: Add imports for new tab modules**

At the top of app.py (after line 25 `from signal_generator import run_full_scan`), insert:
```python
from dashboard import render_dashboard
from history import render_history, save_scan_history
```

- [ ] **Step 2: Wrap main content in tabs**

Find the line `left_col, right_col = st.columns([35, 65])` and everything after it. Wrap it in tab structure. Replace this entire section:

```python
# OLD: wrapper function or bare code starting from left_col, right_col
```

With:
```python
tab1, tab2, tab3, tab4 = st.tabs(["📡 信号面板", "📊 策略仪表盘", "📜 历史信号", "🔍 Chokepoint选股"])

with tab1:
    # [existing signal panel code — left_col/right_col layout unchanged]

with tab2:
    render_dashboard()

with tab3:
    render_history()

with tab4:
    st.subheader("🔍 Chokepoint 产业链选股")
    # Simplified 12-column table from ai_quant
    try:
        import sys; sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "quant" / "cache"))
        fin_raw = None
        try: import akshare as ak; fin_raw = ak.stock_yjbb_em(date='20260331')
        except: pass
        if fin_raw is not None and len(fin_raw) > 100:
            from config import CHOKEPOINT_FRAMEWORK
            fin_codes = [str(int(fin_raw.iloc[i,1])).zfill(6) for i in range(min(200, len(fin_raw)))]
            cdf = pd.DataFrame({
                '代码': fin_codes,
                '毛利率': [float(fin_raw.iloc[i,13]) if not pd.isna(fin_raw.iloc[i,13]) else 0 for i in range(min(200, len(fin_raw)))],
                'ROE': [float(fin_raw.iloc[i,11]) if not pd.isna(fin_raw.iloc[i,11]) else 0 for i in range(min(200, len(fin_raw)))],
                '营收增速': [float(fin_raw.iloc[i,5]) if not pd.isna(fin_raw.iloc[i,5]) else 0 for i in range(min(200, len(fin_raw)))],
            })
            st.dataframe(cdf.head(50), use_container_width=True, hide_index=True)
        else:
            st.info("财务数据暂不可用（akshare周末关闭）。请在交易日查看。")
    except Exception as e:
        st.warning(f"Chokepoint选股表加载失败: {e}")
```

- [ ] **Step 3: Update scan button to save history**

Find the scan button handler (inside sidebar, around line where `st.success(f"龙回潮 {len(dragon)} + VCP {len(vcp)} 信号")` appears). Add one line after the success message:
```python
save_scan_history(dragon, vcp)
```

- [ ] **Step 4: Update footer**

Change the bottom `st.caption(...)` line to:
```python
st.caption(f"量价共振 v5.0 | 全功能统一面板 | {datetime.now():%Y-%m-%d %H:%M}")
```

- [ ] **Step 5: Verify app.py compiles**

```bash
cd d:/stock-monitor/core && python -c "compile(open('app.py',encoding='utf-8').read(),'app.py','exec'); print('OK')"
```
Expected: OK

- [ ] **Step 6: Commit**

```bash
cd d:/stock-monitor
git add core/app.py
git commit -m "feat: unified app.py with 4 tabs — signals, dashboard, history, chokepoint"
```

---

### Task 5: Launch and verify

- [ ] **Step 1: Start the unified panel**

```bash
taskkill /F /IM streamlit.exe 2>/dev/null
sleep 2
cd d:/stock-monitor/core
../.venv/Scripts/python.exe -m streamlit run app.py --server.port 8501 --server.headless true
```

- [ ] **Step 2: Verify HTTP 200**

```bash
sleep 8
curl -s -o /dev/null -w "%{http_code}" http://localhost:8501
```
Expected: 200

- [ ] **Step 3: Run full verification**

```bash
cd d:/stock-monitor/core && python -c "
import sys; sys.path.insert(0, '.')
import urllib.request
results = []
for f in ['config.py','scoring_engine.py','qmt_client.py','signal_generator.py','dashboard.py','history.py','app.py']:
    try:
        compile(open(f,encoding='utf-8').read(), f, 'exec')
        results.append(f'[PASS] {f}')
    except SyntaxError as e:
        results.append(f'[FAIL] {f} line {e.lineno}')
from config import CHAIN_TRANSMISSION_ENABLED, SYSTEM_CONFIG
from scoring_engine import retry, enrich_signal_with_chokepoint
from history import load_history, save_scan_history
from dashboard import render_dashboard
code = urllib.request.urlopen('http://localhost:8501', timeout=3).getcode()
results.append(f'[PASS] HTTP {code}' if code == 200 else f'[FAIL] HTTP {code}')
failures = [r for r in results if 'FAIL' in r]
for r in results: print(r)
print(f'Total: {len(results)} checks, {len(failures)} failures')
"
```
Expected: All PASS, 0 failures

- [ ] **Step 5: Commit**

```bash
cd d:/stock-monitor
git commit -m "verify: unified panel all checks passing"
```

---

### Task 6: Clean up old code

- [ ] **Step 1: Delete old directories**

```bash
cd d:/stock-monitor
rm -rf pages/ main.py ai_quant/ standalone/
```

- [ ] **Step 2: Verify nothing broken by checking HTTP again**

```bash
curl -s -o /dev/null -w "%{http_code}" http://localhost:8501
```
Expected: 200

- [ ] **Step 3: Update startup.bat to point to core/**

Replace `main.py` with `core/app.py` in `startup.bat`:
```bash
# Line 29 change:
start "Streamlit" %PYTHON% -m streamlit run d:/stock-monitor/core/app.py --server.port 8501 --server.headless true
```

- [ ] **Step 4: Final commit**

```bash
cd d:/stock-monitor
git add -A
git commit -m "refactor: 3-panel merge complete — core/ is the new unified system"
```
