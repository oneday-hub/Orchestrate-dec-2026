from __future__ import annotations

import argparse
import json
from pathlib import Path

from layer1 import build_case_context


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect a marketing case's Layer 1 context")
    parser.add_argument("case_id", help="Marketing request case_id")
    parser.add_argument("--dataset", default="dataset", help="Path to dataset directory")
    args = parser.parse_args()

    context = build_case_context(args.case_id, Path(args.dataset))
    print(json.dumps(context.summary(), indent=2))

    print("\nACTIVE AD LIMITS")
    for group in context.limit_groups:
        print(json.dumps({
            "scope_id": group.scope_id,
            "ad_id": group.ad_id,
            "active_record": group.active_record,
            "ambiguous": group.ambiguous,
            "ambiguity_reason": group.ambiguity_reason,
            "known_future_records": list(group.known_future_records),
            "late_report_records": list(group.late_report_records),
        }, indent=2, default=str))

    print("\nSECONDARY REPORT CLASSIFICATIONS")
    for item in context.secondary_reports:
        print(json.dumps({
            "source_id": item.source_id,
            "delivery_id": item.record["delivery_id"],
            "metric": item.record["metric"],
            "numerator": item.record["numerator"],
            "denominator": item.record["denominator"],
            "reported_on": item.record["reported_on"],
            "settles_on": item.record["settles_on"],
            "status": item.status,
        }, indent=2))


if __name__ == "__main__":
    main()
