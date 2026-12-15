"""экзамен: N случайных вопросов, продолжение попытки, пересдача

- tests.exam_question_count: сколько вопросов выдавать на экзамене (0 — все);
- test_attempts.question_ids: какие вопросы выпали в этой попытке и в каком
  порядке — по ним считается результат и восстанавливается прерванная попытка;
- test_attempts.draft_answers: ответы, сохранённые во время экзамена (сел
  телефон, закрыли вкладку — ответы не пропадут);
- user_course_assignments.extra_attempts: попытки, выданные админом на пересдачу
  (история прежних попыток больше не удаляется).

Revision ID: 0017_exam_settings
Revises: 0016_material_folders
Create Date: 2026-12-15
"""
from alembic import op

revision = '0017_exam_settings'
down_revision = '0016_material_folders'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE tests ADD COLUMN IF NOT EXISTS exam_question_count INTEGER NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE test_attempts ADD COLUMN IF NOT EXISTS question_ids JSON")
    op.execute("ALTER TABLE test_attempts ADD COLUMN IF NOT EXISTS draft_answers JSON")
    op.execute("ALTER TABLE user_course_assignments ADD COLUMN IF NOT EXISTS extra_attempts INTEGER NOT NULL DEFAULT 0")


def downgrade():
    op.execute("ALTER TABLE user_course_assignments DROP COLUMN IF EXISTS extra_attempts")
    op.execute("ALTER TABLE test_attempts DROP COLUMN IF EXISTS draft_answers")
    op.execute("ALTER TABLE test_attempts DROP COLUMN IF EXISTS question_ids")
    op.execute("ALTER TABLE tests DROP COLUMN IF EXISTS exam_question_count")
