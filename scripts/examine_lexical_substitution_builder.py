import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.lexical import build_substitution_block, find_hits
from src.nlp import detect_language
from src.proofreader import read_docx_paragraphs, read_docx_table_cell_texts

DB_PATH = ROOT / "data" / "document_tools.db"

# Point this at any .docx to scan. Edit the path to try other files.
# DOCUMENT_PATH = ROOT / "data" / "BACKUP" / "examples" / "SAR-AS2024-055 GLF English.docx"
# DOCUMENT_PATH = ROOT / "data" / "BACKUP" / "fsar_docs" / "1301_en.docx"
DOCUMENT_PATH = ROOT / "tests" / "fixtures" / "test_table_replacements_en.docx"


def main():
    if not DOCUMENT_PATH.exists():
        sys.exit(f"file not found: {DOCUMENT_PATH}")
    
    doc_bytes = DOCUMENT_PATH.read_bytes()
    paragraphs = read_docx_paragraphs(doc_bytes)
    table_cell_texts = read_docx_table_cell_texts(doc_bytes)
    text = "\n".join(paragraphs + table_cell_texts)
    lang = detect_language(text)
    
    print(f"file:       {DOCUMENT_PATH}")
    print(f"paragraphs: {len(paragraphs)}")
    print(f"table cells:{len(table_cell_texts)}")
    print(f"chars:      {len(text)}")
    print(f"language:   {lang}")
    print()
    
    if lang is None:
        sys.exit("language not detected; aborting scan")
    
    scan_start = time.perf_counter()
    hits = find_hits(paragraphs, lang, str(DB_PATH), table_cell_texts=table_cell_texts)
    scan_elapsed = time.perf_counter() - scan_start
    print(f"hits:    {len(hits)}")
    print(f"elapsed: {scan_elapsed:.2f}s")
    print()
    
    for hit in hits:
        extras = []
        if hit.alternate:
            extras.append(f"alternate={hit.alternate!r}")
        if hit.french_to_avoid:
            extras.append(f"avoid={hit.french_to_avoid!r}")
        if hit.scientific_name:
            extras.append(f"sci={hit.scientific_name!r}")
        if hit.guidance_type:
            extras.append(f"guidance={hit.guidance_type!r}")
        suffix = ("  " + " ".join(extras)) if extras else ""
        print(f"  [{hit.category:<14}] {hit.source_term!r} -> {hit.target_term!r}{suffix}")
    
    print()
    print("=" * 70)
    print(build_substitution_block(hits, lang))


if __name__ == "__main__":
    main()
