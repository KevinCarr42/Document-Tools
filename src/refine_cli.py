import argparse
import sys
from pathlib import Path

from src.helpers import MODEL_MODES, MODELS, low_data_mode, track_run
from src.proofreader import (
    DEFAULT_DB_PATH,
    NOTES_LANGUAGES,
    REFINE_MAX_ITERATIONS,
    parse_paragraph_numbers,
    read_docx_paragraphs,
    refine_bytes,
)
from src.utils import configure_logging


def main():
    configure_logging()
    parser = argparse.ArgumentParser()
    parser.add_argument("target", help="the already proofread .docx")
    parser.add_argument("--workflow-slug", required=True)
    parser.add_argument("--instruction", required=True)
    parser.add_argument("--paragraphs", required=True, help="1-based paragraph numbers, e.g. 3, 7, 12-15")
    parser.add_argument("--source", default=None)
    parser.add_argument("--max-iterations", type=int, default=REFINE_MAX_ITERATIONS)
    parser.add_argument("--docx-out", required=True)
    parser.add_argument("--changes-out", required=True)
    parser.add_argument("--db-path", default=None)
    parser.add_argument("--model", default=None, choices=list(MODELS),
                        help="MODELS registry key; omit to use the workflow task's model from Settings > Models")
    parser.add_argument("--model-mode", default=None, choices=MODEL_MODES,
                        help="which of the task's Settings > Models entries to use; omit for its default")
    parser.add_argument("--notes-language", default=None, choices=list(NOTES_LANGUAGES),
                        help="language of the change log and of the reasons in it")
    parser.add_argument("--usage-id", default=None, help="anonymous usage ID recorded with the run")
    args = parser.parse_args()

    # Low data mode overrides the page's choice, including the escalation model.
    if low_data_mode(args.db_path or DEFAULT_DB_PATH):
        args.max_iterations = 1
        args.model = None

    target_bytes = Path(args.target).read_bytes()
    source_bytes = Path(args.source).read_bytes() if args.source else None
    paragraph_indices = parse_paragraph_numbers(args.paragraphs, len(read_docx_paragraphs(target_bytes)))

    def on_progress(done, total):
        print(f"PROGRESS {done}/{total}", flush=True)

    db_path = args.db_path or DEFAULT_DB_PATH
    with track_run("refine", db_path, args.model_mode, args.usage_id, args.instruction):
        docx_bytes, changes_text = refine_bytes(
            target_bytes=target_bytes,
            workflow_slug=args.workflow_slug,
            instruction=args.instruction,
            paragraph_indices=paragraph_indices,
            source_bytes=source_bytes,
            max_iterations=args.max_iterations,
            progress_callback=on_progress,
            db_path=args.db_path,
            model_name=args.model,
            model_mode=args.model_mode,
            notes_language=args.notes_language,
        )

    Path(args.docx_out).write_bytes(docx_bytes)
    Path(args.changes_out).write_text(changes_text, encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"{type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(1)
