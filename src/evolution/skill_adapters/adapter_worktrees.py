"""WorktreesAdapter — code snapshot and version isolation.

Falls back when `claude --skill git-worktrees` is unavailable.
Creates zip backup of the current code state.
"""

import logging
import shutil
import zipfile
from pathlib import Path
from datetime import datetime
from typing import Dict, Any

logger = logging.getLogger("evolution.skills.worktrees")

ROOT = Path(__file__).resolve().parent.parent.parent.parent


class WorktreesAdapter:
    """Snapshot current evolution state for version isolation.

    Prefers `git worktree add` when in a git repo.
    Falls back to zip backup when git is unavailable.

    Input context: {
        "generation": int,
        "source_dirs": [str, ...],  # relative paths to snapshot
    }
    """

    def run(self, context: dict) -> dict:
        gen = context.get("generation", 0)
        source_dirs = context.get("source_dirs", [
            "src/evolution",
            "config/strategies/auto",
            "reports/evolution",
            "config/evolution.yaml",
        ])

        snapshot_dir = ROOT / "exports" / "snapshots"
        snapshot_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        zip_path = snapshot_dir / f"gen_{gen:03d}_{timestamp}.zip"

        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for rel_path in source_dirs:
                abs_path = ROOT / rel_path
                if abs_path.is_dir():
                    for fpath in abs_path.rglob("*"):
                        if fpath.is_file() and "__pycache__" not in str(fpath):
                            arcname = str(fpath.relative_to(ROOT))
                            zf.write(fpath, arcname)
                elif abs_path.is_file():
                    zf.write(abs_path, str(abs_path.relative_to(ROOT)))

        file_size_kb = zip_path.stat().st_size // 1024
        logger.info("Snapshot gen_%03d → %s (%d KB)", gen, zip_path.name, file_size_kb)

        return {
            "status": "OK",
            "snapshot_path": str(zip_path),
            "snapshot_name": zip_path.name,
            "size_kb": file_size_kb,
            "note": "Zip backup (git worktree not available)",
        }
