"""Test SkillDispatcher — contract tests for the 8-skill dispatch system.

ECC v1.1 requirements:
  - Priority-order dispatch
  - CLI → MD prompt → built-in degradation
  - Timeout handling (non-blocking)
  - Standardized result format {status, data, warnings}
  - Zero-intrusion: enabled=false → no side effects
"""

import json
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent.parent
sys_path = str(ROOT / "src")
import sys
if sys_path not in sys.path:
    sys.path.insert(0, sys_path)

from evolution.skill_dispatcher import SkillDispatcher, _default_config
from evolution.skill_adapters import BUILTIN_ADAPTERS


# ── Fixtures ──

@pytest.fixture
def dispatcher_disabled():
    """Dispatcher with all skills disabled (default)."""
    with tempfile.TemporaryDirectory() as tmp:
        cfg_path = Path(tmp) / "skills.yaml"
        cfg = _default_config()
        cfg["skills"]["enabled"] = False
        with open(cfg_path, "w") as f:
            yaml.dump(cfg, f)
        yield SkillDispatcher(config_path=cfg_path, skill_md_dir=Path(tmp))


@pytest.fixture
def dispatcher_enabled():
    """Dispatcher with master enabled but individual skills disabled."""
    with tempfile.TemporaryDirectory() as tmp:
        cfg_path = Path(tmp) / "skills.yaml"
        cfg = _default_config()
        cfg["skills"]["enabled"] = True
        # Keep individual skills disabled → should still degrade
        with open(cfg_path, "w") as f:
            yaml.dump(cfg, f)
        yield SkillDispatcher(config_path=cfg_path, skill_md_dir=Path(tmp))


@pytest.fixture
def dispatcher_all_enabled():
    """Dispatcher with master + all 8 skills enabled."""
    with tempfile.TemporaryDirectory() as tmp:
        cfg_path = Path(tmp) / "skills.yaml"
        cfg = _default_config()
        cfg["skills"]["enabled"] = True
        for skill_name in BUILTIN_ADAPTERS:
            cfg["skills"][skill_name]["enabled"] = True
        with open(cfg_path, "w") as f:
            yaml.dump(cfg, f)
        yield SkillDispatcher(config_path=cfg_path, skill_md_dir=Path(tmp))


# ── Test 1: Zero-Intrusion (all disabled) ──

def test_disabled_master_switch_degrades_all(dispatcher_disabled):
    """When skills.enabled=false, ALL dispatches degrade to built-in."""
    result = dispatcher_disabled.dispatch("writing-plans", {"generation": 0})
    assert result["status"] == "DEGRADED"
    assert "enabled=false" in str(result["warnings"]).lower()


def test_disabled_individual_skill_degrades(dispatcher_enabled):
    """When master=true but skill.enabled=false, degrade to built-in."""
    result = dispatcher_enabled.dispatch("code-review", {"dnas": []})
    assert result["status"] == "DEGRADED"


def test_disabled_does_not_call_cli(dispatcher_disabled):
    """Disabled dispatcher never invokes subprocess."""
    with patch("subprocess.run") as mock_run:
        dispatcher_disabled.dispatch("writing-plans", {})
        mock_run.assert_not_called()


# ── Test 2: Priority Order ──

def test_dispatch_all_respects_priority_order(dispatcher_enabled):
    """dispatch_all() calls skills in priority order (0-7)."""
    with tempfile.TemporaryDirectory() as tmp:
        cfg_path = Path(tmp) / "skills.yaml"
        cfg = _default_config()
        cfg["skills"]["enabled"] = True
        for name in BUILTIN_ADAPTERS:
            cfg["skills"][name]["enabled"] = True

        # Set unique priorities
        cfg["skills"]["writing-plans"]["priority"] = 7
        cfg["skills"]["memory"]["priority"] = 0

        with open(cfg_path, "w") as f:
            yaml.dump(cfg, f)

        dispatcher = SkillDispatcher(config_path=cfg_path, skill_md_dir=Path(tmp))
        results = dispatcher.dispatch_all({"generation": 0})

        assert len(results) == 8
        names_in_order = list(results.keys())
        # memory (pri=0) should be first, writing-plans (pri=7) should be last
        assert names_in_order[0] == "memory"
        assert names_in_order[-1] == "writing-plans"


# ── Test 3: CLI Unavailable → MD Prompt → Built-in Degradation ──

