from __future__ import annotations

from pathlib import Path

from .database import open_readonly, rows_as_dicts


def load_case_scopes(dataset_dir: Path, case_id: str) -> list[dict]:
    with open_readonly(dataset_dir / "case_scopes.sqlite") as db:
        rows = db.execute(
            "SELECT * FROM case_scopes WHERE case_id = ? ORDER BY scope_id",
            (case_id,),
        ).fetchall()

    scopes = rows_as_dicts(rows)
    if not scopes:
        raise ValueError(f"No case-specific scopes found for case_id={case_id}")

    scope_ids = [s["scope_id"] for s in scopes]
    if len(scope_ids) != len(set(scope_ids)):
        raise ValueError(f"Duplicate scope_id found for case_id={case_id}")

    invalid = [s for s in scopes if s.get("eligible") not in (0, 1)]
    if invalid:
        raise ValueError(f"Case-specific scopes contain missing/invalid eligibility: {invalid}")

    return scopes
