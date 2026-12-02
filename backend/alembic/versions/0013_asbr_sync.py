"""справочник сотрудников ӨМГ из ASBR (корпоративная установка)

- asbr_employees — зеркало списка работающих из ASBR (только выбранные ПСП);
  по нему набирают потоки, учётная запись создаётся при первом включении.
- asbr_sync_runs — журнал синхронизаций с отчётом.
- organizations.asbr_company_id / login_code — какому ПСП в ASBR соответствует
  организация и с какого кода начинаются логины её сотрудников (ngdu1-1812).
- users.asbr_employee_id — с кем в ASBR связана учётная запись. При переводе
  диспетчеры удаляют запись и заводят новую, связь переносится синхронизацией.
- users.department — отдел/цех; users.old_logins — прежние логины после
  перевода, по ним тоже пускает.

Revision ID: 0013_asbr_sync
Revises: 0012_protocol_discipline
Create Date: 2026-12-02
"""
from alembic import op

revision = '0013_asbr_sync'
down_revision = '0012_protocol_discipline'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE organizations ADD COLUMN IF NOT EXISTS asbr_company_id INTEGER")
    op.execute("ALTER TABLE organizations ADD COLUMN IF NOT EXISTS login_code VARCHAR(16)")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_organizations_asbr_company "
               "ON organizations (asbr_company_id) WHERE asbr_company_id IS NOT NULL")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_organizations_login_code "
               "ON organizations (lower(login_code)) WHERE login_code IS NOT NULL")

    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS asbr_employee_id INTEGER")
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS department VARCHAR(255)")
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS old_logins VARCHAR(100)[]")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_users_asbr_employee "
               "ON users (asbr_employee_id) WHERE asbr_employee_id IS NOT NULL")
    op.execute("CREATE INDEX IF NOT EXISTS ix_users_old_logins ON users USING gin (old_logins)")

    op.execute("""
        CREATE TABLE IF NOT EXISTS asbr_employees (
            employee_id     INTEGER PRIMARY KEY,
            full_name       VARCHAR(255) NOT NULL,
            normalized_name VARCHAR(255) NOT NULL,
            employee_number VARCHAR(32),
            company_id      INTEGER NOT NULL,
            organization_id UUID REFERENCES organizations(id) ON DELETE SET NULL,
            position_name   VARCHAR(255),
            department_name VARCHAR(255),
            is_active       BOOLEAN NOT NULL DEFAULT TRUE,
            first_seen_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_seen_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
            gone_at         TIMESTAMPTZ
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_asbr_employees_name ON asbr_employees (normalized_name)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_asbr_employees_org ON asbr_employees (organization_id, is_active)")

    op.execute("""
        CREATE TABLE IF NOT EXISTS asbr_sync_runs (
            id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            started_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
            finished_at  TIMESTAMPTZ,
            trigger      VARCHAR(16) NOT NULL,
            status       VARCHAR(16) NOT NULL,
            stats        JSONB,
            report       JSONB,
            error        TEXT
        )
    """)


def downgrade():
    op.execute("DROP TABLE IF EXISTS asbr_sync_runs")
    op.execute("DROP TABLE IF EXISTS asbr_employees")
    op.execute("DROP INDEX IF EXISTS ix_users_old_logins")
    op.execute("DROP INDEX IF EXISTS uq_users_asbr_employee")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS old_logins")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS department")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS asbr_employee_id")
    op.execute("DROP INDEX IF EXISTS uq_organizations_login_code")
    op.execute("DROP INDEX IF EXISTS uq_organizations_asbr_company")
    op.execute("ALTER TABLE organizations DROP COLUMN IF EXISTS login_code")
    op.execute("ALTER TABLE organizations DROP COLUMN IF EXISTS asbr_company_id")
