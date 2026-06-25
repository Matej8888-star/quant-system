"""Tests for StrategyRegistry — YAML persistence for evolved strategies."""
import pytest
from src.evolution.strategy_dna import StrategyDNA
from src.evolution.gene_library import GeneLibrary
from src.evolution.strategy_registry import StrategyRegistry


class TestStrategyRegistry:
    def setup_method(self):
        import tempfile
        self.tmpdir = tempfile.mkdtemp()
        self.reg = StrategyRegistry(auto_dir=self.tmpdir)

    def test_save_and_load(self):
        dna = GeneLibrary.default_dna()
        dna.dna_id = "abc12345"
        dna.generation = 3
        dna.fitness = {"win_rate": 60.0, "sharpe": 0.8, "max_drawdown": 10.0, "trades": 30}

        path = self.reg.save(dna)
        assert path.exists()
        assert "auto_v3_abc12345.yaml" in str(path)

        loaded = self.reg.load_all()
        assert len(loaded) == 1
        assert loaded[0].dna_id == "abc12345"
        assert loaded[0].generation == 3
        assert loaded[0].fitness["win_rate"] == 60.0

    def test_load_all_sorted_by_gen(self):
        dnas = []
        for gen in [5, 1, 3]:
            dna = GeneLibrary.default_dna()
            dna.generation = gen
            dnas.append(dna)
            self.reg.save(dna)

        loaded = self.reg.load_all()
        # Should be sorted by -generation → descending
        gens = [d.generation for d in loaded]
        assert gens == sorted(gens, reverse=True)

    def test_load_by_id(self):
        dna = GeneLibrary.default_dna()
        dna.dna_id = "findme99"
        self.reg.save(dna)

        found = self.reg.load_by_id("findme99")
        assert found is not None
        assert found.dna_id == "findme99"

    def test_load_by_id_not_found(self):
        assert self.reg.load_by_id("nonexist") is None

    def test_load_by_generation(self):
        for _ in range(3):
            dna = GeneLibrary.random_dna()
            dna.generation = 7
            self.reg.save(dna)
        dna = GeneLibrary.random_dna()
        dna.generation = 9
        self.reg.save(dna)

        gen7 = self.reg.load_by_generation(7)
        assert len(gen7) == 3
        gen9 = self.reg.load_by_generation(9)
        assert len(gen9) == 1

    def test_count(self):
        assert self.reg.count() == 0
        for _ in range(5):
            self.reg.save(GeneLibrary.random_dna())
        assert self.reg.count() == 5

    def test_clear(self):
        for _ in range(3):
            self.reg.save(GeneLibrary.random_dna())
        assert self.reg.clear() == 3
        assert self.reg.count() == 0

    def test_filename_format(self):
        dna = StrategyDNA(dna_id="test42", generation=5)
        fname = self.reg.filename_for(dna)
        assert fname == "auto_v5_test42.yaml"

    def test_yaml_content_roundtrip(self):
        dna = GeneLibrary.default_dna()
        dna.dna_id = "roundtrip"
        dna.fitness = {"win_rate": 55.0, "sharpe": 0.6, "max_drawdown": 14.0, "trades": 25}

        path = self.reg.save(dna)
        content = path.read_text(encoding="utf-8")
        assert "dna_id: roundtrip" in content
        assert "win_rate: 55.0" in content
        assert "sharpe: 0.6" in content
