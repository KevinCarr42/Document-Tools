import logging
import os
import sys


def mb(n):
    return f"{n / 1024 / 1024:.2f} MB"


def configure_logging():
    # Shared by every entry point (Streamlit app + the CLI subprocesses) so the
    # "doc_tools" logger is wired up once, the same way. INFO-level diagnostics
    # are gated behind DEV_MODE; otherwise only warnings surface.
    dev_mode = os.environ.get("DEV_MODE", "").strip().lower() in ("1", "true", "yes", "on")
    app_logger = logging.getLogger("doc_tools")
    app_logger.setLevel(logging.INFO if dev_mode else logging.WARNING)
    app_logger.propagate = False
    if not app_logger.handlers:
        # Log to stdout, not stderr: the CLI subprocesses surface stderr as the
        # user-facing failure message, so diagnostic logs must stay out of it.
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        app_logger.addHandler(handler)
