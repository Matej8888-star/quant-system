# -*- coding: utf-8 -*-
"""Node Health Monitor — cross-node bidirectional health probing.

Self-check: QMT process, scheduled tasks, data freshness.
Peer-check: ping, TCP, or HTTP probe of remote node.
Alert after N consecutive failures, reset on recovery.

Usage:
    monitor = NodeHealthMonitor("config/node_health.yaml")
    monitor.enabled = True
    monitor.run_once()  # or monitor.run_loop() for continuous
"""

import os
import sys
import json
import time
import socket
import subprocess
import logging
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

logger = logging.getLogger("core.node_health")


class NodeHealthMonitor:
    """Bidirectional health monitor for desktop ↔ notebook."""

    def __init__(self, config_path: str = None):
        if config_path is None:
            config_path = os.path.join(ROOT, "config", "node_health.yaml")

        # ── Defaults (overridden by config) ──
        self.enabled = False
        self.self_check_enabled = True
        self.self_interval = 5  # minutes
        self.self_fails_threshold = 3

        self.peer_check_enabled = True
        self.peer_name = "notebook"
        self.peer_ip = "192.168.1.142"
        self.peer_type = "ping"
        self.peer_port: Optional[int] = None
        self.peer_interval = 5  # minutes
        self.peer_timeout = 3  # seconds
        self.peer_fails_threshold = 3

        self.alert_on_recovery = False
        self.alert_callback: Optional[Callable[[str], None]] = None

        # ── State ──
        self.peer_fail_count = 0
        self.self_fail_count = 0
        self.last_peer_success: Optional[str] = None
        self.last_self_success: Optional[str] = None

        self._load_config(config_path)

    def _load_config(self, config_path: str):
        """Load configuration from YAML."""
        import yaml

        if not os.path.isfile(config_path):
            logger.warning("[NodeHealth] Config not found: %s — using defaults", config_path)
            return

        try:
            with open(config_path, "r", encoding="utf-8") as f:
                cfg = yaml.safe_load(f) or {}
        except Exception as e:
            logger.warning("[NodeHealth] Config load failed: %s — using defaults", e)
            return

        nh = cfg.get("node_health", {})
        self.enabled = bool(nh.get("enabled", False))

        # Self check
        sc = nh.get("self_check", {})
        self.self_check_enabled = bool(sc.get("enabled", True))
        self.self_interval = int(sc.get("interval_minutes", 5))
        self.self_fails_threshold = int(sc.get("fails_threshold", 3))

        # Peer check
        pc = nh.get("peer_check", {})
        self.peer_check_enabled = bool(pc.get("enabled", True))
        self.peer_name = str(pc.get("peer_name", "notebook"))
        self.peer_ip = str(pc.get("peer_ip", "192.168.1.142"))
        self.peer_type = str(pc.get("peer_type", "ping"))
        self.peer_port = int(pc["peer_port"]) if pc.get("peer_port") else None
        self.peer_interval = int(pc.get("interval_minutes", 5))
        self.peer_timeout = int(pc.get("timeout_seconds", 3))
        self.peer_fails_threshold = int(pc.get("fails_threshold", 3))

        # Alert
        al = nh.get("alert", {})
        self.alert_on_recovery = bool(al.get("alert_on_recovery", False))

        logger.info("[NodeHealth] Config loaded | enabled=%s | self=%s | peer=%s(%s)",
                     self.enabled, self.self_check_enabled,
                     self.peer_type, self.peer_ip)

    # ═══════════════════════════════════════════════════════
    # Self-check
    # ═══════════════════════════════════════════════════════

    def check_self(self) -> Dict[str, Any]:
        """Run self-diagnostics and return health status.

        Returns:
            {"node": "desktop", "status": "healthy"|"unhealthy", "details": {...}}
        """
        details = {
            "qmt_running": self._check_qmt_process(),
            "tasks_ok": self._check_scheduled_tasks(),
            "data_freshness_days": self._check_data_freshness(),
        }

        # Unhealthy if QMT down AND tasks not ok
        unhealthy_count = sum(1 for v in details.values()
                              if isinstance(v, bool) and not v)
        status = "unhealthy" if unhealthy_count >= 2 else "healthy"

        return {
            "node": "desktop",
            "status": status,
            "details": details,
        }

    def _check_qmt_process(self) -> bool:
        """Check if XtMiniQmt.exe is running."""
        try:
            result = subprocess.run(
                ["tasklist", "/fi", "imagename eq XtMiniQmt.exe"],
                capture_output=True, text=True, timeout=5)
            return "XtMiniQmt.exe" in result.stdout
        except Exception:
            return False

    def _check_scheduled_tasks(self) -> bool:
        """Check if scheduled task XML files exist."""
        task_files = [
            os.path.join(ROOT, "AuctionShadowMode.xml"),
            os.path.join(ROOT, "StockMonitor_DataOps_Daily.xml"),
        ]
        return all(os.path.isfile(f) for f in task_files)

    def _check_data_freshness(self) -> int:
        """Return data lag in days (0 = today's data present)."""
        try:
            history_dir = os.path.join(ROOT, "data", "history")
            if not os.path.isdir(history_dir):
                return 999
            latest_date = None
            for fname in os.listdir(history_dir):
                if fname.endswith(".parquet"):
                    # Extract YYYYMMDD from filename
                    import re
                    m = re.search(r"(\d{8})", fname)
                    if m and (latest_date is None or m.group(1) > latest_date):
                        latest_date = m.group(1)
            if not latest_date:
                return 999
            today = datetime.now().strftime("%Y%m%d")
            lag = (datetime.strptime(today, "%Y%m%d") -
                   datetime.strptime(latest_date, "%Y%m%d")).days
            return max(0, lag)
        except Exception:
            return 999

    # ═══════════════════════════════════════════════════════
    # Peer check
    # ═══════════════════════════════════════════════════════

    def check_peer(self, peer_ip: str = None,
                   peer_type: str = None,
                   peer_port: int = None) -> bool:
        """Probe remote node. Returns True if reachable.

        Supported types:
          - "ping": subprocess ping (Windows: ping -n 1 -w timeout_ms)
          - "tcp": socket.connect with timeout
          - "http": urllib GET /health with timeout
        """
        ip = peer_ip or self.peer_ip
        ptype = peer_type or self.peer_type
        port = peer_port or self.peer_port

        if ptype == "ping":
            return self._check_ping(ip)
        elif ptype == "tcp":
            return self._check_tcp(ip, port)
        elif ptype == "http":
            return self._check_http(ip, port)
        else:
            logger.warning("[NodeHealth] Unknown peer_type: %s", ptype)
            return False

    def _check_ping(self, ip: str) -> bool:
        """Ping remote host once with timeout."""
        try:
            timeout_ms = self.peer_timeout * 1000
            result = subprocess.run(
                ["ping", "-n", "1", "-w", str(timeout_ms), ip],
                capture_output=True, text=True, timeout=self.peer_timeout + 2)
            return result.returncode == 0
        except (subprocess.TimeoutExpired, Exception):
            return False

    def _check_tcp(self, ip: str, port: int) -> bool:
        """TCP connect to remote host:port."""
        if port is None:
            return False
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(self.peer_timeout)
            sock.connect((ip, port))
            sock.close()
            return True
        except (socket.timeout, ConnectionRefusedError, OSError, Exception):
            return False

    def _check_http(self, ip: str, port: int) -> bool:
        """HTTP GET /health with timeout."""
        if port is None:
            return False
        try:
            from urllib.request import Request, urlopen
            url = "http://{}:{}/health".format(ip, port)
            req = Request(url)
            resp = urlopen(req, timeout=self.peer_timeout)
            return resp.status == 200
        except Exception:
            return False

    # ═══════════════════════════════════════════════════════
    # Run loop
    # ═══════════════════════════════════════════════════════

    def run_once(self):
        """Execute one round of self-check + peer-check."""
        if not self.enabled:
            return

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # ── Self-check ──
        if self.self_check_enabled:
            self_result = self.check_self()
            if self_result["status"] == "unhealthy":
                logger.warning("[NodeHealth] Self-check FAIL #%d: %s",
                               self.self_fail_count + 1, self_result["details"])
                alerts = []
                self._record_self_failure(alerts)
                for msg in alerts:
                    self._push_alert(msg)
            else:
                if self.self_fail_count > 0:
                    logger.info("[NodeHealth] Self-check recovered after %d failures",
                                self.self_fail_count)
                self._record_self_success()

        # ── Peer-check ──
        if self.peer_check_enabled:
            peer_ok = self.check_peer()
            if peer_ok:
                if self.peer_fail_count > 0:
                    logger.info("[NodeHealth] Peer recovered after %d failures",
                                self.peer_fail_count)
                self._record_peer_success(self.peer_name)
            else:
                logger.warning("[NodeHealth] Peer-check FAIL #%d: %s(%s)",
                               self.peer_fail_count + 1, self.peer_name, self.peer_ip)
                alerts = []
                self._record_peer_failure(self.peer_name, alerts)
                for msg in alerts:
                    self._push_alert(msg)

    def run_loop(self):
        """Continuous monitoring loop. Use Ctrl+C to stop."""
        if not self.enabled:
            logger.info("[NodeHealth] Disabled — exiting loop")
            return

        logger.info("[NodeHealth] Loop started | self_interval=%dm | peer_interval=%dm",
                     self.self_interval, self.peer_interval)
        try:
            while True:
                self.run_once()
                time.sleep(min(self.self_interval, self.peer_interval) * 60)
        except KeyboardInterrupt:
            logger.info("[NodeHealth] Loop stopped")

    # ═══════════════════════════════════════════════════════
    # Failure tracking
    # ═══════════════════════════════════════════════════════

    def _record_self_failure(self, alerts: List[str]):
        """Record self-check failure. Increments counter, alerts at threshold."""
        self.self_fail_count += 1
        if self.self_fail_count >= self.self_fails_threshold:
            msg = self._format_alert(
                "desktop", "自我检查异常",
                self.self_fail_count, self.self_fails_threshold)
            alerts.append(msg)

    def _record_self_success(self):
        """Reset self-check failure counter on success."""
        self.self_fail_count = 0
        self.last_self_success = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _record_peer_failure(self, peer_name: str, alerts: List[str]):
        """Record peer-check failure. Increments counter, alerts at threshold."""
        self.peer_fail_count += 1
        if self.peer_fail_count >= self.peer_fails_threshold:
            msg = self._format_alert(
                peer_name,
                "{}探测失败".format(self.peer_type.upper()),
                self.peer_fail_count, self.peer_fails_threshold)
            alerts.append(msg)

    def _record_peer_success(self, peer_name: str):
        """Reset peer-check failure counter on success."""
        self.peer_fail_count = 0
        self.last_peer_success = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # ═══════════════════════════════════════════════════════
    # Alert formatting & push
    # ═══════════════════════════════════════════════════════

    def _format_alert(self, node: str, issue: str,
                      fail_count: int, threshold: int) -> str:
        """Format alert message for Feishu push."""
        last_ok = (self.last_peer_success if node != "desktop"
                   else self.last_self_success) or "未知"
        return (
            "【节点健康】{node} 异常\n"
            "类型：{issue}\n"
            "连续失败：{count}/{threshold} 次\n"
            "最后成功：{last_ok}\n"
            "时间：{ts}\n"
            "建议：检查 {node} 网络/进程状态"
        ).format(
            node=node, issue=issue,
            count=fail_count, threshold=threshold,
            last_ok=last_ok,
            ts=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )

    def _push_alert(self, msg: str):
        """Push alert via callback or log."""
        if self.alert_callback:
            try:
                self.alert_callback(msg)
            except Exception as e:
                logger.warning("[NodeHealth] Alert callback failed: %s", e)
        else:
            logger.warning("[NodeHealth] ALERT (no callback): %s",
                           msg.replace("\n", " | "))


# ═══════════════════════════════════════════════════════════
# Standalone entry
# ═══════════════════════════════════════════════════════════

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s [%(levelname)s] %(message)s")
    monitor = NodeHealthMonitor()
    if not monitor.enabled:
        print("[NodeHealth] DISABLED — enable in config/node_health.yaml")
        sys.exit(0)
    # Single-run mode for manual testing
    monitor.run_once()
    result = monitor.check_self()
    print("Self:", json.dumps(result, ensure_ascii=False, indent=2))
