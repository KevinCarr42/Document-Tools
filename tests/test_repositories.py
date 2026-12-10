import pytest

from src.repositories import (
    AcronymRepository, AppSettingRepository, OrderCollisionError, PlaceNameRepository,
    PromptRepository, RunRepository, SpeciesNameRepository, TableVariableRepository,
    TechnicalTermRepository, WorkflowRepository,
)


class TestPromptRepository:
    def test_save_version_then_active_round_trips_body(self):
        repo = PromptRepository(":memory:")
        repo.save_version("translation_default", "body-v1", author="alice")
        active = repo.active("translation_default")
        assert active.body == "body-v1"
        assert active.version == 1
        assert active.author == "alice"
    
    def test_repeated_save_version_increments(self):
        repo = PromptRepository(":memory:")
        repo.save_version("translation_default", "v1", author="alice")
        repo.save_version("translation_default", "v2", author="bob")
        active = repo.active("translation_default")
        assert active.version == 2
        assert active.body == "v2"
    
    def test_active_returns_none_when_name_unknown(self):
        repo = PromptRepository(":memory:")
        assert repo.active("nope") is None
    
    def test_list_versions_is_descending(self):
        repo = PromptRepository(":memory:")
        repo.save_version("style_csas", "v1", author="alice")
        repo.save_version("style_csas", "v2", author="bob")
        repo.save_version("style_csas", "v3", author="carol")
        versions = [p.version for p in repo.list_versions("style_csas")]
        assert versions == [3, 2, 1]
    
    def test_soft_delete_hides_from_active(self):
        repo = PromptRepository(":memory:")
        repo.save_version("foo", "body", author="alice")
        repo.soft_delete("foo")
        assert repo.active("foo") is None
        assert repo.list_versions("foo")
    
    def test_restore_brings_back_active(self):
        repo = PromptRepository(":memory:")
        repo.save_version("foo", "body", author="alice")
        repo.soft_delete("foo")
        repo.restore("foo")
        assert repo.active("foo").body == "body"
    
    def test_save_after_delete_keeps_version_monotonic(self):
        repo = PromptRepository(":memory:")
        repo.save_version("foo", "v1", author="a")
        repo.save_version("foo", "v2", author="b")
        repo.soft_delete("foo")
        v = repo.save_version("foo", "v3", author="c")
        assert v == 3
    
    def test_list_active_names_shows_only_undeleted(self):
        repo = PromptRepository(":memory:")
        repo.save_version("a", "x", author="a")
        repo.save_version("a", "y", author="a")
        repo.save_version("b", "z", author="a")
        repo.soft_delete("b")
        names = repo.list_active_names()
        assert names == [("a", 2)]


class TestPromptCategory:
    def test_new_prompt_defaults_to_proofread(self):
        repo = PromptRepository(":memory:")
        repo.save_version("p1", "body", author="a")
        assert repo.active("p1").category == "proofread"
    
    def test_explicit_category_is_stored(self):
        repo = PromptRepository(":memory:")
        repo.save_version("s1", "body", author="a", category="summary")
        assert repo.active("s1").category == "summary"
    
    def test_new_version_inherits_existing_category(self):
        # An edit (save without category) must not reclassify the prompt.
        repo = PromptRepository(":memory:")
        repo.save_version("s1", "v1", author="a", category="summary")
        version = repo.save_version("s1", "v2", author="a")
        assert version == 2
        assert repo.active("s1").category == "summary"
        assert repo.active("s1").body == "v2"
    
    def test_list_active_names_filters_by_category(self):
        repo = PromptRepository(":memory:")
        repo.save_version("s1", "b", author="a", category="summary")
        repo.save_version("p1", "b", author="a")
        assert repo.list_active_names("summary") == [("s1", 1)]
        assert ("p1", 1) in repo.list_active_names("proofread")
        assert ("s1", 1) not in repo.list_active_names("proofread")
    
    def test_list_active_names_without_category_returns_all(self):
        repo = PromptRepository(":memory:")
        repo.save_version("s1", "b", author="a", category="summary")
        repo.save_version("p1", "b", author="a")
        assert dict(repo.list_active_names()) == {"s1": 1, "p1": 1}


