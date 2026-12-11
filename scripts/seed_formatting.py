import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.formatting.definitions import DefinitionError, DefinitionRepository, seed_bundle
from src.formatting.templates import derive
from src.repositories import TemplateRepository

DB_PATH = Path(os.getenv("DOCUMENT_TOOLS_DB") or ROOT / "data" / "document_tools.db")
SEED_DIR = ROOT / "data" / "format_seeds"
TEMPLATE_DIR = ROOT / "data" / "Templates2026"
# publication type -> template key -> start of the file name; the files end
# in -eng.docx and -fra.docx. The fisheries templates (FSAR, FSRR) have the
# same cover header as SAR and SRR; the layout's "template" fact picks them.
TEMPLATES = {"csas": {"sar": "SAR-AS2026", "srr": "SRR-RS2026", "res": "RES2026", "fsar": "FSAR-PAS2026", "fsrr": "FSRR-PRS2026"}}
LANGUAGE_SUFFIXES = {"en": "eng", "fr": "fra"}


# A template is loaded only when that type and language has none yet, so an
# upload made in Settings is never replaced.
def seed_templates():
    definitions = DefinitionRepository(str(DB_PATH))
    templates = TemplateRepository(str(DB_PATH))
    for publication_type, stems in TEMPLATES.items():
        layout = definitions.live("publication_type", publication_type)
        if layout is None:
            continue
        existing = {(template.template_key, template.language) for template in templates.list(publication_type)}
        for template_key, stem in stems.items():
            for language, suffix in LANGUAGE_SUFFIXES.items():
                path = TEMPLATE_DIR / f"{stem}-{suffix}.docx"
                if (template_key, language) in existing or not path.exists():
                    continue
                docx_bytes = path.read_bytes()
                # Only loaded where there is none yet, so there is nothing to compare it with.
                template_id = templates.add(publication_type, template_key, language, path.name, docx_bytes, derive(docx_bytes, layout.body), "seed")
                templates.set_active(template_id, True)
                print(f"{path.name}: loaded as the {template_key} template ({language})")


# Safe to run again: an item whose shipped original hasn't changed is left
# alone, and a changed original never replaces what a maintainer published.
def main():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    for seed_path in sorted(SEED_DIR.glob("*.json")):
        bundle = json.loads(seed_path.read_text(encoding="utf-8"))
        added = seed_bundle(str(DB_PATH), bundle)
        if not added:
            print(f"{seed_path.name}: nothing new")
        for kind, slug, version in added:
            print(f"{seed_path.name}: seeded {kind} {slug} v{version}")
    seed_templates()


if __name__ == "__main__":
    try:
        main()
    except DefinitionError as error:
        for problem in error.problems:
            print(problem, file=sys.stderr)
        sys.exit(1)
