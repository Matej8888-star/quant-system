# Agent 规范 — Stock Monitor v3.2

## 铁律
1. 新模块默认 `enabled: false`
2. 回归测试 308+ 必须全过
3. 密码/Token 只走环境变量
4. 单条指令 ≤3000 字符
5. 生产环境只读审查，禁止直接修改
6. 敏感信息不在对话中发送
7. 任务计划四层防护必须完整
8. 数据降级链：QMT → JQData → 缓存
9. 原型验证与生产隔离：Codex 原型阶段允许全栈改动，生产阶段禁止直接修改代码，必须通过 ECC 链路合并

## 分工
| 角色 | 代号 | 职责 | 权限 |
|------|------|------|------|
| Kimi | 大脑 | 决策、审阅、下指令 | 不碰代码 |
| Hermes | 调度 | 路由、日志 | 不打回则放行 |
| Claude Code | 执行 | 写代码、跑测试、部署 | 生产只改指定文件 |
| Codex | 原型 | 快速验证 | 原型全栈，生产隔离 |

## 量化专项 Agents
| Agent | 职责 | 调用 |
|-------|------|------|
| quant-architect | 系统架构、战法接口 | 设计新模块 |
| quant-backtester | 回测引擎、订单模拟 | 回测逻辑 |
| quant-risk-manager | 风控、仓位、止损 | 风控规则 |
| code-reviewer | 代码审查 | 所有 PR 前 |
| python-reviewer | Python 专项 | Python 代码 |
| performance-optimizer | 性能优化 | I/O/内存瓶颈 |

## Skills
| Skill | 对应文件 | 能力 |
|-------|---------|------|
| Quant-Architect | config/quant-architect.yaml | 策略设计 |
| Data-Engineer | config/data-engineer.yaml | 采集清洗 |
| Backtest-Engineer | config/backtest-engineer.yaml | 回测分析 |
| Risk-Engineer | config/risk-engineer.yaml | 仓位情绪体 |
| Strategy-Engineer | config/strategy-engineer.yaml | 战法实现 |
| DevOps-Engineer | config/devops-engineer.yaml | 监控告警 |

## 协作
需求 → Kimi 审阅 → 指令 → Hermes 路由 → Claude Code 执行 → 测试 → 合并

## 安全
- 认证：JQDATA_PASSWORD、SM_API_TOKEN 环境变量
- 代码：config/*.yaml 进 .gitignore
- 网络：防火墙只放行 192.168.1.0/24

## 飞书
cc-connect WebSocket 直连，无需 DDNS/端口映射

## 日常使用规则

### 核心原则
靠项目记忆承接上下文，不靠单条长对话堆叠历史；不同子任务必须分开会话。

### 强制命令
- 对话满 6-8 轮 / 完成一个子任务 → 执行 `/compact` 压缩历史，仅保留核心结论与参数，丢弃调试过程
- 切换子任务（因子研发 / 策略回测 / 实盘改造 / 报错排查） → 执行 `/new` 开全新会话

### 标准流程
1. 启动自动加载项目规则与记忆（Agent.md + memory/context.md + memory/decisions.md）
2. 单子任务单会话
3. 任务结束将有效结论更新到 memory/decisions.md
4. 会话归档不复用

### 量化场景附加规则
- 大批量回测结果直接写入本地文件（reports/），不完整打印到对话
- 默认精简输出，无询问不输出冗余原理讲解
- `/compact` 后提示用户是否将有效结论写入 memory/decisions.md
- 自动检测对话中的密码/Token，提示用户删除

### 记忆同步
- 会话层：单次任务调试过程，不沉淀
- 项目层：验证有效的方案、决策、踩坑 → 写入 memory/
- 资产层：跨项目复用经验 → 人工审核后归档到 Obsidian
