"""The login page's local account list answers only on a local machine with a local database, never through a proxy."""
from types import SimpleNamespace

from app.core import dev_accounts
from app.core.config import settings


def request(host="127.0.0.1", headers=None):
    return SimpleNamespace(client=SimpleNamespace(host=host), headers=headers or {})


def test_only_local_environment_local_database_and_a_direct_local_request(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "local")
    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql+asyncpg://u:p@localhost:5432/onegemmy")
    assert dev_accounts._allowed(request()) is True
    assert dev_accounts._allowed(request(host="10.0.0.5")) is False
    assert dev_accounts._allowed(request(headers={"x-forwarded-for": "1.2.3.4"})) is False
    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql+asyncpg://u:p@db.example.com:5432/onegemmy")
    assert dev_accounts._allowed(request()) is False
    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql+asyncpg://u:p@localhost:5432/onegemmy")
    for env in ("staging", "production"):
        monkeypatch.setattr(settings, "ENVIRONMENT", env)
        assert dev_accounts._allowed(request()) is False
