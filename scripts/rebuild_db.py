import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(SCRIPTS_DIR))

import seed_prompts
import import_lexical_constraints

DB_PATH = ROOT / "data" / "document_tools.db"


def main():
    print("\n--- rebuilding database ... ---")
    
    if DB_PATH.exists():
        DB_PATH.unlink()
        print(f"\ndropped {DB_PATH}")
    else:
        print(f"\nno existing db at {DB_PATH} — building fresh")
    
    print("\n--- seed_prompts ---")
    seed_prompts.main()
    
    print("\n--- import_lexical_constraints ---")
    import_lexical_constraints.main()
    
    print("\nrebuild complete")


if __name__ == "__main__":
    main()
