"""protocols.staff_category + вид обучения «Гражданская оборона»

- protocols.staff_category: 'itr' | 'workers' | NULL. Раньше ИТР/рабочие
  угадывались по сроку (3 года / 1 год), но у ПТМ срок от категории не
  зависит, а бланк протокола у ИТР и рабочих разный. Существующим БиОТ и
  ПромБез категория проставляется по сроку — так, как её и выбирали.
- training_types 'go' (ГО). Заводится выключенным: на ozenlms его нет,
  в корпоративной установке включается в справочнике.

Revision ID: 0011_protocol_staff_category
Revises: 0010_batch_number_personnel
Create Date: 2026-11-30
"""
from alembic import op

revision = '0011_protocol_staff_category'
down_revision = '0010_batch_number_personnel'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE protocols ADD COLUMN IF NOT EXISTS staff_category VARCHAR(16)")
    op.execute("""
        UPDATE protocols p SET staff_category =
            CASE p.validity_years_override WHEN 3 THEN 'itr' WHEN 1 THEN 'workers' END
        FROM training_types t
        WHERE t.id = p.training_type_id AND t.code IN ('biot', 'prombez')
          AND p.staff_category IS NULL AND p.validity_years_override IN (1, 3)
    """)
    op.execute(
        "INSERT INTO training_types (id, code, name_ru, name_short, validity_years, is_active) "
        "VALUES (gen_random_uuid(), 'go', 'Гражданская оборона', 'ГО', 1, false) "
        "ON CONFLICT (code) DO NOTHING"
    )


def downgrade():
    op.execute("ALTER TABLE protocols DROP COLUMN IF EXISTS staff_category")
