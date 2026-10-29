# Tier 1 case-bank runner for docs/TODO/MODEL_EVALUATION_TEST_PLAN.md.
#
# Runs every case under every condition (in shuffled order), scores each output
# against the answer key and against the M0 (no-LLM) output for the same case,
# and appends one row per run to a results CSV. Token counts and cost come from
# the per-call usage log. Re-running with the same --results file skips runs
# that are already recorded, so an interrupted batch can be resumed; delete a
# row to re-run it.
#
# Run from the repo root:
#   python -m scripts.run_case_bank --cases eval/cases.json --results eval/results.csv
#
# The cases file is a JSON list of objects:
#   id           "case042"
#   type         "seeded", "real_mt", "clean", or "trap"
#   category     error category from Section 4.1 (free text; blank for clean)
#   direction    "en-fr" or "fr-en"
#   source       list of source-language paragraphs
#   target       list of target-language paragraphs (same count as source)
#   error        seeded/real_mt: the erroneous text as it appears in the target
#   corrections  seeded/real_mt: list of acceptable replacements for `error`
#   protected    trap: the term that must survive unchanged
#   repeat_set   true for the cases that get a second run (Q7)

import argparse
import csv
import difflib
import io
import json
import os
import random
import re
from pathlib import Path

from docx import Document

from scripts.freeze_run_manifest import check_manifest
from src.helpers import NO_LLM, llm_log_context
from src.proofreader import DEFAULT_DB_PATH, proofread_bytes, read_docx_paragraphs

REPO_ROOT = Path(__file__).resolve().parent.parent

CONDITIONS = {
    "M0": NO_LLM,
    "M1": "gpt-6-luna-low",
    "M2": "gpt-6.1-terra-low",
    "M3": "gpt-6.1-sol-low",
    "M4": "gpt-6.1-sol-medium",
    "M5": "gpt-6-astra-medium",
}

# CAD per 1M tokens (input, cached input, output), Canada East Global Standard,
# short context, from AzureCostCalculator/prices.js (retrieved 2026-10-26).
# Terra is an estimate converted from OpenAI's USD list price until Azure
# publishes one; costs can be recomputed from the logged token counts.
PRICES = {
    "gpt-6-luna-low": (0.142, 0.015, 0.709),
    "gpt-6.1-terra-low": (1.42, 0.07, 7.08),
    "gpt-6.1-sol-low": (2.84, 0.15, 14.17),
    "gpt-6.1-sol-medium": (2.84, 0.15, 14.17),
    "gpt-6-astra-medium": (14.17, 1.42, 70.83),
}

RESULT_FIELDS = [
    "run", "condition", "model", "case", "repeat", "case_type", "category", "direction",
    "status", "fixed", "span_edited", "trap_violated", "edited", "other_edits", "other_edit_words", "words",
    "key_problem", "calls", "failed_calls", "input_tokens", "cached_input_tokens",
    "output_tokens", "reasoning_tokens", "latency_seconds", "cost_cad",
]

TOKEN_FIELDS = ["input_tokens", "cached_input_tokens", "output_tokens", "reasoning_tokens"]


def build_docx(paragraphs):
    document = Document()
    for text in paragraphs:
        document.add_paragraph(text)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


# The localizer swaps in non-breaking spaces and typographic apostrophes, so
# compare text with those folded back to what a case writer would type.
def normalize(text):
    return re.sub(r"\s+", " ", text.replace("’", "'")).strip()


def plan_runs(cases, conditions, include_repeats):
    runs = []
    for condition in conditions:
        for case in cases:
            runs.append((condition, case, 1))
            if include_repeats and condition != "M0" and case.get("repeat_set"):
                runs.append((condition, case, 2))
    return runs


def run_label(condition, case_id, repeat):
    return f"{condition}_{case_id}_r{repeat}"


def word_span(text, phrase):
    position = text.find(phrase)
    if position == -1:
        return None
    start = len(text[:position].split())
    end = len(text[:position + len(phrase)].split())
    return start, end


