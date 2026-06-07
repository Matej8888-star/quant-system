# System Merge Design — 3 Panels → 1 Unified Core

**Date:** 2026-06-08
**Status:** Approved
**Goal:** Merge 3 overlapping quant trading panels into 1 unified system

## Current State

| Panel | Port | Files | Lines | Features |
|-------|------|-------|-------|----------|
| 量价共振 | 8501 | pages/*.py + main.py | 1080 | VCP/Dragon signals, dashboard, history, Excel |
| AI量化选股 | 8502 | ai_quant/*.py | 1010 | Chokepoint scoring, chain transmission toggle |
| 独立面板 | 8503 | standalone/*.py | 1384 | Signals + Chokepoint + news + transmission + stars + K-line |

Total: 15 files, ~3500 lines, 3 ports, significant code duplication across systems.

## Target State

1 panel on port 8501, 8 files, ~2000 lines.

### Tab Structure

| Tab | Content | Source |
|-----|---------|--------|
| 📡 信号面板 | VCP+Dragon list, status colors, detail panel, alerts, watchpool, K-line | System 3 core |
| 📊 策略仪表盘 | Plotly charts (monthly bar, score histogram, trend line), KPI cards | System 1 dashboard |
| 📜 历史信号 | CSV table, date/strategy filter, export | System 1 history |
| 🔍 Chokepoint选股 | 12-column scoring table, chain filter, tier legend | System 2 (simplified) |

### Sidebar

- 全量扫描 button (with progress bar)
- 信号筛选 (strategy, score, market cap, status, chain)
- 仓位监控 (total position vs max)
- 产业链传导开关
- 预警列表 + test button
- 清理缓存 + QMT status

### Module Layout

```
core/
├── app.py              # Main entry, sidebar + 4 tabs, ~500 lines
├── config.py           # Unified config (CHOKEPOINT_FRAMEWORK + SYSTEM_CONFIG)
├── scoring_engine.py   # News scoring + chain transmission + black swan
├── qmt_client.py       # QMT/akshare/mock data client
├── signal_generator.py # VCP + Dragon unified scanner
├── dashboard.py        # Plotly chart components (extracted from pages/vcp_signals.py)
├── history.py          # CSV history read/write/display (extracted)
└── requirements.txt
```

### Code Consolidation

- `config.py`: Merge standalone/config.py + ai_quant/config.py CHOKEPOINT_FRAMEWORK sections
- `scoring_engine.py`: Already the most complete version (retry, transmission, etc.)
- `qmt_client.py`: Already polished with retry
- `signal_generator.py`: Already integrates VCP + Dragon
- `dashboard.py`: NEW — extract Plotly chart rendering from pages/vcp_signals.py Tab 2
- `history.py`: NEW — extract CSV history logic from pages/vcp_signals.py Tab 3
- `app.py`: Rewrite — integrate all 4 tabs + sidebar from the above modules

### Files to Delete

- `pages/` (home.py, vcp_signals.py, command_center.py, one_two.py, __init__.py)
- `main.py`
- `ai_quant/` (app.py, chokepoint_scorer.py, data_fetcher.py, stock_screener.py, config.py, requirements.txt)
- `standalone/` (all files — merged into core/)

### Backward Compatibility

- `stock_monitor/strategy/` — KEPT (VCP + Dragon detection algorithms)
- `scripts/unified_scan.py` — KEPT (used by signal_generator)
- `scripts/vcp_intraday_monitor.py` — KEPT (intraday breakout monitor)
- `scripts/live_pipeline.py` — KEPT (production pipeline)
- `scripts/paper_trader.py` — KEPT (paper trading)
- `scripts/feishu_daemon.py` — KEPT (Feishu bot)
- `quant/cache/` — KEPT (kline data, meta)
- `results/` — KEPT (scan_latest.json, signal_history.csv)

### Key Bug Fixes Included

1. Signal "加载中" → force float() conversion + pass signal codes to quote fetcher
2. Sina news prefix → auto-detect sh/sz market prefix
3. K-line fake time labels → use actual dates from QMT
4. Empty scan progress → st.progress() + status text
5. Duplicate signal rendering → single render_signal_list() function
6. Missing exception logging → logger.error(exc_info=True) throughout

### Verification Criteria

- All 4 tabs load without errors
- Signal status shows actual values (not "加载中")
- Scan progress bar animates correctly
- Dashboard charts render with real history data
- History CSV displays and exports correctly
- Chokepoint选股 table filters by chain/tier/score
- Chain transmission toggle changes scores in real-time
- Excel export works for both signals and history
- Watchpool add/read works
- Feishu alert test sends successfully
