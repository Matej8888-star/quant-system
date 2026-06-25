"""AutoStrategyRegistry — YAML read/write for evolved strategies.

Reads/writes config/strategies/auto/auto_v{gen}_{id}.yaml files.
All evolved strategies default to enabled: false.
"""

import os
from pathlib import Path
from typing import List, Optional

from .strategy_dna import StrategyDNA


class StrategyRegistry:
    """Manage evolved strategy DNA files on disk.

    Usage:
        reg = StrategyRegistry("config/strategies/auto")
        dna_list = reg.load_all()
        reg.save(dna)
    """

    def __init__(self, auto_dir: str = None):
        if auto_dir is None:
            from pathlib import Path as _Path
            root = _Path(__file__).resolve().parent.parent.parent
            auto_dir = str(root / "config" / "strategies" / "auto")
        self.auto_dir = Path(auto_dir)
        self.auto_dir.mkdir(parents=True, exist_ok=True)

    def filename_for(self, dna: StrategyDNA) -> str:
        """Generate filename: auto_v{gen}_{id}.yaml"""
        return f"auto_v{dna.generation}_{dna.dna_id}.yaml"

    def save(self, dna: StrategyDNA) -> Path:
        """Write a DNA to a YAML file. Returns the file path."""
        path = self.auto_dir / self.filename_for(dna)
        dna.to_yaml_file(path)
        return path

    def load_all(self) -> List[StrategyDNA]:
        """Load all DNA files from the auto directory, sorted by gen desc then id."""
        results = []
        for fpath in sorted(self.auto_dir.glob("auto_v*.yaml")):
            try:
                dna = StrategyDNA.from_yaml_file(fpath)
                results.append(dna)
            except Exception:
                pass
        results.sort(key=lambda d: (-d.generation, d.dna_id))
        return results

    def load_by_id(self, dna_id: str) -> Optional[StrategyDNA]:
        """Load a specific DNA by its ID."""
        for fpath in self.auto_dir.glob("auto_v*_*.yaml"):
            if dna_id in fpath.stem:
                try:
                    return StrategyDNA.from_yaml_file(fpath)
                except Exception:
                    return None
        return None

    def load_by_generation(self, gen: int) -> List[StrategyDNA]:
        """Load all DNA from a specific generation."""
        return [d for d in self.load_all() if d.generation == gen]

    def count(self) -> int:
        """Count saved DNA files."""
        return len(list(self.auto_dir.glob("auto_v*.yaml")))

    def clear(self) -> int:
        """Delete all DNA files. Returns count deleted."""
        count = 0
        for fpath in self.auto_dir.glob("auto_v*.yaml"):
            fpath.unlink()
            count += 1
        return count
