"""Exercise the bundled board command without a real campus login."""

import importlib
import json
import os
import sys
from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest


@pytest.fixture()
def board_cli(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Any]:
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "vendor"))
    cli = importlib.import_module("tongji_cli.cli")
    browser = importlib.import_module("tongji_cli.browser_session")
    monkeypatch.setattr(browser, "PROFILE", tmp_path / "browser")
    page = SimpleNamespace(is_closed=lambda: False)
    opens = []
    closes = []

    def open_session(*_args: object, **_kwargs: object) -> SimpleNamespace:
        opens.append(page)
        return SimpleNamespace(pages=[page], close=lambda: closes.append(page))

    monkeypatch.setattr(browser, "open_session", open_session)
    monkeypatch.setenv("TONGJI_BOARD_PROGRESS_DIR", str(tmp_path))
    previous = os.umask(0o077)
    try:
        yield cli
        assert opens == closes == [page]
    finally:
        os.umask(previous)


def test_timetable_arrives_before_canvas_and_card(
    board_cli: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    timetable = importlib.import_module("tongji_cli.jw.timetable")
    auth = importlib.import_module("tongji_cli.auth")
    api = importlib.import_module("tongji_cli.canvas.api")
    observed: list[str] = []

    def visit(_page: object, site: str, interactive: bool) -> str:
        assert not interactive
        observed.append(site)
        if site == "canvas":
            assert (tmp_path / "jw.json").exists()
        if site == "card":
            assert (tmp_path / "canvas.json").exists()
            return "login_required"
        return "authenticated"

    def read_week(_page: object, days: list[date]) -> dict[str, list[str]]:
        return {"items": [day.isoformat() for day in days]}

    monkeypatch.setattr(auth, "visit", visit)
    monkeypatch.setattr(timetable, "timetable_data", read_week)
    monkeypatch.setattr(api, "request", lambda *_: ([], {}))
    monkeypatch.setattr(sys, "argv", ["tongji", "board-sync", "--week", "next"])
    results = board_cli._run_board_sync(board_cli.arguments(), datetime(2026, 12, 27))
    assert observed == ["jw", "canvas", "card"]
    assert results["jw"]["items"][0] == "2026-12-28"
    assert results["jw"]["items"][-1] == "2027-01-03"
    assert results["canvas"] == {
        "status": "authenticated",
        "items": [],
        "overdue_known": True,
        "deadlines": [],
    }
    assert results["card"] == {"status": "login_required"}
    for site, entry in results.items():
        assert json.loads((tmp_path / f"{site}.json").read_text(encoding="utf-8")) == entry
    assert not list(tmp_path.glob("*.tmp"))


def test_refresh_canvas_alone_reports_unverified_without_a_false_zero(
    board_cli: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    auth = importlib.import_module("tongji_cli.auth")
    api = importlib.import_module("tongji_cli.canvas.api")
    monkeypatch.setattr(auth, "visit", lambda *_: "authenticated")
    monkeypatch.setattr(api, "request", lambda *_: ({"error": "unavailable"}, {}))
    monkeypatch.setattr(sys, "argv", ["tongji", "board-sync", "--week", "this", "--site", "canvas"])
    results = board_cli._run_board_sync(board_cli.arguments(), datetime(2026, 12, 27))
    assert list(results) == ["canvas"]
    assert results["canvas"]["status"] == "unverified"
    assert "overdue_known" not in results["canvas"]
    assert json.loads((tmp_path / "canvas.json").read_text(encoding="utf-8")) == results["canvas"]


def test_single_timetable_snapshot_handles_mixed_dates_and_rejects_invalid_days(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "vendor"))
    timetable = importlib.import_module("tongji_cli.jw.timetable")
    tables = [
        [
            ["时间", "2026-12-28 周一", "2026年12月29日", "2026/12/30"],
            ["1-3", "计算机视觉", "", "操作系统"],
            ["7", "实验", "", ""],
        ]
    ]
    assert timetable._courses_on_date(tables, date(2026, 12, 28)) == [
        {"period": "1-3", "detail": "计算机视觉"},
        {"period": "7", "detail": "实验"},
    ]
    assert timetable._courses_on_date(tables, date(2026, 12, 29)) == []
    assert timetable._courses_on_date(tables, date(2026, 12, 30)) == [
        {"period": "1-3", "detail": "操作系统"}
    ]
    with pytest.raises(timetable.QueryUnavailable, match="尚未识别"):
        timetable._courses_on_date(tables, date(2026, 12, 3))
    with pytest.raises(timetable.QueryUnavailable, match="合并单元格"):
        timetable._courses_on_date([[["节次", "2026-12-28"], ["1", None]]], date(2026, 12, 28))
