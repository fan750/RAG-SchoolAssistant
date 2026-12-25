#!/usr/bin/env python3
"""End-to-end 100x acceleration benchmark harness for Tongji Campus HUD API.

Follows `benchmark-checklist` rigorously using Python 3.12 standard library only:
- Captures host load average and CPU count before timing.
- Authenticates separate student and admin sessions (Mock OAuth callback with
  graceful fallback to POST /api/v1/auth/login if configured).
- Creates a temporary conversation, performs a warm-up pass, executes `--runs`
  repeated measurements across all 9 target endpoints plus SSE TTFB & stream
  completion, verifies real work happened on every run, and deletes the
  temporary conversation in a `finally` block.
- Outputs a Markdown summary table and optional JSON report; exits non-zero if
  any run fails (`errors > 0`).
"""

from __future__ import annotations

import argparse
import datetime as dt
import http.cookiejar
import json
import math
import os
import platform
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

LIBRARY_QUESTION = "同济大学图书馆开放时间是几点？"
LECTURE_BR09_QUESTION = "周五下午的高等讲堂学术讲座几点开始？地点定了吗？"
COURSES_EXPLORE_QUERY = (
    "/api/v1/campus-services/courses/explore?q=%E6%95%B0%E6%8D%AE%E7%BB%93%E6%9E%84"
)

# Forbidden BR-09 pending venue strings for the seeded Friday lecture (v1 old & v2 pending).
FORBIDDEN_LECTURE_LOCATIONS: tuple[str, ...] = (
    "嘉定校区济事楼 417",
    "济事楼 417",
    "四平路校区衷和楼报告厅",
    "衷和楼报告厅",
)

VALID_CAMPUS_STATUSES: frozenset[str] = frozenset(
    {"ok", "partial", "unverified", "login_required", "unavailable"}
)

DEFAULT_STUDENT_CODE = "mock:bench-student:基准测试学生:user"
DEFAULT_ADMIN_CODE = "mock:bench-admin:基准测试管理员:user,organizer,kb_admin"

