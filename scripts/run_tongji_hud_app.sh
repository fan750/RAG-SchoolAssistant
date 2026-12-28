#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${TONGJI_HUD_PORT:-8765}"
OUT_DIR="${OUT_DIR:-${REPO_ROOT}/desktop/macos/build}"
APP_BUNDLE="${OUT_DIR}/TongjiHUD.app"
FORCE_REBUILD=0

for arg in "$@"; do
  case "${arg}" in
    --rebuild)
      FORCE_REBUILD=1
      ;;
    *)
      echo "Usage: bash scripts/run_tongji_hud_app.sh [--rebuild]" >&2
      exit 2
      ;;
  esac
done

if [[ "${FORCE_REBUILD}" == "1" || ! -f "${REPO_ROOT}/frontend/dist/index.html" ]]; then
  if [[ ! -d "${REPO_ROOT}/frontend/node_modules" ]]; then
    npm --prefix "${REPO_ROOT}/frontend" ci
  fi
  npm --prefix "${REPO_ROOT}/frontend" run build
fi

if [[ "${FORCE_REBUILD}" == "1" || ! -x "${APP_BUNDLE}/Contents/MacOS/TongjiHUD" ]]; then
  OUT_DIR="${OUT_DIR}" bash "${REPO_ROOT}/scripts/build_macos_app.sh"
fi

OPEN_ARGS=(
  --env "TONGJI_HUD_REPO=${REPO_ROOT}"
  --env "TONGJI_HUD_PORT=${PORT}"
)
if [[ -n "${TONGJI_HUD_DB:-}" ]]; then
  OPEN_ARGS+=(--env "TONGJI_HUD_DB=${TONGJI_HUD_DB}")
fi

open "${OPEN_ARGS[@]}" "${APP_BUNDLE}"
