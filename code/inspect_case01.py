import csv
import json
import re
import sqlite3
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "dataset"
CASE_ID = "case_01"
def connect(name):
    path = DATA / name
    uri = f"file:{path.resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn
def show(title, rows, limit=100):
    print(f"\n{'=' * 80}")
    print(title)
    print(f"Records: {len(rows)}")
    print("=" * 80)
    for row in rows[:limit]:
        print(json.dumps(dict(row), indent=2, default=str))
    if len(rows) > limit:
        print(f"... {len(rows) - limit} more records omitted")
def main():
    # 1. Read the sample request.
    with (DATA / "sample_marketing_requests.csv").open(
        encoding="utf-8-sig", newline=""
    ) as f:
        requests = list(csv.DictReader(f))
    request = next(
        (r for r in requests if r["case_id"] == CASE_ID),
        None
    )
    if request is None:
        raise ValueError(f"Request not found: {CASE_ID}")
    campaign_id = request["campaign_id"]
    cutoff = request["as_of"]
    print("\nREQUEST")
    print(json.dumps(request, indent=2))
    # 2. Resolve campaign identity through the ad catalog.
    with connect("ads.sqlite") as db:
        ads = db.execute("""
            SELECT *
            FROM ads
            WHERE campaign_id = ?
            ORDER BY ad_id
        """, (campaign_id,)).fetchall()
    show("CAMPAIGN ADS", ads)
    # Only campaign advertisements identify the client's brand.
    # Peer advertisements are kept for competitor analysis.
    brands = sorted({
        row["brand"]
        for row in ads
        if row["ad_source"] == "campaign"
    })

    peer_brands = sorted({
        row["brand"]
        for row in ads
        if row["ad_source"] == "peer"
    })

    print("\nCLIENT CAMPAIGN BRANDS:", brands)
    print("PEER BRANDS:", peer_brands)

    if len(brands) != 1:
        raise ValueError(
            f"Expected exactly one client brand, found: {brands}"
        )
    # 3. Resolve the corresponding brief.
    for brand in brands:
        slug = re.sub(
            r"[^a-z0-9]+", "-",
            brand.lower()
        ).strip("-")
        brief = DATA / "campaign_briefs" / f"{slug}.md"
        print(f"\nBRIEF LOOKUP: {brand} -> {brief.name}")
        if brief.exists():
            print(brief.read_text(encoding="utf-8-sig"))
        else:
            print("No exact brief filename match. Requires investigation.")
    # 4. Retrieve case-specific scopes.
    with connect("case_scopes.sqlite") as db:
        scopes = db.execute("""
            SELECT *
            FROM case_scopes
            WHERE case_id = ?
            ORDER BY scope_id
        """, (CASE_ID,)).fetchall()
        generic_count = db.execute("""
            SELECT COUNT(*)
            FROM case_scopes
            WHERE case_id IS NULL
        """).fetchone()[0]
    show("CASE-SPECIFIC SCOPES", scopes)
    print("\nGENERIC SCOPES WITH NULL CASE ID:", generic_count)
    scope_ids = [s["scope_id"] for s in scopes]
    if not scope_ids:
        raise ValueError("No scopes found for this case.")
    placeholders = ",".join("?" for _ in scope_ids)
    # 5. Retrieve deliveries using their own database.
    # Enrich them using separately retrieved scope and ad records.
    if not scope_ids:
        raise ValueError("No scopes available for this case.")

    with connect("delivery_report.sqlite") as db:
        placeholders = ",".join("?" for _ in scope_ids)

        raw_deliveries = db.execute(f"""
            SELECT *
            FROM delivery_report
            WHERE scope_id IN ({placeholders})
            ORDER BY delivery_date, delivery_id
        """, scope_ids).fetchall()

    # Build lookup dictionaries using the actual identifiers.
    scope_by_id = {
        row["scope_id"]: dict(row)
        for row in scopes
    }

    ad_by_id = {
        row["ad_id"]: dict(row)
        for row in ads
    }

    deliveries = []

    for raw in raw_deliveries:
        delivery = dict(raw)

        scope = scope_by_id.get(delivery["scope_id"])
        ad = ad_by_id.get(delivery["ad_id"])

        if scope is None:
            raise ValueError(
                f"Unknown scope: {delivery['scope_id']}"
            )

        if ad is None:
            raise ValueError(
                f"Unknown ad: {delivery['ad_id']}"
            )

        delivery["scope"] = scope
        delivery["ad"] = ad

        deliveries.append(delivery)

    show("DELIVERIES WITH AD AND SCOPE DETAILS", deliveries)

    delivery_ids = [
        row["delivery_id"]
        for row in deliveries
    ]

    print("\nUNIQUE DELIVERY IDS:", len(set(delivery_ids)))
    print("DELIVERY ROWS:", len(delivery_ids))

    if len(delivery_ids) != len(set(delivery_ids)):
        raise ValueError("Duplicate delivery IDs detected.")
    # 6. Retrieve ad-specific restrictions.
    with connect("ad_limits.sqlite") as db:
        limits = db.execute(f"""
            SELECT *
            FROM ad_limits
            WHERE scope_id IN ({placeholders})
            ORDER BY scope_id, ad_id, effective_on, reported_on
        """, scope_ids).fetchall()
    show("AD LIMIT HISTORY", limits)
    if not delivery_ids:
        print("\nNo deliveries found. Stopping report investigation.")
        return
    delivery_placeholders = ",".join(
        "?" for _ in delivery_ids
    )
    # 7. Retrieve all outcome snapshots, including future publications.
    with connect("outcome_reports.sqlite") as db:
        outcomes = db.execute(f"""
            SELECT *
            FROM outcome_reports
            WHERE delivery_id IN ({delivery_placeholders})
            ORDER BY delivery_id, event, reported_on
        """, delivery_ids).fetchall()
    show("OUTCOME REPORT HISTORY", outcomes)
    # 8. Retrieve all secondary metric snapshots.
    with connect("secondary_reports.sqlite") as db:
        secondary = db.execute(f"""
            SELECT *
            FROM secondary_reports
            WHERE delivery_id IN ({delivery_placeholders})
            ORDER BY delivery_id, metric, reported_on
        """, delivery_ids).fetchall()
    show("SECONDARY REPORT HISTORY", secondary)
    # 9. Retrieve completed comparisons and their arms.
    with connect("ab_tests.sqlite") as db:
        comparisons = db.execute(f"""
            SELECT t.*
            FROM ab_tests t
            WHERE t.delivery_id IN ({delivery_placeholders})
            ORDER BY t.comparison_id, t.arm_id, t.delivery_id
        """, delivery_ids).fetchall()
    show("A/B TEST RECORDS", comparisons)
    # 10. Retrieve video segment evidence.
    with connect("video_segment_metrics.sqlite") as db:
        segments = db.execute(f"""
            SELECT *
            FROM video_segment_metrics
            WHERE delivery_id IN ({delivery_placeholders})
            ORDER BY delivery_id, segment_start_ms
        """, delivery_ids).fetchall()
    show("VIDEO SEGMENT RECORDS", segments)
    # 11. Explicitly expose publication cutoff violations.
    print("\n" + "=" * 80)
    print("POINT-IN-TIME AUDIT")
    print("=" * 80)
    for name, rows in [
        ("outcomes", outcomes),
        ("secondary", secondary),
        ("comparisons", comparisons),
        ("video segments", segments),
    ]:
        field = "reported_on"
        future = [
            dict(r) for r in rows
            if r[field] > cutoff
        ]
        print(
            f"{name}: {len(rows) - len(future)} "
            f"available by cutoff, "
            f"{len(future)} published after cutoff"
        )
    print("\nCutoff:", cutoff)
    print("Deliveries:", len(deliveries))
    print("Scopes:", len(scopes))
    print("\nREAD-ONLY INVESTIGATION COMPLETE")
if __name__ == "__main__":
    main()
