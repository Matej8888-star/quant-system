# 大圣AI交易团队 · 方案B重构 — 第4-7节设计

**日期：** 2026-05-30
**前置：** 第1-3节（架构总览、数据层、策略层）已通过
**状态：** 已确认，待实现

## 架构回顾

```
stock_monitor/
├── core/       # 基础层 — 配置/日志/缓存/任务
├── data/       # 数据层 — 统一DataSource抽象
├── strategy/   # 策略层 — 每策略独立包 + 基类
├── engine/     # 引擎层 — 回测/筛选/评分/风控/实时
├── ml/         # ML层   — Qlib/LightGBM训练管线
├── broker/     # 券商层 — QMT执行/飞书通知/自动交易
├── ui/         # UI层   — 共享组件/主题/Streamlit页面
└── main.py     # Streamlit入口
```

依赖方向：ui → strategy → engine → data → core

---

## 第四节：引擎层设计

### 当前状态（10文件，~2800行）

| 当前文件 | 行数 | 职责 |
|---------|------|------|
| `backtest/engine.py` | 611 | 信号级回测：Trade模拟、Walk-forward、权益曲线、指标 |
| `backtest/runner.py` | 113 | Qlib回测包装器（TopkDropoutStrategy） |
| `screener.py` | 201 | 4层筛选管线：风控→缠论→评分→排名 |
| `scoring.py` | 375 | 多因子评分：缠论+网格+动量+风险 |
| `risk.py` | 170 | 前置风控过滤器（ST/流动性/价格） |
| `realtime.py` | 159 | QMT实时行情（快照/广度/分时） |
| `fusion_engine.py` | 201 | 融合引擎：5层扫描 + T+1回测 |
| `fusion_scorer.py` | 310 | 主升浪120分评分（7维度） |
| `ultra_backtest.py` | 319 | 超短回测：集合竞价+封板质量+T+1 |
| `data_enrich.py` | 304 | 数据增强：市值/行业（归属数据层） |

### 问题诊断

1. **两个回测引擎各自为政** — `backtest/engine.py` 做信号级模拟，`fusion_engine.py` 内嵌自己的 `run_fusion_backtest`，`ultra_backtest.py` 又有自己的 `_compute_metrics`。指标计算逻辑重复3次。
2. **scoring 分裂** — `scoring.py`（缠论网格评分）和 `fusion_scorer.py`（主升浪评分）是两个独立评分系统，没有共享基础。
3. **融合引擎混合关注点** — 扫描+回测混在同一个文件里。
4. **`data_enrich.py` 放错层** — 市值/行业增强应该在数据层。

### 目标结构

```
engine/
├── __init__.py
├── backtest/
│   ├── __init__.py
│   ├── config.py          # BacktestConfig
│   ├── trade.py           # Trade 数据类
│   ├── simulator.py       # simulate_trade() 单笔模拟
│   ├── engine.py          # run_backtest(), run_walkforward_backtest()
│   ├── metrics.py         # _build_equity(), _compute_metrics() — 所有回测共享
│   └── qlib_runner.py     # Qlib TopkDropoutStrategy 包装器（不变）
├── screening/
│   ├── __init__.py
│   ├── config.py          # ScreenConfig
│   ├── screener.py        # screen() — 4层管线编排
│   └── risk.py            # RiskConfig, risk_filter, risk_summary
├── scoring/
│   ├── __init__.py
│   ├── config.py          # ScoreConfig
│   ├── chan.py            # Chan理论因子
│   ├── grid.py            # 网格交易因子
│   ├── momentum.py        # 动量/成交量因子
│   ├── risk.py            # 风险惩罚因子
│   └── composite.py       # compute_composite() + 网格参数锚定
├── fusion/
│   ├── __init__.py
│   ├── config.py          # FusionConfig
│   ├── scanner.py         # run_fusion_scan() 五层扫描
│   ├── backtest.py        # run_fusion_backtest() → 复用 backtest/metrics
│   └── scorer.py          # score_main_wave() 120分评分
├── ultra/
│   ├── __init__.py
│   ├── config.py          # UltraBacktest 配置
│   └── backtest.py        # 超短回测 → 复用 backtest/metrics
└── live/
    ├── __init__.py
    ├── realtime.py        # QMT实时行情（不变）
    └── polling.py         # 从 quant/polling.py 迁入
```

### 关键改动

1. **统一指标模块** — `backtest/metrics.py` 抽取 `_build_equity()` 和 `_compute_metrics()`，fusion 和 ultra 回测不再各自实现。
2. **scoring 子包按因子拆** — 4个因子模块 + 1个组合器，fusion scorer 保持独立（不同评分体系）。
3. **fusion 拆为3文件** — scanner / backtest / scorer 各司其职。
4. **`data_enrich.py` → `data/enrichment.py`** — 移到数据层。
5. **配置集中** — 每个子包有自己的 `config.py`。

---

## 第五节：ML层设计

### 当前状态（6文件，~543行）

