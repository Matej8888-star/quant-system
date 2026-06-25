"""GeneLibrary — factor gene pool extracted from VCP, OneTwo, Chokepoint.

Each gene has: name, type (float/int/choice/bool), min/max/values, default, step.
Used by StrategyDNA.mutate() for bounds enforcement and by EvolutionEngine
for initial population generation.
"""

from typing import Dict, Any, List

# ── Entry Genes: when to buy ──

ENTRY_GENES: Dict[str, Dict[str, Any]] = {
    # VCP — Cup Detection
    "cup_detection.window_min": {
        "type": "int", "min": 10, "max": 40, "default": 20, "step": 5,
        "source": "vcp", "description": "Minimum cup lookback bars",
    },
    "cup_detection.window_max": {
        "type": "int", "min": 60, "max": 200, "default": 120, "step": 20,
        "source": "vcp", "description": "Maximum cup lookback bars",
    },
    "cup_detection.drawdown_min": {
        "type": "float", "min": 0.05, "max": 0.20, "default": 0.10, "step": 0.025,
        "source": "vcp", "description": "Minimum decline from cup peak",
    },
    "cup_detection.drawdown_max": {
        "type": "float", "min": 0.30, "max": 0.55, "default": 0.42, "step": 0.025,
        "source": "vcp", "description": "Maximum decline from cup peak",
    },
    "cup_detection.round_bottom_tolerance": {
        "type": "float", "min": 1.02, "max": 1.10, "default": 1.05, "step": 0.01,
        "source": "vcp", "description": "Round bottom detection tolerance",
    },
    "cup_detection.bottom_volume_ratio": {
        "type": "float", "min": 0.40, "max": 0.85, "default": 0.65, "step": 0.05,
        "source": "vcp", "description": "Bottom volume vs cup volume ratio",
    },

    # VCP — Handle Detection
    "handle_detection.length_min": {
        "type": "int", "min": 5, "max": 15, "default": 10, "step": 1,
        "source": "vcp", "description": "Minimum handle bars",
    },
    "handle_detection.length_max": {
        "type": "int", "min": 30, "max": 70, "default": 50, "step": 10,
        "source": "vcp", "description": "Maximum handle bars",
    },
    "handle_detection.max_height_ratio": {
        "type": "float", "min": 1.00, "max": 1.05, "default": 1.02, "step": 0.005,
        "source": "vcp", "description": "Handle high vs cup top ratio",
    },
    "handle_detection.min_local_troughs": {
        "type": "int", "min": 1, "max": 4, "default": 2, "step": 1,
        "source": "vcp", "description": "Minimum contraction troughs",
    },
    "handle_detection.volume_ratio": {
        "type": "float", "min": 0.60, "max": 0.95, "default": 0.80, "step": 0.05,
        "source": "vcp", "description": "Late vs early handle volume ratio",
    },

    # OneTwo — Limit-Up + Next-Day Gap
    "limit_up.threshold_pct": {
        "type": "float", "min": 0.07, "max": 0.10, "default": 0.095, "step": 0.005,
        "source": "one_two", "description": "Daily gain limit-up threshold",
    },
    "next_day_gap.min_pct": {
        "type": "float", "min": 0.005, "max": 0.03, "default": 0.01, "step": 0.005,
        "source": "one_two", "description": "Minimum next-day gap",
    },
    "next_day_gap.max_pct": {
        "type": "float", "min": 0.04, "max": 0.10, "default": 0.07, "step": 0.01,
        "source": "one_two", "description": "Maximum next-day gap",
    },

    # OneTwo — Seal Quality Scores
    "seal_score.one_word_board": {
        "type": "int", "min": 15, "max": 40, "default": 30, "step": 5,
        "source": "one_two", "description": "One-word board seal score",
    },
    "seal_score.t_bar": {
        "type": "int", "min": 10, "max": 30, "default": 20, "step": 5,
        "source": "one_two", "description": "T-bar seal score",
    },
    "seal_score.solid_body": {
        "type": "int", "min": 5, "max": 20, "default": 10, "step": 5,
        "source": "one_two", "description": "Solid body seal score",
    },

    # OneTwo — Scoring
    "scoring.base_score": {
        "type": "int", "min": 20, "max": 60, "default": 40, "step": 5,
        "source": "one_two", "description": "Base score for valid setup",
    },
    "scoring.gap_quality_high": {
        "type": "int", "min": 10, "max": 30, "default": 20, "step": 5,
        "source": "one_two", "description": "High gap quality bonus",
    },
    "scoring.volume_bonus": {
        "type": "int", "min": 5, "max": 20, "default": 10, "step": 5,
        "source": "one_two", "description": "Volume surge bonus score",
    },
    "scoring.volume_threshold": {
        "type": "float", "min": 1.0, "max": 2.0, "default": 1.2, "step": 0.1,
        "source": "one_two", "description": "Volume surge threshold ratio",
    },

    # Chokepoint — Scoring thresholds
    "chokepoint.min_score": {
        "type": "int", "min": 40, "max": 70, "default": 55, "step": 5,
        "source": "chokepoint", "description": "Minimum chokepoint score",
    },
    "chokepoint.ratings.S": {
        "type": "int", "min": 75, "max": 95, "default": 85, "step": 5,
        "source": "chokepoint", "description": "S-grade rating threshold",
    },
    "chokepoint.ratings.A": {
        "type": "int", "min": 60, "max": 80, "default": 70, "step": 5,
        "source": "chokepoint", "description": "A-grade rating threshold",
    },
}

