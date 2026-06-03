# Runs ONLY the citation-cleaning portion of the pipeline (no LLM proofreading,
# no glossary/acronym enforcement) so the citation changes can be inspected in
# isolation in MS Word. Hard-coded paths are intentional and temporary.
from pathlib import Path

from src.proofreader import DEFAULT_DB_PATH
from src.translation_qa import (
    normalize_citation_punctuation,
    repair_document_bytes,
    restore_citations_from_source,
)

BASE = Path(__file__).resolve().parent.parent / "data" / "documents" / "examples" / "GCTranslate" / "1301_en"
TARGET = BASE / "v3" / "1301_en_translated.docx"
SOURCE = BASE / "1301_en.docx"
OUTPUT = BASE / "v3" / "1301_en_translated_temp.docx"


def main():
    target_bytes = TARGET.read_bytes()
    source_bytes = SOURCE.read_bytes()
    
    target_bytes, repair_summary = repair_document_bytes(target_bytes)
    target_bytes, restore_summary = restore_citations_from_source(
        target_bytes, source_bytes, db_path=DEFAULT_DB_PATH
    )
    target_bytes, normalize_summary = normalize_citation_punctuation(target_bytes)
    
    OUTPUT.write_bytes(target_bytes)
    
    print(f"repair    : {repair_summary}")
    print(f"restore   : {restore_summary}")
    print(f"normalize : {normalize_summary}")
    print(f"wrote     : {OUTPUT}")


if __name__ == "__main__":
    main()
