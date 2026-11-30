import argparse
import csv
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
from openpyxl import load_workbook

from src.repositories import (
    AcronymRepository, PlaceNameRepository,
    SpeciesNameRepository, TableVariableRepository, TechnicalTermRepository,
)

load_dotenv(override=True)

DB_PATH = Path(os.getenv("DOCUMENT_TOOLS_DB") or ROOT / "data" / "document_tools.db")
DATA_DIR = ROOT / "data" / "lexical_constraints"
XLSX_PATH = DATA_DIR / "Draft CSAS Translation Lexicon.xlsx"
TABLE_TRANSLATIONS_PATH = DATA_DIR / "table_translations.json"
PLACE_NAMES_CSV_PATH = DATA_DIR / "vw_Place_Names_Noms_Lieux_APCA_V2_FGP.csv"


def _normalize_header(value):
    if value is None:
        return ""
    return " ".join(str(value).split())


def _clean_cell(value):
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _iter_sheet_rows(sheet):
    iter_rows = sheet.iter_rows(values_only=True)
    header_row = next(iter_rows, None)
    if header_row is None:
        return None, iter([])
    header_index = {
        _normalize_header(name): i for i, name in enumerate(header_row)
    }
    return header_index, iter_rows


def _cell(raw_row, header_index, header_name):
    idx = header_index.get(header_name)
    if idx is None:
        return None
    return _clean_cell(raw_row[idx])


def _build_technical_rows(sheet):
    header_index, rows = _iter_sheet_rows(sheet)
    if header_index is None:
        return []
    output = []
    rejected = 0
    for raw_row in rows:
        en = _cell(raw_row, header_index, "Term (E)")
        fr = _cell(raw_row, header_index, "Term (F)")
        if not en or not fr:
            rejected += 1
            continue
        output.append({
            "en_term": en,
            "fr_term": fr,
            "alternate": _cell(raw_row, header_index, "Alternate (F)"),
            "french_to_avoid": _cell(raw_row, header_index, "French to avoid"),
            "context": _cell(raw_row, header_index, "Context"),
            "comments": _cell(raw_row, header_index, "Comments"),
        })
    return output, rejected


def _build_xlsx_place_rows(sheet):
    header_index, rows = _iter_sheet_rows(sheet)
    if header_index is None:
        return [], 0
    output = []
    rejected = 0
    for raw_row in rows:
        en = _cell(raw_row, header_index, "Term (E)")
        fr = _cell(raw_row, header_index, "Term (F)")
        if not en or not fr:
            rejected += 1
            continue
        output.append({
            "en_term": en,
            "fr_term": fr,
            "french_to_avoid": _cell(raw_row, header_index, "French to Avoid"),
            "context": _cell(raw_row, header_index, "Context"),
            "guidance_type": _cell(raw_row, header_index, "Type of guidance"),
            "link": _cell(raw_row, header_index, "Link"),
            "comments": None,
        })
    return output, rejected


def _build_species_rows(sheet):
    header_index, rows = _iter_sheet_rows(sheet)
    if header_index is None:
        return [], 0
    output = []
    rejected = 0
    for raw_row in rows:
        en = _cell(raw_row, header_index, "Species Name (E)")
        fr = _cell(raw_row, header_index, "Species Name (F)")
        if not en or not fr:
            rejected += 1
            continue
        output.append({
            "en_term": en,
            "fr_term": fr,
            "scientific_name": _cell(raw_row, header_index, "Scientific Name"),
            "french_to_avoid": _cell(raw_row, header_index, "French to Avoid"),
            "comments": None,
        })
    return output, rejected


def _build_acronym_rows(sheet):
    header_index, rows = _iter_sheet_rows(sheet)
    if header_index is None:
        return [], 0
    output = []
    rejected = 0
    for raw_row in rows:
        en = _cell(raw_row, header_index, "Acronym/ Abbreviation (E)")
        fr = _cell(raw_row, header_index, "Acronym/ Abbreviation (F)")
        if not en or not fr:
            rejected += 1
            continue
        output.append({
            "en_term": en,
            "fr_term": fr,
            "detail_en": _cell(raw_row, header_index, "Full Name/ Meaning (E)"),
            "detail_fr": _cell(raw_row, header_index, "Full Name/ Meaning (F)"),
            "comments": _cell(raw_row, header_index, "Comments"),
        })
    return output, rejected


# Maps the XLSX sheet name to the builder that turns it into row dicts.
_SHEET_BUILDERS = {
    "Technical Terms": _build_technical_rows,
    "Place Names": _build_xlsx_place_rows,
    "Species Names": _build_species_rows,
    "Aconyms & Abbreviations": _build_acronym_rows,
}


