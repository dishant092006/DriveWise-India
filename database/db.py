"""SQLite connection and schema initialization helpers."""

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Iterator


DATABASE_DIR = Path(__file__).resolve().parent
DEFAULT_DATABASE_PATH = DATABASE_DIR / "autoinsight.db"
SCHEMA_PATH = DATABASE_DIR / "schema.sql"
SCHEMA_VERSION = 8
DatabasePath = str | Path


def _statements(script: str) -> Iterator[str]:
    statement = ""
    for line in script.splitlines():
        statement += f"{line}\n"
        if sqlite3.complete_statement(statement):
            if statement.strip():
                yield statement
            statement = ""
    if statement.strip():
        raise ValueError("Database schema contains an incomplete SQL statement")


@contextmanager
def get_connection(database_path: DatabasePath = DEFAULT_DATABASE_PATH) -> Iterator[sqlite3.Connection]:
    """Yield a configured SQLite connection and commit or roll back its work."""
    path = str(database_path)
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(path, timeout=5.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database(database_path: DatabasePath = DEFAULT_DATABASE_PATH) -> None:
    """Create or safely upgrade the database schema."""
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    with get_connection(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        for statement in _statements(schema):
            connection.execute(statement)

        prediction_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(predictions)")
        }
        if "training_source" not in prediction_columns:
            connection.execute(
                """
                ALTER TABLE predictions
                ADD COLUMN training_source TEXT NOT NULL DEFAULT 'mixed'
                    CHECK (training_source IN ('synthetic', 'manual', 'mixed', 'public'))
                """
            )
        account_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(accounts)")
        }
        if "is_active" not in account_columns:
            connection.execute(
                "ALTER TABLE accounts ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1))"
            )
        if "must_change_password" not in account_columns:
            connection.execute(
                "ALTER TABLE accounts ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0 CHECK(must_change_password IN (0,1))"
            )
        audit_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(admin_audit_log)")
        }
        if "details" not in audit_columns:
            connection.execute(
                "ALTER TABLE admin_audit_log ADD COLUMN details TEXT NOT NULL DEFAULT '{}'"
            )
        booking_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(booking_requests)")
        }
        if "payment_status" not in booking_columns:
            connection.execute(
                "ALTER TABLE booking_requests ADD COLUMN payment_status TEXT NOT NULL DEFAULT 'Pending' CHECK (payment_status IN ('Paid', 'Pending', 'Partial'))"
            )
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
