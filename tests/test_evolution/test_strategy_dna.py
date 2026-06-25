"""Tests for StrategyDNA — mutation, crossover, YAML serialization."""
import pytest
import yaml
from src.evolution.strategy_dna import StrategyDNA, _perturb_gene, _mix_dict
from src.evolution.gene_library import GeneLibrary


class TestStrategyDNACreation:
    def test_default_creation(self):
        dna = StrategyDNA()
        assert len(dna.dna_id) == 8
        assert dna.generation == 0
        assert dna.parents == []
        assert dna.fitness is None
        assert dna.enabled is False

    def test_with_genes(self):
        dna = StrategyDNA(
            entry_genes={"a": 1},
            exit_genes={"b": 2},
            filter_genes={"c": 3},
            generation=5,
        )
        assert dna.entry_genes == {"a": 1}
        assert dna.exit_genes == {"b": 2}
        assert dna.filter_genes == {"c": 3}
        assert dna.generation == 5


class TestStrategyDNAYAML:
    def test_roundtrip(self):
        dna = StrategyDNA(
            dna_id="test001",
            generation=3,
            parents=["p1", "p2"],
            entry_genes={"cup_detection.window_min": 20},
            exit_genes={"exit.hard_stop_multiplier": 0.92},
            filter_genes={"prefilter.min_close_price": 5.0},
            fitness={"win_rate": 60.0, "sharpe": 0.8, "max_drawdown": 10.0, "trades": 30},
        )
        yaml_str = dna.to_yaml()
        loaded = StrategyDNA.from_yaml(yaml_str)

        assert loaded.dna_id == "test001"
        assert loaded.generation == 3
        assert loaded.parents == ["p1", "p2"]
        assert loaded.entry_genes["cup_detection.window_min"] == 20
        assert loaded.exit_genes["exit.hard_stop_multiplier"] == 0.92
        assert loaded.filter_genes["prefilter.min_close_price"] == 5.0
        assert loaded.fitness["win_rate"] == 60.0

    def test_roundtrip_file(self, tmp_path):
        dna = GeneLibrary.default_dna()
        dna.dna_id = "filetest"
        path = tmp_path / "test_dna.yaml"
        dna.to_yaml_file(path)

        loaded = StrategyDNA.from_yaml_file(path)
        assert loaded.dna_id == "filetest"

    def test_from_empty_yaml_raises(self):
        with pytest.raises(ValueError):
            StrategyDNA.from_yaml("")


class TestMutation:
    def test_mutate_creates_new_dna(self):
        dna = GeneLibrary.default_dna()
        mutated = dna.mutate(mutation_rate=0.5, gene_bounds=GeneLibrary.all_genes())

        assert mutated.dna_id != dna.dna_id
        assert dna.dna_id in mutated.parents

    def test_mutate_preserves_generation(self):
        dna = GeneLibrary.default_dna()
        dna.generation = 7
        mutated = dna.mutate(0.5)
        assert mutated.generation == 7

    def test_mutate_respects_bounds(self):
        """Mutated values must not exceed gene library bounds."""
        bounds = GeneLibrary.all_genes()
        dna = GeneLibrary.default_dna()
        mutated = dna.mutate(mutation_rate=1.0, gene_bounds=bounds)

        all_genes = {}
        all_genes.update(mutated.entry_genes)
        all_genes.update(mutated.exit_genes)
        all_genes.update(mutated.filter_genes)

        for key, value in all_genes.items():
            if key in bounds:
                b = bounds[key]
                if b["type"] in ("float", "int"):
                    if "min" in b:
                        assert value >= b["min"], f"{key}: {value} < min {b['min']}"
                    if "max" in b:
                        assert value <= b["max"], f"{key}: {value} > max {b['max']}"

    def test_mutate_zero_rate_no_change(self):
        """With mutation_rate=0, genes should be identical."""
        dna = GeneLibrary.default_dna()
        mutated = dna.mutate(mutation_rate=0.0)

        assert mutated.entry_genes == dna.entry_genes
        assert mutated.exit_genes == dna.exit_genes
        assert mutated.filter_genes == dna.filter_genes


