"""Settings loaded from environment variables (.env)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import quote_plus

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine

load_dotenv()


def _flag(name: str, default: str = "no") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "yes", "true"}


@dataclass(frozen=True)
class DbSettings:
    server: str
    database: str
    driver: str
    trusted_connection: bool
    user: str
    password: str
    trust_server_certificate: bool

    @classmethod
    def from_env(cls) -> DbSettings:
        return cls(
            server=os.getenv("DB_SERVER", "localhost"),
            database=os.getenv("DB_NAME", "ERPAnalyst"),
            driver=os.getenv("DB_DRIVER", "ODBC Driver 18 for SQL Server"),
            trusted_connection=_flag("DB_TRUSTED_CONNECTION", "yes"),
            user=os.getenv("DB_USER", ""),
            password=os.getenv("DB_PASSWORD", ""),
            trust_server_certificate=_flag("DB_TRUST_SERVER_CERTIFICATE", "yes"),
        )

    def odbc_string(self, database: str | None = None) -> str:
        """Build a raw ODBC connection string (no secrets are logged)."""
        parts = [
            f"DRIVER={{{self.driver}}}",
            f"SERVER={self.server}",
            f"DATABASE={database or self.database}",
            f"TrustServerCertificate={'yes' if self.trust_server_certificate else 'no'}",
        ]
        if self.trusted_connection:
            parts.append("Trusted_Connection=yes")
        else:
            parts += [f"UID={self.user}", f"PWD={self.password}"]
        return ";".join(parts) + ";"


def get_engine(database: str | None = None, **kwargs) -> Engine:
    """Return a SQLAlchemy engine for SQL Server via pyodbc."""
    settings = DbSettings.from_env()
    url = "mssql+pyodbc:///?odbc_connect=" + quote_plus(settings.odbc_string(database))
    return create_engine(url, fast_executemany=True, **kwargs)