def test_cli_unavailable_falls_back_to_builtin(dispatcher_all_enabled):
    """When CLI is unavailable, should degrade via MD → built-in."""
    with patch("subprocess.run", side_effect=FileNotFoundError("claude not found")):
        result = dispatcher_all_enabled.dispatch("writing-plans", {"generation": 0})

    assert result["status"] in ("DEGRADED", "FAILED")
    assert "data" in result


def test_all_8_skills_degrade_gracefully(dispatcher_all_enabled):
    """Every skill has a built-in adapter that returns valid format."""
    with patch("subprocess.run", side_effect=FileNotFoundError):
        for skill_name in BUILTIN_ADAPTERS:
            result = dispatcher_all_enabled.dispatch(skill_name, {"generation": 0})
            assert result["status"] in ("OK", "DEGRADED", "FAILED"), \
                f"{skill_name}: bad status {result['status']}"
            assert "data" in result, f"{skill_name}: missing 'data' key"
            assert isinstance(result.get("warnings"), list), \
                f"{skill_name}: warnings not a list"


# ── Test 4: Timeout Handling ──

def test_timeout_returns_degraded(dispatcher_all_enabled):
    """Timeout should produce degraded result, not exception."""
    from subprocess import TimeoutExpired
    with patch("subprocess.run", side_effect=TimeoutExpired(cmd="claude", timeout=1)):
        result = dispatcher_all_enabled.dispatch("writing-plans", {"generation": 0})
        assert result["status"] in ("DEGRADED", "FAILED")


def test_dispatch_never_raises(dispatcher_all_enabled):
    """dispatch() must NEVER raise — all exceptions caught internally."""
    with patch("subprocess.run", side_effect=Exception("simulated crash")):
        try:
            result = dispatcher_all_enabled.dispatch("systematic-debugging", {})
            assert result is not None
            assert "status" in result
        except Exception as e:
            pytest.fail(f"dispatch() raised unexpectedly: {e}")


# ── Test 5: Standardized Result Format ──

def test_result_format_has_required_keys(dispatcher_disabled):
    """Every result must have status, data, warnings."""
    for skill_name in BUILTIN_ADAPTERS:
        result = dispatcher_disabled.dispatch(skill_name, {})
        assert "status" in result, f"{skill_name}: missing status"
        assert result["status"] in ("OK", "DEGRADED", "FAILED"), \
            f"{skill_name}: invalid status={result['status']}"
        assert "data" in result, f"{skill_name}: missing data"
        assert "warnings" in result, f"{skill_name}: missing warnings"
        assert isinstance(result["warnings"], list), f"{skill_name}: warnings must be list"


# ── Test 6: Call Log ──

def test_call_log_records_dispatches(dispatcher_disabled):
    """Each dispatch should be recorded in call_log()."""
    dispatcher_disabled.dispatch("writing-plans", {})
    dispatcher_disabled.dispatch("code-review", {})
    log = dispatcher_disabled.call_log()
    assert len(log) == 2
    assert log[0]["skill"] == "writing-plans"
    assert log[1]["skill"] == "code-review"
    for entry in log:
        assert "tier" in entry
        assert "status" in entry
        assert "elapsed_s" in entry


def test_is_enabled_respects_config(dispatcher_disabled, dispatcher_all_enabled):
    """is_enabled() reflects config state."""
    assert dispatcher_disabled.is_enabled() is False
    assert dispatcher_all_enabled.is_enabled() is True
    assert dispatcher_all_enabled.is_enabled("writing-plans") is True


# ── Test 7: Built-in Adapter Output Quality ──

def test_writing_plans_adapter_output(dispatcher_disabled):
    """WritingPlansAdapter generates a valid plan."""
    result = dispatcher_disabled.dispatch("writing-plans", {
        "generation": 0, "population_size": 30, "stock_pool_size": 500,
        "qualified_last_gen": 0, "best_genes": {"cup_detection.window_min": 40},
    })
    assert result["status"] == "DEGRADED"
    data = result["data"]
    assert "plan_markdown" in data or "plan_path" in data


def test_verification_adapter_detects_anomalies(dispatcher_disabled):
    """VerificationAdapter flags suspicious results."""
    result = dispatcher_disabled.dispatch("verification-before-completion", {
        "results": [
            {"dna_id": "test1", "win_rate": 55, "sharpe": 0.8, "max_drawdown": 10, "trades": 50, "total_return_pct": 6000},
            {"dna_id": "test2", "win_rate": -5, "sharpe": 2, "max_drawdown": 5, "trades": 0, "total_return_pct": 10},
        ],
    })
    data = result["data"]
    assert data["failed"] >= 1
    assert len(data["warnings"]) >= 1  # >5000% return flagged


