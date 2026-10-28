import argparse
import sys
from pathlib import Path

from src.helpers import DEFAULT_MODEL, MODELS
from src.summarizer import summarize_bytes
from src.utils import configure_logging


def main():
    configure_logging()
    parser = argparse.ArgumentParser()
    parser.add_argument("target")
    parser.add_argument("--prompt-name", required=True)
    parser.add_argument("--summary-out", required=True)
    parser.add_argument("--db-path", default=None)
    parser.add_argument("--model", default=DEFAULT_MODEL, choices=list(MODELS),
                        help="MODELS registry key")
    args = parser.parse_args()
    
    target_bytes = Path(args.target).read_bytes()
    
    def on_progress(done, total):
        print(f"PROGRESS {done}/{total}", flush=True)
    
    summary_text = summarize_bytes(
        target_bytes=target_bytes,
        prompt_name=args.prompt_name,
        db_path=args.db_path,
        progress_callback=on_progress,
        model_name=args.model,
    )
    
    Path(args.summary_out).write_text(summary_text, encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"{type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(1)
