"""Provision an isolated Padma source and run the two presentation sites."""

import argparse
import getpass
import json
import os
import re
import shutil
import signal
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from secrets import token_hex
from urllib.parse import quote, unquote, urlsplit

import present
from env_profiles import Profile, migrate, run_compose

try:
    import certifi
    import psycopg
    from psycopg import sql
    from psycopg.types.json import Jsonb
except ImportError:
    interpreter = present.ROOT / "backend/.venv/bin/python"
    if interpreter.exists() and Path(sys.executable).absolute() != interpreter:
        os.execv(interpreter, [str(interpreter), *sys.argv])
    raise SystemExit(
        "Install the backend dependencies with cd backend && uv sync --frozen first."
    ) from None

ROOT = present.ROOT
PRISMA_HOST = "db.prisma.io"
# The public CA bundle inside the API and worker images. Prisma uses a public certificate.
IMAGE_CA = "/etc/ssl/certs/ca-certificates.crt"
READ = """
SELECT json_build_object(
  'customers', (SELECT json_agg(c ORDER BY id) FROM
    (SELECT id,name,city,email,address,disputed FROM customers WHERE erased_at IS NULL) c),
  'orders', (SELECT json_agg(o ORDER BY id) FROM
    (SELECT id,customer_id,amount,ordered_on FROM orders
     WHERE customer_id IN (SELECT id FROM customers WHERE erased_at IS NULL)) o))
"""
COPY = """
INSERT INTO customers(id,name,city,email,address,disputed)
SELECT * FROM jsonb_to_recordset(%s) AS c(id int,name text,city text,email text,address text,disputed bool)
"""
ORDERS = """
INSERT INTO orders(id,customer_id,amount,ordered_on)
SELECT * FROM jsonb_to_recordset(%s) AS o(id int,customer_id int,amount int,ordered_on date)
"""


def snapshot():
    # One database snapshot, active business rows only, no session or credential tables.
    raw = subprocess.check_output(
        [
            "docker",
            "exec",
            "dg-present-shop-db-1",
            "psql",
            "-XAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "helper",
            "-c",
            READ,
        ],
        text=True,
    )
    data = json.loads(raw)
    if not data["customers"] or any(
        not c["email"].endswith("@padma.example") for c in data["customers"]
    ):
        raise SystemExit("Use the synthetic Padma presentation database only.")
    return data


def provision(connection, data, app_password, reader_password, *, roles):
    with connection.transaction():
        connection.execute("SET LOCAL lock_timeout = '5s'")
        # If a previous run committed but the client lost its reply, recover only with
        # that installation's private settings. Never adopt an unrelated schema.
        fingerprint = sha256((app_password + reader_password).encode()).hexdigest()
        if connection.execute("SELECT to_regnamespace('padma_source')").fetchone()[0]:
            exists = connection.execute(
                "SELECT to_regclass('padma_source.installation')"
            ).fetchone()[0]
            if (
                exists
                and connection.execute(
                    "SELECT 1 FROM padma_source.installation WHERE fingerprint=%s",
                    (fingerprint,),
                ).fetchone()
            ):
                return False
            raise SystemExit(
                "A different padma_source already exists. No database changes were made."
            )
        connection.execute(
            (ROOT / "scripts/padma-source.sql").read_text(), prepare=False
        )
        if roles:
            # Prisma Postgres does not allow custom roles. Only the local rehearsal has them.
            for role, secret in [
                ("padma_app", app_password),
                ("dataghor_reader", reader_password),
            ]:
                connection.execute(
                    sql.SQL("CREATE ROLE {} LOGIN NOINHERIT PASSWORD {}").format(
                        sql.Identifier(role), sql.Literal(secret)
                    )
                )
            connection.execute(
                (ROOT / "scripts/padma-roles.sql").read_text(), prepare=False
            )
        connection.execute(COPY, (Jsonb(data["customers"]),))
        connection.execute(ORDERS, (Jsonb(data["orders"] or []),))
        if connection.execute(READ).fetchone()[0] != data:
            raise SystemExit(
                "Source comparison failed. The database transaction was rolled back."
            )
        connection.execute("INSERT INTO installation VALUES (%s)", (fingerprint,))
        return True


def parse_connection(value):
    """Accept the direct Prisma Postgres string only. Never echo any part of it."""
    try:
        url = urlsplit(value.strip().strip("'\""))
        host, port = url.hostname, url.port or 5432
    except ValueError:
        host = port = None
    if (
        not host
        or url.scheme not in {"postgres", "postgresql"}
        or (host, port, url.path) != (PRISMA_HOST, 5432, "/postgres")
        or not re.fullmatch(r"[A-Za-z0-9_.-]+", unquote(url.username or ""))
        or not url.password
    ):
        raise SystemExit(
            f"Use the direct connection string from Prisma Console. Its host is {PRISMA_HOST}, "
            "with connection pooling turned off."
        )
    return unquote(url.username), unquote(url.password)


