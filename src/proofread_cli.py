import argparse
import sys
from pathlib import Path

from src.helpers import MODEL_MODES, MODELS, NO_LLM, low_data_mode, track_run
from src.proofreader import DEFAULT_DB_PATH, NOTES_LANGUAGES, proofread_bytes
from src.utils import configure_logging


def main():
    configure_logging()
    parser = argparse.ArgumentParser()
    parser.add_argument("target")
    parser.add_argument("--workflow-slug", required=True)
    parser.add_argument("--source", default=None)
    parser.add_argument("--citation-backup", default=None,
                        help="citations.json sidecar from the pre-translation flatten step")
    parser.add_argument("--max-iterations", type=int, default=3)
    parser.add_argument("--docx-out", required=True)
    parser.add_argument("--changes-out", required=True)
    parser.add_argument("--db-path", default=None)
    parser.add_argument("--model", default=None, choices=[*MODELS, NO_LLM],
                        help=f"MODELS registry key for every step, or {NO_LLM!r} for the deterministic-only "
                             "baseline; omit to use the per-task models from Settings > Models")
    parser.add_argument("--model-mode", default=None, choices=MODEL_MODES,
                        help="which of each task's Settings > Models entries to use; omit for each task's default")
    parser.add_argument("--notes-language", default=None, choices=list(NOTES_LANGUAGES),
                        help="language of the change log and of the reasons in it")
    parser.add_argument("--usage-id", default=None, help="anonymous usage ID recorded with the run")
    args = parser.parse_args()
    
    # Low data mode overrides whatever the page asked for: one pass, and the
    # low data model from Settings > Models (via task_model).
    if low_data_mode(args.db_path or DEFAULT_DB_PATH):
        args.max_iterations = 1
        if args.model != NO_LLM:
            args.model = None
    
    target_bytes = Path(args.target).read_bytes()
    source_bytes = Path(args.source).read_bytes() if args.source else None
    
    citation_backup = None
    if args.citation_backup:
        import json
        citation_backup = json.loads(Path(args.citation_backup).read_text(encoding="utf-8"))
    
    def on_progress(done, total):
        print(f"PROGRESS {done}/{total}", flush=True)
    
    with track_run("proofread", args.db_path or DEFAULT_DB_PATH, args.model_mode, args.usage_id):
        docx_bytes, changes_text = proofread_bytes(
            target_bytes=target_bytes,
            workflow_slug=args.workflow_slug,
            source_bytes=source_bytes,
            max_iterations=args.max_iterations,
            progress_callback=on_progress,
            db_path=args.db_path,
            citation_backup=citation_backup,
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