# Recorded e82fe01 baseline latencies (milliseconds).
BASELINES_MS: dict[str, float] = {
    "campus_overview": 4021.20,
    "campus_shuttle": 18022.87,
    "campus_sports": 8371.07,
    "courses_explore": 1791.89,
    "hud_snapshot": 3213.86,
    "hud_statistics": 8.39,
    "turn_library_json": 22000.10,
    "turn_library_sse_ttfb": 22000.10,
    "turn_library_sse_total": 22000.10,
    "turn_lecture_br09_json": 2203.95,
    "admin_eval_runs_3mode": 778.07,
}


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Return 3xx responses directly after HTTPCookieProcessor captures Set-Cookie."""

    def http_error_301(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
    ) -> Any:
        return fp

    http_error_302 = http_error_301
    http_error_303 = http_error_301
    http_error_307 = http_error_301
    http_error_308 = http_error_301


@dataclass(slots=True)
class HttpJsonResponse:
    status: int
    elapsed_ms: float
    headers: dict[str, str]
    body_text: str
    payload: Any


@dataclass(slots=True)
class SseTurnResult:
    status: int
    content_type: str
    ttfb_ms: float | None
    total_ms: float
    events: list[tuple[str, Any]]
    completed_payload: dict[str, Any] | None
    error_payload: dict[str, Any] | None


@dataclass(slots=True)
class RunCheckOutcome:
    ok: bool
    elapsed_ms: float
    work_note: str
    error: str | None = None


@dataclass(slots=True)
class BenchmarkMetric:
    id: str
    label: str
    method: str
    path: str
    baseline_ms: float
    warmup_ms: float | None = None
    samples_ms: list[float] = field(default_factory=list)
    errors: int = 0
    error_details: list[str] = field(default_factory=list)
    work_notes: list[str] = field(default_factory=list)
    primary: bool = True

    def record(self, outcome: RunCheckOutcome) -> None:
        if outcome.ok:
            self.samples_ms.append(round(outcome.elapsed_ms, 2))
            self.work_notes.append(outcome.work_note)
        else:
            self.errors += 1
            if outcome.error and len(self.error_details) < 10:
                self.error_details.append(outcome.error)

    def to_dict(self) -> dict[str, Any]:
        samples = self.samples_ms
        median_ms = round(statistics.median(samples), 2) if samples else None
        min_ms = round(min(samples), 2) if samples else None
        max_ms = round(max(samples), 2) if samples else None
        p95_ms = _compute_p95(samples) if samples else None
        speedup_x = (
            round(self.baseline_ms / median_ms, 2)
            if (median_ms is not None and median_ms > 0)
            else None
        )
        note_counts = Counter(self.work_notes)
        verified_summary = (
            "; ".join(f"{note} (x{count})" for note, count in note_counts.most_common(3))
            if note_counts
            else "no passing runs"
        )
        return {
            "id": self.id,
            "label": self.label,
            "method": self.method,
            "path": self.path,
            "primary": self.primary,
            "runs": len(samples) + self.errors,
            "passed_runs": len(samples),
            "warmup_ms": round(self.warmup_ms, 2) if self.warmup_ms is not None else None,
            "samples_ms": samples,
            "median_ms": median_ms,
            "min_ms": min_ms,
            "max_ms": max_ms,
            "p95_ms": p95_ms,
            "baseline_ms": self.baseline_ms,
            "speedup_x": speedup_x,
            "errors": self.errors,
            "error_details": self.error_details,
            "verified_work": {
                "all_runs_verified": self.errors == 0 and len(samples) > 0,
                "passed_runs": len(samples),
                "total_runs": len(samples) + self.errors,
                "summary": verified_summary,
            },
        }


def _compute_p95(values: list[float]) -> float:
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))
    return round(ordered[idx], 2)


class BenchHttpClient:
    """Minimal stdlib HTTP client with isolated cookie jar and streaming SSE support."""

    def __init__(self, base_url: str, timeout: float) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.cookie_jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cookie_jar),
            _NoRedirectHandler(),
        )

    def request_json(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> HttpJsonResponse:
        url = f"{self.base_url}{path}"
        req_headers: dict[str, str] = {"Accept": "application/json"}
        if headers:
            req_headers.update(headers)
        raw_data: bytes | None = None
        if body is not None:
            raw_data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")

        req = urllib.request.Request(url, data=raw_data, headers=req_headers, method=method)
        t0 = time.perf_counter()
        try:
            with self.opener.open(req, timeout=self.timeout) as resp:
                raw_bytes = resp.read()
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                status = int(resp.status)
                resp_headers = {k.lower(): v for k, v in resp.headers.items()}
        except urllib.error.HTTPError as exc:
            raw_bytes = exc.read()
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            status = int(exc.code)
            resp_headers = {k.lower(): v for k, v in exc.headers.items()}

        body_text = raw_bytes.decode("utf-8", errors="replace")
        parsed: Any = None
        if body_text.strip():
            try:
                parsed = json.loads(body_text)
            except json.JSONDecodeError:
                parsed = None
        return HttpJsonResponse(
            status=status,
            elapsed_ms=elapsed_ms,
            headers=resp_headers,
            body_text=body_text,
            payload=parsed,
        )

    def stream_sse_turn(self, path: str, body: dict[str, Any]) -> SseTurnResult:
        """POST an SSE turn and measure live TTFB to `turn.started` plus full completion."""
        url = f"{self.base_url}{path}"
        raw_data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=raw_data,
            headers={
                "Accept": "text/event-stream",
                "Content-Type": "application/json",
                "Cache-Control": "no-cache",
            },
            method="POST",
        )
        t0 = time.perf_counter()
        events: list[tuple[str, Any]] = []
        ttfb_ms: float | None = None
        completed_payload: dict[str, Any] | None = None
        error_payload: dict[str, Any] | None = None

        try:
            with self.opener.open(req, timeout=self.timeout) as resp:
                status = int(resp.status)
                content_type = str(resp.headers.get("Content-Type", ""))
                current_event = "message"
                data_lines: list[str] = []

                while True:
                    raw_line = resp.readline()
                    if not raw_line:
                        break
                    line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
                    if line == "":
                        if data_lines:
                            raw_payload = "\n".join(data_lines)
                            try:
                                parsed_ev: Any = json.loads(raw_payload)
                            except json.JSONDecodeError:
                                parsed_ev = raw_payload
                            events.append((current_event, parsed_ev))
                            now_ms = (time.perf_counter() - t0) * 1000.0
                            if current_event == "turn.started" and ttfb_ms is None:
                                ttfb_ms = now_ms
                            elif current_event == "turn.completed" and isinstance(parsed_ev, dict):
                                completed_payload = parsed_ev
                            elif current_event == "turn.error" and isinstance(parsed_ev, dict):
                                error_payload = parsed_ev
                        current_event = "message"
                        data_lines = []
                        continue

                    if line.startswith(":"):
                        continue
                    if line.startswith("event:"):
                        current_event = line[6:].strip()
                    elif line.startswith("data:"):
                        data_lines.append(line[5:].lstrip(" "))

                if data_lines:
                    raw_payload = "\n".join(data_lines)
                    try:
                        parsed_ev = json.loads(raw_payload)
                    except json.JSONDecodeError:
                        parsed_ev = raw_payload
                    events.append((current_event, parsed_ev))
                    now_ms = (time.perf_counter() - t0) * 1000.0
                    if current_event == "turn.started" and ttfb_ms is None:
                        ttfb_ms = now_ms
                    elif current_event == "turn.completed" and isinstance(parsed_ev, dict):
                        completed_payload = parsed_ev
                    elif current_event == "turn.error" and isinstance(parsed_ev, dict):
                        error_payload = parsed_ev

                total_ms = (time.perf_counter() - t0) * 1000.0
        except urllib.error.HTTPError as exc:
            body_text = exc.read().decode("utf-8", errors="replace")
            total_ms = (time.perf_counter() - t0) * 1000.0
            return SseTurnResult(
                status=int(exc.code),
                content_type=str(exc.headers.get("Content-Type", "")),
                ttfb_ms=None,
                total_ms=total_ms,
                events=[],
                completed_payload=None,
                error_payload={"http_error": body_text[:300]},
            )

        return SseTurnResult(
            status=status,
            content_type=content_type,
            ttfb_ms=ttfb_ms,
            total_ms=total_ms,
            events=events,
            completed_payload=completed_payload,
            error_payload=error_payload,
        )


def authenticate_client(
    client: BenchHttpClient,
    *,
    role_label: str,
    mock_code: str,
    required_role: str,
    fallback_username: str,
    fallback_password: str,
) -> dict[str, Any]:
    """Authenticate via Mock OAuth callback with graceful fallback to POST /api/v1/auth/login."""
    callback_path = f"/api/v1/auth/callback?{urllib.parse.urlencode({'code': mock_code})}"
    cb_resp = client.request_json("GET", callback_path)
    if cb_resp.status not in (200, 302):
        # Graceful fallback if a deployment exposes credential POST /api/v1/auth/login
        login_resp = client.request_json(
            "POST",
            "/api/v1/auth/login",
            body={"username": fallback_username, "password": fallback_password},
        )
        if login_resp.status not in (200, 201, 204, 302):
            raise RuntimeError(
                f"{role_label} auth failed: callback HTTP {cb_resp.status} "
                f"({cb_resp.body_text[:160]}), POST /api/v1/auth/login HTTP {login_resp.status}"
            )

    me_resp = client.request_json("GET", "/api/v1/auth/me")
    if me_resp.status != 200 or not isinstance(me_resp.payload, dict):
        raise RuntimeError(
            f"{role_label} session verification failed at /api/v1/auth/me: "
            f"HTTP {me_resp.status} {me_resp.body_text[:160]}"
        )
    roles = me_resp.payload.get("roles")
    if not isinstance(roles, list) or required_role not in roles:
        raise RuntimeError(
            f"{role_label} missing required role {required_role!r}; got roles={roles!r}"
        )
    return me_resp.payload


def _validate_campus_envelope(
    resp: HttpJsonResponse,
    *,
    required_data_keys: tuple[str, ...],
    strict_upstream: bool,
) -> tuple[bool, str | None, dict[str, Any]]:
    if resp.status != 200:
        return False, f"expected HTTP 200, got {resp.status}: {resp.body_text[:180]}", {}
    if not isinstance(resp.payload, dict):
        return False, "response body is not a JSON object", {}
    status = resp.payload.get("status")
    if not isinstance(status, str) or status not in VALID_CAMPUS_STATUSES:
        return False, f"invalid CampusServiceEnvelope status={status!r}", {}
    if not isinstance(resp.payload.get("fetched_at"), str) or not resp.payload["fetched_at"]:
        return False, "missing fetched_at in CampusServiceEnvelope", {}
    if (
        not isinstance(resp.payload.get("official_portal_url"), str)
        or not resp.payload["official_portal_url"]
    ):
        return False, "missing official_portal_url in CampusServiceEnvelope", {}
    data = resp.payload.get("data")
    if not isinstance(data, dict):
        return False, f"expected dict data in CampusServiceEnvelope, got {type(data).__name__}", {}
    missing = [k for k in required_data_keys if k not in data]
    if missing:
        return False, f"missing data keys {missing}", {}
    if status == "unavailable":
        notice = resp.payload.get("notice")
        if strict_upstream:
            return False, f"upstream unavailable (--strict-upstream): {notice}", data
        if not isinstance(notice, str) or not notice.strip():
            return False, "status=unavailable without graceful notice", data
    return True, None, data


def check_campus_overview(client: BenchHttpClient, strict_upstream: bool) -> RunCheckOutcome:
    resp = client.request_json("GET", "/api/v1/campus-services/overview")
    ok, err, data = _validate_campus_envelope(
        resp,
        required_data_keys=(
            "calendar_week",
            "library_hours_siping",
            "library_hours_jiading",
            "clinic_guide",
            "shuttle_hint",
        ),
        strict_upstream=strict_upstream,
    )
    if not ok:
        return RunCheckOutcome(False, resp.elapsed_ms, "", err)
    if not isinstance(data.get("shuttle_hint"), dict) or not data["shuttle_hint"]:
        return RunCheckOutcome(False, resp.elapsed_ms, "", "empty shuttle_hint in overview")
    populated = sum(1 for k, v in data.items() if v is not None)
    env_status = str(resp.payload["status"])
    return RunCheckOutcome(
        True,
        resp.elapsed_ms,
        f"200 status={env_status} fields={populated}/{len(data)}",
    )


def check_campus_shuttle(client: BenchHttpClient, strict_upstream: bool) -> RunCheckOutcome:
    resp = client.request_json("GET", "/api/v1/campus-services/life/shuttle")
    ok, err, data = _validate_campus_envelope(
        resp,
        required_data_keys=("next_buses", "shuttle_lines"),
        strict_upstream=strict_upstream,
    )
    if not ok:
        return RunCheckOutcome(False, resp.elapsed_ms, "", err)
    shuttle_lines = data.get("shuttle_lines")
    next_buses = data.get("next_buses")
    if not isinstance(shuttle_lines, list) or not isinstance(next_buses, list):
        return RunCheckOutcome(False, resp.elapsed_ms, "", "shuttle_lines/next_buses must be lists")
    env_status = str(resp.payload["status"])
    if env_status in ("ok", "partial") and (len(shuttle_lines) + len(next_buses)) == 0:
        return RunCheckOutcome(False, resp.elapsed_ms, "", "ok/partial shuttle with 0 routes")
    return RunCheckOutcome(
        True,
        resp.elapsed_ms,
        f"200 status={env_status} lines={len(shuttle_lines)} next={len(next_buses)}",
    )


def check_campus_sports(client: BenchHttpClient, strict_upstream: bool) -> RunCheckOutcome:
    resp = client.request_json("GET", "/api/v1/campus-services/life/sports")
    ok, err, data = _validate_campus_envelope(
        resp,
        required_data_keys=("semester_label", "venues"),
        strict_upstream=strict_upstream,
    )
    if not ok:
        return RunCheckOutcome(False, resp.elapsed_ms, "", err)
    venues = data.get("venues")
    sem = data.get("semester_label")
    if not isinstance(venues, list) or not isinstance(sem, str) or not sem.strip():
        return RunCheckOutcome(False, resp.elapsed_ms, "", "invalid sports semester_label/venues")
    env_status = str(resp.payload["status"])
    if env_status == "ok" and len(venues) == 0:
        return RunCheckOutcome(False, resp.elapsed_ms, "", "sports status=ok with 0 venues")
    return RunCheckOutcome(
        True,
        resp.elapsed_ms,
        f"200 status={env_status} venues={len(venues)}",
    )


def check_courses_explore(client: BenchHttpClient, strict_upstream: bool) -> RunCheckOutcome:
    resp = client.request_json("GET", COURSES_EXPLORE_QUERY)
    ok, err, data = _validate_campus_envelope(
        resp,
        required_data_keys=("query", "courses", "pk_sections"),
        strict_upstream=strict_upstream,
    )
    if not ok:
        return RunCheckOutcome(False, resp.elapsed_ms, "", err)
    if data.get("query") != "数据结构":
        return RunCheckOutcome(
            False, resp.elapsed_ms, "", f"unexpected query echo {data.get('query')!r}"
        )
    courses = data.get("courses")
    pk_sections = data.get("pk_sections")
    if not isinstance(courses, list) or not isinstance(pk_sections, list):
        return RunCheckOutcome(False, resp.elapsed_ms, "", "courses/pk_sections must be lists")
    env_status = str(resp.payload["status"])
    if env_status in ("ok", "partial") and (len(courses) + len(pk_sections)) == 0:
        return RunCheckOutcome(
            False, resp.elapsed_ms, "", "courses/explore ok/partial with 0 items"
        )
    return RunCheckOutcome(
        True,
        resp.elapsed_ms,
        f"200 status={env_status} courses={len(courses)} pk={len(pk_sections)}",
    )


def check_hud_snapshot(client: BenchHttpClient) -> RunCheckOutcome:
    resp = client.request_json("GET", "/api/v1/hud/snapshot")
    if resp.status != 200 or not isinstance(resp.payload, dict):
        return RunCheckOutcome(False, resp.elapsed_ms, "", f"HTTP {resp.status}")
    payload = resp.payload
    if payload.get("app_authenticated") is not True:
        return RunCheckOutcome(False, resp.elapsed_ms, "", "hud/snapshot app_authenticated != True")
    rings = payload.get("vital_rings")
    pulse = payload.get("pulse_items")
    sem = payload.get("semester_week")
    if not isinstance(rings, list) or len(rings) != 5:
        ring_count = len(rings) if isinstance(rings, list) else None
        return RunCheckOutcome(
            False, resp.elapsed_ms, "", f"expected 5 vital_rings, got {ring_count}"
        )
    if not isinstance(sem, dict) or not str(sem.get("label", "")).strip():
        return RunCheckOutcome(False, resp.elapsed_ms, "", "missing semester_week.label")
    if not isinstance(pulse, list) or len(pulse) == 0:
        return RunCheckOutcome(False, resp.elapsed_ms, "", "empty pulse_items")
    return RunCheckOutcome(
        True,
        resp.elapsed_ms,
        f"200 auth=true rings=5 pulse={len(pulse)}",
    )


def check_hud_statistics(client: BenchHttpClient) -> RunCheckOutcome:
    resp = client.request_json("GET", "/api/v1/hud/statistics?range=semester")
    if resp.status != 200 or not isinstance(resp.payload, dict):
        return RunCheckOutcome(False, resp.elapsed_ms, "", f"HTTP {resp.status}")
    payload = resp.payload
    if payload.get("range") != "semester":
        return RunCheckOutcome(
            False, resp.elapsed_ms, "", f"unexpected range={payload.get('range')!r}"
        )
    kpis = payload.get("kpis")
    cells = payload.get("heatmap_cells")
    eval_cmp = payload.get("eval_comparison")
    shares = payload.get("source_share")
    if not isinstance(kpis, list) or len(kpis) != 5:
        return RunCheckOutcome(False, resp.elapsed_ms, "", "expected 5 KPI cards")
    if not isinstance(cells, list) or len(cells) != 126:
        cell_count = len(cells) if isinstance(cells, list) else None
        return RunCheckOutcome(
            False,
            resp.elapsed_ms,
            "",
            f"expected 126 heatmap cells (18x7), got {cell_count}",
        )
    modes = eval_cmp.get("modes") if isinstance(eval_cmp, dict) else None
    if not isinstance(modes, list) or len(modes) != 3:
        return RunCheckOutcome(False, resp.elapsed_ms, "", "expected 3 eval_comparison modes")
    if not isinstance(shares, list) or len(shares) == 0:
        return RunCheckOutcome(False, resp.elapsed_ms, "", "empty source_share")
    return RunCheckOutcome(
        True,
        resp.elapsed_ms,
        f"200 kpis=5 heatmap=126 eval_modes=3 shares={len(shares)}",
    )


def _validate_library_turn_payload(payload: Any) -> tuple[bool, str | None, str]:
    if not isinstance(payload, dict):
        return False, "turn response is not a JSON object", ""
    result_type = payload.get("result_type")
    if result_type != "complete":
        return False, f"expected result_type='complete', got {result_type!r}", ""
    facts = payload.get("confirmed_facts")
    citations = payload.get("citations")
    if not isinstance(facts, list) or len(facts) == 0:
        return False, "empty confirmed_facts for library query", ""
    if not isinstance(citations, list) or len(citations) == 0:
        return False, "empty citations for library query", ""
    combined = json.dumps(payload, ensure_ascii=False)
    if not any(tok in combined for tok in ("08:00", "22:30", "图书馆")):
        return False, "library answer missing expected grounded hours/entity text", ""
    return True, None, f"complete facts={len(facts)} citations={len(citations)}"


def check_library_turn_json(client: BenchHttpClient, conversation_id: str) -> RunCheckOutcome:
    resp = client.request_json(
        "POST",
        f"/api/v1/conversations/{conversation_id}/turns",
        body={
            "question": LIBRARY_QUESTION,
            "stream": False,
            "use_tongji_cli": True,
        },
    )
    if resp.status != 200:
        return RunCheckOutcome(
            False, resp.elapsed_ms, "", f"HTTP {resp.status}: {resp.body_text[:180]}"
        )
    ok, err, note = _validate_library_turn_payload(resp.payload)
    if not ok:
        return RunCheckOutcome(False, resp.elapsed_ms, "", err)
    return RunCheckOutcome(True, resp.elapsed_ms, f"200 {note}")


def check_library_turn_sse(
    client: BenchHttpClient,
    conversation_id: str,
) -> tuple[RunCheckOutcome, RunCheckOutcome]:
    sse = client.stream_sse_turn(
        f"/api/v1/conversations/{conversation_id}/turns",
        body={
            "question": LIBRARY_QUESTION,
            "stream": True,
            "use_tongji_cli": True,
        },
    )
    if sse.status != 200:
        err = f"SSE HTTP {sse.status}: {sse.error_payload}"
        return (
            RunCheckOutcome(False, sse.total_ms, "", err),
            RunCheckOutcome(False, sse.total_ms, "", err),
        )
    if "text/event-stream" not in sse.content_type.lower():
        err = f"expected text/event-stream Content-Type, got {sse.content_type!r}"
        return (
            RunCheckOutcome(False, sse.total_ms, "", err),
            RunCheckOutcome(False, sse.total_ms, "", err),
        )
    if sse.error_payload is not None:
        err = f"SSE emitted turn.error: {sse.error_payload}"
        return (
            RunCheckOutcome(False, sse.ttfb_ms or sse.total_ms, "", err),
            RunCheckOutcome(False, sse.total_ms, "", err),
        )
    event_names = [name for name, _ in sse.events]
    if sse.ttfb_ms is None or "turn.started" not in event_names:
        err = f"SSE missing turn.started frame; observed={event_names}"
        return (
            RunCheckOutcome(False, sse.total_ms, "", err),
            RunCheckOutcome(False, sse.total_ms, "", err),
        )
    if sse.completed_payload is None:
        err = f"SSE missing turn.completed frame; observed={event_names}"
        return (
            RunCheckOutcome(False, sse.ttfb_ms, "", err),
            RunCheckOutcome(False, sse.total_ms, "", err),
        )
    ok, val_err, note = _validate_library_turn_payload(sse.completed_payload)
    if not ok:
        return (
            RunCheckOutcome(False, sse.ttfb_ms, "", val_err),
            RunCheckOutcome(False, sse.total_ms, "", val_err),
        )
    ttfb_outcome = RunCheckOutcome(
        True,
        sse.ttfb_ms,
        f"200 SSE turn.started frames={len(sse.events)}",
    )
    total_outcome = RunCheckOutcome(
        True,
        sse.total_ms,
        f"200 SSE {note} frames={len(sse.events)}",
    )
    return ttfb_outcome, total_outcome


def check_lecture_br09_turn_json(client: BenchHttpClient, conversation_id: str) -> RunCheckOutcome:
    resp = client.request_json(
        "POST",
        f"/api/v1/conversations/{conversation_id}/turns",
        body={
            "question": LECTURE_BR09_QUESTION,
            "stream": False,
            "use_tongji_cli": False,
        },
    )
    if resp.status != 200 or not isinstance(resp.payload, dict):
        return RunCheckOutcome(
            False, resp.elapsed_ms, "", f"HTTP {resp.status}: {resp.body_text[:180]}"
        )
    payload = resp.payload
    result_type = payload.get("result_type")
    if result_type != "partial_pending_change":
        return RunCheckOutcome(
            False,
            resp.elapsed_ms,
            "",
            f"expected result_type='partial_pending_change', got {result_type!r}",
        )
    facts = payload.get("confirmed_facts")
    citations = payload.get("citations")
    pending_notices = payload.get("pending_notices")
    if not isinstance(facts, list) or len(facts) == 0:
        return RunCheckOutcome(
            False, resp.elapsed_ms, "", "empty confirmed_facts for lecture query"
        )
    if not isinstance(citations, list) or len(citations) == 0:
        return RunCheckOutcome(False, resp.elapsed_ms, "", "empty citations for lecture query")
    if not isinstance(pending_notices, list) or len(pending_notices) == 0:
        return RunCheckOutcome(False, resp.elapsed_ms, "", "missing pending_notices for BR-09")
    has_location_pending = any(
        isinstance(n, dict) and n.get("field") == "location" for n in pending_notices
    )
    if not has_location_pending:
        return RunCheckOutcome(
            False, resp.elapsed_ms, "", "pending_notices missing field='location'"
        )

    serialized = json.dumps(payload, ensure_ascii=False)
    leaked = [bad for bad in FORBIDDEN_LECTURE_LOCATIONS if bad in serialized]
    if leaked:
        return RunCheckOutcome(
            False,
            resp.elapsed_ms,
            "",
            f"BR-09 VIOLATION: leaked pending location(s) {leaked}",
        )
    return RunCheckOutcome(
        True,
        resp.elapsed_ms,
        f"200 partial_pending_change facts={len(facts)} citations={len(citations)} br09_leaks=0",
    )


def check_admin_eval_runs(admin_client: BenchHttpClient) -> RunCheckOutcome:
    resp = admin_client.request_json(
        "POST",
        "/api/v1/admin/eval/runs",
        body={
            "dataset_version": "tongji-eval-v1",
            "modes": ["keyword", "vector", "hybrid"],
        },
    )
    if resp.status != 200 or not isinstance(resp.payload, dict):
        return RunCheckOutcome(
            False, resp.elapsed_ms, "", f"HTTP {resp.status}: {resp.body_text[:180]}"
        )
    runs = resp.payload.get("runs")
    if not isinstance(runs, list) or len(runs) != 3:
        return RunCheckOutcome(
            False,
            resp.elapsed_ms,
            "",
            f"expected 3 eval runs, got {len(runs) if isinstance(runs, list) else None}",
        )
    by_mode: dict[str, dict[str, Any]] = {}
    for item in runs:
        if not isinstance(item, dict):
            return RunCheckOutcome(False, resp.elapsed_ms, "", "non-dict item in eval runs")
        mode = str(item.get("retrieval_mode", ""))
        total_cases = item.get("total_cases")
        if total_cases != 50:
            return RunCheckOutcome(
                False,
                resp.elapsed_ms,
                "",
                f"mode={mode} expected 50 cases, got {total_cases!r}",
            )
        by_mode[mode] = item

    if set(by_mode.keys()) != {"keyword", "vector", "hybrid"}:
        return RunCheckOutcome(
            False,
            resp.elapsed_ms,
            "",
            f"missing eval modes; got {sorted(by_mode.keys())}",
        )
    comparison = resp.payload.get("comparison")
    if not isinstance(comparison, dict) or not isinstance(comparison.get("modes"), dict):
        return RunCheckOutcome(False, resp.elapsed_ms, "", "missing comparison.modes")

    hyb_hit = float(by_mode["hybrid"].get("hit_rate", 0.0))
    kw_hit = float(by_mode["keyword"].get("hit_rate", 0.0))
    vec_hit = float(by_mode["vector"].get("hit_rate", 0.0))
    return RunCheckOutcome(
        True,
        resp.elapsed_ms,
        f"200 3x50=150 evals hit(hyb={hyb_hit:.2f}/kw={kw_hit:.2f}/vec={vec_hit:.2f})",
    )


def _format_ms(val: float | None) -> str:
    return f"{val:.2f}" if val is not None else "N/A"


def _format_speedup(val: float | None) -> str:
    return f"{val:.2f}x" if val is not None else "N/A"


def render_markdown_report(report: dict[str, Any]) -> str:
    env = report["environment"]
    lines: list[str] = [
        "# Tongji Campus HUD — Wave-6 100x Benchmark Report",
        "",
        f"- **Target**: `{report['base_url']}`",
        f"- **Measured At**: `{report['generated_at']}`",
        f"- **Config**: warmup={report['warmup_runs']}, timed_runs={report['timed_runs']}, "
        f"strict_upstream={report['strict_upstream']}",
        f"- **Host**: `{env['platform']}` | CPUs: `{env['cpu_count']}` | "
        f"Load Avg (1/5/15m): `{env['load_avg']}` | Python `{env['python_version']}`",
        f"- **Cleanup**: temp conversation deleted = `{report['cleanup_deleted_conversation']}`",
        "",
        (
            "| # | Endpoint | Runs | Baseline (ms) | Median (ms) | Min..Max (ms) "
            "| P95 (ms) | Speedup | Errors | Verified Work |"
        ),
        (
            "|---|----------|-----:|--------------:|------------:|--------------:"
            "|---------:|--------:|-------:|---------------|"
        ),
    ]
    for idx, item in enumerate(report["benchmarks"], start=1):
        min_max = (
            f"{item['min_ms']:.2f}..{item['max_ms']:.2f}"
            if item["min_ms"] is not None and item["max_ms"] is not None
            else "N/A"
        )
        lines.append(
            f"| {idx} | {item['label']} | {item['runs']} | {_format_ms(item['baseline_ms'])} "
            f"| {_format_ms(item['median_ms'])} | {min_max} | {_format_ms(item['p95_ms'])} "
            f"| {_format_speedup(item['speedup_x'])} | {item['errors']} "
            f"| {item['verified_work']['summary']} |"
        )
    lines.append("")
    geomean = report.get("overall_geomean_speedup_x")
    verdict = "PASS" if report["total_errors"] == 0 else f"FAIL ({report['total_errors']} errors)"
    lines.append(
        f"**Verdict**: `{verdict}` | "
        f"**Primary 9-Endpoint Geometric Mean Speedup**: `{_format_speedup(geomean)}`"
    )
    if report["total_errors"] > 0:
        lines.append("")
        lines.append("### Errors")
        for item in report["benchmarks"]:
            if item["errors"] > 0:
                lines.append(
                    f"- **{item['id']}** ({item['errors']} errors): {item['error_details']}"
                )
    return "\n".join(lines)


def _get_load_avg_str() -> str:
    try:
        one, five, fifteen = os.getloadavg()
        return f"{one:.2f}, {five:.2f}, {fifteen:.2f}"
    except (AttributeError, OSError):
        return "unavailable"


def run_benchmark(args: argparse.Namespace) -> dict[str, Any]:
    student_client = BenchHttpClient(args.base_url, timeout=args.timeout)
    admin_client = BenchHttpClient(args.base_url, timeout=args.timeout)

    # 1. Health gate
    health = student_client.request_json("GET", "/api/v1/health")
    if health.status != 200 or not isinstance(health.payload, dict):
        raise RuntimeError(
            f"Target server unhealthy at {args.base_url}/api/v1/health: "
            f"HTTP {health.status} {health.body_text[:180]}"
        )

    # 2. Authenticate student + admin sessions
    student_profile = authenticate_client(
        student_client,
        role_label="student",
        mock_code=args.student_code,
        required_role="user",
        fallback_username="demo-student",
        fallback_password="demo-student-password",
    )
    admin_profile = authenticate_client(
        admin_client,
        role_label="admin",
        mock_code=args.admin_code,
        required_role="kb_admin",
        fallback_username="demo-admin",
        fallback_password="demo-admin-password",
    )

    # 3. Create temporary benchmark conversation
    conv_resp = student_client.request_json("POST", "/api/v1/conversations", body={})
    if conv_resp.status != 201 or not isinstance(conv_resp.payload, dict):
        raise RuntimeError(
            f"Failed to create temporary benchmark conversation: "
            f"HTTP {conv_resp.status} {conv_resp.body_text[:180]}"
        )
    conversation_id = str(conv_resp.payload["id"])
    cleanup_deleted = False

    metrics: dict[str, BenchmarkMetric] = {
        "campus_overview": BenchmarkMetric(
            id="campus_overview",
            label="GET /campus-services/overview",
            method="GET",
            path="/api/v1/campus-services/overview",
            baseline_ms=BASELINES_MS["campus_overview"],
        ),
        "campus_shuttle": BenchmarkMetric(
            id="campus_shuttle",
            label="GET /campus-services/life/shuttle",
            method="GET",
            path="/api/v1/campus-services/life/shuttle",
            baseline_ms=BASELINES_MS["campus_shuttle"],
        ),
        "campus_sports": BenchmarkMetric(
            id="campus_sports",
            label="GET /campus-services/life/sports",
            method="GET",
            path="/api/v1/campus-services/life/sports",
            baseline_ms=BASELINES_MS["campus_sports"],
        ),
        "courses_explore": BenchmarkMetric(
            id="courses_explore",
            label="GET /campus-services/courses/explore?q=数据结构",
            method="GET",
            path=COURSES_EXPLORE_QUERY,
            baseline_ms=BASELINES_MS["courses_explore"],
        ),
        "hud_snapshot": BenchmarkMetric(
            id="hud_snapshot",
            label="GET /hud/snapshot",
            method="GET",
            path="/api/v1/hud/snapshot",
            baseline_ms=BASELINES_MS["hud_snapshot"],
        ),
        "hud_statistics": BenchmarkMetric(
            id="hud_statistics",
            label="GET /hud/statistics?range=semester",
            method="GET",
            path="/api/v1/hud/statistics?range=semester",
            baseline_ms=BASELINES_MS["hud_statistics"],
        ),
        "turn_library_json": BenchmarkMetric(
            id="turn_library_json",
            label="POST /turns JSON (图书馆开放时间, cli=true)",
            method="POST",
            path=f"/api/v1/conversations/{conversation_id}/turns",
            baseline_ms=BASELINES_MS["turn_library_json"],
        ),
        "turn_library_sse_ttfb": BenchmarkMetric(
            id="turn_library_sse_ttfb",
            label="POST /turns SSE TTFB (turn.started, cli=true)",
            method="POST",
            path=f"/api/v1/conversations/{conversation_id}/turns",
            baseline_ms=BASELINES_MS["turn_library_sse_ttfb"],
            primary=False,
        ),
        "turn_library_sse_total": BenchmarkMetric(
            id="turn_library_sse_total",
            label="POST /turns SSE Total (turn.completed, cli=true)",
            method="POST",
            path=f"/api/v1/conversations/{conversation_id}/turns",
            baseline_ms=BASELINES_MS["turn_library_sse_total"],
            primary=False,
        ),
        "turn_lecture_br09_json": BenchmarkMetric(
            id="turn_lecture_br09_json",
            label="POST /turns JSON (高等讲堂 BR-09, cli=false)",
            method="POST",
            path=f"/api/v1/conversations/{conversation_id}/turns",
            baseline_ms=BASELINES_MS["turn_lecture_br09_json"],
        ),
        "admin_eval_runs_3mode": BenchmarkMetric(
            id="admin_eval_runs_3mode",
            label="POST /admin/eval/runs (50x3=150 evals)",
            method="POST",
            path="/api/v1/admin/eval/runs",
            baseline_ms=BASELINES_MS["admin_eval_runs_3mode"],
        ),
    }

    single_runners: list[tuple[str, Callable[[], RunCheckOutcome]]] = [
        ("campus_overview", lambda: check_campus_overview(student_client, args.strict_upstream)),
        ("campus_shuttle", lambda: check_campus_shuttle(student_client, args.strict_upstream)),
        ("campus_sports", lambda: check_campus_sports(student_client, args.strict_upstream)),
        ("courses_explore", lambda: check_courses_explore(student_client, args.strict_upstream)),
        ("hud_snapshot", lambda: check_hud_snapshot(student_client)),
        ("hud_statistics", lambda: check_hud_statistics(student_client)),
        ("turn_library_json", lambda: check_library_turn_json(student_client, conversation_id)),
        (
            "turn_lecture_br09_json",
            lambda: check_lecture_br09_turn_json(student_client, conversation_id),
        ),
        ("admin_eval_runs_3mode", lambda: check_admin_eval_runs(admin_client)),
    ]

    try:
        # Warm-up pass(es)
        for _ in range(args.warmup):
            for metric_id, fn in single_runners:
                warm_res = fn()
                metrics[metric_id].warmup_ms = warm_res.elapsed_ms
            warm_ttfb, warm_total = check_library_turn_sse(student_client, conversation_id)
            metrics["turn_library_sse_ttfb"].warmup_ms = warm_ttfb.elapsed_ms
            metrics["turn_library_sse_total"].warmup_ms = warm_total.elapsed_ms

        # Timed repeated runs
        for _ in range(args.runs):
            for metric_id, fn in single_runners:
                metrics[metric_id].record(fn())
            sse_ttfb_outcome, sse_total_outcome = check_library_turn_sse(
                student_client, conversation_id
            )
            metrics["turn_library_sse_ttfb"].record(sse_ttfb_outcome)
            metrics["turn_library_sse_total"].record(sse_total_outcome)
    finally:
        try:
            del_resp = student_client.request_json(
                "DELETE", f"/api/v1/conversations/{conversation_id}"
            )
            cleanup_deleted = del_resp.status == 204
        except Exception:
            cleanup_deleted = False

    ordered_items = [m.to_dict() for m in metrics.values()]
    total_errors = sum(int(item["errors"]) for item in ordered_items)
    primary_speedups = [
        float(item["speedup_x"])
        for item in ordered_items
        if item["primary"] and item["speedup_x"] is not None and item["speedup_x"] > 0
    ]
    geomean_speedup = (
        round(math.exp(sum(math.log(s) for s in primary_speedups) / len(primary_speedups)), 2)
        if primary_speedups
        else None
    )

    return {
        "generated_at": dt.datetime.now(dt.UTC).isoformat().replace("+00:00", "Z"),
        "base_url": args.base_url.rstrip("/"),
        "warmup_runs": args.warmup,
        "timed_runs": args.runs,
        "strict_upstream": args.strict_upstream,
        "environment": {
            "platform": platform.platform(),
            "python_version": platform.python_version(),
            "cpu_count": os.cpu_count(),
            "load_avg": _get_load_avg_str(),
        },
        "auth": {
            "student_display_name": student_profile.get("display_name"),
            "admin_display_name": admin_profile.get("display_name"),
        },
        "cleanup_deleted_conversation": cleanup_deleted,
        "total_errors": total_errors,
        "overall_geomean_speedup_x": geomean_speedup,
        "benchmarks": ordered_items,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the Tongji Campus HUD Wave-6 100x end-to-end API benchmark."
    )
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8765",
        help="Target FastAPI server base URL (default: http://127.0.0.1:8765)",
    )
    parser.add_argument(
        "--runs",
        type=int,
        default=7,
        help="Number of timed repetitions per endpoint after warm-up (default: 7)",
    )
    parser.add_argument(
        "--warmup",
        type=int,
        default=1,
        help="Number of warm-up passes before timing (default: 1)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=45.0,
        help="Per-request HTTP socket timeout in seconds (default: 45.0)",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Optional path to write structured JSON benchmark output",
    )
    parser.add_argument(
        "--student-code",
        default=DEFAULT_STUDENT_CODE,
        help="Mock OAuth code for student session",
    )
    parser.add_argument(
        "--admin-code",
        default=DEFAULT_ADMIN_CODE,
        help="Mock OAuth code for admin session (requires kb_admin)",
    )
    parser.add_argument(
        "--strict-upstream",
        action="store_true",
        help="Treat upstream tongji-cli status='unavailable' envelopes as benchmark errors",
    )
    args = parser.parse_args(argv)
    if args.runs < 1:
        parser.error("--runs must be >= 1")
    if args.warmup < 0:
        parser.error("--warmup must be >= 0")
    if args.timeout <= 0:
        parser.error("--timeout must be > 0")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        report = run_benchmark(args)
    except Exception as exc:
        print(f"[benchmark_100x] FATAL: {exc}", file=sys.stderr)
        return 1

    markdown = render_markdown_report(report)
    print(markdown)

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"\nJSON report written to: {args.json_out}")

    return 0 if report["total_errors"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
