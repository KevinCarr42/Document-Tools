"""Offline, token-free evaluation of the procedural cleanup passes.

Pipes an already-translated .docx through the deterministic fix steps
(doc_formatter -> translation_qa repair -> doc_localizer) and runs the
translation_qa scanner before and after, printing a per-issue before/after
table. No LLM is involved, so the non-LLM portions of the pipeline can be
tested and tweaked without spending any tokens.
"""

import argparse
from pathlib import Path

from src.doc_formatter import format_document_bytes
from src.doc_localizer import localize_document_bytes
from src.translation_qa import repair_document_bytes, scan_document_bytes

# The example docs live in a gitignored, volatile folder; these are convenience
# defaults only. Pass --source / --target to point at any pair of files.
EXAMPLES = Path(__file__).resolve().parent.parent / "data" / "documents" / "examples" / "GCTranslate"
DEFAULT_SOURCE = EXAMPLES / "1301_en.docx"
DEFAULT_TARGET = EXAMPLES / "1301_en-fr-CA.docx"


def run_procedural_chain(target_bytes):
    steps = []
    formatted, format_summary = format_document_bytes(target_bytes)
    steps.append(("doc_formatter", format_summary["fixes"]))
    repaired, repair_summary = repair_document_bytes(formatted)
    steps.append(("translation_qa.repair", repair_summary))
    localized, localize_summary = localize_document_bytes(repaired, "fr")
    steps.append(("doc_localizer", localize_summary["fixes"]))
    return localized, steps


def _print_step_summaries(steps):
    print("Procedural step output:")
    for name, summary in steps:
        applied = ", ".join(f"{key}={value}" for key, value in summary.items() if value)
        print(f"  {name}: {applied or 'no changes'}")
    print()


def _print_scan_table(before, after):
    before_by_id = {f["id"]: f for f in before["findings"]}
    print(f"{'issue':<40}{'before':>8}{'after':>8}{'delta':>8}")
    print("-" * 64)
    for finding in after["findings"]:
        issue_id = finding["id"]
        b = before_by_id[issue_id]["count"]
        a = finding["count"]
        flag = " (low-conf)" if finding["low_confidence"] else ""
        print(f"{issue_id:<40}{b:>8}{a:>8}{a - b:>8}{flag}")
    print("-" * 64)
    print(
        f"{'high-confidence total':<40}"
        f"{before['high_confidence_total']:>8}"
        f"{after['high_confidence_total']:>8}"
        f"{after['high_confidence_total'] - before['high_confidence_total']:>8}"
    )
    print()
    print(f"after status: {'CLEAN' if after['clean'] else 'ISSUES REMAIN'}")
    if after["manual_review"]:
        print(
            f"({len(after['manual_review'])} issue types need LLM/manual review "
            "and are not scanned)"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=str(DEFAULT_SOURCE), help="Path to the English source .docx.")
    parser.add_argument("--target", default=str(DEFAULT_TARGET), help="Path to the translated .docx to clean.")
    parser.add_argument("--out", default=None, help="Optional path to write the cleaned .docx.")
    args = parser.parse_args()
    
    source_bytes = Path(args.source).read_bytes() if Path(args.source).exists() else None
    target_bytes = Path(args.target).read_bytes()
    
    before = scan_document_bytes(target_bytes, source_bytes)
    cleaned, steps = run_procedural_chain(target_bytes)
    after = scan_document_bytes(cleaned, source_bytes)
    
    print(f"Source: {args.source}")
    print(f"Target: {args.target}\n")
    _print_step_summaries(steps)
    _print_scan_table(before, after)
    
    if args.out:
        Path(args.out).write_bytes(cleaned)
        print(f"\nCleaned document written to: {args.out}")


if __name__ == "__main__":
    main()
