"""Connectivity check for SQL Server.

Usage:
    uv run python -m analyst.check_db            # test connection, report status
    uv run python -m analyst.check_db --create   # also create the project database if missing
"""

from __future__ import annotations

import argparse
import sys

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from analyst.config import DbSettings, get_engine


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the SQL Server connection.")
    parser.add_argument("--create", action="store_true", help="create the database if it does not exist")
    args = parser.parse_args(argv)

    settings = DbSettings.from_env()
    auth = "Windows" if settings.trusted_connection else "SQL login"
    print(f"Server : {settings.server}")
    print(f"Driver : {settings.driver}")
    print(f"Auth   : {auth}")

    try:
        # AUTOCOMMIT is required for CREATE DATABASE.
        engine = get_engine("master", isolation_level="AUTOCOMMIT")
        with engine.connect() as conn:
            version = conn.execute(text("SELECT CAST(SERVERPROPERTY('ProductVersion') AS varchar(32))")).scalar_one()
            edition = conn.execute(text("SELECT CAST(SERVERPROPERTY('Edition') AS varchar(64))")).scalar_one()
            print(f"Version: {version} ({edition})")

            exists = conn.execute(
                text("SELECT COUNT(*) FROM sys.databases WHERE name = :name"), {"name": settings.database}
            ).scalar_one()
            if exists:
                print(f"Database '{settings.database}': exists")
            elif args.create:
                conn.execute(text(f"CREATE DATABASE [{settings.database}]"))
                print(f"Database '{settings.database}': created")
            else:
                print(f"Database '{settings.database}': missing (run with --create)")
    except DBAPIError as exc:
        print(f"FAILED: {exc.orig}", file=sys.stderr)
        return 1

    if not version.startswith("16."):
        print("Note: target is SQL Server 2022 (16.x); other versions may work but are untested.")
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
