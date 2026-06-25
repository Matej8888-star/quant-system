# SAES — Strategy Auto-Evolution System

## Overview

Fully automated genetic algorithm that evolves trading strategy parameters
without human intervention. Initial population seeded from VCP, OneTwo, and
Chokepoint gene pools. Fitness evaluated via batch backtesting. Elite
strategies pass a four-gate quality checkpoint.

## Architecture

```
src/evolution/
├── __init__.py                  # Package exports
├── strategy_dna.py              # StrategyDNA: chromosome with YAML, mutate, crossover
├── gene_library.py              # 31 genes from VCP/OneTwo/Chokepoint with bounds
├── fitness_gate.py              # 4-gate quality check + composite rank score
├── evolution_engine.py          # Main loop: evaluate → select → breed → replace
├── auto_backtest_batch.py       # Parallel backtest wrapper (reuses existing engine)
└── strategy_registry.py         # YAML persistence: config/strategies/auto/*.yaml
```

## Gene Pool (31 genes)

| Category | Count | Sources | Examples |
|----------|-------|---------|----------|
| Entry | 24 | VCP, OneTwo, Chokepoint | cup_detection.window_min, seal_score.t_bar, chokepoint.min_score |
| Exit | 6 | VCP, OneTwo, Generic | exit.hard_stop_multiplier, exit.take_profit_1_multiplier |
| Filter | 8 | VCP, OneTwo, Generic | prefilter.min_close_price, config.min_score |

## Fitness Gate

| Metric | Threshold | Type |
|--------|-----------|------|
| Win Rate | ≥ 55% | HARD |
| Sharpe Ratio | ≥ 0.5 | HARD |
| Max Drawdown | < 15% | HARD |
| Trade Count | ≥ 20 | HARD |

## Evolution Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| population_size | 30 | DNAs per generation |
| max_generations | 100 | Hard stop |
| target_count | 5 | Stop when N DNAs pass gate |
| stagnation_limit | 10 | No-improvement generations before stop |
| mutation_rate | 0.20 | Per-gene mutation probability |
| crossover_rate | 0.50 | Crossover vs clone probability |
| elite_count | 3 | Top N carried unchanged |
| n_workers | 4 | Parallel backtest processes |

## Genetic Operations

**Mutation**: For each gene, with probability=mutation_rate:
- Float/Int: perturb by 5-20% of (max-min) range, clamp to bounds
- Choice: random pick from allowed values
- Bool: flip

**Crossover**: For each gene key, randomly pick from parent A or parent B.
Child generation = max(parent gens) + 1.

**Selection**: Tournament (k=3), elites preserved.

## Safety Constraints

- `evolution.enabled: false` by default (config/evolution.yaml)
- All evolved strategies: `enabled: false`
- Zero modification to existing strategy core code
- Zero modification to existing data paths or schemas
- Batch backtest is read-only on data
- No auto-deployment to live/simulation trading

## Usage

```python
from src.evolution import EvolutionEngine

engine = EvolutionEngine("config/evolution.yaml")
engine.load_population()  # or engine.init_population() for fresh start

while not engine.check_termination():
    engine.run_generation()
    engine.save_population()

qualified = engine.get_qualified()
for dna in qualified:
    print(dna)
```

## File Inventory

| File | Purpose | Test Count |
|------|---------|------------|
| strategy_dna.py | Chromosome with genetic ops | 19 |
| gene_library.py | Gene definitions + factories | 10 |
| fitness_gate.py | Quality gate + ranking | 18 |
| evolution_engine.py | Main evolution loop | 13 |
| strategy_registry.py | YAML persistence | 9 |
| auto_backtest_batch.py | Parallel backtest | (integration) |
| **Total** | | **71** |
