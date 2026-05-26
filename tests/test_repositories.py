import pytest

from src import repositories
from src.repositories import (
    GlossaryRepository, OrderCollisionError, PromptRepository,
    WorkflowRepository,
)


@pytest.fixture
def stub_lemma(monkeypatch):
    # Avoid loading spaCy in tests. The repository imports `lemma` at module
    # load time, so we patch the binding in src.repositories itself.
    monkeypatch.setattr(
        repositories, "lemma",
        lambda term, lang, category=None: term.lower(),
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
        assert repo.list_versions("foo")  # versions still recoverable
    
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
        # New version after deletion picks up where the prior sequence left off.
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
        # Build a contiguous chain at 100, 101, 102 (all below pivot -> cascade up).
        repo.add_step(wf.id, 100, "prompt", prompt_name="p1")
        repo.add_step(wf.id, 101, "prompt", prompt_name="p2")
        repo.add_step(wf.id, 102, "prompt", prompt_name="p3")
        # Insert at 100 -> chain shifts to 101, 102, 103.
        repo.add_step(wf.id, 100, "prompt", prompt_name="p_new")
        orders = sorted(s.order_index for s in repo.steps(wf.id))
        assert orders == [100, 101, 102, 103]
        names_by_order = {s.order_index: s.prompt_name for s in repo.steps(wf.id)}
        assert names_by_order[100] == "p_new"
        assert names_by_order[103] == "p3"
    
    def test_cascade_down_above_pivot(self):
        repo = WorkflowRepository(":memory:")
        wf = repo.create("foo", "Foo")
        # Above pivot -> cascade down.
        repo.add_step(wf.id, 9000, "prompt", prompt_name="a")
        repo.add_step(wf.id, 9001, "prompt", prompt_name="b")
        repo.add_step(wf.id, 9001, "prompt", prompt_name="new")
        names_by_order = {s.order_index: s.prompt_name for s in repo.steps(wf.id)}
        # Inserting at 9001 above pivot cascades the existing chain down.
        # Chain at insert time is [9001] only (9000 is not contiguous DOWN of 9001).
        # Wait — cascade direction is -1 here, so we walk 9001, 9000, ...
        # both 9001 and 9000 are occupied non-locked. Both shift to 9000, 8999.
        assert names_by_order[9001] == "new"
        assert names_by_order[9000] == "b"
        assert names_by_order[8999] == "a"
    
    def test_cascade_does_not_disturb_distant_locked(self):
        # A locked row sufficiently far from the insert point isn't reached
        # by the cascade and so doesn't block it.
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
        # Direct insert into the locked slot must fail.
        with pytest.raises(OrderCollisionError):
            repo.add_step(wf.id, 9999, "prompt", prompt_name="x")
    
    def test_cascade_blocked_by_locked_neighbor(self):
        # Cascade direction at target>=5000 is DOWN. A locked row immediately
        # below an unlocked occupant blocks the displacement.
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
        # Move 'a' to 200, displacing 'b'.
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
        # Manually create the OLD shape, then open via PromptRepository and
        # verify migration ran.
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
        # Old (step='translation', name='default') becomes name='translation_default'.
        active = repo.active("translation_default")
        assert active is not None
        assert active.body == "tx body"
        assert repo.active("target_only_default").body == "tg body"


class TestGlossaryRepository:
    def test_add_computes_both_lemmas(self, stub_lemma):
        repo = GlossaryRepository(":memory:")
        repo.add("species", "Lobsters", "Homards")
        entries = repo.entries()
        assert len(entries) == 1
        assert entries[0].en_term == "Lobsters"
        assert entries[0].en_lemma == "lobsters"
        assert entries[0].fr_term == "Homards"
        assert entries[0].fr_lemma == "homards"
    
    def test_lookup_lemma_by_en(self, stub_lemma):
        repo = GlossaryRepository(":memory:")
        repo.add("species", "Lobster", "Homard")
        repo.add("species", "Crab", "Crabe")
        found = repo.lookup_lemma("lobster", "en")
        assert len(found) == 1
        assert found[0].fr_term == "Homard"
    
    def test_lookup_lemma_by_fr(self, stub_lemma):
        repo = GlossaryRepository(":memory:")
        repo.add("species", "Lobster", "Homard")
        repo.add("species", "Crab", "Crabe")
        found = repo.lookup_lemma("crabe", "fr")
        assert len(found) == 1
        assert found[0].en_term == "Crab"
    
    def test_lookup_lemma_rejects_unknown_lang(self, stub_lemma):
        repo = GlossaryRepository(":memory:")
        with pytest.raises(ValueError):
            repo.lookup_lemma("anything", "es")
    
    def test_entries_filters_by_category(self, stub_lemma):
        repo = GlossaryRepository(":memory:")
        repo.add("species", "Lobster", "Homard")
        repo.add("place", "Lobster Cove", "Anse aux Homards")
        only_place = repo.entries(categories=["place"])
        assert len(only_place) == 1
        assert only_place[0].en_term == "Lobster Cove"
    
    def test_scientific_name_round_trips(self, stub_lemma):
        repo = GlossaryRepository(":memory:")
        repo.add("species", "Lobster", "Homard",
                 scientific_name="Homarus americanus")
        entries = repo.entries()
        assert entries[0].scientific_name == "Homarus americanus"
    
    def test_acronym_category_skips_lemma_lowercasing(self, monkeypatch):
        seen = []
        
        def fake_lemma(term, lang, category=None):
            seen.append((term, lang, category))
            return term
        
        monkeypatch.setattr(repositories, "lemma", fake_lemma)
        repo = GlossaryRepository(":memory:")
        repo.add("acronym", "AAR", "RAA")
        assert ("AAR", "en", "acronym") in seen
        assert ("RAA", "fr", "acronym") in seen
        entry = repo.entries()[0]
        assert entry.en_lemma == "AAR"
        assert entry.fr_lemma == "RAA"
    
    def test_import_rows_bulk_inserts(self, stub_lemma):
        repo = GlossaryRepository(":memory:")
        count = repo.import_rows([
            {"category": "technical", "en_term": "X", "fr_term": "Y"},
            {"category": "technical", "en_term": "A", "fr_term": "B",
             "context": "ctx"},
        ])
        assert count == 2
        assert repo.count() == 2
    
    def test_wipe_clears_table(self, stub_lemma):
        repo = GlossaryRepository(":memory:")
        repo.add("technical", "X", "Y")
        repo.wipe()
        assert repo.count() == 0
    
    def test_search_filters_query_and_category(self, stub_lemma):
        repo = GlossaryRepository(":memory:")
        repo.add("technical", "Lobster", "Homard")
        repo.add("species", "Lobster bisque", "Bisque de homard")
        repo.add("place", "Mount Turbulent", "Mont Turbulent")
        results = repo.search(query="lobster")
        assert len(results) == 2
        results = repo.search(query="lobster", categories=["species"])
        assert len(results) == 1
        assert results[0].en_term == "Lobster bisque"
    
    def test_update_recomputes_lemmas(self, stub_lemma):
        repo = GlossaryRepository(":memory:")
        repo.add("technical", "Lobster", "Homard")
        entry = repo.entries()[0]
        repo.update(entry.id, en_term="Crab", fr_term="Crabe")
        refreshed = repo.entries()[0]
        assert refreshed.en_term == "Crab"
        assert refreshed.en_lemma == "crab"
        assert refreshed.fr_term == "Crabe"
        assert refreshed.fr_lemma == "crabe"
    
    def test_recompute_lemmas_refreshes_both_columns(self, monkeypatch):
        monkeypatch.setattr(
            repositories, "lemma", lambda term, lang, category=None: "stale",
        )
        repo = GlossaryRepository(":memory:")
        repo.add("technical", "Lobster", "Homard")
        repo.add("technical", "Crab", "Crabe")
        
        monkeypatch.setattr(
            repositories, "lemma",
            lambda term, lang, category=None: f"{lang}:{term.lower()}",
        )
        updated = repo.recompute_lemmas()
        assert updated == 2
        entries = sorted(repo.entries(), key=lambda e: e.en_term)
        assert entries[0].en_lemma == "en:crab"
        assert entries[0].fr_lemma == "fr:crabe"
        assert entries[1].en_lemma == "en:lobster"
        assert entries[1].fr_lemma == "fr:homard"