| 当前文件 | 行数 | 职责 |
|---------|------|------|
| `models/trainer.py` | 122 | Walk-forward滚动训练循环 |
| `models/registry.py` | 23 | 模型注册表（Ridge + LightGBM） |
| `custom_handler.py` | 101 | Qlib DataHandler: 23个Alpha158特征 + 多周期标签 |
| `qlib_converter.py` | 184 | akshare缓存 → Qlib二进制格式转换 |
| `synth_data.py` | 59 | 合成A股数据生成器 |
| `pages/04_training.py` | 54 | Streamlit训练页面（归属UI层） |

### 问题诊断

1. **trainer metrics 是空的** — `run_walkforward()` 返回 `"metrics": None`，没有计算IC/ICIR/Rank IC
2. **qlib_converter 放错层** — 这是数据格式转换桥，应归属数据层
3. **synth_data 也是数据层职责** — 合成数据生成不应在 quant/ 根目录
4. **回测结果可视化缺失** — 训练完成后 prediction → backtest → visualization 的管线是断裂的

### 目标结构

```
ml/
├── __init__.py
├── registry.py          # MODEL_REGISTRY（扩展 CatBoost/TabNet 入口）
├── trainer.py           # run_walkforward() + 完整metrics（IC/ICIR/RankIC/分组收益）
├── handler.py           # AkshareHandler（从 custom_handler.py 迁入）
└── evaluation.py        # 新增：回测结果分析 + 可视化数据准备
```

**移到数据层：**
- `qlib_converter.py` → `data/qlib_bridge.py`
- `synth_data.py` → `data/synth.py`

### 关键改动

1. **补全 trainer metrics** — 每个 walk-forward 窗口训练后计算：IC、ICIR、Rank IC、分组收益（按预测分5组多空收益）
2. **新增 evaluation.py** — 对接 engine/backtest 的结果，生成可视化所需的结构化数据（权益曲线JSON、月度收益表、行业暴露等）
3. **registry 扩展** — 预留 CatBoost、TabNet 模型入口
4. **精简 handler.py** — 保持 Qlib DataHandlerLP 集成不变，只做文件改名和导入路径修正

---

## 第六节：券商层设计

### 当前状态（5文件，~851行）

| 当前文件 | 行数 | 职责 |
|---------|------|------|
| `auto_trader.py` | 212 | 自动交易V2：50/50组合，情绪调整，动态权重 |
| `xt_executor.py` | 250 | QMT执行器：连接/持仓/订单/成交查询，下单 |
| `notify.py` | 195 | 飞书通知：筛选报告 + 援军战法报告 |
| `qmt_export.py` | 123 | QMT数据导出（需QMT内置Python运行） |
| `polling.py` | 71 | 自适应轮询（应归属引擎层） |

### 问题诊断

1. **auto_trader 信号检测内联** — `zhang_signal()` 和 `ai_signal()` 直接在交易循环里写死，没有调用策略层
2. **polling.py 放错位置** — 这是引擎层/实盘模块的职责
3. **硬编码凭据** — QMT_PATH 在 auto_trader 和 xt_executor 各写一次，飞书 webhook URL 硬编码
4. **xt_executor 连接管理重复** — `auto_trader.connect()` 和 `xt_executor._init()` 各自连接 QMT

### 目标结构

```
broker/
├── __init__.py
├── config.py               # 统一配置：QMT路径/端口、飞书webhook（从环境变量读取）
├── qmt/
│   ├── __init__.py
│   ├── connection.py        # 单例连接管理（合并两处 connect）
│   ├── executor.py          # 下单/撤单/资产查询/持仓同步（从 xt_executor.py）
│   ├── exporter.py          # QMT数据导出工具（从 qmt_export.py）
│   └── gateway.py           # 新增：实时行情门面（封装 xtdata 调用）
├── notify/
│   ├── __init__.py
│   ├── base.py              # AbstractNotifier 接口
│   └── feishu.py            # 飞书机器人（从 notify.py）
├── auto_trader.py           # 重构：信号来自策略层，执行通过 executor
└── scheduler.py             # 新增：定时任务调度（扫描→通知→执行的编排）
```

**移到引擎层：**
- `polling.py` → `engine/live/polling.py`

### 关键改动

1. **auto_trader 解耦** — 信号检测改为调用 `strategy/zhang_relay.py` 和 `strategy/ai_gap_drive.py` 的策略类，auto_trader 只负责：调度→获取信号→风控检查→执行→日志
2. **统一连接管理** — `broker/qmt/connection.py` 单例模式
3. **凭据外部化** — QMT_PATH、飞书 webhook 从 `.env` 读取，`config.py` 提供默认值
4. **notify 抽象** — `base.py` 定义 `AbstractNotifier`，`feishu.py` 是实现
5. **新增 scheduler** — 定时扫描→通知→执行的编排逻辑从 auto_trader 无限循环中抽出

---

## 第七节：UI层设计

