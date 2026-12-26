"""Protocol contracts for DES-11 external gateways (OAuth2, LLM/Embedding, Object Storage)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class OAuthIdentity:
    campus_uid: str
    display_name: str
    initial_roles: tuple[str, ...]


class OAuthProvider(Protocol):
    def build_authorize_url(self, state: str) -> str: ...

    def exchange_code(self, code: str) -> OAuthIdentity: ...


class ModelGateway(Protocol):
    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


class ObjectStorageGateway(Protocol):
    def put_bytes(self, object_key: str, data: bytes, content_type: str) -> str: ...

    def get_bytes(self, storage_uri: str) -> bytes: ...
