"""Stage the Windows x64 runtime, then build the desktop installer on Windows."""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
TAURI = ROOT / "desktop" / "tauri"
STAGE = TAURI / "target" / "windows-hud"
RUNTIME = STAGE / "runtime"
BUNDLE_CONFIG = STAGE / "bundle.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--stage-only", action="store_true", help="Prepare resources without Rust"
    )
    mode.add_argument(
        "--portable-host",
        type=Path,
        metavar="DIR",
        help="Zip a prebuilt Windows x64 host and WebView2Loader.dll with the runtime",
    )
    args = parser.parse_args()
    if not (args.stage_only or args.portable_host) and sys.platform != "win32":
        parser.error("Build the installer on Windows x64, or use --stage-only.")

    npm = "npm.cmd" if sys.platform == "win32" else "npm"
    subprocess.run([npm, "ci"], cwd=ROOT / "frontend", check=True)
    subprocess.run([npm, "run", "build"], cwd=ROOT / "frontend", check=True)
    STAGE.mkdir(parents=True, exist_ok=True)
    stage_python()
    stage_backend()
    stage_browser()
    write_bundle_config()
    if args.portable_host:
        build_portable(args.portable_host, ROOT / "frontend" / "dist")
    elif not args.stage_only:
        subprocess.run(
            ["cargo", "tauri", "build", "--bundles", "nsis", "--config", BUNDLE_CONFIG],
            cwd=TAURI,
            check=True,
        )


def stage_python() -> None:
    # Keep the user's uv installation and its site-packages out of the installer.
    download = STAGE / "interpreters"
    subprocess.run(
        [
            "uv",
            "python",
            "install",
            "--install-dir",
            download,
            "--no-bin",
            "--no-registry",
            "cpython-3.12-windows-x86_64-none",
        ],
        check=True,
    )
    python = max(
        download.glob("cpython-3.12.*-windows-x86_64-none/python.exe"),
        key=lambda path: int(path.parent.name.split("-")[1].split(".")[-1]),
    ).parent
    dest = RUNTIME / "python"
    if dest.exists():
        shutil.rmtree(dest)
    # uv may add Unix executable links when staging a Windows interpreter on macOS.
    shutil.copytree(
        python, dest, ignore=shutil.ignore_patterns("python", "__pycache__")
    )
    packages = dest / "Lib" / "site-packages"
    requirements = STAGE / "requirements.txt"
    subprocess.run(
        [
            "uv",
            "export",
            "--frozen",
            "--quiet",
            "--no-dev",
            "--no-emit-project",
            "--output-file",
            requirements,
        ],
        cwd=BACKEND,
        check=True,
    )
    subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "--target",
            packages,
            "--python-platform",
            "x86_64-pc-windows-msvc",
            "--python-version",
            "3.12",
            "--link-mode",
            "copy",
            "--only-binary",
            ":all:",
            "--require-hashes",
            "--no-deps",
            "-r",
            requirements,
        ],
        check=True,
    )

    # The app uses python -m. uv console launchers embed the build host's absolute path.
    for scripts in (packages / "bin", packages / "Scripts"):
        if scripts.is_dir():
            shutil.rmtree(scripts)


def stage_backend() -> None:
    dest = RUNTIME / "backend"
    if dest.exists():
        shutil.rmtree(dest)
    # Only the application, vendored CLI and migrations belong in the runtime.
    for folder in ("app", "vendor", "alembic"):
        for src in (BACKEND / folder).rglob("*"):
            if src.is_file() and (
                src.suffix in {".py", ".json", ".mako"} or src.name == "LICENSE"
            ):
                out = dest / src.relative_to(BACKEND)
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, out)
    shutil.copyfile(BACKEND / "alembic.ini", dest / "alembic.ini")


def stage_browser() -> None:
    browsers = RUNTIME / "browsers"
    env = {**os.environ, "PLAYWRIGHT_BROWSERS_PATH": str(browsers)}
    if sys.platform == "win32":
        command = [RUNTIME / "python" / "python.exe", "-m", "playwright"]
    else:
        env["PLAYWRIGHT_HOST_PLATFORM_OVERRIDE"] = "win64"
        command = ["uv", "run", "--frozen", "--no-dev", "python", "-m", "playwright"]
        env["UV_PROJECT_ENVIRONMENT"] = str(STAGE / "host-tools")
    subprocess.run(
        [*command, "install", "--no-shell", "chromium"],
        cwd=BACKEND,
        env=env,
        check=True,
    )
    if not any(browsers.glob("chromium-*/chrome-win64/chrome.exe")):
        raise SystemExit("Missing the Windows Chromium executable.")
    # Registry links contain the build machine's absolute paths.
    links = browsers / ".links"
    if links.exists():
        shutil.rmtree(links)


def build_portable(host: Path, frontend: Path) -> None:
    archive = STAGE / "TongjiHUD-Windows-x64.zip"
    with ZipFile(archive, "w", compression=ZIP_DEFLATED, compresslevel=5) as package:
        for binary in ("tongji-hud.exe", "WebView2Loader.dll"):
            package.write(host / binary, f"TongjiHUD/{binary}")
        package.write(ROOT / "desktop/WINDOWS.md", "TongjiHUD/WINDOWS.md")
        for folder, prefix in ((RUNTIME, "runtime"), (frontend, "frontend")):
            for source in sorted(folder.rglob("*")):
                if source.is_file():
                    rel = source.relative_to(folder).as_posix()
                    package.write(source, f"TongjiHUD/{prefix}/{rel}")
    print(archive)


def write_bundle_config() -> None:
    config = {
        "bundle": {
            "resources": {
                "target/windows-hud/runtime/": "runtime/",
                "../../frontend/dist/": "frontend/",
            },
            "windows": {
                "webviewInstallMode": {"type": "offlineInstaller"},
                "nsis": {
                    "languages": ["SimpChinese", "English"],
                    "installMode": "currentUser",
                },
            },
        },
    }
    BUNDLE_CONFIG.write_text(json.dumps(config, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