class TestCrossover:
    def test_crossover_creates_child(self):
        parent1 = GeneLibrary.random_dna()
        parent2 = GeneLibrary.random_dna()

        child = parent1.crossover(parent2)

        assert child.dna_id != parent1.dna_id
        assert child.dna_id != parent2.dna_id
        assert parent1.dna_id in child.parents
        assert parent2.dna_id in child.parents

    def test_crossover_increments_generation(self):
        parent1 = GeneLibrary.random_dna()
        parent1.generation = 5
        parent2 = GeneLibrary.random_dna()
        parent2.generation = 3

        child = parent1.crossover(parent2)
        assert child.generation == 6  # max(5,3) + 1

    def test_crossover_mixes_genes(self):
        """Child genes should all come from one of the parents."""
        parent1 = StrategyDNA(
            entry_genes={"a": 1, "b": 2},
            exit_genes={"c": 3},
            filter_genes={"d": 4},
        )
        parent2 = StrategyDNA(
            entry_genes={"a": 10, "b": 20},
            exit_genes={"c": 30},
            filter_genes={"d": 40},
        )

        child = parent1.crossover(parent2)
        for key in ["a", "b"]:
            assert child.entry_genes[key] in [1, 2, 10, 20], f"{key} not from parents"

    def test_crossover_child_enabled_false(self):
        """Children must always be disabled regardless of parents."""
        parent1 = GeneLibrary.random_dna()
        parent1.enabled = True
        parent2 = GeneLibrary.random_dna()
        parent2.enabled = True

        child = parent1.crossover(parent2)
        assert child.enabled is False


class TestClone:
    def test_clone_identical_genes(self):
        dna = GeneLibrary.random_dna()
        dna.fitness = {"win_rate": 55.5}

        cloned = dna.clone()
        assert cloned.entry_genes == dna.entry_genes
        assert cloned.exit_genes == dna.exit_genes
        assert cloned.filter_genes == dna.filter_genes
        assert cloned.fitness == dna.fitness
        assert cloned.dna_id != dna.dna_id

    def test_clone_independent(self):
        """Modifying clone must not affect original."""
        dna = GeneLibrary.default_dna()
        cloned = dna.clone()
        cloned.entry_genes["cup_detection.window_min"] = 999

        assert dna.entry_genes["cup_detection.window_min"] != 999


class TestGenePerturbation:
    def test_perturb_float_within_bounds(self):
        bounds = {"type": "float", "min": 0.0, "max": 1.0}
        for _ in range(100):
            result = _perturb_gene(0.5, bounds)
            assert 0.0 <= result <= 1.0

    def test_perturb_int_within_bounds(self):
        bounds = {"type": "int", "min": 1, "max": 10, "step": 1}
        for _ in range(100):
            result = _perturb_gene(5, bounds)
            assert 1 <= result <= 10
            assert isinstance(result, int)

    def test_perturb_choice_from_values(self):
        bounds = {"type": "choice", "values": ["A", "B", "C"]}
        for _ in range(20):
            result = _perturb_gene("A", bounds)
            assert result in ["A", "B", "C"]

    def test_perturb_bool(self):
        bounds = {"type": "bool"}
        results = [_perturb_gene(True, bounds) for _ in range(20)]
        assert True in results or False in results


class TestMixDict:
    def test_mix_common_keys(self):
        a = {"x": 1, "y": 2}
        b = {"x": 10, "y": 20}
        result = _mix_dict(a, b)
        assert result["x"] in [1, 10]
        assert result["y"] in [2, 20]

    def test_mix_extra_keys(self):
        a = {"x": 1}
        b = {"y": 2}
        result = _mix_dict(a, b)
        assert result["x"] == 1
        assert result["y"] == 2

    def test_gene_vector(self):
        dna = StrategyDNA(
            entry_genes={"a": 1},
            exit_genes={"b": 2},
            filter_genes={"c": 3},
        )
        vec = dna.gene_vector()
        assert vec == {"a": 1, "b": 2, "c": 3}
