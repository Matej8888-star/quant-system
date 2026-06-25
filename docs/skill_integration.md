# SAES Skill Integration — ECC v1.1

## 8 个 Skill 调用点

| 阶段 | Skill | 位置 | 输入 | 降级 |
|------|-------|------|------|------|
| Gen N 开始前 | `writing-plans` | `run_generation()` L148 | 种群 YAML、上代结果、基因库 v2 | `WritingPlansAdapter` — 审计结果生成默认计划 |
| 回测执行前 | `executing-plans` | `run_generation()` L159 | DNA 数量、股票池、日期、workers | `ExecutingPlansAdapter` — 返回执行计划元数据 |
| 回测完成后 | `verification-before-completion` | `run_generation()` L175 | 30 个 DNA 结果 | `VerificationAdapter` — 脏数据/异常收益检测 |
| 发现异常时 | `systematic-debugging` | `run_generation()` L183 | 错误日志、异常 DNA ID | `DebuggingAdapter` — 已知错误模式匹配 |
| 新 DNA 生成后 | `code-review` | `run_generation()` L218 | DNA YAML、参数逻辑 | `CodeReviewAdapter` — 过拟合/数据泄露检测 |
| 每代结束时 | `spreadsheets` | `run_generation()` L243 | 全代绩效数据 | `SpreadsheetsAdapter` — CSV + Markdown 导出 |
| 每代结束时 | `git-worktrees` | `run_generation()` L230 | 代码目录快照 | `WorktreesAdapter` — zip 快照 |
| 全程注入 | `memory` | 多处注入点 | 上下文状态 | `MemoryAdapter` — 读取 memory/*.md |

## 数据流

```
┌─────────────────────────────────────────────────────────────┐
│                    EvolutionEngine.run_generation()          │
├─────────────────────────────────────────────────────────────┤
│  1. writing-plans ──→ 生成执行计划 (reports/evolution/)      │
│  2. memory (pre) ──→ 注入上下文记忆                          │
│  3. executing-plans ──→ 回测编排元数据                       │
│  4. _evaluate_population() ──→ batch_backtest()              │
│  5. verification ──→ 结果校验 (异常→debugging)               │
│  6. systematic-debugging ──→ 错误诊断 (条件触发)             │
│  7. Fitness gate → rank → select → crossover → mutate       │
│  8. code-review ──→ 新 DNA 审查                             │
│  9. git-worktrees ──→ 快照备份 (exports/snapshots/)          │
│ 10. spreadsheets ──→ CSV+MD 导出 (reports/evolution/)        │
│ 11. memory (post) ──→ 记录代际状态                           │
└─────────────────────────────────────────────────────────────┘
```

## 降级策略

```
Tier 1: Claude Code CLI (claude --skill {name} --input {tmp.json})
  ↓ 不可用/超时
Tier 2: .claude/skills/{name}.md prompt 模板
  ↓ 文件不存在
Tier 3: 内置 Python 适配器 (skill_adapters/*.py)
  ↓ 适配器缺失
返回 {"status": "FAILED", "data": null, "warnings": [...]}
```

## 配置开关

`config/skills.yaml`:
```yaml
skills:
  enabled: false  # 总开关，默认关闭
  writing-plans:
    enabled: false  # 子开关，默认关闭
    timeout: 60
    priority: 0
  # ... 其余 7 个 skill
```

全部 `enabled: false` 时进化引擎行为与基线完全一致（128 测试通过）。

## Guard Rails

| 规则 | 阈值 | 动作 |
|------|------|------|
| 过拟合 | Sharpe > 3.0 且 trades < 30 | terminate_dna |
| 数据泄露 | train/test 日期重叠 | reject |
| 调度超时 | 单代 > 900s | 剩余 skill 跳过 |

## 文件清单

| 文件 | 用途 |
|------|------|
| `config/skills.yaml` | Skill 配置 |
| `src/evolution/skill_dispatcher.py` | 调度器核心 |
| `src/evolution/skill_adapters/__init__.py` | 适配器注册 |
| `src/evolution/skill_adapters/adapter_*.py` | 8 个内置适配器 |
| `tests/test_evolution/test_skill_dispatcher.py` | 22 个契约测试 |
| `docs/skill_integration.md` | 本文档 |
