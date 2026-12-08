"""Add catalog, secure access, and partner workflows."""

import sqlalchemy as sa
from alembic import op

revision = "dhaka_coursework_0003"
down_revision = "dhaka_storage_0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('secure_vault_audit',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('actor_id', sa.Uuid(), nullable=False),
    sa.Column('record_id', sa.Uuid(), nullable=False),
    sa.Column('purpose', sa.String(length=32), nullable=False),
    sa.Column('accessed_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_secure_vault_audit_company_id'), 'secure_vault_audit', ['company_id'], unique=False)
    op.create_index(op.f('ix_secure_vault_audit_record_id'), 'secure_vault_audit', ['record_id'], unique=False)
    op.create_table('secure_vault_tokens',
    sa.Column('token', sa.String(length=26), nullable=False),
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('subject_id', sa.Uuid(), nullable=False),
    sa.Column('record_id', sa.Uuid(), nullable=False),
    sa.Column('nonce', sa.LargeBinary(), nullable=False),
    sa.Column('ciphertext', sa.LargeBinary(), nullable=False),
    sa.PrimaryKeyConstraint('token'),
    sa.UniqueConstraint('nonce', name='uq_secure_vault_nonce')
    )
    op.create_index(op.f('ix_secure_vault_tokens_company_id'), 'secure_vault_tokens', ['company_id'], unique=False)
    op.create_index(op.f('ix_secure_vault_tokens_subject_id'), 'secure_vault_tokens', ['subject_id'], unique=False)


def downgrade():
    op.drop_table('secure_vault_tokens')
    op.drop_table('secure_vault_audit')
