"""Publish the two coursework sites with a temporary connection to this laptop."""
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from secrets import token_hex

import classroom

ROOT = classroom.ROOT
TUNNEL = "cloudflare/cloudflared@sha256:1984c699f48667554b8249e4f4953bf3d217ec20a9f6974a3770fb79712087e4"
FILES = ("package.json", "package-lock.json", "tsconfig.json", "next.config.ts", "vercel.json",
         ".vercelignore", "eslint.config.mjs")
SITES = {
    "frontend": ("src", "postcss.config.mjs", *FILES),
    "DataGhor-helper": ("app", "lib", "public", "proxy.ts", "instrumentation.ts", *FILES),
}


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, **kwargs)


def stage(folder, target):
    for name in SITES[folder]:
        src = ROOT / folder / name
        for path in ([src] if src.is_file() else [src, *src.rglob("*")]):
            if path.is_symlink() or path.name.startswith((".env", ".middleware.env")):
                raise SystemExit(f"Unexpected private file or symlink under {folder}.")
        if src.is_dir():
            shutil.copytree(src, target / name)
        else:
            shutil.copyfile(src, target / name)


def tunnel(name, stop=False):
    active = run("docker", "ps", "--filter", "label=dg.tunnel=" + name,
                 "--format", "{{.ID}}", capture_output=True).stdout.split()
    if stop:
        if active:
            run("docker", "stop", *active)
        return
    if not active:
        run("docker", "run", "--rm", "-d", "--label", "dg.tunnel=" + name,
            "--name", name, "--network", "dg-classroom_default", TUNNEL,
            "tunnel", "--no-autoupdate", "--url", "http://gateway:8080")
    for _ in range(60):
        logs = run("docker", "logs", name, capture_output=True)
        match = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com\b", logs.stdout + logs.stderr)
        if match:
            return match[0]
        time.sleep(1)
    raise SystemExit("No tunnel address yet. Check docker logs " + name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--publish", action="store_true", help="Open the tunnel and deploy to Vercel")
    parser.add_argument("--railway-origin", type=classroom.origin, help="Use the existing Railway gateway")
    actions.add_argument("--stop", action="store_true", help="Close the tunnel and stop the demo")
    args = parser.parse_args()
    classroom.initialize()
    state = ROOT / ".vercel" / "classroom-id"
    state.parent.mkdir(exist_ok=True)
    if not state.exists():
        state.write_text(token_hex(5))
    suffix = state.read_text().strip()
    if not re.fullmatch("[a-f0-9]{10}", suffix):
        parser.error("Invalid classroom ID.")
    gateway = "dg-tunnel-" + suffix
    backend = [sys.executable, str(ROOT / "scripts/classroom.py")]
    if args.stop:
        tunnel(gateway, stop=True)
        run(*backend, "--stop")
        return
    projects = {"frontend": "dataghor-" + suffix, "DataGhor-helper": "padma-" + suffix}
    dashboard, helper = ["https://" + name + ".vercel.app" for name in projects.values()]
    backend += ["--dashboard", dashboard, "--helper", helper]
    if args.publish:
        run("vercel", "whoami", "--non-interactive")
        if args.railway_origin:
            api = args.railway_origin
        else:
            run(*backend, "--start")
            api = tunnel(gateway)
    else:
        run(*backend)
        api = "https://api.example.com"
    password = dict(line.split("=", 1) for line in classroom.PRIVATE.read_text().splitlines()
                    if "=" in line)["CLASSROOM_PASSWORD"]
    for folder, name in projects.items():
        with tempfile.TemporaryDirectory() as temp:
            site = Path(temp) / name
            site.mkdir()
            stage(folder, site)
            if not args.publish:
                print("Prepared", folder, "for", name)
                continue
            run("vercel", "link", "--yes", "--project", name, cwd=site)
            values = {"NEXT_API_ORIGIN": api, "CLASSROOM_PASSWORD": password}
            if folder == "frontend":
                values["NEXT_PUBLIC_HELPER_ORIGIN"] = helper
            for key, value in values.items():
                flags = ["--sensitive"] if key == "CLASSROOM_PASSWORD" else []
                run("vercel", "env", "add", key, "production", "--yes", "--force", *flags,
                    input=value, cwd=site)
            run("vercel", "deploy", "--prod", "--yes", cwd=site)
    if args.publish:
        print("Dashboard", dashboard, "\nPadma Market", helper)
        print("Use demo and CLASSROOM_PASSWORD from .env.classroom.")
        if not args.railway_origin:
            print("Keep Docker running.")
    else:
        print("No tunnel opened or files uploaded. Run with --publish to deploy.")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"{exc.cmd[0]} failed. Check the message above and retry.") from None
