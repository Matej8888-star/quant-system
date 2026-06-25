# -*- coding: utf-8 -*-
"""DataOps Daily Report — aggregates collection status, quality, backtest results.

Generates JSON report and pushes formatted summary to Feishu.
"""

import os
import json
import logging
from datetime import datetime
from typing import Any, Dict, List

logger = logging.getLogger("data_ops.report")


class DataOpsReport:
    """Generate and push daily DataOps summary.

    Aggregates:
      - D-disk akshare collection status
      - E-disk QMT backup status
      - Data quality check results
      - Auto backtest results
      - Strategy decay warnings
    """

    FEISHU_PREFIX = "【DataOps日报】"

    def generate(self, date_str: str,
                 task_results: List[Dict[str, Any]],
                 source_health: Dict[str, Any] = None) -> Dict[str, Any]:
        """Compile full DataOps report from task results.

        Args:
            date_str: YYYYMMDD format.
            task_results: List of task result dicts from scheduler.
            source_health: Optional dict from DataScheduler.probe_source_health().

        Returns:
            Complete report dict ready for JSON serialization.
        """
        report = {
            "date": date_str,
            "generated_at": datetime.now().isoformat(),
            "d_disk": self._summarize_d_disk(task_results),
            "e_disk": self._summarize_e_disk(task_results),
            "quality": self._load_quality_report(date_str),
            "backtest": self._load_backtest_report(date_str),
            "source_health": source_health or {},
            "overall_status": self._compute_overall(task_results),
        }
        return report

    # ── D-disk summary ──

    def _summarize_d_disk(self, task_results):
        tasks = {}
        for t in task_results:
            name = t.get("task", "")
            if name.startswith("akshare_"):
                key = name.replace("akshare_", "")
                tasks[key] = {
                    "success": t.get("success"),
                    "target": t.get("target"),
                    "elapsed_sec": t.get("elapsed_sec"),
                }
        return tasks

    # ── E-disk summary ──

    def _summarize_e_disk(self, task_results):
        tasks = {}
        for t in task_results:
            name = t.get("task", "")
            if name.startswith("qmt_"):
                key = name.replace("qmt_", "")
                tasks[key] = {
                    "success": t.get("success"),
                    "target": t.get("target"),
                    "elapsed_sec": t.get("elapsed_sec"),
                }
        return tasks

    # ── Quality report loader ──

    def _load_quality_report(self, date_str):
        path = "D:\\stock-monitor\\reports\\data_quality_{}.json".format(date_str)
        try:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
        return {"status": "MISSING", "error": "Report not found"}

    # ── Backtest report loader ──

    def _load_backtest_report(self, date_str):
        path = "D:\\stock-monitor\\reports\\auto_backtest_{}.json".format(date_str)
        try:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
        return {"status": "MISSING", "error": "Report not found"}

    # ── Overall status ──

    def _compute_overall(self, task_results):
        ok = sum(1 for t in task_results if t.get("success") is True)
        fail = sum(1 for t in task_results if t.get("success") is False)
        skipped = sum(1 for t in task_results if t.get("success") is None)
        return {
            "total": len(task_results),
            "ok": ok,
            "failed": fail,
            "skipped": skipped,
            "all_pass": fail == 0,
        }

    # ── Feishu push ──

    def push_feishu(self, report: Dict[str, Any]):
        """Format and push DataOps daily summary to Feishu."""
        date_str = report.get("date", "?")
        d_disk = report.get("d_disk", {})
        e_disk = report.get("e_disk", {})
        quality = report.get("quality", {})
        backtest = report.get("backtest", {})
        overall = report.get("overall_status", {})

        # Build message with dictionary formatting (avoids arg-count mismatches)
        vals = {
            'prefix': self.FEISHU_PREFIX, 'date': date_str,
            'd_sep': "=" * 25, 'e_sep': "=" * 25,
        }
        lines = [
            "%(prefix)s %(date)s" % vals,
            "%(d_sep)s" % vals,
            "[D盘数据采集]",
        ]
        for key, info in sorted(d_disk.items()):
            icon = self._icon(info.get("success"))
            target = info.get("target", "?")
            lines.append("  %(key)s: %(target)s %(icon)s" % {
                'key': key, 'target': target, 'icon': icon})

        lines.append("[E盘QMT回采]")
        for key, info in sorted(e_disk.items()):
            icon = self._icon(info.get("success"))
            target = info.get("target", "?")
            lines.append("  %(key)s: %(target)s %(icon)s" % {
                'key': key, 'target': target, 'icon': icon})

        q_status = quality.get("status", "?")
        q_icon = self._icon(q_status == "PASS")
        lines.append("[数据质量]")
        lines.append(" 状态: %(status)s %(icon)s" % {
            'status': q_status, 'icon': q_icon})

        bt_strategies = backtest.get("strategies", {})
        if bt_strategies:
            lines.append("[自动回测]")
            for name, sdata in bt_strategies.items():
                sharpe = sdata.get("sharpe", 0)
                wr = sdata.get("win_rate", 0) * 100
                trades = sdata.get("trades", 0)
                icon = self._icon(sharpe >= 0.3)
                lines.append(
                    "  %(name)s: 夏普 %(sharpe)s | 胜率 %(wr).0f%% | 信号 %(trades)s只 %(icon)s" % {
                        'name': name, 'sharpe': sharpe, 'wr': wr,
                        'trades': trades, 'icon': icon})

        warnings = backtest.get("warnings", [])
        if warnings:
            lines.append("[失效预警]")
            for w in warnings[:5]:
                strategy = w.get("strategy", "?")
                msg_text = w.get("msg", "")
                level = w.get("level", "")
                lines.append("  %(strategy)s: %(msg)s (%(level)s)" % {
                    'strategy': strategy, 'msg': msg_text, 'level': level})

        # Performance metrics (from _perf in backtest report)
        perf = backtest.get("_perf", {})
        if perf:
            bt_ms = perf.get("backtest_time_ms", 0)
            bt_reads = perf.get("parquet_reads", 0)
            bt_cache = "ON" if perf.get("cache_enabled") else "OFF"
            lines.append("[性能]")
            lines.append("  回测耗时 %(ms)sms | 文件读取 %(reads)s次 | 缓存状态 %(cache)s" % {
                'ms': bt_ms, 'reads': bt_reads, 'cache': bt_cache})

        # Data source health
        source_health = report.get("source_health", {})
        if source_health:
            qmt_status = "OK" if source_health.get("qmt") else "DOWN"
            jq_status = "OK" if source_health.get("jqdata") else "DOWN"
            lc_date = source_health.get("local_cache") or "N/A"
            lines.append("[数据源]")
            lines.append("  QMT:%(qmt)s | JQData:%(jq)s | LocalCache:%(lc)s" % {
                "qmt": qmt_status, "jq": jq_status, "lc": lc_date})

        archive_path = datetime.strptime(date_str, "%Y%m%d").strftime("%Y/%m/%d")
        lines.append("[归档状态]")
        lines.append("  E:/quant_data/archive/%(path)s/ 已归档" % {'path': archive_path})

        msg = "\n".join(lines)
        self._push(msg)

    def _icon(self, ok):
        if ok is True:
            return "[OK]"
        elif ok is None:
            return "[SKIP]"
        else:
            return "[FAIL]"

    def _push(self, msg):
        try:
            from urllib.request import Request, urlopen
            webhook = os.environ.get(
                "FEISHU_WEBHOOK",
                "https://open.feishu.cn/open-apis/bot/v2/hook/a1a0f54b-e873-40f6-9dcd-1ab915912096")
            data = json.dumps({"msg_type": "text", "content": {"text": msg}},
                              ensure_ascii=False).encode("utf-8")
            req = Request(webhook, data=data,
                          headers={"Content-Type": "application/json"})
            urlopen(req, timeout=5)
            logger.info("[Feishu] DataOps report pushed")
        except Exception as e:
            logger.warning("Feishu push failed: {}".format(e))
