"""Check the installed Windows app with its own Python, CLI, browser and HTTP service."""

import ctypes
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import sync_playwright


def main() -> None:
    runtime = Path(sys.executable).resolve().parents[1]
    app = runtime.parent / "tongji-hud.exe"
    backend = runtime / "backend"
    with tempfile.TemporaryDirectory() as tmp:
        env = {
            **os.environ,
            "TONGJI_HUD_DB": str(Path(tmp) / "campus_hud.db"),
            "TONGJI_PROFILE": str(Path(tmp) / "profile"),
            "TONGJI_HUD_PORT": str(unused_port()),
            "PYTHONUTF8": "1",
        }
        process = subprocess.Popen([app], cwd=tmp, env=env)
        try:
            base = "http://127.0.0.1:" + env["TONGJI_HUD_PORT"]
            wait_for_startup(process, base)
            assert Path(env["TONGJI_HUD_DB"]).is_file(), "Database was not created"
            with urlopen(base + "/api/v1/auth/tongji/status", timeout=5) as response:
                auth = json.load(response)
            assert auth["cli_installed"] and auth["cli_bundled"], auth
            subprocess.run(
                [sys.executable, "-m", "tongji_cli", "--help"],
                cwd=backend,
                env={**env, "PYTHONPATH": str(backend / "vendor")},
                check=True,
            )
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(runtime / "browsers")
            check_views(base)
            check_native_windows(process)
        finally:
            if process.poll() is None:
                # Closing the main window only hides it in the system tray.
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"], check=True
                )
                process.wait(timeout=15)


def unused_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for_startup(process: subprocess.Popen, base: str) -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise SystemExit(f"Desktop host exited with {process.returncode}")
        try:
            with urlopen(base + "/api/v1/health", timeout=2) as response:
                status = json.load(response)
            if status["status"] == "ok" and status["database"] == "ok":
                return
        except OSError:
            pass
        time.sleep(0.25)
    raise SystemExit("The packaged local backend did not start within 60 seconds")


def check_native_windows(process: subprocess.Popen) -> None:
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    visible = set()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd: int, _: int) -> bool:
        pid = wintypes.DWORD()
        window = wintypes.HWND(hwnd)
        user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
        if pid.value == process.pid and user32.IsWindowVisible(window):
            visible.add(hwnd)
        return True

    deadline = time.monotonic() + 20
    while process.poll() is None and time.monotonic() < deadline:
        visible.clear()
        user32.EnumWindows(visit, 0)
        if len(visible) >= 2:
            return
        time.sleep(0.25)
    raise SystemExit(
        "Expected visible workbench and HUD windows from the packaged host"
    )


def check_views(base: str) -> None:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chromium", headless=True)
        page = browser.new_page(viewport={"width": 1360, "height": 860})
        page.goto(base + "/workbench")
        page.get_by_test_id("hud-workbench-shell").wait_for()
        page.set_viewport_size({"width": 560, "height": 448})
        page.goto(base + "/hud?mode=edge-right")
        page.get_by_test_id("hud-state1-pill").wait_for()
        page.mouse.move(544, 224)
        panel = page.get_by_test_id("hud-state2-panel")
        # Await the shell transform as well as visibility of its child content.
        panel.hover(trial=True)
        bounds = panel.bounding_box()
        assert bounds and bounds["x"] >= 0 and bounds["x"] + bounds["width"] <= 561, (
            bounds
        )
        # The isolated browser uses the installed backend's demo records, without a campus login.
        page.set_viewport_size({"width": 1360, "height": 860})
        page.goto(base + "/settings")
        page.get_by_test_id("demo-mode-switch").click()
        page.goto(base + "/stats")
        chart = page.get_by_test_id("workload-chart")
        chart.wait_for()
        assert chart.locator("[data-workload-week]").count() >= 16
        page.locator('[data-metric="sections"]').click()
        assert "节" in page.get_by_test_id("workload-peak").inner_text()
        browser.close()


if __name__ == "__main__":
    main()
