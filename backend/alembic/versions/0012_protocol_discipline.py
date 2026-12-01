"""протокол по дисциплине потока + курс ГПМ под ПромБез

- protocols.discipline_id — какая дисциплина потока оформляется протоколом
  (в потоке их бывает несколько: ПромБез и ГПМ, у которых один вид обучения).
- protocols.course_variant / certificates.course_variant — курс со своим
  бланком ('gpm'), запоминается при оформлении.

Revision ID: 0012_protocol_discipline
Revises: 0011_protocol_staff_category
Create Date: 2026-12-01
"""
from alembic import op

revision = '0012_protocol_discipline'
down_revision = '0011_protocol_staff_category'
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "ALTER TABLE protocols ADD COLUMN IF NOT EXISTS discipline_id UUID "
        "REFERENCES disciplines(id) ON DELETE SET NULL"
    )
    op.execute("ALTER TABLE protocols ADD COLUMN IF NOT EXISTS course_variant VARCHAR(16)")
    op.execute("ALTER TABLE certificates ADD COLUMN IF NOT EXISTS course_variant VARCHAR(16)")


def downgrade():
    op.execute("ALTER TABLE certificates DROP COLUMN IF EXISTS course_variant")
    op.execute("ALTER TABLE protocols DROP COLUMN IF EXISTS course_variant")
    op.execute("ALTER TABLE protocols DROP COLUMN IF EXISTS discipline_id")
