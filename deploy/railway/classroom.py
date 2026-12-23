"""Run one isolated, synthetic classroom on a single Railway volume."""
import base64
import json
import os
import pwd
import re
import signal
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

import psycopg

DATA = Path("/data/pg17")
children = []


def run(*args):
    subprocess.run(args, check=True)


def start(*args, cwd="/app", **env):
    children.append(subprocess.Popen(args, cwd=cwd, env={**os.environ, **env}))


def check():
    for child in children:
        if child.poll() is not None:
            raise SystemExit(f"{child.args[0]} exited with status {child.returncode}")


def wait_ready(url):
    for _ in range(90):
        check()
        try:
            with urlopen(url, timeout=3) as response:
                if response.status == 200:
                    return
        except (OSError, URLError):
            time.sleep(1)
    raise SystemExit("Startup timed out at " + url)


def main():
    if not os.path.ismount("/data"):
        raise SystemExit("Mount a persistent volume at /data before starting.")
    config = json.loads(os.environ.pop("DG_CONFIG"))
    for field in ("DASHBOARD", "SHOP"):
        if not re.fullmatch(r"https://[a-z0-9.-]+[.][a-z]{2,63}", config[field]):
            raise SystemExit("Invalid website URL.")
    for key, value in config.items():
        if key not in ("DASHBOARD", "SHOP", "DATAGHOR_SCAN_CONNECTIONS") and not re.fullmatch("[a-f0-9]{32,64}", value):
            raise SystemExit("Invalid classroom secret.")
    user = pwd.getpwnam("dataghor")
    DATA.mkdir(mode=0o700, exist_ok=True)
    os.chown(DATA, user.pw_uid, user.pw_gid)
    os.setgroups([])
    os.setgid(user.pw_gid)
    os.setuid(user.pw_uid)
    os.environ.update(HOME="/tmp", PGHOST="/tmp", PGUSER="dataghor", PGDATABASE="postgres")
    if not (DATA / "PG_VERSION").exists():
        run("initdb", "-D", DATA, "--auth-local=trust", "--auth-host=scram-sha-256",
            "--encoding=UTF8", "--locale=C.UTF-8", "--no-instructions")
    start("postgres", "-D", DATA, "-k", "/tmp", "-h", "127.0.0.1",
          "-c", "shared_buffers=16MB", "-c", "max_connections=45", "-c", "max_wal_size=128MB",
          "-c", "min_wal_size=32MB", "-c", "work_mem=1MB", "-c", "jit=off")
    for _ in range(60):
        check()
        if subprocess.run(["pg_isready", "-q"], check=False).returncode == 0:
            break
        time.sleep(1)
    with psycopg.connect(autocommit=True) as db:
        for name in ("dataghor", "dhaka", "helper"):
            if not db.execute("SELECT 1 FROM pg_database WHERE datname=%s", (name,)).fetchone():
                db.execute("CREATE DATABASE " + name)
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='helper'").fetchone():
            db.execute("CREATE ROLE helper LOGIN CREATEROLE")
        db.execute("ALTER DATABASE helper OWNER TO helper")
        for role, key in (("helper", "HELPER_DB_PASSWORD"), ("dataghor", "DATAGHOR_POSTGRES_PASSWORD")):
            statement = db.execute("SELECT format('ALTER ROLE %%I PASSWORD %%L', %s::text, %s::text)",
                                   (role, config[key])).fetchone()[0]
            db.execute(statement)
    start("redis-server", "--bind", "127.0.0.1", "--save", "", "--dir", "/tmp")
    base = "postgresql+psycopg://dataghor:" + config["DATAGHOR_POSTGRES_PASSWORD"] + "@127.0.0.1:5432/"
    tenant = "608be045-264a-4ff3-b335-39c63f1bbde0"
    reader = "postgresql+psycopg://helper_scanner:" + config["HELPER_SCANNER_PASSWORD"] + "@127.0.0.1:5432/helper"
    common = {"DATAGHOR_PAIRING_SECRET": config["DATAGHOR_PAIRING_SECRET"], "DATAGHOR_SESSION_NAMESPACE": "dg_rail"}
    start("node", "server.js", cwd="/shop", PORT="3001", HOSTNAME="127.0.0.1", **common,
          HELPER_PUBLIC_ORIGIN=config["SHOP"], DATAGHOR_DASHBOARD_ORIGIN=config["DASHBOARD"],
          DATAGHOR_API_ORIGIN="http://127.0.0.1:8000", HELPER_SYNC_ENABLED="true",
          HELPER_SECRET=config["HELPER_SECRET"], HELPER_SCANNER_PASSWORD=config["HELPER_SCANNER_PASSWORD"],
          DATAGHOR_TENANT_ID=tenant, DATAGHOR_PARTNER_ID="03ed9e34-b47c-4844-a91e-ee8f41e2c122",
          DATABASE_URL="postgresql://helper:" + config["HELPER_DB_PASSWORD"] + "@127.0.0.1:5432/helper")
    wait_ready("http://127.0.0.1:3001/api/customers")
    os.environ.update(**common, DATAGHOR_DEMO_MODE="true", DATAGHOR_SECURE_COOKIES="true",
                      DATAGHOR_PUBLIC_ORIGIN=config["DASHBOARD"], DATAGHOR_MAIN_DB=base+"dataghor",
                      DATAGHOR_DHAKA_DB=base+"dhaka", DATAGHOR_REDIS_URL="redis://127.0.0.1:6379/0",
                      DATAGHOR_SCAN_CONNECTIONS=json.dumps({tenant: {
                          "dsn": reader, "schema_name": "public", "table_name": "scan_customer_profiles"}}))
    for key in ("SESSION_SECRET", "BACKUP_KEY", "RECEIPT_KEY", "VAULT_KEY", "ADMIN_PASSWORD", "REVIEWER_PASSWORD"):
        os.environ["DATAGHOR_" + key] = config["DATAGHOR_" + key]
    run(sys.executable, "-m", "app.manage", "migrate")
    run(sys.executable, "-m", "app.manage", "seed")
    run(sys.executable, "fixture.py")
    start("uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000", "--no-access-log")
    start(sys.executable, "-m", "app.manage", "worker")
    wait_ready("http://127.0.0.1:8000/api/v1/health")
    auth = base64.b64encode(("demo:" + config["CLASSROOM_PASSWORD"]).encode()).decode()
    start("caddy", "run", "--config", "/app/Caddyfile", SITE=":" + os.environ.get("PORT", "8080"),
          CLASSROOM_AUTH=auth, DASHBOARD=config["DASHBOARD"], SHOP=config["SHOP"])
    while True:
        check()
        time.sleep(1)


def stop(*_):
    raise SystemExit(0)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    try:
        main()
    finally:
        for proc in reversed(children):
            if proc.poll() is None:
                proc.send_signal(signal.SIGINT if proc.args[0] == "postgres" else signal.SIGTERM)
        for proc in children:
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
