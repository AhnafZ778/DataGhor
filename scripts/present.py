"""Start two isolated local sites with their own settings in the root .env."""
import argparse
import json
import os
import runpy
from pathlib import Path
from secrets import token_hex
from time import sleep
from urllib.error import URLError
from urllib.request import urlopen

from env_profiles import Profile, migrate, run_compose

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "DataGhor-helper"
demo = runpy.run_path(str(HELPER / "scripts/start-demo.py"))
COMPANY = "608be045-264a-4ff3-b335-39c63f1bbde0"
PARTNER = "03ed9e34-b47c-4844-a91e-ee8f41e2c122"


def configure(path):
    if path.exists():
        return
    scanner = token_hex(32)
    values = {k: token_hex(32) for k in (
        "DATAGHOR_POSTGRES_PASSWORD", "DATAGHOR_SESSION_SECRET", "DATAGHOR_BACKUP_KEY",
        "DATAGHOR_VAULT_KEY", "DATAGHOR_RECEIPT_KEY", "DATAGHOR_PAIRING_SECRET",
        "HELPER_DB_PASSWORD", "HELPER_SECRET",
    )}
    values.update({
        "DATAGHOR_DEMO_MODE": "true", "DATAGHOR_API_PORT": "19080", "DATAGHOR_WEB_PORT": "14000",
        "DATAGHOR_PUBLIC_ORIGIN": "http://localhost:14000", "DATAGHOR_SESSION_NAMESPACE": "dg_present",
        "HELPER_PORT": "3002", "DATAGHOR_DASHBOARD_ORIGIN": "http://localhost:14000",
        "DATAGHOR_NETWORK": "dg-present_default", "HELPER_ENTITLEMENT_LABEL": "Local presentation",
        "DATAGHOR_TENANT_ID": COMPANY, "DATAGHOR_PARTNER_ID": PARTNER, "HELPER_SCANNER_PASSWORD": scanner,
        "DATAGHOR_SCAN_CONNECTIONS": "'" + json.dumps({COMPANY: {
            "dsn": f"postgresql+psycopg://helper_scanner:{scanner}@padma-source:5432/helper",
            "schema_name": "public", "table_name": "scan_customer_profiles",
        }}, separators=(",", ":")) + "'",
    })
    demo["write_env"](path, values)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-build", action="store_true", help="Reuse images built during rehearsal.")
    parser.add_argument("--stop", action="store_true", help="Stop both sites and keep their data.")
    args = parser.parse_args()
    migrate(ROOT)
    config = Profile(ROOT, "presentation")
    configure(config)
    clean = {k: v for k, v in os.environ.items() if not k.startswith(
        ("DATAGHOR_", "HELPER_", "PADMA_", "STRIPE_", "OPENROUTER_", "RESEND_", "COMPOSE_"))}

    clean["DATAGHOR_DEMO_INBOX_PORT"] = "8023"

    def compose(shop, *cmd, **kwargs):
        folder, project = (HELPER, "dg-present-shop") if shop else (ROOT, "dg-present")
        files = [] if shop else ["-f", "compose.yaml", "-f", "scripts/import-alerts.yaml"]
        return run_compose(["docker", "compose", *files, "-p", project, "--env-file", config, *cmd],
                              cwd=folder, check=True, env=clean, text=True, **kwargs)

    if args.stop:
        compose(True, "stop")
        compose(False, "stop")
        return
    flag = "--no-build" if args.no_build else "--build"
    compose(False, "up", flag, "--wait")
    compose(False, "exec", "-T", "api", "python", "-", input=demo["FIXTURE"])
    compose(True, "up", flag, "--wait")
    for index in range(20):
        try:
            with urlopen("http://localhost:14000/api/v1/session/mode", timeout=3) as response:
                if not json.load(response).get("pairing"):
                    raise SystemExit("Rebuild the presentation images with python3 scripts/present.py")
            break
        except (URLError, TimeoutError):
            if index == 19:
                raise SystemExit("The dashboard did not start. Check dg-present web logs.")
            sleep(1)
    print("Open Padma Market   http://localhost:3002")
    print("Open DataGhor       http://localhost:14000   Choose Company admin")
    print("Local admin inbox   http://localhost:8023")
    print("This session preserves prior data. Revoke an existing connection before pairing again.")


if __name__ == "__main__":
    main()