def _build_xlsx():
    wb = load_workbook(XLSX_PATH, read_only=True, data_only=True)
    out = {
        "technical": [],
        "place": [],
        "species": [],
        "acronym": [],
    }
    rejected = []
    sheet_to_category = {
        "Technical Terms": "technical",
        "Place Names": "place",
        "Species Names": "species",
        "Aconyms & Abbreviations": "acronym",
    }
    for sheet in wb.worksheets:
        builder = _SHEET_BUILDERS.get(sheet.title)
        if builder is None:
            print(f"warning: unknown sheet '{sheet.title}' — skipping")
            continue
        rows, rejected_count = builder(sheet)
        out[sheet_to_category[sheet.title]].extend(rows)
        if rejected_count:
            rejected.append((sheet.title, rejected_count))
    return out, rejected


def _build_place_names_csv_rows():
    # Gazetteer rows often repeat the same place. Most repeats agree on the
    # French form, but a handful disagree (e.g. "Rocky Mountains" → "Rocky
    # Monts" once vs. "Montagnes Rocheuses" four times). Tally each (en, fr)
    # pair and keep the highest-count fr per en; ties broken by first
    # occurrence, matching the table-variable dedupe policy.
    counts = {}
    order = {}
    seq = 0
    with PLACE_NAMES_CSV_PATH.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for entry in reader:
            en = _clean_cell(entry.get("Name_e"))
            fr = _clean_cell(entry.get("Nom_f"))
            # Skip identical EN/FR pairs — no translation guidance to add.
            if not en or not fr or en == fr:
                continue
            key = (en, fr)
            counts[key] = counts.get(key, 0) + 1
            if key not in order:
                order[key] = seq
                seq += 1
    best = {}
    for (en, fr), count in counts.items():
        prev = best.get(en)
        if prev is None or count > prev[0] or (count == prev[0] and order[(en, fr)] < prev[1]):
            best[en] = (count, order[(en, fr)], fr)
    rows = [{"en_term": en, "fr_term": fr} for en, (_, _, fr) in best.items()]
    return rows


def _merge_place_rows(xlsx_rows, csv_rows):
    # XLSX Place Names entries carry rich guidance (kept-in-English notes,
    # links, french_to_avoid). The CSV is the bulk gazetteer (~2400 rows).
    # On case-insensitive en_term collision, the XLSX row wins.
    xlsx_keys = {row["en_term"].lower() for row in xlsx_rows}
    return [row for row in csv_rows if row["en_term"].lower() not in xlsx_keys]


# --- House formatting -> LaTeX --------------------------------------------
# The scraped table_translations.json uses the proof-of-concept scraper's
# house notation (see AI/Pipeline .../word_formatting.py parse_formatted_string):
#   /x/   italic        _{...} / _x   subscript      ^{...} / ^x   superscript
# We convert it once, at import, to KaTeX-renderable LaTeX and store that as
# the canonical term. Bold/underline/colour were never encoded in the string.

_SYMBOL_MAP = {
    "Δ": r"\Delta", "Γ": r"\Gamma", "Ω": r"\Omega", "Σ": r"\Sigma",
    "α": r"\alpha", "β": r"\beta", "γ": r"\gamma", "δ": r"\delta",
    "ε": r"\epsilon", "θ": r"\theta", "λ": r"\lambda", "μ": r"\mu",
    "π": r"\pi", "ρ": r"\rho", "σ": r"\sigma", "τ": r"\tau",
    "φ": r"\phi", "χ": r"\chi", "ψ": r"\psi", "ω": r"\omega",
    # Latin-letter gamma look-alikes that show up in the source data.
    "ɣ": r"\gamma", "Ɣ": r"\Gamma",
    "±": r"\pm", "×": r"\times", "÷": r"\div",
    "≤": r"\leq", "≥": r"\geq", "≠": r"\neq", "≈": r"\approx",
    "°": r"^{\circ}",
    # Unicode sub/superscript digits the scraper sometimes left as raw glyphs
    # (e.g. T₀ instead of T_{0}); KaTeX can't render the bare characters.
    "₀": r"_{0}", "₁": r"_{1}", "₂": r"_{2}", "₃": r"_{3}", "₄": r"_{4}",
    "₅": r"_{5}", "₆": r"_{6}", "₇": r"_{7}", "₈": r"_{8}", "₉": r"_{9}",
    "⁰": r"^{0}", "¹": r"^{1}", "²": r"^{2}", "³": r"^{3}", "⁴": r"^{4}",
    "⁵": r"^{5}", "⁶": r"^{6}", "⁷": r"^{7}", "⁸": r"^{8}", "⁹": r"^{9}",
}

_OPERAND_DELIMITERS = set("/_^{} ")


def _read_operand(s, i):
    # Operand after a `_`/`^`: a balanced `{...}` group or one bare token.
    if i < len(s) and s[i] == "{":
        depth = 1
        j = i + 1
        while j < len(s) and depth > 0:
            if s[j] == "{":
                depth += 1
            elif s[j] == "}":
                depth -= 1
            j += 1
        return s[i + 1:j - 1], j
    j = i
    while j < len(s) and s[j] not in _OPERAND_DELIMITERS:
        j += 1
    return s[i:j], j


