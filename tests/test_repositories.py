import pytest

from src import repositories
from src.repositories import GlossaryRepository, PromptRepository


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
        repo.save_version("translation", "default", "body-v1", author="alice")
        active = repo.active("translation", "default")
        assert active.body == "body-v1"
        assert active.version == 1
        assert active.author == "alice"
    
    def test_repeated_save_version_increments(self):
        repo = PromptRepository(":memory:")
        repo.save_version("translation", "default", "v1", author="alice")
        repo.save_version("translation", "default", "v2", author="bob")
        active = repo.active("translation", "default")
        assert active.version == 2
        assert active.body == "v2"
    
    def test_active_returns_none_when_step_unknown(self):
        repo = PromptRepository(":memory:")
        assert repo.active("nope") is None
    
    def test_list_versions_is_descending(self):
        repo = PromptRepository(":memory:")
        repo.save_version("style", "csas", "v1", author="alice")
        repo.save_version("style", "csas", "v2", author="bob")
        repo.save_version("style", "csas", "v3", author="carol")
        versions = [p.version for p in repo.list_versions("style", "csas")]
        assert versions == [3, 2, 1]
    
    def test_versions_are_scoped_per_step_name(self):
        repo = PromptRepository(":memory:")
        repo.save_version("translation", "default", "tx-v1", author="a")
        repo.save_version("style", "default", "st-v1", author="a")
        repo.save_version("style", "default", "st-v2", author="a")
        assert repo.active("translation", "default").version == 1
        assert repo.active("style", "default").version == 2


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
