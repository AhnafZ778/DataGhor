"""Start a local helper with disposable DataGhor demo entitlement and separate volumes."""

import argparse
import json
import os
import subprocess
from http.cookiejar import CookieJar
from time import sleep
from pathlib import Path
from secrets import token_hex
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen

ROOT = Path(__file__).resolve().parents[1]
DATAGHOR = ROOT.parent
MIDDLEWARE_ENV = ROOT / ".middleware.env"
HELPER_ENV = ROOT / ".env"
PROJECT = "dataghor-helper-middleware"
SESSION_NAMESPACE = "dataghor_padma"
ORIGIN = "http://127.0.0.1:18080/api/v1"
FIXTURE = """
from datetime import UTC, datetime, timedelta
from uuid import UUID

from app.core.config import settings
from app.core.db import sessions
from app.core.demo import COMPANY_ID
from app.features.partner_corrections.models import Checkout

if not settings().demo_mode:
    raise SystemExit("The entitlement fixture requires demo mode.")

fixture_id = UUID("2966f42c-e651-4507-af46-b6a91e0fb9cb")
with sessions("main").begin() as db:
    row = db.get(Checkout, fixture_id)
    if row is None:
        row = Checkout(
            id=fixture_id, company_id=COMPANY_ID, plan="startup",
            price_id="price_helper_local_fixture", session_id="cs_test_helper_local_fixture",
            started_at=datetime.now(UTC), current_payment=True,
        )
        db.add(row)
    row.access_until = datetime.now(UTC) + timedelta(days=30)
"""


def read_env(path):
    if not path.exists():
        return {}
    return dict(line.split("=", 1) for line in path.read_text().splitlines() if line and not line.startswith("#"))


