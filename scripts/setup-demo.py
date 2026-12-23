"""Initialize the private root .env and merge older demo settings."""
from pathlib import Path

from env_profiles import migrate

migrate(Path(__file__).resolve().parents[1])
print("DataGhor/.env is ready.")
