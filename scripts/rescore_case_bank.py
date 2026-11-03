# Re-score saved Tier 1 runs for docs/TODO/MODEL_EVALUATION_TEST_PLAN.md
# without calling any model.
#
# When the translator adds acceptable corrections to the cases file (Step 5),
# or the scoring rules change, this re-reads each run's saved .docx from the
# runner's --out-dir and scores it again against the same case's saved M0
# output. Token, latency, and cost columns are copied unchanged. Rows without a
# saved output (failed runs) are copied as they are.
#
# Run from the repo root:
#   python -m scripts.rescore_case_bank --cases eval/cases.json --results eval/results.csv \
#       --out-dir eval/out --rescored eval/results_rescored.csv

import argparse
import csv
import json
from pathlib import Path

from scripts.run_case_bank import RESULT_FIELDS, normalize, run_label, score_run
from src.proofreader import read_docx_paragraphs


def docx_text(path):
    return normalize(" ".join(read_docx_paragraphs(path.read_bytes())))


def rescore_rows(rows, cases, out_dir):
    baselines = {}
    rescored = []
    changes = []
    for row in rows:
        row = dict(row)
        case = cases.get(row["case"])
        output_path = out_dir / f"{row['run']}.docx"
        baseline_path = out_dir / f"{run_label('M0', row['case'], 1)}.docx"
        if case is None or row["status"] != "ok" or not output_path.exists() or not baseline_path.exists():
            rescored.append(row)
            continue
        if row["case"] not in baselines:
            baselines[row["case"]] = docx_text(baseline_path)
        scores = score_run(case, baselines[row["case"]], docx_text(output_path))
        scores = {field: str(value) for field, value in scores.items()}
        if scores["fixed"] != row.get("fixed"):
            changes.append((row["run"], row.get("fixed"), scores["fixed"]))
        row.update(scores)
        rescored.append(row)
    return rescored, changes


def main():
    parser = argparse.ArgumentParser(description="Re-score saved Tier 1 runs against the current answer key.")
    parser.add_argument("--cases", required=True, help="Cases JSON file (answer key included).")
    parser.add_argument("--results", required=True, help="Results CSV written by run_case_bank.")
    parser.add_argument("--out-dir", required=True, help="The runner's --out-dir with each run's .docx.")
    parser.add_argument("--rescored", required=True, help="Where to write the re-scored results CSV.")
    args = parser.parse_args()

    if Path(args.rescored).resolve() == Path(args.results).resolve():
        raise SystemExit("--rescored must differ from --results; the original results are kept.")

    cases = {case["id"]: case for case in json.loads(Path(args.cases).read_text(encoding="utf-8"))}
    with open(args.results, encoding="utf-8", newline="") as results_file:
        rows = list(csv.DictReader(results_file))

    rescored, changes = rescore_rows(rows, cases, Path(args.out_dir))

    with open(args.rescored, "w", encoding="utf-8", newline="") as rescored_file:
        writer = csv.DictWriter(rescored_file, fieldnames=RESULT_FIELDS)
        writer.writeheader()
        writer.writerows({field: row.get(field, "") for field in RESULT_FIELDS} for row in rescored)

    print(f"Re-scored {len(rescored)} rows; {len(changes)} changed fixed status.")
    for label, before, after in changes:
        print(f"  {label}: fixed {before} -> {after}")


if __name__ == "__main__":
    main()
