"""Create a local demo configuration without printing credentials."""
import os
from pathlib import Path
from secrets import token_hex

root = Path(__file__).resolve().parents[1]
target = root / ".env"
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
            file.write("\n" + "".join(f"{variable}={token_hex(32)}\n" for variable in missing))
    print("Using the existing .env.")
else:
    lines = []
    for line in (root / ".env.example").read_text().splitlines():
        variable, _, _ = line.partition("=")
        lines.append(f"{variable}={token_hex(32)}" if variable in secret_names else line)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as file:
        file.write("\n".join(lines) + "\n")
    print("Created a private .env for the local demo.")
