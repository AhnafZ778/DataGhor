"""Configure one optional provider in a local DataGhor demo, without contacting it."""
import argparse
import getpass
import re
import sys
import tempfile
import warnings
from pathlib import Path

from env_profiles import Profile, migrate

ROOT = Path(__file__).resolve().parents[1]
EMAIL = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
FIELDS = {
    "staff-alerts": [
        ("DATAGHOR_ALERT_FROM", "Resend sender address", EMAIL),
        ("DATAGHOR_ALERT_TO", "Administrator email address", EMAIL),
        ("DATAGHOR_ALERT_RESEND_KEY", "New Resend sending key", r"re_[A-Za-z0-9_-]+"),
    ],
    "openrouter": [
        ("OPENROUTER_API_KEY", "Replacement OpenRouter key", r"sk-or-[A-Za-z0-9_-]+"),
    ],
    "resend": [
        ("DATAGHOR_RESEND_FROM", "Verified Resend sender address", EMAIL),
        ("DATAGHOR_RESEND_DEMO_RECIPIENT", "Your demo inbox address", EMAIL),
        ("RESEND_API_KEY", "Replacement Resend key", r"re_[A-Za-z0-9_-]+"),
    ],
}


def update(path, values, prefix):
    lines = path.read_text().splitlines()
    if prefix + "DATAGHOR_DEMO_MODE=true" not in lines:
        raise SystemExit("This tool only configures local demos with DATAGHOR_DEMO_MODE=true.")
    values = {prefix + key: value for key, value in values.items()}
    kept = [line for line in lines if line.partition("=")[0].strip() not in values]
    kept.extend(f"{name}={value}" for name, value in values.items())
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, prefix=path.name + ".tmp", delete=False) as out:
        temporary = Path(out.name)
        try:
            out.write("\n".join(kept) + "\n")
            out.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def staff_field(name, label, pattern):
    sender = name == "DATAGHOR_ALERT_FROM"
    if sender:
        print("For your own Resend inbox, press Enter for onboarding@resend.dev.")
        print("For another inbox, use a sender on your verified domain.")
    if name.endswith("_KEY"):
        print("Paste the full new key with Ctrl+Shift+V. Nothing will appear while you paste.")
    while True:
        if name.endswith("_KEY"):
            value = getpass.getpass(label + " (hidden) > ").strip()
            value = re.sub(r"^(?:RESEND_API_KEY|DATAGHOR_ALERT_RESEND_KEY)\s*=\s*", "", value)
            if len(value) >= 2 and value[0] in ("'", '"') and value[-1] == value[0]:
                value = value[1:-1].strip()
            if re.fullmatch(pattern, value):
                return value
            if not value:
                print("The key field was empty. Paste again, then press Enter.")
            else:
                print("Expected a full Resend key starting with re_. A masked key or name will not work.")
            print("Your addresses are still entered. Press Ctrl+C to cancel.")
        else:
            value = input(label + " > ").strip()
            if sender and not value:
                return "onboarding@resend.dev"
            if sender and value.lower().endswith(("@gmail.com", "@googlemail.com")):
                print("Gmail cannot be your Resend sender. Press Enter for the test sender or use your verified domain.")
                continue
            if re.fullmatch(pattern, value) and not value.lower().endswith(".test"):
                return value
            print("Enter one email address without a display name. Local .test addresses cannot receive external mail.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=FIELDS)
    parser.add_argument("--standalone", action="store_true", help="Use the separate port 3000 demo")
    parser.add_argument("--disable", action="store_true", help="Remove the selected provider settings")
    args = parser.parse_args()
    migrate(ROOT)
    path = ROOT / ".env"
    prefix = "" if args.standalone else Profile(ROOT, "paired").prefix
    if args.provider == "staff-alerts":
        if args.standalone:
            parser.error("Staff alerts use the Prisma presentation.")
        prefix = Profile(ROOT, "cloud").prefix
    if path.is_symlink() or not path.is_file():
        raise SystemExit("Set up the chosen local demo first. See docs/providers.md.")
    if not args.disable and not sys.stdin.isatty():
        raise SystemExit("Use a private interactive terminal. Keys cannot be passed as arguments or piped.")
    warnings.simplefilter("error", getpass.GetPassWarning)
    values = {}
    for name, label, pattern in FIELDS[args.provider]:
        value = ""
        if not args.disable and args.provider == "staff-alerts":
            value = staff_field(name, label, pattern)
            if value == "onboarding@resend.dev":
                print("Use the email address on your Resend account as the administrator inbox.")
        elif not args.disable:
            prompt = getpass.getpass if name.endswith("_KEY") else input
            value = prompt(label + " > ").strip()
            if not re.fullmatch(pattern, value) or (pattern == EMAIL and value.lower().endswith(".test")):
                raise SystemExit(f"Invalid {label.lower()}. No settings changed.")
        values[name] = value
    if args.provider == "staff-alerts":
        values["DATAGHOR_ALERT_CHANNEL"] = "local" if args.disable else "resend"
    update(path, values, prefix)
    if args.provider == "staff-alerts":
        print("Local inbox selected." if args.disable else "Resend settings saved privately. No test email sent.")
        print("Apply the new alert settings with python3 scripts/import_padma.py --prisma --no-build")
        return
    print(f"Updated {path.parent.name}/{path.name}. Recreate the API as shown in docs/providers.md.")


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        raise SystemExit("Input cancelled or hidden entry unavailable.") from None
