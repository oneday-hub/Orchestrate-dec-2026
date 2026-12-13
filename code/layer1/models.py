from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class EvidenceRecord:
    """A source record plus its point-in-time usability classification."""

    source_type: str
    source_id: str
    status: str
    record: dict[str, Any]


@dataclass(frozen=True)
class LimitGroup:
    """Version history and the limit version active at a request's cutoff."""

    scope_id: str
    ad_id: str
    history: tuple[EvidenceRecord, ...]
    active_record: dict[str, Any] | None
    known_future_records: tuple[dict[str, Any], ...] = ()
    late_report_records: tuple[dict[str, Any], ...] = ()
    ambiguous: bool = False
    ambiguity_reason: str | None = None


@dataclass
class CaseContext:
    request: dict[str, Any]
    campaign_brand: str
    brief_path: str
    brief_text: str
    campaign_ads: list[dict[str, Any]] = field(default_factory=list)
    peer_ads: list[dict[str, Any]] = field(default_factory=list)
    scopes: list[dict[str, Any]] = field(default_factory=list)
    limit_groups: list[LimitGroup] = field(default_factory=list)
    deliveries: list[dict[str, Any]] = field(default_factory=list)
    future_deliveries: list[dict[str, Any]] = field(default_factory=list)
    outcome_reports: list[EvidenceRecord] = field(default_factory=list)
    secondary_reports: list[EvidenceRecord] = field(default_factory=list)
    ab_test_records: list[EvidenceRecord] = field(default_factory=list)
    video_segment_records: list[EvidenceRecord] = field(default_factory=list)
    diagnostics: list[str] = field(default_factory=list)

    @property
    def as_of(self) -> str:
        return str(self.request["as_of"])

    @property
    def eligible_scopes(self) -> list[dict[str, Any]]:
        return [s for s in self.scopes if s.get("eligible") == 1]

    @property
    def ineligible_scopes(self) -> list[dict[str, Any]]:
        return [s for s in self.scopes if s.get("eligible") == 0]

    def summary(self) -> dict[str, Any]:
        statuses: dict[str, int] = {}
        for collection in (
            self.outcome_reports,
            self.secondary_reports,
            self.ab_test_records,
            self.video_segment_records,
        ):
            for item in collection:
                statuses[item.status] = statuses.get(item.status, 0) + 1

        return {
            "case_id": self.request["case_id"],
            "campaign_id": self.request["campaign_id"],
            "campaign_brand": self.campaign_brand,
            "as_of": self.as_of,
            "scope_count": len(self.scopes),
            "eligible_scope_count": len(self.eligible_scopes),
            "ineligible_scope_count": len(self.ineligible_scopes),
            "delivery_count_as_of": len(self.deliveries),
            "future_delivery_count": len(self.future_deliveries),
            "limit_group_count": len(self.limit_groups),
            "outcome_report_count": len(self.outcome_reports),
            "secondary_report_count": len(self.secondary_reports),
            "ab_test_record_count": len(self.ab_test_records),
            "video_segment_record_count": len(self.video_segment_records),
            "evidence_status_counts": statuses,
            "diagnostics": self.diagnostics,
        }
