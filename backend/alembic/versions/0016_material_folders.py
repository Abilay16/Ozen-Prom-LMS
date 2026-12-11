"""папки материалов курса

Материалы курса раскладываются по папкам (Презентации, Нормативные
документы…). Удаление папки не удаляет материалы — они остаются без папки.

Revision ID: 0016_material_folders
Revises: 0015_course_test_variants
Create Date: 2026-12-11
"""
from alembic import op

revision = '0016_material_folders'
down_revision = '0015_course_test_variants'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE IF NOT EXISTS course_material_folders (
            id UUID PRIMARY KEY,
            course_id UUID NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
            name VARCHAR(255) NOT NULL,
            sort_order INTEGER NOT NULL DEFAULT 0
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_course_material_folders_course_id ON course_material_folders (course_id)")
    op.execute("""
        ALTER TABLE course_materials ADD COLUMN IF NOT EXISTS folder_id UUID
            REFERENCES course_material_folders(id) ON DELETE SET NULL
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_course_materials_folder_id ON course_materials (folder_id)")


def downgrade():
    op.execute("ALTER TABLE course_materials DROP COLUMN IF EXISTS folder_id")
    op.execute("DROP TABLE IF EXISTS course_material_folders")