class TestWorkflowRepository:
    def test_create_and_get(self):
        repo = WorkflowRepository(":memory:")
        repo.create("foo", "Foo Workflow", description="desc", requires_source=True)
        wf = repo.get("foo")
        assert wf.name == "Foo Workflow"
        assert wf.description == "desc"
        assert wf.requires_source == 1
        assert wf.locked == 0
    
    def test_list_active_excludes_deleted(self):
        repo = WorkflowRepository(":memory:")
        wf_a = repo.create("a", "A")
        repo.create("b", "B")
        repo.soft_delete(wf_a.id)
        slugs = [w.slug for w in repo.list_active()]
        assert slugs == ["b"]
    
    def test_new_workflow_defaults_to_staff_proofreading(self):
        repo = WorkflowRepository(":memory:")
        wf = repo.create("foo", "Foo")
        assert (wf.task, wf.audience, wf.publication_type, wf.sort_order) == (
            "proofread", "staff", None, 100,
        )

    def test_list_active_separates_tasks_and_orders_by_sort_order(self):
        repo = WorkflowRepository(":memory:")
        repo.create("proof", "Proof")
        repo.create("b_format", "A second", task="format", sort_order=20)
        repo.create("a_format", "Z first", task="format", audience="author", sort_order=10)
        assert [w.slug for w in repo.list_active()] == ["proof"]
        assert [w.slug for w in repo.list_active(task="format")] == ["a_format", "b_format"]

    def test_reorder_numbers_workflows_in_the_order_given(self):
        repo = WorkflowRepository(":memory:")
        repo.create("first", "First", task="format", sort_order=10)
        repo.create("second", "Second", task="format", sort_order=10)
        repo.create("third", "Third", task="format", sort_order=30)
        repo.reorder(["third", "first", "second"])
        assert [(w.slug, w.sort_order) for w in repo.list_active(task="format")] == [
            ("third", 10), ("first", 20), ("second", 30),
        ]

    def test_locked_workflow_refuses_delete(self):
        repo = WorkflowRepository(":memory:")
        wf = repo.create("locked", "L", locked=True)
        with pytest.raises(ValueError):
            repo.soft_delete(wf.id)
    
    def test_update_changes_fields(self):
        repo = WorkflowRepository(":memory:")
        wf = repo.create("foo", "Foo")
        repo.update(wf.id, name="Foo Renamed", requires_source=True)
        refreshed = repo.get_by_id(wf.id)
        assert refreshed.name == "Foo Renamed"
        assert refreshed.requires_source == 1
    
    def test_add_step_and_list(self):
        repo = WorkflowRepository(":memory:")
        wf = repo.create("foo", "Foo")
        repo.add_step(wf.id, 100, "prompt", prompt_name="p1")
        repo.add_step(wf.id, 9999, "lexical", locked_order=True)
        steps = repo.steps(wf.id)
        assert [s.order_index for s in steps] == [100, 9999]
        assert steps[0].prompt_name == "p1"
        assert steps[1].locked_order == 1
    
    def test_add_step_rejects_unknown_kind(self):
        repo = WorkflowRepository(":memory:")
        wf = repo.create("foo", "Foo")
        with pytest.raises(ValueError):
            repo.add_step(wf.id, 100, "nonsense")
    
    def test_add_prompt_step_requires_prompt_name(self):
        repo = WorkflowRepository(":memory:")
        wf = repo.create("foo", "Foo")
        with pytest.raises(ValueError):
            repo.add_step(wf.id, 100, "prompt", prompt_name=None)
    
    def test_add_step_rejects_out_of_range_order(self):
        repo = WorkflowRepository(":memory:")
        wf = repo.create("foo", "Foo")
        with pytest.raises(ValueError):
            repo.add_step(wf.id, 0, "prompt", prompt_name="p1")
        with pytest.raises(ValueError):
            repo.add_step(wf.id, 10000, "prompt", prompt_name="p1")
    
    def test_cascade_up_displaces_unlocked_chain(self):
        repo = WorkflowRepository(":memory:")
        wf = repo.create("foo", "Foo")
        repo.add_step(wf.id, 100, "prompt", prompt_name="p1")
        repo.add_step(wf.id, 101, "prompt", prompt_name="p2")
        repo.add_step(wf.id, 102, "prompt", prompt_name="p3")
        repo.add_step(wf.id, 100, "prompt", prompt_name="p_new")
        orders = sorted(s.order_index for s in repo.steps(wf.id))
        assert orders == [100, 101, 102, 103]
        names_by_order = {s.order_index: s.prompt_name for s in repo.steps(wf.id)}
        assert names_by_order[100] == "p_new"
        assert names_by_order[103] == "p3"
    
    def test_cascade_down_above_pivot(self):
        repo = WorkflowRepository(":memory:")
        wf = repo.create("foo", "Foo")
        repo.add_step(wf.id, 9000, "prompt", prompt_name="a")
        repo.add_step(wf.id, 9001, "prompt", prompt_name="b")
        repo.add_step(wf.id, 9001, "prompt", prompt_name="new")
        names_by_order = {s.order_index: s.prompt_name for s in repo.steps(wf.id)}
        assert names_by_order[9001] == "new"
        assert names_by_order[9000] == "b"
        assert names_by_order[8999] == "a"
    
    def test_cascade_does_not_disturb_distant_locked(self):
        repo = WorkflowRepository(":memory:")
        wf = repo.create("foo", "Foo")
        repo.add_step(wf.id, 9999, "lexical", locked_order=True)
        repo.add_step(wf.id, 9998, "prompt", prompt_name="a")
        repo.add_step(wf.id, 9998, "prompt", prompt_name="new")
        names_by_order = {s.order_index: s.prompt_name for s in repo.steps(wf.id)}
        assert names_by_order[9998] == "new"
        assert names_by_order[9997] == "a"
    
    def test_cascade_into_locked_raises(self):
        repo = WorkflowRepository(":memory:")
        wf = repo.create("foo", "Foo")
        repo.add_step(wf.id, 9999, "lexical", locked_order=True)
        with pytest.raises(OrderCollisionError):
            repo.add_step(wf.id, 9999, "prompt", prompt_name="x")
    
    def test_cascade_blocked_by_locked_neighbor(self):
        repo = WorkflowRepository(":memory:")
        wf = repo.create("foo", "Foo")
        repo.add_step(wf.id, 9000, "prompt", prompt_name="a")
        repo.add_step(wf.id, 8999, "lexical", locked_order=True)
        with pytest.raises(OrderCollisionError):
            repo.add_step(wf.id, 9000, "prompt", prompt_name="new")
    
    def test_update_step_reordering_uses_cascade(self):
        repo = WorkflowRepository(":memory:")
        wf = repo.create("foo", "Foo")
        repo.add_step(wf.id, 100, "prompt", prompt_name="a")
        repo.add_step(wf.id, 200, "prompt", prompt_name="b")
        a_step = [s for s in repo.steps(wf.id) if s.prompt_name == "a"][0]
        repo.update_step(a_step.id, order_index=200)
        orders = sorted(s.order_index for s in repo.steps(wf.id))
        assert orders == [200, 201]
    
    def test_update_step_cannot_change_order_when_locked(self):
        repo = WorkflowRepository(":memory:")
        wf = repo.create("foo", "Foo")
        repo.add_step(wf.id, 9999, "lexical", locked_order=True)
        step = repo.steps(wf.id)[0]
        with pytest.raises(ValueError):
            repo.update_step(step.id, order_index=500)
    
    def test_swap_steps_trades_their_places(self):
        repo = WorkflowRepository(":memory:")
        wf = repo.create("foo", "Foo")
        repo.add_step(wf.id, 1, "prompt", prompt_name="a")
        repo.add_step(wf.id, 100, "prompt", prompt_name="b")
        first, second = repo.steps(wf.id)
        repo.swap_steps(first.id, second.id)
        assert [(s.prompt_name, s.order_index) for s in repo.steps(wf.id)] == [("b", 1), ("a", 100)]

    def test_names_using_prompt_skips_deleted_workflows(self):
        repo = WorkflowRepository(":memory:")
        first = repo.create("first", "First")
        second = repo.create("second", "Second")
        gone = repo.create("gone", "Gone")
        for workflow in (first, second, gone):
            repo.add_step(workflow.id, 1, "prompt", prompt_name="shared")
        repo.add_step(first.id, 2, "prompt", prompt_name="shared")
        repo.soft_delete(gone.id)
        assert repo.names_using_prompt("shared") == ["First", "Second"]
        assert repo.names_using_prompt("unused") == []

    def test_swap_steps_refuses_a_locked_step(self):
        repo = WorkflowRepository(":memory:")
        wf = repo.create("foo", "Foo")
        repo.add_step(wf.id, 100, "prompt", prompt_name="a")
        repo.add_step(wf.id, 9999, "lexical", locked_order=True)
        first, last = repo.steps(wf.id)
        with pytest.raises(ValueError):
            repo.swap_steps(first.id, last.id)

    def test_delete_step(self):
        repo = WorkflowRepository(":memory:")
        wf = repo.create("foo", "Foo")
        repo.add_step(wf.id, 100, "prompt", prompt_name="a")
        step = repo.steps(wf.id)[0]
        repo.delete_step(step.id)
        assert repo.steps(wf.id) == []
    
    def test_used_orders_reports_locked_flag(self):
        repo = WorkflowRepository(":memory:")
        wf = repo.create("foo", "Foo")
        repo.add_step(wf.id, 100, "prompt", prompt_name="a")
        repo.add_step(wf.id, 9999, "lexical", locked_order=True)
        used = repo.used_orders(wf.id)
        assert used == [(100, False), (9999, True)]


