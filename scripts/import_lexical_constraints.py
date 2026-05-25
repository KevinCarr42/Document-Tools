import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from openpyxl import load_workbook

from src.repositories import GlossaryRepository

DB_PATH = ROOT / "data" / "document_tools.db"
DATA_DIR = ROOT / "data" / "lexical_constraints"
XLSX_PATH = DATA_DIR / "CSAS Technical Terms Master doc.xlsx"
TABLE_TRANSLATIONS_PATH = DATA_DIR / "table_translations.json"
PLACE_NAMES_CSV_PATH = DATA_DIR / "vw_Place_Names_Noms_Lieux_APCA_V2_FGP.csv"

# Per-sheet column mapping. Keys are normalised header text (whitespace
# stripped, newlines collapsed). All XLSX sheets are EN -> FR.
SHEET_CONFIG = {
    "Technical Terms": {
        "category": "technical",
        "en_term": "Term (E)",
        "fr_term": "Term (F)",
        "alternate": "Alternate (F)",
        "french_to_avoid": "French to avoid",
        "context": "Context",
        "comments": "Comments",
    },
    "Place Names": {
        "category": "place",
        "en_term": "Term (E)",
        "fr_term": "Term (F)",
        "french_to_avoid": "French to Avoid",
        "context": "Context",
        "extra_into_comments": ["Type of guidance", "Link"],
    },
    "Species Names": {
        "category": "species",
        "en_term": "Species Name (E)",
        "fr_term": "Species Name (F)",
        "french_to_avoid": "French to Avoid",
        "scientific_name": "Scientific Name",
    },
    "Aconyms & Abbreviations": {
        "category": "acronym",
        "en_term": "Acronym/ Abbreviation (E)",
        "fr_term": "Acronym/ Abbreviation (F)",
        "comments": "Comments",
        "extra_into_context": ["Full Name/ Meaning (E)", "Full Name/ Meaning (F)"],
    },
}


def _normalize_header(value):
    if value is None:
        return ""
    return " ".join(str(value).split())


def _clean_cell(value):
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _build_xlsx_rows():
    wb = load_workbook(XLSX_PATH, read_only=True, data_only=True)
    rows = []
    rejected = []
    counts_by_category = {}
    for sheet in wb.worksheets:
        config = SHEET_CONFIG.get(sheet.title)
        if config is None:
            print(f"warning: unknown sheet '{sheet.title}' — skipping")
            continue
        iter_rows = sheet.iter_rows(values_only=True)
        header_row = next(iter_rows, None)
        if header_row is None:
            continue
        header_index = {
            _normalize_header(name): i for i, name in enumerate(header_row)
        }
        kept = 0
        for raw_row in iter_rows:
            row = _row_from_xlsx(raw_row, header_index, config)
            if row is None:
                rejected.append((sheet.title, raw_row))
                continue
            rows.append(row)
            kept += 1
        counts_by_category[config["category"]] = (
                counts_by_category.get(config["category"], 0) + kept
        )
    return rows, counts_by_category, rejected


_SIMPLE_FIELDS = (
    "alternate", "french_to_avoid", "scientific_name", "context", "comments",
)


def _row_from_xlsx(raw_row, header_index, config):
    en_idx = header_index.get(config["en_term"])
    fr_idx = header_index.get(config["fr_term"])
    en_term = _clean_cell(raw_row[en_idx]) if en_idx is not None else None
    fr_term = _clean_cell(raw_row[fr_idx]) if fr_idx is not None else None
    if not en_term or not fr_term:
        return None
    row = {
        "category": config["category"],
        "en_term": en_term,
        "fr_term": fr_term,
    }
    for field in _SIMPLE_FIELDS:
        header = config.get(field)
        if header is None:
            continue
        idx = header_index.get(header)
        if idx is None:
            continue
        row[field] = _clean_cell(raw_row[idx])
    extras = _collect_extras(
        raw_row, header_index, config.get("extra_into_context", []),
    )
    if extras:
        row["context"] = _merge_text(row.get("context"), extras)
    extras = _collect_extras(
        raw_row, header_index, config.get("extra_into_comments", []),
    )
    if extras:
        row["comments"] = _merge_text(row.get("comments"), extras)
    return row


def _collect_extras(raw_row, header_index, extra_headers):
    parts = []
    for header in extra_headers:
        idx = header_index.get(header)
        if idx is None:
            continue
        value = _clean_cell(raw_row[idx])
        if value:
            parts.append(f"{header}: {value}")
    return parts


def _merge_text(existing, parts):
    if existing:
        return existing + " | " + " | ".join(parts)
    return " | ".join(parts)


def _build_table_variable_rows():
    data = json.loads(TABLE_TRANSLATIONS_PATH.read_text(encoding="utf-8"))
    # Keep the highest-count translation per English term; ties broken by
    # first occurrence so the input file's row order is the tiebreaker.
    best = {}
    for entry in data:
        en = entry["en"]
        if en not in best or entry["count"] > best[en]["count"]:
            best[en] = entry
    rows = []
    for entry in best.values():
        if not entry.get("en") or not entry.get("fr"):
            continue
        rows.append({
            "category": "table_variable",
            "en_term": entry["en"],
            "fr_term": entry["fr"],
            "comments": f"count={entry.get('count', 0)}",
        })
    return rows


def _build_place_names_csv_rows():
    rows = []
    with PLACE_NAMES_CSV_PATH.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for entry in reader:
            en = _clean_cell(entry.get("Name_e"))
            fr = _clean_cell(entry.get("Nom_f"))
            # Skip identical EN/FR pairs — they don't need translation guidance.
            if not en or not fr or en == fr:
                continue
            rows.append({
                "category": "place",
                "en_term": en,
                "fr_term": fr,
            })
    return rows


def _merge_place_rows(xlsx_rows, csv_rows):
    # XLSX Place Names entries carry rich guidance ("kept in English", links,
    # french_to_avoid). The CSV is the bulk gazetteer (~2400 rows). On
    # case-insensitive en_term collision, the XLSX row wins.
    xlsx_keys = {row["en_term"].lower() for row in xlsx_rows if row["category"] == "place"}
    merged_csv = [row for row in csv_rows if row["en_term"].lower() not in xlsx_keys]
    return merged_csv


def main():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    repo = GlossaryRepository(str(DB_PATH))
    repo.wipe()
    print(f"wiped glossary table at {DB_PATH}")
    
    xlsx_rows, counts_by_category, rejected = _build_xlsx_rows()
    
    csv_rows = _build_place_names_csv_rows()
    csv_kept = _merge_place_rows(xlsx_rows, csv_rows)
    counts_by_category["place"] = counts_by_category.get("place", 0) + len(csv_kept)
    all_rows = xlsx_rows + csv_kept
    
    table_rows = _build_table_variable_rows()
    all_rows.extend(table_rows)
    
    repo.import_rows(all_rows)
    for category, count in sorted(counts_by_category.items()):
        print(f"  {category}: {count} rows")
    print(f"  table_variable: {len(table_rows)} rows (deduped to highest count per en term)")
    
    if rejected:
        print(f"\nrejected {len(rejected)} rows (empty source or target term):")
        for sheet_name, raw_row in rejected[:10]:
            print(f"  [{sheet_name}] {raw_row}")
        if len(rejected) > 10:
            print(f"  ... and {len(rejected) - 10} more")
    
    print(f"\ntotal rows in glossary: {repo.count()}")


if __name__ == "__main__":
    main()
