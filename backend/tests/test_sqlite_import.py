import sqlite3
from datetime import datetime, timezone

import pytest

from scripts.import_sqlite_to_postgres import _read_sqlite_rows


CREATE_LEADS_SQL = """
CREATE TABLE leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_name TEXT NOT NULL,
    contact TEXT,
    inquiry TEXT NOT NULL,
    project_type TEXT NOT NULL,
    requirements TEXT NOT NULL,
    qualification_status TEXT NOT NULL,
    qualification_score INTEGER NOT NULL,
    qualification_factors TEXT NOT NULL,
    missing_information TEXT NOT NULL,
    suggested_questions TEXT NOT NULL,
    response_draft TEXT NOT NULL,
    approved INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""


def _create_source(path, *, requirements: str = '["forms"]') -> None:
    timestamp = "2026-10-05T15:33:42.636798+00:00"
    with sqlite3.connect(path) as connection:
        connection.execute(CREATE_LEADS_SQL)
        connection.execute(
            """
            INSERT INTO leads VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                7,
                "Amina",
                None,
                "Need a website",
                "Web Development",
                requirements,
                "needs_information",
                62,
                '["Scope is clear"]',
                '["Launch date"]',
                '["When should it launch?"]',
                "Human-edited draft\nKeep verbatim.",
                1,
                timestamp,
                timestamp,
            ),
        )


def test_sqlite_source_is_read_and_mapped_without_normalizing_draft(tmp_path):
    source = tmp_path / "leadflow.db"
    _create_source(source)
    before = source.read_bytes()

    rows = _read_sqlite_rows(source)

    assert source.read_bytes() == before
    assert len(rows) == 1
    row = rows[0]
    assert row["id"] == 7
    assert row["requirements"] == ["forms"]
    assert row["approved"] is True
    assert row["response_draft"] == "Human-edited draft\nKeep verbatim."
    assert row["created_at"] == datetime(2026, 10, 5, 15, 33, 42, 636798, tzinfo=timezone.utc)


def test_sqlite_source_rejects_invalid_json_before_import(tmp_path):
    source = tmp_path / "leadflow.db"
    _create_source(source, requirements="not-json")

    with pytest.raises(ValueError, match="invalid JSON in requirements"):
        _read_sqlite_rows(source)
