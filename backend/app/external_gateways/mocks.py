"""Deterministic offline mock gateways for CI and Day-0 development (ADR-005 / Q-2)."""

from __future__ import annotations

import hashlib
from urllib.parse import urlencode

from app.external_gateways.interfaces import OAuthIdentity
from app.persistence.models import FIXED_ROLE_CODES


class MockOAuthProvider:
    """Local Mock OAuth2 adapter producing deterministic synthetic campus identities."""

    def build_authorize_url(self, state: str) -> str:
        query = urlencode({"code": "mock:demo-student:示例同学:user", "state": state})
        return f"/api/v1/auth/callback?{query}"

    def exchange_code(self, code: str) -> OAuthIdentity:
        parts = code.split(":")
        if len(parts) < 3 or parts[0] != "mock" or not parts[1].strip() or not parts[2].strip():
            raise ValueError("Invalid mock OAuth authorization code")
        campus_uid = parts[1].strip()
        display_name = parts[2].strip()[:64]
        if len(parts) >= 4 and parts[3].strip():
            raw_roles = tuple(r.strip() for r in parts[3].split(",") if r.strip())
            if any(r not in FIXED_ROLE_CODES for r in raw_roles):
                raise ValueError("Unknown role in mock OAuth code")
            roles = raw_roles
        else:
            roles = ("user",)
        return OAuthIdentity(
            campus_uid=campus_uid,
            display_name=display_name,
            initial_roles=roles,
        )


class MockModelGateway:
    """Deterministic local embedding generator returning unit-norm fixed-dimension vectors."""

    def __init__(self, dim: int = 1536) -> None:
        self.dim = dim

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            digest = hashlib.sha256(text.encode("utf-8")).digest()
            vec = [((digest[i % len(digest)] / 255.0) - 0.5) for i in range(self.dim)]
            norm = sum(x * x for x in vec) ** 0.5 or 1.0
            vectors.append([x / norm for x in vec])
        return vectors


class InMemoryObjectStorageGateway:
    """In-memory snapshot store for offline unit and integration tests."""

    def __init__(self, bucket: str = "campus-snapshots") -> None:
        self.bucket = bucket
        self._store: dict[str, bytes] = {}

    def put_bytes(self, object_key: str, data: bytes, content_type: str) -> str:
        _ = content_type
        uri = f"s3://{self.bucket}/{object_key.lstrip('/')}"
        self._store[uri] = data
        return uri

    def get_bytes(self, storage_uri: str) -> bytes:
        if storage_uri not in self._store:
            raise KeyError(f"Snapshot not found: {storage_uri}")
        return self._store[storage_uri]
