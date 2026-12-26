"""Pydantic schemas for DES-13 Tongji HUD live snapshot and statistics APIs."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.modules.auth.router import UserProfile

HOST_LABEL = "同济校园 HUD · 本机服务"

HudRingId = Literal[
    "jw_schedule",
    "canvas_homework",
    "library_space",
    "campus_card",
    "shuttle_notices",
]

VITAL_RING_IDS: tuple[HudRingId, ...] = (
    "jw_schedule",
    "canvas_homework",
    "library_space",
    "campus_card",
    "shuttle_notices",
)

HudLevel = Literal["ok", "warning", "critical", "idle"]

HudAlertKind = Literal[
    "pending_change",
    "deadline",
    "auth_required",
    "shuttle",
    "event_update",
]

HudAlertSeverity = Literal["warning", "critical", "info", "ok"]

HudPulseCategory = Literal["schedule", "homework", "notice", "life", "community"]

HudStatsRange = Literal["today", "7d", "semester", "eval"]

HudKpiId = Literal[
    "qa_turns",
    "notices",
    "events",
    "public_entries",
    "pending_changes",
]

KPI_IDS: tuple[HudKpiId, ...] = (
    "qa_turns",
    "notices",
    "events",
    "public_entries",
    "pending_changes",
)

HudKpiAccent = Literal["ok", "warning", "critical", "turn", "peach"]

HudEvalSource = Literal["live_eval_runs", "unavailable"]

HudEvalMode = Literal["keyword", "vector", "hybrid"]


class HudTongjiSites(BaseModel):
    """Cached readiness states for the 4 core Tongji campus sites."""

    jw: str
    canvas: str
    space: str
    card: str


class HudTongjiIamSummary(BaseModel):
    """Local tongji-cli installation and cached site readiness summary."""

    cli_installed: bool
    sites: HudTongjiSites
    checked_at: str
    status_label: str


class HudSemesterWeek(BaseModel):
    """Current Tongji academic semester and teaching week metadata."""

    semester: str
    week: int | None = None
    label: str
    date: str


class HudVitalRing(BaseModel):
    """One of the 5 ordered circular HUD vital meters."""

    id: HudRingId
    label: str
    short_label: str
    level: HudLevel
    percent: float | None = None
    figure: str
    detail: str
    subdetail: str
    official_url: str


class HudAlertItem(BaseModel):
    """Actionable HUD alert card (BR-09 pending change, auth prompt, event update, etc.)."""

    id: str
    kind: HudAlertKind
    severity: HudAlertSeverity
    badge: str
    title: str
    summary: str
    command_preview: str
    primary_action_label: str
    primary_action_route: str
    secondary_action_label: str
    official_url: str
    created_at: str


class HudRecentSession(BaseModel):
    """Summary of a recent non-deleted QA conversation owned by the signed-in actor."""

    conversation_id: str
    title: str
    scene_filter: str | None = None
    turn_count: int = Field(ge=0)
    last_result_type: str | None = None
    updated_at: str


class HudPulseItem(BaseModel):
    """Live campus pulse item combining verified notices, events, and quick campus entries."""

    id: str
    category: HudPulseCategory
    title: str
    subtitle: str
    status_badge: str
    level: HudLevel
    ask_prompt: str
    official_url: str


class HudSnapshotResponse(BaseModel):
    """Unified payload returned by GET /api/v1/hud/snapshot (always HTTP 200)."""

    generated_at: str
    host_label: str = HOST_LABEL
    app_authenticated: bool
    user: UserProfile | None = None
    tongji_iam: HudTongjiIamSummary
    semester_week: HudSemesterWeek
    vital_rings: list[HudVitalRing]
    active_alerts: list[HudAlertItem]
    recent_sessions: list[HudRecentSession]
    pulse_items: list[HudPulseItem]


class HudKpiCard(BaseModel):
    """Top-row KPI card with observed samples for GET /api/v1/hud/statistics."""

    id: HudKpiId
    label: str
    value: str
    subtext: str
    accent: HudKpiAccent
    sparkline: list[float]


class HudHourActivity(BaseModel):
    hour: int = Field(ge=0, le=23)
    rag_qa: int = Field(ge=0)
    notices: int = Field(ge=0)
    events: int = Field(ge=0)


class HudHeatmapCell(BaseModel):
    """Single day cell in the 18-week x 7-weekday Tongji semester activity matrix."""

    week: int = Field(ge=1, le=18)
    weekday: int = Field(ge=1, le=7)
    date: str
    count: int = Field(ge=0)
    level: int = Field(ge=0, le=4)
    rag_qa: int = Field(ge=0)
    notices: int = Field(ge=0)
    events: int = Field(ge=0)
    hours: list[HudHourActivity]
    summary: str


class HudHeatmapSummary(BaseModel):
    """Aggregate summary metrics displayed below the 18x7 semester heatmap."""

    active_days: int = Field(ge=0)
    total_days: int = Field(ge=1)
    daily_avg: float = Field(ge=0.0)
    peak_label: str
    streak_days: int = Field(ge=0)


class HudDailyBar(BaseModel):
    """Activity recorded within one time bucket."""

    label: str
    rag_qa: int = Field(ge=0)
    notices: int = Field(ge=0)
    events: int = Field(ge=0)


class HudEvalModeMetric(BaseModel):
    """Evaluation quality metrics for a single retrieval mode (keyword / vector / hybrid)."""

    mode: HudEvalMode
    hit_rate: float = Field(ge=0.0, le=1.0)
    citation_accuracy: float = Field(ge=0.0, le=1.0)
    refusal_accuracy: float = Field(ge=0.0, le=1.0)
    p95_latency_ms: float = Field(ge=0.0)


class HudEvalComparison(BaseModel):
    """Persisted runs visible to administrators only."""

    dataset_version: str
    total_cases: int = Field(ge=0)
    source: HudEvalSource
    modes: list[HudEvalModeMetric]


class HudSourceShareItem(BaseModel):
    """Public knowledge segment for the statistics donut chart."""

    id: str
    label: str
    count: int = Field(ge=0)
    share_percent: float = Field(ge=0.0, le=100.0)
    color: str
    detail: str


class HudStatisticsResponse(BaseModel):
    """Unified payload returned by GET /api/v1/hud/statistics (always HTTP 200)."""

    range: HudStatsRange
    generated_at: str
    semester_label: str
    current_week: int = Field(ge=1, le=18)
    kpis: list[HudKpiCard]
    heatmap_cells: list[HudHeatmapCell]
    heatmap_summary: HudHeatmapSummary
    daily_bars: list[HudDailyBar]
    eval_comparison: HudEvalComparison | None
    source_share: list[HudSourceShareItem]
