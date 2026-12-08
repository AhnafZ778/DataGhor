"""Add catalog, secure access, and partner workflows."""

import sqlalchemy as sa
from alembic import op

revision = "main_coursework_0003"
down_revision = "main_storage_0002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('subjects', sa.Column('address', sa.String(length=240), nullable=True))
    op.add_column('storage_records', sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False))
    op.create_table('catalog_demo_records',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('national_id', sa.String(length=17), nullable=False),
    sa.Column('mobile', sa.String(length=16), nullable=False),
    sa.Column('diagnosis', sa.String(length=80), nullable=False),
    sa.Column('bank_account', sa.String(length=35), nullable=False),
    sa.Column('public_title', sa.String(length=80), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('partner_payment_events',
    sa.Column('id', sa.String(length=100), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('catalog_company_applications',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('trade_license', sa.String(length=100), nullable=False),
    sa.Column('registration_number', sa.String(length=35), nullable=False),
    sa.Column('officer_email', sa.String(length=254), nullable=False),
    sa.Column('state', sa.String(length=16), nullable=False),
    sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('approved_by', sa.Uuid(), nullable=True),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], ),
    sa.PrimaryKeyConstraint('company_id')
    )
    op.create_index(op.f('ix_catalog_company_applications_state'), 'catalog_company_applications', ['state'], unique=False)
    op.create_table('catalog_findings',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('source', sa.String(length=260), nullable=False),
    sa.Column('column_label', sa.String(length=128), nullable=False),
    sa.Column('column_type', sa.String(length=128), nullable=False),
    sa.Column('indicators', sa.JSON(), nullable=False),
    sa.Column('suggested_category', sa.String(length=16), nullable=False),
    sa.Column('reviewed_category', sa.String(length=16), nullable=True),
    sa.Column('reviewed_by', sa.Uuid(), nullable=True),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('company_id', 'source', 'column_label')
    )
    op.create_index(op.f('ix_catalog_findings_company_id'), 'catalog_findings', ['company_id'], unique=False)
    op.create_table('partner_checkout_attempts',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('plan', sa.String(length=16), nullable=False),
    sa.Column('price_id', sa.String(length=80), nullable=False),
    sa.Column('session_id', sa.String(length=120), nullable=True),
    sa.Column('stripe_subscription', sa.String(length=80), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('current_payment', sa.Boolean(), nullable=False),
    sa.Column('access_until', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('session_id'),
    sa.UniqueConstraint('stripe_subscription')
    )
    op.create_index(op.f('ix_partner_checkout_attempts_company_id'), 'partner_checkout_attempts', ['company_id'], unique=False)
    op.create_table('partner_directory',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('state', sa.String(length=16), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_partner_directory_company_id'), 'partner_directory', ['company_id'], unique=False)
    op.create_table('secure_api_keys',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('digest', sa.String(length=64), nullable=False),
    sa.Column('hint', sa.String(length=16), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('digest')
    )
    op.create_index(op.f('ix_secure_api_keys_company_id'), 'secure_api_keys', ['company_id'], unique=False)
    op.create_table('catalog_accounts',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('company_id', sa.Uuid(), nullable=True),
    sa.Column('subject_id', sa.Uuid(), nullable=True),
    sa.Column('email', sa.String(length=254), nullable=False),
    sa.Column('phone', sa.String(length=20), nullable=False),
    sa.Column('password_hash', sa.String(length=180), nullable=False),
    sa.Column('role', sa.String(length=32), nullable=False),
    sa.Column('identity_nonce', sa.LargeBinary(), nullable=True),
    sa.Column('identity_ciphertext', sa.LargeBinary(), nullable=True),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], ),
    sa.ForeignKeyConstraint(['subject_id'], ['subjects.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('email')
    )
    op.create_index(op.f('ix_catalog_accounts_subject_id'), 'catalog_accounts', ['subject_id'], unique=False)
    op.create_table('catalog_consents',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('subject_id', sa.Uuid(), nullable=False),
    sa.Column('purpose', sa.String(length=32), nullable=False),
    sa.Column('granted', sa.Boolean(), nullable=False),
    sa.Column('notice_version', sa.String(length=32), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], ),
    sa.ForeignKeyConstraint(['subject_id'], ['subjects.id'], ),
    sa.PrimaryKeyConstraint('company_id', 'subject_id', 'purpose')
    )
    op.create_table('catalog_disputes',
    sa.Column('correction_id', sa.Uuid(), nullable=False),
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('subject_id', sa.Uuid(), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('requested_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('authority_requested', sa.Boolean(), nullable=False),
    sa.Column('authority_reference', sa.String(length=120), nullable=True),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], ),
    sa.ForeignKeyConstraint(['subject_id'], ['subjects.id'], ),
    sa.PrimaryKeyConstraint('correction_id')
    )
    op.create_index(op.f('ix_catalog_disputes_company_id'), 'catalog_disputes', ['company_id'], unique=False)
    op.create_index(op.f('ix_catalog_disputes_subject_id'), 'catalog_disputes', ['subject_id'], unique=False)
    op.create_table('partner_corrections',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('subject_id', sa.Uuid(), nullable=False),
    sa.Column('field', sa.String(length=24), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('requested_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('document_kind', sa.String(length=12), nullable=False),
    sa.Column('document_nonce', sa.LargeBinary(), nullable=False),
    sa.Column('document_ciphertext', sa.LargeBinary(), nullable=False),
    sa.Column('proposed_value', sa.String(length=240), nullable=False),
    sa.Column('reviewed_by', sa.Uuid(), nullable=True),
    sa.Column('refusal_reason', sa.Text(), nullable=True),
    sa.Column('corrected_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('customer_notified_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('reporting_reference', sa.String(length=120), nullable=True),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], ),
    sa.ForeignKeyConstraint(['subject_id'], ['subjects.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_partner_corrections_company_id'), 'partner_corrections', ['company_id'], unique=False)
    op.create_index(op.f('ix_partner_corrections_subject_id'), 'partner_corrections', ['subject_id'], unique=False)
    op.create_table('partner_disclosures',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('subject_id', sa.Uuid(), nullable=False),
    sa.Column('partner_id', sa.Uuid(), nullable=False),
    sa.Column('purpose', sa.String(length=32), nullable=False),
    sa.Column('shared_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], ),
    sa.ForeignKeyConstraint(['partner_id'], ['partner_directory.id'], ),
    sa.ForeignKeyConstraint(['subject_id'], ['subjects.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_partner_disclosures_company_id'), 'partner_disclosures', ['company_id'], unique=False)
    op.create_index(op.f('ix_partner_disclosures_partner_id'), 'partner_disclosures', ['partner_id'], unique=False)
    op.create_index(op.f('ix_partner_disclosures_subject_id'), 'partner_disclosures', ['subject_id'], unique=False)
    op.create_table('partner_notices',
    sa.Column('action_id', sa.Uuid(), nullable=False),
    sa.Column('partner_id', sa.Uuid(), nullable=False),
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('subject_id', sa.Uuid(), nullable=False),
    sa.Column('action_type', sa.String(length=16), nullable=False),
    sa.Column('delivered_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('acknowledged_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], ),
    sa.ForeignKeyConstraint(['partner_id'], ['partner_directory.id'], ),
    sa.ForeignKeyConstraint(['subject_id'], ['subjects.id'], ),
    sa.PrimaryKeyConstraint('action_id', 'partner_id')
    )
    op.create_index(op.f('ix_partner_notices_company_id'), 'partner_notices', ['company_id'], unique=False)
    op.create_index(op.f('ix_partner_notices_subject_id'), 'partner_notices', ['subject_id'], unique=False)
    op.create_table('secure_export_requests',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('subject_id', sa.Uuid(), nullable=False),
    sa.Column('state', sa.String(length=16), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], ),
    sa.ForeignKeyConstraint(['subject_id'], ['subjects.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_secure_export_requests_company_id'), 'secure_export_requests', ['company_id'], unique=False)
    op.create_index(op.f('ix_secure_export_requests_subject_id'), 'secure_export_requests', ['subject_id'], unique=False)


def downgrade():
    op.drop_table('secure_export_requests')
    op.drop_table('partner_notices')
    op.drop_table('partner_disclosures')
    op.drop_table('partner_corrections')
    op.drop_table('catalog_disputes')
    op.drop_table('catalog_consents')
    op.drop_table('catalog_accounts')
    op.drop_table('secure_api_keys')
    op.drop_table('partner_directory')
    op.drop_table('partner_checkout_attempts')
    op.drop_table('catalog_findings')
    op.drop_table('catalog_company_applications')
    op.drop_table('partner_payment_events')
    op.drop_table('catalog_demo_records')
    op.drop_column('storage_records', 'updated_at')
    op.drop_column('subjects', 'address')
