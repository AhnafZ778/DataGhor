import os
from contextlib import contextmanager
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core import db, demo
from app.core.config import settings
from app.core.contracts import Services
from app.features.storage_retention.runtime import register as register_storage
from app.features.storage_retention.runtime import seed
from app.main import app, build_services
from app.manage import seed as seed_all


@pytest.fixture
def isolated_databases(monkeypatch):
    if not os.environ.get("DATAGHOR_MAIN_DB") or not os.environ.get("DATAGHOR_DHAKA_DB"):
        pytest.skip("Run the storage integration tests using Docker Compose.")
    monkeypatch.setenv("DATAGHOR_DEMO_MODE", "true")
    monkeypatch.setenv("DATAGHOR_SECURE_COOKIES", "false")
    monkeypatch.setenv("DATAGHOR_SESSION_SECRET", "s" * 32)
    monkeypatch.setenv("DATAGHOR_BACKUP_KEY", "11" * 32)
    monkeypatch.setenv("DATAGHOR_RECEIPT_KEY", "22" * 32)
    monkeypatch.setenv("DATAGHOR_VAULT_KEY", "33" * 32)
    settings.cache_clear()

    schema = "dg_test_" + uuid4().hex
    test_engines = {}
    roots = {}
    try:
        for target, url, metadata in (
            ("main", settings().main_db, db.MainBase.metadata),
            ("dhaka", settings().dhaka_db, db.DhakaBase.metadata),
        ):
            roots[target] = root = create_engine(url)
            with root.begin() as connection:
                connection.execute(text(f'CREATE SCHEMA "{schema}"'))
            test_engines[target] = test_engine = create_engine(
                url,
                connect_args={"options": f"-csearch_path={schema}"},
            )
            metadata.create_all(test_engine)
        monkeypatch.setattr(db, "engine", test_engines.__getitem__)
        db.sessions.cache_clear()
        yield
    finally:
        db.sessions.cache_clear()
        settings.cache_clear()
        for engine in test_engines.values():
            engine.dispose()
        for root in roots.values():
            with root.begin() as connection:
                connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
            root.dispose()


@pytest.fixture
def storage_demo(isolated_databases):
    demo.seed_foundation()
    seed()
    services = Services()
    register_storage(services)
    with app_with_services(services) as client:
        yield client, services


@pytest.fixture
def project_demo(isolated_databases):
    services = build_services()
    seed_all()
    with app_with_services(services) as client:
        yield client, services


@contextmanager
def app_with_services(services):
    previous = app.state.services
    app.state.services = services
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.state.services = previous


@pytest.fixture(autouse=True)
def offline_providers(monkeypatch):
    """Provider tests set their own local transports, independent of the operator's keys."""
    for name in (
        "OPENROUTER_API_KEY", "RESEND_API_KEY", "DATAGHOR_RESEND_FROM", "DATAGHOR_RESEND_DEMO_RECIPIENT",
        "DATAGHOR_SUPABASE_URL", "DATAGHOR_SUPABASE_PUBLISHABLE_KEY", "DATAGHOR_SUPABASE_DESTINATIONS",
    ):
        monkeypatch.delenv(name, raising=False)
    settings.cache_clear()
    yield
    settings.cache_clear()
