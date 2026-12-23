"""Check the resolved private backend configuration before starting it."""

import argparse
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = [
    "docker",
    "compose",
    "-p",
    "dataghor-hosted",
    "-f",
    "compose.yaml",
    "-f",
    "compose.vercel.yaml",
]
HOST = r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}"


def validate(config):
    services = config["services"]
    api = services["api"]["environment"]
    worker = services["worker"]["environment"]
    domain = services["gateway"]["environment"]["API_DOMAIN"]
    origin = api["DATAGHOR_PUBLIC_ORIGIN"]
    if not re.fullmatch(HOST, domain) or not re.fullmatch("https://" + HOST, origin):
        raise SystemExit(
            "Set DATAGHOR_API_DOMAIN to a hostname and DATAGHOR_PUBLIC_ORIGIN to an HTTPS origin without a trailing slash."
        )
    if origin == "https://" + domain:
        raise SystemExit("Use separate domains for Vercel and the API.")
    if "web" in services or any(
        service.get("ports") for name, service in services.items() if name != "gateway"
    ):
        raise SystemExit(
            "Only the HTTPS gateway may publish ports on the backend host."
        )
    for env in (api, worker):
        if (
            env["DATAGHOR_DEMO_MODE"] != "false"
            or env["DATAGHOR_SECURE_COOKIES"] != "true"
        ):
            raise SystemExit(
                "Hosted sessions require secure cookies with demo mode disabled."
            )
    if not (
        (api.get("RESEND_API_KEY") and api.get("DATAGHOR_RESEND_FROM"))
        or (api.get("DATAGHOR_SMTP_HOST") and api.get("DATAGHOR_SMTP_FROM"))
    ):
        raise SystemExit("Configure Resend or SMTP on the API host for sign-in codes.")
    if bool(api.get("RESEND_API_KEY")) != bool(api.get("DATAGHOR_RESEND_FROM")):
        raise SystemExit(
            "Set both RESEND_API_KEY and DATAGHOR_RESEND_FROM or clear both."
        )
    channel = worker["DATAGHOR_ALERT_CHANNEL"]
    if channel not in {"disabled", "resend"} or (
        channel == "resend"
        and not all(
            worker.get("DATAGHOR_ALERT_" + key) for key in ("RESEND_KEY", "FROM", "TO")
        )
    ):
        raise SystemExit(
            "Disable alerts or supply the worker's Resend key, sender and recipient."
        )
    return "https://" + domain


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--start", action="store_true", help="Build and start after validation"
    )
    args = parser.parse_args()
    result = subprocess.run(
        [*COMPOSE, "config", "--format", "json"],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        check=False,
    )
    if result.returncode:
        raise SystemExit("Check .env and the Compose version on the API host.")
    upstream = validate(json.loads(result.stdout))
    print(f"Configuration checked. Set NEXT_API_ORIGIN={upstream} in Vercel.")
    if args.start:
        subprocess.run(
            [*COMPOSE, "up", "--build", "--wait", "-d"], cwd=ROOT, check=True
        )


if __name__ == "__main__":
    main()
