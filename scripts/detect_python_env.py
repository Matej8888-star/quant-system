#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Auto-detect Python environment with xtdata (QMT bundled Python).

Fast detection (< 2 seconds): known paths → process check → limited scan.

Usage:
    python scripts/detect_python_env.py
    # Output: CORRECT_PYTHON=D:/path/to/python.exe
    # Or:     CORRECT_PYTHON=NOT_FOUND
"""

import os
import sys
import subprocess


def find_xtdata_python():
    """Find a Python interpreter that can import xtdata."""
    python_exe = None

    # ── Priority 1: Known QMT install paths (instant) ──
    known = [
        "D:/国金证券QMT交易端/bin.x64/python.exe",
        "D:/Program Files/国金证券QMT交易端/bin.x64/python.exe",
        "C:/国金证券QMT交易端/bin.x64/python.exe",
        "C:/Program Files/国金证券QMT交易端/bin.x64/python.exe",
        "D:/QMT/bin.x64/python.exe",
        "C:/QMT/bin.x64/python.exe",
        "E:/QMT/bin.x64/python.exe",
    ]
    for path in known:
        path = os.path.abspath(path)
        if os.path.exists(path) and _test_xtdata(path):
            return path

    # ── Priority 2: Check running QMT processes (fast) ──
    python_exe = _find_qmt_from_process()
    if python_exe and _test_xtdata(python_exe):
        return python_exe

    # ── Priority 3: Limited drive scan (capped to 5 seconds) ──
    python_exe = _scan_qmt_bundled_python()
    if python_exe and _test_xtdata(python_exe):
        return python_exe

    return None


def _test_xtdata(python_path):
    """Test if python_path can import xtdata."""
    try:
        result = subprocess.run(
            [python_path, "-c", "import xtdata; print('OK')"],
            capture_output=True, text=True, timeout=10,
        )
        return "OK" in (result.stdout or "")
    except Exception:
        return False


def _find_qmt_from_process():
    """Find QMT Python from running processes (tasklist)."""
    try:
        result = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, timeout=5,
        )
        for line in result.stdout.split("\n"):
            line_lower = line.lower()
            if "miniquote" in line_lower or "xtminiqmt" in line_lower:
                # QMT is running — find its directory from process path
                pid = _extract_pid_from_csv(line)
                if pid:
                    exe_path = _get_process_path(pid)
                    if exe_path:
                        # Look for python.exe next to the QMT exe
                        qmt_dir = os.path.dirname(exe_path)
                        candidates = [
                            os.path.join(qmt_dir, "python.exe"),
                            os.path.join(os.path.dirname(qmt_dir), "python.exe"),
                        ]
                        for c in candidates:
                            if os.path.exists(c) and _test_xtdata(c):
                                return c
    except Exception:
        pass
    return None


def _extract_pid_from_csv(csv_line):
    """Extract PID from tasklist CSV line like: 'miniquote.exe','1234',..."""
    parts = csv_line.replace('"', '').split(",")
    if len(parts) >= 2:
        try:
            return int(parts[1].strip())
        except ValueError:
            pass
    return None


def _get_process_path(pid):
    """Get executable path of a process by PID via wmic."""
    try:
        result = subprocess.run(
            ["wmic", "process", "where", "ProcessId=" + str(pid),
             "get", "ExecutablePath", "/format:csv"],
            capture_output=True, text=True, timeout=5,
        )
        for line in result.stdout.split("\n"):
            line = line.strip()
            if line and ".exe" in line and "ExecutablePath" not in line:
                return line.split(",")[-1].strip()
    except Exception:
        pass
    return None


def _scan_qmt_bundled_python():
    """Fast scan: look for python.exe inside bin.x64 directories only (depth-limited)."""
    drives = ["D:/", "C:/", "E:/"]
    for drive in drives:
        if not os.path.exists(drive):
            continue
        try:
            for entry in os.scandir(drive):
                # Skip hidden/system directories
                if entry.name.startswith(".") or entry.name.startswith("$"):
                    continue
                if not entry.is_dir():
                    continue
                # Check for bin.x64/python.exe pattern
                candidate = os.path.join(entry.path, "bin.x64", "python.exe")
                if os.path.exists(candidate) and _test_xtdata(candidate):
                    return candidate
        except PermissionError:
            continue
    return None


if __name__ == "__main__":
    python = find_xtdata_python()
    if python:
        print("CORRECT_PYTHON=" + python.replace("\\", "/"))
    else:
        print("CORRECT_PYTHON=NOT_FOUND")
