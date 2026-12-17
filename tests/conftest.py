"""Pytest session configuration: supply a unique ephemeral JWT signing key per test run when unset."""

from __future__ import annotations

import os
import secrets

if not os.getenv("ENERGIX_JWT_SECRET"):
    os.environ["ENERGIX_JWT_SECRET"] = secrets.token_urlsafe(48)

if not os.getenv("ENERGIX_DATABASE_URL") and os.getenv("ENERGIX_TEST_DATABASE_URL"):
    os.environ["ENERGIX_DATABASE_URL"] = os.environ["ENERGIX_TEST_DATABASE_URL"]
