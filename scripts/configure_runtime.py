"""Run as the migration owner after migrations; secrets only from environment."""

import os

import psycopg
from dotenv import load_dotenv
from psycopg import sql


def main() -> None:
    load_dotenv()
    url = os.environ["MIGRATION_DATABASE_URL"].replace(
        "postgresql+psycopg://", "postgresql://", 1
    )
    password = os.environ["RUNTIME_PASSWORD"]
    if len(password) < 16:
        raise ValueError("Set RUNTIME_PASSWORD with at least 16 characters")
    with psycopg.connect(url) as connection:
        if not connection.execute(
            "SELECT 1 FROM pg_roles WHERE rolname='app_runtime'"
        ).fetchone():
            connection.execute(
                "CREATE ROLE app_runtime LOGIN NOSUPERUSER "
                "NOCREATEDB NOCREATEROLE NOINHERIT"
            )
        connection.execute(
            sql.SQL("ALTER ROLE app_runtime PASSWORD {}").format(sql.Literal(password))
        )
        connection.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
        connection.execute("GRANT USAGE ON SCHEMA public TO app_runtime")
        connection.execute(
            "GRANT SELECT, INSERT, UPDATE, DELETE "
            "ON ALL TABLES IN SCHEMA public TO app_runtime"
        )
        connection.execute(
            "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_runtime"
        )
        connection.execute("REVOKE ALL ON audit_events FROM app_runtime")
        connection.execute("GRANT SELECT, INSERT ON audit_events TO app_runtime")
        connection.execute("REVOKE ALL ON alembic_version FROM app_runtime")
    print("Runtime grants configured")


if __name__ == "__main__":
    main()