### 当前状态

- `main.py` (283行) + `pages/` (19个页面文件)
- 内嵌CSS ~40行散落在 main.py
- 无共享组件，每个页面独立渲染
- 所有页面 import `quant.*`，重构后需全局替换

### 问题诊断

1. **main.py 臃肿** — 283行混合CSS、数据查询（QMT连接检查×3次）、UI渲染、状态管理
2. **无共享组件** — 指标卡片、股票表格、图表等代码大量重复
3. **页面直接依赖旧路径** — `import quant.*`
4. **CSS散落** — 样式定义无法复用
5. **QMT连接检查重复** — main.py 里查了3次 QMT 连接

### 目标结构

```
main.py                       # Streamlit入口（压缩到~30行，路由+配置）
pages/                        # Streamlit约定，保留根目录
├── home.py                   # 首页（main.py body迁出，去数字前缀）
├── dashboard.py              # 市场概览
├── command.py                # 统一信号面板
├── screener.py               # 缠论筛选器
├── retreat.py                # 援军战法
├── main_wave.py              # 主升浪
├── ultra.py                  # 超短策略
├── fusion.py                 # 融合引擎
├── backtest.py               # 策略回测
├── training.py               # 模型训练
├── live.py                   # 实盘监控
├── monitor.py                # 风控监控
├── portfolio.py              # 投资组合
├── studio.py                 # AI Studio
├── policy.py                 # 政策风向
├── workbench.py              # 工作台
├── strategies.py             # 策略管理
├── config.py                 # 系统配置
└── logs.py                   # 系统日志

ui/                           # 共享UI层
├── __init__.py
├── theme.py                  # 统一CSS样式表
└── components/
    ├── __init__.py
    ├── cards.py              # stock_card, signal_card, role_card
    ├── charts.py             # equity_chart, drawdown_chart, pnl_histogram
    ├── metrics.py            # metrics_row, strategy_compare_table
    ├── tables.py             # trade_table, signal_table
    └── status.py             # qmt_status (单次查询，@st.cache_data缓存)
```

### 关键改动

1. **main.py 瘦身** — 只做 `st.set_page_config` + 导入 `pages/home.py` 内容
2. **theme.py 集中样式** — 所有CSS在一个文件，`from ui.theme import apply_theme`
3. **共享组件** — cards/charts/metrics/tables/status 五个模块，各页面统一引用
4. **页面去数字前缀** — 改为语义化文件名
5. **导入路径全局替换** — `quant.*` → `stock_monitor.*`

---

## 实现顺序

按照依赖关系从底层到上层：

1. **core/** — 基础层（第1节，已通过）
2. **data/** — 数据层（第2节，已通过） ，含 qlib_bridge + synth
3. **strategy/** — 策略层（第3节，已通过）
4. **engine/backtest/** — 回测引擎（先建 metrics.py 统一指标）
5. **engine/scoring/** — 评分系统
6. **engine/screening/** — 筛选管线
7. **engine/fusion/** + **engine/ultra/** + **engine/live/** — 融合/超短/实盘
8. **ml/** — ML层
9. **broker/** — 券商层
10. **ui/** — UI层 + pages路径修正

### 文件迁移总表

| 源路径 | 目标路径 |
|-------|---------|
| `quant/backtest/engine.py` | `engine/backtest/` 拆为5文件 |
| `quant/backtest/runner.py` | `engine/backtest/qlib_runner.py` |
| `quant/backtest/signal_adapter.py` | `strategy/signal_adapter.py`（第3节已规划） |
| `quant/screener.py` | `engine/screening/screener.py` |
| `quant/scoring.py` | `engine/scoring/` 拆为6文件 |
| `quant/risk.py` | `engine/screening/risk.py` |
| `quant/realtime.py` | `engine/live/realtime.py` |
| `quant/fusion_engine.py` | `engine/fusion/` 拆为 scanner + backtest |
| `quant/fusion_scorer.py` | `engine/fusion/scorer.py` |
| `quant/fusion_config.py` | `engine/fusion/config.py` |
| `quant/ultra_backtest.py` | `engine/ultra/backtest.py` |
| `quant/data_enrich.py` | `data/enrichment.py` |
| `quant/models/trainer.py` | `ml/trainer.py` |
| `quant/models/registry.py` | `ml/registry.py` |
| `quant/custom_handler.py` | `ml/handler.py` |
| `quant/qlib_converter.py` | `data/qlib_bridge.py` |
| `quant/synth_data.py` | `data/synth.py` |
| `quant/auto_trader.py` | `broker/auto_trader.py` |
| `quant/xt_executor.py` | `broker/qmt/executor.py` |
| `quant/notify.py` | `broker/notify/feishu.py` |
| `quant/qmt_export.py` | `broker/qmt/exporter.py` |
| `quant/polling.py` | `engine/live/polling.py` |
| `main.py` | 瘦身重构 |
| `pages/*.py` | 去数字前缀 + import路径替换 |
