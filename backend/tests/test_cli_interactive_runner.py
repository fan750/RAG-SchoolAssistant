"""Exercise the runner at its subprocess boundary without contacting a school service."""

from __future__ import annotations

import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.modules.campus_adapter import runner
from app.modules.campus_adapter.schemas import CampusServiceEnvelope, utc_iso_now


@pytest.fixture()
def windows_runner(monkeypatch: pytest.MonkeyPatch) -> runner.TongjiCliRunner:
    monkeypatch.delenv("TONGJI_CLI_BIN", raising=False)
    monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.setattr(runner, "sys", SimpleNamespace(platform="win32", executable=sys.executable))
    return runner.TongjiCliRunner(login_timeout=5)


def test_windows_uses_bundled_python_without_shell(
    windows_runner: runner.TongjiCliRunner,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PATH", "")
    assert windows_runner.is_installed()
    assert windows_runner.is_bundled()
    assert windows_runner.resolve_binary() == sys.executable
    assert windows_runner.run(["status", "--help"]).returncode == 0
    monkeypatch.setenv("TONGJI_CLI_BIN", "custom-tongji.exe")
    assert windows_runner.resolve_binary() == "custom-tongji.exe"
    assert not windows_runner.is_bundled()


@pytest.fixture()
def local_cli(
    tmp_path: Path, windows_runner: runner.TongjiCliRunner, monkeypatch: pytest.MonkeyPatch
) -> runner.TongjiCliRunner:
    cli = tmp_path / "tongji_cli"
    cli.mkdir()
    (cli / "__init__.py").touch()
    (cli / "__main__.py").write_text(
        """
import json, os, sys, time
from pathlib import Path
base = Path(__file__).parent.parent
mode = sys.argv[1]
with (base / 'calls').open('a') as calls:
    print(mode, file=calls)
data = {'jw': {'status': 'authenticated', 'items': ['校园课表']}}
if mode == 'login':
    Path(os.environ['TONGJI_LOGIN_READY_FILE']).touch()
    time.sleep(8)
if mode == 'board-sync':
    out = Path(os.environ['TONGJI_BOARD_PROGRESS_DIR'])
    (out / 'jw.json').write_text(json.dumps(data['jw']), encoding='utf-8')
    while not (base / 'finish').exists():
        time.sleep(.01)
    data['canvas'] = {'status': 'authenticated', 'items': []}
    (out / 'canvas.json').write_text(json.dumps(data['canvas']), encoding='utf-8')
print(json.dumps(data, ensure_ascii=False))
""",
        encoding="utf-8",
    )
    monkeypatch.setattr(runner, "_VENDOR_DIR", tmp_path)
    return windows_runner


def test_board_update_precedes_finished_batch(
    local_cli: runner.TongjiCliRunner, tmp_path: Path
) -> None:
    arrived = threading.Event()
    blocks = []

    def on_update(site: str, block: dict[str, object]) -> None:
        blocks.append((site, block))
        arrived.set()

    with ThreadPoolExecutor() as pool:
        result = pool.submit(
            local_cli.run, ["board-sync", "--week", "this"], on_board_update=on_update, timeout=5
        )
        try:
            assert arrived.wait(3)
            assert not result.done()
            assert blocks == [("jw", {"status": "authenticated", "items": ["校园课表"]})]
        finally:
            (tmp_path / "finish").touch()
        assert result.result(3).payload == dict(blocks)
        assert [name for name, _ in blocks] == ["jw", "canvas"]


def test_login_takes_next_browser_turn_then_releases_on_cancel(
    local_cli: runner.TongjiCliRunner, tmp_path: Path
) -> None:
    ready = threading.Event()
    cancel = threading.Event()
    with ThreadPoolExecutor() as pool:
        with runner.BROWSER_LOCK:
            background = pool.submit(local_cli.run, ["card", "balance"])
            login = pool.submit(
                local_cli.run, ["login"], on_browser_ready=ready.set, cancel_event=cancel
            )
            deadline = time.monotonic() + 2
            while not runner._PENDING_LOGINS and time.monotonic() < deadline:
                time.sleep(0.01)
            assert runner._PENDING_LOGINS == 1
            assert not ready.is_set()
        try:
            assert ready.wait(3)
            assert not background.done()
            assert (tmp_path / "calls").read_text().splitlines() == ["login"]
        finally:
            cancel.set()
        assert login.result(2).notice == "已取消本次登录"
        assert background.result(3).status == "ok"
        assert (tmp_path / "calls").read_text().splitlines() == ["login", "card"]


def test_cancel_while_waiting_does_not_launch_browser(
    local_cli: runner.TongjiCliRunner, tmp_path: Path
) -> None:
    cancel = threading.Event()
    with ThreadPoolExecutor() as pool, runner.BROWSER_LOCK:
        login = pool.submit(local_cli.run, ["login"], cancel_event=cancel)
        cancel.set()
        assert login.result(2).notice == "已取消本次登录"
    assert not (tmp_path / "calls").exists()


def test_canvas_detail_only_permits_read_by_id() -> None:
    assert runner.classify_whitelisted_command(
        ["canvas", "assignment", "show", "42", "--course", "12", "--json"]
    ) == (("canvas", "assignment"), True)
    for args in (
        ["submit", "42", "--course", "12"],
        ["show", "42"],
        ["show", "A", "--course", "12"],
        ["show", "42", "--course", "0"],
        ["show", "42", "--course", "12", "--file", "x"],
        ["show", "42", "--course", "12", "submit"],
    ):
        with pytest.raises(runner.CommandNotAllowedError):
            runner.classify_whitelisted_command(["canvas", "assignment", *args])


def test_manual_refresh_replaces_a_fresh_response() -> None:
    cache = runner.SwrMemoCache()
    key = ("library", "seats")
    old = CampusServiceEnvelope(
        status="ok", fetched_at=utc_iso_now(), official_portal_url="", data={"available": 18}
    )
    new = old.model_copy(update={"data": {"available": 12}})
    assert cache.get_or_compute(key, lambda: old, active=True) is old
    assert cache.get_or_compute(key, lambda: new, active=True, force=True) is new
    assert cache.get_or_compute(key, lambda: old, active=True) is new


def test_board_sync_permits_one_source_refresh() -> None:
    for site in ("jw", "canvas", "card"):
        assert runner.classify_whitelisted_command(
            ["board-sync", "--week", "next", "--site", site]
        ) == (("board-sync",), True)
    with pytest.raises(runner.CommandNotAllowedError):
        runner.classify_whitelisted_command(["board-sync", "--site", "yourtj"])
