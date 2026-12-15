"""убрать подписанта удостоверений из протокола

Удостоверение подписывается ЭЦП председателя комиссии; отдельный подписант
в протоколе (0018) оказался не нужен.

Revision ID: 0019_drop_cert_signer
Revises: 0018_cert_signer
Create Date: 2026-12-15
"""
from alembic import op

revision = '0019_drop_cert_signer'
down_revision = '0018_cert_signer'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE protocols DROP COLUMN IF EXISTS cert_signer_title")
    op.execute("ALTER TABLE protocols DROP COLUMN IF EXISTS cert_signer_name")


def downgrade():
    op.execute("ALTER TABLE protocols ADD COLUMN IF NOT EXISTS cert_signer_name VARCHAR(255)")
    op.execute("ALTER TABLE protocols ADD COLUMN IF NOT EXISTS cert_signer_title VARCHAR(255)")
