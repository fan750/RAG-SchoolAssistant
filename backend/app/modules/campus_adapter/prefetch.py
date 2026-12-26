"""Background browserless prefetch warmup engine for Tongji campus adapter SWR caches.

Warms the public calendar on startup and every 180s. Explicit full warmups run
using a bounded thread pool (`max_workers=4`), strictly skipping execution under
pytest (`PYTEST_CURRENT_TEST`) or when `subprocess.run` is monkeypatched.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial

from app.modules.campus_adapter.deep_queries import (
    explore_courses,
    fetch_rooms_info,
    fetch_shuttle_info,
    fetch_sports_info,
)
from app.modules.campus_adapter.runner import (
    TongjiCliRunner,
    get_runner,
    is_live_subprocess,
)
from app.modules.campus_adapter.service import get_campus_overview

logger = logging.getLogger(__name__)

DEFAULT_PREFETCH_INTERVAL_SECONDS: float = 180.0
DEFAULT_PREFETCH_MAX_WORKERS: int = 4
TOP_COURSE_QUERIES: tuple[str, ...] = ("数据结构", "高等数学", "人工智能", "")


class CampusPrefetchEngine:
    """Idempotent daemon warmup engine populating runner & query SWR caches."""

    def __init__(
        self,
        *,
        interval_seconds: float = DEFAULT_PREFETCH_INTERVAL_SECONDS,
        max_workers: int = DEFAULT_PREFETCH_MAX_WORKERS,
        runner_provider: Callable[[], TongjiCliRunner] = get_runner,
        top_course_queries: tuple[str, ...] = TOP_COURSE_QUERIES,
    ) -> None:
        self._interval_seconds = max(1.0, interval_seconds)
        self._max_workers = max(1, min(8, max_workers))
        self._runner_provider = runner_provider
        self._top_course_queries = top_course_queries
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_warmup_at: float | None = None
        self._warmup_runs: int = 0

    @property
    def is_running(self) -> bool:
        with self._lock:
            return (
                self._thread is not None
                and self._thread.is_alive()
                and not self._stop_event.is_set()
            )

    @property
    def last_warmup_at(self) -> float | None:
        with self._lock:
            return self._last_warmup_at

    @property
    def warmup_runs(self) -> int:
        with self._lock:
            return self._warmup_runs

    def _should_skip_auto_warmup(self) -> bool:
        return "PYTEST_CURRENT_TEST" in os.environ or not is_live_subprocess()

    def start_background_warmup(self) -> bool:
        """Start the idempotent daemon warmup loop; returns False when auto-skipped."""
        if self._should_skip_auto_warmup():
            return False

        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return True
            self._stop_event.clear()
            thread = threading.Thread(
                target=self._run_loop,
                name="campus-prefetch-engine",
                daemon=True,
            )
            self._thread = thread
            thread.start()
            return True

    def stop_background_warmup(self, *, join_timeout: float = 2.0) -> None:
        """Stop the background warmup loop idempotently and wait briefly for exit."""
        with self._lock:
            self._stop_event.set()
            thread = self._thread
            self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=join_timeout)

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.warm_once()
            except Exception:
                logger.warning("campus prefetch cycle raised unexpectedly", exc_info=True)
            if self._stop_event.wait(timeout=self._interval_seconds):
                break

    def _build_tasks(self, cli: TongjiCliRunner) -> list[tuple[str, Callable[[], object]]]:
        tasks: list[tuple[str, Callable[[], object]]] = [
            ("calendar_week", lambda: cli.run(["calendar", "week"])),
            ("campus_overview", lambda: get_campus_overview(runner=cli)),
            ("shuttle_info", lambda: fetch_shuttle_info(runner=cli)),
            ("sports_info", lambda: fetch_sports_info(runner=cli)),
            ("rooms_info", lambda: fetch_rooms_info(runner=cli)),
            ("library_hours_siping", lambda: cli.run(["library", "hours", "四平"])),
            ("library_hours_jiading", lambda: cli.run(["library", "hours", "嘉定"])),
            ("yourtj_hot_topics", lambda: cli.run(["yourtj", "topics", "--sort", "hot"])),
        ]
        for query in self._top_course_queries:
            cleaned = query.strip()
            if cleaned:
                tasks.append(
                    (
                        f"explore_courses:{cleaned}",
                        partial(explore_courses, cli, query=cleaned),
                    )
                )
            else:
                tasks.append(
                    (
                        "explore_courses:default",
                        partial(cli.run, ["yourtj", "courses", "--sort", "rating", "--size", "12"]),
                    )
                )
        return tasks

    def warm_once(self, *, force: bool = False) -> dict[str, str]:
        """Run one bounded concurrent warmup cycle across public campus caches."""
        if not force and self._should_skip_auto_warmup():
            return {}

        cli = self._runner_provider()
        if not force and not cli.is_installed():
            return {}

        # The active board already schedules YourTJ. Unopened tools must not start
        # browsers or compete with the user's login during application startup.
        tasks = (
            self._build_tasks(cli)
            if force
            else [("calendar_week", lambda: cli.run(["calendar", "week"]))]
        )
        outcomes: dict[str, str] = {}

        def _execute(name: str, fn: Callable[[], object]) -> tuple[str, str]:
            if self._stop_event.is_set():
                return name, "skipped"
            try:
                res = fn()
                status = getattr(res, "status", "ok")
                return name, str(status)
            except Exception:
                logger.debug("campus prefetch task=%s failed", name, exc_info=True)
                return name, "error"

        with ThreadPoolExecutor(
            max_workers=self._max_workers,
            thread_name_prefix="campus-prefetch",
        ) as pool:
            futures = [pool.submit(_execute, name, fn) for name, fn in tasks]
            for fut in futures:
                try:
                    task_name, task_status = fut.result()
                    outcomes[task_name] = task_status
                except Exception:
                    logger.debug("campus prefetch future failed", exc_info=True)

        with self._lock:
            self._last_warmup_at = time.monotonic()
            self._warmup_runs += 1

        return outcomes


_DEFAULT_PREFETCH_ENGINE = CampusPrefetchEngine()


def get_prefetch_engine() -> CampusPrefetchEngine:
    """Return the module-level CampusPrefetchEngine singleton."""
    return _DEFAULT_PREFETCH_ENGINE


def start_background_warmup() -> bool:
    """Start the default background campus prefetch warmup daemon."""
    return _DEFAULT_PREFETCH_ENGINE.start_background_warmup()


def stop_background_warmup() -> None:
    """Stop the default background campus prefetch warmup daemon."""
    _DEFAULT_PREFETCH_ENGINE.stop_background_warmup()
