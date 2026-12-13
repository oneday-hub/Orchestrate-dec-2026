from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from .database import open_readonly, rows_as_dicts, validate_iso_date
from .models import EvidenceRecord


def classify_measurement_report(
    record: dict[str, Any],
    as_of: str,
    *,
    value_field: str,
    denominator_field: str | None = None,
) -> str:
    """Classify a report without converting missing values to measured zero."""
    reported_on = validate_iso_date(record["reported_on"], "report.reported_on")
    if reported_on > as_of:
        return "future"

    settles_on = record.get("settles_on")
    if settles_on:
        validate_iso_date(settles_on, "report.settles_on")
        if settles_on > as_of:
            return "pending"

    value = record.get(value_field)
    if value is None:
        return "unavailable"

    if denominator_field is not None:
        denominator = record.get(denominator_field)
        if denominator is None or denominator == 0:
            return "unavailable"

    return "confirmed"


def _load_measurement_reports(
    dataset_dir: Path,
    database_name: str,
    table_name: str,
    delivery_ids: list[str],
    as_of: str,
    *,
    value_field: str,
    denominator_field: str | None = None,
    source_id_field: str = "report_id",
) -> list[EvidenceRecord]:
    if not delivery_ids:
        return []

    placeholders = ",".join("?" for _ in delivery_ids)
    with open_readonly(dataset_dir / database_name) as db:
        rows = db.execute(
            f"SELECT * FROM {table_name} WHERE delivery_id IN ({placeholders}) ORDER BY delivery_id, reported_on",
            delivery_ids,
        ).fetchall()

    result = []
    for record in rows_as_dicts(rows):
        status = classify_measurement_report(
            record,
            as_of,
            value_field=value_field,
            denominator_field=denominator_field,
        )
        result.append(EvidenceRecord(table_name, str(record[source_id_field]), status, record))
    return result


def load_outcome_reports(dataset_dir: Path, delivery_ids: list[str], as_of: str) -> list[EvidenceRecord]:
    return _load_measurement_reports(
        dataset_dir,
        "outcome_reports.sqlite",
        "outcome_reports",
        delivery_ids,
        as_of,
        value_field="count",
    )


def load_secondary_reports(dataset_dir: Path, delivery_ids: list[str], as_of: str) -> list[EvidenceRecord]:
    return _load_measurement_reports(
        dataset_dir,
        "secondary_reports.sqlite",
        "secondary_reports",
        delivery_ids,
        as_of,
        value_field="numerator",
        denominator_field="denominator",
    )


def load_ab_test_records(dataset_dir: Path, delivery_ids: list[str], as_of: str) -> list[EvidenceRecord]:
    if not delivery_ids:
        return []

    placeholders = ",".join("?" for _ in delivery_ids)
    with open_readonly(dataset_dir / "ab_tests.sqlite") as db:
        matched = db.execute(
            f"SELECT DISTINCT comparison_id FROM ab_tests WHERE delivery_id IN ({placeholders})",
            delivery_ids,
        ).fetchall()
        comparison_ids = [row[0] for row in matched]
        if not comparison_ids:
            return []
        comparison_placeholders = ",".join("?" for _ in comparison_ids)
        # Retrieve every arm/delivery in each matched comparison, not just the
        # arm that happened to match the initial case-delivery set.
        rows = db.execute(
            f"""SELECT * FROM ab_tests
                WHERE comparison_id IN ({comparison_placeholders})
                ORDER BY comparison_id, arm_id, delivery_id""",
            comparison_ids,
        ).fetchall()

    result = []
    for record in rows_as_dicts(rows):
        reported_on = validate_iso_date(record["reported_on"], "ab_tests.reported_on")
        status = "confirmed" if reported_on <= as_of else "future"
        source_id = f"{record['comparison_id']}:{record['arm_id']}:{record['delivery_id']}"
        result.append(EvidenceRecord("ab_test", source_id, status, record))
    return result


def load_video_segment_records(dataset_dir: Path, delivery_ids: list[str], as_of: str) -> list[EvidenceRecord]:
    if not delivery_ids:
        return []

    placeholders = ",".join("?" for _ in delivery_ids)
    with open_readonly(dataset_dir / "video_segment_metrics.sqlite") as db:
        rows = db.execute(
            f"""SELECT * FROM video_segment_metrics
                WHERE delivery_id IN ({placeholders})
                ORDER BY delivery_id, segment_start_ms""",
            delivery_ids,
        ).fetchall()

    result = []
    for record in rows_as_dicts(rows):
        reported_on = validate_iso_date(record["reported_on"], "video_segment_metrics.reported_on")
        status = "confirmed" if reported_on <= as_of else "future"
        result.append(EvidenceRecord("video_segment", str(record["segment_report_id"]), status, record))
    return result


def latest_report_by_key(
    reports: list[EvidenceRecord],
    key_fields: tuple[str, ...],
    as_of: str,
) -> dict[tuple[Any, ...], EvidenceRecord]:
    """Return the latest report published by cutoff for each logical key.

    If the latest report is pending/unavailable, it remains the current status;
    this helper intentionally does not fall back to an older confirmed snapshot.
    """
    selected: dict[tuple[Any, ...], EvidenceRecord] = {}
    for item in reports:
        if item.status == "future":
            continue
        key = tuple(item.record.get(field) for field in key_fields)
        current = selected.get(key)
        if current is None or item.record["reported_on"] > current.record["reported_on"]:
            selected[key] = item
        elif current is not None and item.record["reported_on"] == current.record["reported_on"]:
            raise ValueError(f"Conflicting report snapshots for key={key} at {as_of}")
    return selected
