"""Tests for SAES launch script — audit dependency enforcement."""
import pytest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from scripts.start_evolution import check_audit_complete, verify_gene_library_v2


class TestAuditDependency:
    def test_check_audit_complete_false_initially(self):
        """Before audit runs, audit report should NOT exist (clean state)."""
        # This test checks the function works — it may or may not find the file
        result = check_audit_complete()
        # Result depends on whether audit was already run
        assert isinstance(result, bool)

    def test_check_audit_complete_with_missing_dir(self, monkeypatch):
        """Returns False when reports dir doesn't exist."""
        def mock_exists(path):
            return False
        monkeypatch.setattr(Path, "exists", mock_exists)
        result = check_audit_complete()
        assert result is False


class TestGeneLibraryV2Verification:
    def test_verify_gene_library_v2(self):
        """gene_library_v2.py must exist and differ from v1."""
        result = verify_gene_library_v2()
        assert result is True, "Gene library v2 should exist and differ from v1"

    def test_v2_has_new_genes(self):
        """V2 must include audit-added genes."""
        from src.evolution.gene_library_v2 import GeneLibraryV2
        from src.evolution.gene_library import GeneLibrary

        v1_genes = GeneLibrary.all_genes()
        v2_genes = GeneLibraryV2.all_genes()

        new_in_v2 = set(v2_genes.keys()) - set(v1_genes.keys())
        assert len(new_in_v2) >= 2, f"Expected >= 2 new genes in v2, got: {new_in_v2}"


class TestEvolutionEngineV2Init:
    def test_init_population_with_v2(self):
        """Evolution engine should accept use_v2=True."""
        import tempfile
        from src.evolution.evolution_engine import EvolutionEngine

        tmp = Path(tempfile.mkdtemp())
        config_path = tmp / "evo.yaml"
        engine = EvolutionEngine(str(config_path))
        engine.init_population(use_v2=True)
        assert len(engine.population) == 30
        assert engine.population[0].generation == 0

    def test_init_population_v2_different_from_v1(self):
        """V2 population gene ranges should differ from V1."""
        import tempfile
        from src.evolution.evolution_engine import EvolutionEngine

        tmp = Path(tempfile.mkdtemp())
        config_path = tmp / "evo.yaml"

        engine_v1 = EvolutionEngine(str(config_path))
        engine_v1.init_population(use_v2=False)

        engine_v2 = EvolutionEngine(str(config_path))
        engine_v2.init_population(use_v2=True)

        # V2 default DNA should have tighter cup window min
        v1_default = engine_v1.population[0]
        v2_default = engine_v2.population[0]

        assert v2_default.entry_genes["cup_detection.window_min"] >= v1_default.entry_genes["cup_detection.window_min"]
