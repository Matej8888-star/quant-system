#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stock Monitor API Server — HTTP bridge for OpenClaw Feishu bot.

Run on desktop: python scripts/api_server.py
Listens on 0.0.0.0:5000, protected by Bearer token.

Endpoints:
  POST /health       — System health check
  POST /shadow       — Auction shadow report
  POST /dataops      — DataOps daily report
  POST /backtest     — Auto backtest results
  POST /collect      — Force data collection
  POST /qmt/restart  — Restart QMT client
"""

import os
import sys
import json
import time
import subprocess
import logging
import secrets
from datetime import datetime
from functools import wraps

from flask import Flask, request, jsonify

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

app = Flask(__name__)

# ── Config ──
API_PORT = int(os.environ.get("SM_API_PORT", "5000"))
DEFAULT_TOKEN = os.environ.get("SM_API_TOKEN", "")
TOKEN = DEFAULT_TOKEN or secrets.token_hex(16)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("api_server")


# ═══════════════════════════════════════════════════════
# Auth middleware
# ═══════════════════════════════════════════════════════

def require_token(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return jsonify({"error": "Missing Authorization header"}), 401
        if auth.split(" ", 1)[1] != TOKEN:
            return jsonify({"error": "Invalid token"}), 403
        return f(*args, **kwargs)
    return decorated


# ═══════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════

def _run_python(script_path, args=None, timeout=30):
    """Run a Python script via subprocess and return (ok, output)."""
    python = sys.executable
    cmd = [python, script_path] + (args or [])
    try:
        result = subprocess.run(cmd, capture_output=True, text=True,
                                timeout=timeout)
        return result.returncode == 0, (result.stdout or "") + (result.stderr or "")
    except subprocess.TimeoutExpired:
        return False, "TIMEOUT after {}s".format(timeout)
    except Exception as e:
        return False, str(e)


def _read_json(path):
    """Read and parse a JSON file."""
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _today():
    return datetime.now().strftime("%Y%m%d")


# ═══════════════════════════════════════════════════════
# POST /health
# ═══════════════════════════════════════════════════════

@app.route("/health", methods=["POST"])
@require_token
def health():
    t0 = time.time()
    script = os.path.join(ROOT, "scripts", "health_check_runner.py")
    ok, output = _run_python(script, timeout=25)
    elapsed_ms = round((time.time() - t0) * 1000, 1)
    logger.info("POST /health → %s (%s ms)", "ok" if ok else "fail", elapsed_ms)
    return jsonify({
        "status": "ok" if ok else "error",
        "output": output.strip(),
        "elapsed_ms": elapsed_ms,
    })


# ═══════════════════════════════════════════════════════
# GET /health  (no auth — lightweight peer probe)
# ═══════════════════════════════════════════════════════

@app.route("/health", methods=["GET"])
def health_get():
    """Lightweight health endpoint for peer probing (no auth).

    Returns desktop node status: QMT process, data freshness, scheduled tasks.
    Response time target: <500ms.
    """
    from src.core.node_health import NodeHealthMonitor
    monitor = NodeHealthMonitor()
    result = monitor.check_self()
    result["timestamp"] = datetime.now().isoformat()
    result["data_freshness_days"] = result["details"].pop("data_freshness_days", 0)
    result["qmt_running"] = result["details"].pop("qmt_running", False)
    result["tasks_ok"] = result["details"].pop("tasks_ok", False)
    return jsonify(result), 200


# ═══════════════════════════════════════════════════════════
# POST /shadow
# ═══════════════════════════════════════════════════════════

@app.route("/shadow", methods=["POST"])
@require_token
def shadow():
    date_str = request.json.get("date", _today()) if request.is_json else _today()
    path = os.path.join(ROOT, "reports", "auction_shadow_{}.json".format(date_str))
    report = _read_json(path)

    if not report:
        logger.info("POST /shadow → not found for %s", date_str)
        return jsonify({"status": "not_found", "date": date_str})

    stats = report.get("stats", {})
    signals = (report.get("signals", []) or [])[:10]
    summary = {
        "date": report.get("date", date_str),
        "total_signals": stats.get("total_signals", 0),
        "S": stats.get("S_count", 0),
        "A": stats.get("A_count", 0),
        "B": stats.get("B_count", 0),
        "C": stats.get("C_count", 0),
        "confirmed": stats.get("confirmed", 0),
        "stops": stats.get("stops", 0),
        "signals": [{"code": s.get("code"), "score": s.get("auction_score", 0),
                      "level": s.get("signal_level"), "confirmed": s.get("confirmed", False)}
                    for s in signals],
    }
    logger.info("POST /shadow → %d signals", summary["total_signals"])
    return jsonify({"status": "ok", "data": summary})


# ═══════════════════════════════════════════════════════
# POST /dataops
# ═══════════════════════════════════════════════════════

@app.route("/dataops", methods=["POST"])
@require_token
def dataops():
    date_str = request.json.get("date", _today()) if request.is_json else _today()
    path = os.path.join(ROOT, "reports", "data_ops_{}.json".format(date_str))
    report = _read_json(path)

    if not report:
        logger.info("POST /dataops → not found for %s", date_str)
        return jsonify({"status": "not_found", "date": date_str})

    overall = report.get("overall_status", {})
    summary = {
        "date": report.get("date", date_str),
        "d_disk": report.get("d_disk", {}),
        "e_disk": report.get("e_disk", {}),
        "quality": report.get("quality", {}).get("status", "?"),
        "overall": {"total": overall.get("total", 0), "ok": overall.get("ok", 0),
                     "failed": overall.get("failed", 0), "skipped": overall.get("skipped", 0)},
    }
    logger.info("POST /dataops → OK")
    return jsonify({"status": "ok", "data": summary})


# ═══════════════════════════════════════════════════════
# POST /backtest
# ═══════════════════════════════════════════════════════

@app.route("/backtest", methods=["POST"])
@require_token
def backtest():
    date_str = request.json.get("date", _today()) if request.is_json else _today()
    path = os.path.join(ROOT, "reports", "auto_backtest_{}.json".format(date_str))
    report = _read_json(path)

    if not report:
        logger.info("POST /backtest → not found for %s", date_str)
        return jsonify({"status": "not_found", "date": date_str})

    summary = {
        "date": report.get("date", date_str),
        "signal_count": report.get("signal_count", 0),
        "trade_count": report.get("trade_count", 0),
        "strategies": report.get("strategies", {}),
        "warnings": report.get("warnings", [])[:5],
        "perf": report.get("_perf", {}),
    }
    logger.info("POST /backtest → %d strategies", len(summary["strategies"]))
    return jsonify({"status": "ok", "data": summary})


# ═══════════════════════════════════════════════════════
# POST /collect
# ═══════════════════════════════════════════════════════

@app.route("/collect", methods=["POST"])
@require_token
def collect():
    date_str = request.json.get("date", _today()) if request.is_json else _today()
    t0 = time.time()

    # Run force_data_backup.py
    script = os.path.join(ROOT, "scripts", "force_data_backup.py")
    ok, output = _run_python(script, [date_str], timeout=110)

    # Verify parquet
    parquet_path = os.path.join(
        ROOT, "data", "raw_akshare", "stock_info",
        "stock_info_{}.parquet".format(date_str))
    rows = 0
    if os.path.exists(parquet_path):
        try:
            import pandas as pd
            df = pd.read_parquet(parquet_path)
            rows = len(df)
        except Exception:
            pass

    elapsed_ms = round((time.time() - t0) * 1000, 1)
    result = {
        "status": "ok" if (ok or rows > 0) else "error",
        "date": date_str,
        "collect_output": output.strip()[-500:],
        "rows": rows,
        "file_exists": os.path.exists(parquet_path),
        "elapsed_ms": elapsed_ms,
    }
    logger.info("POST /collect → %d rows (%s ms)", rows, elapsed_ms)
    return jsonify(result)


# ═══════════════════════════════════════════════════════
# POST /qmt/restart
# ═══════════════════════════════════════════════════════

@app.route("/qmt/restart", methods=["POST"])
@require_token
def qmt_restart():
    t0 = time.time()

    # Step 1: Kill existing
    try:
        subprocess.run(["taskkill", "/f", "/im", "XtMiniQmt.exe"],
                       capture_output=True, timeout=10)
        subprocess.run(["taskkill", "/f", "/im", "miniquote.exe"],
                       capture_output=True, timeout=10)
    except Exception as e:
        logger.warning("taskkill error: %s", e)

    time.sleep(3)

    # Step 2: Start QMT
    qmt_path = r"D:\国金证券QMT交易端\bin.x64\XtMiniQmt.exe"
    started = False
    if os.path.exists(qmt_path):
        try:
            subprocess.Popen([qmt_path], shell=True)
            started = True
        except Exception as e:
            logger.error("QMT start failed: %s", e)
    else:
        logger.warning("QMT not found at %s", qmt_path)

    time.sleep(5)

    # Step 3: Verify
    try:
        r = subprocess.run(["tasklist", "/fi", "imagename eq XtMiniQmt.exe", "/fo", "CSV", "/nh"],
                           capture_output=True, text=True, timeout=5)
        running = "XtMiniQmt.exe" in r.stdout
    except Exception:
        running = False

    elapsed_ms = round((time.time() - t0) * 1000, 1)
    result = {
        "status": "ok" if running else "error",
        "running": running,
        "started": started,
        "elapsed_ms": elapsed_ms,
    }
    logger.info("POST /qmt/restart → running=%s (%s ms)", running, elapsed_ms)
    return jsonify(result)


# ═══════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════

if __name__ == "__main__":
    if not DEFAULT_TOKEN:
        print("=" * 55)
        print("  API TOKEN (save this!): {}".format(TOKEN))
        print("=" * 55)
    else:
        print("API token loaded from SM_API_TOKEN env var")
    app.run(host="0.0.0.0", port=API_PORT, debug=False)
