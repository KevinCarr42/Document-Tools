import argparse
import sys
from pathlib import Path

from src.helpers import MODEL_MODES, MODELS, low_data_mode, track_run
from src.summarizer import DEFAULT_DB_PATH, summarize_bytes
from src.utils import configure_logging


def main():
    configure_logging()
    parser = argparse.ArgumentParser()
    parser.add_argument("target")
    parser.add_argument("--prompt-name", required=True)
    parser.add_argument("--summary-out", required=True)
    parser.add_argument("--db-path", default=None)
    parser.add_argument("--model", default=None, choices=list(MODELS),
                        help="MODELS registry key; omit to use the summary model from Settings > Models")
    parser.add_argument("--model-mode", default=None, choices=MODEL_MODES,
                        help="which of the summary's Settings > Models entries to use; omit for its default")
    parser.add_argument("--usage-id", default=None, help="anonymous usage ID recorded with the run")
    args = parser.parse_args()
    if low_data_mode(args.db_path or DEFAULT_DB_PATH):
        args.model = None
    
    target_bytes = Path(args.target).read_bytes()
    
    def on_progress(done, total):
        print(f"PROGRESS {done}/{total}", flush=True)
    
    with track_run("summary", args.db_path or DEFAULT_DB_PATH, args.model_mode, args.usage_id):
        summary_text = summarize_bytes(
            target_bytes=target_bytes,
            prompt_name=args.prompt_name,
            db_path=args.db_path,
            progress_callback=on_progress,
            model_name=args.model,
            model_mode=args.model_mode,
        )
    
    Path(args.summary_out).write_text(summary_text, encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"{type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(1)
