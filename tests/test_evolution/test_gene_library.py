"""Tests for GeneLibrary — gene definitions and DNA generation."""
import pytest
from src.evolution.gene_library import GeneLibrary, ENTRY_GENES, EXIT_GENES, FILTER_GENES


class TestGeneDefinitions:
    def test_all_genes_have_required_fields(self):
        all_genes = GeneLibrary.all_genes()
        for name, gene in all_genes.items():
            assert "type" in gene, f"{name} missing type"
            assert "default" in gene, f"{name} missing default"
            assert "source" in gene, f"{name} missing source"

    def test_float_genes_have_min_max(self):
        """All float/int genes must have min/max for bounds enforcement."""
        for name, gene in GeneLibrary.all_genes().items():
            if gene["type"] in ("float", "int"):
                assert "min" in gene, f"{name} missing min"
                assert "max" in gene, f"{name} missing max"
                assert gene["min"] <= gene["default"] <= gene["max"], \
                    f"{name}: default {gene['default']} not in [{gene['min']}, {gene['max']}]"

    def test_gene_sources(self):
        """All genes should come from known strategies."""
        valid_sources = {"vcp", "one_two", "chokepoint", "generic"}
        for name, gene in GeneLibrary.all_genes().items():
            assert gene["source"] in valid_sources, \
                f"{name}: unknown source {gene['source']}"

    def test_gene_categories_non_empty(self):
        cats = GeneLibrary.gene_names_by_category()
        assert len(cats["entry"]) > 0
        assert len(cats["exit"]) > 0
        assert len(cats["filter"]) > 0


class TestDefaultDNA:
    def test_default_has_all_genes(self):
        dna = GeneLibrary.default_dna()
        assert len(dna.entry_genes) == len(ENTRY_GENES)
        assert len(dna.exit_genes) == len(EXIT_GENES)
        assert len(dna.filter_genes) == len(FILTER_GENES)

    def test_default_values_match(self):
        dna = GeneLibrary.default_dna()
        for name, gene in ENTRY_GENES.items():
            assert dna.entry_genes[name] == gene["default"], f"{name} mismatch"
        for name, gene in EXIT_GENES.items():
            assert dna.exit_genes[name] == gene["default"], f"{name} mismatch"
        for name, gene in FILTER_GENES.items():
            assert dna.filter_genes[name] == gene["default"], f"{name} mismatch"


class TestRandomDNA:
    def test_random_has_all_genes(self):
        dna = GeneLibrary.random_dna()
        assert len(dna.entry_genes) == len(ENTRY_GENES)
        assert len(dna.exit_genes) == len(EXIT_GENES)
        assert len(dna.filter_genes) == len(FILTER_GENES)

    def test_random_values_within_bounds(self):
        """Random DNA values must stay within gene bounds."""
        bounds = GeneLibrary.all_genes()
        # Test 10 random DNAs
        for _ in range(10):
            dna = GeneLibrary.random_dna()
            all_genes = {}
            all_genes.update(dna.entry_genes)
            all_genes.update(dna.exit_genes)
            all_genes.update(dna.filter_genes)

            for key, value in all_genes.items():
                if key in bounds:
                    b = bounds[key]
                    if b["type"] in ("float", "int"):
                        if "min" in b:
                            assert value >= b["min"], f"{key}: {value} < min {b['min']}"
                        if "max" in b:
                            assert value <= b["max"], f"{key}: {value} > max {b['max']}"

    def test_random_produces_variety(self):
        """Random DNAs should not all be identical."""
        dnas = [GeneLibrary.random_dna() for _ in range(5)]
        entry_values = [tuple(d.entry_genes.values()) for d in dnas]
        # At least some variety
        assert len(set(entry_values)) >= 2
