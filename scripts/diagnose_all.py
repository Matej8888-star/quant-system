#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-click system diagnosis: QMT API + akshare network + data source availability.

Usage:
    python scripts/diagnose_all.py
    python scripts/diagnose_all.py --qmt-only
    python scripts/diagnose_all.py --net-only

Output:
    reports/qmt_api_diagnosis.json   — QMT API method map + stock-list test
    reports/network_diagnosis.json   — akshare / eastmoney connectivity
"""

import os
import sys
import json
import subprocess
import traceback
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
REPORT_DIR = os.path.join(ROOT, "reports")
os.makedirs(REPORT_DIR, exist_ok=True)


# ═══════════════════════════════════════════════════════
# Part 0 — Find QMT Python
# ═══════════════════════════════════════════════════════

def find_qmt_python():
    """Locate QMT-bundled Python with xtdata."""
    # Import from existing detect script if available
    try:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        from detect_python_env import find_xtdata_python
        result = find_xtdata_python()
        if result and os.path.exists(result):
            return result
    except Exception:
        pass

    # Fast fallback: check known paths
    known = [
        "D:/国金证券QMT交易端/bin.x64/python.exe",
        "D:/Program Files/国金证券QMT交易端/bin.x64/python.exe",
        "C:/国金证券QMT交易端/bin.x64/python.exe",
        "D:/QMT/bin.x64/python.exe",
        "C:/QMT/bin.x64/python.exe",
    ]
    for path in known:
        path = os.path.abspath(path)
        if os.path.exists(path):
            return path

    # Check via running processes
    try:
        result = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, timeout=5,
        )
        for line in result.stdout.split("\n"):
            if "miniquote" in line.lower() or "xtminiqmt" in line.lower():
                parts = line.replace('"', "").split(",")
                if len(parts) >= 2:
                    try:
                        pid = int(parts[1].strip())
                        pexe = subprocess.run(
                            ["wmic", "process", "where", "ProcessId=" + str(pid),
                             "get", "ExecutablePath", "/format:csv"],
                            capture_output=True, text=True, timeout=5,
                        )
                        for l in pexe.stdout.split("\n"):
                            if "bin.x64" in l and ".exe" in l:
                                exe_path = l.split(",")[-1].strip()
                                # Navigate to python.exe from QMT exe
                                qmt_dir = os.path.dirname(exe_path)
                                py_path = os.path.join(qmt_dir, "python.exe")
                                if os.path.exists(py_path):
                                    return py_path
                    except Exception:
                        pass
    except Exception:
        pass

    return None


# ═══════════════════════════════════════════════════════
# Part 1 — QMT API probe (runs inside QMT Python)
# ═══════════════════════════════════════════════════════

QMT_PROBE_CODE = r'''
import sys, os, json

sys.path.insert(0, os.path.join(os.path.dirname(sys.executable), "Lib", "site-packages"))

try:
    from xtquant import xtdata
except ImportError:
    print("ERROR: xtdata import failed")
    sys.exit(1)

all_methods = sorted([m for m in dir(xtdata) if not m.startswith("_")])

# Categorize
categories = {
    "stock_list": [],
    "download": [],
    "market_data": [],
    "account": [],
    "other": [],
}

STOCK_KEYS = ["stock", "list", "sector", "code", "all_stock", "get_stock", "get_a", "get_sz", "get_sh"]
DOWNLOAD_KEYS = ["download", "history", "backfill", "download_history"]
MARKET_KEYS = ["market", "data", "quote", "tick", "price", "get_full", "get_market", "get_tick", "kline", "bar"]
ACCOUNT_KEYS = ["account", "trade", "order", "position", "asset", "hold", "balance", "entrust"]

for m in all_methods:
    ml = m.lower()
    if any(k in ml for k in STOCK_KEYS):
        categories["stock_list"].append(m)
    elif any(k in ml for k in DOWNLOAD_KEYS):
        categories["download"].append(m)
    elif any(k in ml for k in MARKET_KEYS):
        categories["market_data"].append(m)
    elif any(k in ml for k in ACCOUNT_KEYS):
        categories["account"].append(m)
    else:
        categories["other"].append(m)

# Test stock-list methods
stock_list_result = {}

# Method 1: get_stock_list_in_sector — most reliable
try:
    sectors = ["sh_sz", "沪深A股", "沪深全部A股", "全部A股"]
    for sector in sectors:
        try:
            codes = xtdata.get_stock_list_in_sector(sector)
            if codes and len(codes) > 100:
                stock_list_result["get_stock_list_in_sector"] = {
                    "status": "OK", "sector_used": sector, "count": len(codes),
                    "sample": codes[:3],
                }
                break
        except Exception:
            continue
    if "get_stock_list_in_sector" not in stock_list_result:
        stock_list_result["get_stock_list_in_sector"] = {"status": "FAIL", "error": "no sector returned >100 codes"}
except Exception as e:
    stock_list_result["get_stock_list_in_sector"] = {"status": "FAIL", "error": str(e)[:120]}

# Method 2: download_history_data — test with one stock
download_result = {}
try:
    xtdata.download_history_data("000001.SZ", "1d", "20260601", "20260616")
    data = xtdata.get_market_data(stock_list=["000001.SZ"], period="1d",
                                   start_time="20260601", end_time="20260616")
    if data and "000001.SZ" in data and not data["000001.SZ"].empty:
        download_result["download_history_data"] = {
            "status": "OK", "rows": len(data["000001.SZ"]),
        }
    else:
        download_result["download_history_data"] = {"status": "FAIL", "error": "empty result"}
except Exception as e:
    download_result["download_history_data"] = {"status": "FAIL", "error": str(e)[:120]}

# Method 3: get_full_tick — test spot quote
try:
    tick = xtdata.get_full_tick(["000001.SZ"])
    if tick:
        download_result["get_full_tick"] = {"status": "OK"}
    else:
        download_result["get_full_tick"] = {"status": "FAIL", "error": "empty"}
except Exception as e:
    download_result["get_full_tick"] = {"status": "FAIL", "error": str(e)[:120]}

# Build report
report = {
    "all_methods_count": len(all_methods),
    "stock_list_methods": categories["stock_list"],
    "download_methods": categories["download"],
    "market_data_methods": categories["market_data"],
    "account_methods": categories["account"],
    "other_methods": categories["other"],
    "stock_list_test": stock_list_result,
    "download_test": download_result,
    "qmt_python": sys.executable.replace("\\", "/"),
    "diagnosis_time": __import__("datetime").datetime.now().isoformat(),
}

out_path = r"D:\stock-monitor\reports\qmt_api_diagnosis.json"
os.makedirs(os.path.dirname(out_path), exist_ok=True)
with open(out_path, "w", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=2)

print("OK")
print("methods=" + str(len(all_methods)))
print("stock_list_ok=" + str([k for k, v in stock_list_result.items() if v.get("status") == "OK"]))
print("download_ok=" + str([k for k, v in download_result.items() if v.get("status") == "OK"]))
'''


def run_qmt_probe(qmt_python_path):
    """Execute QMT API probe using QMT's Python interpreter."""
    print("[QMT Probe] Using: " + qmt_python_path)
    print("[QMT Probe] Running diagnostics...")

    try:
        result = subprocess.run(
            [qmt_python_path, "-c", QMT_PROBE_CODE],
            capture_output=True, text=True, timeout=120,
        )
        stdout = result.stdout or ""
        stderr = result.stderr or ""

        if "OK" in stdout:
            for line in stdout.strip().split("\n"):
                if "=" in line or "ok" in line.lower():
                    print("  " + line.strip())
            print("[QMT Probe] Report saved: reports/qmt_api_diagnosis.json")
            return True
        else:
            print("[QMT Probe] FAILED")
            if stderr:
                print("  stderr: " + stderr[:300])
            return False
    except subprocess.TimeoutExpired:
        print("[QMT Probe] TIMEOUT after 120s")
        return False
    except Exception as e:
        print("[QMT Probe] Error: " + str(e))
        return False


