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
  if ! command -v python3 >/dev/null 2>&1 \
    || ! command -v sips >/dev/null 2>&1 \
    || ! command -v iconutil >/dev/null 2>&1; then
    return 0
  fi

  local base_png="${WORK_TMP}/icon_256.png"
  local iconset_dir="${WORK_TMP}/TongjiHUD.iconset"
  mkdir -p "${iconset_dir}"

  python3 - "${base_png}" <<'PY'
import math
import struct
import sys
import zlib

out_path = sys.argv[1]
size = 256
half = size / 2.0
rows = bytearray()

for y in range(size):
    rows.append(0)
    dy = y + 0.5 - half
    for x in range(size):
        dx = x + 0.5 - half
        nx = abs(dx) / (half - 16.0)
        ny = abs(dy) / (half - 16.0)
        # Superellipse squircle background
        sq = (nx ** 5.0) + (ny ** 5.0)
        if sq > 1.0:
            rows.extend((0, 0, 0, 0))
            continue

        # Dark Agent-HUD chassis (#1f1f1f) with subtle hairline border
        r, g, b, a = 31, 31, 31, 255
        if sq > 0.90:
            r, g, b = 64, 64, 68

        # Top camera-notch island silhouette
        if -54.0 <= dx <= 54.0 and -102.0 <= dy <= -64.0:
            r, g, b = 0, 0, 0

        # Circular vital ring centered below notch
        ry = dy - 16.0
        dist = math.hypot(dx, ry)
        if 48.0 <= dist <= 64.0:
            angle = math.degrees(math.atan2(ry, dx))
            if -120.0 <= angle <= 150.0:
                r, g, b = 61, 220, 132  # #3ddc84 emerald ok
            else:
                r, g, b = 58, 58, 62

        # Center status beacon (#0a84ff)
        if dist <= 16.0:
            r, g, b = 10, 132, 255

        # Top-right amber indicator dot (#ffd23f) inside notch
        if math.hypot(dx - 32.0, dy + 83.0) <= 7.0:
            r, g, b = 255, 210, 63

        rows.extend((r, g, b, a))

def chunk(tag: bytes, data: bytes) -> bytes:
    body = tag + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
idat = zlib.compress(bytes(rows), level=6)
png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
with open(out_path, "wb") as fp:
    fp.write(png)
PY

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
    sips -z "${px}" "${px}" "${base_png}" --out "${iconset_dir}/${name}" >/dev/null 2>&1
  done

  iconutil -c icns "${iconset_dir}" -o "${RESOURCES_DIR}/TongjiHUD.icns" >/dev/null 2>&1
}

if ! generate_app_icon; then
  echo "warn: app icon generation skipped (non-fatal)" >&2
fi

if command -v codesign >/dev/null 2>&1; then
  codesign --force --deep --sign - "${APP_BUNDLE}" >/dev/null 2>&1
fi

"${BINARY_OUT}" --verify-build