class TestMigration:
    def test_v1_prompts_table_migrates_to_v2_shape(self, tmp_path):
        import sqlite3
        db = tmp_path / "legacy.db"
        conn = sqlite3.connect(str(db))
        conn.executescript("""
                           CREATE TABLE prompts (
                               id INTEGER PRIMARY KEY AUTOINCREMENT,
                               step TEXT NOT NULL,
                               name TEXT NOT NULL,
                               version INTEGER NOT NULL,
                               body TEXT NOT NULL,
                               author TEXT,
                               created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                               UNIQUE (step, name, version)
                           );
                           INSERT INTO
                               prompts (step, name, version, body, author)
                           VALUES
                               ('translation', 'default', 1, 'tx body', 'seed'),
                               ('target_only', 'default', 1, 'tg body', 'seed');
                           """)
        conn.commit()
        conn.close()
        
        repo = PromptRepository(str(db))
        active = repo.active("translation_default")
        assert active is not None
        assert active.body == "tx body"
        assert repo.active("target_only_default").body == "tg body"
    
    def test_old_glossary_table_is_dropped(self, tmp_path):
        import sqlite3
        db = tmp_path / "legacy.db"
        conn = sqlite3.connect(str(db))
        conn.executescript("""
                           CREATE TABLE glossary (
                               id INTEGER PRIMARY KEY AUTOINCREMENT,
                               category TEXT NOT NULL,
                               en_term TEXT NOT NULL,
                               en_lemma TEXT NOT NULL,
                               fr_term TEXT NOT NULL,
                               fr_lemma TEXT NOT NULL
                           );
                           INSERT INTO
                               glossary (category, en_term, en_lemma, fr_term, fr_lemma)
                           VALUES ('species', 'Lobster', 'lobster', 'Homard', 'homard');
                           """)
        conn.commit()
        conn.close()
        
        # Opening any repository triggers _migrate, which drops the old table.
        AcronymRepository(str(db))
        conn = sqlite3.connect(str(db))
        cols = [
            row[1] for row in conn.execute("PRAGMA table_info(glossary)").fetchall()
        ]
        assert cols == []  # table no longer exists


    def test_v6_workflows_table_gains_formatting_columns(self, tmp_path):
        import sqlite3
        db = tmp_path / "legacy.db"
        conn = sqlite3.connect(str(db))
        conn.executescript("""
                           CREATE TABLE workflows (
                               id INTEGER PRIMARY KEY AUTOINCREMENT,
                               slug TEXT NOT NULL UNIQUE,
                               name TEXT NOT NULL,
                               description TEXT,
                               requires_source INTEGER NOT NULL DEFAULT 0,
                               locked INTEGER NOT NULL DEFAULT 0,
                               deleted_at TIMESTAMP,
                               created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                           );
                           INSERT INTO
                               workflows (slug, name, requires_source, locked)
                           VALUES ('translation', 'Translation review', 1, 1);
                           """)
        conn.commit()
        conn.close()

        repo = WorkflowRepository(str(db))
        wf = repo.get("translation")
        assert (wf.task, wf.audience, wf.sort_order) == ("proofread", "staff", 100)
        assert [w.slug for w in repo.list_active()] == ["translation"]
        repo.create("secondary_author", "Author checklist", task="format", audience="author")
        assert [w.slug for w in repo.list_active(task="format")] == ["secondary_author"]

    def test_file_database_uses_write_ahead_logging(self, tmp_path):
        repo = WorkflowRepository(str(tmp_path / "wal.db"))
        assert repo._conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert repo._conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000