def target():
    if not sys.stdin.isatty():
        raise SystemExit(
            "Run setup in a private terminal so the connection strings can be hidden."
        )
    print("Create two direct connection strings in Prisma Console, one for each app.")
    app = parse_connection(getpass.getpass("Padma Market connection string (hidden) "))
    reader = parse_connection(getpass.getpass("DataGhor connection string (hidden) "))
    return app, reader


def connection_error(exc):
    # Driver messages can include connection parameters. Show fixed guidance only.
    details = str(exc).lower()
    if "certificate" in details or "sslrootcert" in details:
        return "Could not verify the Prisma Postgres certificate. Check the system clock and network."
    if "password authentication failed" in details or exc.sqlstate == "28P01":
        return "Prisma Postgres rejected the login. Create a new connection string and check its password."
    if "translate host name" in details or "name resolution" in details:
        return f"Cannot resolve the host {PRISMA_HOST}. Check DNS and network access."
    if any(
        word in details for word in ("timeout", "timed out", "refused", "unreachable")
    ):
        return "Cannot reach Prisma Postgres. Check network access to port 5432."
    return "Prisma Postgres connection failed before setup. Check the connection string and database status."


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--local",
        action="store_true",
        help="Test the migration against isolated local PostgreSQL",
    )
    mode.add_argument(
        "--prisma",
        action="store_true",
        help="Use a dedicated Prisma Postgres database",
    )
    mode.add_argument(
        "--fresh", action="store_true",
        help="Use the separate local rehearsal on 14003 and 3005. Reuse its data on later starts.",
    )
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--no-build", action="store_true")
    args = parser.parse_args()
    hosted = args.prisma
    project, n = ("dg-cloud", 2) if hosted else ("dg-import", 1)
    if args.fresh:
        project, n = "dg-fresh", 3
    migrate(ROOT)
    mode = project.removeprefix("dg-")
    cfg = Profile(ROOT, mode)
    pending = Profile(ROOT, mode + "_pending")
    clean = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(
            (
                "DATAGHOR_",
                "HELPER_",
                "PADMA_",
                "STRIPE_",
                "OPENROUTER_",
                "RESEND_",
                "COMPOSE_",
                "PG",
            )
        )
    }

    clean["DATAGHOR_DEMO_INBOX_PORT"] = str(8023 + n)

    def compose(shop, *cmd, **options):
        files = ["-f", "compose.yaml"]
        if shop and not hosted:
            files += ["-f", "../scripts/import-local.yaml"]
        if not shop:
            files += ["-f", "scripts/import-alerts.yaml"]
        return run_compose(
            [
                "docker",
                "compose",
                *files,
                "-p",
                project + ("-shop" if shop else ""),
                "--env-file",
                cfg if cfg.exists() else pending,
                *cmd,
            ],
            cwd=present.HELPER if shop else ROOT,
            check=True,
            text=True,
            env=clean,
            **options,
        )

    if args.stop:
        if hosted:
            stop_stripe_listener()
        if cfg.exists() or pending.exists():
            compose(True, "stop")
            compose(False, "stop")
        return

    if not cfg.exists():
        data = snapshot()
        print(
            f"Active synthetic customers: {len(data['customers'])}   Orders: {len(data['orders'] or [])}"
        )
        logins = target() if hosted else None
        present.configure(pending)
        env = present.demo["read_env"](pending)
        if hosted:
            (user, app), (reader_user, reader) = logins
            host = source_host = PRISMA_HOST
            dbname, tls = "postgres", f"?sslmode=verify-full&sslrootcert={IMAGE_CA}"
        else:
            user, app = "padma_app", env.get("PADMA_SOURCE_PASSWORD") or token_hex(32)
            reader_user, reader = "dataghor_reader", env["HELPER_SCANNER_PASSWORD"]
            host, source_host, dbname, tls = "db", "padma-source", "helper", ""
        if env.get("PADMA_SOURCE_HOST") and (host, user) != (
            env["PADMA_SOURCE_HOST"],
            env["PADMA_SOURCE_USER"],
        ):
            raise SystemExit(
                "An interrupted setup belongs to a different database. Keep its private settings."
            )
        dsn = (
            f"postgresql+psycopg://{quote(reader_user, safe='')}:{quote(reader, safe='')}"
            f"@{source_host}:5432/{dbname}{tls}"
        )
        env.update(
            DATAGHOR_SESSION_NAMESPACE=project.replace("-", "_"),
            DATAGHOR_NETWORK=project + "_default",
            DATAGHOR_API_PORT=str(19080 + n),
            DATAGHOR_WEB_PORT=str(14000 + n),
            HELPER_PORT=str(3002 + n),
            DATAGHOR_DASHBOARD_ORIGIN=f"http://localhost:{14000 + n}",
            DATAGHOR_PUBLIC_ORIGIN=f"http://localhost:{14000 + n}",
            PADMA_SOURCE_HOST=host,
            PADMA_SOURCE_USER=user,
            PADMA_SOURCE_PASSWORD=app,
            PADMA_SOURCE_KIND="prisma" if hosted else "rehearsal",
            DATAGHOR_SCAN_CONNECTIONS="'"
            + json.dumps(
                {
                    present.COMPANY: {
                        "dsn": dsn,
                        "schema_name": "padma_source",
                        "table_name": "scan_customer_profiles",
                    }
                },
                separators=(",", ":"),
            )
            + "'",
        )
        if hosted:
            admin = {
                "host": host,
                "port": 5432,
                "user": user,
                "password": app,
                "sslmode": "verify-full",
                "sslrootcert": certifi.where(),
            }
        else:
            present.demo["write_env"](pending, env)
            compose(False, "up", "-d", "--wait", "main-db")
            compose(True, "up", "-d", "--wait", "db")
            port = (
                compose(True, "port", "db", "5432", capture_output=True)
                .stdout.strip()
                .split(":")[-1]
            )
            admin = {
                "host": "127.0.0.1",
                "port": int(port),
                "user": "helper",
                "password": env["HELPER_DB_PASSWORD"],
            }
        try:
            connection = psycopg.connect(
                **admin, dbname=dbname, connect_timeout=12, autocommit=True
            )
        except psycopg.OperationalError as exc:
            if hosted:
                raise SystemExit(connection_error(exc)) from None
            raise
        with connection as conn:
            if hosted:
                present.demo["write_env"](pending, env)
            migrated = provision(conn, data, app, reader, roles=not hosted)
        del admin
        # The app needs its own login only. The read-only DSN goes to the DataGhor API.
        env.pop("HELPER_SCANNER_PASSWORD")
        present.demo["write_env"](cfg, env)
        pending.save({})
        print(
            "Migrated and verified all active profiles and orders. Original database unchanged."
            if migrated
            else "Recovered a previously verified migration without replacing data."
        )
    env = present.demo["read_env"](cfg)
    if env.get("PADMA_SOURCE_KIND") != ("prisma" if hosted else "rehearsal"):
        raise SystemExit("Missing source configuration. No local fallback is allowed.")
    flag = "--no-build" if args.no_build else "--build"
    compose(False, "up", flag, "--wait")
    stripe_on = hosted and env.get("STRIPE_SECRET_KEY", "").startswith(("sk_test_", "rk_test_", "rkcs_test_"))
    if stripe_on:
        start_stripe_listener(env)  # a real test payment unlocks the store
    else:
        compose(False, "exec", "-T", "api", "python", "-", input=present.demo["FIXTURE"])
    if not hosted:
        compose(True, "up", "--wait", "db")
    compose(True, "up", "--no-deps", flag, "--wait", "web")
    print("Source:", "Prisma Postgres" if hosted else "local PostgreSQL rehearsal")
    if env.get("DATAGHOR_ALERT_CHANNEL") == "resend":
        print("Staff alerts use Resend. Verify delivery in the configured administrator inbox.")
    else:
        print(f"Local administrator inbox http://localhost:{8023 + n}")
    print(
        f"Padma Market http://localhost:{3002 + n}   DataGhor http://localhost:{14000 + n}"
    )


