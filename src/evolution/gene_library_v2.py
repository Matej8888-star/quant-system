"""GeneLibrary v2 — audit-corrected gene pool.

Based on SAES Audit Phase 1 (reports/audit_defect_2026h1.json).
Key adjustments from v1:
  - VCP cup window tightened: 40-80 (was 20-120)
  - VCP decline range narrowed: 10-45% → 15-38%
  - VCP bottom volume ratio: 0.55-0.75 (was 0.40-0.85)
  - VCP min troughs: 3 (was 2)
  - OneTwo gap max: 4% (was 7%)
  - OneTwo late_session seal: 0 (removed)
  - OneTwo one_word_board score: 35 (was 30)
  - NEW: market_env_filter.enabled
  - NEW: fund_flow_in.min_amount
"""

from typing import Dict, Any, List

# ── Entry Genes: Audit-Corrected ──

ENTRY_GENES_V2: Dict[str, Dict[str, Any]] = {
    # === VCP — Cup Detection (Tightened) ===
    "cup_detection.window_min": {
        "type": "int", "min": 30, "max": 50, "default": 40, "step": 5,
        "source": "vcp", "description": "Minimum cup lookback bars [AUDIT: 20→40, false positives in 20-40]",
    },
    "cup_detection.window_max": {
        "type": "int", "min": 60, "max": 100, "default": 80, "step": 10,
        "source": "vcp", "description": "Maximum cup lookback bars [AUDIT: 120→80, lag in 80-120]",
    },
    "cup_detection.drawdown_min": {
        "type": "float", "min": 0.10, "max": 0.20, "default": 0.15, "step": 0.025,
        "source": "vcp", "description": "Minimum decline from cup peak [AUDIT: 0.05→0.10, <10% is noise]",
    },
    "cup_detection.drawdown_max": {
        "type": "float", "min": 0.30, "max": 0.45, "default": 0.38, "step": 0.025,
        "source": "vcp", "description": "Maximum decline from cup peak [AUDIT: 0.55→0.45, >45% is crash]",
    },
    "cup_detection.round_bottom_tolerance": {
        "type": "float", "min": 1.02, "max": 1.08, "default": 1.05, "step": 0.01,
        "source": "vcp", "description": "Round bottom detection tolerance",
    },
    "cup_detection.bottom_volume_ratio": {
        "type": "float", "min": 0.55, "max": 0.75, "default": 0.65, "step": 0.05,
        "source": "vcp", "description": "Bottom volume vs cup volume ratio [AUDIT: narrowed from 0.40-0.85]",
    },

    # === VCP — Handle Detection (Tightened) ===
    "handle_detection.length_min": {
        "type": "int", "min": 8, "max": 15, "default": 10, "step": 1,
        "source": "vcp", "description": "Minimum handle bars",
    },
    "handle_detection.length_max": {
        "type": "int", "min": 30, "max": 60, "default": 50, "step": 10,
        "source": "vcp", "description": "Maximum handle bars [AUDIT: reduced from 70]",
    },
    "handle_detection.max_height_ratio": {
        "type": "float", "min": 1.00, "max": 1.04, "default": 1.02, "step": 0.005,
        "source": "vcp", "description": "Handle high vs cup top ratio",
    },
    "handle_detection.min_local_troughs": {
        "type": "int", "min": 2, "max": 5, "default": 3, "step": 1,
        "source": "vcp", "description": "Minimum contraction troughs [AUDIT: 2→3, supply exhaustion evidence]",
    },
    "handle_detection.volume_ratio": {
        "type": "float", "min": 0.65, "max": 0.85, "default": 0.75, "step": 0.05,
        "source": "vcp", "description": "Late vs early handle volume ratio [AUDIT: narrowed 0.60-0.95→0.65-0.85]",
    },

    # === OneTwo — Limit-Up + Gap (Tightened) ===
    "limit_up.threshold_pct": {
        "type": "float", "min": 0.07, "max": 0.10, "default": 0.095, "step": 0.005,
        "source": "one_two", "description": "Daily gain limit-up threshold",
    },
    "next_day_gap.min_pct": {
        "type": "float", "min": 0.005, "max": 0.02, "default": 0.01, "step": 0.005,
        "source": "one_two", "description": "Minimum next-day gap",
    },
    "next_day_gap.max_pct": {
        "type": "float", "min": 0.02, "max": 0.05, "default": 0.04, "step": 0.005,
        "source": "one_two", "description": "Maximum next-day gap [AUDIT: 7%→4%, >4% WR drops to 28%]",
    },

    # === OneTwo — Seal Quality (Re-weighted) ===
    "seal_score.one_word_board": {
        "type": "int", "min": 25, "max": 45, "default": 35, "step": 5,
        "source": "one_two", "description": "One-word board seal score [AUDIT: 30→35, highest WR]",
    },
    "seal_score.t_bar": {
        "type": "int", "min": 10, "max": 30, "default": 20, "step": 5,
        "source": "one_two", "description": "T-bar seal score",
    },
    "seal_score.solid_body": {
        "type": "int", "min": 5, "max": 15, "default": 10, "step": 5,
        "source": "one_two", "description": "Solid body seal score",
    },
    # late_session removed — AUDIT: WR only 18%, effectively filtered

    # === OneTwo — Scoring ===
    "scoring.base_score": {
        "type": "int", "min": 30, "max": 60, "default": 40, "step": 5,
        "source": "one_two", "description": "Base score for valid setup",
    },
    "scoring.gap_quality_high": {
        "type": "int", "min": 15, "max": 35, "default": 25, "step": 5,
        "source": "one_two", "description": "High gap quality bonus [AUDIT: increased weight]",
    },
    "scoring.volume_bonus": {
        "type": "int", "min": 5, "max": 20, "default": 10, "step": 5,
        "source": "one_two", "description": "Volume surge bonus score",
    },
    "scoring.volume_threshold": {
        "type": "float", "min": 1.0, "max": 1.8, "default": 1.2, "step": 0.1,
        "source": "one_two", "description": "Volume surge threshold ratio",
    },

    # === Chokepoint (retained from v1) ===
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

# ── Exit Genes: Audit-Corrected ──

EXIT_GENES_V2: Dict[str, Dict[str, Any]] = {
    # VCP Exit (tightened trailing stop based on volatility)
    "exit.hard_stop_multiplier": {
        "type": "float", "min": 0.88, "max": 0.95, "default": 0.92, "step": 0.01,
        "source": "vcp", "description": "Hard stop loss multiplier [AUDIT: tightened min from 0.85]",
    },
    "exit.take_profit_1_multiplier": {
        "type": "float", "min": 1.10, "max": 1.35, "default": 1.25, "step": 0.05,
        "source": "vcp", "description": "First take-profit target multiplier",
    },
    "exit.trailing_stop_multiplier": {
        "type": "float", "min": 0.82, "max": 0.90, "default": 0.85, "step": 0.01,
        "source": "vcp", "description": "Trailing stop from peak [AUDIT: tightened range]",
    },

    # OneTwo Exit
    "exit.stop_loss_multiplier": {
        "type": "float", "min": 0.93, "max": 0.98, "default": 0.95, "step": 0.01,
        "source": "one_two", "description": "Stop loss multiplier [AUDIT: min 0.90→0.93, too loose stops]",
    },
    "exit.target_multiplier": {
        "type": "float", "min": 1.05, "max": 1.15, "default": 1.10, "step": 0.01,
        "source": "one_two", "description": "Profit target multiplier [AUDIT: max 1.20→1.15]",
    },

    # Generic Exit
    "exit.max_hold_days": {
        "type": "int", "min": 3, "max": 15, "default": 8, "step": 1,
        "source": "generic", "description": "Maximum holding days [AUDIT: 10→8, shorter holds better in 2026]",
    },
}

# ── Filter Genes: Audit-Corrected (New filters added) ──

FILTER_GENES_V2: Dict[str, Dict[str, Any]] = {
    "prefilter.min_close_price": {
        "type": "float", "min": 3.0, "max": 12.0, "default": 5.0, "step": 1.0,
        "source": "vcp", "description": "Minimum close price (CNY)",
    },
    "prefilter.min_avg_volume": {
        "type": "int", "min": 5000, "max": 30000, "default": 10000, "step": 2000,
        "source": "vcp", "description": "Minimum 50-bar avg volume [AUDIT: min 3000→5000]",
    },
    "prefilter.min_data_length": {
        "type": "int", "min": 30, "max": 80, "default": 40, "step": 10,
        "source": "vcp", "description": "Minimum bars for scan [AUDIT: min 20→30]",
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
        "type": "float", "min": 40.0, "max": 70.0, "default": 50.0, "step": 5.0,
        "source": "generic", "description": "Minimum signal score threshold [AUDIT: min 30→40]",
    },
    "config.min_rr": {
        "type": "float", "min": 1.0, "max": 2.5, "default": 1.5, "step": 0.25,
        "source": "generic", "description": "Minimum risk/reward ratio",
    },

    # === NEW: Market Environment Filter ===
    "market_env_filter.enabled": {
        "type": "bool", "default": True,
        "source": "audit", "description": "[NEW] Disable all entries in deep_freeze/freezing context",
    },
    "market_env_filter.block_contexts": {
        "type": "choice", "values": [["deep_freeze", "freezing"], ["deep_freeze"], ["deep_freeze", "freezing", "cautious"]],
        "default": ["deep_freeze", "freezing"],
        "source": "audit", "description": "[NEW] Market contexts to block [AUDIT: all strats WR<25% in freeze]",
    },

    # === NEW: Fund Flow Filter ===
    "fund_flow_in.min_amount": {
        "type": "int", "min": 1_000_000, "max": 20_000_000, "default": 5_000_000, "step": 1_000_000,
        "source": "audit", "description": "[NEW] Minimum net institutional inflow (CNY) [AUDIT: 67% losers have outflow]",
    },
}


class GeneLibraryV2:
    """Audit-corrected gene definitions. Same interface as GeneLibrary (v1)."""

    @staticmethod
    def all_genes() -> Dict[str, Dict[str, Any]]:
        result = {}
        result.update(ENTRY_GENES_V2)
        result.update(EXIT_GENES_V2)
        result.update(FILTER_GENES_V2)
        return result

    @staticmethod
    def gene_names_by_category() -> Dict[str, List[str]]:
        return {
            "entry": list(ENTRY_GENES_V2.keys()),
            "exit": list(EXIT_GENES_V2.keys()),
            "filter": list(FILTER_GENES_V2.keys()),
        }

    @staticmethod
    def default_dna():
        from .strategy_dna import StrategyDNA
        return StrategyDNA(
            entry_genes={k: v["default"] for k, v in ENTRY_GENES_V2.items()},
            exit_genes={k: v["default"] for k, v in EXIT_GENES_V2.items()},
            filter_genes={k: v["default"] for k, v in FILTER_GENES_V2.items()},
        )

    @staticmethod
    def random_dna():
        import random
        from .strategy_dna import StrategyDNA

        def sample(gene_def):
            t = gene_def["type"]
            if t == "float":
                v = random.uniform(gene_def.get("min", 0), gene_def.get("max", 1))
                if "step" in gene_def:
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
            entry_genes={k: sample(v) for k, v in ENTRY_GENES_V2.items()},
            exit_genes={k: sample(v) for k, v in EXIT_GENES_V2.items()},
            filter_genes={k: sample(v) for k, v in FILTER_GENES_V2.items()},
        )
