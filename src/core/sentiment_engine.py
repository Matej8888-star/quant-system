# -*- coding: utf-8 -*-
"""Sentiment Engine — automatic market sentiment classification.

Classifies daily market snapshot into one of four stages:
  recession (0.5x), launch (0.8x), ferment (1.0x), climax (1.2x)

Pure computation — no external data fetches, no HTTP calls.
Designed for callers (DataOps, simulation runner) to inject
a pre-built daily_snapshot_df.
"""

import logging
import os
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd

logger = logging.getLogger("core.sentiment_engine")


class SentimentEngine:
    """Automatic market sentiment classifier.

    Usage:
        engine = SentimentEngine("config/sentiment.yaml")
        engine.enabled = True
        result = engine.analyze(daily_snapshot_df)
        print(result["stage"], result["position_ratio"], result["confidence"])
    """

    # Stage → position ratio mapping
    POSITION_RATIO = {
        "recession": 0.5,
        "launch": 0.8,
        "ferment": 1.0,
        "climax": 1.2,
    }

    # Required columns in the snapshot DataFrame
    REQUIRED_COLUMNS = ["code", "open_price", "close_price", "high_price",
                         "low_price", "prev_close"]

    def __init__(self, config_path: str = None):
        if config_path is None:
            config_path = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(
                    os.path.abspath(__file__)))),
                "config", "sentiment.yaml")

        self.enabled = False
        self._prev_stage: Optional[str] = None

        # Default thresholds (overridden by config file)
        self.thresholds = {
            "limit_up_ratio": 0.03,
            "limit_up_ratio_high": 0.05,
            "limit_down_ratio": 0.01,
            "ad_ratio": 1.5,
            "ad_ratio_high": 3.0,
            "avg_change_pct": 0.5,
            "avg_change_pct_high": 1.5,
            "big_up_ratio": 0.10,
            "new_high_20d_ratio": 0.05,
            "new_high_20d_ratio_high": 0.10,
        }

        self._load_config(config_path)

    def _load_config(self, config_path: str):
        """Load thresholds from YAML config file."""
        import yaml

        if not os.path.isfile(config_path):
            logger.warning("[Sentiment] Config not found: %s — using defaults", config_path)
            return

        try:
            with open(config_path, "r", encoding="utf-8") as f:
                cfg = yaml.safe_load(f) or {}
        except Exception as e:
            logger.warning("[Sentiment] Config load failed: %s — using defaults", e)
            return

        se_cfg = cfg.get("sentiment_engine", {})
        self.enabled = bool(se_cfg.get("enabled", False))

        t_cfg = se_cfg.get("thresholds", {})
        if t_cfg:
            for key in self.thresholds:
                if key in t_cfg:
                    self.thresholds[key] = float(t_cfg[key])

        logger.info("[Sentiment] Config loaded | enabled=%s | thresholds=%s",
                     self.enabled, {k: round(v, 4) for k, v in self.thresholds.items()})

    # ── Public API ──

    def get_stage(self) -> Optional[str]:
        """Return current sentiment stage.

        Returns None if engine is disabled.
        """
        if not self.enabled:
            return None
        return self._prev_stage or "recession"

    def analyze(self, daily_snapshot_df: Optional[pd.DataFrame]) -> Optional[Dict[str, Any]]:
        """Classify market sentiment from daily snapshot.

        Args:
            daily_snapshot_df: DataFrame with columns:
                code, open_price, close_price, high_price, low_price, prev_close
                Optional: high_20d (20-day high for new-high ratio)

        Returns:
            None if disabled.
            Otherwise: {
                'stage': str, 'position_ratio': float,
                'confidence': int, 'metrics': dict,
            }
        """
        if not self.enabled:
            return None

        # ── Input validation ──
        if daily_snapshot_df is None or daily_snapshot_df.empty:
            logger.warning("[Sentiment] Empty or None DataFrame — defaulting to recession")
            self._prev_stage = "recession"
            return self._default_result("recession", 50)

        # Check required columns
        missing = [c for c in self.REQUIRED_COLUMNS if c not in daily_snapshot_df.columns]
        if missing:
            logger.warning("[Sentiment] Missing columns: %s — defaulting to recession", missing)
            self._prev_stage = "recession"
            return self._default_result("recession", 50)

        # ── Compute metrics ──
        try:
            metrics = self._compute_metrics(daily_snapshot_df)
        except Exception as e:
            logger.error("[Sentiment] Metric computation failed: %s — defaulting to recession", e)
            self._prev_stage = "recession"
            return self._default_result("recession", 50)

        # ── Classify ──
        stage, confidence = self._classify(metrics)

        # Update persistent stage
        self._prev_stage = stage

        logger.info("[Sentiment] Stage=%s | confidence=%d | lu=%.4f ld=%.4f ad=%.2f avg=%.2f%%",
                     stage, confidence,
                     metrics["limit_up_ratio"], metrics["limit_down_ratio"],
                     metrics["advance_decline_ratio"], metrics["avg_change_pct"])

        return {
            "stage": stage,
            "position_ratio": self.POSITION_RATIO[stage],
            "confidence": confidence,
            "metrics": metrics,
        }

    # ── Metrics computation ──

    def _compute_metrics(self, df: pd.DataFrame) -> Dict[str, Any]:
        """Compute all sentiment indicators from the snapshot.

        Args:
            df: Validated DataFrame with required columns.

        Returns:
            Dict of metric values.
        """
        total = max(len(df), 1)

        # Daily change percentage
        change_pct = (df["close_price"] - df["prev_close"]) / df["prev_close"] * 100

        # Limit up / down (>= 9.5% / <= -9.5%)
        limit_up = (change_pct >= 9.5).sum()
        limit_down = (change_pct <= -9.5).sum()
        limit_up_ratio = round(limit_up / total, 4)
        limit_down_ratio = round(limit_down / total, 4)

        # Advancers / decliners
        advancers = (change_pct > 0).sum()
        decliners = (change_pct < 0).sum()
        advance_decline_ratio = round(advancers / max(decliners, 1), 2)

        # Average change
        avg_change_pct = round(float(change_pct.mean()), 2)

        # Big-up ratio (>= 5%)
        big_up = (change_pct >= 5.0).sum()
        big_up_ratio = round(big_up / total, 4)

        # New 20-day high ratio
        if "high_20d" in df.columns:
            new_high_20d = (df["close_price"] >= df["high_20d"]).sum()
            new_high_20d_ratio = round(new_high_20d / total, 4)
        else:
            new_high_20d_ratio = 0.0

        return {
            "limit_up_ratio": limit_up_ratio,
            "limit_down_ratio": limit_down_ratio,
            "advance_decline_ratio": advance_decline_ratio,
            "avg_change_pct": avg_change_pct,
            "big_up_ratio": big_up_ratio,
            "new_high_20d_ratio": new_high_20d_ratio,
        }

    # ── Stage classification ──

    def _classify(self, metrics: Dict[str, Any]) -> tuple:
        """Classify sentiment stage from computed metrics.

        Priority (high → low):
          1. Recession  — limit_down > 1% OR ad_ratio < 1.0 OR avg_change < -1%
          2. Climax     — limit_up > 5% OR new_high_20d > 10% OR ad_ratio > 3.0
          3. Ferment    — limit_up > 3% AND big_up > 10% AND new_high_20d > 5%
          4. Launch     — limit_up > 3% AND ad_ratio > 1.5 AND avg_change > 0.5%
          5. Default    — previous stage, or recession on first run

        Returns:
            (stage: str, confidence: int)
        """
        t = self.thresholds

        # ── Recession check (priority 1) ──
        if (metrics["limit_down_ratio"] > t["limit_down_ratio"]
                or metrics["advance_decline_ratio"] < 1.0
                or metrics["avg_change_pct"] < -1.0):
            return "recession", 70

        # ── Climax check (priority 2) ──
        if (metrics["limit_up_ratio"] > t["limit_up_ratio_high"]
                or metrics["new_high_20d_ratio"] > t["new_high_20d_ratio_high"]
                or metrics["advance_decline_ratio"] > t["ad_ratio_high"]):
            return "climax", 85

        # ── Ferment check (priority 3) ──
        if (metrics["limit_up_ratio"] > t["limit_up_ratio"]
                and metrics["big_up_ratio"] > t["big_up_ratio"]
                and metrics["new_high_20d_ratio"] > t["new_high_20d_ratio"]):
            return "ferment", 75

        # ── Launch check (priority 4) ──
        if (metrics["limit_up_ratio"] > t["limit_up_ratio"]
                and metrics["advance_decline_ratio"] > t["ad_ratio"]
                and metrics["avg_change_pct"] > t["avg_change_pct"]):
            return "launch", 65

        # ── Default ──
        default_stage = self._prev_stage or "recession"
        return default_stage, 50

    # ── Helpers ──

    @staticmethod
    def _default_result(stage: str, confidence: int) -> Dict[str, Any]:
        """Build a result dict for a given stage."""
        return {
            "stage": stage,
            "position_ratio": SentimentEngine.POSITION_RATIO[stage],
            "confidence": confidence,
            "metrics": {
                "limit_up_ratio": 0.0,
                "limit_down_ratio": 0.0,
                "advance_decline_ratio": 0.0,
                "avg_change_pct": 0.0,
                "big_up_ratio": 0.0,
                "new_high_20d_ratio": 0.0,
            },
        }