def test_code_review_detects_overfitting(dispatcher_disabled):
    """CodeReviewAdapter flags Sharpe>3.0 with trades<30 as overfitting."""
    result = dispatcher_disabled.dispatch("code-review", {
        "dnas": [{
            "dna_id": "overfit_1",
            "fitness": {"win_rate": 70, "sharpe": 5.5, "max_drawdown": 5, "trades": 12, "total_return_pct": 200},
        }],
    })
    data = result["data"]
    assert data["rejected"] >= 1
    assert any("overfitting" in str(i).lower() for i in data.get("issues", []))


def test_debugging_adapter_maps_known_errors(dispatcher_disabled):
    """DebuggingAdapter recognizes known error patterns."""
    result = dispatcher_disabled.dispatch("systematic-debugging", {
        "errors": [
            {"dna_id": "err1", "error": "AttributeError: 'GeneLibraryV2' has no attribute 'ENTRY_GENES_V2'", "traceback": "..."},
            {"dna_id": "err2", "error": "MemoryError: unable to allocate", "traceback": "..."},
            {"dna_id": "err3", "error": "OverfittingWarning: sharpe too high", "traceback": "..."},
        ],
    })
    data = result["data"]
    assert len(data["fixes"]) == 3
    assert data["fixes"][2]["action"] == "terminate_dna"  # Overfitting → terminate


def test_spreadsheets_adapter_exports(dispatcher_disabled):
    """SpreadsheetsAdapter creates CSV and MD files."""
    result = dispatcher_disabled.dispatch("spreadsheets", {
        "generation": 99,
        "results": [
            {"dna_id": "a", "win_rate": 55, "sharpe": 1.5, "max_drawdown": 12, "trades": 100, "total_return_pct": 50, "avg_pnl_pct": 2.0, "final_value": 1500000},
        ],
        "qualified_ids": ["a"],
    })
    data = result["data"]
    assert data["rows"] == 1
    assert Path(data["csv_path"]).exists()
    assert Path(data["md_path"]).exists()


def test_worktrees_adapter_creates_snapshot(dispatcher_disabled):
    """WorktreesAdapter creates a zip snapshot."""
    result = dispatcher_disabled.dispatch("git-worktrees", {
        "generation": 0,
        "source_dirs": ["config/skills.yaml"],
    })
    assert result["status"] == "DEGRADED"
    data = result["data"]
    assert "snapshot_path" in data
    assert Path(data["snapshot_path"]).exists()


def test_memory_adapter_reads_memory_files(dispatcher_disabled):
    """MemoryAdapter reads memory/*.md files."""
    result = dispatcher_disabled.dispatch("memory", {"generation": 0})
    data = result["data"]
    assert "memories_loaded" in data
    assert "relevant_snippets" in data


# ── Test 8: dispatch_all and is_enabled ──

def test_dispatch_all_skips_disabled(dispatcher_disabled):
    """When master is disabled, dispatch_all still runs (degraded)."""
    results = dispatcher_disabled.dispatch_all({"generation": 0})
    assert len(results) == 8
    for name, r in results.items():
        assert r["status"] in ("DEGRADED", "FAILED"), f"{name}: {r['status']}"


def test_no_builtin_adapter_for_unknown_skill(dispatcher_disabled):
    """Unknown skill name returns FAILED."""
    result = dispatcher_disabled.dispatch("nonexistent-skill", {})
    assert result["status"] == "FAILED"
    assert result["data"] is None


# ── Test 9: Config Loading ──

def test_loads_skills_yaml():
    """DisDisPatcher loads config/skills.yaml successfully."""
    real_cfg = ROOT / "config" / "skills.yaml"
    if real_cfg.exists():
        dispatcher = SkillDispatcher(config_path=real_cfg)
        assert dispatcher.is_enabled() is False  # Default: disabled
        assert dispatcher.is_enabled("writing-plans") is False
        assert dispatcher.cfg is not None


def test_default_config_when_file_missing():
    """When skills.yaml doesn't exist, use _default_config()."""
    dispatcher = SkillDispatcher(config_path=Path("/nonexistent/skills.yaml"))
    assert dispatcher.is_enabled() is False
    assert len(dispatcher.cfg["skills"]) > 5  # Has all skill entries
