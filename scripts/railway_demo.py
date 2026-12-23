"""Build and deploy the persistent classroom backend from a filtered source tree."""
import argparse
import json
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

import classroom
import vercel_demo

ROOT = vercel_demo.ROOT


def stage(target):
    backend = target / "backend"
    backend.mkdir()
    for name in ("alembic.ini", "pyproject.toml", "uv.lock"):
        shutil.copyfile(ROOT / "backend" / name, backend / name)
    for name in ("app", "migrations"):
        shutil.copytree(ROOT / "backend" / name, backend / name,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".env*"))
    helper = target / "DataGhor-helper"
    helper.mkdir()
    vercel_demo.stage("DataGhor-helper", helper)
    for name in ("Dockerfile", "classroom.py"):
        shutil.copyfile(ROOT / "deploy/railway" / name, target / name)
    fixture = runpy.run_path(str(ROOT / "DataGhor-helper/scripts/start-demo.py"))["FIXTURE"]
    (target / "fixture.py").write_text(fixture)
    caddy = (ROOT / "deploy/Classroom.Caddyfile").read_text()
    caddy = caddy.replace("api:8000", "127.0.0.1:8000").replace("padma:3001", "127.0.0.1:3001")
    (target / "Caddyfile").write_text(caddy.replace("    route {", """    route {
        respond /ready "ready" 200"""))


def settings():
    classroom.initialize()
    suffix = (ROOT / ".vercel/classroom-id").read_text().strip()
    if not re.fullmatch("[a-f0-9]{10}", suffix):
        raise SystemExit("Invalid project suffix")
    private = dict(line.split("=", 1) for line in classroom.PRIVATE.read_text().splitlines() if "=" in line)
    keys = ["HELPER_SECRET", "HELPER_DB_PASSWORD", "HELPER_SCANNER_PASSWORD", "CLASSROOM_PASSWORD"]
    keys.extend("DATAGHOR_" + name for name in (
        "SESSION_SECRET", "BACKUP_KEY", "VAULT_KEY", "RECEIPT_KEY", "POSTGRES_PASSWORD",
        "PAIRING_SECRET", "ADMIN_PASSWORD", "REVIEWER_PASSWORD",
    ))
    return {**{key: private[key] for key in keys}, "DASHBOARD": f"https://dataghor-{suffix}.vercel.app",
            "SHOP": f"https://padma-{suffix}.vercel.app"}


def publish(folder, config, workspace):
    # The CLI links this dedicated directory. Only the filtered staging directory is uploaded.
    state = ROOT / ".vercel/railway"
    state.mkdir(exist_ok=True)
    service = "classroom"
    project = config["DASHBOARD"].split("//")[1].split(".")[0]

    def cli(*args, **options):
        return subprocess.run(["railway", *args], cwd=state, check=True, text=True, **options)

    cli("whoami")
    subprocess.run(["vercel", "whoami", "--non-interactive"], check=True)
    if not (state / "created").exists():
        cli("init", "--name", project, *(["--workspace", workspace] if workspace else []))
        (state / "created").write_text(project)
    status = json.loads(cli("status", "--json", capture_output=True).stdout)
    if status.get("name") != project:
        raise SystemExit("Check the linked Railway project before continuing.")
    if not (state / "service").exists():
        cli("add", "--service", service)
        (state / "service").touch()
    cli("service", "link", service)
    if not (state / "volume").exists():
        cli("volume", "add", "--mount-path", "/data")
        (state / "volume").touch()
    cli("variable", "set", "DG_CONFIG", "--stdin", "--skip-deploys", input=json.dumps(config))
    domain_file = state / "domain"
    if not domain_file.exists():
        result = cli("domain", "--port", "8080", "--json", capture_output=True)
        match = re.search(r"[a-z0-9-]+[.]up[.]railway[.]app", result.stdout)
        if not match:
            raise SystemExit("Check the assigned Railway domain.")
        domain_file.write_text("https://" + match[0])
    api = domain_file.read_text().strip()
    if not re.fullmatch(r"https://[a-z0-9-]+[.]up[.]railway[.]app", api):
        raise SystemExit("Invalid Railway hostname.")
    cli("up", str(folder), "--path-as-root", "--service", service, "--yes")
    for _ in range(90):
        try:
            with urlopen(api + "/ready", timeout=6) as response:
                if response.read() == b"ready":
                    break
        except URLError:
            pass
        time.sleep(3)
    else:
        raise SystemExit("Gateway not ready. Check Railway deployment logs.")
    subprocess.run([sys.executable, str(ROOT / "scripts/vercel_demo.py"), "--publish",
                    "--railway-origin", api], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--build", action="store_true")
    mode.add_argument("--publish", action="store_true", help="Create Railway resources and publish both sites")
    parser.add_argument("--workspace")
    args = parser.parse_args()
    if not (ROOT / ".vercel/classroom-id").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts/vercel_demo.py")], check=True)
    with tempfile.TemporaryDirectory() as folder:
        stage(Path(folder))
        config = settings()
        if args.build:
            subprocess.run(["docker", "build", "-t", "dg-railway-demo", "."], cwd=folder, check=True)
        elif args.publish:
            publish(folder, config, args.workspace)
        else:
            print("Prepared Railway files locally. No upload or account changes.")


if __name__ == "__main__":
    main()
