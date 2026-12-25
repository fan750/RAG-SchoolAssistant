import os
import shutil
from pathlib import Path


def _default_channel() -> str:
    if (
        Path("/Applications/Google Chrome.app").exists()
        or shutil.which("google-chrome")
        or shutil.which("chrome")
    ):
        return "chrome"
    return "chromium"


CHANNEL = os.environ.get("TONGJI_BROWSER") or _default_channel()
if CHANNEL not in {"chrome", "chromium"}:
    raise SystemExit("TONGJI_BROWSER 支持 chrome 或 chromium")
PROFILE = Path(os.environ.get("TONGJI_PROFILE") or Path.home() / ".local" / "share" / "tongji-cli" / CHANNEL)


def open_session(engine, profile, *, interactive=False, no_viewport=False):
    launch_args = ["--new-window"] if interactive else ["--restore-last-session"]
    return engine.chromium.launch_persistent_context(
        profile, channel=CHANNEL, headless=not interactive, no_viewport=no_viewport,
        args=launch_args, ignore_default_args=["about:blank"],
    )
