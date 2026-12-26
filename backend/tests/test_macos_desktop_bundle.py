"""Native macOS TongjiHUD.app bundle build, plist, and headless verification tests."""

from __future__ import annotations

import json
import os
import plistlib
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
INFO_PLIST_PATH = REPO_ROOT / "desktop" / "macos" / "Info.plist"
SWIFT_SOURCE_PATH = REPO_ROOT / "desktop" / "macos" / "Sources" / "main.swift"
BUILD_SCRIPT_PATH = REPO_ROOT / "scripts" / "build_macos_app.sh"
RUN_SCRIPT_PATH = REPO_ROOT / "scripts" / "run_tongji_hud_app.sh"

MACHO_MAGIC_HEADERS = frozenset(
    {
        b"\xfe\xed\xfa\xce",  # MH_MAGIC (32-bit big-endian)
        b"\xce\xfa\xed\xfe",  # MH_CIGAM (32-bit little-endian)
        b"\xfe\xed\xfa\xcf",  # MH_MAGIC_64 (64-bit big-endian)
        b"\xcf\xfa\xed\xfe",  # MH_CIGAM_64 (64-bit little-endian)
        b"\xca\xfe\xba\xbe",  # FAT_MAGIC (universal big-endian)
        b"\xbe\xba\xfe\xca",  # FAT_CIGAM (universal little-endian)
    }
)


def _assert_expected_plist(plist_data: dict[str, object]) -> None:
    assert plist_data["CFBundleName"] == "Tongji HUD"
    assert plist_data["CFBundleDisplayName"] == "同济校园 HUD"
    assert plist_data["CFBundleIdentifier"] == "cn.edu.tongji.campus-hud"
    assert plist_data["CFBundleExecutable"] == "TongjiHUD"
    assert plist_data["CFBundleVersion"] == "0.2.0"
    assert plist_data["CFBundleShortVersionString"] == "0.2.0"
    assert plist_data["LSMinimumSystemVersion"] == "14.0"
    assert plist_data["NSHighResolutionCapable"] is True
    ats = plist_data["NSAppTransportSecurity"]
    assert isinstance(ats, dict)
    assert ats.get("NSAllowsLocalNetworking") is True


def test_macos_info_plist_and_scripts_metadata() -> None:
    assert INFO_PLIST_PATH.is_file()
    assert SWIFT_SOURCE_PATH.is_file()

    source_plist = plistlib.loads(INFO_PLIST_PATH.read_bytes())
    assert isinstance(source_plist, dict)
    _assert_expected_plist(source_plist)

    for script_path in (BUILD_SCRIPT_PATH, RUN_SCRIPT_PATH):
        assert script_path.is_file()
        assert os.access(script_path, os.X_OK), f"{script_path} must be executable"
        syntax = subprocess.run(
            ["bash", "-n", str(script_path)],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert syntax.returncode == 0, syntax.stderr


@pytest.mark.skipif(
    sys.platform != "darwin",
    reason="Native macOS TongjiHUD.app compilation requires macOS swiftc",
)
def test_build_macos_app_bundle_and_headless_verify(tmp_path: Path) -> None:
    default_build_dir = REPO_ROOT / "desktop" / "macos" / "build"
    default_build_existed_before = default_build_dir.exists()
    env = os.environ.copy()
    env["OUT_DIR"] = str(tmp_path)

    build_proc = subprocess.run(
        ["bash", str(BUILD_SCRIPT_PATH)],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert build_proc.returncode == 0, (
        f"build_macos_app.sh failed (rc={build_proc.returncode}):\n"
        f"stdout:\n{build_proc.stdout}\nstderr:\n{build_proc.stderr}"
    )

    app_bundle = tmp_path / "TongjiHUD.app"
    binary_path = app_bundle / "Contents" / "MacOS" / "TongjiHUD"
    bundled_plist_path = app_bundle / "Contents" / "Info.plist"

    assert app_bundle.is_dir()
    assert binary_path.is_file()
    assert os.access(binary_path, os.X_OK)
    assert bundled_plist_path.is_file()

    with binary_path.open("rb") as fp:
        magic = fp.read(4)
    assert magic in MACHO_MAGIC_HEADERS, f"Unexpected binary header: {magic!r}"

    bundled_plist = plistlib.loads(bundled_plist_path.read_bytes())
    assert isinstance(bundled_plist, dict)
    _assert_expected_plist(bundled_plist)

    verify_proc = subprocess.run(
        [str(binary_path), "--verify-build"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert verify_proc.returncode == 0, verify_proc.stderr

    payload = json.loads(verify_proc.stdout.strip())
    assert payload == {
        "status": "ok",
        "bundle_id": "cn.edu.tongji.campus-hud",
        "components": [
            "TongjiOverlayPanel",
            "NotchGeometry",
            "LocalEngineManager",
            "StatusBarMenu",
        ],
        "default_port": 8765,
    }
    if not default_build_existed_before:
        assert not default_build_dir.exists()
