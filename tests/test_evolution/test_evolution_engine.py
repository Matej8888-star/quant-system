"""Tests for EvolutionEngine — population management, selection, termination."""
import pytest
from src.evolution.strategy_dna import StrategyDNA
from src.evolution.gene_library import GeneLibrary
from src.evolution.fitness_gate import FitnessGate
from src.evolution.evolution_engine import EvolutionEngine


class TestEvolutionEngineInit:
    def test_default_config_loaded(self, tmp_path):
        """Engine should work with default config when no file exists."""
        config_path = tmp_path / "nonexistent.yaml"
        engine = EvolutionEngine(str(config_path))
        assert engine.cfg is not None
        assert "evolution" in engine.cfg
        assert engine.cfg["evolution"]["population_size"] == 30

    def test_init_population_size(self, tmp_path):
        config_path = tmp_path / "evo.yaml"
        engine = EvolutionEngine(str(config_path))
        engine.init_population()
        assert len(engine.population) == 30
        assert engine.generation == 0

    def test_init_population_has_seeds(self, tmp_path):
        config_path = tmp_path / "evo.yaml"
        engine = EvolutionEngine(str(config_path))
        engine.init_population()

        ids = [d.dna_id for d in engine.population]
        assert "seed_default" in ids
        assert "seed_vcp" in ids
        assert "seed_onetwo" in ids

    def test_all_dnas_have_unique_ids(self, tmp_path):
        config_path = tmp_path / "evo.yaml"
        engine = EvolutionEngine(str(config_path))
        engine.init_population()

        ids = [d.dna_id for d in engine.population]
        assert len(ids) == len(set(ids))


class TestTournamentSelection:
    def test_tournament_returns_single_dna(self, tmp_path):
        config_path = tmp_path / "evo.yaml"
        engine = EvolutionEngine(str(config_path))
        engine.init_population()

        # Assign mock ranks
        for i, dna in enumerate(engine.population):
            dna._rank = float(i)

        winner = engine._tournament_select(k=3)
        assert isinstance(winner, StrategyDNA)

    def test_tournament_selects_better(self, tmp_path):
        """Higher-ranked DNAs should win tournaments more often."""
        config_path = tmp_path / "evo.yaml"
        engine = EvolutionEngine(str(config_path))
        engine.init_population()

        # One super-DNA with very high rank
        for dna in engine.population:
            dna._rank = 0.0
        engine.population[0]._rank = 1000.0

        wins = 0
        for _ in range(50):
            winner = engine._tournament_select(k=5)
            if winner is engine.population[0]:
                wins += 1
        # Should win at least some of the time
        assert wins >= 1


class TestTermination:
    def test_not_terminated_initially(self, tmp_path):
        config_path = tmp_path / "evo.yaml"
        engine = EvolutionEngine(str(config_path))
        engine.init_population()
        assert engine.check_termination() is False

    def test_termination_by_qualified_count(self, tmp_path):
        config_path = tmp_path / "evo.yaml"
        engine = EvolutionEngine(str(config_path))
        engine.init_population()

        # Set 5 DNAs with passing fitness
        count = 0
        for dna in engine.population:
            if count < 5:
                dna.fitness = {"win_rate": 60.0, "sharpe": 1.0, "max_drawdown": 10.0, "trades": 30}
                count += 1
        assert engine.check_termination() is True

    def test_termination_by_max_generations(self, tmp_path):
        config_path = tmp_path / "evo.yaml"
        engine = EvolutionEngine(str(config_path))
        engine.init_population()
        engine.generation = 100
        assert engine.check_termination() is True

    def test_termination_by_stagnation(self, tmp_path):
        config_path = tmp_path / "evo.yaml"
        engine = EvolutionEngine(str(config_path))
        engine.init_population()
        # 10 generations of no improvement
        engine.best_fitness_history = [0.5] * 15
        assert engine.check_termination() is True

    def test_not_terminated_with_progress(self, tmp_path):
        config_path = tmp_path / "evo.yaml"
        engine = EvolutionEngine(str(config_path))
        engine.init_population()
        engine.best_fitness_history = [0.3, 0.35, 0.4, 0.45, 0.5]
        engine.generation = 5
        assert engine.check_termination() is False


class TestGetQualified:
    def test_get_qualified_filters_correctly(self, tmp_path):
        config_path = tmp_path / "evo.yaml"
        engine = EvolutionEngine(str(config_path))
        engine.init_population()

        # Set mixed fitness
        for i, dna in enumerate(engine.population):
            if i < 5:
                dna.fitness = {"win_rate": 60.0, "sharpe": 1.0, "max_drawdown": 10.0, "trades": 30}
            else:
                dna.fitness = {"win_rate": 40.0, "sharpe": -0.5, "max_drawdown": 30.0, "trades": 10}

        qualified = engine.get_qualified()
        assert len(qualified) == 5
        assert all(engine.gate.check(d.fitness) for d in qualified)


class TestStatus:
    def test_status_returns_dict(self, tmp_path):
        config_path = tmp_path / "evo.yaml"
        engine = EvolutionEngine(str(config_path))
        engine.init_population()

        status = engine.status()
        assert "generation" in status
        assert "population_size" in status
        assert "qualified_count" in status
        assert status["population_size"] == 30
