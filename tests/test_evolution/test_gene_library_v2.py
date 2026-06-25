"""Tests for GeneLibraryV2 — audit-corrected gene library."""
import pytest
from src.evolution.gene_library import GeneLibrary
from src.evolution.gene_library_v2 import (
    GeneLibraryV2, ENTRY_GENES_V2, EXIT_GENES_V2, FILTER_GENES_V2,
)


class TestV2GeneDefinitions:
    def test_all_v2_genes_have_required_fields(self):
        all_genes = GeneLibraryV2.all_genes()
        for name, gene in all_genes.items():
            assert "type" in gene, f"{name} missing type"
            assert "default" in gene, f"{name} missing default"
            assert "source" in gene, f"{name} missing source"

    def test_v2_float_genes_have_min_max(self):
        for name, gene in GeneLibraryV2.all_genes().items():
            if gene["type"] in ("float", "int"):
                assert "min" in gene, f"{name} missing min"
                assert "max" in gene, f"{name} missing max"
                assert gene["min"] <= gene["default"] <= gene["max"], \
                    f"{name}: default {gene['default']} not in [{gene['min']}, {gene['max']}]"

    def test_v2_has_new_genes(self):
        """V2 must have audit-added genes: market_env_filter, fund_flow_in."""
        v2_keys = set(GeneLibraryV2.all_genes().keys())
        assert "market_env_filter.enabled" in v2_keys
        assert "fund_flow_in.min_amount" in v2_keys

    def test_v2_removed_late_session(self):
        """V2 should NOT have seal_score.late_session (removed per audit)."""
        v2_keys = set(ENTRY_GENES_V2.keys())
        assert "seal_score.late_session" not in v2_keys


class TestV2VsV1:
    def test_v2_different_from_v1(self):
        """At least 8 genes should have different ranges from v1."""
        v1 = GeneLibrary.all_genes()
        v2 = GeneLibraryV2.all_genes()

        differences = 0
        for key in v1:
            if key in v2:
                v1_def = v1[key]
                v2_def = v2[key]
                if (v1_def.get("min") != v2_def.get("min") or
                        v1_def.get("max") != v2_def.get("max") or
                        v1_def.get("default") != v2_def.get("default")):
                    differences += 1

        # V2 also adds new genes not in V1
        new_genes = set(v2.keys()) - set(v1.keys())
        differences += len(new_genes)

        assert differences >= 8, f"Expected >= 8 differences, got {differences}"

    def test_vcp_window_tightened(self):
        """VCP cup window_min should be shifted higher in v2 (default 20→40)."""
        v1_gene = GeneLibrary.all_genes().get("cup_detection.window_min", {})
        v2_gene = GeneLibraryV2.all_genes().get("cup_detection.window_min", {})

        assert v2_gene["default"] >= v1_gene["default"], "window_min default should be higher"
        assert v2_gene["min"] >= v1_gene["min"], "window_min min should be higher (tightened)"

    def test_onetwo_gap_max_tightened(self):
        """OneTwo gap max should be tightened from 7% to 4%."""
        v2_gene = GeneLibraryV2.all_genes().get("next_day_gap.max_pct", {})
        assert v2_gene["default"] <= 0.05, f"gap_max default should be <= 5%, got {v2_gene['default']}"
        assert v2_gene["max"] <= 0.05, f"gap_max max should be <= 5%, got {v2_gene['max']}"

    def test_vcp_min_troughs_increased(self):
        """Min troughs should increase from 2 to 3."""
        v2_gene = GeneLibraryV2.all_genes().get("handle_detection.min_local_troughs", {})
        assert v2_gene["default"] >= 3

    def test_v2_total_genes_greater_than_v1(self):
        """V2 has more genes (added market_env_filter, fund_flow_in)."""
        v1_count = len(GeneLibrary.all_genes())
        v2_count = len(GeneLibraryV2.all_genes())
        assert v2_count > v1_count


class TestV2DefaultDNA:
    def test_v2_default_has_all_genes(self):
        dna = GeneLibraryV2.default_dna()
        assert len(dna.entry_genes) == len(ENTRY_GENES_V2)
        assert len(dna.exit_genes) == len(EXIT_GENES_V2)
        assert len(dna.filter_genes) == len(FILTER_GENES_V2)

    def test_v2_defaults_in_narrower_range(self):
        """V2 defaults should be within tighter bounds than v1."""
        dna = GeneLibraryV2.default_dna()
        v1 = GeneLibrary.default_dna()

        # VCP decline min should be higher
        assert dna.entry_genes["cup_detection.drawdown_min"] >= v1.entry_genes["cup_detection.drawdown_min"]

        # OneTwo gap max should be lower
        assert dna.entry_genes["next_day_gap.max_pct"] <= v1.entry_genes["next_day_gap.max_pct"]


class TestV2RandomDNA:
    def test_v2_random_has_all_genes(self):
        dna = GeneLibraryV2.random_dna()
        assert len(dna.entry_genes) == len(ENTRY_GENES_V2)
        assert len(dna.exit_genes) == len(EXIT_GENES_V2)
        assert len(dna.filter_genes) == len(FILTER_GENES_V2)

    def test_v2_random_values_within_bounds(self):
        bounds = GeneLibraryV2.all_genes()
        for _ in range(10):
            dna = GeneLibraryV2.random_dna()
            all_vals = {}
            all_vals.update(dna.entry_genes)
            all_vals.update(dna.exit_genes)
            all_vals.update(dna.filter_genes)

            for key, value in all_vals.items():
                if key in bounds:
                    b = bounds[key]
                    if b["type"] in ("float", "int"):
                        if "min" in b:
                            assert value >= b["min"], f"{key}: {value} < min {b['min']}"
                        if "max" in b:
                            assert value <= b["max"], f"{key}: {value} > max {b['max']}"

    def test_v2_new_genes_in_random(self):
        """New audit genes must appear in random DNA."""
        dna = GeneLibraryV2.random_dna()
        assert "market_env_filter.enabled" in dna.filter_genes
        assert "fund_flow_in.min_amount" in dna.filter_genes
        assert isinstance(dna.filter_genes["market_env_filter.enabled"], bool)
        assert isinstance(dna.filter_genes["fund_flow_in.min_amount"], int)
