# Prints the pages, regions, and facts the formatting engine finds in a
# document, using a publication type from a seed file (no database needed).
#
#   uv run python scripts/inspect_document_layout.py report.docx
#   uv run python scripts/inspect_document_layout.py report.docx --seed data/format_seeds/secondary.json --type secondary
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.formatting.methods import find_facts, find_regions  # noqa: E402
from src.formatting.snapshot import build_snapshot, clean  # noqa: E402

DEFAULT_SEED = ROOT / "data" / "format_seeds" / "secondary.json"


def _preview(text, width=90):
    flat = " / ".join(line for line in clean(text).split("\n") if line)
    if len(flat) > width:
        return flat[:width - 1] + "…"
    return flat


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("document")
    parser.add_argument("--seed", default=str(DEFAULT_SEED))
    parser.add_argument("--type", default=None)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    seed = json.loads(Path(args.seed).read_text(encoding="utf-8"))
    types = seed["publication_types"]
    layout = next(item for item in types if args.type in (None, item["slug"]))["body"]
    lists = {item["slug"]: item["body"] for item in seed.get("reference_lists", [])}

    snapshot = build_snapshot(Path(args.document).read_bytes())
    regions = find_regions(snapshot, layout)
    facts = find_facts(snapshot, regions, layout, lists=lists)

    print(f"{len(snapshot.blocks)} paragraphs, {len(snapshot.sections)} sections, {len(snapshot.pages)} hard pages")
    print("\nPAGES (from explicit breaks only)")
    for page in snapshot.pages:
        first = next((block for block in snapshot.blocks if block.page == page.number and block.text.strip()), None)
        shown = "shown" if page.shown else "hidden"
        print(f"  {page.number:>3}  section {page.section}  number {page.label:<5} {shown:<7} {_preview(first.text, 60) if first else ''}")

    print("\nREGIONS")
    for key, region in regions.items():
        if not region.found:
            print(f"  {key:<20} NOT FOUND {region.note or ''}")
            continue
        blocks = region.blocks + ([region.heading] if region.heading else [])
        pages = sorted({block.page for block in blocks})
        span = str(pages[0]) if len(pages) == 1 else f"{pages[0]}-{pages[-1]}"
        words = sum(len(block.text.split()) for block in region.blocks)
        print(f"  {key:<20} page {span:<6} {len(region.blocks):>4} paragraphs {words:>6} words")

    print("\nFACTS")
    for key, fact in facts.items():
        if fact.found:
            print(f"  {key:<26} {_preview(str(fact.value))}")
        else:
            print(f"  {key:<26} NOT FOUND {fact.note or ''}")


if __name__ == "__main__":
    main()