def edit_opcodes(baseline_text, output_text):
    matcher = difflib.SequenceMatcher(None, baseline_text.split(), output_text.split(), autojunk=False)
    return matcher.get_opcodes()


# The words that differ between the error and a correction, with the shared
# context trimmed from both ends: "apportés aux réseaux" -> "apportées aux
# réseaux" gives (["apportés"], ["apportées"]).
def changed_words(error, correction):
    error_words = error.split()
    correction_words = correction.split()
    prefix = 0
    while (prefix < min(len(error_words), len(correction_words))
           and error_words[prefix] == correction_words[prefix]):
        prefix += 1
    suffix = 0
    while (suffix < min(len(error_words), len(correction_words)) - prefix
           and error_words[-1 - suffix] == correction_words[-1 - suffix]):
        suffix += 1
    return error_words[prefix:len(error_words) - suffix], correction_words[prefix:len(correction_words) - suffix]


def count_words(words, phrase):
    if not phrase:
        return 0
    return sum(1 for start in range(len(words) - len(phrase) + 1) if words[start:start + len(phrase)] == phrase)


# Where the baseline's error span ended up in the output, widened to cover any
# edit that overlaps it or inserts at its edge.
def output_span(opcodes, error_span):
    start, end = error_span
    output_start = None
    output_end = None
    for tag, baseline_start, baseline_end, edit_start, edit_end in opcodes:
        if tag == "equal":
            if output_start is None and baseline_start <= start < baseline_end:
                output_start = edit_start + start - baseline_start
            if baseline_start < end <= baseline_end:
                output_end = max(output_end or 0, edit_start + end - baseline_start)
            continue
        overlaps = baseline_start < end and baseline_end > start
        inserts_inside = baseline_start == baseline_end and start <= baseline_start <= end
        if overlaps or inserts_inside:
            if output_start is None or edit_start < output_start:
                output_start = edit_start
            output_end = max(output_end or 0, edit_end)
    return output_start, output_end


# A fix counts when, inside the error span, the wrong words are gone and the
# correction's words are there, even if the model also reworded the context
# around them.
def fixed_in_span(error, corrections, baseline_text, output_text, error_span, opcodes):
    baseline_words = baseline_text.split()
    output_start, output_end = output_span(opcodes, error_span)
    if output_start is None or output_end is None:
        return False
    span_before = baseline_words[error_span[0]:error_span[1]]
    span_after = output_text.split()[output_start:output_end]
    for correction in corrections:
        wrong, right = changed_words(error, correction)
        if not wrong and not right:
            continue
        wrong_removed = not wrong or count_words(span_after, wrong) < count_words(span_before, wrong)
        right_added = not right or count_words(span_after, right) > count_words(span_before, right)
        if wrong_removed and right_added:
            return True
    return False


def score_run(case, baseline_text, output_text):
    opcodes = edit_opcodes(baseline_text, output_text)
    edits = [opcode[1:] for opcode in opcodes if opcode[0] != "equal"]
    error_span = None
    key_problem = ""
    fixed = ""
    trap_violated = ""

    error = normalize(case.get("error") or "")
    if error:
        error_span = word_span(baseline_text, error)
        if error_span is None:
            key_problem = "error text not in M0 output"
        corrections = [normalize(correction) for correction in case.get("corrections", [])]
        fixed = any(output_text.count(correction) > baseline_text.count(correction)
                    for correction in corrections)
        if not fixed and error_span is not None:
            fixed = fixed_in_span(error, corrections, baseline_text, output_text, error_span, opcodes)

    protected = normalize(case.get("protected") or "")
    if protected:
        if protected not in baseline_text:
            key_problem = "protected term not in M0 output"
        trap_violated = output_text.count(protected) < baseline_text.count(protected)

    # An edit overlapping the error span (or inserting at its edge) is the
    # expected fix; anything else is collateral.
    other_edits = []
    span_edited = False
    for baseline_start, baseline_end, output_start, output_end in edits:
        touches_error = False
        if error_span is not None and baseline_start == baseline_end:
            touches_error = error_span[0] <= baseline_start <= error_span[1]
        elif error_span is not None:
            touches_error = baseline_start < error_span[1] and baseline_end > error_span[0]
        if touches_error:
            span_edited = True
        else:
            other_edits.append(max(baseline_end - baseline_start, output_end - output_start))

    # The answer key cannot list every valid wording, so a run that edited the
    # error span without matching a correction goes to the translator to judge.
    if not error:
        span_edited = ""

    return {
        "fixed": fixed,
        "span_edited": span_edited,
        "trap_violated": trap_violated,
        "edited": bool(edits),
        "other_edits": len(other_edits),
        "other_edit_words": sum(other_edits),
        "words": len(baseline_text.split()),
        "key_problem": key_problem,
    }


