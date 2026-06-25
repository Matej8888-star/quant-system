# Monitor Dashboard PRD v1.0

## Overview
Single-page monitoring dashboard for the 6-strategy + SentimentQuant + SectorRotate + Auction One-Two system.

## Page Architecture
4 Tabs: Signal Board | Position Map | P&L Curve | Risk Dashboard

## Tab 1: Signal Board
- Live table: time/code/name/strategy/score/level/sentiment_phase/sector_consistency
- Strategy filter: 6 strategies + auction, multi-select
- Color coding: S=green, A=blue, B=yellow, C=gray
- Click to expand: factor details, LHJ value, auction data

## Tab 2: Position Map
- Pie chart: total position distribution (auction vs trend strategies)
- Bar chart: position value per strategy
- List: cost/price/pnl/risk_status per holding
- Colors: white=normal, red=stop_loss, green=take_profit

## Tab 3: P&L Curve
- Main: cumulative return curve
- Sub: daily P&L bar chart
- Shadow mode virtual curve overlay
- Time range: 1W/1M/3M/custom

## Tab 4: Risk Dashboard
- Live metrics: max_drawdown, consecutive_loss_days, position_usage
- Event stream: 14:50 forced liquidation, next-day take-profit, blacklist triggers
- Sentiment phase indicator: 启动期/发酵期/高潮期/退潮期
- Position recommendation based on current sentiment phase

## Data Sources
- Phase 1 (PRD): mock JSON
- Phase 2 (dev): REST API
  - GET /api/signals/today
  - GET /api/positions
  - GET /api/pnl/daily
  - GET /api/risk/events
  - GET /api/sentiment/current

## Tech Stack
- React + shadcn/ui + Tailwind CSS
- Charts: Recharts (line) + ECharts (pie)
- State: Zustand
- Theme: dark/light toggle
- Deploy: static files

## Non-functional
- Refresh: Signal Board 5s, others 30s
- Responsive: 1920x1080 + 1366x768
- Performance: FCP < 2s, update < 500ms
