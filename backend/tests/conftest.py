import os
from uuid import uuid4

import httpx
import psycopg
import pytest
from app.core.config import Settings
from app.database.store import Database
from app.jobs.worker import Worker
from app.main import create_app
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from scripts.dev import provision, seed


@pytest.fixture(scope="session")
def database_urls():
    admin_url = os.getenv("NSU_TEST_DATABASE_URL")
    if not admin_url:
        if os.getenv("NSU_REQUIRE_DB_TESTS") == "true":
            pytest.fail("NSU_TEST_DATABASE_URL is required")
        pytest.skip("NSU_TEST_DATABASE_URL is unset; PostgreSQL workflow test")
    token = uuid4().hex[:10]
    database, api_login, worker_login = (f"test_nsu_{suffix}_{token}" for suffix in ("db", "api", "worker"))
    password = uuid4().hex
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
        try:
            isolated_url = make_conninfo(admin_url, dbname=database)
            with psycopg.connect(isolated_url) as connection:
                provision(connection, api_login, worker_login, password, password)
            yield (
                make_conninfo(isolated_url, user=api_login, password=password),
                make_conninfo(isolated_url, user=worker_login, password=password),
                isolated_url,
            )
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database)))
            for name in (api_login, worker_login):
                admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(name)))


@pytest.fixture
def setup(database_urls):
    api_url, worker_url, admin_url = database_urls
    return Settings(
        _env_file=None,
        environment="test",
        demo_auth=True,
        ai_provider="synthetic",
        database_url=api_url,
        worker_database_url=worker_url,
        credential_keys=[Fernet.generate_key().decode()],
    ), admin_url


@pytest.fixture
def demo(setup):
    settings, admin_url = setup
    transport = httpx.MockTransport(lambda _: httpx.Response(503))
    with httpx.Client(transport=transport, follow_redirects=False) as http:
        api = create_app(settings, http=http)
        with TestClient(api) as client:
            seed(api.state.db)
            worker_db = Database(settings.worker_database_url.get_secret_value())
            worker_db.open()
            try:
                yield client, api.state.db, Worker(worker_db, settings, http), admin_url
            finally:
                worker_db.close()
