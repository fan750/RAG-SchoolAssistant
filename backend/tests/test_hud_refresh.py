"""Check publication, retry and day selection using the production board and CLI boundary."""

import datetime as dt
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.modules.campus_adapter.runner import (
    CliRunResult,
    TongjiCliRunner,
    record_site_statuses,
    reset_runner,
    reset_site_status_cache,
    set_runner,
)
from app.modules.campus_adapter.schemas import utc_iso_now
from app.modules.hud import student_board as board

BOARD = "/api/v1/hud/student-board"


@pytest.fixture()
def local_board(tmp_path: Path, client: TestClient) -> Iterator[TongjiCliRunner]:
    program = tmp_path / "read-only-cli"
    program.write_text(
        """#!/usr/bin/env python3
import json, sys, os
from pathlib import Path
here = Path(__file__).parent
args = sys.argv[1:]
with (here / 'calls').open('a') as f:
    print(' '.join(args), file=f)
day = "2026-12-28" if 'next' in args else "2026-12-21"
data = {
    'jw': {'status':'authenticated','items':[{'date':day,'period':'1-3','detail':day}]},
    'canvas': {'status':'authenticated','items':[], 'overdue_known':True},
    'card': {'status':'authenticated','items':[{'balance':25}]},
    'yourtj': {'status':'ok','items':[]},
}
if 'board-sync' in args:
    data.pop('yourtj')
    progress = Path(os.environ['TONGJI_BOARD_PROGRESS_DIR'])
    (progress / 'jw.json').write_text(json.dumps(data['jw']))
    import time
    while not (here / 'continue').is_file():
        time.sleep(.01)
else:
    data = {args[0]: data[args[0]]}
print(json.dumps(data))
"""
    )
    program.chmod(0o700)
    cli = TongjiCliRunner(binary=str(program), browser_timeout=4)
    set_runner(cli)
    record_site_statuses({"jw": "authenticated", "canvas": "authenticated"})
    try:
        yield cli
    finally:
        reset_runner()
        reset_site_status_cache()


def test_wakes_the_window_on_individual_progress(
    client: TestClient, local_board: TongjiCliRunner, tmp_path: Path
) -> None:
    version = client.get("/api/v1/hud/updates").json()["version"]
    with ThreadPoolExecutor() as pool:
        batch = pool.submit(
            board._execute_board_sync_and_store,
            local_board,
            week="this",
            expected_epoch=board._PERSONAL_CACHE_EPOCH,
        )
        try:
            observed = board.wait_for_board_update(version, timeout=3)
            assert observed > version and not batch.done()
            response = client.get(BOARD).json()
            assert len(response["week_timetable"]["courses"]) == 1
            assert response["sources"]["jw"]["fetched_at"]
            assert response["canvas_todos"]["status"] == "syncing"
        finally:
            (tmp_path / "continue").touch()
        assert batch.result(4)
    refreshed = client.get(BOARD).json()
    assert refreshed["canvas_todos"]["status"] == "ok"
    assert refreshed["card_balance"]["balance_text"] == "¥ 25.00"


def test_failed_refresh_retains_only_the_last_good_reading(
    client: TestClient,
    local_board: TongjiCliRunner,
) -> None:
    cmd = ("card", "balance")
    stamp = utc_iso_now()
    epoch = board._PERSONAL_CACHE_EPOCH
    good = CliRunResult(
        command=cmd, status="ok", fetched_at=stamp, payload={"card": {"items": [{"balance": 83}]}}
    )
    board._store_personal_result(local_board, cmd, good, epoch)
    failed = CliRunResult(command=cmd, status="unavailable", fetched_at=utc_iso_now(), payload=None)
    board._store_personal_result(local_board, cmd, failed, epoch)
    result = client.get(BOARD).json()
    assert result["card_balance"]["balance_text"] == "¥ 83.00"
    assert result["sources"]["card"] == {
        "status": "unavailable",
        "fetched_at": stamp,
        "refreshing": False,
    }
    board.clear_student_board_cache()
    board._store_personal_result(local_board, cmd, good, epoch)
    assert client.get(BOARD).json()["card_balance"]["status"] == "syncing"


def test_next_week_and_manual_refresh_are_independent(
    client: TestClient,
    local_board: TongjiCliRunner,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(board, "is_live_cli_runner", lambda _cli: False)
    now = dt.datetime(2026, 12, 21, 8, 20, tzinfo=board.SHANGHAI_TZ)
    from starlette.requests import Request

    from app.core.config import get_settings
    from app.persistence.database import get_db

    db = get_db()
    try:
        value = board.build_student_board(
            Request({"type": "http", "headers": []}), next(db), get_settings(), week="next", now=now
        )
    finally:
        db.close()
    assert value.current_or_next_class.course_name == "2026-12-21"
    assert value.current_or_next_class.state == "in_progress"
    assert value.week_timetable.courses[0].course_name == "2026-12-28"
    assert not value.week_timetable.courses[0].is_current
    client.get(BOARD)
    calls = tmp_path / "calls"
    old = calls.read_text()
    assert client.get(BOARD, params={"refresh": "card"}).status_code == 200
    assert calls.read_text()[len(old) :].splitlines() == ["card balance --json"]
    assert client.get(BOARD, params={"refresh": "nonsense"}).status_code == 422
