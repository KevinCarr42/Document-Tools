import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.proofreader import SYSTEM_PROMPT_TRANSLATION, SYSTEM_PROMPT_TARGET_ONLY
from src.repositories import PromptRepository, WorkflowRepository

DB_PATH = ROOT / "data" / "document_tools.db"

PROMPT_SEED = [
    ("translation_default", SYSTEM_PROMPT_TRANSLATION),
    ("target_only_default", SYSTEM_PROMPT_TARGET_ONLY),
]

# slug, display name, description, requires_source, prompt_name for the
# kind='prompt' step at the start of the pipeline.
WORKFLOW_SEED = [
    (
        "translation",
        "Translation review",
        "Proofreads a translation against its source document.",
        True,
        "translation_default",
    ),
    (
        "target_only",
        "Target-only review",
        "Proofreads a document without a source reference.",
        False,
        "target_only_default",
    ),
]


def main():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    prompt_repo = PromptRepository(str(DB_PATH))
    workflow_repo = WorkflowRepository(str(DB_PATH))
    
    for name, body in PROMPT_SEED:
        existing = prompt_repo.active(name)
        if existing is not None:
            print(f"skip prompt {name} (version {existing.version} already present)")
            continue
        version = prompt_repo.save_version(name, body, author="seed")
        print(f"seeded prompt {name} v{version}")
    
    for slug, name, description, requires_source, prompt_name in WORKFLOW_SEED:
        wf = workflow_repo.get(slug)
        if wf is None:
            wf = workflow_repo.create(
                slug, name, description=description,
                requires_source=requires_source, locked=True,
            )
            print(f"seeded workflow {slug}")
        else:
            print(f"skip workflow {slug} (already present)")
        
        existing_steps = workflow_repo.steps(wf.id)
        if existing_steps:
            print(f"  steps already present ({len(existing_steps)}), leaving as-is")
            continue
        workflow_repo.add_step(
            wf.id, order_index=100, step_kind="prompt", prompt_name=prompt_name,
        )
        workflow_repo.add_step(
            wf.id, order_index=9999, step_kind="lexical", locked_order=True,
        )
        print(f"  seeded steps: prompt@100={prompt_name}, lexical@9999")


if __name__ == "__main__":
    main()
