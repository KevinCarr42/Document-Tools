from scripts.bump_lexical_prompt import PROMPT_NAME, bump
from scripts.seed_prompts import SYSTEM_PROMPT_LEXICAL
from src.repositories import PromptRepository


def test_installs_prompt_when_absent(tmp_path):
    db = str(tmp_path / "t.db")
    version = bump(db_path=db)
    active = PromptRepository(db).active(PROMPT_NAME)
    assert active.body == SYSTEM_PROMPT_LEXICAL
    assert active.version == version


def test_updates_stale_prompt_to_new_body(tmp_path):
    db = str(tmp_path / "t.db")
    repo = PromptRepository(db)
    repo.save_version(PROMPT_NAME, "OLD CHECKLIST BODY", author="test")
    bump(db_path=db)
    active = repo.active(PROMPT_NAME)
    assert active.body == SYSTEM_PROMPT_LEXICAL
    assert active.version == 2


def test_is_a_noop_when_already_current(tmp_path):
    db = str(tmp_path / "t.db")
    first = bump(db_path=db)
    second = bump(db_path=db)
    assert first == second
    # No second version was written.
    assert PromptRepository(db).active(PROMPT_NAME).version == first
