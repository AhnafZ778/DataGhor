"""Keep each demo's credentials in its own section of the private root .env."""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from secrets import token_hex

LEGACY = {
    "cloud": ".env.dg-cloud",
    "import": ".env.dg-import",
    "fresh": ".env.dg-fresh",
    "presentation": ".env.presentation",
    "paired": "DataGhor-helper/.middleware.env",
    "shop": "DataGhor-helper/.env",
}
for mode in ("cloud", "import", "fresh"):
    LEGACY[mode + "_pending"] = LEGACY[mode] + ".pending"


def replace(path, text):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(text)
            out.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def initialize(root, target):
    secret_names = {
        "DATAGHOR_POSTGRES_PASSWORD",
        "DATAGHOR_SESSION_SECRET",
        "DATAGHOR_BACKUP_KEY",
        "DATAGHOR_RECEIPT_KEY",
        "DATAGHOR_VAULT_KEY",
    }
    if target.exists():
        existing = {line.partition("=")[0] for line in target.read_text().splitlines()}
        missing = sorted(secret_names - existing)
        if missing:
            with target.open("a") as file:
                file.write(
                    "\n"
                    + "".join(f"{variable}={token_hex(32)}\n" for variable in missing)
                )

    else:
        lines = []
        for line in (root / ".env.example").read_text().splitlines():
            variable, _, _ = line.partition("=")
            lines.append(
                f"{variable}={token_hex(32)}" if variable in secret_names else line
            )
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as file:
            file.write("\n".join(lines) + "\n")


def migrate(root):
    target = root / ".env"
    if target.is_symlink():
        raise SystemExit("Use a regular private .env file.")
    if (root / ".env.example").exists():
        initialize(root, target)
    for mode, name in LEGACY.items():
        old = root / name
        if not old.exists():
            continue
        if old.is_symlink():
            raise SystemExit(f"Review the symbolic link at {name} before migrating.")
        raw = old.read_bytes()
        values = {}
        for line in raw.decode().splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            key, sep, value = line.partition("=")
            if not sep or not re.fullmatch(r"[A-Za-z_]\w*", key) or key in values:
                raise SystemExit(f"Review unsupported or duplicate settings in {name}.")
            values[key] = value
        profile = Profile(root, mode)
        if profile.exists() and profile.read() != values:
            raise SystemExit(f"Conflicting settings in {name} and .env. Both kept.")
        profile.save(values)
        if profile.read() != values or old.read_bytes() != raw:
            raise SystemExit(f"Settings changed while migrating {name}. Original kept.")
        old.unlink()


class Profile:
    def __init__(self, root, mode):
        if mode not in LEGACY:
            raise ValueError(mode)
        self.path = root / ".env"
        self.prefix = "DG_" + mode.upper() + "__"

    def read(self):
        if not self.path.exists():
            return {}
        return dict(
            line[len(self.prefix) :].split("=", 1)
            for line in self.path.read_text().splitlines()
            if line.startswith(self.prefix) and "=" in line
        )

    def exists(self):
        return bool(self.read())

    def save(self, values):
        heading = "# " + self.prefix + "  (managed by the demo launcher)"
        lines = self.path.read_text().splitlines() if self.path.exists() else []
        kept = [
            line
            for line in lines
            if not line.startswith(self.prefix) and line != heading
        ]
        if values:
            kept.append(heading)
            kept.extend(f"{self.prefix}{key}={value}" for key, value in values.items())
        replace(self.path, "\n".join(kept) + "\n")


def run_compose(command, *, check=False, **kwargs):
    """Give Compose only the selected settings, preserving Compose quoting rules."""
    args = list(command)
    index = args.index("--env-file") + 1
    values = args[index].read()
    if not values:
        raise SystemExit("Run the selected demo setup first.")
    # Shell credentials otherwise take precedence over the selected demo in Compose.
    source = kwargs.pop("env", os.environ)
    kwargs["env"] = {
        key: value
        for key, value in source.items()
        if key not in values
        and not key.startswith(
            (
                "PRISMA_",
                "OPENROUTER_",
                "RESEND_",
                "STRIPE_",
                "DATAGHOR_ALERT_",
                "DATAGHOR_RESEND_",
                "DATAGHOR_PRISMA_",
            )
        )
    }
    with tempfile.TemporaryDirectory(prefix="dataghor-") as folder:
        settings = Path(folder) / "settings"
        replace(settings, "".join(f"{k}={v}\n" for k, v in values.items()))
        args[index] = str(settings)
        return subprocess.run(args, check=check, **kwargs)


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    migrate(root)
    if len(sys.argv) < 3 or sys.argv[1] not in (
        "cloud",
        "import",
        "fresh",
        "paired",
        "shop",
    ):
        raise SystemExit(
            "Usage: python3 scripts/env_profiles.py cloud|import|fresh|paired|shop COMMAND ..."
        )
    mode = sys.argv[1]
    cmd = ["docker", "compose", "--env-file", Profile(root, mode)]
    if mode in ("cloud", "import", "fresh"):
        os.environ["DATAGHOR_DEMO_INBOX_PORT"] = {
            "cloud": "8025",
            "fresh": "8026",
            "import": "8024",
        }[mode]
        cmd += [
            "-p",
            "dg-" + mode,
            "-f",
            "compose.yaml",
            "-f",
            "scripts/import-alerts.yaml",
        ]
    elif mode == "paired":
        cmd += ["-p", "dataghor-helper-middleware"]
    raise SystemExit(
        run_compose(
            cmd + sys.argv[2:], cwd=root / "DataGhor-helper" if mode == "shop" else root
        ).returncode
    )
