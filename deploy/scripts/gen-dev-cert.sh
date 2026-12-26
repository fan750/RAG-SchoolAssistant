#!/usr/bin/env sh
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
CERT_DIR="${SCRIPT_DIR}/../certs"
mkdir -p "${CERT_DIR}"

if command -v mkcert >/dev/null 2>&1; then
  mkcert -cert-file "${CERT_DIR}/localhost.crt" -key-file "${CERT_DIR}/localhost.key" localhost 127.0.0.1
  echo "Generated trusted local dev certificate with mkcert in ${CERT_DIR}."
  exit 0
fi

openssl req -x509 -nodes -days 30 -newkey rsa:2048 \
  -keyout "${CERT_DIR}/localhost.key" \
  -out "${CERT_DIR}/localhost.crt" \
  -subj "/CN=localhost" \
  -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"
echo "Generated self-signed local certificate in ${CERT_DIR}."
