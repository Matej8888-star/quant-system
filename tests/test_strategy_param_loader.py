"""StrategyParamLoader unit tests.

Run: python -m pytest tests/test_strategy_param_loader.py -v
"""
import sys
import os
import tempfile
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pytest
from src.core.strategy_param_loader import StrategyParamLoader


class TestLoaderInit:
    """Loader initialization and config path resolution."""

    def test_init_with_strategy_name(self):
        loader = StrategyParamLoader("vcp")
        assert loader.strategy_name == "vcp"
        assert loader.enabled is False  # default until load()

    def test_init_with_custom_config_dir(self):
        loader = StrategyParamLoader("vcp", config_dir="/tmp/test_configs")
        assert "test_configs" in loader.config_dir


class TestLoadAndEnabled:
    """Load behavior: file existence, enabled flag, parse errors."""

    def test_load_file_not_exists_returns_empty(self):
        """Missing file → load returns empty dict, no exception."""
        loader = StrategyParamLoader("nonexistent", config_dir="/nonexistent")
        data = loader.load()
        assert data == {}
        assert loader.enabled is False

    def test_load_enabled_false_returns_empty(self):
        """enabled: false → load returns empty dict."""
        with tempfile.TemporaryDirectory() as tmp:
            yaml_path = os.path.join(tmp, "vcp_params_v2.0.yaml")
            with open(yaml_path, "w", encoding="utf-8") as f:
                f.write("strategy: vcp\nversion: '2.0'\nenabled: false\nkey: val\n")
            loader = StrategyParamLoader("vcp", config_dir=tmp)
            data = loader.load()
            assert data == {}
            assert loader.enabled is False

    def test_load_enabled_true_returns_data(self):
        """enabled: true → load returns full YAML data."""
        with tempfile.TemporaryDirectory() as tmp:
            yaml_path = os.path.join(tmp, "vcp_params_v2.0.yaml")
            with open(yaml_path, "w", encoding="utf-8") as f:
                f.write("strategy: vcp\nversion: '2.0'\nenabled: true\nkey: 42\n")
            loader = StrategyParamLoader("vcp", config_dir=tmp)
            data = loader.load()
            assert data != {}
            assert loader.enabled is True
            assert data.get("key") == 42

    def test_load_parse_error_returns_empty(self):
        """Invalid YAML → load returns empty dict, no exception."""
        with tempfile.TemporaryDirectory() as tmp:
            yaml_path = os.path.join(tmp, "vcp_params_v2.0.yaml")
            with open(yaml_path, "w", encoding="utf-8") as f:
                f.write(": invalid: yaml: :::\n")
            loader = StrategyParamLoader("vcp", config_dir=tmp)
            data = loader.load()
            assert data == {}


class TestGetMethod:
    """get() with nested keys and fallback values."""

    @pytest.fixture
    def loader(self):
        with tempfile.TemporaryDirectory() as tmp:
            yaml_path = os.path.join(tmp, "vcp_params_v2.0.yaml")
            with open(yaml_path, "w", encoding="utf-8") as f:
                f.write("""
strategy: vcp
version: '2.0'
enabled: true

prefilter:
  min_close_price: 5.0
  min_avg_volume: 10000

cup_detection:
  window_min: 25
  window_max: 120
  drawdown_min: 0.10

scoring:
  cup_quality_weight: 50
  nested:
    deep_key: 99
""")
            loader = StrategyParamLoader("vcp", config_dir=tmp)
            loader.load()
            yield loader

    def test_simple_key(self, loader):
        """Top-level key → YAML value."""
        assert loader.get("strategy", "default") == "vcp"

    def test_nested_key(self, loader):
        """Nested key with dot notation → YAML value."""
        assert loader.get("cup_detection.window_min", 20) == 25

    def test_nested_key_fallback(self, loader):
        """YAML has the key, so YAML value used, not fallback."""
        assert loader.get("cup_detection.window_max", 99) == 120

    def test_missing_key_returns_default(self, loader):
        """Key not in YAML → default value."""
        assert loader.get("nonexistent.key", 42) == 42

    def test_partial_path_returns_default(self, loader):
        """Partially matching path → default."""
        assert loader.get("cup_detection.nonexistent", 77) == 77

    def test_deeply_nested_key(self, loader):
        """Three-level nesting works."""
        assert loader.get("scoring.nested.deep_key", 0) == 99

    def test_disabled_loader_always_returns_default(self):
        """When loader is disabled/not loaded, always return default."""
        with tempfile.TemporaryDirectory() as tmp:
            yaml_path = os.path.join(tmp, "onetwo_params_v2.0.yaml")
            with open(yaml_path, "w", encoding="utf-8") as f:
                f.write("strategy: one_two\nversion: '2.0'\nenabled: false\nkey: 99\n")
            loader = StrategyParamLoader("onetwo", config_dir=tmp)
            loader.load()  # enabled=false → data is empty
            assert loader.get("key", 42) == 42  # fallback used

    def test_string_value(self, loader):
        """String values preserved."""
        assert loader.get("version", "1.0") == "2.0"

    def test_float_value(self, loader):
        """Float values preserved."""
        val = loader.get("prefilter.min_close_price", 10.0)
        assert isinstance(val, (int, float))
        assert val == 5.0

    def test_performance_under_100ms(self, loader):
        """get() completes in <100ms."""
        import time
        t0 = time.perf_counter()
        for _ in range(100):
            loader.get("cup_detection.window_min", 20)
        elapsed = time.perf_counter() - t0
        assert elapsed < 0.5  # 100 calls in <500ms → single call <5ms


class TestConfigPathResolution:
    """Config file path construction."""

    def test_default_path_contains_strategies(self):
        loader = StrategyParamLoader("chokepoint")
        assert "strategies" in loader._config_path
        assert "chokepoint_params" in loader._config_path

    def test_auto_discovers_version(self):
        """Loader auto-finds *_params_v2.0.yaml."""
        with tempfile.TemporaryDirectory() as tmp:
            yaml_path = os.path.join(tmp, "vcp_params_v2.0.yaml")
            with open(yaml_path, "w", encoding="utf-8") as f:
                f.write("enabled: true\nkey: 1\n")
            loader = StrategyParamLoader("vcp", config_dir=tmp)
            loader.load()
            assert loader.enabled is True
