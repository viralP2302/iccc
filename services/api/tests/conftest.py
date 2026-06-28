"""Shared pytest fixtures and test environment setup.

Required secrets are injected here BEFORE any ``app`` module is imported,
because ``app.config.Settings`` validators raise if they are missing. The
dummy ``DATABASE_URL`` is only used to build the SQLAlchemy engine object;
no real connection is opened during unit tests.
"""
from __future__ import annotations

import os

os.environ.setdefault("POSTGRES_PASSWORD", "test-postgres-password")
os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg2://test:test@localhost:5432/test"
)
os.environ.setdefault("API_SECRET_KEY", "test-api-secret-key")
os.environ.setdefault("IAM_SKILL_SECRET", "test-iam-skill-secret")
