# -*- coding: utf-8 -*-
"""Compliance Guard — 铁律只读扫描引擎。

Scans project code and config for violations of the 9 iron rules.
READ-ONLY: never modifies any file. Reports via JSON + Feishu alert.

Usage:
    guard = ComplianceGuard("config/compliance.yaml")
    guard.enabled = True
    violations = guard.scan("D:/stock-monitor")
    guard.generate_report(violations)  # → reports/compliance_report_YYYYMMDD.json
"""

import os
import sys
import re
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

logger = logging.getLogger("compliance_guard")


class ComplianceGuard:
    """Read-only compliance scanner for the 9 iron rules.

    Scans project files and reports violations. Never modifies files.
    """

    # Files required by rule_7 (relative to project_root)
    RULE_7_FILES = [
        "scripts/startup_fix.ps1",
        "AuctionShadowMode.xml",
        "StockMonitor_DataOps_Daily.xml",
    ]

    # Prototype markers for rule_9 (checked in first 10 lines)
    RULE_9_MARKERS = [
        "codex-generated",
        "# prototype",
        "# PROTOTYPE",
    ]

    def __init__(self, config_path: str = None):
        if config_path is None:
            config_path = os.path.join(ROOT, "config", "compliance.yaml")

        self.enabled = False
        self.project_root = ROOT
        self._scan_rules = {r: True for r in
                            ["rule_1", "rule_2", "rule_3", "rule_4",
                             "rule_5", "rule_7", "rule_8", "rule_9"]}
        self._severity: Dict[str, str] = {}
        self._alert_on_pass = False
        self._report_path_template = "reports/compliance_report_{date}.json"
        self._max_snippet_length = 50
        self._password_patterns: List[str] = []
        self._password_exclusions: List[str] = []

        self._load_config(config_path)

    def _load_config(self, config_path: str):
        """Load compliance configuration from YAML."""
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                cfg = yaml.safe_load(f) or {}
        except Exception as e:
            logger.warning("[Compliance] Config load failed: %s", e)
            return

        cg = cfg.get("compliance_guard", {})
        self.enabled = bool(cg.get("enabled", False))
        self.project_root = cg.get("project_root", ROOT)
        self._alert_on_pass = bool(cg.get("alert_on_pass", False))
        self._report_path_template = cg.get("report_path", self._report_path_template)
        self._max_snippet_length = int(cg.get("max_snippet_length", 50))

        # Scan rules
        sr = cg.get("scan_rules", {})
        for rid in self._scan_rules:
            if rid in sr:
                self._scan_rules[rid] = bool(sr[rid])

        # Severity
        self._severity = cg.get("severity", {
            "rule_1": "WARNING", "rule_2": "CRITICAL", "rule_3": "CRITICAL",
            "rule_4": "WARNING", "rule_5": "WARNING",
            "rule_7": "CRITICAL", "rule_8": "CRITICAL", "rule_9": "WARNING",
        })

        # Password patterns
        self._password_patterns = cg.get("password_patterns",
            [r'password\s*=\s*["\'][^"\']{8,}["\']',
             r'token\s*=\s*["\'][^"\']{8,}["\']',
             r'secret\s*=\s*["\'][^"\']{8,}["\']',
             r'api_key\s*=\s*["\'][^"\']{8,}["\']'])

        self._password_exclusions = cg.get("password_exclusions",
            ["os.environ", "os.getenv", "${", "placeholder", "YOUR_", "mock_",
             "test_token", "test_password"])

    # ═══════════════════════════════════════════════════════════
    # Main scan entry
    # ═══════════════════════════════════════════════════════════

    def scan(self, project_root: str = None) -> List[Dict[str, Any]]:
        """Execute all enabled rules and return violation list.

        Returns empty list when disabled.
        """
        if not self.enabled:
            return []

        root = project_root or self.project_root
        all_hits: List[Dict[str, Any]] = []

        # rule_1: new yaml files with enabled:true
        if self._scan_rules.get("rule_1"):
            all_hits.extend(self._scan_rule_1(root))

        # rule_2: pytest failure logs
        if self._scan_rules.get("rule_2"):
            all_hits.extend(self._scan_rule_2(root))

        # rule_3: hardcoded secrets
        if self._scan_rules.get("rule_3"):
            all_hits.extend(self._scan_rule_3(root))

        # rule_4: instruction block length
        if self._scan_rules.get("rule_4"):
            all_hits.extend(self._scan_rule_4(root))

        # rule_5: production edit windows
        if self._scan_rules.get("rule_5"):
            all_hits.extend(self._scan_rule_5(root))

        # rule_7: task plan files
        if self._scan_rules.get("rule_7"):
            all_hits.extend(self._scan_rule_7_files(root))

        # rule_8: degradation chain
        if self._scan_rules.get("rule_8"):
            all_hits.extend(self._scan_rule_8(root))

        # rule_9: prototype markers
        if self._scan_rules.get("rule_9"):
            all_hits.extend(self._scan_rule_9(root))

        return all_hits

    # ═══════════════════════════════════════════════════════════
    # rule_1: New YAML config with enabled:true
    # ═══════════════════════════════════════════════════════════

    def _scan_rule_1(self, root: str) -> List[Dict]:
        """Scan config/*.yaml for new files with enabled:true."""
        hits = []
        config_dir = os.path.join(root, "config")
        if not os.path.isdir(config_dir):
            return hits

        cutoff = datetime.now() - timedelta(days=7)
        yaml_files = [f for f in os.listdir(config_dir) if f.endswith((".yaml", ".yml"))]

        for fname in yaml_files:
            fpath = os.path.join(config_dir, fname)
            mtime = datetime.fromtimestamp(os.path.getmtime(fpath))
            if mtime < cutoff:
                continue  # old file, skip
            hits.extend(self._scan_rule_1_yaml_file(fpath, fname))
        return hits

    def _scan_rule_1_yaml_file(self, fpath: str, fname: str) -> List[Dict]:
        """Check a single YAML file for enabled:true."""
        hits = []
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                for i, line in enumerate(f, 1):
                    stripped = line.strip()
                    # Match 'enabled: true' or 'enabled: True' (not 'enabled: false')
                    if re.match(r'^\s*enabled\s*:\s*true\s*$', stripped, re.IGNORECASE):
                        hits.append(self._make_hit(
                            "rule_1", "新模块enabled:false检查",
                            fname, i, self._truncate(stripped),
                            "将 enabled 设为 false，测试通过后再开启"))
        except Exception as e:
            logger.debug("[rule_1] Cannot read %s: %s", fpath, e)
        return hits

    # ═══════════════════════════════════════════════════════════
    # rule_2: Pytest failure logs
    # ═══════════════════════════════════════════════════════════

    def _scan_rule_2(self, root: str) -> List[Dict]:
        """Scan reports/ and logs/ for pytest result files with failures."""
        hits = []
        for scan_dir in ["reports", "logs"]:
            d = os.path.join(root, scan_dir)
            if not os.path.isdir(d):
                continue
            for fname in os.listdir(d):
                if not (fname.endswith(".log") or fname.endswith(".txt")):
                    continue
                fpath = os.path.join(d, fname)
                try:
                    with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                        content = f.read(5000)  # first 5KB is enough
                except Exception:
                    continue
                hits.extend(self._scan_rule_2_content(content, fname))
        return hits

    def _scan_rule_2_content(self, content: str, fname: str) -> List[Dict]:
        """Check log content for pytest failure counts."""
        hits = []
        # Pattern: "N failed" or "failed in" or ", N failed"
        m = re.search(r'(\d+)\s+failed', content)
        if m and int(m.group(1)) > 0:
            hits.append(self._make_hit(
                "rule_2", "回归测试全过",
                fname, 0, self._truncate(m.group(0)),
                "运行 pytest 修复失败的测试"))
        return hits

    # ═══════════════════════════════════════════════════════════
    # rule_3: Hardcoded secrets
    # ═══════════════════════════════════════════════════════════

    def _scan_rule_3(self, root: str) -> List[Dict]:
        """Scan .py/.yaml/.json files for hardcoded credentials."""
        hits = []
        scan_dirs = ["src", "config", "scripts"]
        exts = {".py", ".yaml", ".yml", ".json", ".toml"}

        for sd in scan_dirs:
            d = os.path.join(root, sd)
            if not os.path.isdir(d):
                continue
            for dirpath, _, filenames in os.walk(d):
                for fname in filenames:
                    ext = os.path.splitext(fname)[1].lower()
                    if ext not in exts:
                        continue
                    fpath = os.path.join(dirpath, fname)
                    try:
                        with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                            content = f.read()
                    except Exception:
                        continue
                    rel_path = os.path.relpath(fpath, root)
                    hits.extend(self._scan_rule_3_file_content(content, rel_path))
        return hits

    def _scan_rule_3_file_content(self, content: str, rel_path: str) -> List[Dict]:
        """Scan file content for hardcoded credential patterns."""
        hits = []
        lines = content.split("\n")

        for pattern in self._password_patterns:
            for i, line in enumerate(lines, 1):
                m = re.search(pattern, line, re.IGNORECASE)
                if not m:
                    continue
                matched = m.group(0)
                # Check exclusions
                excluded = False
                for excl in self._password_exclusions:
                    if excl.lower() in matched.lower():
                        excluded = True
                        break
                if excluded:
                    continue
                hits.append(self._make_hit(
                    "rule_3", "密码/Token环境变量",
                    "{}:{}".format(rel_path, i), i,
                    self._truncate(matched),
                    "使用环境变量 os.environ.get() 替代硬编码"))
        return hits

    # ═══════════════════════════════════════════════════════════
    # rule_4: ECC instruction block length
    # ═══════════════════════════════════════════════════════════

    def _scan_rule_4(self, root: str) -> List[Dict]:
        """Scan docs/ and memory/ for ECC blocks > 3000 chars."""
        hits = []
        scan_dirs = ["docs", "memory"]
        for sd in scan_dirs:
            d = os.path.join(root, sd)
            if not os.path.isdir(d):
                continue
            for dirpath, _, filenames in os.walk(d):
                for fname in filenames:
                    if not fname.endswith(".md"):
                        continue
                    fpath = os.path.join(dirpath, fname)
                    try:
                        with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                            content = f.read()
                    except Exception:
                        continue
                    rel_path = os.path.relpath(fpath, root)
                    hits.extend(self._scan_rule_4_content(content, rel_path))
        return hits

    def _scan_rule_4_content(self, content: str, rel_path: str) -> List[Dict]:
        """Check content for ECC instruction blocks exceeding 3000 chars."""
        hits = []
        # Find ECC blocks: from 🔴 ECC to next blank line or end
        ecc_pattern = re.compile(r'🔴\s*ECC.*?(?=\n\n|\Z)', re.DOTALL)
        for m in ecc_pattern.finditer(content):
            block = m.group(0)
            if len(block) > 3000:
                # Find line number
                line_no = content[:m.start()].count("\n") + 1
                hits.append(self._make_hit(
                    "rule_4", "指令长度≤3000字符",
                    "{}:{}".format(rel_path, line_no), line_no,
                    self._truncate(block[:50].replace("\n", " ")),
                    "将指令拆分为多条，每条 ≤3000 字符"))
        return hits

    # ═══════════════════════════════════════════════════════════
    # rule_5: Production edit window
    # ═══════════════════════════════════════════════════════════

    def _scan_rule_5(self, root: str) -> List[Dict]:
        """Check src/ files modified outside allowed windows."""
        hits = []
        src_dir = os.path.join(root, "src")
        if not os.path.isdir(src_dir):
            return hits

        now = datetime.now()
        cutoff = now - timedelta(hours=24)

        for dirpath, _, filenames in os.walk(src_dir):
            for fname in filenames:
                if not fname.endswith(".py"):
                    continue
                fpath = os.path.join(dirpath, fname)
                mtime = datetime.fromtimestamp(os.path.getmtime(fpath))
                if mtime < cutoff:
                    continue  # Not modified recently

                # Check if within known windows: 09:15 or 17:30
                mtime_hhmm = mtime.strftime("%H:%M")
                if mtime_hhmm in ("09:15", "17:30"):
                    continue

                # Check git commit time (if .git exists)
                git_dir = os.path.join(root, ".git")
                if os.path.isdir(git_dir):
                    import subprocess
                    try:
                        result = subprocess.run(
                            ["git", "log", "-1", "--format=%ct", "--", fpath],
                            capture_output=True, text=True, timeout=5, cwd=root)
                        if result.stdout.strip():
                            commit_ts = int(result.stdout.strip())
                            commit_dt = datetime.fromtimestamp(commit_ts)
                            if commit_dt > cutoff:
                                continue  # has recent commit
                    except Exception:
                        pass  # Git check failed, proceed to flag

                rel_path = os.path.relpath(fpath, root)
                hits.append(self._make_hit(
                    "rule_5", "生产环境只读审查",
                    rel_path, 0,
                    self._truncate("modified at {}".format(mtime.strftime("%Y-%m-%d %H:%M"))),
                    "确认修改是否经过审批，必要时 git commit"))
        return hits

    # ═══════════════════════════════════════════════════════════
    # rule_7: Task plan files
    # ═══════════════════════════════════════════════════════════

    def _scan_rule_7_files(self, root: str) -> List[Dict]:
        """Check required task plan / backup files exist."""
        hits = []
        for rel in self.RULE_7_FILES:
            fpath = os.path.join(root, rel)
            if not os.path.isfile(fpath):
                hits.append(self._make_hit(
                    "rule_7", "任务计划四层防护",
                    rel, 0, self._truncate("文件缺失: {}".format(rel)),
                    "恢复 {} 文件或重新创建任务计划".format(os.path.basename(rel))))
        return hits

    # ═══════════════════════════════════════════════════════════
    # rule_8: Degradation chain
    # ═══════════════════════════════════════════════════════════

    def _scan_rule_8(self, root: str) -> List[Dict]:
        """Check data_source.yaml for akshare in active config."""
        hits = []
        fpath = os.path.join(root, "config", "data_source.yaml")
        if not os.path.isfile(fpath):
            return hits

        try:
            with open(fpath, "r", encoding="utf-8") as f:
                content = f.read()
        except Exception:
            return hits

        return self._scan_rule_8_content(content, "config/data_source.yaml")

    def _scan_rule_8_content(self, content: str, rel_path: str) -> List[Dict]:
        """Check if akshare appears in active config (not just comments)."""
        hits = []
        lines = content.split("\n")
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            # Skip comments
            if stripped.startswith("#"):
                continue
            # Check if line has akshare in a value position (not comment)
            if re.search(r'akshare', stripped, re.IGNORECASE):
                # Make sure it's active config, not a trailing comment
                active_part = stripped.split("#")[0] if "#" in stripped else stripped
                if re.search(r'akshare', active_part, re.IGNORECASE):
                    hits.append(self._make_hit(
                        "rule_8", "数据降级链正确",
                        "{}:{}".format(rel_path, i), i,
                        self._truncate(stripped),
                        "将降级链中的 akshare 替换为 local_cache"))
        return hits

    # ═══════════════════════════════════════════════════════════
    # rule_9: Prototype markers
    # ═══════════════════════════════════════════════════════════

    def _scan_rule_9(self, root: str) -> List[Dict]:
        """Scan src/ files for prototype/codex-generated markers."""
        hits = []
        src_dir = os.path.join(root, "src")
        if not os.path.isdir(src_dir):
            return hits

        for dirpath, _, filenames in os.walk(src_dir):
            for fname in filenames:
                if not fname.endswith(".py"):
                    continue
                fpath = os.path.join(dirpath, fname)
                rel_path = os.path.relpath(fpath, root)
                try:
                    with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                        content = f.read()
                except Exception:
                    continue
                hits.extend(self._scan_rule_9_content(content, rel_path))
        return hits

    def _scan_rule_9_content(self, content: str, rel_path: str) -> List[Dict]:
        """Check first 10 lines for prototype markers."""
        hits = []
        lines = content.split("\n")[:10]
        for i, line in enumerate(lines, 1):
            stripped = line.strip().lower()
            for marker in self.RULE_9_MARKERS:
                if marker.lower() in stripped:
                    hits.append(self._make_hit(
                        "rule_9", "原型生产隔离",
                        "{}:{}".format(rel_path, i), i,
                        self._truncate(line.strip()),
                        "将原型文件移至独立分支或添加 ECC 合并记录"))
                    break
        return hits

    # ═══════════════════════════════════════════════════════════
    # Report generation
    # ═══════════════════════════════════════════════════════════

    def generate_report(self, violations: List[Dict],
                        date_str: str = None) -> str:
        """Generate compliance JSON report.

        Returns path to written report file.
        """
        date_str = date_str or datetime.now().strftime("%Y%m%d")
        report = self._build_report(violations, date_str)

        path_tmpl = self._report_path_template
        report_path = os.path.join(
            self.project_root,
            path_tmpl.replace("{date}", date_str))
        os.makedirs(os.path.dirname(report_path), exist_ok=True)

        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)

        logger.info("[Compliance] Report saved: %s", report_path)
        return report_path

    def _build_report(self, violations: List[Dict],
                      date_str: str) -> Dict[str, Any]:
        """Build report dict from violation list."""
        critical = [v for v in violations if v["severity"] == "CRITICAL"]
        warnings = [v for v in violations if v["severity"] == "WARNING"]
        info = [v for v in violations if v["severity"] == "INFO"]

        return {
            "date": date_str,
            "generated_at": datetime.now().isoformat(),
            "total_violations": len(violations),
            "critical_count": len(critical),
            "warning_count": len(warnings),
            "info_count": len(info),
            "violations": violations,
        }

    # ═══════════════════════════════════════════════════════════
    # Feishu message
    # ═══════════════════════════════════════════════════════════

    def push_report(self, violations: List[Dict],
                    date_str: str = None,
                    push_fn=None):
        """Push compliance scan result via callback (e.g., AlertPusher.push_text).

        Args:
            violations: List of violation dicts.
            date_str: YYYYMMDD date string.
            push_fn: Callable(str) for Feishu push.
        """
        if not push_fn:
            logger.info("[Compliance] No push callback — skipping Feishu")
            return

        date_str = date_str or datetime.now().strftime("%Y%m%d")
        msg = self._format_message(violations, date_str)

        # Only push on pass if alert_on_pass is True
        if not violations and not self._alert_on_pass:
            return

        try:
            push_fn(msg)
            logger.info("[Compliance] Feishu push sent")
        except Exception as e:
            logger.warning("[Compliance] Feishu push failed: %s", e)

    def _format_message(self, violations: List[Dict],
                        date_str: str) -> str:
        """Format compliance scan result for Feishu."""
        critical = [v for v in violations if v["severity"] == "CRITICAL"]
        warnings = [v for v in violations if v["severity"] == "WARNING"]

        if not violations:
            return "【合规扫描 - PASS】\n铁律扫描报告 ({})\n\n全部通过，未发现违规\n".format(date_str)

        if critical:
            title = "【合规扫描 - CRITICAL】发现 {} 项严重违规".format(len(critical))
        else:
            title = "【合规扫描 - WARNING】发现 {} 项警告".format(len(warnings))

        lines = [title, "", "铁律扫描报告 ({})".format(date_str), ""]

        if critical:
            lines.append("CRITICAL ({}):".format(len(critical)))
            for v in critical[:10]:
                lines.append("  - [{}] {} | {} | 建议：{}".format(
                    v["rule_id"], v["file_path"],
                    v.get("snippet", ""), v.get("suggestion", "")))
            lines.append("")

        if warnings:
            lines.append("WARNING ({}):".format(len(warnings)))
            for v in warnings[:10]:
                lines.append("  - [{}] {} | {} | 建议：{}".format(
                    v["rule_id"], v["file_path"],
                    v.get("snippet", ""), v.get("suggestion", "")))
            lines.append("")

        report_path = self._report_path_template.replace("{date}", date_str)
        lines.append("详细报告：{}".format(report_path))

        return "\n".join(lines)

    # ═══════════════════════════════════════════════════════════
    # Helpers
    # ═══════════════════════════════════════════════════════════

    def _make_hit(self, rule_id: str, rule_name: str,
                  file_path: str, line_number: int,
                  snippet: str, suggestion: str) -> Dict[str, Any]:
        """Create a standardized violation dict."""
        return {
            "rule_id": rule_id,
            "rule_name": rule_name,
            "severity": self._severity.get(rule_id, "WARNING"),
            "file_path": file_path,
            "line_number": line_number,
            "snippet": snippet,
            "suggestion": suggestion,
        }

    def _truncate(self, text: str) -> str:
        """Truncate text to max_snippet_length characters."""
        text = text.strip()
        if len(text) <= self._max_snippet_length:
            return text
        return text[:self._max_snippet_length - 3] + "..."


# ═══════════════════════════════════════════════════════════════
# Standalone entry
# ═══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    guard = ComplianceGuard()
    if not guard.enabled:
        print("[ComplianceGuard] DISABLED — enable in config/compliance.yaml")
        sys.exit(0)

    print("[ComplianceGuard] Scanning {} ...".format(guard.project_root))
    violations = guard.scan()
    path = guard.generate_report(violations)
    print("[ComplianceGuard] {} violations → {}".format(len(violations), path))

    if violations:
        critical = sum(1 for v in violations if v["severity"] == "CRITICAL")
        warnings = sum(1 for v in violations if v["severity"] == "WARNING")
        print("  CRITICAL: {} | WARNING: {}".format(critical, warnings))
        for v in violations[:5]:
            print("  [{}] {}:{} | {}".format(
                v["rule_id"], v["file_path"], v["line_number"], v["snippet"]))
