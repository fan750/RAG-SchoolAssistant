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


def clamp_byte(val: float) -> int:
    return max(0, min(255, int(round(val))))


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def rounded_box_sdf(px: float, py: float, cx: float, cy: float, hx: float, hy: float, radius: float) -> float:
    qx = abs(px - cx) - (hx - radius)
    qy = abs(py - cy) - (hy - radius)
    return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - radius


# Vertical right-edge HUD pill geometry (centered vertically, anchored near right edge)
pill_cx = 80.0
pill_cy = 0.0
pill_hx = 18.0
pill_hy = 68.0
pill_radius = 12.0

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
        r, g, b, a = 31.0, 31.0, 31.0, 255
        if sq > 0.90:
            r, g, b = 64.0, 64.0, 68.0

        # Outward ambient glow from the right-edge vertical HUD pill (#3ddc84 -> #0a84ff)
        pill_d = rounded_box_sdf(dx, dy, pill_cx, pill_cy, pill_hx, pill_hy, pill_radius)
        t_grad = max(0.0, min(1.0, (dy + pill_hy) / (2.0 * pill_hy)))
        grad_r = lerp(61.0, 10.0, t_grad)
        grad_g = lerp(220.0, 132.0, t_grad)
        grad_b = lerp(132.0, 255.0, t_grad)

        if 0.0 < pill_d < 34.0:
            glow = ((1.0 - pill_d / 34.0) ** 2.2) * 0.42
            r = lerp(r, grad_r, glow)
            g = lerp(g, grad_g, glow)
            b = lerp(b, grad_b, glow)

        # Circular vital ring shifted slightly left to pair with right-edge vertical HUD pill
        rx = dx + 22.0
        ry = dy
        dist = math.hypot(rx, ry)
        if 46.0 <= dist <= 62.0:
            angle = math.degrees(math.atan2(ry, rx))
            if -120.0 <= angle <= 150.0:
                r, g, b = 61.0, 220.0, 132.0  # #3ddc84 emerald ok
            else:
                r, g, b = 58.0, 58.0, 62.0

        # Center status beacon (#0a84ff) with subtle halo
        if 15.0 < dist <= 26.0:
            beacon_glow = ((1.0 - (dist - 15.0) / 11.0) ** 2.0) * 0.30
            r = lerp(r, 10.0, beacon_glow)
            g = lerp(g, 132.0, beacon_glow)
            b = lerp(b, 255.0, beacon_glow)
        elif dist <= 15.0:
            r, g, b = 10.0, 132.0, 255.0

        # Right-edge vertical glowing HUD pill (#111216 obsidian body + specular rim + vertical gradient spine)
        if pill_d <= 0.0:
            r, g, b = 17.0, 18.0, 22.0
            # Specular hairline border on outer perimeter of pill
            if pill_d > -2.0:
                r = lerp(r, grad_r, 0.55)
                g = lerp(g, grad_g, 0.55)
                b = lerp(b, grad_b, 0.55)

            # Vertical luminous spine on right edge of pill (#3ddc84 -> #0a84ff)
            if dx >= pill_cx + pill_hx - 7.5 and -56.0 <= dy <= 56.0:
                r, g, b = grad_r, grad_g, grad_b

            # Top emerald status jewel dot inside pill
            if math.hypot(dx - (pill_cx - 2.0), dy + 44.0) <= 5.5:
                r, g, b = 61.0, 220.0, 132.0

            # Compact vertical glyph ticks inside pill
            if abs(dx - (pill_cx - 2.0)) <= 2.2 and (
                (-24.0 <= dy <= -11.0)
                or (-5.0 <= dy <= 8.0)
                or (14.0 <= dy <= 27.0)
            ):
                r, g, b = 229.0, 229.0, 234.0

            # Bottom electric-blue micro badge inside pill
            if abs(dx - (pill_cx - 2.0)) <= 6.0 and 41.0 <= dy <= 50.0:
                r, g, b = 10.0, 132.0, 255.0

        rows.extend((clamp_byte(r), clamp_byte(g), clamp_byte(b), a))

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
