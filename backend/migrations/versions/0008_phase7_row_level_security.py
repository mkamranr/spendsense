"""phase7: least-privilege application role and PostgreSQL row-level security

Defense in depth (spec §17.3). Every query already filters by the authenticated user;
these policies make the database refuse other users' rows even if a query forgets.

* `spendsense_app` is the role the API and worker connect as: data access only (no
  DDL, no TRUNCATE, not a superuser, cannot bypass RLS). The owner role keeps running
  migrations. scripts/setup.sh gives the role a password and app.db_roles enables login.
* Each transaction carries `app.user_id`: the signed-in user's id, or 'system' for
  login/registration, background jobs and housekeeping. With no scope set every
  per-user row is invisible, so a code path that forgets to scope fails closed.

Revision ID: 0008
Revises: 0007
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0008"
down_revision: Union[str, Sequence[str], None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

APP_ROLE = "spendsense_app"

# Tables whose rows belong to exactly one user (user_id NOT NULL).
TENANT_TABLES = (
    "ai_insights", "ai_providers", "categories", "categorization_events", "categorization_rules", "credit_cards",
    "notification_settings", "notifications", "recurring_payments", "refresh_tokens", "reports", "statements",
    "transactions", "user_ai_settings", "user_merchant_settings",
)
# Built-in rows (user_id IS NULL) are readable by everyone; only 'system' may change them.
SHARED_TABLES = ("merchants", "merchant_aliases")


def upgrade() -> None:
    op.execute(f"""
    DO $$ BEGIN
      IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
        CREATE ROLE {APP_ROLE} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
      END IF;
      EXECUTE format('GRANT CONNECT ON DATABASE %I TO {APP_ROLE}', current_database());
    END $$;
    GRANT USAGE ON SCHEMA public TO {APP_ROLE};
    GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE};
    GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE};
    REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM {APP_ROLE};
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_ROLE};
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {APP_ROLE};

    CREATE OR REPLACE FUNCTION app_scope_allows(owner uuid) RETURNS boolean
    LANGUAGE sql STABLE PARALLEL SAFE AS $f$
      SELECT CASE coalesce(current_setting('app.user_id', true), '')
        WHEN '' THEN false
        WHEN 'system' THEN true
        ELSE owner IS NOT NULL AND owner = current_setting('app.user_id', true)::uuid
      END
    $f$;
    """)

    for table in TENANT_TABLES:
        op.execute(f"""
        ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
        CREATE POLICY tenant_isolation ON {table}
          USING (app_scope_allows(user_id)) WITH CHECK (app_scope_allows(user_id));
        """)
    for table in SHARED_TABLES:
        op.execute(f"""
        ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
        CREATE POLICY read_builtin_or_own ON {table} FOR SELECT USING (user_id IS NULL OR app_scope_allows(user_id));
        CREATE POLICY write_own ON {table} FOR ALL USING (app_scope_allows(user_id)) WITH CHECK (app_scope_allows(user_id));
        """)
    op.execute("""
    ALTER TABLE users ENABLE ROW LEVEL SECURITY;
    CREATE POLICY self_only ON users USING (app_scope_allows(id)) WITH CHECK (app_scope_allows(id));
    ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY;
    CREATE POLICY tenant_isolation ON audit_logs USING (app_scope_allows(user_id)) WITH CHECK (app_scope_allows(user_id));
    """)


def downgrade() -> None:
    for table in (*TENANT_TABLES, "audit_logs"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}; ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")
    for table in SHARED_TABLES:
        op.execute(f"DROP POLICY IF EXISTS read_builtin_or_own ON {table}; DROP POLICY IF EXISTS write_own ON {table}; "
                   f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")
    op.execute("DROP POLICY IF EXISTS self_only ON users; ALTER TABLE users DISABLE ROW LEVEL SECURITY;")
    op.execute("DROP FUNCTION IF EXISTS app_scope_allows(uuid)")
    op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {APP_ROLE}; REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {APP_ROLE}; "
               f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM {APP_ROLE}; "
               f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM {APP_ROLE}; "
               f"REVOKE USAGE ON SCHEMA public FROM {APP_ROLE}")
