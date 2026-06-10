# A股量化交易系统 - Claude Code 项目配置

## 项目概述
基于 QMT + akshare 双源数据的 A 股量化交易系统，包含五大战法（VCP、龙回潮、一进二、尾盘、Chokepoint）和自研回测引擎。

## 技术栈
- Python 3.10+
- 数据源：QMT（K线） + akshare（新闻/基本面）
- 数据库：SQLite（本地）/ PostgreSQL（可选）
- 可视化：matplotlib / plotly
- 测试：pytest

## 目录结构
quant_system/
├── data/                    # 数据目录（不提交 Git）
│   ├── raw_qmt/            # QMT 原始导出
│   ├── raw_akshare/        # akshare 原始下载
│   ├── processed/          # 清洗后数据
│   └── db/                 # SQLite 数据库
├── src/
│   ├── data_layer/         # 数据层（DataAPI、QMTReader、Cleaner）
│   ├── backtest/           # 回测引擎（Account、Executor、Engine）
│   ├── strategies/         # 五大战法
│   ├── risk_control/       # 风控模块
│   ├── execution/          # 实盘模拟
│   └── utils/              # 工具函数
├── tests/                  # 单元测试
├── config/                 # 配置文件
├── notebooks/              # 分析笔记本
└── reports/                # 回测报告输出

## 可用 ECC 技能
- /backtest - 运行单战法回测
- /vcp-scan - 扫描 VCP 形态
- /data-sync - 同步双源数据
- /strategy-review - 审查战法代码

## 可用 ECC Agents
- @quant-architect - 架构设计、核心算法
- @quant-backtester - 回测引擎开发
- @quant-risk-manager - 风控模块开发

## 数据规范
- 所有数据通过 DataAPI 获取，路径：src/data_layer/api.py
- 股票代码格式：统一为 6 位数字（如 000001），不带后缀
- 日期格式：YYYYMMDD（字符串）或 datetime 对象
- 价格数据：默认前复权（qfq）

## 战法规范
- 每个战法独立文件，继承 BaseStrategy
- 必须预留 chokepoint_score 参数
- 必须通过 20 个历史案例单元测试（一致率 >= 90%）
- 未通过验收的战法禁止并入回测引擎

## 风控红线
- 单票仓位 <= 20%
- 单板块 <= 50%
- 总回撤 > 20% 强制清仓
- 单日亏损 > 5% 停止交易

## 当前阶段
见 .claude/SESSION_CONTEXT.md

## 联系方式
- 数据问题：检查 QMT 导出路径和 akshare 接口状态
- 代码问题：先运行 pytest 确认测试状态
- 架构问题：咨询 @quant-architect