def usage_totals(log_path, offset, label):
    totals = {field: 0 for field in TOKEN_FIELDS}
    totals.update({"calls": 0, "failed_calls": 0, "latency_seconds": 0.0, "cost_cad": 0.0})
    if not log_path.exists():
        return totals
    with log_path.open(encoding="utf-8") as log_file:
        log_file.seek(offset)
        entries = [json.loads(line) for line in log_file if line.strip()]
    for entry in entries:
        if entry.get("run") != label:
            continue
        # parse_failure lines are events about a call already logged as ok.
        if entry["status"] == "parse_failure":
            totals["failed_calls"] += 1
            continue
        totals["calls"] += 1
        if entry["status"] != "ok":
            totals["failed_calls"] += 1
        for field in TOKEN_FIELDS:
            totals[field] += entry.get(field) or 0
        totals["latency_seconds"] += entry.get("latency_seconds") or 0
        totals["cost_cad"] += call_cost(entry)
    totals["latency_seconds"] = round(totals["latency_seconds"], 3)
    totals["cost_cad"] = round(totals["cost_cad"], 6)
    return totals


def call_cost(entry):
    prices = PRICES.get(entry.get("model_key"))
    if prices is None:
        return 0.0
    input_price, cached_price, output_price = prices
    input_tokens = entry.get("input_tokens") or 0
    cached_tokens = entry.get("cached_input_tokens") or 0
    output_tokens = entry.get("output_tokens") or 0
    return ((input_tokens - cached_tokens) * input_price + cached_tokens * cached_price
            + output_tokens * output_price) / 1_000_000


def proofread_case(case, model_name, workflow, db_path):
    return proofread_bytes(
        target_bytes=build_docx(case["target"]),
        workflow_slug=workflow,
        source_bytes=build_docx(case["source"]),
        db_path=db_path,
        model_name=model_name,
    )


def read_done_labels(results_path):
    if not results_path.exists():
        return set()
    with results_path.open(encoding="utf-8", newline="") as results_file:
        return {row["run"] for row in csv.DictReader(results_file)}


def resolve_log_path(log_setting):
    log_path = Path(log_setting)
    if not log_path.is_absolute():
        log_path = REPO_ROOT / log_path
    return log_path


