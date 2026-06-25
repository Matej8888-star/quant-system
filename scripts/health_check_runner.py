#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""System Health Check — boot-time diagnostics + Feishu alerting.

Checks: task scheduler, QMT process, data freshness, Feishu connectivity.
Zero-dependency on project modules. Self-contained.

Usage:
    python scripts/health_check_runner.py          # Run all checks
    python scripts/health_check_runner.py --quiet  # No print, only Feishu on failure
"""

import os
import sys
import json
import subprocess
import logging
from datetime import datetime
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

logger = logging.getLogger("health_check")
logging.basicConfig(level=logging.INFO,
                    format="[%(levelname)s] %(message)s")

FEISHU_WEBHOOK = "https://open.feishu.cn/open-apis/bot/v2/hook/a1a0f54b-e873-40f6-9dcd-1ab915912096"
FEISHU_TIMEOUT = 5  # seconds


# ═══════════════════════════════════════════════════════
# Config loader
# ═══════════════════════════════════════════════════════

def load_config():
    """Load health_check config, with hardcoded defaults if file missing."""
    cfg = {
        "enabled": False,
        "run_at_startup": True,
        "alert_on_pass": False,
        "check_items": ["task_scheduler", "qmt_process", "data_freshness", "feishu_connectivity"],
        "data_freshness": {"max_lag_days": 1, "critical_lag_days": 3},
    }
    try:
        import yaml
        cfg_path = os.path.join(ROOT, "config", "health_check.yaml")
        if os.path.exists(cfg_path):
            with open(cfg_path, "r", encoding="utf-8") as f:
                loaded = yaml.safe_load(f)
            if loaded and "health_check" in loaded:
                cfg.update(loaded["health_check"])
    except Exception:
        pass
    return cfg


# ═══════════════════════════════════════════════════════
# Check 1: Task Scheduler
# ═══════════════════════════════════════════════════════

def check_task_scheduler():
    """Check if DataOps and Auction tasks are registered in Windows Task Scheduler.

    Returns: {"status": "ok"|"missing"|"disabled"|"error", "tasks": {name: state}}
    """
    tasks = {
        "StockMonitor_DataOps_Daily": "missing",
        "AuctionShadowMode": "missing",
    }
    try:
        result = subprocess.run(
            ["schtasks", "/query", "/fo", "CSV", "/nh"],
            capture_output=True, text=True, timeout=10,
        )
        for line in result.stdout.split("\n"):
            line_lower = line.lower()
            for name in tasks:
                if name.lower() in line_lower:
                    parts = line.replace('"', "").split(",")
                    state = parts[-1].strip().lower() if len(parts) > 1 else "unknown"
                    if "ready" in state or "enabled" in state:
                        tasks[name] = "ready"
                    elif "disabled" in state:
                        tasks[name] = "disabled"
                    else:
                        tasks[name] = state

        all_ready = all(v == "ready" for v in tasks.values())
        return {
            "status": "ok" if all_ready else "incomplete",
            "tasks": tasks,
        }
    except Exception as e:
        return {"status": "error", "error": str(e)[:120], "tasks": tasks}


# ═══════════════════════════════════════════════════════
# Check 2: QMT Process
# ═══════════════════════════════════════════════════════

def check_qmt_process():
    """Check if XtMiniQmt.exe is running.

    Returns: {"status": "running"|"not_running"|"error"}
    """
    try:
        result = subprocess.run(
            ["tasklist", "/fi", "imagename eq XtMiniQmt.exe", "/fo", "CSV", "/nh"],
            capture_output=True, text=True, timeout=5,
        )
        running = "XtMiniQmt.exe" in result.stdout
        return {
            "status": "running" if running else "not_running",
            "process_name": "XtMiniQmt.exe",
        }
    except Exception as e:
        return {"status": "error", "error": str(e)[:120]}


# ═══════════════════════════════════════════════════════
# Check 3: Data Freshness
# ═══════════════════════════════════════════════════════

def check_data_freshness(max_lag_days=1, critical_lag_days=3):
    """Check how recent the latest stock_info parquet file is.

    Scans data/raw_akshare/stock_info/ for stock_info_YYYYMMDD.parquet.
    Returns: {"status": "ok"|"stale"|"critical"|"empty", "lag_days": int, "latest_date": str}
    """
    data_dir = os.path.join(ROOT, "data", "raw_akshare", "stock_info")
    if not os.path.exists(data_dir):
        return {"status": "empty", "lag_days": None, "latest_date": None}

    latest_date = None
    for f in os.listdir(data_dir):
        if f.startswith("stock_info_") and f.endswith(".parquet"):
            date_part = f.replace("stock_info_", "").replace(".parquet", "")
            if len(date_part) == 8 and date_part.isdigit():
                if latest_date is None or date_part > latest_date:
                    latest_date = date_part

    if latest_date is None:
        return {"status": "empty", "lag_days": None, "latest_date": None}

    today_str = datetime.now().strftime("%Y%m%d")
    try:
        latest_dt = datetime.strptime(latest_date, "%Y%m%d")
        today_dt = datetime.strptime(today_str, "%Y%m%d")
        lag_days = (today_dt - latest_dt).days
    except Exception:
        lag_days = None

    if lag_days is None:
        return {"status": "error", "lag_days": None, "latest_date": latest_date}

    if lag_days <= max_lag_days:
        status = "ok"
    elif lag_days < critical_lag_days:
        status = "stale"
    else:
        status = "critical"  # lag_days >= critical_lag_days

    return {"status": status, "lag_days": lag_days, "latest_date": latest_date}


# ═══════════════════════════════════════════════════════
# Check 4: Feishu Connectivity
# ═══════════════════════════════════════════════════════

def check_feishu_connectivity(webhook=None, timeout=FEISHU_TIMEOUT):
    """Test Feishu webhook connectivity with a HEAD request.

    Returns: {"status": "ok"|"timeout"|"fail"}
    """
    url = webhook or FEISHU_WEBHOOK
    try:
        from urllib.request import Request, urlopen
        data = json.dumps({"msg_type": "text", "content": {"text": "[HealthCheck] ping"}},
                          ensure_ascii=False).encode("utf-8")
        req = Request(url, data=data, headers={"Content-Type": "application/json"})
        resp = urlopen(req, timeout=timeout)
        return {"status": "ok", "http_code": resp.status}
    except Exception as e:
        error_str = str(e)[:120]
        if "timeout" in error_str.lower() or "timed out" in error_str.lower():
            return {"status": "timeout", "error": error_str}
        return {"status": "fail", "error": error_str}


# ═══════════════════════════════════════════════════════
# Aggregator + Alert
# ═══════════════════════════════════════════════════════

def run_all_checks(cfg):
    """Run all enabled checks and return structured results.

    Args:
        cfg: Config dict from load_config().

    Returns:
        {"all_pass": bool, "checks": {name: result}, "summary": str}
    """
    items = cfg.get("check_items", [])
    freshness_cfg = cfg.get("data_freshness", {})
    results = {}

    runners = {
        "task_scheduler": ("任务计划", lambda: check_task_scheduler()),
        "qmt_process": ("QMT进程", lambda: check_qmt_process()),
        "data_freshness": ("数据日期", lambda: check_data_freshness(
            max_lag_days=freshness_cfg.get("max_lag_days", 1),
            critical_lag_days=freshness_cfg.get("critical_lag_days", 3))),
        "feishu_connectivity": ("飞书连通", lambda: check_feishu_connectivity(
            webhook=cfg.get("feishu_webhook"))),
    }

    for key in items:
        if key in runners:
            label, fn = runners[key]
            try:
                results[key] = fn()
            except Exception as e:
                results[key] = {"status": "error", "error": str(e)[:120]}
            logger.info("  [{}] {}: {}".format(
                label, results[key].get("status", "?"),
                _summarize_check(key, results[key])))

    all_pass = all(
        v.get("status") in ("ok", "ready", "running")
        for v in results.values()
    )
    summary = _build_summary(results, all_pass)

    return {"all_pass": all_pass, "checks": results, "summary": summary}


def _summarize_check(key, result):
    status = result.get("status", "?")
    if key == "task_scheduler":
        tasks = result.get("tasks", {})
        missing = [k for k, v in tasks.items() if v != "ready"]
        return "missing: {}".format(missing) if missing else "OK"
    elif key == "data_freshness":
        lag = result.get("lag_days")
        return "lag={}d".format(lag) if lag is not None else "empty"
    elif key == "qmt_process":
        return status
    elif key == "feishu_connectivity":
        return "http={}".format(result.get("http_code", "N/A"))
    return status


def _build_summary(results, all_pass):
    lines = ["[HealthCheck] " + datetime.now().strftime("%Y-%m-%d %H:%M")]
    for key, r in results.items():
        icon = "[OK]" if r.get("status") in ("ok", "ready", "running") else "[FAIL]"
        lines.append("  {} {}: {}".format(icon, key, _summarize_check(key, r)))
    return "\n".join(lines)


def push_feishu_alert(results, all_pass, cfg):
    """Push health check result to Feishu. Only pushes on failure by default."""
    if all_pass and not cfg.get("alert_on_pass", False):
        return  # Silent when all good

    lines = []
    if all_pass:
        lines.append("【系统正常】HealthCheck")
        lines.append("所有检查项通过")
    else:
        lines.append("【系统预警】HealthCheck 发现异常")
        for key, r in results.items():
            if r.get("status") not in ("ok", "ready", "running"):
                lines.append("  [FAIL] {}: {}".format(key, _summarize_check(key, r)))

    lines.append("")
    lines.append("时间: {}".format(datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    msg = "\n".join(lines)

    try:
        from urllib.request import Request, urlopen
        payload = json.dumps({"msg_type": "text", "content": {"text": msg}},
                             ensure_ascii=False).encode("utf-8")
        webhook = cfg.get("feishu_webhook", FEISHU_WEBHOOK)
        req = Request(webhook, data=payload,
                      headers={"Content-Type": "application/json"})
        urlopen(req, timeout=FEISHU_TIMEOUT)
        logger.info("[Feishu] Alert pushed")
    except Exception as e:
        logger.warning("Feishu push failed: {}".format(e))


# ═══════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════

if __name__ == "__main__":
    cfg = load_config()
    if not cfg.get("enabled", False):
        logger.info("[HealthCheck] DISABLED — set health_check.enabled=true to activate")
        sys.exit(0)

    logger.info("[HealthCheck] Running diagnostics...")
    results = run_all_checks(cfg)
    print(results["summary"])

    push_feishu_alert(results["checks"], results["all_pass"], cfg)

    if not results["all_pass"]:
        sys.exit(1)
