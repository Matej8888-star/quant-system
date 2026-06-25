"""Strategy Registry unit tests.

Run: python -m pytest tests/test_strategies/test_registry.py -v
"""
from src.strategies.registry import StrategyRegistry


def test_auto_register():
    StrategyRegistry.auto_register()
    names = StrategyRegistry.list_all()
    assert len(names) == 3, f"Expected 3 active strategies, got {len(names)}"
    assert "vcp" in names
    assert "one_two" in names
    assert "chokepoint" in names


def test_get_vcp():
    StrategyRegistry.auto_register()
    cls = StrategyRegistry.get("vcp")
    assert cls is not None
    assert cls.__name__ == "VCPStrategy"


def test_get_nonexistent():
    StrategyRegistry.auto_register()
    assert StrategyRegistry.get("not_exist") is None


def test_get_all_active():
    StrategyRegistry.auto_register()
    for name in ["vcp", "one_two", "chokepoint"]:
        assert StrategyRegistry.get(name) is not None, f"{name} not found"


def test_disabled_retreat_not_registered():
    StrategyRegistry.auto_register()
    assert StrategyRegistry.get("retreat") is None


def test_disabled_tail_market_not_registered():
    StrategyRegistry.auto_register()
    assert StrategyRegistry.get("tail_market") is None
