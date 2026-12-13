from __future__ import annotations

from pathlib import Path
from typing import Any

from .brief_loader import load_campaign_ads, resolve_campaign_brief
from .database import open_readonly, rows_as_dicts, validate_iso_date
from .limit_loader import load_limit_groups
from .models import CaseContext
from .report_loader import (
    load_ab_test_records,
    load_outcome_reports,
    load_secondary_reports,
    load_video_segment_records,
)
from .request_loader import load_request
from .scope_loader import load_case_scopes


def _load_deliveries(dataset_dir: Path, scopes: list[dict], campaign_ads: list[dict], peer_ads: list[dict], as_of: str):
    scope_ids = [scope["scope_id"] for scope in scopes]
    placeholders = ",".join("?" for _ in scope_ids)

    with open_readonly(dataset_dir / "delivery_report.sqlite") as db:
        rows = db.execute(
            f"""SELECT * FROM delivery_report
                WHERE scope_id IN ({placeholders})
                ORDER BY delivery_date, delivery_id""",
            scope_ids,
        ).fetchall()

    scope_by_id = {s["scope_id"]: s for s in scopes}
    ad_by_id = {a["ad_id"]: a for a in [*campaign_ads, *peer_ads]}
    eligible: list[dict[str, Any]] = []
    future: list[dict[str, Any]] = []
    seen_delivery_ids: set[str] = set()
    diagnostics: list[str] = []

    for raw in rows_as_dicts(rows):
        delivery_id = raw["delivery_id"]
        if delivery_id in seen_delivery_ids:
            raise ValueError(f"Duplicate delivery_id in delivery report: {delivery_id}")
        seen_delivery_ids.add(delivery_id)

        scope = scope_by_id.get(raw["scope_id"])
        ad = ad_by_id.get(raw["ad_id"])
        if scope is None:
            raise ValueError(f"Delivery {delivery_id} references unknown case scope {raw['scope_id']}")
        if ad is None:
            # The ad catalog can contain ads outside the requested campaign.
            # Resolve by ID before declaring a broken relation.
            with open_readonly(dataset_dir / "ads.sqlite") as db:
                found = db.execute("SELECT * FROM ads WHERE ad_id = ?", (raw["ad_id"],)).fetchone()
            if found is None:
                raise ValueError(f"Delivery {delivery_id} references unknown ad_id {raw['ad_id']}")
            ad = dict(found)
            diagnostics.append(f"Delivery {delivery_id} uses an ad not listed under the request campaign: {raw['ad_id']}")

        enriched = {**raw, "scope": scope, "ad": ad}
        delivery_date = validate_iso_date(raw["delivery_date"], "delivery_report.delivery_date")
        if delivery_date <= as_of:
            eligible.append(enriched)
        else:
            future.append(enriched)

    return eligible, future, diagnostics


def build_case_context(case_id: str, dataset_path: str | Path) -> CaseContext:
    """Build a read-only, point-in-time context for one marketing request."""
    dataset_dir = Path(dataset_path).resolve()
    if not dataset_dir.is_dir():
        raise FileNotFoundError(f"Dataset directory not found: {dataset_dir}")

    request = load_request(dataset_dir, case_id)
    as_of = validate_iso_date(request["as_of"], "as_of")

    campaign_ads, peer_ads = load_campaign_ads(dataset_dir, request["campaign_id"])
    brand, brief_path, brief_text = resolve_campaign_brief(
        dataset_dir, request["campaign_id"], campaign_ads
    )
    scopes = load_case_scopes(dataset_dir, case_id)
    limit_groups = load_limit_groups(
        dataset_dir,
        [scope["scope_id"] for scope in scopes],
        as_of,
    )
    deliveries, future_deliveries, diagnostics = _load_deliveries(
        dataset_dir, scopes, campaign_ads, peer_ads, as_of
    )
    delivery_ids = [d["delivery_id"] for d in deliveries]

    outcomes = load_outcome_reports(dataset_dir, delivery_ids, as_of)
    secondary = load_secondary_reports(dataset_dir, delivery_ids, as_of)
    ab_tests = load_ab_test_records(dataset_dir, delivery_ids, as_of)
    video_segments = load_video_segment_records(dataset_dir, delivery_ids, as_of)

    if not any(scope.get("eligible") == 1 for scope in scopes):
        diagnostics.append("No eligible scopes exist for this case.")

    if not any(ad.get("ad_source") == "campaign" for ad in campaign_ads):
        diagnostics.append("No campaign-source ads were retrieved.")

    return CaseContext(
        request=request,
        campaign_brand=brand,
        brief_path=brief_path,
        brief_text=brief_text,
        campaign_ads=campaign_ads,
        peer_ads=peer_ads,
        scopes=scopes,
        limit_groups=limit_groups,
        deliveries=deliveries,
        future_deliveries=future_deliveries,
        outcome_reports=outcomes,
        secondary_reports=secondary,
        ab_test_records=ab_tests,
        video_segment_records=video_segments,
        diagnostics=diagnostics,
    )
