import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.proofreader import SYSTEM_PROMPT_TRANSLATION, SYSTEM_PROMPT_TARGET_ONLY
from src.repositories import PromptRepository


DB_PATH = ROOT / "data" / "document_tools.db"

SEED = [
    ("translation", "default", SYSTEM_PROMPT_TRANSLATION),
    ("target_only", "default", SYSTEM_PROMPT_TARGET_ONLY),
]


def main():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    repo = PromptRepository(str(DB_PATH))
    for step, name, body in SEED:
        existing = repo.active(step, name)
        if existing is not None:
            print(f"skip {step}/{name} (version {existing.version} already present)")
            continue
        version = repo.save_version(step, name, body, author="seed")
        print(f"seeded {step}/{name} v{version}")


if __name__ == "__main__":
    main()
