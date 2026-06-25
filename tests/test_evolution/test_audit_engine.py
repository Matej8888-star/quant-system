"""Tests for AuditEngine — defect analysis and gene adjustment generation."""
import pytest
import json
import tempfile
from pathlib import Path
import pandas as pd
import numpy as np

from src.evolution.audit_engine import AuditEngine


class TestAuditEngineSummary:
    def test_load_summary_from_csv(self):
        """Audit engine reads combined backtest summary CSV."""
        engine = AuditEngine()
        summary = engine._load_summary()
        assert "vcp" in summary
        assert "one_two" in summary
        assert "combined" in summary
        assert summary["vcp"]["win_rate"] <= 100

    def test_load_summary_file_missing(self, monkeypatch):
        """Fallback defaults when CSV missing."""
        engine = AuditEngine()
        engine.summary_path = Path("/nonexistent/path.csv")
        summary = engine._load_summary()
        assert "vcp" in summary
        assert summary["vcp"]["win_rate"] > 0


class TestAuditEngineFindings:
    def test_analyze_vcp_generates_finding(self):
        engine = AuditEngine()
        trades = pd.DataFrame({
            'strategy': ['vcp'] * 20,
            'pnl_pct': [-5.0, -3.0, 2.0, -1.0, -4.0, -2.0, 3.0, -1.5, -6.0, -2.0,
                       -3.0, -4.0, 1.0, -2.0, -5.0, -3.0, 2.5, -1.0, -4.0, -2.0],
            'market_context': ['normal'] * 10 + ['freezing'] * 10,
            'score': [60] * 20,
            'vcp_cup_decline_pct': [25.0] * 20,
        })
        engine._analyze_vcp_failures(trades)
        assert len(engine.findings) >= 1
        assert engine.findings[0]["dimension"] == "VCP Failure Patterns"
        assert len(engine.recommendations) >= 1

    def test_analyze_onetwo_generates_finding(self):
        engine = AuditEngine()
        trades = pd.DataFrame({
            'strategy': ['one_two'] * 20,
            'pnl_pct': [-2.0, -1.0, 3.0, -2.5, -1.0, 2.0, -3.0, 1.5, -2.0, -1.5,
                       2.5, -2.0, 1.0, -3.0, -1.0, 2.0, -2.5, 3.5, -1.0, -2.0],
            'onetwo_gap_pct': [1.5, 6.0, 2.0, 5.5, 1.0, 2.5, 7.0, 1.8, 6.5, 2.0,
                             1.2, 5.0, 3.0, 6.2, 1.5, 2.8, 5.8, 1.0, 6.0, 2.2],
            'score': [50] * 20,
            'market_context': ['normal'] * 20,
        })
        engine._analyze_onetwo_gap_quality(trades)
        assert len(engine.findings) >= 1
        assert "OneTwo" in engine.findings[-1]["dimension"]

    def test_analyze_market_environment(self):
        engine = AuditEngine()
        trades = pd.DataFrame({
            'strategy': ['vcp'] * 30,
            'pnl_pct': ([-5.0]*5 + [2.0]*2 + [-3.0]*3 +
                       [1.0]*8 + [-1.0]*2 +
                       [3.0]*7 + [-2.0]*3),
            'market_context': (
                ['deep_freeze'] * 10 + ['freezing'] * 10 + ['normal'] * 10
            ),
            'score': [50] * 30,
        })
        engine._analyze_market_environment(trades)
        assert len(engine.findings) >= 1
        finding = [f for f in engine.findings if "Market" in f["dimension"]][-1]
        assert "context_stats" in finding or "insight" in finding

    def test_analyze_combined_conflicts(self):
        engine = AuditEngine()
        summary = {
            "vcp": {"trades": 77},
            "retreat": {"trades": 391},
            "one_two": {"trades": 434},
            "tail_market": {"trades": 358},
            "combined": {"trades": 141},
        }
        engine._analyze_combined_conflicts(pd.DataFrame(), summary)
        assert len(engine.findings) >= 1
        finding = [f for f in engine.findings if "Conflict" in f["dimension"]][-1]
        assert finding["filter_rate_pct"] > 50


