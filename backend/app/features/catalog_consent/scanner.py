# Owner: Anik Rahman
import re
from uuid import UUID, uuid4

from sqlalchemy import MetaData, Table, create_engine, inspect, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.contracts import Category, ScanFinding
from app.core.db import engine
from app.core.demo import COMPANY_ID
from app.features.catalog_consent.models import Finding, ScannerFixture
from app.features.integration.models import StoreConnection
from app.features.secure_access.models import ApiKey


def classify(column: str, values: list) -> tuple[tuple[str, ...], Category]:
    label = column.lower()
    samples = [str(value).strip()[:100] for value in values if value is not None]
    indicators = []
    if re.search(r"(^|_)(nid|national_id)(_|$)", label) or any(
        re.fullmatch(r"(?:\d{10}|\d{13}|\d{17})", sample) for sample in samples
    ):
        indicators.append("nid_candidate")
    if any(re.fullmatch(r"\+8801\d{9}", sample) for sample in samples):
        indicators.append("bangladesh_mobile")
    if re.search(r"(diagnos|patient|medical|health|prescription)", label) or any(
        re.search(r"\b(diabetes|asthma|diagnosis|prescription)\b", sample, re.I)
        for sample in samples
    ):
        indicators.append("medical_data")
    if re.search(r"(bank|iban|routing_number|card_number)", label) or any(
        re.fullmatch(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}", re.sub(r"\s", "", sample), re.I)
        or re.search(r"\b(?:bank account|routing number|account number)\b", sample, re.I)
        for sample in samples
    ):
        indicators.append("bank_data")
    if any(indicator in indicators for indicator in ("nid_candidate", "medical_data", "bank_data")):
        return tuple(indicators), Category.RESTRICTED
    if indicators or re.search(r"(phone|mobile|email|address|full_name)", label):
        return tuple(indicators or ["contact_column"]), Category.CONFIDENTIAL
    if label.startswith("public_"):
        return ("public_label",), Category.PUBLIC
    return ("metadata_only",), Category.INTERNAL


def source_for(company_id: UUID) -> tuple[Engine, str, str | None, bool]:
    connection = settings().scan_connections.get(str(company_id))
    if connection is None:
        if settings().demo_mode and company_id == COMPANY_ID:
            return engine("main"), "public", ScannerFixture.__tablename__, False
        raise LookupError("No read-only PostgreSQL source is configured for this company.")
    return create_engine(
        connection.dsn.get_secret_value(),
        connect_args={"connect_timeout": 4},
        hide_parameters=True,
    ), connection.schema_name, connection.table_name, True


def scan(company_id: UUID, db: Session) -> int:
    if settings().pairing_secret:
        connection = db.get(StoreConnection, company_id)
        key = connection.key_ids.get("company") if connection else None
        credential = db.get(ApiKey, UUID(key)) if key else None
        if not credential or credential.revoked_at or credential.company_id != company_id:
            raise LookupError("Connect Padma Market from the company overview first.")
    source, schema, selected_table, dispose = source_for(company_id)
    discoveries = []
    try:
        with source.connect() as connection, connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            connection.execute(text("SET LOCAL statement_timeout = '4s'"))
            inspector = inspect(connection)
            tables = inspector.get_table_names(schema=schema)
            if selected_table:
                tables += inspector.get_view_names(schema=schema)
            if selected_table:
                if selected_table not in tables:
                    raise LookupError("The configured source table does not exist.")
                tables = [selected_table]
            for name in sorted(tables):
                table = Table(name, MetaData(), schema=schema, autoload_with=connection)
                columns = list(table.columns)
                if not columns:
                    continue
                # Dedicated Padma imports classify column names only. Never sample profiles
                # before approval, including on automatic and manually requested rescans.
                metadata_only = schema == "padma_source" and name == "scan_customer_profiles"
                rows = [] if metadata_only else connection.execute(select(*columns).limit(24)).mappings().all()
                for col in columns:
                    signals, category = classify(col.name, [row[col.name] for row in rows])
                    discoveries.append({
                        "id": uuid4(), "company_id": company_id, "source": f"{schema}.{name}",
                        "column_label": col.name, "column_type": type(col.type).__name__,
                        "indicators": list(signals), "suggested_category": category,
                    })
    finally:
        if dispose:
            source.dispose()
    for start in range(0, len(discoveries), 250):
        insert_rows = insert(Finding).values(discoveries[start:start + 250])
        db.execute(insert_rows.on_conflict_do_update(
            index_elements=["company_id", "source", "column_label"],
            set_={
                "column_type": insert_rows.excluded.column_type,
                "indicators": insert_rows.excluded.indicators,
                "suggested_category": insert_rows.excluded.suggested_category,
            },
        ))
    return len(discoveries)


def finding_view(finding: Finding) -> ScanFinding:
    return ScanFinding(
        id=finding.id, company_id=finding.company_id, column_label=finding.column_label,
        column_type=finding.column_type, indicators=tuple(finding.indicators),
        suggested_category=Category(finding.suggested_category),
        reviewed_category=Category(finding.reviewed_category) if finding.reviewed_category else None,
    )
