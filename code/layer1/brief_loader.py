from __future__ import annotations

import re
from pathlib import Path

from .database import open_readonly, rows_as_dicts


# Supports explicit Markdown metadata such as:
#   - **Campaign ID** `campaign_03`
#   Campaign ID: campaign_03
#   **Campaign ID**: `campaign_03`
_CAMPAIGN_ID_LINE = re.compile(
    r"^\s*(?:[-*]\s*)?(?:\*\*|__)?\s*Campaign\s+ID\s*"
    r"(?:\*\*|__)?\s*:?\s*`?([A-Za-z0-9][A-Za-z0-9_-]*)`?\s*$",
    flags=re.IGNORECASE,
)


def brand_slug(brand: str) -> str:
    """Return a display slug; brief identity is resolved by campaign ID."""
    return re.sub(r"[^a-z0-9]+", "-", brand.casefold()).strip("-")


def _declared_campaign_ids(brief_text: str) -> list[str]:
    values: list[str] = []
    for line in brief_text.splitlines():
        match = _CAMPAIGN_ID_LINE.match(line)
        if match:
            values.append(match.group(1).strip())
    return values


def load_campaign_ads(dataset_dir: Path, campaign_id: str) -> tuple[list[dict], list[dict]]:
    with open_readonly(dataset_dir / "ads.sqlite") as db:
        rows = db.execute(
            "SELECT * FROM ads WHERE campaign_id = ? ORDER BY ad_id",
            (campaign_id,),
        ).fetchall()

    records = rows_as_dicts(rows)
    campaign_ads = [r for r in records if r.get("ad_source") == "campaign"]
    peer_ads = [r for r in records if r.get("ad_source") == "peer"]

    if not campaign_ads:
        raise ValueError(f"No campaign-source ads found for campaign_id={campaign_id}")

    unknown_sources = sorted({r.get("ad_source") for r in records} - {"campaign", "peer"})
    if unknown_sources:
        raise ValueError(f"Unexpected ad_source values for {campaign_id}: {unknown_sources}")

    return campaign_ads, peer_ads


def resolve_campaign_brief(
    dataset_dir: Path,
    campaign_id: str,
    campaign_ads: list[dict],
) -> tuple[str, str, str]:
    """Find exactly one brief by its declared campaign ID, not its filename.

    Brand filenames are not reliable identifiers: punctuation, ampersands,
    apostrophes and editorial naming conventions can make slugs differ.
    The campaign ID declared inside a brief is the stable identity key.
    """
    brands = sorted({str(ad["brand"]).strip() for ad in campaign_ads if ad.get("brand")})
    if len(brands) != 1:
        raise ValueError(
            f"Expected exactly one client brand among campaign ads for {campaign_id}; found {brands}"
        )

    brand = brands[0]
    brief_dir = dataset_dir / "campaign_briefs"
    if not brief_dir.is_dir():
        raise FileNotFoundError(f"Campaign brief directory not found: {brief_dir}")

    matches: list[tuple[Path, str]] = []
    for brief_path in sorted(brief_dir.glob("*.md")):
        try:
            brief_text = brief_path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError(f"Brief is not valid UTF-8 text: {brief_path}") from exc

        if campaign_id in _declared_campaign_ids(brief_text):
            matches.append((brief_path, brief_text))

    if not matches:
        expected_name = f"{brand_slug(brand)}.md"
        raise FileNotFoundError(
            f"No campaign brief declares campaign ID {campaign_id!r} "
            f"(client brand: {brand!r}; filename convention might be {expected_name!r})"
        )

    if len(matches) > 1:
        paths = [str(path) for path, _ in matches]
        raise ValueError(
            f"Ambiguous campaign brief identity: {campaign_id!r} is declared in {paths}"
        )

    brief_path, brief_text = matches[0]
    declared_ids = _declared_campaign_ids(brief_text)
    if len(set(declared_ids)) != 1:
        raise ValueError(
            f"Brief {brief_path.name} contains conflicting campaign IDs: {declared_ids}"
        )

    return brand, str(brief_path), brief_text
