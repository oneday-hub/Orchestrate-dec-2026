from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from .database import open_readonly, rows_as_dicts, validate_iso_date
from .models import EvidenceRecord, LimitGroup


def _limit_status(record: dict[str, Any], as_of: str) -> str:
    reported = validate_iso_date(record["reported_on"], "ad_limits.reported_on")
    effective = validate_iso_date(record["effective_on"], "ad_limits.effective_on")

    if reported > as_of:
        return "future_report"
    if effective > as_of:
        return "known_future_effective"
    return "active_candidate"


def load_limit_groups(dataset_dir: Path, scope_ids: list[str], as_of: str) -> list[LimitGroup]:
    """Load restriction histories and select the latest known/effective version.

    A row is current only when BOTH reported_on and effective_on are on/before
    the request cutoff. Later effective versions do not replace a currently
    active version until their effective date arrives.

    For a repeated (scope_id, ad_id) history, the latest active version is the
    current snapshot. Earlier versions remain in history for provenance.
    Conflicting records with identical latest dates are flagged, not guessed.
    """
    validate_iso_date(as_of, "as_of")
    if not scope_ids:
        return []

    placeholders = ",".join("?" for _ in scope_ids)
    with open_readonly(dataset_dir / "ad_limits.sqlite") as db:
        rows = db.execute(
            f"""SELECT * FROM ad_limits
                WHERE scope_id IN ({placeholders})
                ORDER BY scope_id, ad_id, effective_on, reported_on, limit_id""",
            scope_ids,
        ).fetchall()

    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in rows_as_dicts(rows):
        grouped[(row["scope_id"], row["ad_id"])].append(row)

    groups: list[LimitGroup] = []
    for (scope_id, ad_id), records in sorted(grouped.items()):
        classified = [(r, _limit_status(r, as_of)) for r in records]
        active = [r for r, status in classified if status == "active_candidate"]
        future_effective = tuple(r for r, status in classified if status == "known_future_effective")
        late_report = tuple(r for r, status in classified if status == "future_report")

        active_record = None
        ambiguous = False
        ambiguity_reason = None
        active_ids: set[str] = set()

        if active:
            active.sort(key=lambda r: (r["effective_on"], r["reported_on"], r["limit_id"]))
            latest_key = (active[-1]["effective_on"], active[-1]["reported_on"])
            latest = [
                r for r in active
                if (r["effective_on"], r["reported_on"]) == latest_key
            ]
            # More than one current row at the exact same version timestamp
            # is a conflict unless all constraint fields agree.
            signatures = {
                (r.get("max_spend_usd"), r.get("remaining_capacity"), r.get("reason"))
                for r in latest
            }
            if len(latest) > 1 and len(signatures) > 1:
                ambiguous = True
                ambiguity_reason = "Conflicting limit rows share the latest effective_on/reported_on dates"
            else:
                active_record = latest[-1]
                active_ids = {active_record["limit_id"]}

        evidence_history: list[EvidenceRecord] = []
        for record, status in classified:
            if status == "active_candidate":
                final_status = "active" if record["limit_id"] in active_ids else "superseded_as_of_cutoff"
                if ambiguous:
                    final_status = "ambiguous_current_version"
            else:
                final_status = status
            evidence_history.append(
                EvidenceRecord("ad_limit", str(record["limit_id"]), final_status, record)
            )

        groups.append(
            LimitGroup(
                scope_id=scope_id,
                ad_id=ad_id,
                history=tuple(evidence_history),
                active_record=active_record,
                known_future_records=future_effective,
                late_report_records=late_report,
                ambiguous=ambiguous,
                ambiguity_reason=ambiguity_reason,
            )
        )

    return groups
