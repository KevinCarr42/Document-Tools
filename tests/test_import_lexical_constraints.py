import csv
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import import_lexical_constraints as importer
from src import repositories
from src.repositories import GlossaryRepository


@pytest.fixture
def stub_lemma(monkeypatch):
    monkeypatch.setattr(
        repositories, "lemma",
        lambda term, lang, category=None: term.lower(),
    )


def test_table_variable_dedupe_keeps_highest_count(monkeypatch, tmp_path):
    fixture = tmp_path / "table_translations.json"
    fixture.write_text(json.dumps([
        {"en": "x", "fr": "y", "count": 3},
        {"en": "x", "fr": "z", "count": 7},
        {"en": "x", "fr": "w", "count": 1},
        {"en": "alpha", "fr": "aleph", "count": 12},
    ]), encoding="utf-8")
    monkeypatch.setattr(importer, "TABLE_TRANSLATIONS_PATH", fixture)
    rows = importer._build_table_variable_rows()
    by_source = {r["en_term"]: r["fr_term"] for r in rows}
    assert by_source == {"x": "z", "alpha": "aleph"}


def test_table_variable_dedupe_ties_keep_first(monkeypatch, tmp_path):
    fixture = tmp_path / "table_translations.json"
    fixture.write_text(json.dumps([
        {"en": "x", "fr": "first", "count": 5},
        {"en": "x", "fr": "second", "count": 5},
    ]), encoding="utf-8")
    monkeypatch.setattr(importer, "TABLE_TRANSLATIONS_PATH", fixture)
    rows = importer._build_table_variable_rows()
    assert rows[0]["fr_term"] == "first"


def test_table_variable_rows_marked_with_category(monkeypatch, tmp_path):
    fixture = tmp_path / "table_translations.json"
    fixture.write_text(json.dumps([
        {"en": "/pHOS/_{local}", "fr": "/pGÉF/_{local}", "count": 90},
    ]), encoding="utf-8")
    monkeypatch.setattr(importer, "TABLE_TRANSLATIONS_PATH", fixture)
    rows = importer._build_table_variable_rows()
    assert rows[0]["category"] == "table_variable"
    assert rows[0]["en_term"] == "/pHOS/_{local}"
    assert rows[0]["fr_term"] == "/pGÉF/_{local}"
    assert "count=90" in rows[0]["comments"]


def test_place_names_csv_skips_identical_pairs(monkeypatch, tmp_path):
    fixture = tmp_path / "places.csv"
    with fixture.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["Name_e", "Nom_f"])
        writer.writeheader()
        writer.writerow({"Name_e": "Mount Lorette", "Nom_f": "Mount Lorette"})
        writer.writerow({"Name_e": "Mount Turbulent", "Nom_f": "Mont Turbulent"})
        writer.writerow({"Name_e": "", "Nom_f": "Empty EN"})
        writer.writerow({"Name_e": "Empty FR", "Nom_f": ""})
    monkeypatch.setattr(importer, "PLACE_NAMES_CSV_PATH", fixture)
    rows = importer._build_place_names_csv_rows()
    assert len(rows) == 1
    assert rows[0]["en_term"] == "Mount Turbulent"
    assert rows[0]["fr_term"] == "Mont Turbulent"
    assert rows[0]["category"] == "place"


def test_merge_place_rows_xlsx_wins(monkeypatch):
    xlsx = [
        {"category": "place", "en_term": "Hopedale Saddle", "fr_term": "Hopedale Saddle",
         "french_to_avoid": "ensellement Hopedale"},
        {"category": "technical", "en_term": "abiotic", "fr_term": "abiotique"},
    ]
    csv_rows = [
        {"category": "place", "en_term": "hopedale saddle", "fr_term": "Selle de Hopedale"},
        {"category": "place", "en_term": "Mount Turbulent", "fr_term": "Mont Turbulent"},
    ]
    merged = importer._merge_place_rows(xlsx, csv_rows)
    # CSV's "hopedale saddle" was dropped because the XLSX has it; Mount Turbulent stays.
    assert len(merged) == 1
    assert merged[0]["en_term"] == "Mount Turbulent"


def test_import_is_idempotent_on_repeat(monkeypatch, tmp_path, stub_lemma):
    table_fixture = tmp_path / "table_translations.json"
    table_fixture.write_text(json.dumps([
        {"en": "x", "fr": "y", "count": 7},
        {"en": "alpha", "fr": "aleph", "count": 12},
    ]), encoding="utf-8")
    monkeypatch.setattr(importer, "TABLE_TRANSLATIONS_PATH", table_fixture)
    
    csv_fixture = tmp_path / "places.csv"
    with csv_fixture.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["Name_e", "Nom_f"])
        writer.writeheader()
        writer.writerow({"Name_e": "Mount Turbulent", "Nom_f": "Mont Turbulent"})
    monkeypatch.setattr(importer, "PLACE_NAMES_CSV_PATH", csv_fixture)
    
    db_path = tmp_path / "doc.db"
    monkeypatch.setattr(importer, "DB_PATH", db_path)
    
    # Bypass the XLSX leg — that's tested separately against the real file.
    monkeypatch.setattr(importer, "_build_xlsx_rows", lambda: ([], {}, []))
    
    importer.main()
    first = GlossaryRepository(str(db_path)).count()
    
    importer.main()
    second = GlossaryRepository(str(db_path)).count()
    
    assert first == second == 3
