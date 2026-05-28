import csv
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import import_lexical_constraints as importer
from src.repositories import (
    PlaceNameRepository, TableVariableRepository,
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
    assert by_source == {r"\text{x}": r"\text{z}", r"\text{alpha}": r"\text{aleph}"}


def test_table_variable_dedupe_ties_keep_first(monkeypatch, tmp_path):
    fixture = tmp_path / "table_translations.json"
    fixture.write_text(json.dumps([
        {"en": "x", "fr": "first", "count": 5},
        {"en": "x", "fr": "second", "count": 5},
    ]), encoding="utf-8")
    monkeypatch.setattr(importer, "TABLE_TRANSLATIONS_PATH", fixture)
    rows = importer._build_table_variable_rows()
    assert rows[0]["fr_term"] == r"\text{first}"


def test_table_variable_converts_to_latex(monkeypatch, tmp_path):
    fixture = tmp_path / "table_translations.json"
    fixture.write_text(json.dumps([
        {"en": "/pHOS/_{local}", "fr": "/pGÉF/_{local}", "count": 90},
    ]), encoding="utf-8")
    monkeypatch.setattr(importer, "TABLE_TRANSLATIONS_PATH", fixture)
    rows = importer._build_table_variable_rows()
    assert rows[0]["en_term"] == r"\textit{pHOS}_{\text{local}}"
    assert rows[0]["fr_term"] == r"\textit{pGÉF}_{\text{local}}"
    assert rows[0]["count"] == 90
    assert rows[0]["comments"] is None


@pytest.mark.parametrize("house, latex", [
    ("/pHOS/_{local}", r"\textit{pHOS}_{\text{local}}"),
    ("/pGÉF/_{local}", r"\textit{pGÉF}_{\text{local}}"),
    ("n/a", r"\text{n/a}"),
    ("ΔAIC", r"\Delta\text{AIC}"),
    ("NA^{±}", r"\text{NA}^{\pm}"),
    ("Country/entity^{a}", r"\text{Country/entity}^{\text{a}}"),
    ("ρ/F/", r"\rho\textit{F}"),
    ("IC_Inférieur", r"\text{IC}_{\text{Inférieur}}"),
    ("γ^{2}", r"\gamma^{2}"),
])
def test_house_to_latex(house, latex):
    assert importer.house_to_latex(house) == latex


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


def test_place_names_csv_dedupes_exact_duplicates(monkeypatch, tmp_path):
    fixture = tmp_path / "places.csv"
    with fixture.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["Name_e", "Nom_f"])
        writer.writeheader()
        for _ in range(5):
            writer.writerow({"Name_e": "Mount Turbulent", "Nom_f": "Mont Turbulent"})
    monkeypatch.setattr(importer, "PLACE_NAMES_CSV_PATH", fixture)
    rows = importer._build_place_names_csv_rows()
    assert len(rows) == 1
    assert rows[0]["fr_term"] == "Mont Turbulent"


def test_place_names_csv_ambiguous_picks_most_common(monkeypatch, tmp_path):
    fixture = tmp_path / "places.csv"
    with fixture.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["Name_e", "Nom_f"])
        writer.writeheader()
        writer.writerow({"Name_e": "Rocky Mountains", "Nom_f": "Rocky Monts"})
        writer.writerow({"Name_e": "Rocky Mountains", "Nom_f": "Montagnes Rocheuses"})
        writer.writerow({"Name_e": "Rocky Mountains", "Nom_f": "Montagnes Rocheuses"})
        writer.writerow({"Name_e": "Rocky Mountains", "Nom_f": "Montagnes Rocheuses"})
        writer.writerow({"Name_e": "Rocky Mountains", "Nom_f": "Montagnes Rocheuses"})
    monkeypatch.setattr(importer, "PLACE_NAMES_CSV_PATH", fixture)
    rows = importer._build_place_names_csv_rows()
    assert len(rows) == 1
    assert rows[0]["fr_term"] == "Montagnes Rocheuses"


def test_place_names_csv_ambiguous_ties_keep_first(monkeypatch, tmp_path):
    fixture = tmp_path / "places.csv"
    with fixture.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["Name_e", "Nom_f"])
        writer.writeheader()
        writer.writerow({"Name_e": "Downstream Jetty", "Nom_f": "Jetée aval"})
        writer.writerow({"Name_e": "Downstream Jetty", "Nom_f": "Jetée Aval"})
    monkeypatch.setattr(importer, "PLACE_NAMES_CSV_PATH", fixture)
    rows = importer._build_place_names_csv_rows()
    assert len(rows) == 1
    assert rows[0]["fr_term"] == "Jetée aval"


def test_merge_place_rows_xlsx_wins():
    xlsx = [
        {"en_term": "Hopedale Saddle", "fr_term": "Hopedale Saddle",
         "french_to_avoid": "ensellement Hopedale"},
    ]
    csv_rows = [
        {"en_term": "hopedale saddle", "fr_term": "Selle de Hopedale"},
        {"en_term": "Mount Turbulent", "fr_term": "Mont Turbulent"},
    ]
    merged = importer._merge_place_rows(xlsx, csv_rows)
    # CSV's "hopedale saddle" was dropped because the XLSX has it; Mount Turbulent stays.
    assert len(merged) == 1
    assert merged[0]["en_term"] == "Mount Turbulent"


def test_import_is_idempotent_on_repeat(monkeypatch, tmp_path):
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
    
    # Bypass the XLSX leg — that's tested against the real file separately.
    monkeypatch.setattr(
        importer, "_build_xlsx",
        lambda: ({"technical": [], "place": [], "species": [], "acronym": []}, []),
    )
    
    importer.main()
    place_count = PlaceNameRepository(str(db_path)).count()
    tv_count = TableVariableRepository(str(db_path)).count()
    
    importer.main()
    place_count_2 = PlaceNameRepository(str(db_path)).count()
    tv_count_2 = TableVariableRepository(str(db_path)).count()
    
    assert place_count == place_count_2 == 1
    assert tv_count == tv_count_2 == 2
