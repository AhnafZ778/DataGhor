import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    monkeypatch.setenv("DATAGHOR_SESSION_SECRET", "x" * 32)
    monkeypatch.setenv("DATAGHOR_DEMO_MODE", "false")
    monkeypatch.setenv("DATAGHOR_SECURE_COOKIES", "true")
    settings.cache_clear()
    yield
    settings.cache_clear()


def test_session_requires_authentication_and_disables_fixtures_by_default():
    with TestClient(app) as client:
        assert client.get("/api/v1/session").status_code == 401
        assert client.post("/api/v1/session/demo/customer").status_code == 404


def test_demo_role_cookie_is_signed_and_clears_at_sign_out(monkeypatch):
    monkeypatch.setenv("DATAGHOR_DEMO_MODE", "true")
    monkeypatch.setenv("DATAGHOR_SECURE_COOKIES", "false")
    with TestClient(app) as client:
        response = client.post("/api/v1/session/demo/customer")
        assert response.status_code == 200
        assert "HttpOnly" in response.headers["set-cookie"]
        assert client.get("/api/v1/session").json()["role"] == "customer"
        assert client.delete("/api/v1/session").status_code == 204
        assert client.get("/api/v1/session").status_code == 401
        assert client.get("/api/v1/session", headers={"Cookie": "dataghor_session=forged"}).status_code == 401
