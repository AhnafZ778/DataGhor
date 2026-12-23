"""Server-side mapping for the dedicated Padma source. No SQL identifiers from clients."""

from contextlib import contextmanager

from fastapi import HTTPException
from sqlalchemy import make_url, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.demo import COMPANY_ID
from app.features.catalog_consent.scanner import source_for

COLUMNS = ("full_name", "address", "national_id", "email", "city")
DIRECT_VIEW = "padma_source.scan_customer_profiles"
LOCAL_VIEW = "public.scan_customer_profiles"


def direct():
    cfg = settings().scan_connections.get(str(COMPANY_ID))
    return bool(
        cfg and cfg.schema_name == "padma_source" and cfg.table_name == "scan_customer_profiles"
    )


def source_label():
    if not direct():
        return "Padma Market"
    url = make_url(settings().scan_connections[str(COMPANY_ID)].dsn.get_secret_value())
    if url.host == "db.prisma.io" and url.query.get("sslmode") == "verify-full":
        return "Prisma Postgres"
    return "Local PostgreSQL rehearsal"


def view_name():
    return DIRECT_VIEW if direct() else LOCAL_VIEW


@contextmanager
def reader():
    engine, schema, name, external = source_for(COMPANY_ID)
    try:
        if (
            not external
            or (schema, name)
            not in {
                ("public", "scan_customer_profiles"),
                ("padma_source", "scan_customer_profiles"),
            }
            or f"{schema}.{name}" != view_name()
        ):
            raise LookupError("The Padma read-only view is not configured.")
        with engine.connect() as conn, conn.begin():
            conn.execute(text("SET TRANSACTION READ ONLY"))
            conn.execute(text("SET LOCAL statement_timeout = '4s'"))
            yield conn
    finally:
        if external:
            engine.dispose()


def pull_rows(fields: list[str], ids: list[int]) -> list[dict]:
    if not direct() or not fields or not set(fields).issubset(COLUMNS):
        raise HTTPException(409, "Check the connection and choose available source columns.")
    # Construct the projection from static names only, after checking the active selection.
    projection = ", ".join(name for name in COLUMNS if name in fields)
    try:
        with reader() as conn:
            rows = (
                conn.execute(
                    text(
                        f"SELECT customer_id, protection_revision, {projection} FROM {DIRECT_VIEW} "
                        "WHERE customer_id = ANY(:ids) ORDER BY customer_id"
                    ),
                    {"ids": ids},
                )
                .mappings()
                .all()
            )
    except (LookupError, SQLAlchemyError) as exc:
        raise HTTPException(
            503, "The selected source values could not be read. Retry the import."
        ) from exc
    if len(rows) != len(ids) or {r["customer_id"] for r in rows} != set(ids):
        raise HTTPException(409, "The customer list changed. Refresh the source count.")
    if any(not isinstance(row[name], str) for row in rows for name in fields):
        raise HTTPException(422, "A selected field is unavailable. Review the source data.")
    return [
        {
            "customer": row["customer_id"],
            "revision": row["protection_revision"],
            "values": {name: row[name] for name in fields},
        }
        for row in rows
    ]