def main():
    parser = argparse.ArgumentParser(description="Run the Tier 1 case bank under each condition.")
    parser.add_argument("--cases", required=True, help="Cases JSON file (answer key included).")
    parser.add_argument("--results", required=True, help="Results CSV; appended to and resumed from.")
    parser.add_argument("--out-dir", default=None,
                        help="Where to save each run's .docx and changes report (for rating).")
    parser.add_argument("--conditions", nargs="+", default=list(CONDITIONS), choices=list(CONDITIONS))
    parser.add_argument("--case-ids", nargs="+", default=None, help="Only these case ids.")
    parser.add_argument("--limit", type=int, default=None, help="Only the first N cases (pilot).")
    parser.add_argument("--no-repeats", action="store_true", help="Skip the second run of the repeat set.")
    parser.add_argument("--workflow", default="translation")
    parser.add_argument("--db-path", default=str(DEFAULT_DB_PATH),
                        help="Frozen copy of document_tools.db.")
    parser.add_argument("--seed", type=int, default=2026, help="Shuffle seed for run order.")
    parser.add_argument("--dry-run", action="store_true", help="Print the run plan and exit.")
    parser.add_argument("--allow-unfrozen", action="store_true",
                        help="Skip the run-manifest check (Step 3 prompt development only).")
    args = parser.parse_args()

    cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    if args.case_ids:
        cases = [case for case in cases if case["id"] in args.case_ids]
    if args.limit:
        cases = cases[:args.limit]

    runs = plan_runs(cases, args.conditions, include_repeats=not args.no_repeats)
    random.Random(args.seed).shuffle(runs)
    results_path = Path(args.results)
    done_labels = read_done_labels(results_path)
    runs = [run for run in runs if run_label(run[0], run[1]["id"], run[2]) not in done_labels]
    print(f"{len(runs)} runs to do ({len(done_labels)} already recorded).")
    if args.dry_run:
        for condition, case, repeat in runs:
            print(run_label(condition, case["id"], repeat))
        return

    # Scored runs must be reproducible from the run manifest: the frozen
    # database and the code commit it recorded.
    if not args.allow_unfrozen:
        problems = check_manifest(args.db_path)
        if problems:
            raise SystemExit("Run manifest check failed:\n  " + "\n  ".join(problems)
                             + "\nUse --allow-unfrozen only for Step 3 development runs.")

    # The runner needs per-call token counts, so logging is always on here.
    os.environ.setdefault("LLM_USAGE_LOG", "logs/llm_usage.jsonl")
    log_path = resolve_log_path(os.environ["LLM_USAGE_LOG"])
    out_dir = Path(args.out_dir) if args.out_dir else None
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
    results_path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not results_path.exists()

    baselines = {}
    with results_path.open("a", encoding="utf-8", newline="") as results_file:
        writer = csv.DictWriter(results_file, fieldnames=RESULT_FIELDS)
        if write_header:
            writer.writeheader()

        for number, (condition, case, repeat) in enumerate(runs, start=1):
            label = run_label(condition, case["id"], repeat)
            model_name = CONDITIONS[condition]
            print(f"[{number}/{len(runs)}] {label}", flush=True)

            # M0 makes no LLM calls and is deterministic, so compute it once per
            # case here as the reference every other condition is scored against.
            if case["id"] not in baselines:
                baseline_bytes, _ = proofread_case(case, NO_LLM, args.workflow, args.db_path)
                baselines[case["id"]] = normalize(" ".join(read_docx_paragraphs(baseline_bytes)))

            offset = log_path.stat().st_size if log_path.exists() else 0
            status = "ok"
            result_bytes = None
            with llm_log_context(run=label):
                try:
                    result_bytes, changes_text = proofread_case(case, model_name, args.workflow, args.db_path)
                except Exception as error:
                    status = type(error).__name__
                    print(f"  {status}: {error}", flush=True)

            row = {
                "run": label, "condition": condition, "model": model_name, "case": case["id"],
                "repeat": repeat, "case_type": case["type"], "category": case.get("category", ""),
                "direction": case.get("direction", ""), "status": status,
            }
            if result_bytes is not None:
                output_text = normalize(" ".join(read_docx_paragraphs(result_bytes)))
                row.update(score_run(case, baselines[case["id"]], output_text))
                if out_dir is not None:
                    (out_dir / f"{label}.docx").write_bytes(result_bytes)
                    (out_dir / f"{label}.txt").write_text(changes_text, encoding="utf-8")
            row.update(usage_totals(log_path, offset, label))
            writer.writerow(row)
            results_file.flush()


if __name__ == "__main__":
    main()
