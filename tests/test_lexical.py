import pytest

from src import lexical
from src.lexical import Hit, build_substitution_block, find_hits
from src.nlp import detect_language
from src.repositories import (
    AcronymRepository, PlaceNameRepository, SpeciesNameRepository,
    TableVariableRepository, TechnicalTermRepository,
)


# ---- detect_language ----

class TestDetectLanguage:
    def test_returns_fr_for_french_sample(self):
        text = (
            "Le poisson était délicieux. La pêche durable est essentielle "
            "à la santé écologique de nos côtes. Pêcheurs et écologistes "
            "doivent collaborer."
        )
        assert detect_language(text) == "fr"
    
    def test_returns_en_for_english_sample(self):
        text = (
            "The fish was delicious. Sustainable fishing is essential to "
            "the ecological health of our coasts. Fishers and ecologists "
            "must collaborate."
        )
        assert detect_language(text) == "en"
    
    def test_returns_none_for_empty_input(self):
        assert detect_language("") is None
        assert detect_language(None) is None
    
    def test_short_ascii_string_is_treated_as_english(self):
        assert detect_language("Hello.") == "en"


# ---- find_hits ----

@pytest.fixture
def stub_lemma(monkeypatch):
    # Avoid loading spaCy when constructing the glossary lemma index in
    # tests; downstream spaCy parsing of the source text still runs.
    monkeypatch.setattr(
        lexical, "compute_lemma",
        lambda term, lang, category=None: term.lower(),
    )


class TestFindHits:
    def test_returns_empty_for_empty_source(self, stub_lemma, tmp_path):
        db = str(tmp_path / "t.db")
        SpeciesNameRepository(db).add("Lobster", "Homard")
        assert find_hits([], "en", db) == []
        assert find_hits([""], "en", db) == []
    
    def test_returns_empty_when_unknown_source_lang(self, stub_lemma, tmp_path):
        db = str(tmp_path / "t.db")
        SpeciesNameRepository(db).add("Lobster", "Homard")
        assert find_hits(["Lobster here."], "es", db) == []
    
    def test_picks_up_single_token_lemma(self, stub_lemma, tmp_path):
        db = str(tmp_path / "t.db")
        SpeciesNameRepository(db).add("Lobster", "Homard",
                                      scientific_name="Homarus americanus")
        hits = find_hits(["There are lobsters in the harbour."], "en", db)
        assert len(hits) == 1
        assert hits[0].category == "species"
        assert hits[0].source_term == "Lobster"
        assert hits[0].target_term == "Homard"
        assert hits[0].scientific_name == "Homarus americanus"
    
    def test_picks_up_multi_token_match_and_suppresses_inner_single_token(
            self, stub_lemma, tmp_path):
        db = str(tmp_path / "t.db")
        SpeciesNameRepository(db).add("Lobster", "Homard")
        PlaceNameRepository(db).add("Lobster Cove", "Anse aux Homards",
                                    guidance_type="bilingual official name")
        hits = find_hits(["Visit Lobster Cove tomorrow."], "en", db)
        categories = sorted(h.category for h in hits)
        # The multi-token place hit fires; the single-token species "Lobster"
        # inside that span is suppressed.
        assert categories == ["place"]
        assert hits[0].target_term == "Anse aux Homards"
    
    def test_acronym_is_case_sensitive(self, stub_lemma, tmp_path):
        db = str(tmp_path / "t.db")
        AcronymRepository(db).add("DFO", "MPO",
                                  detail_en="Department of Fisheries and Oceans",
                                  detail_fr="Ministère des Pêches et des Océans")
        assert len(find_hits(["DFO operates the fleet."], "en", db)) == 1
        # Lowercase doesn't match — acronyms are exact-surface.
        assert find_hits(["dfo operates the fleet."], "en", db) == []
    
    def test_table_variable_matches_plain_cell_text(self, stub_lemma, tmp_path):
        db = str(tmp_path / "t.db")
        TableVariableRepository(db).add(
            r"\textit{pHOS}_{\text{local}}", r"\textit{pGÉF}_{\text{local}}",
        )
        # Word renders the stored LaTeX as the bare run text "pHOSlocal".
        hits = find_hits([""], "en", db, table_cell_texts=["pHOSlocal"])
        assert len(hits) == 1
        assert hits[0].source_term == r"\textit{pHOS}_{\text{local}}"
        assert hits[0].target_term == r"\textit{pGÉF}_{\text{local}}"
    
    def test_table_variable_matches_greek_glyph_cell_text(self, stub_lemma, tmp_path):
        db = str(tmp_path / "t.db")
        TableVariableRepository(db).add(r"\Delta\text{BIC}", r"\Delta\text{CIB}")
        hits = find_hits([""], "en", db, table_cell_texts=["ΔBIC"])
        assert len(hits) == 1
        assert hits[0].target_term == r"\Delta\text{CIB}"
    
    def test_table_variable_not_searched_in_body_text(self, stub_lemma, tmp_path):
        db = str(tmp_path / "t.db")
        TableVariableRepository(db).add(
            r"\textit{pHOS}_{\text{local}}", r"\textit{pGÉF}_{\text{local}}",
        )
        # The same surface in a body paragraph (no table cells) must not match.
        assert find_hits(["pHOSlocal appears here."], "en", db) == []
    
    def test_table_variable_requires_full_cell_match(self, stub_lemma, tmp_path):
        db = str(tmp_path / "t.db")
        TableVariableRepository(db).add(r"\textit{F}", r"\textit{P}")
        # "F" must not fire as a substring inside a longer cell value.
        assert find_hits([""], "en", db, table_cell_texts=["Flow F-test"]) == []
        hits = find_hits([""], "en", db, table_cell_texts=["F"])
        assert len(hits) == 1
    
    def test_table_variable_collision_yields_all_candidates(self, stub_lemma, tmp_path):
        db = str(tmp_path / "t.db")
        # Both stored forms collapse to the plain text "BMSY"; without the
        # formatting cues we can't tell them apart, so both are surfaced.
        TableVariableRepository(db).add(
            r"\textit{B}_{\textit{MSY}}", r"\textit{B}_{\textit{RMD}}",
        )
        TableVariableRepository(db).add(
            r"\textit{B}_{\text{MSY}}", r"\textit{B}_{\text{RMD}}",
        )
        hits = find_hits([""], "en", db, table_cell_texts=["BMSY"])
        assert len(hits) == 2
    
    def test_ner_guard_suppresses_species_inside_place_entity(
            self, stub_lemma, monkeypatch, tmp_path):
        # Fake spaCy: every token in the source carrying surface "Lobster"
        # gets ent_type_='GPE' so the NER guard fires.
        class FakeToken:
            def __init__(self, text, idx, lemma_, ent_type):
                self.text = text
                self.idx = idx
                self.lemma_ = lemma_
                self.ent_type_ = ent_type
        
        class FakeDoc(list):
            pass
        
        def fake_nlp_factory(lang):
            def _nlp(text):
                tokens = []
                cursor = 0
                for word in text.split():
                    start = text.index(word, cursor)
                    tokens.append(FakeToken(
                        text=word, idx=start, lemma_=word.lower(),
                        ent_type="GPE" if word.lower() == "lobster" else "",
                    ))
                    cursor = start + len(word)
                return FakeDoc(tokens)
            
            return _nlp
        
        monkeypatch.setattr(lexical, "_nlp", fake_nlp_factory)
        monkeypatch.setattr(lexical, "_spacy_available", lambda: True)
        
        db = str(tmp_path / "t.db")
        SpeciesNameRepository(db).add("Lobster", "Homard")
        hits = find_hits(["I visited Lobster yesterday."], "en", db)
        assert hits == []
    
    def test_french_source_picks_up_fr_term_and_returns_en_target(
            self, stub_lemma, tmp_path):
        db = str(tmp_path / "t.db")
        SpeciesNameRepository(db).add("Lobster", "Homard")
        hits = find_hits(["Le homard est délicieux."], "fr", db)
        assert len(hits) == 1
        assert hits[0].source_term == "Homard"
        assert hits[0].target_term == "Lobster"
    
    def test_duplicate_entry_yields_single_hit(self, stub_lemma, tmp_path):
        db = str(tmp_path / "t.db")
        SpeciesNameRepository(db).add("Lobster", "Homard")
        hits = find_hits(
            ["A lobster. Another lobster. Yet another lobster."], "en", db,
        )
        assert len(hits) == 1


