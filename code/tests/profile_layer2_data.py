
import csv
import sqlite3
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "dataset"


def open_database(filename):
    path = DATASET / filename
    uri = f"file:{path.resolve().as_posix()}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def main():
    with (DATASET / "marketing_requests.csv").open(
        encoding="utf-8-sig",
        newline=""
    ) as file:
        requests = list(csv.DictReader(file))

    print("\n===== REQUEST PROFILE =====")
    print("Total requests:", len(requests))

    for field in [
        "objective",
        "success_event",
        "secondary_metric",
        "secondary_operator",
    ]:
        print(f"\n{field.upper()}")

        for value, count in Counter(
            row[field] for row in requests
        ).most_common():
            print(f"  {value}: {count}")

    print("\n===== FINANCIAL INPUTS =====")

    for field in ["outcome_value_usd", "incentive_cost_usd"]:
        available = sum(
            bool(row[field].strip()) for row in requests
        )
        print(
            f"{field}: {available} populated, "
            f"{len(requests) - available} missing"
        )

    with open_database("outcome_reports.sqlite") as db:
        print("\n===== OUTCOME REPORT PROFILE =====")

        rows = db.execute("""
            SELECT
                event,
                stage,
                COUNT(*) AS records,
                COUNT(DISTINCT delivery_id) AS deliveries,
                SUM(CASE WHEN count IS NULL THEN 1 ELSE 0 END)
                    AS null_counts,
                SUM(CASE WHEN settles_on IS NOT NULL THEN 1 ELSE 0 END)
                    AS pending_records,
                COUNT(DISTINCT measurement_definition)
                    AS measurement_definitions
            FROM outcome_reports
            GROUP BY event, stage
            ORDER BY records DESC
        """).fetchall()

        for row in rows:
            print(row)

    with open_database("secondary_reports.sqlite") as db:
        print("\n===== SECONDARY REPORT PROFILE =====")

        rows = db.execute("""
            SELECT
                metric,
                window_days,
                COUNT(*) AS records,
                COUNT(DISTINCT delivery_id) AS deliveries,
                SUM(CASE WHEN numerator IS NULL THEN 1 ELSE 0 END)
                    AS null_numerators,
                SUM(CASE WHEN denominator = 0 THEN 1 ELSE 0 END)
                    AS zero_denominators,
                SUM(CASE WHEN settles_on IS NOT NULL THEN 1 ELSE 0 END)
                    AS pending_records
            FROM secondary_reports
            GROUP BY metric, window_days
            ORDER BY metric, window_days
        """).fetchall()

        for row in rows:
            print(row)

    with open_database("delivery_report.sqlite") as db:
        print("\n===== DELIVERY DATA PROFILE =====")

        row = db.execute("""
            SELECT
                COUNT(*) AS records,
                COUNT(DISTINCT ad_id) AS ads,
                COUNT(DISTINCT scope_id) AS scopes,
                MIN(delivery_date),
                MAX(delivery_date),
                SUM(spend_usd)
            FROM delivery_report
        """).fetchone()

        print("Records, ads, scopes, first date, last date, spend:")
        print(row)

    print("\n===== PROFILE COMPLETE =====")


if __name__ == "__main__":
    main()
