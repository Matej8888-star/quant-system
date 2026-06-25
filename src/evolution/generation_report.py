"""GenerationReport — per-generation analysis and adaptive guidance.

After each generation, analyzes what worked and what didn't,
producing actionable insights for the next generation.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional
from datetime import datetime
import numpy as np

from .strategy_dna import StrategyDNA
from .gene_library_v2 import GeneLibraryV2, ENTRY_GENES_V2, EXIT_GENES_V2, FILTER_GENES_V2


@dataclass
class GeneCorrelation:
    """Correlation between a gene value and fitness outcomes."""
    gene_name: str
    category: str  # entry / exit / filter
    best_mean: float   # Mean value among top-5 DNAs
    worst_mean: float  # Mean value among bottom-5 DNAs
    correlation_score: float  # Normalized difference: positive = higher value better
    direction: str  # "higher_better" | "lower_better" | "neutral"


@dataclass
class GenerationReport:
    """Full analysis of a single generation."""

    generation: int
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    # Population stats
    population_size: int = 0
    qualified_count: int = 0
    evaluated_count: int = 0

    # Best DNA
    best_dna_id: str = ""
    best_win_rate: float = 0
    best_sharpe: float = 0
    best_max_dd: float = 0
    best_trades: int = 0
    best_rank_score: float = 0
    best_genes: dict = field(default_factory=dict)

    # Population aggregates
    avg_win_rate: float = 0
    avg_sharpe: float = 0
    avg_max_dd: float = 0
    top5_win_rate: float = 0
    top5_sharpe: float = 0

    # Progress
    rank_improvement: float = 0  # vs previous generation's best
    win_rate_improvement: float = 0

    # Gene analysis
    gene_correlations: List[GeneCorrelation] = field(default_factory=list)

    # Adaptive guidance
    recommendations: List[str] = field(default_factory=list)
    adjusted_genes: Dict[str, dict] = field(default_factory=dict)

    def to_markdown(self) -> str:
        """Render report as Markdown."""
        lines = [
            f"# SAES 进化报告 — Generation {self.generation}",
            f"\n**时间**: {self.timestamp[:19]}",
            f"**种群**: {self.population_size} DNA | **达标**: {self.qualified_count} | **评估**: {self.evaluated_count}",
            "",
            "## 1. 最优 DNA",
            "",
            f"| 指标 | 值 | 门槛 | 状态 |",
            f"|------|-----|------|------|",
        ]

        metrics = [
            ("胜率", f"{self.best_win_rate:.1f}%", "≥55%", "✅" if self.best_win_rate >= 55 else "❌"),
            ("夏普", f"{self.best_sharpe:.2f}", "≥0.5", "✅" if self.best_sharpe >= 0.5 else "❌"),
            ("最大回撤", f"{self.best_max_dd:.1f}%", "<15%", "✅" if self.best_max_dd < 15 else "❌"),
            ("交易数", str(self.best_trades), "≥20", "✅" if self.best_trades >= 20 else "❌"),
        ]
        for name, val, target, status in metrics:
            lines.append(f"| {name} | {val} | {target} | {status} |")

        passed_count = sum(1 for _, _, _, s in metrics if "✅" in s)
        lines.append(f"\n**达标率**: {passed_count}/4 | **综合评分**: {self.best_rank_score:.4f}")

        # Best gene snapshot
        if self.best_genes:
            lines.append("\n### 关键基因快照\n")
            lines.append("| 基因 | 值 | 类别 |")
            lines.append("|------|-----|------|")
            for gene, value in list(self.best_genes.items())[:12]:
                cat = "entry" if gene in self.best_genes else "exit"
                lines.append(f"| {gene} | {value} | {cat} |")

        # Population health
        lines.append("\n## 2. 种群健康\n")
        lines.append(f"| 指标 | Top-1 | Top-5 均值 | 全种群均值 |")
        lines.append(f"|------|-------|-----------|------------|")
        lines.append(f"| 胜率 | {self.best_win_rate:.1f}% | {self.top5_win_rate:.1f}% | {self.avg_win_rate:.1f}% |")
        lines.append(f"| 夏普 | {self.best_sharpe:.2f} | {self.top5_sharpe:.2f} | {self.avg_sharpe:.2f} |")
        lines.append(f"| 最大回撤 | {self.best_max_dd:.1f}% | — | {self.avg_max_dd:.1f}% |")

        # Progress
        lines.append("\n## 3. 进化趋势\n")
        if self.rank_improvement > 0:
            lines.append(f"📈 综合评分提升: +{self.rank_improvement:.4f}")
        elif self.rank_improvement < 0:
            lines.append(f"📉 综合评分退步: {self.rank_improvement:.4f}")
        else:
            lines.append("➡️ 首代，无对比基准")

        if self.win_rate_improvement > 0:
            lines.append(f"📈 胜率提升: +{self.win_rate_improvement:.1f}pp")

        # Gene correlations
        if self.gene_correlations:
            lines.append("\n## 4. 基因-胜率关联分析\n")
            lines.append("| 基因 | 方向 | 关联强度 | 优胜均值 | 劣后均值 |")
            lines.append("|------|------|----------|----------|----------|")
            for gc in self.gene_correlations[:10]:
                direction = "⬆高更好" if gc.direction == "higher_better" else ("⬇低更好" if gc.direction == "lower_better" else "➡中性")
                lines.append(f"| {gc.gene_name} | {direction} | {gc.correlation_score:.3f} | {gc.best_mean:.3f} | {gc.worst_mean:.3f} |")

        # Recommendations
        if self.recommendations:
            lines.append("\n## 5. 下一代优化建议\n")
            for i, rec in enumerate(self.recommendations, 1):
                lines.append(f"{i}. {rec}")

        # Adjusted genes
        if self.adjusted_genes:
            lines.append("\n## 6. 自适应参数调整\n")
            lines.append("| 基因 | 调整前 | 调整后 | 依据 |")
            lines.append("|------|--------|--------|------|")
            for gene, adj in self.adjusted_genes.items():
                lines.append(f"| {gene} | {adj.get('before', '?')} | {adj.get('after', '?')} | {adj.get('reason', '')} |")

        lines.append(f"\n---\n*SAES Generation {self.generation} · 自动生成*")
        return "\n".join(lines)


def build_report(
    population: List[StrategyDNA],
    generation: int,
    qualified: List[StrategyDNA],
    prev_best_rank: float = 0,
    prev_best_wr: float = 0,
) -> GenerationReport:
    """Analyze a generation and produce a full report.

    Args:
        population: All DNAs (sorted by rank, best first).
        generation: Generation number.
        qualified: DNAs that passed the fitness gate.
        prev_best_rank: Best rank score from previous gen (0 if first).
        prev_best_wr: Best win rate from previous gen (0 if first).

    Returns:
        GenerationReport with analysis and recommendations.
    """
    report = GenerationReport(
        generation=generation,
        population_size=len(population),
        qualified_count=len(qualified),
        evaluated_count=sum(1 for d in population if d.fitness is not None),
    )

    if not population or not population[0].fitness:
        return report

    # Top DNA
    best = population[0]
    f = best.fitness
    report.best_dna_id = best.dna_id
    report.best_win_rate = f.get("win_rate", 0)
    report.best_sharpe = f.get("sharpe", 0)
    report.best_max_dd = f.get("max_drawdown", 0)
    report.best_trades = int(f.get("trades", 0))
    report.best_rank_score = getattr(best, '_rank', 0)

    # All genes from best DNA
    all_best_genes = {}
    all_best_genes.update(best.entry_genes)
    all_best_genes.update(best.exit_genes)
    all_best_genes.update(best.filter_genes)
    report.best_genes = all_best_genes

    # Population aggregates
    fits = [d.fitness for d in population if d.fitness]
    report.avg_win_rate = np.mean([f.get("win_rate", 0) for f in fits])
    report.avg_sharpe = np.mean([f.get("sharpe", 0) for f in fits])
    report.avg_max_dd = np.mean([f.get("max_drawdown", 0) for f in fits])

    top5 = fits[:5] if len(fits) >= 5 else fits
    report.top5_win_rate = np.mean([f.get("win_rate", 0) for f in top5])
    report.top5_sharpe = np.mean([f.get("sharpe", 0) for f in top5])

    # Progress
    report.rank_improvement = report.best_rank_score - prev_best_rank if prev_best_rank else 0
    report.win_rate_improvement = report.best_win_rate - prev_best_wr if prev_best_wr else 0

    # Gene-fitness correlation
    report.gene_correlations = _analyze_gene_correlations(population)
    report.recommendations = _generate_recommendations(report, population)
    report.adjusted_genes = _compute_adaptive_adjustments(report, population)

    return report


def _analyze_gene_correlations(population: List[StrategyDNA]) -> List[GeneCorrelation]:
    """Find which genes strongly correlate with fitness outcomes."""
    if len(population) < 6:
        return []

    top_n = max(2, len(population) // 5)
    top_dnas = population[:top_n]
    bottom_dnas = population[-top_n:]

    all_genes = GeneLibraryV2.all_genes()
    correlations = []

    for gene_name, gene_def in all_genes.items():
        # Determine category
        if gene_name in ENTRY_GENES_V2:
            category = "entry"
            top_vals = [d.entry_genes.get(gene_name, 0) for d in top_dnas]
            bot_vals = [d.entry_genes.get(gene_name, 0) for d in bottom_dnas]
        elif gene_name in EXIT_GENES_V2:
            category = "exit"
            top_vals = [d.exit_genes.get(gene_name, 0) for d in top_dnas]
            bot_vals = [d.exit_genes.get(gene_name, 0) for d in bottom_dnas]
        else:
            category = "filter"
            top_vals = [d.filter_genes.get(gene_name, 0) for d in top_dnas]
            bot_vals = [d.filter_genes.get(gene_name, 0) for d in bottom_dnas]

        # Only analyze numeric genes
        numeric_top = [v for v in top_vals if isinstance(v, (int, float))]
        numeric_bot = [v for v in bot_vals if isinstance(v, (int, float))]
        if not numeric_top or not numeric_bot:
            continue

        best_mean = np.mean(numeric_top)
        worst_mean = np.mean(numeric_bot)
        diff = best_mean - worst_mean

        # Normalize by gene range
        vmin = gene_def.get("min", 0)
        vmax = gene_def.get("max", 100)
        gene_range = max(vmax - vmin, 0.001)
        correlation_score = round(abs(diff) / gene_range, 4)

        if diff > gene_range * 0.05:
            direction = "higher_better"
        elif diff < -gene_range * 0.05:
            direction = "lower_better"
        else:
            direction = "neutral"

        correlations.append(GeneCorrelation(
            gene_name=gene_name,
            category=category,
            best_mean=round(best_mean, 4),
            worst_mean=round(worst_mean, 4),
            correlation_score=correlation_score,
            direction=direction,
        ))

    correlations.sort(key=lambda c: c.correlation_score, reverse=True)
    return correlations


def _generate_recommendations(report: GenerationReport,
                              population: List[StrategyDNA]) -> List[str]:
    """Generate actionable recommendations for the next generation."""
    recs = []

    # Win rate gap
    if report.best_win_rate < 55:
        gap = 55 - report.best_win_rate
        recs.append(f"胜率距达标差 {gap:.1f}pp — 下一代优先选择胜率>50%的DNA作为亲本")

    # Sharpe
    if report.best_sharpe < 0.5:
        recs.append(f"夏普 {report.best_sharpe:.2f} 未达标 — 收紧止损基因 (exit.hard_stop_multiplier ↑)")

    # Diversity check
    if len(population) >= 5:
        wr_values = [d.fitness.get("win_rate", 0) for d in population[:5] if d.fitness]
        if wr_values and max(wr_values) - min(wr_values) < 3:
            recs.append("种群胜率差异<3pp，多样性不足 — 建议提高变异率或引入随机DNA")

    # Stagnation warning
    if abs(report.rank_improvement) < 0.001 and report.generation > 0:
        recs.append("本代无明显进步 — 检查是否陷入局部最优，考虑扩大变异范围")

    # Gene-specific recommendations
    for gc in report.gene_correlations[:3]:
        if gc.direction == "higher_better" and gc.correlation_score > 0.1:
            recs.append(f"基因 [{gc.gene_name}] 偏高有益 (关联度 {gc.correlation_score:.3f}) — 下一代向高位偏移")

    if not recs:
        recs.append("种群健康，继续当前进化策略")

    return recs


def _compute_adaptive_adjustments(report: GenerationReport,
                                   population: List[StrategyDNA]) -> Dict[str, dict]:
    """Compute adaptive gene adjustments: bias mutation toward winning values.

    For genes with strong correlation to fitness, narrow mutation bounds
    toward the best-performing range.
    """
    adjustments = {}

    for gc in report.gene_correlations:
        if gc.correlation_score < 0.05 or gc.direction == "neutral":
            continue

        gene_def = GeneLibraryV2.all_genes().get(gc.gene_name, {})
        vmin = gene_def.get("min")
        vmax = gene_def.get("max")
        if vmin is None or vmax is None:
            continue

        if gc.direction == "higher_better":
            # Bias toward higher values: raise min
            new_min = gc.best_mean - (gc.best_mean - vmin) * 0.5
            new_max = vmax
        else:
            # Bias toward lower values: lower max
            new_min = vmin
            new_max = gc.best_mean + (vmax - gc.best_mean) * 0.5

        # Only record if change is significant (>2% of range)
        gene_range = vmax - vmin
        if abs(new_min - vmin) > gene_range * 0.02 or abs(new_max - vmax) > gene_range * 0.02:
            adjustments[gc.gene_name] = {
                "before": f"[{vmin}, {vmax}]",
                "after": f"[{round(new_min, 4)}, {round(new_max, 4)}]",
                "reason": f"优胜DNA此基因均值为 {gc.best_mean:.3f}，向此值收窄搜索范围",
            }

    return adjustments
