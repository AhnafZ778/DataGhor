"""Preserve earlier partner decisions in the tenant-wide request ledger."""
import hashlib
import json

import sqlalchemy as sa
from alembic import op

revision = "main_gateway_0014"
down_revision = "main_export_cases_0013"


def upgrade():
    op.add_column("export_reviews", sa.Column("assessment", sa.JSON(none_as_null=True)))
    conn = op.get_bind()
    for old in conn.execute(sa.text("SELECT * FROM partner_disclosure_attempts")).mappings():
        evidence = old["evidence"] or {}
        reason = old["reason"] or "approved"
        allowed = old["disclosure_id"] is not None
        payload = {"subject_id": str(old["subject_id"]), "purpose": old["purpose"], "request_id": str(old["request_id"])}
        fingerprint = hashlib.sha256((f'partner:{old["partner_id"]}:' + json.dumps(payload, separators=(",", ":"))).encode()).hexdigest()
        decision = {
            "legacy": True, "source": "Partner API", "destination": str(old["partner_id"]),
            "route": "sms" if old["purpose"] == "promo_sms" else "courier",
            "purpose": old["purpose"], "fields": evidence.get("fields", []), "count": 1, "limit": 1,
            "reason": reason, "allowed": allowed, "released": "yes" if allowed else "no",
            "policy": evidence.get("policy_version"), "mask_name": evidence.get("mask_name"),
        }
        conn.execute(sa.text("""
            INSERT INTO export_reviews(company_id, request_id, created_at, key_id, partner_id,
                                       fingerprint, status, decision, events)
            VALUES (:company_id,:request_id,:occurred_at,:key_id,:partner_id,
                    :fingerprint,:status,CAST(:decision AS json),CAST(:events AS json))
            ON CONFLICT DO NOTHING
        """), {**old, "key_id": evidence.get("service"), "fingerprint": fingerprint,
               "status": "delivered" if allowed else "blocked", "decision": json.dumps(decision),
               "events": json.dumps([{"at": old["occurred_at"].isoformat(), "action": reason}])})


def downgrade():
    op.drop_column("export_reviews", "assessment")
    op.execute("DELETE FROM export_reviews WHERE decision->>'legacy' = 'true'")
