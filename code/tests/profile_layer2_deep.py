
import csv
import sqlite3
from collections import defaultdict, Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "dataset"


def read_csv():
    with (DATA / "marketing_requests.csv").open(
        encoding="utf-8-sig", newline=""
    ) as f:
        return list(csv.DictReader(f))


def connect(name):
    path = DATA / name
    uri = f"file:{path.resolve().as_posix()}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def inspect_objectives(requests):
    print("\n===== OBJECTIVE / FINANCIAL CROSS-TAB =====")

    groups = defaultdict(list)

    for request in requests:
        groups[request["objective"]].append(request)

    for objective, rows in sorted(groups.items()):
        print(f"\nOBJECTIVE: {objective}")
        print("Requests:", len(rows))

        for field in [
            "outcome_value_usd",
            "incentive_cost_usd",
        ]:
            count = sum(bool(r[field].strip()) for r in rows)
            print(f"{field}: {count}/{len(rows)} populated")

        print("Sample requests:")

        for row in rows[:3]:
            print({
                "case_id": row["case_id"],
                "campaign_id": row["campaign_id"],
                "success_event": row["success_event"],
                "outcome_value_usd": row["outcome_value_usd"],
                "incentive_cost_usd": row["incentive_cost_usd"],
                "secondary_metric": row["secondary_metric"],
                "operator": row["secondary_operator"],
                "limit": row["secondary_limit_pct"],
            })


def inspect_requested_events(requests):
    print("\n===== REQUESTED EVENT MATCHING =====")

    requested = Counter(
        (
            r["success_event"],
            r["objective"]
        )
        for r in requests
    )

    with connect("outcome_reports.sqlite") as db:
        for (event, objective), count in sorted(requested.items()):
            result = db.execute("""
                SELECT
                    COUNT(*) AS records,
                    COUNT(DISTINCT delivery_id) AS deliveries,
                    COUNT(DISTINCT measurement_definition)
                        AS definitions,
                    SUM(CASE WHEN stage = 'outcome'
                             THEN 1 ELSE 0 END) AS outcome_rows,
                    SUM(CASE WHEN stage = 'funnel'
                             THEN 1 ELSE 0 END) AS funnel_rows
                FROM outcome_reports
                WHERE event = ?
            """, (event,)).fetchone()

            print({
                "objective": objective,
                "event": event,
                "request_count": count,
                "report_records": result[0],
                "deliveries": result[1],
                "definitions": result[2],
                "outcome_rows": result[3],
                "funnel_rows": result[4],
            })


def inspect_report_histories(requests):
    print("\n===== REPRESENTATIVE CASE REPORT HISTORIES =====")

    selected = defaultdict(list)

    for request in requests:
        objective = request["objective"]

        if len(selected[objective]) < 2:
            selected[objective].append(request)

    for objective, cases in selected.items():
        print(f"\nOBJECTIVE: {objective}")

        for request in cases:
            case_id = request["case_id"]
            event = request["success_event"]
            secondary_metric = request["secondary_metric"]

            print(f"\nCASE: {case_id}")
            print("Primary event:", event)
            print("Secondary metric:", secondary_metric)

            with connect("case_scopes.sqlite") as db:
                scopes = db.execute("""
                    SELECT scope_id
                    FROM case_scopes
                    WHERE case_id = ?
                """, (case_id,)).fetchall()

            scope_ids = [r[0] for r in scopes]

            if not scope_ids:
                print("No scopes found.")
                continue

            placeholders = ",".join("?" for _ in scope_ids)

            with connect("delivery_report.sqlite") as db:
                deliveries = db.execute(f"""
                    SELECT delivery_id, scope_id, ad_id,
                           delivery_date, spend_usd
                    FROM delivery_report
                    WHERE scope_id IN ({placeholders})
                    ORDER BY delivery_date
                """, scope_ids).fetchall()

            delivery_ids = [r[0] for r in deliveries]

            print("Deliveries:", len(deliveries))

            if not delivery_ids:
                continue

            ids = ",".join("?" for _ in delivery_ids)

            with connect("outcome_reports.sqlite") as db:
                reports = db.execute(f"""
                    SELECT
                        report_id, delivery_id, event, stage,
                        count, reported_on, settles_on,
                        measurement_definition
                    FROM outcome_reports
                    WHERE delivery_id IN ({ids})
                      AND event = ?
                    ORDER BY delivery_id, reported_on
                """, (*delivery_ids, event)).fetchall()

            print("\nPRIMARY REPORTS:")

            for report in reports:
                print(dict(zip(
                    [
                        "report_id", "delivery_id", "event",
                        "stage", "count", "reported_on",
                        "settles_on", "measurement_definition"
                    ],
                    report
                )))

            with connect("secondary_reports.sqlite") as db:
                secondary = db.execute(f"""
                    SELECT *
                    FROM secondary_reports
                    WHERE delivery_id IN ({ids})
                      AND metric = ?
                    ORDER BY delivery_id, reported_on
                """, (*delivery_ids, secondary_metric)).fetchall()

            print("\nSECONDARY REPORTS:")

            for report in secondary:
                print(dict(zip(
                    [
                        "report_id", "delivery_id", "metric",
                        "numerator", "denominator", "window_days",
                        "reported_on", "settles_on"
                    ],
                    report
                )))


def inspect_snapshots():
    print("\n===== REPEATED OUTCOME SNAPSHOTS =====")

    with connect("outcome_reports.sqlite") as db:
        groups = db.execute("""
            SELECT delivery_id, event, COUNT(*) AS versions
            FROM outcome_reports
            GROUP BY delivery_id, event
            HAVING COUNT(*) > 1
            ORDER BY versions DESC
            LIMIT 8
        """).fetchall()

        for delivery_id, event, versions in groups:
            rows = db.execute("""
                SELECT
                    report_id, stage, count,
                    reported_on, settles_on,
                    measurement_definition
                FROM outcome_reports
                WHERE delivery_id = ? AND event = ?
                ORDER BY reported_on
            """, (delivery_id, event)).fetchall()

            print({
                "delivery_id": delivery_id,
                "event": event,
                "versions": versions,
                "reports": [dict(zip(
                    [
                        "report_id", "stage", "count",
                        "reported_on", "settles_on",
                        "measurement_definition"
                    ],
                    row
                )) for row in rows]
            })

    print("\n===== REPEATED SECONDARY SNAPSHOTS =====")

    with connect("secondary_reports.sqlite") as db:
        groups = db.execute("""
            SELECT delivery_id, metric, COUNT(*) AS versions
            FROM secondary_reports
            GROUP BY delivery_id, metric
            HAVING COUNT(*) > 1
            ORDER BY versions DESC
            LIMIT 8
        """).fetchall()

        for delivery_id, metric, versions in groups:
            rows = db.execute("""
                SELECT
                    report_id, numerator, denominator,
                    window_days, reported_on, settles_on
                FROM secondary_reports
                WHERE delivery_id = ? AND metric = ?
                ORDER BY reported_on
            """, (delivery_id, metric)).fetchall()

            print({
                "delivery_id": delivery_id,
                "metric": metric,
                "versions": versions,
                "reports": [dict(zip(
                    [
                        "report_id", "numerator", "denominator",
                        "window_days", "reported_on", "settles_on"
                    ],
                    row
                )) for row in rows]
            })


def main():
    requests = read_csv()

    inspect_objectives(requests)
    inspect_requested_events(requests)
    inspect_report_histories(requests)
    inspect_snapshots()

    print("\nDEEP PROFILE COMPLETE")


if __name__ == "__main__":
    main()