def write_env(path, values):
    temporary = path.with_name(path.name + ".tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as out:
        for key, value in values.items():
            out.write(f"{key}={value}\n")
    temporary.replace(path)


def call(opener, path, method="GET", body=None, key=None):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = json.dumps(body).encode() if body is not None else None
    req = Request(ORIGIN + path, data=data, headers=headers, method=method)
    with opener.open(req, timeout=15) as result:
        return json.load(result)


def check_demo():
    labels = {
        "middleware_stores": "DataGhor API and stores",
        "company_key": "Company key and demo mode",
        "source_scan": "Last read-only source scan",
        "middleware_worker": "DataGhor worker",
        "storefront_worker": "Storefront worker and courier",
    }
    try:
        with urlopen("http://127.0.0.1:3001/api/walkthrough/readiness", timeout=10) as result:
            checks = json.load(result)
    except (URLError, TimeoutError, ValueError):
        raise SystemExit("The storefront could not check its connections. Run python3 DataGhor-helper/scripts/start-demo.py from the repository root.") from None
    try:
        with urlopen("http://127.0.0.1:13000/review", timeout=5) as result:
            dashboard = result.status == 200
    except (URLError, TimeoutError):
        dashboard = False
    for key, label in labels.items():
        print(f"{label} — {'ready' if checks.get(key) is True else 'unavailable'}")
    print(f"Reviewer dashboard — {'ready' if dashboard else 'unavailable'}")
    if not dashboard or not all(checks.get(key) is True for key in labels):
        raise SystemExit("Check the named service or run python3 DataGhor-helper/scripts/start-demo.py from the repository root.")
    print("Walkthrough http://localhost:3001/demo")



def start():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check the running demo without changing its data")
    parser.add_argument("--middleware-only", action="store_true", help="Prepare the isolated middleware and helper configuration")
    parser.add_argument("--no-build", action="store_true", help="Reuse existing images and refresh demo credentials")
    args = parser.parse_args()
    build_option = "--no-build" if args.no_build else "--build"
    if args.check:
        check_demo()
        return
    if not all((DATAGHOR / name).is_file() for name in ("compose.yaml", "backend/Dockerfile", "frontend/Dockerfile")):
        raise SystemExit("Open the full DataGhor repository. The helper needs the backend and frontend in the parent folder.")
    current = read_env(HELPER_ENV)
    if current and current.get("DATAGHOR_NETWORK") != f"{PROJECT}_default":
        raise SystemExit("This helper is already configured for another DataGhor instance. Use docker compose up instead.")
    if not MIDDLEWARE_ENV.exists():
        write_env(MIDDLEWARE_ENV, {
            "DATAGHOR_DEMO_MODE": "true",
            "DATAGHOR_API_PORT": "18080",
            "DATAGHOR_WEB_PORT": "13000",
            "DATAGHOR_PUBLIC_ORIGIN": "http://localhost:13000",
            "DATAGHOR_SESSION_NAMESPACE": SESSION_NAMESPACE,
            **{name: token_hex(32) for name in (
                "DATAGHOR_POSTGRES_PASSWORD", "DATAGHOR_SESSION_SECRET", "DATAGHOR_BACKUP_KEY",
                "DATAGHOR_VAULT_KEY", "DATAGHOR_RECEIPT_KEY",
            )},
        })
    settings = read_env(MIDDLEWARE_ENV)
    if settings.get("DATAGHOR_SESSION_NAMESPACE") != SESSION_NAMESPACE:
        settings["DATAGHOR_SESSION_NAMESPACE"] = SESSION_NAMESPACE
        write_env(MIDDLEWARE_ENV, settings)
    compose = ["docker", "compose", "-p", PROJECT, "--env-file", str(MIDDLEWARE_ENV)]
    subprocess.run(compose + ["up", build_option, "--wait"], cwd=DATAGHOR, check=True)
    subprocess.run(compose + ["exec", "-T", "api", "python", "-"], input=FIXTURE, text=True, cwd=DATAGHOR, check=True)

    company = build_opener(HTTPCookieProcessor(CookieJar()))
    operator = call(company, "/session/demo/company_developer", "POST")
    partner = call(build_opener(HTTPCookieProcessor(CookieJar())), "/session/demo/partner_vendor", "POST")
    shopper = call(build_opener(HTTPCookieProcessor(CookieJar())), "/session/demo/customer", "POST")
    key = current.get("DATAGHOR_COMPANY_KEY")
    if key:
        try:
            call(company, "/secure-access/permission-check", "POST", {
                "subject_id": shopper["subject_id"], "purpose": "home_delivery",
            }, key)
        except HTTPError as exc:
            if exc.code not in {401, 403}:
                raise
            key = None
    if not key:
        key = call(company, "/secure-access/keys", "POST", {"vault_purposes": []})["key"]
    issued = call(company, "/secure-access/keys")["keys"]

    def scoped_key(name, mode, limit):
        expected = {"source": "padma-market", "partner_id": partner["partner_id"],
                    "mode": mode, "limit": limit, "mask_name": True}
        value = current.get(name)
        if value and any(row["hint"] == value[-8:] and not row["revoked"]
                         and row.get("export_scope") == expected for row in issued):
            return value
        return call(company, "/secure-access/keys", "POST", {"export_scope": expected})["key"]

    scanner_password = current.get("HELPER_SCANNER_PASSWORD") or token_hex(24)
    write_env(HELPER_ENV, {
        "HELPER_SCANNER_PASSWORD": scanner_password,
        "HELPER_DB_PASSWORD": current.get("HELPER_DB_PASSWORD") or token_hex(24),
        "HELPER_SECRET": current.get("HELPER_SECRET") or token_hex(32),
        "DATAGHOR_NETWORK": f"{PROJECT}_default",
        "DATAGHOR_SESSION_NAMESPACE": SESSION_NAMESPACE,
        "DATAGHOR_COMPANY_KEY": key,
        "DATAGHOR_EXPORT_KEY": scoped_key("DATAGHOR_EXPORT_KEY", "staff", 25),
        "DATAGHOR_COURIER_KEY": scoped_key("DATAGHOR_COURIER_KEY", "courier", 1),
        "DATAGHOR_SMS_KEY": scoped_key("DATAGHOR_SMS_KEY", "sms", 1),
        "DATAGHOR_TENANT_ID": operator["company_id"],
        "DATAGHOR_PARTNER_ID": partner["partner_id"],
        "HELPER_ENTITLEMENT_LABEL": "Local Sandbox entitlement fixture",
    })
    if not args.middleware_only:
        subprocess.run(["docker", "compose", "up", build_option, "--wait"], cwd=ROOT, check=True)
        settings = read_env(MIDDLEWARE_ENV)
        settings["DATAGHOR_SCAN_CONNECTIONS"] = "'" + json.dumps({
            operator["company_id"]: {
                "dsn": f"postgresql+psycopg://helper_scanner:{scanner_password}@padma-source:5432/helper",
                "schema_name": "public",
                "table_name": "scan_customer_profiles",
            },
        }, separators=(",", ":")) + "'"
        write_env(MIDDLEWARE_ENV, settings)
        subprocess.run(compose + ["up", "--wait"], cwd=DATAGHOR, check=True)
        # The first source scan runs in the background after the containers are healthy.
        for attempt in range(8):
            try:
                check_demo()
                break
            except SystemExit:
                if attempt == 7:
                    raise
                sleep(3)
        reviewer = build_opener(HTTPCookieProcessor(CookieJar()))
        call(reviewer, "/session/demo/compliance_officer", "POST")
        call(reviewer, "/catalog-consent/scans", "POST")
        findings = call(reviewer, "/catalog-consent/findings")
        for finding in findings:
            if finding["source"] != "public.scan_customer_profiles" or finding["reviewed_category"] is not None:
                continue
            if finding["column_label"] in {"address", "national_id"}:
                call(reviewer, "/catalog-consent/findings/" + finding["id"], "PUT", {
                    "category": "Restricted",
                    "token_purpose": "identity_check" if finding["column_label"] == "national_id" else None,
                })



if __name__ == "__main__":
    start()
