import argparse
import csv
import sys
from pathlib import Path

from app.triage import TriageConfigError, triage_ticket

DEFAULT_LABELED_CSV = Path(__file__).resolve().parent / "data" / "test_labeled.csv"
DEFAULT_RESULTS_CSV = Path(__file__).resolve().parent / "data" / "eval_results.csv"
EVAL_FIELDS = ("category", "priority", "sentiment", "team")
REQUIRED_COLUMNS = {"id", "subject", "body", *EVAL_FIELDS}
RESULTS_HEADERS = [
    "id",
    "subject",
    "body",
    "expected_category",
    "expected_priority",
    "expected_sentiment",
    "expected_team",
    "predicted_category",
    "predicted_priority",
    "predicted_sentiment",
    "predicted_team",
    "predicted_reply",
    "error",
]


def evaluate_dataset(
    csv_path: Path, results_path: Path = DEFAULT_RESULTS_CSV
) -> int:
    if not csv_path.exists():
        print(f"Error: Labeled dataset not found at {csv_path}")
        return 1

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            print(f"Error: {csv_path} is empty and has no header row.")
            return 1

        normalized_headers = {h.strip().lower() for h in reader.fieldnames if h}
        missing = REQUIRED_COLUMNS - normalized_headers
        if missing:
            print(
                f"Error: {csv_path} is missing required column(s): {', '.join(sorted(missing))}"
            )
            return 1

        rows = [
            {(k.strip().lower() if k else ""): (v or "").strip() for k, v in row.items()}
            for row in reader
        ]

    if not rows:
        print(
            f"No labeled rows found in {csv_path} (headers only). "
            "Add labeled tickets to run evaluation."
        )
        return 0

    correct_counts = {field: 0 for field in EVAL_FIELDS}
    exact_matches = 0
    evaluated = 0
    failed = 0
    mismatches: list[tuple[str, str, str, str]] = []

    results_path.parent.mkdir(parents=True, exist_ok=True)
    with results_path.open("w", encoding="utf-8", newline="") as out_f:
        writer = csv.DictWriter(out_f, fieldnames=RESULTS_HEADERS)
        writer.writeheader()
        out_f.flush()

        for idx, row in enumerate(rows, start=1):
            ticket_id = row.get("id") or f"ROW-{idx}"
            subject = row.get("subject", "")
            body = row.get("body", "")

            base_record = {
                "id": ticket_id,
                "subject": subject,
                "body": body,
                "expected_category": row.get("category", ""),
                "expected_priority": row.get("priority", ""),
                "expected_sentiment": row.get("sentiment", ""),
                "expected_team": row.get("team", ""),
                "predicted_category": "",
                "predicted_priority": "",
                "predicted_sentiment": "",
                "predicted_team": "",
                "predicted_reply": "",
                "error": "",
            }

            if not body:
                print(f"[SKIP] {ticket_id}: empty body")
                base_record["error"] = "empty body"
                writer.writerow(base_record)
                out_f.flush()
                failed += 1
                continue

            try:
                pred = triage_ticket(subject=subject, body=body)
            except TriageConfigError as exc:
                print(f"Configuration error: {exc}")
                return 1
            except Exception as exc:
                print(f"[FAIL] {ticket_id}: {exc}")
                base_record["error"] = str(exc)
                writer.writerow(base_record)
                out_f.flush()
                failed += 1
                continue

            evaluated += 1
            pred_dict = pred.model_dump()
            base_record["predicted_category"] = str(pred_dict.get("category", ""))
            base_record["predicted_priority"] = str(pred_dict.get("priority", ""))
            base_record["predicted_sentiment"] = str(pred_dict.get("sentiment", ""))
            base_record["predicted_team"] = str(pred_dict.get("team", ""))
            base_record["predicted_reply"] = str(pred_dict.get("reply", ""))
            writer.writerow(base_record)
            out_f.flush()

            all_match = True
            for field in EVAL_FIELDS:
                expected_val = row.get(field, "")
                predicted_val = str(pred_dict.get(field, ""))
                if predicted_val == expected_val:
                    correct_counts[field] += 1
                else:
                    all_match = False
                    mismatches.append((ticket_id, field, expected_val, predicted_val))
            if all_match:
                exact_matches += 1

    print("\n=== Evaluation Results ===")
    print(f"Total rows:      {len(rows)}")
    print(f"Evaluated rows:  {evaluated}")
    print(f"Failed/skipped:  {failed}")
    print(f"Saved results:   {results_path}")

    if evaluated == 0:
        print("No tickets were successfully evaluated.")
        return 1

    for field in EVAL_FIELDS:
        acc = (correct_counts[field] / evaluated) * 100.0
        print(f"{field:12s}: {correct_counts[field]}/{evaluated} ({acc:.1f}%)")

    exact_acc = (exact_matches / evaluated) * 100.0
    print(f"{'exact_match':12s}: {exact_matches}/{evaluated} ({exact_acc:.1f}%)")

    print("\n=== Mismatches ===")
    if not mismatches:
        print("None! All evaluated fields matched.")
    else:
        print(f"{'id':<10} {'field':<12} {'my_label':<18} {'model_answer':<18}")
        print("-" * 62)
        for ticket_id, field, expected_val, predicted_val in mismatches:
            print(f"{ticket_id:<10} {field:<12} {expected_val:<18} {predicted_val:<18}")

    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate Ticket Triage Assistant accuracy against a labeled CSV."
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=DEFAULT_LABELED_CSV,
        help="Path to labeled CSV (default: data/test_labeled.csv)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_RESULTS_CSV,
        help="Path to save per-ticket evaluation CSV (default: data/eval_results.csv)",
    )
    args = parser.parse_args()
    sys.exit(evaluate_dataset(args.csv, args.output))


if __name__ == "__main__":
    main()
