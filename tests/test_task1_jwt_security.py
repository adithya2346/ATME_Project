"""Task 1 regression tests: strict JWT secret validation, ephemeral dev flag, and no default credentials."""

from __future__ import annotations

from pathlib import Path

import pytest

from db import repository, session as db_session_mod

ROOT = Path(__file__).resolve().parents[1]


def test_jwt_secret_rejects_unset_in_all_modes_without_ephemeral_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENERGIX_JWT_SECRET", raising=False)
    monkeypatch.delenv("ENERGIX_ALLOW_EPHEMERAL_JWT", raising=False)
    for mode in ("development", "staging", "production", "test"):
        monkeypatch.setenv("ENERGIX_ENV", mode)
        with pytest.raises(RuntimeError):
            repository._jwt_secret()


def test_jwt_secret_rejects_short_and_placeholder_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENERGIX_ALLOW_EPHEMERAL_JWT", raising=False)
    bad_values = [
        "short-secret",
        "dev-ephemeral-jwt-secret-change-in-production",
        "replace-with-strong-random-jwt-secret-at-least-32-chars",
        "changeme-changeme-changeme-changeme-0000",
        "a" * 40,
    ]
    for mode in ("development", "production"):
        monkeypatch.setenv("ENERGIX_ENV", mode)
        for val in bad_values:
            monkeypatch.setenv("ENERGIX_JWT_SECRET", val)
            with pytest.raises(RuntimeError, match="ENERGIX_JWT_SECRET"):
                repository._jwt_secret()


def test_jwt_secret_ephemeral_fallback_only_with_dev_flag_and_random_per_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ENERGIX_JWT_SECRET", raising=False)
    monkeypatch.setenv("ENERGIX_ENV", "development")
    monkeypatch.setenv("ENERGIX_ALLOW_EPHEMERAL_JWT", "true")
    monkeypatch.setattr(repository, "_EPHEMERAL_JWT_SECRET", None, raising=False)

    first = repository._jwt_secret()
    second = repository._jwt_secret()
    assert first == second
    assert len(first) >= 32
    assert "dev-ephemeral" not in first.lower()

    # Resetting process cache simulates a new process generating a distinct secret.
    monkeypatch.setattr(repository, "_EPHEMERAL_JWT_SECRET", None, raising=False)
    other_proc = repository._jwt_secret()
    assert other_proc != first

    # Production and staging must still reject unset secret even if ephemeral flag is enabled.
    for strict_mode in ("production", "staging"):
        monkeypatch.setenv("ENERGIX_ENV", strict_mode)
        with pytest.raises(RuntimeError):
            repository._jwt_secret()


def test_no_default_db_password_in_code_or_env_example(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENERGIX_DATABASE_URL", raising=False)
    monkeypatch.delenv("ENERGIX_TEST_DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError):
        db_session_mod.get_database_url()

    db_py = (ROOT / "db" / "session.py").read_text(encoding="utf-8")
    assert "energix_dev_change_me" not in db_py

    env_ex = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "ENERGIX_DATABASE_URL=\n" in env_ex
    assert "ENERGIX_JWT_SECRET=\n" in env_ex
    assert "ENERGIX_API_KEY=\n" in env_ex
    assert "energix_dev_change_me" not in env_ex
    assert "replace-with-strong-random" not in env_ex

    compose_local = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "127.0.0.1:5432:5432" in compose_local
