# -*- coding: utf-8 -*-
"""Strategy Parameter Loader — versioned YAML → strategy injection.

Supports nested key lookup with dot notation and graceful fallback
to hardcoded defaults when YAML is missing, broken, or disabled.

Usage:
    loader = StrategyParamLoader("vcp")
    loader.load()
    window_min = loader.get("cup_detection.window_min", 20)
"""

import os
import logging
from typing import Any

import yaml

logger = logging.getLogger("core.param_loader")


class StrategyParamLoader:
    """Load versioned strategy parameters from YAML.

    Behavior:
      - enabled=false or file missing → load() returns empty dict
      - get() always falls back to the `default` argument when data is empty
      - Nested keys accessed via dot notation: "cup_detection.window_min"
    """

    def __init__(self, strategy_name: str, config_dir: str = None):
        self.strategy_name = strategy_name
        if config_dir is None:
            config_dir = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(
                    os.path.abspath(__file__)))),
                "config", "strategies")
        self.config_dir = config_dir
        self._config_path = os.path.join(
            config_dir, "{}_params_v2.0.yaml".format(strategy_name))
        self.enabled = False
        self._data: dict = {}

    # ── Public API ──

    def load(self) -> dict:
        """Load YAML config file.

        Returns empty dict if file missing, parsing fails, or enabled=false.
        Sets self.enabled based on YAML content.
        """
        if not os.path.isfile(self._config_path):
            logger.debug("[ParamLoader] %s: file not found → using defaults",
                         self.strategy_name)
            self._data = {}
            self.enabled = False
            return {}

        try:
            with open(self._config_path, "r", encoding="utf-8") as f:
                raw = yaml.safe_load(f) or {}
        except Exception as e:
            logger.warning("[ParamLoader] %s: YAML parse error: %s → using defaults",
                           self.strategy_name, e)
            self._data = {}
            self.enabled = False
            return {}

        if not raw.get("enabled", False):
            logger.info("[ParamLoader] %s: enabled=false → using defaults",
                        self.strategy_name)
            self._data = {}
            self.enabled = False
            return {}

        self._data = raw
        self.enabled = True
        logger.info("[ParamLoader] %s: loaded v%s", self.strategy_name,
                     raw.get("version", "?"))
        return self._data

    def get(self, key: str, default: Any) -> Any:
        """Retrieve a parameter value by dot-separated key path.

        Always returns `default` when loader is disabled or key not found.
        This ensures behavior is identical to hardcoded defaults when
        YAML is not enabled.

        Args:
            key: Dot-separated path, e.g. "cup_detection.window_min".
            default: Fallback value (original hardcoded default).

        Returns:
            The YAML value if loader is enabled and key exists, else default.
        """
        if not self.enabled or not self._data:
            return default

        parts = key.split(".")
        node = self._data
        for part in parts:
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                return default
        return node
