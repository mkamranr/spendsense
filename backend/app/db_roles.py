"""Enables login for the least-privilege application role after migrations:
`python -m app.db_roles` (run by docker-entrypoint.sh as the owner).

The role and its grants come from migration 0008; its password comes from
SPENDSENSE_DATABASE_URL, so nothing secret is stored in migrations.
"""

import sys

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import get_settings

APP_ROLE = "spendsense_app"


def main() -> int:
    s = get_settings()
    if not s.migration_database_url:
        print("db_roles: no SPENDSENSE_MIGRATION_DATABASE_URL; the app uses the owner role (row-level security not enforced)")
        return 0
    app_url, owner_url = make_url(s.database_url), make_url(s.migration_database_url)
    if app_url.username != APP_ROLE:
        print(f"db_roles: SPENDSENSE_DATABASE_URL should use the {APP_ROLE} role for row-level security", file=sys.stderr)
        return 0
    if not app_url.password:
        print("db_roles: SPENDSENSE_DATABASE_URL has no password for the application role", file=sys.stderr)
        return 1
    with create_engine(owner_url).begin() as conn:
        # Idempotent, so a database restored onto a fresh server (where the role or its
        # grants may be missing) works again on the next start.
        conn.execute(text(f"""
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
        """))
        # ALTER ROLE can't take bind parameters; quote_literal makes the password a safe literal.
        literal = conn.execute(text("SELECT quote_literal(:p)"), {"p": app_url.password}).scalar_one()
        conn.execute(text(f"ALTER ROLE {APP_ROLE} WITH LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD {literal}"))
        superuser = conn.execute(text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = :r"), {"r": APP_ROLE}).scalar()
        if superuser:
            print(f"db_roles: {APP_ROLE} must not be a superuser", file=sys.stderr)
            return 1
    print(f"db_roles: {APP_ROLE} can log in; row-level security is enforced")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
