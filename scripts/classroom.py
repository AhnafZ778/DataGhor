"""Prepare a private two-site demonstration without reading the developer's .env."""
import argparse
import base64
import json
import os
import re
import subprocess
from pathlib import Path
from secrets import token_hex

import present

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / ".env.classroom"
HOST = r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}"


def origin(value):
    value = value.strip().rstrip("/").lower()
    if not re.fullmatch("https://" + HOST, value):
        raise argparse.ArgumentTypeError("Use an HTTPS address without a path.")
    return value


def initialize():
    if PRIVATE.exists():
        return
    scanner = token_hex(32)
    values = {k: token_hex(32) for k in (
        "DATAGHOR_POSTGRES_PASSWORD", "DATAGHOR_SESSION_SECRET", "DATAGHOR_BACKUP_KEY",
        "DATAGHOR_VAULT_KEY", "DATAGHOR_RECEIPT_KEY", "DATAGHOR_PAIRING_SECRET",
        "HELPER_DB_PASSWORD", "HELPER_SECRET",
    )}
    values.update({
        "CLASSROOM_PASSWORD": token_hex(24),
        "DATAGHOR_ADMIN_PASSWORD": token_hex(16),
        "DATAGHOR_REVIEWER_PASSWORD": token_hex(16),
        "DATAGHOR_DEMO_MODE": "true", "DATAGHOR_SECURE_COOKIES": "true",
        "DATAGHOR_SESSION_NAMESPACE": "dg_classroom",
        "DATAGHOR_TENANT_ID": present.COMPANY, "DATAGHOR_PARTNER_ID": present.PARTNER,
        "HELPER_SCANNER_PASSWORD": scanner,
        "DATAGHOR_SCAN_CONNECTIONS": "'" + json.dumps({present.COMPANY: {
            "dsn": f"postgresql+psycopg://helper_scanner:{scanner}@padma-source:5432/helper",
            "schema_name": "public", "table_name": "scan_customer_profiles",
        }}, separators=(",", ":")) + "'",
    })
    with os.fdopen(os.open(PRIVATE, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
        for key, value in values.items():
            print(f"{key}={value}", file=f)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dashboard", type=origin, default="https://dashboard.example.com")
    parser.add_argument("--helper", type=origin, default="https://shop.example.com")
    parser.add_argument("--api", type=origin, help="Public host with DNS pointing at this machine")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--start", action="store_true")
    action.add_argument("--stop", action="store_true")
    args = parser.parse_args()
    if len({args.dashboard, args.helper, args.api}) != 3:
        parser.error("Use three different addresses.")
    if args.api and (args.dashboard.endswith(".example.com") or args.helper.endswith(".example.com")):
        parser.error("Set both Vercel addresses before enabling public HTTPS.")
    initialize()
    values = dict(line.split("=", 1) for line in PRIVATE.read_text().splitlines() if "=" in line)
    password = values.get("CLASSROOM_PASSWORD", "")
    if not re.fullmatch("[a-f0-9]{48}", password):
        parser.error("The private classroom password must contain 48 lowercase hex digits.")
    env = {k: v for k, v in os.environ.items() if not k.startswith((
        "DATAGHOR_", "COMPOSE_", "HELPER_", "CLASSROOM_", "OPENROUTER_", "STRIPE_", "PRISMA_", "RESEND_"
    ))}
    env.update(CLASSROOM_AUTH=base64.b64encode(("demo:" + password).encode()).decode(),
               DATAGHOR_PUBLIC_ORIGIN=args.dashboard, HELPER_PUBLIC_ORIGIN=args.helper)
    cmd = ["docker", "compose", "--env-file", str(PRIVATE), "-p", "dg-classroom",
           "-f", "compose.yaml", "-f", "compose.classroom.yaml"]
    if args.api:
        env["CLASSROOM_SITE"] = args.api.removeprefix("https://")
        cmd.extend(["-f", "deploy/https.yaml"])

    def compose(*params, **kwargs):
        return subprocess.run([*cmd, *params], env=env, cwd=ROOT, check=True, text=True, **kwargs)

    if args.stop:
        compose("down")
        return
    services = json.loads(compose("config", "--format", "json", stdout=subprocess.PIPE).stdout)["services"]
    if {k for k, v in services.items() if v.get("ports")} != {"gateway"}:
        parser.error("Only the gateway may publish ports.")
    api = services["api"]["environment"]
    if any(not api.get("DATAGHOR_" + name) for name in ("ADMIN_PASSWORD", "REVIEWER_PASSWORD", "PAIRING_SECRET")):
        parser.error("Missing staff or pairing settings.")
    if api["DATAGHOR_SECURE_COOKIES"] != "true" or api["DATAGHOR_DEMO_MODE"] != "true":
        parser.error("The classroom needs secure cookies and demo fixtures.")
    print("Validated both sites. Private passwords are in .env.classroom.")
    if args.start:
        compose("up", "--build", "--wait", "-d")
        compose("exec", "-T", "api", "python", "-", input=present.demo["FIXTURE"])
        print("Gateway ready at", args.api or "http://127.0.0.1:19100 (local only)")


if __name__ == "__main__":
    main()
