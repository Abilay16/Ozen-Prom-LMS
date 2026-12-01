"""вид обучения «ГПМ (Грузоподъемные механизмы)»

Протокол и удостоверение — по бланку ПромБез, но в перечне актов только
Правила для грузоподъёмных механизмов. Основание, приказ и вид проверки по
умолчанию копируются с ПромБез. Заводится выключенным: включается в той
установке, где ГПМ проводят (ozenlms.kz).

Revision ID: 0012_training_type_gpm
Revises: 0011_protocol_staff_category
Create Date: 2026-12-01
"""
from alembic import op

revision = '0012_training_type_gpm'
down_revision = '0011_protocol_staff_category'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        INSERT INTO training_types (id, code, name_ru, name_short, validity_years, is_active,
                                    default_order_number, default_order_date,
                                    default_legal_basis, default_check_type)
        SELECT gen_random_uuid(), 'gpm', 'ГПМ (Грузоподъемные механизмы)', 'ГПМ',
               COALESCE(pb.validity_years, 1), false,
               pb.default_order_number, pb.default_order_date,
               pb.default_legal_basis, pb.default_check_type
        FROM (SELECT 1) one
        LEFT JOIN training_types pb ON pb.code = 'prombez'
        ON CONFLICT (code) DO NOTHING
    """)


def downgrade():
    op.execute("""
        DELETE FROM training_types t WHERE t.code = 'gpm'
          AND NOT EXISTS (SELECT 1 FROM protocols p WHERE p.training_type_id = t.id)
          AND NOT EXISTS (SELECT 1 FROM certificates c WHERE c.training_type_id = t.id)
    """)
