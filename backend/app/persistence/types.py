"""Dialect-adaptive SQLAlchemy column types for PostgreSQL 16 + pgvector and SQLite tests."""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator, TypeEngine


class JsonbType(TypeDecorator[Any]):
    """Uses native JSONB on PostgreSQL and JSON on SQLite."""

    impl = sa.JSON
    cache_ok = True

    def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[Any]:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(postgresql.JSONB(astext_type=sa.Text()))
        return dialect.type_descriptor(sa.JSON())


class TsVectorType(TypeDecorator[str]):
    """Uses native TSVECTOR on PostgreSQL and TEXT on SQLite."""

    impl = sa.Text
    cache_ok = True

    def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[Any]:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(postgresql.TSVECTOR())
        return dialect.type_descriptor(sa.Text())


class EmbeddingVector(TypeDecorator[Any]):
    """Uses pgvector VECTOR(dim) on PostgreSQL and JSON array on SQLite."""

    impl = sa.JSON
    cache_ok = True

    def __init__(self, dim: int = 1536) -> None:
        super().__init__()
        self.dim = dim

    def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[Any]:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Vector(self.dim))
        return dialect.type_descriptor(sa.JSON())
