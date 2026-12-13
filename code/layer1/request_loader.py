from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable

from .database import validate_iso_date


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or "case_id" not in reader.fieldnames:
            raise ValueError(f"CSV is missing case_id column: {path}")
        return [dict(row) for row in reader]


def load_request(dataset_dir: Path, case_id: str) -> dict[str, str]:
    """Load a request from the scored CSV first, then the sample CSV.

    The sample fallback is useful for development because sample-only cases
    (such as case_01) are intentionally absent from the scored request file.
    """
    candidates = (
        dataset_dir / "marketing_requests.csv",
        dataset_dir / "sample_marketing_requests.csv",
    )
    matches: list[tuple[Path, dict[str, str]]] = []
    for path in candidates:
        for row in _read_csv(path):
            if row.get("case_id") == case_id:
                matches.append((path, row))
                break
        if matches:
            break

    if not matches:
        raise KeyError(f"case_id {case_id!r} not found in scored or sample requests")

    source_path, request = matches[0]
    required = ("campaign_id", "as_of", "budget_usd", "objective", "success_event")
    missing = [key for key in required if not request.get(key)]
    if missing:
        raise ValueError(f"Request {case_id} is missing required fields: {missing}")

    validate_iso_date(request["as_of"], "as_of")
    if request.get("decision_deadline"):
        validate_iso_date(request["decision_deadline"], "decision_deadline")

    try:
        budget = float(request["budget_usd"])
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid budget_usd for {case_id}: {request.get('budget_usd')!r}") from exc
    if budget < 0:
        raise ValueError(f"budget_usd cannot be negative for {case_id}")

    request["_request_source"] = source_path.name
    request["_budget_usd_float"] = str(budget)
    return request
