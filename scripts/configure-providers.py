"""Configure one optional provider in a local DataGhor demo, without contacting it."""
import argparse
import getpass
import re
import sys
import tempfile
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EMAIL = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
FIELDS = {
    "openrouter": [
        ("OPENROUTER_API_KEY", "Replacement OpenRouter key", r"sk-or-[A-Za-z0-9_-]+"),
    ],
    "resend": [
        ("DATAGHOR_RESEND_FROM", "Verified Resend sender address", EMAIL),
        ("DATAGHOR_RESEND_DEMO_RECIPIENT", "Your demo inbox address", EMAIL),
        ("RESEND_API_KEY", "Replacement Resend key", r"re_[A-Za-z0-9_-]+"),
    ],
    "supabase": [
        ("DATAGHOR_SUPABASE_URL", "Supabase project URL", r"https://[a-z0-9]{20}\.supabase\.co/?"),
        ("DATAGHOR_SUPABASE_PUBLISHABLE_KEY", "Supabase publishable key", r"sb_publishable_[A-Za-z0-9_-]+"),
    ],
}


def update(path, values):
    lines = path.read_text().splitlines()
    if "DATAGHOR_DEMO_MODE=true" not in lines:
        raise SystemExit("This tool only configures local demos with DATAGHOR_DEMO_MODE=true.")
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=FIELDS)
    parser.add_argument("--standalone", action="store_true", help="Use the separate port 3000 demo")
    parser.add_argument("--disable", action="store_true", help="Remove the selected provider settings")
    args = parser.parse_args()
    path = ROOT / ".env" if args.standalone else ROOT / "DataGhor-helper" / ".middleware.env"
    if path.is_symlink() or not path.is_file():
        raise SystemExit("Set up the chosen local demo first. See docs/providers.md.")
    if not args.disable and not sys.stdin.isatty():
        raise SystemExit("Use a private interactive terminal. Keys cannot be passed as arguments or piped.")
    warnings.simplefilter("error", getpass.GetPassWarning)
    values = {}
    for name, label, pattern in FIELDS[args.provider]:
        value = ""
        if not args.disable:
            prompt = getpass.getpass if name.endswith("_KEY") else input
            value = prompt(label + " > ").strip()
            if not re.fullmatch(pattern, value) or (pattern == EMAIL and value.lower().endswith(".test")):
                raise SystemExit(f"Invalid {label.lower()}. No settings changed.")
        values[name] = value
    if args.provider == "supabase":
        values["DATAGHOR_SUPABASE_DESTINATIONS"] = "false" if args.disable else "true"
    update(path, values)
    print(f"Updated {path.parent.name}/{path.name}. Recreate the API as shown in docs/providers.md.")


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        raise SystemExit("Input cancelled or hidden entry unavailable.") from None