class TestAuditEngineGeneAdjustments:
    def test_generate_adjustments(self):
        engine = AuditEngine()
        adjustments = engine._generate_gene_adjustments()
        assert len(adjustments) >= 5, f"Expected >= 5, got {len(adjustments)}"

        # Verify each adjustment has required fields
        for adj in adjustments:
            assert "gene" in adj
            assert "v1_range" in adj
            assert "v2_range" in adj
            assert "v2_default" in adj
            assert "reason" in adj

    def test_adjustments_are_quantified(self):
        """Each adjustment must contain concrete numeric ranges, not just qualitative."""
        engine = AuditEngine()
        adjustments = engine._generate_gene_adjustments()

        numeric_count = 0
        for adj in adjustments:
            v2 = adj["v2_range"]
            if isinstance(v2, list) and all(isinstance(x, (int, float)) for x in v2):
                numeric_count += 1

        assert numeric_count >= 4, f"Expected >= 4 numeric adjustments, got {numeric_count}"

    def test_v1_v2_differences_exist(self):
        """v2 ranges must differ from v1 for at least 5 genes."""
        engine = AuditEngine()
        adjustments = engine._generate_gene_adjustments()

        changed = 0
        for adj in adjustments:
            if adj["v1_range"] != adj["v2_range"]:
                changed += 1
        assert changed >= 5


class TestAuditEngineMarkdown:
    def test_render_markdown(self):
        engine = AuditEngine()
        # Generate a minimal result
        engine._analyze_vcp_failures(pd.DataFrame({
            'strategy': ['vcp'] * 5,
            'pnl_pct': [-5, -3, 2, -1, -4],
            'vcp_cup_decline_pct': [25] * 5,
            'market_context': ['normal'] * 5,
            'score': [60] * 5,
        }))
        engine._analyze_onetwo_gap_quality(pd.DataFrame({
            'strategy': ['one_two'] * 5,
            'pnl_pct': [-2, 3, -1, 2, -3],
            'onetwo_gap_pct': [1.5, 2.0, 6.0, 2.5, 5.5],
            'score': [50] * 5,
            'market_context': ['normal'] * 5,
        }))

        result = {
            "audit_version": "1.0",
            "generated_at": "2026-06-22T00:00:00",
            "input_summary": "test",
            "findings": engine.findings,
            "recommendations": engine.recommendations,
            "gene_adjustments": engine._generate_gene_adjustments(),
            "summary_stats": engine._load_summary(),
        }

        md = engine._render_markdown(result)
        assert "SAES" in md
        assert "缺陷" in md
        assert "参数调整" in md
        assert "基因库修正" in md
        assert len(md) > 500


class TestAuditEngineMarketContext:
    def test_estimate_market_context_normal(self):
        engine = AuditEngine()
        # Create balanced data
        data = {}
        for i in range(100):
            df = pd.DataFrame({
                'close_price': [10.0, 10.02, 10.01, 10.03, 10.02],
            })
            data[f"code{i}"] = df
        ctx = engine._estimate_market_context(data, "20260601")
        assert ctx in ['deep_freeze', 'freezing', 'cautious', 'normal', 'hot']

    def test_estimate_market_context_deep_freeze(self):
        engine = AuditEngine()
        data = {}
        for i in range(100):
            df = pd.DataFrame({
                'close_price': [10.0, 9.5, 9.3, 9.1, 8.9],
            })
            data[f"code{i}"] = df
        ctx = engine._estimate_market_context(data, "20260601")
        assert ctx in ['deep_freeze', 'freezing']


class TestAuditEngineParseFeatures:
    def test_parse_vcp_features(self):
        engine = AuditEngine()
        pos = {
            'strategy': 'vcp',
            'reason': 'VCP score=75 decline=28.5% handle_contracts=3',
            'meta': {'decline_pct': 0.285, 'contractions': 3, 'cup_top': 12.5, 'cup_bottom': 8.93},
        }
        features = engine._parse_signal_features(pos)
        assert features['vcp_cup_decline_pct'] == 28.5
        assert features['vcp_contractions'] == 3

    def test_parse_onetwo_features(self):
        engine = AuditEngine()
        pos = {
            'strategy': 'one_two',
            'reason': 'OneTwo score=60 gap=3.2% seal=TBar',
            'meta': {},
        }
        features = engine._parse_signal_features(pos)
        assert features['onetwo_seal_type'] == 't_bar'
        assert features['onetwo_gap_pct'] == 3.2

    def test_parse_tail_features(self):
        engine = AuditEngine()
        pos = {
            'strategy': 'tail_market',
            'reason': 'Mode1 volume_spike breakout',
            'meta': {},
        }
        features = engine._parse_signal_features(pos)
        assert features['tail_mode'] == 1
