"""The bundled CLI shares only the public semester directory between processes."""

import importlib
import json
import os
import subprocess
import sys
import time
from io import BytesIO
from pathlib import Path
from types import ModuleType

import pytest

VENDOR = Path(__file__).resolve().parents[1] / "vendor"
TERM = {
    "semesterName": "2026-2027 秋",
    "ID": "term-1",
    "year": 2026,
    "beginDay": "2026-09-07",
    "endDay": "2027-01-31",
    "teachingWeekStart": 1,
    "teachingWeekEnd": 16,
    "examWeekStart": 17,
    "examWeekEnd": 18,
}


@pytest.fixture()
def timetable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    for var in ("HOME", "USERPROFILE", "LOCALAPPDATA"):
        monkeypatch.setenv(var, str(tmp_path))
    monkeypatch.syspath_prepend(str(VENDOR))
    return importlib.import_module("tongji_cli.jw.timetable")


def response(data: object, code: str = "A00000") -> BytesIO:
    return BytesIO(json.dumps({"code": code, "data": data, "requestId": "omit"}).encode())


def test_calendar_commands_share_public_fields_between_processes(
    timetable: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def fetch(url: str, timeout: int) -> BytesIO:
        assert url == timetable.SEMESTERS and timeout == 10
        return response([TERM])

    monkeypatch.setattr(timetable, "urlopen", fetch)
    assert timetable.semester_list() == [TERM]
    (cache,) = tmp_path.rglob("*.json")
    assert cache.parent.name == "TongjiHUD"
    assert json.loads(cache.read_text(encoding="utf-8")) == [TERM]

    offline_cli = """
from tongji_cli.jw import timetable
from tongji_cli.cli import main
def offline(*args, **kwargs):
    raise AssertionError("Unexpected network request")
timetable.urlopen = offline
raise SystemExit(main())
"""

    def calendar(*args: str) -> dict[str, object]:
        proc = subprocess.run(
            [sys.executable, "-B", "-c", offline_cli, "calendar", *args, "--json"],
            env={**os.environ, "PYTHONPATH": str(VENDOR)},
            capture_output=True,
            text=True,
            check=True,
        )
        (item,) = json.loads(proc.stdout)["calendar"]["items"]
        return item

    assert calendar("week", "2026-09-14")["week"] == 2
    assert calendar("terms", "--year", "2026") == {
        "semester": TERM["semesterName"],
        "semester_id": TERM["ID"],
        "year": 2026,
        "start_date": TERM["beginDay"],
        "end_date": TERM["endDay"],
        "teaching_week_start": 1,
        "teaching_week_end": 16,
        "exam_week_start": 17,
        "exam_week_end": 18,
        "source": timetable.SEMESTERS,
    }


def test_cache_expires_after_one_day(
    timetable: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    updated = {**TERM, "endDay": "2027-01-24"}
    results = iter([[TERM], [updated]])
    monkeypatch.setattr(timetable, "urlopen", lambda *a, **kw: response(next(results)))
    assert timetable.semester_list() == [TERM]
    cache = timetable._semester_cache_path()
    for hours, expected in [(23, TERM), (24, updated)]:
        stamp = time.time() - hours * 3600
        os.utime(cache, (stamp, stamp))
        assert timetable.semester_list() == [expected]
    assert timetable.semester_list() == [updated]


def test_empty_or_failed_responses_are_not_cached(
    timetable: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    responses = iter([response([]), response([TERM], "failed"), response([{}]), response([TERM])])
    monkeypatch.setattr(timetable, "urlopen", lambda *a, **kw: next(responses))
    assert timetable.semester_list() == []
    for _ in range(2):
        with pytest.raises(timetable.QueryUnavailable):
            timetable.semester_list()
    assert not timetable._semester_cache_path().exists()
    assert timetable.semester_list() == [TERM]


def test_timeout_does_not_reuse_or_renew_an_expired_calendar(
    timetable: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = timetable._semester_cache_path()
    cache.parent.mkdir(parents=True)
    cache.write_text(json.dumps([TERM]), encoding="utf-8")
    os.utime(cache, (1, 1))

    def timeout(*args: object, **kwargs: object) -> None:
        raise TimeoutError

    monkeypatch.setattr(timetable, "urlopen", timeout)
    with pytest.raises(timetable.QueryUnavailable, match="校方学期接口暂不可用"):
        timetable.semester_list()
    assert cache.stat().st_mtime == 1


@pytest.mark.parametrize("contents", ["{", "[]", "[{}]"])
def test_bad_cache_is_refetched(
    timetable: ModuleType, monkeypatch: pytest.MonkeyPatch, contents: str
) -> None:
    cache = timetable._semester_cache_path()
    cache.parent.mkdir(parents=True)
    cache.write_text(contents, encoding="utf-8")
    monkeypatch.setattr(timetable, "urlopen", lambda *a, **kw: response([TERM]))
    assert timetable.semester_list() == [TERM]
    assert json.loads(cache.read_text(encoding="utf-8")) == [TERM]


def test_unwritable_cache_does_not_block_the_public_query(
    timetable: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    timetable._semester_cache_path().mkdir(parents=True)
    monkeypatch.setattr(timetable, "urlopen", lambda *a, **kw: response([TERM]))
    assert timetable.semester_list() == [TERM]
