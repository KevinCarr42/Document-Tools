import subprocess
import sys
import time
from pathlib import Path

# Runs the staff app and the author app together, each its own Streamlit
# server on a fixed port, so the staff app's link to the author app
# (AUTHOR_APP_URL, default http://localhost:8502) always works. Both use the
# same database, so settings saved in the staff app apply to authors too.
#   uv run python scripts/run_apps.py
# Ctrl+C stops both; if either stops on its own, the other is stopped too.

ROOT = Path(__file__).resolve().parent.parent

APPS = [
    ["streamlit_app.py", "--server.port", "8501"],
    ["author_app.py", "--server.port", "8502", "--server.maxUploadSize", "200"],
]


def main():
    processes = []
    for app in APPS:
        processes.append(subprocess.Popen([sys.executable, "-m", "streamlit", "run"] + app, cwd=ROOT))

    try:
        while all(process.poll() is None for process in processes):
            time.sleep(1)
    except KeyboardInterrupt:
        pass

    for process in processes:
        if process.poll() is None:
            process.terminate()
    for process in processes:
        process.wait()


if __name__ == "__main__":
    main()
