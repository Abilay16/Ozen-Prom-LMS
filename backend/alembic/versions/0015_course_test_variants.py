"""несколько тестов у курса: варианты и языки

У курса может быть несколько тестов: варианты («Добыча», «Транспорт»…) и
языки (қазақша / русский). Слушатель выбирает вариант и язык перед тестом.
Тест без названия и языка — единственный тест курса, как раньше.

Revision ID: 0015_course_test_variants
Revises: 0014_staff_category
Create Date: 2026-12-09
"""
from alembic import op

revision = '0015_course_test_variants'
down_revision = '0014_staff_category'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE tests DROP CONSTRAINT IF EXISTS tests_course_id_key")
    op.execute("CREATE INDEX IF NOT EXISTS ix_tests_course_id ON tests (course_id)")
    op.execute("ALTER TABLE tests ADD COLUMN IF NOT EXISTS title VARCHAR(255)")
    op.execute("ALTER TABLE tests ADD COLUMN IF NOT EXISTS language VARCHAR(8)")
    op.execute("ALTER TABLE tests ADD COLUMN IF NOT EXISTS sort_order INTEGER NOT NULL DEFAULT 0")


def downgrade():
    op.execute("ALTER TABLE tests DROP COLUMN IF EXISTS sort_order")
    op.execute("ALTER TABLE tests DROP COLUMN IF EXISTS language")
    op.execute("ALTER TABLE tests DROP COLUMN IF EXISTS title")
    op.execute("DROP INDEX IF EXISTS ix_tests_course_id")
    op.execute("ALTER TABLE tests ADD CONSTRAINT tests_course_id_key UNIQUE (course_id)")