class TestAppSettingRepository:
    def test_missing_key_uses_default(self):
        repo = AppSettingRepository(":memory:")
        assert repo.get("max_document_mb") == "10"
        assert repo.get("unknown") is None

    def test_set_then_get_and_overwrite(self):
        repo = AppSettingRepository(":memory:")
        repo.set("max_document_mb", 25)
        assert repo.get("max_document_mb") == "25"
        repo.set("max_document_mb", 15)
        assert repo.get("max_document_mb") == "15"


class TestAcronymRepository:
    def test_add_and_entries(self):
        repo = AcronymRepository(":memory:")
        repo.add("AAR", "RAA", detail_en="As-Anti-Reflection",
                 detail_fr="Anti-Reflet", comments="example")
        entries = repo.entries()
        assert len(entries) == 1
        assert entries[0].en_term == "AAR"
        assert entries[0].fr_term == "RAA"
        assert entries[0].detail_en == "As-Anti-Reflection"
        assert entries[0].detail_fr == "Anti-Reflet"
    
    def test_update_replaces_all_fields(self):
        repo = AcronymRepository(":memory:")
        rid = repo.add("AAR", "RAA", detail_en="orig")
        repo.update(rid, en_term="AAR", fr_term="RAA",
                    detail_en="new", detail_fr=None, comments=None)
        e = repo.entries()[0]
        assert e.detail_en == "new"
        assert e.detail_fr is None
    
    def test_delete_removes_row(self):
        repo = AcronymRepository(":memory:")
        rid = repo.add("AAR", "RAA")
        repo.delete(rid)
        assert repo.count() == 0
    
    def test_wipe_clears_table(self):
        repo = AcronymRepository(":memory:")
        repo.add("AAR", "RAA")
        repo.add("BBR", "RBB")
        repo.wipe()
        assert repo.count() == 0
    
    def test_search_matches_substring_in_either_lang(self):
        repo = AcronymRepository(":memory:")
        repo.add("AAR", "RAA", detail_en="One")
        repo.add("BBR", "RBB", detail_en="Two")
        found = repo.search(query="AA")
        assert len(found) == 1
        assert found[0].en_term == "AAR"
        found = repo.search(query="RB")
        assert len(found) == 1
        assert found[0].fr_term == "RBB"


