import os
import re
import shutil
import sys
from pathlib import Path

_ACTIVE_MACOS_APP_TARGET: str | None = None
_CHROMIUM_REV_RE = re.compile(r"^chromium-(\d+)$")


def _has_system_chrome() -> bool:
    return bool(
        Path("/Applications/Google Chrome.app").exists()
        or shutil.which("google-chrome")
        or shutil.which("chrome")
    )


def _default_channel() -> str:
    if _has_system_chrome():
        return "chrome"
    return "chromium"


def _default_profile_for(channel: str) -> Path:
    return Path.home() / ".local" / "share" / "tongji-cli" / channel


CHANNEL = os.environ.get("TONGJI_BROWSER") or _default_channel()
if CHANNEL not in {"chrome", "chromium"}:
    raise SystemExit("TONGJI_BROWSER 支持 chrome 或 chromium")
PROFILE = Path(os.environ.get("TONGJI_PROFILE") or _default_profile_for(CHANNEL))


def _playwright_browsers_roots() -> list[Path]:
    env_path = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "").strip()
    if env_path and env_path != "0":
        return [Path(env_path).expanduser()]
    home = Path.home()
    if sys.platform == "darwin":
        return [home / "Library" / "Caches" / "ms-playwright"]
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return [Path(local_app_data) / "ms-playwright"]
    return [home / ".cache" / "ms-playwright"]


def _chromium_executable_candidates(rev_dir: Path) -> tuple[Path, ...]:
    if sys.platform == "darwin":
        return (
            rev_dir
            / "chrome-mac-arm64"
            / "Google Chrome for Testing.app"
            / "Contents"
            / "MacOS"
            / "Google Chrome for Testing",
            rev_dir
            / "chrome-mac-x64"
            / "Google Chrome for Testing.app"
            / "Contents"
            / "MacOS"
            / "Google Chrome for Testing",
            rev_dir
            / "chrome-mac-arm64"
            / "Chromium.app"
            / "Contents"
            / "MacOS"
            / "Chromium",
            rev_dir
            / "chrome-mac-x64"
            / "Chromium.app"
            / "Contents"
            / "MacOS"
            / "Chromium",
            rev_dir / "chrome-mac" / "Chromium.app" / "Contents" / "MacOS" / "Chromium",
        )
    if os.name == "nt":
        return (
            rev_dir / "chrome-win64" / "chrome.exe",
            rev_dir / "chrome-win" / "chrome.exe",
        )
    return (
        rev_dir / "chrome-linux64" / "chrome",
        rev_dir / "chrome-linux" / "chrome",
    )


def _find_installed_playwright_chromium() -> Path | None:
    """Locate the newest installed Playwright Chromium binary in the local cache."""
    revisions: list[tuple[int, Path]] = []
    for root in _playwright_browsers_roots():
        if not root.is_dir():
            continue
        try:
            entries = list(root.iterdir())
        except OSError:
            continue
        for entry in entries:
            if not entry.is_dir():
                continue
            match = _CHROMIUM_REV_RE.match(entry.name)
            if match:
                revisions.append((int(match.group(1)), entry))
    revisions.sort(key=lambda item: item[0], reverse=True)
    for _rev, rev_dir in revisions:
        for candidate in _chromium_executable_candidates(rev_dir):
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return candidate
    return None


def _is_missing_browser_executable(error: Exception) -> bool:
    text = str(error).lower()
    return (
        "executable doesn't exist" in text
        or "download new browsers" in text
        or "chromium distribution" in text
        or "please run the following command" in text
    )


def _macos_app_bundle_for_executable(executable: Path) -> str | None:
    for parent in executable.parents:
        if parent.suffix == ".app":
            return str(parent)
    return None


def active_macos_app_target() -> str | None:
    """Return the macOS application name or .app bundle path of the active browser session."""
    if _ACTIVE_MACOS_APP_TARGET is not None:
        return _ACTIVE_MACOS_APP_TARGET
    return "Google Chrome" if CHANNEL == "chrome" else None


def _fallback_profile(profile: Path, *, from_channel: str, to_channel: str) -> Path:
    if os.environ.get("TONGJI_PROFILE"):
        return profile
    try:
        if Path(profile) == _default_profile_for(from_channel):
            target = _default_profile_for(to_channel)
            target.mkdir(parents=True, exist_ok=True, mode=0o700)
            return target
    except OSError:
        pass
    return profile


def launch_ephemeral_browser(engine, *, headless: bool = True):
    """Launch a short-lived browser respecting TONGJI_BROWSER with Chrome/Chromium fallback."""
    try:
        return engine.chromium.launch(channel=CHANNEL, headless=headless)
    except Exception as primary_error:
        if not _is_missing_browser_executable(primary_error):
            raise
        if CHANNEL == "chromium":
            fallback_exe = _find_installed_playwright_chromium()
            if fallback_exe is not None:
                try:
                    return engine.chromium.launch(
                        executable_path=str(fallback_exe), headless=headless
                    )
                except Exception as exe_error:
                    if not _is_missing_browser_executable(exe_error):
                        raise
            if _has_system_chrome():
                return engine.chromium.launch(channel="chrome", headless=headless)
        else:
            fallback_exe = _find_installed_playwright_chromium()
            if fallback_exe is not None:
                return engine.chromium.launch(
                    executable_path=str(fallback_exe), headless=headless
                )
        raise


def open_session(engine, profile, *, interactive=False, no_viewport=False):
    global _ACTIVE_MACOS_APP_TARGET
    launch_args = ["--new-window"] if interactive else ["--restore-last-session"]
    common_kwargs = {
        "headless": not interactive,
        "no_viewport": no_viewport,
        "args": launch_args,
        "ignore_default_args": ["about:blank"],
    }
    try:
        ctx = engine.chromium.launch_persistent_context(
            profile, channel=CHANNEL, **common_kwargs
        )
        _ACTIVE_MACOS_APP_TARGET = "Google Chrome" if CHANNEL == "chrome" else None
        return ctx
    except Exception as primary_error:
        if not _is_missing_browser_executable(primary_error):
            raise

        if CHANNEL == "chromium":
            fallback_exe = _find_installed_playwright_chromium()
            if fallback_exe is not None:
                try:
                    ctx = engine.chromium.launch_persistent_context(
                        profile,
                        executable_path=str(fallback_exe),
                        **common_kwargs,
                    )
                    _ACTIVE_MACOS_APP_TARGET = _macos_app_bundle_for_executable(fallback_exe)
                    return ctx
                except Exception as exe_error:
                    if not _is_missing_browser_executable(exe_error):
                        raise
            if _has_system_chrome():
                chrome_profile = _fallback_profile(
                    Path(profile), from_channel="chromium", to_channel="chrome"
                )
                ctx = engine.chromium.launch_persistent_context(
                    chrome_profile, channel="chrome", **common_kwargs
                )
                _ACTIVE_MACOS_APP_TARGET = "Google Chrome"
                return ctx
        else:
            fallback_exe = _find_installed_playwright_chromium()
            if fallback_exe is not None:
                chromium_profile = _fallback_profile(
                    Path(profile), from_channel="chrome", to_channel="chromium"
                )
                ctx = engine.chromium.launch_persistent_context(
                    chromium_profile,
                    executable_path=str(fallback_exe),
                    **common_kwargs,
                )
                _ACTIVE_MACOS_APP_TARGET = _macos_app_bundle_for_executable(fallback_exe)
                return ctx

        raise
