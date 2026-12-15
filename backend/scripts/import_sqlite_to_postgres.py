"""Import the existing SQLite leads into an empty PostgreSQL database.

Run from ``backend`` after applying Alembic migrations:

    python -m scripts.import_sqlite_to_postgres

The SQLite source is opened read-only. PostgreSQL inserts, verification, and
identity-sequence advancement occur in a single transaction. The importer
refuses a non-empty target to prevent duplicate or partial re-imports.
"""
import argparse
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, text

from app.core.config import settings
from app.db.database import SessionLocal, engine
from app.db.models import Lead

JSON_FIELDS = (
    "requirements",
    "qualification_factors",
    "missing_information",
    "suggested_questions",
)
REQUIRED_COLUMNS = {
    "id",
    "customer_name",
    "contact",
    "inquiry",
    "project_type",
    *JSON_FIELDS,
    "qualification_status",
    "qualification_score",
    "response_draft",
    "approved",
    "created_at",
    "updated_at",
}
REQUIRED_TEXT_FIELDS = (
    "customer_name",
    "inquiry",
    "project_type",
    "qualification_status",
    "response_draft",
)
ALLOWED_STATUSES = {"qualified", "needs_information", "not_qualified"}


def _parse_timestamp(value: Any, *, lead_id: int, field: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"Lead {lead_id} has a non-text {field} value.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"Lead {lead_id} has an invalid {field} timestamp.") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"Lead {lead_id} has a timezone-naive {field} timestamp.")
    return parsed


def _read_sqlite_rows(sqlite_path: Path) -> list[dict[str, Any]]:
    """Read and validate all source rows without opening SQLite for writes."""
    if not sqlite_path.is_file():
        raise FileNotFoundError(f"SQLite source database does not exist: {sqlite_path}")

    source_uri = f"{sqlite_path.resolve().as_uri()}?mode=ro"
    with closing(sqlite3.connect(source_uri, uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only = ON")
        columns = {
            row["name"] for row in connection.execute("PRAGMA table_info('leads')")
        }
        if columns != REQUIRED_COLUMNS:
            missing = sorted(REQUIRED_COLUMNS - columns)
            unexpected = sorted(columns - REQUIRED_COLUMNS)
            raise ValueError(
                f"Unexpected SQLite leads schema; missing={missing}, unexpected={unexpected}."
            )

        source_rows = connection.execute("SELECT * FROM leads ORDER BY id").fetchall()

    rows: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    for source in source_rows:
        row = dict(source)
        lead_id = row["id"]
        if not isinstance(lead_id, int) or lead_id <= 0 or lead_id in seen_ids:
            raise ValueError(f"Invalid or duplicate SQLite lead ID: {lead_id!r}.")
        seen_ids.add(lead_id)

        for field in REQUIRED_TEXT_FIELDS:
            if not isinstance(row[field], str):
                raise ValueError(f"Lead {lead_id} has an invalid {field} value.")
        if row["contact"] is not None and not isinstance(row["contact"], str):
            raise ValueError(f"Lead {lead_id} has a non-text contact value.")

        for field in JSON_FIELDS:
            try:
                parsed = json.loads(row[field])
            except (TypeError, json.JSONDecodeError) as exc:
                raise ValueError(f"Lead {lead_id} has invalid JSON in {field}.") from exc
            if not isinstance(parsed, list) or any(not isinstance(item, str) for item in parsed):
                raise ValueError(f"Lead {lead_id} {field} must be an array of strings.")
            row[field] = parsed

        if row["qualification_status"] not in ALLOWED_STATUSES:
            raise ValueError(f"Lead {lead_id} has an unsupported qualification status.")
        if not isinstance(row["qualification_score"], int) or not 0 <= row["qualification_score"] <= 100:
            raise ValueError(f"Lead {lead_id} has an invalid qualification score.")
        if row["approved"] not in (0, 1):
            raise ValueError(f"Lead {lead_id} has an invalid approval value.")
        row["approved"] = bool(row["approved"])
        row["created_at"] = _parse_timestamp(row["created_at"], lead_id=lead_id, field="created_at")
        row["updated_at"] = _parse_timestamp(row["updated_at"], lead_id=lead_id, field="updated_at")
        rows.append(row)

    return rows


def _normalized_timestamp(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("Encountered a timezone-naive timestamp during import reconciliation.")
    return value.astimezone(timezone.utc)


def _row_values(lead: Lead) -> dict[str, Any]:
    return {
        "id": lead.id,
        "customer_name": lead.customer_name,
        "contact": lead.contact,
        "inquiry": lead.inquiry,
        "project_type": lead.project_type,
        "requirements": lead.requirements,
        "qualification_status": lead.qualification_status,
        "qualification_score": lead.qualification_score,
        "qualification_factors": lead.qualification_factors,
        "missing_information": lead.missing_information,
        "suggested_questions": lead.suggested_questions,
        "response_draft": lead.response_draft,
        "approved": lead.approved,
        "created_at": lead.created_at,
        "updated_at": lead.updated_at,
    }


def _reconcile(expected: list[dict[str, Any]], actual: list[Lead]) -> None:
    if len(expected) != len(actual):
        raise RuntimeError(
            f"Lead count mismatch after import: expected {len(expected)}, found {len(actual)}."
        )

    for expected_row, actual_lead in zip(expected, actual, strict=True):
        actual_row = _row_values(actual_lead)
        for field, expected_value in expected_row.items():
            actual_value = actual_row[field]
            if field in {"created_at", "updated_at"}:
                matches = _normalized_timestamp(expected_value) == _normalized_timestamp(actual_value)
            else:
                matches = expected_value == actual_value
            if not matches:
                raise RuntimeError(
                    f"Lead {expected_row['id']} failed data reconciliation for {field}."
                )


def import_rows(rows: list[dict[str, Any]]) -> None:
    """Import into an empty PostgreSQL table and verify before commit."""
    if engine.dialect.name != "postgresql":
        raise RuntimeError("The SQLite importer only supports a PostgreSQL target database.")

    with SessionLocal() as session:
        with session.begin():
            existing_count = session.scalar(select(func.count()).select_from(Lead))
            if existing_count:
                raise RuntimeError(
                    "PostgreSQL leads table is not empty; refusing to import or overwrite data."
                )

            session.add_all(Lead(**row) for row in rows)
            session.flush()
            imported = list(session.scalars(select(Lead).order_by(Lead.id)).all())
            _reconcile(rows, imported)

            if rows:
                max_id = max(row["id"] for row in rows)
                session.execute(
                    text(
                        "SELECT setval(pg_get_serial_sequence('leads', 'id'), :max_id, true)"
                    ),
                    {"max_id": max_id},
                )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sqlite-path",
        type=Path,
        default=settings.resolved_db_path,
        help="SQLite source path (opened read-only; defaults to DATABASE_PATH).",
    )
    args = parser.parse_args()

    rows = _read_sqlite_rows(args.sqlite_path)
    import_rows(rows)
    print(f"Imported and reconciled {len(rows)} leads from {args.sqlite_path}.")


if __name__ == "__main__":
    main()
