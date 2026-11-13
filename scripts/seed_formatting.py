import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.formatting.definitions import DefinitionError, seed_bundle

DB_PATH = ROOT / "data" / "document_tools.db"
SEED_DIR = ROOT / "data" / "format_seeds"


# Safe to run again: an item whose shipped original hasn't changed is left
# alone, and a changed original never replaces what a maintainer published.
def main():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    for seed_path in sorted(SEED_DIR.glob("*.json")):
        bundle = json.loads(seed_path.read_text(encoding="utf-8"))
        added = seed_bundle(str(DB_PATH), bundle)
        if not added:
            print(f"{seed_path.name}: nothing new")
        for kind, slug, version in added:
            print(f"{seed_path.name}: seeded {kind} {slug} v{version}")


if __name__ == "__main__":
    try:
        main()
    except DefinitionError as error:
        for problem in error.problems:
            print(problem, file=sys.stderr)
        sys.exit(1)
