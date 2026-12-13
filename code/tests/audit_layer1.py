
import csv
import sys
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_DIR))

from layer1.context_builder import build_case_context

ROOT = CODE_DIR.parent
DATASET = ROOT / "dataset"

with (DATASET / "marketing_requests.csv").open(
    encoding="utf-8-sig",
    newline=""
) as f:
    requests = list(csv.DictReader(f))

ambiguous = []
cutoff_errors = []
identity_errors = []
diagnostics = []

for request in requests:
    case_id = request["case_id"]
    context = build_case_context(case_id, DATASET)
    cutoff = context.as_of

    if context.request["case_id"] != case_id:
        identity_errors.append(case_id)

    if context.request["campaign_id"] != request["campaign_id"]:
        identity_errors.append(case_id)

    if context.diagnostics:
        diagnostics.append(
            (case_id, context.diagnostics)
        )

    for group in context.limit_groups:
        if group.ambiguous:
            ambiguous.append({
                "case_id": case_id,
                "scope_id": group.scope_id,
                "ad_id": group.ad_id,
                "reason": group.ambiguity_reason,
            })

        active = group.active_record

        if active:
            if (
                active["effective_on"] > cutoff
                or active["reported_on"] > cutoff
            ):
                cutoff_errors.append(
                    (case_id, active["limit_id"])
                )

    for delivery in context.deliveries:
        if delivery["delivery_date"] > cutoff:
            cutoff_errors.append(
                (case_id, delivery["delivery_id"])
            )

    for delivery in context.future_deliveries:
        if delivery["delivery_date"] <= cutoff:
            cutoff_errors.append(
                (case_id, delivery["delivery_id"])
            )

print("\n===== LAYER 1 INTEGRITY AUDIT =====")
print("Requests checked:", len(requests))
print("Identity errors:", len(identity_errors))
print("Ambiguous restriction groups:", len(ambiguous))
print("Cutoff violations:", len(cutoff_errors))
print("Diagnostic cases:", len(diagnostics))

for label, items in [
    ("AMBIGUOUS RESTRICTIONS", ambiguous),
    ("CUTOFF ERRORS", cutoff_errors),
    ("IDENTITY ERRORS", identity_errors),
    ("DIAGNOSTICS", diagnostics),
]:
    if items:
        print(f"\n{label} (first 20):")
        for item in items[:20]:
            print(item)
