"""SAES — Strategy Auto-Evolution System.

Zero-modification add-on to Stock Monitor v3.2.1.
All evolved strategies default to enabled: false.
"""

from .strategy_dna import StrategyDNA
from .gene_library import GeneLibrary
from .fitness_gate import FitnessGate
from .evolution_engine import EvolutionEngine
from .strategy_registry import StrategyRegistry as AutoStrategyRegistry
