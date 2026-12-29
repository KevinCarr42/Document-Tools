from scripts.seed_prompts import SYSTEM_PROMPT_TARGET_ONLY, SYSTEM_PROMPT_TRANSLATION, _seed_prompt
from src.repositories import PromptRepository


def _repo(tmp_path):
    return PromptRepository(str(tmp_path / "t.db"))


def test_seeds_a_missing_prompt(tmp_path):
    repo = _repo(tmp_path)
    _seed_prompt(repo, "format_x", "BODY", "format")
    active = repo.active("format_x")
    assert (active.version, active.body, active.author, active.category) == (1, "BODY", "seed", "format")


def test_leaves_an_unchanged_prompt_alone(tmp_path):
    repo = _repo(tmp_path)
    _seed_prompt(repo, "format_x", "BODY", "format")
    _seed_prompt(repo, "format_x", "BODY", "format")
    assert repo.active("format_x").version == 1


def test_updates_a_prompt_still_on_the_seeded_version(tmp_path):
    repo = _repo(tmp_path)
    _seed_prompt(repo, "format_x", "OLD", "format")
    _seed_prompt(repo, "format_x", "NEW", "format")
    active = repo.active("format_x")
    assert (active.version, active.body, active.author) == (2, "NEW", "seed")


def test_keeps_a_prompt_someone_edited(tmp_path):
    repo = _repo(tmp_path)
    _seed_prompt(repo, "format_x", "OLD", "format")
    repo.save_version("format_x", "EDITED", author="maintainer")
    _seed_prompt(repo, "format_x", "NEW", "format")
    active = repo.active("format_x")
    assert (active.version, active.body) == (2, "EDITED")


def test_proofreading_prompts_say_which_language_the_reasons_are_in():
    for body in (SYSTEM_PROMPT_TRANSLATION, SYSTEM_PROMPT_TARGET_ONLY):
        assert "write every <brief reason> in that language" in body
