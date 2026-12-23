from uuid import UUID

from sqlalchemy.dialects.postgresql import insert

from app.core.contracts import Actor, Role
from app.core.db import sessions
from app.core.models import Company, Subject

COMPANY_ID = UUID("608be045-264a-4ff3-b335-39c63f1bbde0")
SUBJECT_ID = UUID("831ef2f7-8e7c-4cec-b8f4-6f3dffa3bdcd")
DEMO_PARTNER_ID = UUID("03ed9e34-b47c-4844-a91e-ee8f41e2c122")
OTHER_COMPANY_ID = UUID("9dfac501-0ae2-4d52-b388-09402d0f5442")
OTHER_SUBJECT_ID = UUID("f6363899-78fd-4e3f-a375-e06c609dfe39")


STAFF_EMAILS = {
    Role.COMPANY_DEVELOPER: "admin@gmail.com",
    Role.COMPLIANCE_OFFICER: "reviewer@gmail.com",
}


def demo_actor(role: Role) -> Actor:
    return Actor(
        actor_id=UUID(int=100 + list(Role).index(role)),
        role=role,
        company_id=None if role == Role.SYSTEM_ADMIN else COMPANY_ID,
        subject_id=SUBJECT_ID if role == Role.CUSTOMER else None,
        partner_id=DEMO_PARTNER_ID if role == Role.PARTNER_VENDOR else None,
    )


def seed_foundation() -> None:
    with sessions("main").begin() as db:
        db.execute(
            insert(Company)
            .values(
                [
                    {"id": COMPANY_ID, "name": "Padma Market"},
                    {"id": OTHER_COMPANY_ID, "name": "Meghna Market"},
                ]
            )
            .on_conflict_do_nothing()
        )
        db.execute(
            insert(Subject)
            .values(
                [
                    {"id": SUBJECT_ID, "company_id": COMPANY_ID, "display_name": "Demo Customer"},
                    {
                        "id": OTHER_SUBJECT_ID,
                        "company_id": OTHER_COMPANY_ID,
                        "display_name": "Other Demo Customer",
                    },
                ]
            )
            .on_conflict_do_nothing()
        )
