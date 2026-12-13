from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


@contextmanager
def open_readonly(database_path: Path) -> Iterator[sqlite3.Connection]:
    """Open an existing SQLite database without write permission."""
    if not database_path.is_file():
        raise FileNotFoundError(f"SQLite database not found: {database_path}")

    # as_uri() creates a platform-correct file URI (including Windows drive letters).
    uri = f"{database_path.resolve().as_uri()}?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
    finally:
        connection.close()


def rows_as_dicts(rows: list[sqlite3.Row] | tuple[sqlite3.Row, ...]) -> list[dict]:
    return [dict(row) for row in rows]


def validate_iso_date(value: str, field_name: str) -> str:
    from datetime import date

    try:
        date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be an ISO date (YYYY-MM-DD); got {value!r}") from exc
    return value