class TestPerCategoryRepoFieldRoundTrip:
    # One quick test per non-acronym repo to verify the table-specific
    # columns are persisted and returned correctly. Common behaviour is
    # already exercised by TestAcronymRepository via the shared base class.
    
    def test_technical_term_round_trip(self, tmp_path):
        db = str(tmp_path / "t.db")
        repo = TechnicalTermRepository(db)
        repo.add("abiotic", "abiotique",
                 alternate="abiotique (alt)", french_to_avoid="non-biotique",
                 context="ecology", comments="note")
        e = repo.entries()[0]
        assert e.alternate == "abiotique (alt)"
        assert e.french_to_avoid == "non-biotique"
        assert e.context == "ecology"
        assert e.comments == "note"
    
    def test_place_name_round_trip(self, tmp_path):
        db = str(tmp_path / "t.db")
        repo = PlaceNameRepository(db)
        repo.add("Mount Turbulent", "Mont Turbulent",
                 guidance_type="kept in English",
                 link="https://example.com")
        e = repo.entries()[0]
        assert e.guidance_type == "kept in English"
        assert e.link == "https://example.com"
    
    def test_species_name_round_trip(self, tmp_path):
        db = str(tmp_path / "t.db")
        repo = SpeciesNameRepository(db)
        repo.add("Lobster", "Homard", scientific_name="Homarus americanus",
                 french_to_avoid="langouste")
        e = repo.entries()[0]
        assert e.scientific_name == "Homarus americanus"
        assert e.french_to_avoid == "langouste"
    
    def test_table_variable_round_trip(self, tmp_path):
        db = str(tmp_path / "t.db")
        repo = TableVariableRepository(db)
        repo.add(r"\textit{pHOS}_{\text{local}}", r"\textit{pGÉF}_{\text{local}}",
                 count=90)
        e = repo.entries()[0]
        assert e.en_term == r"\textit{pHOS}_{\text{local}}"
        assert e.fr_term == r"\textit{pGÉF}_{\text{local}}"
        assert e.count == 90
        assert e.comments is None


