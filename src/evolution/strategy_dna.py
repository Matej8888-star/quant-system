"""StrategyDNA — evolvable strategy chromosome.

Each DNA encodes entry/exit/filter gene parameters that map to a
concrete strategy configuration. Supports YAML serialization,
mutation (parameter perturbation within gene library bounds),
and crossover (gene mixing between two parents).
"""

import uuid
import copy
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
from pathlib import Path

import yaml


@dataclass
class StrategyDNA:
    """Evolvable strategy chromosome.

    Genes are stored as flat key→value dicts for simplicity.
    Gene library bounds are enforced during mutation.
    """

    dna_id: str = ""
    generation: int = 0
    parents: List[str] = field(default_factory=list)
    entry_genes: Dict[str, Any] = field(default_factory=dict)
    exit_genes: Dict[str, Any] = field(default_factory=dict)
    filter_genes: Dict[str, Any] = field(default_factory=dict)
    fitness: Optional[Dict[str, float]] = None
    enabled: bool = False

    def __post_init__(self):
        if not self.dna_id:
            self.dna_id = uuid.uuid4().hex[:8]

    # ── YAML Serialization ──

    def to_yaml(self) -> str:
        """Serialize DNA to YAML string (for file write)."""
        data = {
            "dna_id": self.dna_id,
            "generation": self.generation,
            "parents": self.parents,
            "enabled": self.enabled,
            "entry_genes": self.entry_genes,
            "exit_genes": self.exit_genes,
            "filter_genes": self.filter_genes,
            "fitness": self.fitness,
        }
        return yaml.dump(data, default_flow_style=False, allow_unicode=True, sort_keys=False)

    @classmethod
    def from_yaml(cls, yaml_str: str) -> "StrategyDNA":
        """Deserialize DNA from YAML string."""
        data = yaml.safe_load(yaml_str)
        if data is None:
            raise ValueError("Empty YAML")
        return cls(
            dna_id=data.get("dna_id", ""),
            generation=data.get("generation", 0),
            parents=data.get("parents", []),
            entry_genes=data.get("entry_genes", {}),
            exit_genes=data.get("exit_genes", {}),
            filter_genes=data.get("filter_genes", {}),
            fitness=data.get("fitness"),
            enabled=data.get("enabled", False),
        )

    @classmethod
    def from_yaml_file(cls, path: Path) -> "StrategyDNA":
        """Load DNA from a YAML file."""
        text = path.read_text(encoding="utf-8")
        return cls.from_yaml(text)

    def to_yaml_file(self, path: Path) -> None:
        """Write DNA to a YAML file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_yaml(), encoding="utf-8")

    # ── Genetic Operations ──

    def mutate(self, mutation_rate: float = 0.20,
               gene_bounds: Optional[Dict[str, Dict[str, Any]]] = None) -> "StrategyDNA":
        """Create a mutated copy of this DNA.

        For each gene, with probability=mutation_rate:
          - Numeric (int/float): perturb by ±N% (clamped to bounds)
          - Categorical (str/list): randomly pick a new value from allowed list

        Args:
            mutation_rate: Probability each gene mutates (0.0 ~ 1.0).
            gene_bounds: {gene_name: {type, min, max, values, step}} from GeneLibrary.
                         If None, no bounds enforcement.

        Returns:
            New StrategyDNA with mutated genes (generation unchanged).
        """
        child = StrategyDNA(
            dna_id="",
            generation=self.generation,
            parents=[self.dna_id],
            entry_genes=copy.deepcopy(self.entry_genes),
            exit_genes=copy.deepcopy(self.exit_genes),
            filter_genes=copy.deepcopy(self.filter_genes),
            enabled=False,
        )

        all_genes = [
            (child.entry_genes, "entry"),
            (child.exit_genes, "exit"),
            (child.filter_genes, "filter"),
        ]

        for gene_dict, _category in all_genes:
            for key in list(gene_dict.keys()):
                if random.random() >= mutation_rate:
                    continue
                bounds = gene_bounds.get(key, {}) if gene_bounds else {}
                gene_dict[key] = _perturb_gene(gene_dict[key], bounds)

        return child

    def crossover(self, other: "StrategyDNA") -> "StrategyDNA":
        """Create a child DNA by mixing genes from two parents.

        For each gene key, randomly pick from self or other.
        Child generation = max(parent gens) + 1.

        Args:
            other: Second parent DNA.

        Returns:
            New StrategyDNA with mixed genes.
        """
        child = StrategyDNA(
            dna_id="",
            generation=max(self.generation, other.generation) + 1,
            parents=[self.dna_id, other.dna_id],
            enabled=False,
        )

        child.entry_genes = _mix_dict(self.entry_genes, other.entry_genes)
        child.exit_genes = _mix_dict(self.exit_genes, other.exit_genes)
        child.filter_genes = _mix_dict(self.filter_genes, other.filter_genes)

        return child

    # ── Utility ──

    def clone(self) -> "StrategyDNA":
        """Deep copy this DNA."""
        return StrategyDNA(
            dna_id="",
            generation=self.generation,
            parents=list(self.parents),
            entry_genes=copy.deepcopy(self.entry_genes),
            exit_genes=copy.deepcopy(self.exit_genes),
            filter_genes=copy.deepcopy(self.filter_genes),
            fitness=copy.deepcopy(self.fitness) if self.fitness else None,
            enabled=self.enabled,
        )

    def gene_vector(self) -> Dict[str, Any]:
        """Return all genes as a single flat dict."""
        result = {}
        result.update(self.entry_genes)
        result.update(self.exit_genes)
        result.update(self.filter_genes)
        return result

    def __repr__(self) -> str:
        fit_str = ""
        if self.fitness:
            fit_str = f" wr={self.fitness.get('win_rate', 0):.1f}% sr={self.fitness.get('sharpe', 0):.2f}"
        return f"DNA({self.dna_id} gen={self.generation}{fit_str})"


# ── Internal Helpers ──

def _perturb_gene(value: Any, bounds: Dict[str, Any]) -> Any:
    """Perturb a single gene value within allowed bounds."""
    gene_type = bounds.get("type", "float")

    # Guard: non-numeric types (list, str, bool) cannot use float/int perturbation
    if gene_type in ("float", "int") and not isinstance(value, (int, float)):
        gene_type = "choice"  # fall back to choice-style mutation

    if gene_type in ("float", "int"):
        vmin = bounds.get("min")
        vmax = bounds.get("max")
        step = bounds.get("step")

        # Perturb by ±5-20% of (max-min) range, or ±20% of value
        if vmin is not None and vmax is not None:
            perturb_range = (vmax - vmin) * random.uniform(0.05, 0.20)
        else:
            perturb_range = abs(value) * random.uniform(0.05, 0.20) if value else 0.1

        new_val = value + random.uniform(-perturb_range, perturb_range)

        # Clamp
        if vmin is not None:
            new_val = max(vmin, new_val)
        if vmax is not None:
            new_val = min(vmax, new_val)

        # Round to step, then to 6 decimal places to avoid float drift
        if step is not None:
            new_val = round(round(new_val / step) * step, 6)
        else:
            new_val = round(new_val, 4)

        if gene_type == "int":
            new_val = int(round(new_val))

        return new_val

    elif gene_type == "choice":
        values = bounds.get("values", [value])
        if len(values) > 1:
            return random.choice(values)
        return value

    elif gene_type == "bool":
        return random.choice([True, False])

    return value


def _mix_dict(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """Mix two gene dicts: for each key, randomly pick from a or b."""
    result = {}
    all_keys = set(a.keys()) | set(b.keys())
    for key in all_keys:
        if key in a and key in b:
            result[key] = random.choice([a[key], b[key]])
        elif key in a:
            result[key] = a[key]
        else:
            result[key] = b[key]
    return result
