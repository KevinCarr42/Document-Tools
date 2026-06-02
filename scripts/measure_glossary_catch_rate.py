"""Measure how reliably the proofreader applied the glossary's substitutions.

Given an English source .docx and its (proofread) French target .docx, this
finds every substitution the glossary prescribes for the source
(source_term -> target_term) and checks whether the English source_term still
survives in the French target. The headline metric is the fraction of
prescribed terms that were applied (English form no longer present).

No LLM and no tokens: it only compares the two documents against the glossary,
so it can be run repeatedly while tuning the lexical step / prompts.
"""

import argparse
from pathlib import Path

from src.translation_qa import format_catch_rate_report, measure_glossary_catch_rate

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "document_tools.db"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="English source .docx.")
    parser.add_argument("--target", required=True, help="Proofread French target .docx.")
    parser.add_argument("--db-path", default=str(DEFAULT_DB_PATH), help="Path to document_tools.db.")
    args = parser.parse_args()
    
    source_bytes = Path(args.source).read_bytes()
    target_bytes = Path(args.target).read_bytes()
    result = measure_glossary_catch_rate(source_bytes, target_bytes, db_path=args.db_path)
    print(format_catch_rate_report(result))


if __name__ == "__main__":
    main()