_TEXT_ESCAPES = (("{", r"\{"), ("}", r"\}"), ("$", r"\$"),
                 ("%", r"\%"), ("#", r"\#"), ("&", r"\&"))


def _escape_text(chunk):
    for char, escaped in _TEXT_ESCAPES:
        chunk = chunk.replace(char, escaped)
    return chunk


def _text_to_latex(segment, italic):
    out = []
    word = []
    
    def flush_word():
        if not word:
            return
        chunk = "".join(word)
        word.clear()
        # Alphabetic chunks need \text/\textit (accent-safe, upright acronyms);
        # digit/punctuation-only chunks render fine bare in math mode.
        has_alpha = any(ch.isalpha() for ch in chunk)
        chunk = _escape_text(chunk)
        if has_alpha:
            out.append((r"\textit{" if italic else r"\text{") + chunk + "}")
        else:
            out.append(chunk)
    
    for ch in segment:
        if ch in _SYMBOL_MAP:
            flush_word()
            out.append(_SYMBOL_MAP[ch])
        else:
            word.append(ch)
    flush_word()
    return "".join(out)


def _render_house(s, italic):
    out = []
    text = []
    
    def flush_text():
        if text:
            out.append(_text_to_latex("".join(text), italic))
            text.clear()
    
    i = 0
    n = len(s)
    while i < n:
        c = s[i]
        if c in ("_", "^"):
            flush_text()
            inner, i = _read_operand(s, i + 1)
            out.append(c + "{" + _render_house(inner, italic) + "}")
        elif c == "/":
            j = i + 1
            if j < n and s[j] == "{":
                inner, end = _read_operand(s, j)
                flush_text()
                out.append(_render_house(inner, True))
                i = end
                continue
            # Read the bare token after the slash. It's an italic group only if
            # a closing `/` immediately follows it; otherwise the slash is a
            # literal character (n/a, Nég./mod.). Reading locally — rather than
            # searching ahead — keeps slashes from pairing across `{...}` groups.
            k = j
            while k < n and s[k] not in _OPERAND_DELIMITERS:
                k += 1
            if k < n and s[k] == "/":
                flush_text()
                out.append(_render_house(s[j:k], True))
                i = k + 1
            else:
                text.append(c)
                i = j
        else:
            text.append(c)
            i += 1
    flush_text()
    return "".join(out)


def house_to_latex(s):
    return _render_house(s, False)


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
            "en_term": house_to_latex(entry["en"]),
            "fr_term": house_to_latex(entry["fr"]),
            "count": entry.get("count"),
            "comments": None,
        })
    return rows


def main(if_empty=False):
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    acronyms = AcronymRepository(str(DB_PATH))
    technical = TechnicalTermRepository(str(DB_PATH))
    places = PlaceNameRepository(str(DB_PATH))
    species = SpeciesNameRepository(str(DB_PATH))
    table_vars = TableVariableRepository(str(DB_PATH))

    # A container start loads a new database only, so glossary edits made in
    # Settings are never replaced by the source files.
    if if_empty and any(repo.count() for repo in (acronyms, technical, places, species, table_vars)):
        print(f"glossary already loaded at {DB_PATH}; nothing imported")
        return

    for repo in (acronyms, technical, places, species, table_vars):
        repo.wipe()
    print(f"wiped per-category tables at {DB_PATH}")
    
    xlsx_data, rejected = _build_xlsx()
    
    csv_places = _build_place_names_csv_rows()
    csv_kept = _merge_place_rows(xlsx_data["place"], csv_places)
    all_places = xlsx_data["place"] + csv_kept
    
    table_var_rows = _build_table_variable_rows()
    
    acronyms.import_rows(xlsx_data["acronym"])
    technical.import_rows(xlsx_data["technical"])
    places.import_rows(all_places)
    species.import_rows(xlsx_data["species"])
    table_vars.import_rows(table_var_rows)
    
    print(f"  acronym:        {acronyms.count()} rows")
    print(f"  technical:      {technical.count()} rows")
    print(f"  place:          {places.count()} rows "
          f"({len(xlsx_data['place'])} xlsx + {len(csv_kept)} csv)")
    print(f"  species:        {species.count()} rows")
    print(f"  table_variable: {table_vars.count()} rows "
          f"(deduped to highest count per en term)")
    
    if rejected:
        print("\nrejected rows by sheet (empty en/fr term):")
        for sheet_name, count in rejected:
            print(f"  [{sheet_name}] {count}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--if-empty", action="store_true", help="import only when the glossary tables are empty")
    main(if_empty=parser.parse_args().if_empty)
