"""Only the configured demo view is eligible. No browser-supplied SQL or table names."""
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.demo import COMPANY_ID
from app.features.integration.models import StoreSync
from app.features.integration.padma_source import COLUMNS, direct, reader, source_label, view_name


def inventory() -> tuple[int, list[int], list[str]]:
    with reader() as source:
        view = view_name()
        # LIMIT 0 returns the column descriptions without fetching a single customer value.
        headings = set(source.execute(text(f"SELECT * FROM {view} LIMIT 0")).keys())
        fields = [key for key in COLUMNS if key in headings]
        if not fields or "customer_id" not in headings or (direct() and "protection_revision" not in headings):
            raise LookupError("Missing customer identity, revision or selectable columns.")
        total, ids = source.execute(text(
            f"SELECT count(*), array_agg(customer_id ORDER BY customer_id) FROM {view}"
        )).one()
        ids = ids or []
        if len(set(ids)) != total or any(type(i) is not int or not 1 <= i <= 9999 for i in ids):
            raise LookupError("Expected distinct Padma customer numbers.")
        return total, ids, fields


def refresh(plan: StoreSync):
    try:
        plan.total, plan.ids, plan.headings = inventory()
    except (LookupError, SQLAlchemyError) as exc:
        raise HTTPException(503, "Could not count the store. Check the read-only connection and retry.") from exc
    plan.checked_at = datetime.now(UTC)


def discover(generation: UUID) -> StoreSync:
    plan = StoreSync(company_id=COMPANY_ID, generation=generation, scope="idle",
                     fields=[], filter_ids=[], paused=False, run=None, warning=None, heartbeat=None)
    refresh(plan)
    return plan


def selected(plan: StoreSync) -> list[int]:
    if plan.scope == "idle":
        return []
    if plan.scope == "all":
        return plan.ids
    ids = set(plan.filter_ids)
    if plan.scope == "future":
        return [i for i in plan.ids if i not in ids]
    return [i for i in plan.ids if i in ids]


def progress(db, plan: StoreSync) -> dict:
    from collections import Counter

    from app.features.integration.models import SourceLink
    from app.features.storage_retention.models import LinkedRecord, SyncJob

    targets = set(selected(plan))
    counts = Counter()
    if plan.run:
        rows = db.query(SourceLink.reference, SyncJob.status).join(
            LinkedRecord, LinkedRecord.id == SourceLink.record_id,
        ).join(SyncJob, (SyncJob.record_id == LinkedRecord.id) & (SyncJob.version == LinkedRecord.version)).filter(
            SourceLink.sync_run == plan.run, SourceLink.company_id == COMPANY_ID,
            SourceLink.source == "padma-market", LinkedRecord.company_id == COMPANY_ID,
        )
        for ref, status in rows:
            if ref.startswith("PM-") and ref[3:].isdigit() and int(ref[3:]) in targets:
                counts[status] += 1
    warning = plan.warning
    if plan.run and not plan.paused and (datetime.now(UTC) - (plan.heartbeat or plan.checked_at)).total_seconds() > 30:
        warning = "Padma Market has stopped checking in. Start the store to continue. Counts show the last successful read."
    return {
        "source": source_label(), "view": view_name(), "direct": direct(),
        "headings": plan.headings if plan.headings is not None else ([] if direct() else list(COLUMNS)),
        "total": plan.total, "checked_at": plan.checked_at, "ids": plan.ids, "scope": plan.scope,
        "run": plan.run, "paused": plan.paused, "fields": plan.fields, "target": len(targets),
        "chosen": plan.filter_ids if plan.scope == "selected" else [],
        "synced": counts["synced"], "pending": counts["pending"],
        "failed": counts["failed"] + counts["superseded"],
        "warning": warning, "heartbeat": plan.heartbeat,
    }