def _run_totals(cost_cad, models=("gpt-6.1-terra-low",)):
    return {"calls": 3, "models": list(models), "input_tokens": 100, "cached_input_tokens": 0,
            "output_tokens": 50, "cost_cad": cost_cad}


class TestRunRepository:
    def test_total_is_zero_when_empty(self):
        total = RunRepository(":memory:").total()
        assert (total.runs, total.users, total.cost_cad) == (0, 0, 0)

    def test_spend_by_task_groups_and_counts_distinct_users(self, tmp_path):
        repo = RunRepository(str(tmp_path / "t.db"))
        repo.record("proofread", "fast", "user-a", "ok", _run_totals(0.25))
        repo.record("proofread", "high", "user-b", "ok", _run_totals(0.50))
        repo.record("summary", "high", "user-a", "ok", _run_totals(0.10))
        by_task = {row.label: row for row in repo.spend_by_task()}
        assert by_task["proofread"].runs == 2
        assert by_task["proofread"].users == 2
        assert by_task["proofread"].cost_cad == pytest.approx(0.75)
        assert by_task["summary"].cost_cad == pytest.approx(0.10)
        assert repo.total().users == 2

    def test_spend_by_month_uses_created_month(self, tmp_path):
        repo = RunRepository(str(tmp_path / "t.db"))
        repo.record("summary", None, None, "ok", _run_totals(0.10))
        repo._conn.execute("UPDATE runs SET created_at = '2026-10-15 12:00:00'")
        repo.record("summary", None, None, "ok", _run_totals(0.20))
        months = repo.spend_by_month()
        assert months[-1].label == "2026-10"
        assert months[-1].cost_cad == pytest.approx(0.10)
        assert len(months) == 2

    def test_models_are_stored_comma_separated(self, tmp_path):
        repo = RunRepository(str(tmp_path / "t.db"))
        repo.record("proofread", None, None, "ok", _run_totals(0.1, models=("a", "b")))
        [models] = repo._conn.execute("SELECT models FROM runs").fetchone()
        assert models == "a,b"

    def test_refinements_lists_only_runs_with_an_instruction_newest_first(self, tmp_path):
        repo = RunRepository(str(tmp_path / "t.db"))
        repo.record("proofread", "fast", None, "ok", _run_totals(0.25))
        repo.record("refine", "high", None, "ok", _run_totals(0.02), instruction="first")
        repo.record("refine", None, None, "ok", _run_totals(0.05), instruction="second")
        refinements = repo.refinements()
        assert [refinement.instruction for refinement in refinements] == ["second", "first"]
        assert refinements[0].cost_cad == pytest.approx(0.05)

    def test_migration_adds_the_instruction_column(self, tmp_path):
        import sqlite3
        db_path = tmp_path / "old.db"
        conn = sqlite3.connect(db_path)
        conn.execute(
            "CREATE TABLE runs (id INTEGER PRIMARY KEY AUTOINCREMENT, task TEXT NOT NULL, "
            "model_mode TEXT, models TEXT NOT NULL, status TEXT NOT NULL, calls INTEGER NOT NULL, "
            "input_tokens INTEGER NOT NULL, cached_input_tokens INTEGER NOT NULL, "
            "output_tokens INTEGER NOT NULL, cost_cad REAL NOT NULL, usage_id TEXT, "
            "created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        conn.commit()
        conn.close()
        repo = RunRepository(str(db_path))
        repo.record("refine", None, None, "ok", _run_totals(0.01), instruction="kept")
        assert repo.refinements()[0].instruction == "kept"
