"""batch number + dates, users.personnel_number

- training_batches.number: сквозной номер потока (П-0042). Название потока
  повторялось («ТОО «Equipment Support»» ×5) — по нему потоки не различить.
  Существующим потокам номера раздаются по дате создания.
- training_batches.start_date / exam_date: когда учились и когда экзамен.
- users.personnel_number: табельный номер. Уникален внутри организации
  (ПСП): в разных ПСП номера повторяются. Человек = (ПСП, табельный №) —
  надёжнее, чем совпадение ФИО.

Revision ID: 0010_batch_number_personnel
Revises: 0009_discipline_code_active
Create Date: 2026-11-30
"""
from alembic import op

revision = '0010_batch_number_personnel'
down_revision = '0009_discipline_code_active'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE SEQUENCE IF NOT EXISTS training_batch_number_seq")
    op.execute("ALTER TABLE training_batches ADD COLUMN IF NOT EXISTS number INTEGER")
    op.execute("""
        UPDATE training_batches b SET number = s.rn
        FROM (SELECT id, row_number() OVER (ORDER BY created_at, id) AS rn FROM training_batches) s
        WHERE b.id = s.id AND b.number IS NULL
    """)
    op.execute("""
        SELECT setval('training_batch_number_seq',
                      GREATEST((SELECT COALESCE(MAX(number), 0) FROM training_batches), 1),
                      (SELECT COUNT(*) > 0 FROM training_batches))
    """)
    op.execute("ALTER TABLE training_batches ALTER COLUMN number SET DEFAULT nextval('training_batch_number_seq')")
    op.execute("ALTER TABLE training_batches ALTER COLUMN number SET NOT NULL")
    op.execute("ALTER SEQUENCE training_batch_number_seq OWNED BY training_batches.number")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_training_batches_number ON training_batches (number)")

    op.execute("ALTER TABLE training_batches ADD COLUMN IF NOT EXISTS start_date DATE")
    op.execute("ALTER TABLE training_batches ADD COLUMN IF NOT EXISTS exam_date DATE")

    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS personnel_number VARCHAR(32)")
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_users_org_personnel_number
        ON users (organization_id, personnel_number)
        WHERE personnel_number IS NOT NULL AND organization_id IS NOT NULL
    """)


def downgrade():
    op.execute("DROP INDEX IF EXISTS uq_users_org_personnel_number")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS personnel_number")
    op.execute("ALTER TABLE training_batches DROP COLUMN IF EXISTS exam_date")
    op.execute("ALTER TABLE training_batches DROP COLUMN IF EXISTS start_date")
    op.execute("DROP INDEX IF EXISTS uq_training_batches_number")
    op.execute("ALTER TABLE training_batches DROP COLUMN IF EXISTS number")
    op.execute("DROP SEQUENCE IF EXISTS training_batch_number_seq")
