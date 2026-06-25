"""Strategy Registry — dynamic strategy loading and configuration."""

from typing import Dict, List, Optional, Type


class StrategyRegistry:
    """Central registry for all trading strategies.

    Supports auto-registration, lookup by name, and config-driven
    enable/disable with per-strategy weights and thresholds.
    """

    _strategies: Dict[str, Type] = {}

    @classmethod
    def register(cls, name: str, strategy_class: Type):
        cls._strategies[name] = strategy_class
        print(f"  [Registry] {name}")

    @classmethod
    def get(cls, name: str) -> Optional[Type]:
        return cls._strategies.get(name)

    @classmethod
    def list_all(cls) -> List[str]:
        return list(cls._strategies.keys())

    @classmethod
    def auto_register(cls):
        """Auto-discover and register all known strategies."""
        from src.strategies.vcp import VCPStrategy
        from src.strategies.one_two import OneTwoStrategy
        from src.strategies.chokepoint import ChokepointStrategy

        print("[Registry] Registering strategies:")
        cls.register("vcp", VCPStrategy)
        cls.register("one_two", OneTwoStrategy)
        cls.register("chokepoint", ChokepointStrategy)

        print(f"[Registry] Total: {len(cls._strategies)} strategies")