# ═══════════════════════════════════════════════════════
# Part 2 — Network / akshare diagnostics
# ═══════════════════════════════════════════════════════

def run_network_diag():
    """Test network connectivity and akshare data availability."""
    print("[Network] Running connectivity diagnostics...")

    report = {
        "timestamp": datetime.now().isoformat(),
        "proxy": {
            "HTTP_PROXY": os.environ.get("HTTP_PROXY", "not set"),
            "HTTPS_PROXY": os.environ.get("HTTPS_PROXY", "not set"),
            "NO_PROXY": os.environ.get("NO_PROXY", "not set"),
        },
        "tests": {},
    }

    # Test 1: Basic internet
    try:
        import urllib.request
        r = urllib.request.urlopen("https://www.baidu.com", timeout=8)
        report["tests"]["baidu"] = {"status": "OK", "code": r.status}
    except Exception as e:
        report["tests"]["baidu"] = {"status": "FAIL", "error": str(e)[:150]}

    # Test 2: Eastmoney spot API (raw HTTP, no akshare)
    try:
        import requests
        url = (
            "https://push2.eastmoney.com/api/qt/clist/get?"
            "pn=1&pz=5&po=1&np=1&fltt=2&invt=2&fid=f12&"
            "fs=m:0+t:6,m:0+t:13,m:1+t:2,m:1+t:23&"
            "fields=f12,f14"
        )
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        r = requests.get(url, headers=headers, timeout=10)
        report["tests"]["eastmoney_spot"] = {
            "status": "OK" if r.status_code == 200 else "FAIL",
            "code": r.status_code,
            "response_len": len(r.text),
        }
    except Exception as e:
        report["tests"]["eastmoney_spot"] = {"status": "FAIL", "error": str(e)[:200]}

    # Test 3: akshare spot (full market)
    try:
        import akshare as ak
        df = ak.stock_zh_a_spot_em()
        report["tests"]["akshare_spot"] = {"status": "OK", "count": len(df)}
    except Exception as e:
        report["tests"]["akshare_spot"] = {"status": "FAIL", "error": str(e)[:200]}

    # Test 4: akshare single-stock history
    try:
        import akshare as ak
        df = ak.stock_zh_a_hist(
            symbol="000001", period="daily",
            start_date="20260616", end_date="20260616", adjust=""
        )
        report["tests"]["akshare_hist"] = {"status": "OK", "count": len(df)}
    except Exception as e:
        report["tests"]["akshare_hist"] = {"status": "FAIL", "error": str(e)[:200]}

    # Test 5: akshare financial indicators
    try:
        import akshare as ak
        ind = ak.stock_financial_analysis_indicator(symbol="000001")
        report["tests"]["akshare_financial"] = {
            "status": "OK" if ind is not None and not ind.empty else "EMPTY",
            "rows": len(ind) if ind is not None else 0,
        }
    except Exception as e:
        report["tests"]["akshare_financial"] = {"status": "FAIL", "error": str(e)[:200]}

    # Recommendation
    tests = report["tests"]
    if tests.get("akshare_spot", {}).get("status") == "OK":
        report["recommendation"] = "akshare spot OK — use as primary data source"
    elif tests.get("akshare_hist", {}).get("status") == "OK":
        report["recommendation"] = "akshare spot FAIL but hist OK — use hist loop for full-market data"
    elif tests.get("eastmoney_spot", {}).get("status") == "OK":
        report["recommendation"] = "Eastmoney API OK but akshare FAIL — upgrade akshare or check version"
    else:
        report["recommendation"] = "All network sources FAIL — enable local cache fallback, check proxy/firewall"

    # Save
    path = os.path.join(REPORT_DIR, "network_diagnosis.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    # Print summary
    print("[Network] Results:")
    for name, t in sorted(tests.items()):
        icon = "[OK]" if t.get("status") == "OK" else (
            "[WARN]" if t.get("status") == "EMPTY" else "[FAIL]")
        detail = ""
        if "count" in t:
            detail = " ({} records)".format(t["count"])
        elif "error" in t:
            detail = " — " + str(t.get("error", ""))[:80]
        print("  {} {} {} {}".format(icon, name, t.get("status", "?"), detail))
    print("[Network] Recommendation: " + str(report.get("recommendation", "?")))
    print("[Network] Report saved: reports/network_diagnosis.json")

    return report


# ═══════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="One-click system diagnosis")
    parser.add_argument("--qmt-only", action="store_true", help="QMT API probe only")
    parser.add_argument("--net-only", action="store_true", help="Network diagnostic only")
    args = parser.parse_args()

    run_qmt = not args.net_only
    run_net = not args.qmt_only

    print("=" * 55)
    print("  System Diagnosis — " + datetime.now().strftime("%Y-%m-%d %H:%M"))
    print("=" * 55)
    print("")

    qmt_ok = None
    if run_qmt:
        qmt_python = find_qmt_python()
        if qmt_python:
            qmt_ok = run_qmt_probe(qmt_python)
        else:
            print("[QMT Probe] QMT Python NOT FOUND — skipped")
            print("  (This is normal on dev machines. On prod, QMT should be at:")
            print("   D:/国金证券QMT交易端/bin.x64/python.exe)")
            qmt_ok = None

    net_report = None
    if run_net:
        print("")
        net_report = run_network_diag()

    # Final summary
    print("")
    print("=" * 55)
    print("  Diagnosis Complete")
    if qmt_ok is True:
        print("  QMT API:   [OK] — reports/qmt_api_diagnosis.json")
    elif qmt_ok is False:
        print("  QMT API:   [FAIL] — see report for details")
    else:
        print("  QMT API:   [SKIP] — not available on this machine")
    if net_report:
        print("  Network:   [OK] — reports/network_diagnosis.json")
        print("  Recommendation: " + str(net_report.get("recommendation", "?")))
    print("=" * 55)
