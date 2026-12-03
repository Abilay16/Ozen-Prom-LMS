"""категория слушателей (ИТР / рабочие) у потока и у курса

У ИТР и рабочих разные курсы (свои материалы и тест). Категория выбирается
на весь поток, и людям назначается курс этой категории — должность не
важна. Курсы без категории — для всех (как раньше, ozenlms).

Revision ID: 0014_staff_category
Revises: 0013_asbr_sync
Create Date: 2026-12-03
"""
from alembic import op

revision = '0014_staff_category'
down_revision = '0013_asbr_sync'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE training_batches ADD COLUMN IF NOT EXISTS staff_category VARCHAR(16)")
    op.execute("ALTER TABLE courses ADD COLUMN IF NOT EXISTS staff_category VARCHAR(16)")


def downgrade():
    op.execute("ALTER TABLE courses DROP COLUMN IF EXISTS staff_category")
    op.execute("ALTER TABLE training_batches DROP COLUMN IF EXISTS staff_category")