# ---- build_substitution_block ----

class TestBuildSubstitutionBlock:
    def test_returns_empty_string_for_no_hits(self):
        assert build_substitution_block([], "en") == ""
    
    def test_renders_basic_substitution(self):
        hit = Hit(
            category="species", source_term="Lobster", target_term="Homard",
            alternate=None, french_to_avoid=None, scientific_name=None,
            detail_en=None, detail_fr=None, guidance_type=None,
        )
        block = build_substitution_block([hit], "en")
        assert "MANDATORY SUBSTITUTIONS" in block
        assert '"Lobster"' in block
        assert '"Homard"' in block
    
    def test_includes_french_to_avoid_only_when_target_is_fr(self):
        hit = Hit(
            category="technical", source_term="abiotic",
            target_term="abiotique", alternate="abiotique (variante)",
            french_to_avoid="non-biotique", scientific_name=None,
            detail_en=None, detail_fr=None, guidance_type=None,
        )
        block_to_fr = build_substitution_block([hit], "en")
        assert "avoid: non-biotique" in block_to_fr
        assert "acceptable variants: abiotique (variante)" in block_to_fr
        block_to_en = build_substitution_block([hit], "fr")
        assert "avoid:" not in block_to_en
        assert "acceptable variants:" not in block_to_en
    
    def test_includes_acronym_detail_for_target_language(self):
        hit = Hit(
            category="acronym", source_term="DFO", target_term="MPO",
            alternate=None, french_to_avoid=None, scientific_name=None,
            detail_en="Department of Fisheries and Oceans",
            detail_fr="Ministère des Pêches et des Océans",
            guidance_type=None,
        )
        block_to_fr = build_substitution_block([hit], "en")
        assert "means: Ministère des Pêches et des Océans" in block_to_fr
        block_to_en = build_substitution_block([hit], "fr")
        assert "means: Department of Fisheries and Oceans" in block_to_en
    
    def test_includes_place_guidance(self):
        hit = Hit(
            category="place", source_term="Mount Lorette",
            target_term="Mount Lorette",
            alternate=None, french_to_avoid=None, scientific_name=None,
            detail_en=None, detail_fr=None, guidance_type="kept in English",
        )
        block = build_substitution_block([hit], "en")
        assert "guidance: kept in English" in block
