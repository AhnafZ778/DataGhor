"""Approve or remove the demo courier in the Prisma destination list.

Usage: python3 scripts/prisma_destinations.py approve|remove|status [env file]
"""
import json
import sys
from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
API = "https://api.prisma.io/v1"
GROUP = "dataghor-destinations"
COMPANY = "608be045-264a-4ff3-b335-39c63f1bbde0"
PARTNER = "03ed9e34-b47c-4844-a91e-ee8f41e2c122"
KEY = "APPROVED_" + sha256(f"{COMPANY}:{PARTNER}".encode()).hexdigest().upper()


def call(token, method, path, body=None):
    request = Request(
        API + path, method=method, data=json.dumps(body).encode() if body else None,
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json",
                 "User-Agent": "dataghor-setup"},
    )
    try:
        with urlopen(request, timeout=20) as response:
            return response.status
    except HTTPError as error:
        return error.code
    except URLError:
        raise SystemExit("Cannot reach the Prisma API. Check the network.") from None


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in {"approve", "remove", "status"}:
        raise SystemExit(__doc__)
    path = ROOT / (sys.argv[2] if len(sys.argv) > 2 else ".env.dg-cloud")
    env = dict(line.split("=", 1) for line in path.read_text().splitlines()
               if "=" in line and not line.startswith("#"))
    token, project = env.get("PRISMA_SERVICE_TOKEN"), env.get("DATAGHOR_PRISMA_PROJECT_ID")
    if not token or not project:
        raise SystemExit(f"Set PRISMA_SERVICE_TOKEN and DATAGHOR_PRISMA_PROJECT_ID in {path.name}.")
    groups = f"/projects/{project}/variable-groups"
    entry = f"{groups}/{GROUP}/variables/{KEY}"
    if sys.argv[1] == "approve":
        # The rule names a branch that does not exist, so no deployment receives these keys.
        created = call(token, "POST", groups,
                       {"name": GROUP, "rule": {"type": "equals", "value": "dataghor-approval-list-only"}})
        if created not in {200, 201, 409}:
            raise SystemExit(f"Prisma refused the group (HTTP {created}).")
        status = call(token, "PUT", entry, {"value": "approved"})
    elif sys.argv[1] == "remove":
        status = call(token, "DELETE", entry)
    else:
        status = call(token, "GET", entry)
    if status == 404:
        print("Demo courier is not approved.")
    elif status in {200, 201, 204}:
        print("Demo courier removed." if sys.argv[1] == "remove" else "Demo courier is approved.")
    else:
        raise SystemExit(f"Prisma API returned HTTP {status}.")


if __name__ == "__main__":
    main()
