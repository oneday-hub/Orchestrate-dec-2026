
import csv
import sqlite3
from pathlib import Path
from collections import defaultdict

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "dataset"


def connect(name):
    path = DATA / name
    uri = f"file:{path.resolve().as_posix()}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def main():
    with (DATA / "marketing_requests.csv").open(
        encoding="utf-8-sig", newline=""
    ) as f:
        requests = list(csv.DictReader(f))

    with connect("case_scopes.sqlite") as db_scopes, \
         connect("delivery_report.sqlite") as db_delivery, \
         connect("outcome_reports.sqlite") as db_outcomes, \
         connect("secondary_reports.sqlite") as db_secondary, \
         connect("ad_limits.sqlite") as db_limits:

        print("===== LAYER 2 CASE-SPECIFIC AUDIT =====")

        snapshot_cases = []
        pending_cases = []
        window_cases = []
        financial_cases = []

        for request in requests:
            case_id = request["case_id"]
            objective = request["objective"]
            event = request["success_event"]
            metric = request["secondary_metric"]
            cutoff = request["as_of"]

            scopes = db_scopes.execute("""
                SELECT scope_id
                FROM case_scopes
                WHERE case_id = ?
            """, (case_id,)).fetchall()

            scope_ids = [r[0] for r in scopes]

            if not scope_ids:
                continue

            placeholders = ",".join("?" for _ in scope_ids)

            deliveries = db_delivery.execute(f"""
                SELECT delivery_id, scope_id, ad_id,
                       delivery_date, spend_usd
                FROM delivery_report
                WHERE scope_id IN ({placeholders})
                  AND delivery_date <= ?
            """, (*scope_ids, cutoff)).fetchall()

            delivery_ids = [r[0] for r in deliveries]

            if not delivery_ids:
                continue

            ids = ",".join("?" for _ in delivery_ids)

            # Exact requested primary event, within this case.
            outcome_rows = db_outcomes.execute(f"""
                SELECT *
                FROM outcome_reports
                WHERE delivery_id IN ({ids})
                  AND event = ?
                ORDER BY delivery_id, reported_on
            """, (*delivery_ids, event)).fetchall()

            grouped_outcomes = defaultdict(list)

            for row in outcome_rows:
                grouped_outcomes[row[1]].append(row)

            repeated = {
                delivery_id: rows
                for delivery_id, rows in grouped_outcomes.items()
                if len(rows) > 1
            }

            if repeated:
                snapshot_cases.append(
                    (request, repeated)
                )

            # Exact secondary metric and its window history.
            secondary_rows = db_secondary.execute(f"""
                SELECT *
                FROM secondary_reports
                WHERE delivery_id IN ({ids})
                  AND metric = ?
                ORDER BY delivery_id, reported_on
            """, (*delivery_ids, metric)).fetchall()

            grouped_secondary = defaultdict(list)

            for row in secondary_rows:
                grouped_secondary[row[1]].append(row)

            for delivery_id, rows in grouped_secondary.items():
                windows = {
                    row[5] for row in rows
                }

                if len(windows) > 1:
                    window_cases.append(
                        (case_id, delivery_id, rows)
                    )

                available = [
                    row for row in rows
                    if row[6] <= cutoff
                ]

                if available:
                    latest = max(
                        available,
                        key=lambda row: row[6]
                    )

                    # A pending re-review after an earlier
                    # confirmed value must be visible.
                    if (
                        latest[3] is None
                        and any(row[3] is not None for row in available)
                    ):
                        pending_cases.append(
                            (case_id, delivery_id, available)
                        )

            # Missing financial fields for net_value requests.
            if (
                objective == "net_value"
                and (
                    not request["outcome_value_usd"].strip()
                    or not request["incentive_cost_usd"].strip()
                )
            ):
                pairs = [
                    (delivery[1], delivery[2])
                    for delivery in deliveries
                ]

                reasons = []

                for scope_id, ad_id in set(pairs):
                    rows = db_limits.execute("""
                        SELECT limit_id, max_spend_usd,
                               effective_on, reported_on, reason
                        FROM ad_limits
                        WHERE scope_id = ? AND ad_id = ?
                          AND effective_on <= ?
                          AND reported_on <= ?
                        ORDER BY effective_on DESC, reported_on DESC
                    """, (
                        scope_id, ad_id, cutoff, cutoff
                    )).fetchall()

                    for row in rows:
                        reason = (row[4] or "").lower()

                        if any(word in reason for word in [
                            "contribution", "incentive",
                            "finance", "margin",
                            "value per", "per-order"
                        ]):
                            reasons.append({
                                "scope_id": scope_id,
                                "ad_id": ad_id,
                                "source_id": row[0],
                                "reason": row[4],
                            })

                financial_cases.append({
                    "case_id": case_id,
                    "outcome_value_usd": request["outcome_value_usd"],
                    "incentive_cost_usd": request["incentive_cost_usd"],
                    "financial_clues": reasons,
                })

        print("\n===== REPEATED PRIMARY REPORT SNAPSHOTS =====")

        for request, groups in snapshot_cases[:8]:
            print({
                "case_id": request["case_id"],
                "as_of": request["as_of"],
                "success_event": request["success_event"],
            })

            for delivery_id, rows in groups.items():
                print("Delivery:", delivery_id)

                for row in rows:
                    print({
                        "report_id": row[0],
                        "stage": row[3],
                        "count": row[4],
                        "reported_on": row[5],
                        "settles_on": row[6],
                        "measurement_definition": row[7],
                    })

        print("\n===== PENDING AFTER PREVIOUS CONFIRMED =====")

        for case_id, delivery_id, rows in pending_cases[:10]:
            print({
                "case_id": case_id,
                "delivery_id": delivery_id,
                "history": [
                    {
                        "report_id": row[0],
                        "numerator": row[3],
                        "denominator": row[4],
                        "window_days": row[5],
                        "reported_on": row[6],
                        "settles_on": row[7],
                    }
                    for row in rows
                ]
            })

        print("\n===== MULTIPLE SECONDARY WINDOWS =====")

        for case_id, delivery_id, rows in window_cases[:10]:
            print({
                "case_id": case_id,
                "delivery_id": delivery_id,
                "windows": sorted({row[5] for row in rows}),
            })

        print("\n===== NET VALUE FINANCIAL INVESTIGATION =====")

        print("Cases with missing financial inputs:",
              len(financial_cases))

        for case in financial_cases:
            print({
                "case_id": case["case_id"],
                "outcome_value_usd": case["outcome_value_usd"],
                "incentive_cost_usd": case["incentive_cost_usd"],
                "financial_clues": case["financial_clues"][:3],
            })

        print("\n===== AUDIT COMPLETE =====")


if __name__ == "__main__":
    main()
