import json
import sqlite3

import pytest

from scripts import freeze_run_manifest
from scripts.freeze_run_manifest import (
    MANIFEST_NAME,
    archive_previous,
    build_manifest,
    check_manifest,
    copy_database,
    glossary_summary,
)
from src.repositories import AcronymRepository, PromptRepository

CLEAN_GIT = {"commit": "a" * 40, "branch": "master", "clean": True}


@pytest.fixture
def frozen(seeded_db, tmp_path, monkeypatch):
    # A frozen copy of the seeded test DB plus its manifest, with git pinned to
    # CLEAN_GIT so the check only reacts to what each test changes.
    monkeypatch.setattr(freeze_run_manifest, "git_state", lambda: dict(CLEAN_GIT))
    AcronymRepository(seeded_db).add("DFO", "MPO")
    eval_dir = tmp_path / "eval"
    eval_dir.mkdir()
    frozen_db = eval_dir / "document_tools_frozen.db"
    copy_database(seeded_db, frozen_db)
    manifest = build_manifest("step1", frozen_db, seeded_db, CLEAN_GIT)
    (eval_dir / MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    return frozen_db, manifest


class TestBuildManifest:
    def test_records_workflow_prompt_versions(self, frozen):
        _, manifest = frozen
        translation = next(w for w in manifest["workflows"] if w["slug"] == "translation")
        assert [(step["kind"], step["prompt_name"], step["prompt_version"]) for step in translation["steps"]] == [
            ("prompt", "translation_default", 1), ("lexical", "lexical_default", 1),
        ]

    def test_records_full_prompt_text(self, frozen, seeded_db):
        _, manifest = frozen
        bodies = {prompt["name"]: prompt["body"] for prompt in manifest["prompts"]}
        assert bodies["lexical_default"] == PromptRepository(seeded_db).active("lexical_default").body

    def test_records_glossary_counts(self, frozen):
        _, manifest = frozen
        assert manifest["glossary"]["acronyms"]["rows"] == 1


class TestGlossarySummary:
    def test_hash_ignores_ids_and_insert_order(self, tmp_path):
        first = tmp_path / "first.db"
        second = tmp_path / "second.db"
        AcronymRepository(str(first)).add("DFO", "MPO")
        AcronymRepository(str(first)).add("CSAS", "SCAS")
        AcronymRepository(str(second)).add("CSAS", "SCAS")
        AcronymRepository(str(second)).add("DFO", "MPO")
        assert glossary_summary(first) == glossary_summary(second)

    def test_hash_changes_with_content(self, tmp_path):
        first = tmp_path / "first.db"
        second = tmp_path / "second.db"
        AcronymRepository(str(first)).add("DFO", "MPO")
        AcronymRepository(str(second)).add("DFO", "MPO-X")
        assert glossary_summary(first)["acronyms"] != glossary_summary(second)["acronyms"]


class TestCheckManifest:
    def test_matching_freeze_passes(self, frozen):
        frozen_db, _ = frozen
        assert check_manifest(frozen_db) == []

    def test_missing_manifest_fails(self, tmp_path):
        db = tmp_path / "loose.db"
        AcronymRepository(str(db)).add("DFO", "MPO")
        assert "no run_manifest.json" in check_manifest(db)[0]

    def test_edited_database_fails(self, frozen):
        frozen_db, _ = frozen
        connection = sqlite3.connect(frozen_db)
        connection.execute("UPDATE acronyms SET fr_term = 'XYZ'")
        connection.commit()
        connection.close()
        assert any("no longer matches" in problem for problem in check_manifest(frozen_db))

    def test_different_commit_fails(self, frozen, monkeypatch):
        frozen_db, _ = frozen
        moved = dict(CLEAN_GIT, commit="b" * 40)
        monkeypatch.setattr(freeze_run_manifest, "git_state", lambda: moved)
        assert any("commit" in problem for problem in check_manifest(frozen_db))

    def test_dirty_tree_fails(self, frozen, monkeypatch):
        frozen_db, _ = frozen
        monkeypatch.setattr(freeze_run_manifest, "git_state", lambda: dict(CLEAN_GIT, clean=False))
        assert "working tree has uncommitted changes" in check_manifest(frozen_db)

    def test_pipeline_reads_do_not_break_the_freeze(self, frozen):
        # Opening the frozen DB through the repositories runs the in-place
        # migrations; they must not rewrite the file or every run would fail.
        frozen_db, _ = frozen
        PromptRepository(str(frozen_db)).active("translation_default")
        AcronymRepository(str(frozen_db)).entries()
        assert check_manifest(frozen_db) == []


class TestArchivePrevious:
    def test_nothing_to_archive(self, tmp_path):
        assert archive_previous(tmp_path) is None

    def test_moves_previous_freeze_under_its_label(self, frozen):
        frozen_db, _ = frozen
        eval_dir = frozen_db.parent
        archive_dir = archive_previous(eval_dir)
        assert archive_dir.name.startswith("step1_")
        assert (archive_dir / MANIFEST_NAME).exists()
        assert (archive_dir / frozen_db.name).exists()
        assert not frozen_db.exists()
