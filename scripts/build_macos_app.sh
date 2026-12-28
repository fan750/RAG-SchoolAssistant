#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="${OUT_DIR:-${REPO_ROOT}/desktop/macos/build}"
APP_BUNDLE="${OUT_DIR}/TongjiHUD.app"
CONTENTS_DIR="${APP_BUNDLE}/Contents"
MACOS_DIR="${CONTENTS_DIR}/MacOS"
RESOURCES_DIR="${CONTENTS_DIR}/Resources"

SWIFT_SRC="${REPO_ROOT}/desktop/macos/Sources/main.swift"
PLIST_SRC="${REPO_ROOT}/desktop/macos/Info.plist"
BINARY_OUT="${MACOS_DIR}/TongjiHUD"

if [[ ! -f "${SWIFT_SRC}" ]]; then
  echo "error: Swift source not found at ${SWIFT_SRC}" >&2
  exit 1
fi
if [[ ! -f "${PLIST_SRC}" ]]; then
  echo "error: Info.plist not found at ${PLIST_SRC}" >&2
  exit 1
fi
if [[ ! -x "/usr/bin/swiftc" ]]; then
  echo "error: /usr/bin/swiftc is required on macOS to build TongjiHUD.app" >&2
  exit 1
fi

WORK_TMP="$(mktemp -d)"
cleanup() {
  rm -rf "${WORK_TMP}"
}
trap cleanup EXIT

rm -rf "${APP_BUNDLE}"
mkdir -p "${MACOS_DIR}" "${RESOURCES_DIR}"

printf 'APPL????' > "${CONTENTS_DIR}/PkgInfo"
cp "${PLIST_SRC}" "${CONTENTS_DIR}/Info.plist"

/usr/bin/swiftc -O \
  -framework AppKit \
  -framework WebKit \
  -framework Foundation \
  "${SWIFT_SRC}" \
  -o "${BINARY_OUT}"
chmod 755 "${BINARY_OUT}"

generate_app_icon() {
  local base_png="${REPO_ROOT}/desktop/tauri/icons/icon.png"
  local iconset_dir="${WORK_TMP}/TongjiHUD.iconset"
  mkdir -p "${iconset_dir}"

  local pairs=(
    "16 icon_16x16.png"
    "32 icon_16x16@2x.png"
    "32 icon_32x32.png"
    "64 icon_32x32@2x.png"
    "128 icon_128x128.png"
    "256 icon_128x128@2x.png"
    "256 icon_256x256.png"
    "512 icon_256x256@2x.png"
    "512 icon_512x512.png"
    "1024 icon_512x512@2x.png"
  )
  local entry px name
  for entry in "${pairs[@]}"; do
    px="${entry%% *}"
    name="${entry#* }"
    sips -z "${px}" "${px}" "${base_png}" --out "${iconset_dir}/${name}" >/dev/null
  done

  iconutil -c icns "${iconset_dir}" -o "${RESOURCES_DIR}/TongjiHUD.icns"
}

generate_app_icon

if [[ "${BUNDLE_ENGINE:-0}" == "1" ]]; then
  runtime="${RESOURCES_DIR}/runtime"
  backend="${runtime}/backend"
  python_root="${backend}/.venv"
  test -f "${REPO_ROOT}/frontend/dist/index.html"
  mkdir -p "${runtime}/frontend" "${python_root}/bin" "${python_root}/lib"
  cp -R "${REPO_ROOT}/frontend/dist" "${runtime}/frontend/"
  (
    cd "${REPO_ROOT}/backend"
    /usr/bin/rsync -a --exclude='__pycache__' --exclude='*.pyc' --exclude='.DS_Store' \
      app alembic alembic.ini bin vendor "${backend}/"
    python="$(uv python find --managed-python 3.12)"
    base="$("${python}" -c 'import sys;print(sys.base_prefix)')"
    cp -L "${python}" "${python_root}/bin/python"
    /usr/bin/rsync -a --exclude='__pycache__' --exclude='site-packages' \
      "${base}/lib/python3.12" "${python_root}/lib/"
    uv export --frozen --no-dev --no-emit-project --output-file "${WORK_TMP}/requirements.txt" >/dev/null
    uv pip install --python "${python}" --link-mode copy --no-deps \
      --target "${WORK_TMP}/mac-packages" -r "${WORK_TMP}/requirements.txt"
    /usr/bin/rsync -a --exclude='/bin' --exclude='__pycache__' \
      "${WORK_TMP}/mac-packages/" "${python_root}/lib/python3.12/site-packages/"
    cd "${backend}"
    PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 "${python_root}/bin/python" -c 'import app.main, alembic, uvicorn, playwright'
  )
fi

if command -v codesign >/dev/null 2>&1; then
  codesign --force --deep --sign - "${APP_BUNDLE}" >/dev/null 2>&1
fi

"${BINARY_OUT}" --verify-build