def stop_stripe_listener():
    pid_file = ROOT / ".stripe-listen.pid"
    if not pid_file.exists():
        return
    pid = int(pid_file.read_text())
    command = Path(f"/proc/{pid}/cmdline")
    if command.exists() and b"stripe\x00listen" in command.read_bytes():
        os.kill(pid, signal.SIGTERM)
    pid_file.unlink()


def start_stripe_listener(env):
    """Stripe cannot reach a laptop, so its CLI passes the signed events to the local API."""
    stop_stripe_listener()
    if not shutil.which("stripe"):
        print("Install the Stripe CLI so test payments can be confirmed.")
        return
    url = f"localhost:{env['DATAGHOR_API_PORT']}/api/v1/partner-corrections/billing/webhook"
    log = os.open(ROOT / ".stripe-listen.log", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(log, "w") as out:
        process = subprocess.Popen(
            ["stripe", "listen", "--forward-to", url,
             "--events", "invoice.paid,customer.subscription.updated,customer.subscription.deleted"],
            env={**os.environ, "STRIPE_API_KEY": env["STRIPE_SECRET_KEY"]},
            stdout=out, stderr=subprocess.STDOUT, start_new_session=True,
        )
    (ROOT / ".stripe-listen.pid").write_text(str(process.pid))


def main():
    try:
        run()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(
            "Docker could not finish setup. Check Docker and the source demo. "
            "Run without --no-build the first time."
        ) from exc
    except psycopg.OperationalError:
        raise SystemExit(
            "Database connection interrupted. Keep the private setup files and retry the same command."
        ) from None
    except psycopg.Error as exc:
        raise SystemExit(
            f"Database setup failed ({type(exc).__name__}). Check project access, TLS, "
            "and that padma_source is unused. Existing data was not replaced."
        ) from None


if __name__ == "__main__":
    main()
