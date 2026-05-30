"""Async task runner — non-blocking strategy scan, backtest, optimization.

Tasks are queued and executed in background threads.
UI polls task status via get_status(task_id).

Priority levels:
  0 = status check (highest)
  1 = quote/account query
  2 = scan/signal generation
  3 = backtest
  4 = param optimization (lowest)
"""
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Callable


class Priority(IntEnum):
    STATUS = 0
    QUOTE = 1
    SCAN = 2
    BACKTEST = 3
    OPTIMIZE = 4


@dataclass
class Task:
    id: str
    name: str
    priority: Priority
    func: Callable
    args: tuple = ()
    kwargs: dict = field(default_factory=dict)
    status: str = "queued"  # queued | running | done | failed | cancelled
    progress: float = 0.0
    result: object = None
    error: str = ""
    created_at: float = field(default_factory=time.time)
    started_at: float = 0.0
    finished_at: float = 0.0


class TaskRunner:
    def __init__(self, max_workers: int = 2, max_heavy: int = 2):
        self._queue: deque[Task] = deque()
        self._tasks: dict[str, Task] = {}
        self._lock = threading.Lock()
        self._max_workers = max_workers
        self._max_heavy = max_heavy
        self._active_count = 0
        self._heavy_count = 0
        self._running = True
        self._worker = threading.Thread(target=self._loop, daemon=True)
        self._worker.start()

    def submit(self, name: str, func: Callable, priority: int = Priority.SCAN,
               *args, **kwargs) -> str:
        """Submit a task. Returns task_id for status polling."""
        tid = uuid.uuid4().hex[:8]
        task = Task(id=tid, name=name, priority=Priority(priority), func=func,
                    args=args, kwargs=kwargs)
        with self._lock:
            self._tasks[tid] = task
            self._queue.append(task)
        return tid

    def get_status(self, tid: str) -> dict | None:
        task = self._tasks.get(tid)
        if not task:
            return None
        return {
            "id": task.id, "name": task.name, "status": task.status,
            "progress": task.progress, "error": task.error,
            "elapsed": (time.time() - task.created_at),
        }

    def cancel(self, tid: str) -> bool:
        task = self._tasks.get(tid)
        if not task or task.status not in ("queued",):
            return False
        task.status = "cancelled"
        return True

    def active_count(self) -> int:
        return self._active_count

    def queue_size(self) -> int:
        return len(self._queue)

    def shutdown(self):
        self._running = False

    def _loop(self):
        while self._running:
            task = None
            with self._lock:
                if self._active_count >= self._max_workers:
                    time.sleep(0.1)
                    continue

                # Pick highest-priority task
                if self._queue:
                    self._queue = deque(sorted(self._queue, key=lambda t: t.priority))
                    task = self._queue.popleft()

                    # Heavy task limit
                    if task.priority >= Priority.BACKTEST and self._heavy_count >= self._max_heavy:
                        self._queue.appendleft(task)
                        time.sleep(0.5)
                        continue

                    task.status = "running"
                    task.started_at = time.time()
                    self._active_count += 1
                    if task.priority >= Priority.BACKTEST:
                        self._heavy_count += 1

            if task:
                try:
                    task.result = task.func(*task.args, **task.kwargs)
                    task.status = "done"
                    task.progress = 1.0
                except Exception as e:
                    task.status = "failed"
                    task.error = str(e)
                finally:
                    task.finished_at = time.time()
                    with self._lock:
                        self._active_count -= 1
                        if task.priority >= Priority.BACKTEST:
                            self._heavy_count -= 1
            else:
                time.sleep(0.2)


# Global singleton
runner = TaskRunner()
