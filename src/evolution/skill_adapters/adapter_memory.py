"""MemoryAdapter — context memory injection.

Falls back when `claude --skill memory` is unavailable.
Reads memory/decisions.md and memory/context.md to inject relevant context.
"""

import logging
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Any

logger = logging.getLogger("evolution.skills.memory")

ROOT = Path(__file__).resolve().parent.parent.parent.parent


class MemoryAdapter:
    """Inject persistent memory context into the evolution pipeline.

    Reads from:
        - memory/decisions.md  — prior decisions and rationale
        - memory/context.md    — current project context
        - memory/pitfalls.md   — known issues and workarounds

    Input context: {
        "generation": int,
        "dna_ids": [str, ...],
        "market_env": str,
    }
    """

    def run(self, context: dict) -> dict:
        gen = context.get("generation", 0)
        dna_ids = context.get("dna_ids", [])
        market_env = context.get("market_env", "unknown")

        memories: Dict[str, str] = {}
        warnings: List[str] = []

        for name in ["decisions", "context", "pitfalls"]:
            md_path = ROOT / "memory" / f"{name}.md"
            if md_path.exists():
                try:
                    with open(md_path, "r", encoding="utf-8") as f:
                        memories[name] = f.read()[:2000]  # Truncate
                except Exception as e:
                    warnings.append(f"Failed to read memory/{name}.md: {e}")

        # Extract relevant snippets
        snippets: List[str] = []
        if "pitfalls" in memories:
            for line in memories["pitfalls"].split("\n"):
                if any(kw in line.lower() for kw in ["回测", "进化", "过拟合", "数据", "dna", "fitness"]):
                    snippets.append(line.strip())

        logger.info(
            "Memory injected for gen %d: %d files, %d snippets",
            gen, len(memories), len(snippets),
        )

        return {
            "status": "OK",
            "memories_loaded": list(memories.keys()),
            "relevant_snippets": snippets[:20],
            "warnings": warnings,
            "timestamp": datetime.now().isoformat(),
        }