# ── Exit Genes: when to sell ──

EXIT_GENES: Dict[str, Dict[str, Any]] = {
    # VCP Exit
    "exit.hard_stop_multiplier": {
        "type": "float", "min": 0.85, "max": 0.95, "default": 0.92, "step": 0.01,
        "source": "vcp", "description": "Hard stop loss multiplier (1 - stop%)",
    },
    "exit.take_profit_1_multiplier": {
        "type": "float", "min": 1.10, "max": 1.40, "default": 1.25, "step": 0.05,
        "source": "vcp", "description": "First take-profit target multiplier",
    },
    "exit.trailing_stop_multiplier": {
        "type": "float", "min": 0.80, "max": 0.92, "default": 0.85, "step": 0.01,
        "source": "vcp", "description": "Trailing stop from peak",
    },

    # OneTwo Exit
    "exit.stop_loss_multiplier": {
        "type": "float", "min": 0.90, "max": 0.98, "default": 0.95, "step": 0.01,
        "source": "one_two", "description": "Stop loss multiplier (-5% at 0.95)",
    },
    "exit.target_multiplier": {
        "type": "float", "min": 1.05, "max": 1.20, "default": 1.10, "step": 0.01,
        "source": "one_two", "description": "Profit target multiplier (+10% at 1.10)",
    },

    # Generic Exit
    "exit.max_hold_days": {
        "type": "int", "min": 3, "max": 20, "default": 10, "step": 1,
        "source": "generic", "description": "Maximum holding days (time stop)",
    },
}

# ── Filter Genes: pre-trade quality gates ──

FILTER_GENES: Dict[str, Dict[str, Any]] = {
    "prefilter.min_close_price": {
        "type": "float", "min": 2.0, "max": 15.0, "default": 5.0, "step": 1.0,
        "source": "vcp", "description": "Minimum close price (CNY)",
    },
    "prefilter.min_avg_volume": {
        "type": "int", "min": 3000, "max": 30000, "default": 10000, "step": 2000,
        "source": "vcp", "description": "Minimum 50-bar avg volume (手)",
    },
    "prefilter.min_data_length": {
        "type": "int", "min": 20, "max": 80, "default": 40, "step": 10,
        "source": "vcp", "description": "Minimum bars for scan",
    },
    "ma_alignment.bullish_alignment": {
        "type": "int", "min": 5, "max": 20, "default": 10, "step": 5,
        "source": "one_two", "description": "MA5>MA10>MA20 bonus score",
    },
    "ma_alignment.ma5_above_ma20": {
        "type": "int", "min": 2, "max": 10, "default": 5, "step": 1,
        "source": "one_two", "description": "MA5>MA20 partial bonus",
    },
    "config.min_score": {
        "type": "float", "min": 30.0, "max": 70.0, "default": 50.0, "step": 5.0,
        "source": "generic", "description": "Minimum signal score threshold",
    },
    "config.min_rr": {
        "type": "float", "min": 1.0, "max": 2.5, "default": 1.5, "step": 0.25,
        "source": "generic", "description": "Minimum risk/reward ratio",
    },
}


class GeneLibrary:
    """Central gene definitions for the SAES system.

    Provides bounds information for mutation and initial population generation.
    """

    @staticmethod
    def all_genes() -> Dict[str, Dict[str, Any]]:
        """Return merged dict of all gene definitions."""
        result = {}
        result.update(ENTRY_GENES)
        result.update(EXIT_GENES)
        result.update(FILTER_GENES)
        return result

    @staticmethod
    def gene_names_by_category() -> Dict[str, List[str]]:
        """Return {category: [gene_names]}."""
        return {
            "entry": list(ENTRY_GENES.keys()),
            "exit": list(EXIT_GENES.keys()),
            "filter": list(FILTER_GENES.keys()),
        }

    @staticmethod
    def default_dna() -> "StrategyDNA":
        """Create a DNA with all default gene values."""
        from .strategy_dna import StrategyDNA

        return StrategyDNA(
            entry_genes={k: v["default"] for k, v in ENTRY_GENES.items()},
            exit_genes={k: v["default"] for k, v in EXIT_GENES.items()},
            filter_genes={k: v["default"] for k, v in FILTER_GENES.items()},
        )

    @staticmethod
    def random_dna() -> "StrategyDNA":
        """Create a DNA with randomly sampled gene values within bounds."""
        import random
        from .strategy_dna import StrategyDNA

        def sample(gene_def):
            t = gene_def["type"]
            if t == "float":
                v = random.uniform(gene_def.get("min", 0), gene_def.get("max", 1))
                if "step" in gene_def:
                    # Round to nearest step and then to 4 decimal places to avoid float drift
                    v = round(round(v / gene_def["step"]) * gene_def["step"], 6)
                else:
                    v = round(v, 4)
                return v
            elif t == "int":
                v = random.randint(gene_def.get("min", 0), gene_def.get("max", 100))
                if "step" in gene_def and gene_def["step"] > 1:
                    v = round(v / gene_def["step"]) * gene_def["step"]
                return v
            elif t == "choice":
                return random.choice(gene_def.get("values", [gene_def.get("default")]))
            elif t == "bool":
                return random.choice([True, False])
            return gene_def.get("default", 0)

        return StrategyDNA(
            entry_genes={k: sample(v) for k, v in ENTRY_GENES.items()},
            exit_genes={k: sample(v) for k, v in EXIT_GENES.items()},
            filter_genes={k: sample(v) for k, v in FILTER_GENES.items()},
        )
