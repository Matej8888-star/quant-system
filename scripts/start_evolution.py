#!/usr/bin/env python3
"""SAES Launch Script — audit → gene correction → evolution.

Usage:
  python scripts/start_evolution.py              # Full pipeline
  python scripts/start_evolution.py --audit-only  # Phase 1 only
  python scripts/start_evolution.py --evolve-only # Phase 3 only (skip audit)

Pipeline:
  1. Check audit report exists → if not, run AuditEngine (Phase 1)
  2. Verify gene_library_v2.py reflects audit (Phase 2)
  3. Launch EvolutionEngine with v2 gene library (Phase 3)
"""

import sys, os, logging, json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

logger = logging.getLogger("saes.launcher")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

# ── Feishu push helper ──
def _push_to_feishu(title: str, content: str, color: str = "blue"):
    """Push a card message to Feishu webhook."""
    try:
        import requests
        webhook = os.getenv("FEISHU_WEBHOOK",
            "https://open.feishu.cn/open-apis/bot/v2/hook/a1a0f54b-e873-40f6-9dcd-1ab915912096")
        card = {
            "msg_type": "interactive",
            "card": {
                "header": {"title": {"tag": "plain_text", "content": title}, "template": color},
                "elements": [
                    {"tag": "div", "text": {"tag": "lark_md", "content": content}},
                    {"tag": "hr"},
                    {"tag": "note", "elements": [{"tag": "plain_text", "content": f"SAES 进化引擎 · {__import__('datetime').datetime.now():%m-%d %H:%M}"}]},
                ],
            },
        }
        resp = requests.post(webhook, json=card, timeout=10)
        return resp.status_code == 200
    except Exception as e:
        logger.warning("Feishu push failed: %s", e)
        return False


def _push_gen_report_to_feishu(report):
    """Push a compact generation summary card to Feishu."""
    try:
        # Determine pass/fail emoji for each metric
        def status_icon(val, target, is_dd=False):
            ok = val < target if is_dd else val >= target
            return "✅" if ok else "❌"

        wr_icon = status_icon(report.best_win_rate, 55)
        sr_icon = status_icon(report.best_sharpe, 0.5)
        dd_icon = status_icon(report.best_max_dd, 15, is_dd=True)
        tr_icon = status_icon(report.best_trades, 20)

        passed = sum(1 for icon in [wr_icon, sr_icon, dd_icon, tr_icon] if "✅" in icon)
        color = "green" if passed >= 4 else ("yellow" if passed >= 2 else "red")

        content = (
            f"📊 **Generation {report.generation}** | 种群 {report.population_size} DNA\n\n"
            f"{wr_icon} 胜率: **{report.best_win_rate:.1f}%** (≥55%)\n"
            f"{sr_icon} 夏普: **{report.best_sharpe:.2f}** (≥0.5)\n"
            f"{dd_icon} 最大回撤: **{report.best_max_dd:.1f}%** (<15%)\n"
            f"{tr_icon} 交易数: **{report.best_trades}** (≥20)\n\n"
            f"🏆 综合评分: **{report.best_rank_score:.4f}**\n"
            f"📈 胜率变化: **{report.win_rate_improvement:+.1f}pp**\n"
            f"🎯 达标: **{report.qualified_count}/{report.population_size}** DNA\n"
        )

        if report.recommendations:
            content += f"\n💡 **建议**: {report.recommendations[0][:80]}"

        title = f"🧬 SAES Gen {report.generation} — {passed}/4 {'🎉' if passed >= 4 else '⏳'}"
        _push_to_feishu(title, content, color)
    except Exception as e:
        logger.warning("Feishu report push failed: %s", e)


def check_audit_complete() -> bool:
    """Check if Phase 1 audit report exists."""
    audit_json = ROOT / "reports" / "audit_defect_2026h1.json"
    return audit_json.exists()


def run_audit():
    """Run Phase 1: Audit Engine."""
    logger.info("=" * 50)
    logger.info("Phase 1: Running Audit Engine")
    logger.info("=" * 50)

    from src.evolution.audit_engine import AuditEngine
    engine = AuditEngine()
    result = engine.run_and_save(n_stocks=200)

    findings = len(result.get("findings", []))
    recommendations = len(result.get("recommendations", []))
    logger.info("Audit complete: %d findings, %d recommendations", findings, recommendations)

    if recommendations < 5:
        logger.warning("Only %d recommendations — expected >= 5", recommendations)

    return result


