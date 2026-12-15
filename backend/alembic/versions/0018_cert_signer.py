"""кто подписывает удостоверения — на каждый протокол

Подписывает руководитель, а в его отсутствие — заместитель и т.д., поэтому
подписант выбирается в протоколе, а не задаётся один раз в настройках.

Revision ID: 0018_cert_signer
Revises: 0017_exam_settings
Create Date: 2026-12-15
"""
from alembic import op

revision = '0018_cert_signer'
down_revision = '0017_exam_settings'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE protocols ADD COLUMN IF NOT EXISTS cert_signer_name VARCHAR(255)")
    op.execute("ALTER TABLE protocols ADD COLUMN IF NOT EXISTS cert_signer_title VARCHAR(255)")


def downgrade():
    op.execute("ALTER TABLE protocols DROP COLUMN IF EXISTS cert_signer_title")
    op.execute("ALTER TABLE protocols DROP COLUMN IF EXISTS cert_signer_name")
