"""SAES Skill Adapters — built-in Python fallback implementations.

Each adapter implements the run(context: dict) -> dict interface.
Called automatically when CLI and MD prompt tiers are unavailable.
"""

from .adapter_writing_plans import WritingPlansAdapter
from .adapter_executing_plans import ExecutingPlansAdapter
from .adapter_verification import VerificationAdapter
from .adapter_debugging import DebuggingAdapter
from .adapter_code_review import CodeReviewAdapter
from .adapter_spreadsheets import SpreadsheetsAdapter
from .adapter_worktrees import WorktreesAdapter
from .adapter_memory import MemoryAdapter

BUILTIN_ADAPTERS = {
    "writing-plans": WritingPlansAdapter(),
    "executing-plans": ExecutingPlansAdapter(),
    "verification-before-completion": VerificationAdapter(),
    "systematic-debugging": DebuggingAdapter(),
    "code-review": CodeReviewAdapter(),
    "spreadsheets": SpreadsheetsAdapter(),
    "git-worktrees": WorktreesAdapter(),
    "memory": MemoryAdapter(),
}