def verify_gene_library_v2():
    """Verify gene_library_v2.py exists and differs from v1."""
    v2_path = ROOT / "src" / "evolution" / "gene_library_v2.py"
    if not v2_path.exists():
        logger.error("gene_library_v2.py not found!")
        return False

    from src.evolution.gene_library import GeneLibrary
    from src.evolution.gene_library_v2 import GeneLibraryV2

    v1_genes = GeneLibrary.all_genes()
    v2_genes = GeneLibraryV2.all_genes()

    differences = []
    for key in set(list(v1_genes.keys()) + list(v2_genes.keys())):
        if key not in v2_genes:
            differences.append(f"REMOVED: {key}")
        elif key not in v1_genes:
            differences.append(f"ADDED: {key}")
        else:
            v1_def = v1_genes[key]
            v2_def = v2_genes[key]
            if v1_def.get("min") != v2_def.get("min") or v1_def.get("max") != v2_def.get("max"):
                differences.append(
                    f"RANGE: {key} [{v1_def.get('min')}-{v1_def.get('max')}] "
                    f"→ [{v2_def.get('min')}-{v2_def.get('max')}]"
                )
            if v1_def.get("default") != v2_def.get("default"):
                differences.append(
                    f"DEFAULT: {key} {v1_def.get('default')} → {v2_def.get('default')}"
                )

    logger.info("Gene library differences (v1 → v2):")
    for d in differences:
        logger.info("  %s", d)

    logger.info("Total differences: %d", len(differences))
    return len(differences) > 0


def run_evolution():
    """Run Phase 3: Evolution with v2 gene library."""
    logger.info("=" * 50)
    logger.info("Phase 3: Starting Evolution Engine (v2 gene library)")
    logger.info("=" * 50)

    from src.evolution.evolution_engine import EvolutionEngine

    engine = EvolutionEngine(str(ROOT / "config" / "evolution.yaml"))

    if not check_audit_complete():
        logger.error("Audit report not found! Run Phase 1 first.")
        return None

    # Load existing population or init from gene library v2
    engine.load_population()
    engine.save_population()

    logger.info("Population loaded/initialized: %d DNAs (gene_library_v2)", len(engine.population))
    logger.info("Top DNA IDs: %s", [d.dna_id for d in engine.population[:3]])

    # ── Evolution Loop ──
    logger.info("Entering evolution loop...")
    reports_dir = ROOT / "reports" / "evolution"
    reports_dir.mkdir(parents=True, exist_ok=True)

    while not engine.check_termination():
        try:
            passed, report = engine.run_generation()
            engine.save_population()

            # Save generation report
            md = report.to_markdown()
            report_path = reports_dir / f"gen_{report.generation:03d}.md"
            report_path.write_text(md, encoding="utf-8")
            logger.info("Report saved: %s", report_path)

            # Push summary to Feishu
            _push_gen_report_to_feishu(report)

            status = engine.status()
            logger.info("Gen %d: %d passed | best_rank=%.4f | qualified=%d/%d | wr=%.1f%%",
                        status["generation"], len(passed),
                        status.get("best_rank", 0),
                        status["qualified_count"], status["target_count"],
                        report.best_win_rate)

            if len(passed) > 0:
                for dna in passed[:3]:
                    logger.info("  PASS: %s", dna)

            # Adaptive: if report suggests gene adjustments, bias future mutation
            if report.adjusted_genes:
                logger.info("  Adaptive adjustments: %d genes biased", len(report.adjusted_genes))

        except KeyboardInterrupt:
            logger.info("Evolution interrupted by user")
            break
        except Exception as e:
            logger.error("Generation failed: %s", e, exc_info=True)
            engine.generation += 1
            if engine.generation >= engine.cfg.get("evolution", {}).get("auto_stop", {}).get("max_generations", 100):
                break

    # ── Final Report ──
    qualified = engine.get_qualified()
    logger.info("=" * 50)
    logger.info("Evolution complete: %d qualified strategies", len(qualified))
    for dna in qualified[:10]:
        logger.info("  %s", dna)

    if len(qualified) >= (engine.cfg.get("evolution", {}).get("auto_stop", {}).get("target_qualified", 5) or
                          engine.cfg.get("evolution", {}).get("target_count", 5)):
        logger.info("TARGET REACHED — strategies ready for paper trading")

    return engine


def main():
    import argparse
    parser = argparse.ArgumentParser(description="SAES Launch Script")
    parser.add_argument("--audit-only", action="store_true", help="Run only Phase 1 audit")
    parser.add_argument("--evolve-only", action="store_true", help="Skip audit, run evolution only")
    args = parser.parse_args()

    if args.audit_only:
        run_audit()
        return

    if args.evolve_only:
        if not check_audit_complete():
            logger.error("Audit report missing — run --audit-only first")
            return
        run_evolution()
        return

    # Full pipeline
    logger.info("SAES Full Pipeline: Audit → Gene Correction → Evolution")

    # Phase 1: Audit
    if not check_audit_complete():
        logger.info("Audit report not found — running Phase 1")
        run_audit()
    else:
        logger.info("Audit report found — skipping Phase 1")

    # Phase 2: Verify gene_library_v2
    logger.info("Phase 2: Verifying gene_library_v2")
    if not verify_gene_library_v2():
        logger.error("Gene library v2 verification failed")
        return

    # Phase 3: Evolution
    run_evolution()

    logger.info("SAES pipeline complete. Check config/evolution.yaml → set enabled=true to auto-run.")


if __name__ == "__main__":
    main()
