"""Run browser acceptance against a fresh PostgreSQL database and real app processes."""

import argparse
import os
import shutil
import socket
import subprocess
import sys
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from uuid import uuid4

import httpx
import psycopg
from app.database.store import Database
from app.integrations.rds3.mock_server import Handler
from cryptography.fernet import Fernet
from psycopg import sql
from psycopg.conninfo import make_conninfo

from scripts.dev import ROOT, provision, seed


def available_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for(url, processes):
    deadline = monotonic() + 25
    with httpx.Client(timeout=1, trust_env=False) as client:
        while monotonic() < deadline:
            if any(process.poll() is not None for process in processes):
                raise RuntimeError("a test process exited")
            try:
                if client.get(url).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            sleep(0.2)
    raise RuntimeError("test service did not become ready")


def run_stack(database_dsn, api_user, worker_user, password, screenshots):
    with TemporaryDirectory(prefix="nsu-e2e-", dir=ROOT) as path:
        scratch = Path(path)
        offline = scratch / "mock-offline"

        class FixtureHandler(Handler):
            def do_GET(self):
                if offline.exists():
                    self.send_error(503)
                    return
                super().do_GET()

        with ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler) as mock:
            thread = Thread(target=mock.serve_forever, daemon=True)
            thread.start()
            try:
                return run_browser(
                    mock.server_port,
                    offline,
                    database_dsn,
                    api_user,
                    worker_user,
                    password,
                    screenshots,
                    scratch,
                )
            finally:
                mock.shutdown()
                thread.join(timeout=3)


def run_browser(mock_port, offline, database_dsn, api_user, worker_user, password, screenshots, scratch):
    api_port, web_port = available_port(), available_port()
    api_url, web_url = f"http://127.0.0.1:{api_port}", f"http://127.0.0.1:{web_port}"
    env = {
        **{
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("NSU_", "VITE_")) or key == "NSU_CHROMIUM"
        },
        "VITE_API_ORIGIN": "",
        "VITE_SUPABASE_URL": "",
        "VITE_SUPABASE_PUBLISHABLE_KEY": "",
        "NSU_ENVIRONMENT": "test",
        "NSU_DEMO_AUTH": "true",
        "NSU_AI_PROVIDER": "synthetic",
        "NSU_API_PROXY": api_url,
        "NSU_RDS3_MOCK_PORT": str(mock_port),
        "NSU_DATABASE_URL": make_conninfo(database_dsn, user=api_user, password=password),
        "NSU_WORKER_DATABASE_URL": make_conninfo(database_dsn, user=worker_user, password=password),
        "NSU_CREDENTIAL_KEYS": '["' + Fernet.generate_key().decode() + '"]',
        "NSU_E2E_URL": web_url,
        "NSU_E2E_MOCK_SWITCH": str(offline),
        "NSU_SCREENSHOTS_DIR": str(screenshots),
        "PYTHONPATH": str(ROOT / "backend"),
    }
    if not env.get("NSU_CHROMIUM") and (system := shutil.which("chromium")):
        env["NSU_CHROMIUM"] = system
    database = Database(env["NSU_DATABASE_URL"])
    database.open()
    try:
        seed(database, full=True)
    finally:
        database.close()
    subprocess.run(["npm", "run", "build"], cwd=ROOT / "frontend", env=env, check=True)
    commands = [
        (
            scratch,
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(api_port),
                "--no-access-log",
            ],
        ),
        (scratch, [sys.executable, "-m", "app.jobs.worker"]),
        (
            ROOT / "frontend",
            [
                "node",
                "node_modules/vite/bin/vite.js",
                "preview",
                "--host",
                "127.0.0.1",
                "--port",
                str(web_port),
                "--strictPort",
            ],
        ),
    ]
    processes = []
    with (scratch / "services.log").open("w+") as logs:
        try:
            for cwd, command in commands:
                processes.append(subprocess.Popen(command, cwd=cwd, env=env, stdout=logs, stderr=logs))
            wait_for(api_url + "/ready", processes)
            wait_for(web_url + "/api/v1/capabilities", processes)
            return subprocess.run(["npm", "run", "e2e"], cwd=ROOT / "frontend", env=env).returncode
        except RuntimeError:
            logs.seek(0)
            print(logs.read()[-3000:], file=sys.stderr)
            raise
        finally:
            for process in processes:
                if process.poll() is None:
                    process.terminate()
            for process in processes:
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", type=Path, default=ROOT / "ui-previews")
    args = parser.parse_args()
    if not (dsn := os.getenv("NSU_TEST_DATABASE_URL")):
        parser.error("Set NSU_TEST_DATABASE_URL to a disposable PostgreSQL admin connection")
    screenshots = args.screenshots.resolve()
    screenshots.mkdir(parents=True, exist_ok=True)
    suffix = uuid4().hex[:9]
    name, api, worker = (f"nsu_e2e_{kind}_{suffix}" for kind in ("db", "api", "worker"))
    password = uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            target = make_conninfo(dsn, dbname=name)
            with psycopg.connect(target) as connection:
                provision(connection, api, worker, password, password)
            code = run_stack(target, api, worker, password, screenshots)
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
            for login in (api, worker):
                admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(login)))
    raise SystemExit(code)


if __name__ == "__main__":
    main()
