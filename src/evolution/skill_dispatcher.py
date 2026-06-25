"""SkillDispatcher — SAES Skill 调度器.

ECC v1.1: 8-Skill dispatch hub for the evolution pipeline.
Attempts: CLI → .claude/skills/{skill}.md → built-in adapter.
All skills default to enabled: false. Failures never block evolution.
"""

import json
import logging
import subprocess
import tempfile
import time
from pathlib import Path
from subprocess import TimeoutExpired
from typing import Dict, Any, Optional, List

import yaml

from .skill_adapters import BUILTIN_ADAPTERS

logger = logging.getLogger("evolution.skills")

ROOT = Path(__file__).resolve().parent.parent.parent
CONFIG_PATH = ROOT / "config" / "skills.yaml"
SKILLS_MD_DIR = ROOT / ".claude" / "skills"


class SkillDispatcher:
    """Orchestrates skill invocation with automatic degradation.

    Usage:
        dispatcher = SkillDispatcher()
        result = dispatcher.dispatch("writing-plans", {"generation": 0, "population_size": 30})
        # {'status': 'OK', 'data': {...}, 'warnings': []}
    """

    def __init__(self, config_path: Path = None, skill_md_dir: Path = None):
        """Initialize SkillDispatcher.

        Args:
            config_path: Path to skills.yaml. Default: config/skills.yaml.
            skill_md_dir: Directory containing .claude/skills/*.md files.
        """
        self.config_path = config_path or CONFIG_PATH
        self.skill_md_dir = skill_md_dir or SKILLS_MD_DIR
        self.cfg = self._load_config()
        self._call_log: List[Dict[str, Any]] = []

    def _load_config(self) -> dict:
        """Load skills.yaml configuration."""
        if not self.config_path.exists():
            return _default_config()
        with open(self.config_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or _default_config()

    # ── Public API ──

    def dispatch(self, skill_name: str, context: dict) -> dict:
        """Dispatch a skill call with automatic fallback.

        Args:
            skill_name: Skill key (e.g. "writing-plans").
            context: Arbitrary context dict passed to the skill.

        Returns:
            {'status': 'OK'|'DEGRADED'|'FAILED', 'data': any, 'warnings': list[str]}
        """
        skill_cfg = self.cfg.get("skills", {}).get(skill_name, {})
        master_enabled = self.cfg.get("skills", {}).get("enabled", False)
        skill_enabled = skill_cfg.get("enabled", False)

        warnings: List[str] = []
        start_time = time.monotonic()

        # Guard rail: total dispatch time budget
        if not master_enabled or not skill_enabled:
            result = self._degraded_run(skill_name, context, warnings,
                                        reason="skill disabled (enabled=false)")
            self._log_call(skill_name, "BUILTIN", "DEGRADED", time.monotonic() - start_time)
            return result

        timeout = skill_cfg.get("timeout", self.cfg.get("skills", {}).get("timeout", 60))
        cli_path = self.cfg.get("skills", {}).get("cli_path", "claude")

        # ── Tier 1: Claude Code CLI ──
        try:
            result = self._dispatch_via_cli(skill_name, context, cli_path, timeout)
            self._log_call(skill_name, "CLI", "OK", time.monotonic() - start_time)
            result.setdefault("warnings", [])
            result["warnings"].extend(warnings)
            return result
        except TimeoutExpired as e:
            warnings.append(f"CLI timeout after {timeout}s: {e}")
        except Exception as e:
            warnings.append(f"CLI dispatch failed: {e}")

        # ── Tier 2: .claude/skills/{skill}.md prompt template ──
        try:
            result = self._dispatch_via_md(skill_name, context)
            self._log_call(skill_name, "MD_PROMPT", "DEGRADED", time.monotonic() - start_time)
            result.setdefault("warnings", [])
            result["warnings"].extend(warnings)
            return result
        except Exception as e:
            warnings.append(f"MD prompt fallback failed: {e}")

        # ── Tier 3: Built-in Python adapter ──
        result = self._degraded_run(skill_name, context, warnings,
                                    reason="CLI and MD prompt both unavailable")
        self._log_call(skill_name, "BUILTIN", "DEGRADED", time.monotonic() - start_time)
        return result

    def dispatch_all(self, context: dict) -> Dict[str, dict]:
        """Dispatch all enabled skills in priority order.

        Returns:
            {skill_name: result_dict, ...}
        """
        results = {}
        skill_entries = []

        skills_cfg = self.cfg.get("skills", {})
        for name, cfg in skills_cfg.items():
            if name in ("enabled", "cli_path", "timeout", "retry"):
                continue
            if not isinstance(cfg, dict):
                continue
            priority = cfg.get("priority", 99)
            skill_entries.append((priority, name))

        skill_entries.sort()

        for _priority, name in skill_entries:
            results[name] = self.dispatch(name, context)

        return results

    def is_enabled(self, skill_name: str = None) -> bool:
        """Check if a skill (or the dispatcher) is enabled."""
        master = self.cfg.get("skills", {}).get("enabled", False)
        if not master:
            return False
        if skill_name is None:
            return True
        return self.cfg.get("skills", {}).get(skill_name, {}).get("enabled", False)

    def call_log(self) -> List[Dict[str, Any]]:
        """Return the dispatch call log for this session."""
        return list(self._call_log)

    # ── Private ──

    def _dispatch_via_cli(self, skill_name: str, context: dict,
                          cli_path: str, timeout: int) -> dict:
        """Attempt dispatch via Claude Code CLI."""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, prefix=f"saes_skill_{skill_name}_"
        ) as f:
            json.dump(context, f, default=str)
            tmp_path = f.name

        try:
            cmd = [cli_path, "--skill", skill_name, "--input", tmp_path]
            result = subprocess.run(
                cmd, capture_output=True, text=True,
                timeout=max(timeout, 5), cwd=str(ROOT),
            )
            if result.returncode != 0:
                raise RuntimeError(f"CLI exited {result.returncode}: {result.stderr[:200]}")
            try:
                return json.loads(result.stdout)
            except json.JSONDecodeError:
                return {"status": "OK", "data": result.stdout, "warnings": []}
        except TimeoutExpired:
            raise
        finally:
            try:
                Path(tmp_path).unlink(missing_ok=True)
            except Exception:
                pass

    def _dispatch_via_md(self, skill_name: str, context: dict) -> dict:
        """Fall back to reading .claude/skills/{skill}.md as a prompt template."""
        md_path = self.skill_md_dir / f"{skill_name}.md"
        if not md_path.exists():
            raise FileNotFoundError(f"Skill MD not found: {md_path}")

        with open(md_path, "r", encoding="utf-8") as f:
            md_content = f.read()

        return {
            "status": "DEGRADED",
            "data": {"prompt_template": md_content, "context": context},
            "warnings": ["Using MD prompt template — no Claude CLI available"],
        }

    def _degraded_run(self, skill_name: str, context: dict,
                      warnings: List[str], reason: str = "") -> dict:
        """Execute built-in Python adapter as final fallback."""
        adapter = BUILTIN_ADAPTERS.get(skill_name)
        if adapter is None:
            warnings.append(f"No built-in adapter for '{skill_name}'")
            return {"status": "FAILED", "data": None, "warnings": warnings}

        warnings.append(f"DEGRADED: {reason}")
        try:
            data = adapter.run(context)
            return {"status": "DEGRADED", "data": data, "warnings": warnings}
        except Exception as e:
            warnings.append(f"Built-in adapter failed: {e}")
            return {"status": "FAILED", "data": None, "warnings": warnings}

    def _log_call(self, skill_name: str, tier: str, status: str, elapsed: float):
        """Record a dispatch call."""
        self._call_log.append({
            "skill": skill_name,
            "tier": tier,
            "status": status,
            "elapsed_s": round(elapsed, 2),
        })


def _default_config() -> dict:
    return {
        "skills": {
            "enabled": False,
            "cli_path": "claude",
            "timeout": 60,
            "retry": 1,
            "writing-plans": {"enabled": False, "timeout": 60, "priority": 0},
            "executing-plans": {"enabled": False, "timeout": 0, "priority": 1},
            "verification-before-completion": {"enabled": False, "timeout": 120, "priority": 2},
            "systematic-debugging": {"enabled": False, "timeout": 180, "priority": 3},
            "code-review": {"enabled": False, "timeout": 120, "priority": 4},
            "spreadsheets": {"enabled": False, "timeout": 30, "priority": 5},
            "git-worktrees": {"enabled": False, "timeout": 30, "priority": 6},
            "memory": {"enabled": False, "timeout": 30, "priority": 7},
        },
        "guard_rails": {
            "overfitting": {"sharpe_max": 3.0, "min_trades": 30, "action": "terminate_dna"},
            "data_leakage": {"check_enabled": True, "action": "reject"},
            "max_dispatch_seconds": 900,
        },
    }
