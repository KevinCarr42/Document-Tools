import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.seed_prompts import DB_PATH, SYSTEM_PROMPT_LEXICAL
from src.repositories import PromptRepository

# seed_prompts.main() skips any prompt that already exists, so an established DB
# never picks up an edited lexical_default. This installs the current
# SYSTEM_PROMPT_LEXICAL as a new version (the proofreader's lexical checklist
# step depends on the response format it specifies).
PROMPT_NAME = "lexical_default"


def bump(db_path=DB_PATH, body=SYSTEM_PROMPT_LEXICAL):
    repo = PromptRepository(str(db_path))
    current = repo.active(PROMPT_NAME)
    if current is not None and current.body == body:
        print(f"{PROMPT_NAME} already current (version {current.version}); nothing to do.")
        return current.version
    version = repo.save_version(PROMPT_NAME, body, author="bump_lexical_prompt")
    if current is None:
        print(f"installed {PROMPT_NAME} v{version}.")
    else:
        print(f"updated {PROMPT_NAME}: v{current.version} -> v{version}.")
    return version


def main():
    parser = argparse.ArgumentParser(
        description="Install the current lexical_default checklist prompt as a new "
                    "version (seed_prompts skips prompts that already exist)."
    )
    parser.add_argument(
        "--db", default=str(DB_PATH),
        help=f"Path to the document_tools SQLite DB (default: {DB_PATH}).",
    )
    args = parser.parse_args()
    bump(db_path=args.db)


if __name__ == "__main__":
    main()
