import csv
import math
import sys

from datetime import date
from pathlib import Path

# Add the code directory to Python's import path.
CODE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_DIR))

from layer1.context_builder import build_case_context

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "dataset"
REQUEST_FILE = DATASET / "marketing_requests.csv"


def main():
    with REQUEST_FILE.open(
        "r", encoding="utf-8-sig", newline=""
    ) as f:
        requests = list(csv.DictReader(f))

    print(f"Total requests found: {len(requests)}")

    if len(requests) != 500:
        print(
            f"WARNING: Expected 500 requests, "
            f"found {len(requests)}"
        )

    case_ids = [r["case_id"] for r in requests]

    if len(case_ids) != len(set(case_ids)):
        raise ValueError("Duplicate case IDs found!")

    passed = 0
    failed = []
    warnings = []

    for index, request in enumerate(requests, start=1):
        case_id = request["case_id"]

        try:
            # Validate basic request fields.
            if not request["campaign_id"]:
                raise ValueError("Missing campaign_id")

            date.fromisoformat(request["as_of"])
            date.fromisoformat(request["decision_deadline"])

            budget = float(request["budget_usd"])

            if not math.isfinite(budget) or budget < 0:
                raise ValueError("Invalid budget")

            # Reconstruct the actual case context.
            context = build_case_context(
                case_id, DATASET
            )

            # CaseContext stores identity inside its request dictionary.
            context_request = getattr(context, "request", None)

            if not isinstance(context_request, dict):
                raise ValueError("CaseContext.request is missing or invalid")

            if context_request.get("case_id") != case_id:
                raise ValueError(
                    f"Case identity mismatch: "
                    f"expected {case_id}, "
                    f"got {context_request.get('case_id')}"
                )

            if context_request.get("campaign_id") != request["campaign_id"]:
                raise ValueError("Campaign identity mismatch")

            if context_request.get("as_of") != request["as_of"]:
                raise ValueError("Reporting cutoff mismatch")

            diagnostics = getattr(
                context, "diagnostics", []
            ) or []

            if diagnostics:
                warnings.append(
                    (case_id, diagnostics)
                )

            passed += 1

        except Exception as error:
            failed.append((case_id, str(error)))

        if index % 50 == 0:
            print(
                f"Processed {index}/{len(requests)} | "
                f"Passed: {passed} | "
                f"Failed: {len(failed)}"
            )

    print("\n" + "=" * 60)
    print("FULL DATASET LAYER 1 REGRESSION")
    print("=" * 60)

    print("Total:", len(requests))
    print("Passed:", passed)
    print("Failed:", len(failed))
    print("Warning cases:", len(warnings))

    if failed:
        print("\nFAILURES:")

        for case_id, error in failed:
            print(f"{case_id}: {error}")

    if warnings:
        print("\nDIAGNOSTICS:")

        for case_id, diagnostic in warnings:
            print(f"{case_id}: {diagnostic}")

    if not failed and not warnings:
        print("\nALL REQUESTS PASSED WITHOUT DIAGNOSTICS.")


if __name__ == "__main__":
    main()
