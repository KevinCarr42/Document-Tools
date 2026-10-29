# Numerics and entities inventory for the Tier 2 whole documents
# (docs/TODO/MODEL_EVALUATION_TEST_PLAN.md, Section 4.2 and metric D1).
#
# Lists every number, number with a unit, Latin name, author-year citation, and
# hyperlink in a document's body paragraphs and table cells, with the paragraph
# it sits in. Run it on the Azure Translator output that every condition gets as
# input; the integrity check runs the same extraction on each condition's output
# and compares the keys.
#
# Latin names are taken from italic text, so they are only found where the
# document italicizes them. Citations are the plain-text "Author 2020" and
# "Author et al. (2020)" forms the FSAR template uses.
#
# Run from the repo root:
#   python -m scripts.build_document_inventory eval/documents/doc1_target.docx --out-dir eval/documents

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

SPACES = "    "
NUMBER_PATTERN = re.compile(r"(?<![\w.,])(?:\d{1,3}(?:[, \u00a0\u202f\u2009]\d{3})+|\d+)(?:[.,]\d+)?(?!\w)")
UNIT_PATTERN = re.compile(
    r"(?<![\w.,])(?:\d{1,3}(?:[, \u00a0\u202f\u2009]\d{3})+|\d+)(?:[.,]\d+)?[\u00a0\u202f\u2009 ]?"
    r"(?:%|‰|°C|°|km²|km2|m²|m2|km|cm|mm|m|kg|g|t|tonnes?|tons?|kt|mt|ha|h|nm|NM|mL|ml|L)(?![\w²])")
LATIN_PATTERN = re.compile(
    r"^(?:[A-Z][a-z]+|[A-Z]\.)(?: [a-z]+){1,2}$|^[A-Z][a-z]+ spp?\.$|^[A-Z]+(?: [A-Z]+){1,2}$")
YEAR = r"(?:19|20)\d{2}[a-z]?"
CITATION_PATTERN = re.compile(
    rf"\b(?:[A-Z][\w'’\-]+(?: et al\.)?(?: (?:and|et|&) [A-Z][\w'’\-]+)?|DFO|MPO|COSEWIC|COSEPAC|NAFO|OPANO)"
    rf",? (\(?){YEAR}(?:, {YEAR})*(?![\-–\d])")
URL_PATTERN = re.compile(r"https?://[^\s)\]>]+|www\.[^\s)\]>]+")
CITATION_AGENCIES = {"DFO", "MPO", "COSEWIC", "COSEPAC", "NAFO", "OPANO", "WSP", "PSC", "CTC", "ICES", "CIEM"}
CITATION_LEAD_WORDS = {
    "In", "Since", "From", "Until", "After", "Before", "During", "Between", "And", "The", "Of", "To", "For",
    "En", "Depuis", "De", "Du", "Des", "Le", "La", "Les", "Et", "Entre", "Avant", "Après", "Pendant", "Jusqu'en",
    "Fall", "Spring", "Summer", "Winter", "January", "February", "March", "April", "May", "June", "July",
    "August", "September", "October", "November", "December", "Janvier", "Février", "Mars", "Avril", "Mai",
    "Juin", "Juillet", "Août", "Septembre", "Octobre", "Novembre", "Décembre",
}


def number_key(text):
    return re.sub(f"[{SPACES}]", "", text)


def paragraph_text(paragraph):
    return "".join(node.text or "" for node in paragraph.iter(qn("w:t")))


def is_italic(run):
    properties = run.find(qn("w:rPr"))
    if properties is None:
        return False
    italic = properties.find(qn("w:i"))
    return italic is not None and italic.get(qn("w:val")) not in ("0", "false")


def italic_spans(paragraph):
    spans = []
    current = ""
    for run in paragraph.iter(qn("w:r")):
        text = "".join(node.text or "" for node in run.iter(qn("w:t")))
        if is_italic(run):
            current += text
            continue
        if current:
            spans.append(current)
        current = ""
    if current:
        spans.append(current)
    return spans


def paragraph_links(paragraph, relationships):
    links = []
    for hyperlink in paragraph.iter(qn("w:hyperlink")):
        relationship_id = hyperlink.get(qn("r:id"))
        if relationship_id in relationships:
            links.append(relationships[relationship_id])
    for instruction in paragraph.iter(qn("w:instrText")):
        match = re.search(r'HYPERLINK\s+"([^"]+)"', instruction.text or "")
        if match:
            links.append(match.group(1))
    return links


# Only author-year text inside parentheses, or "Author (2020)", counts; all-caps
# words other than known agencies are usually headings or codes ("ISSN 1919").
def citations(text):
    found = []
    for match in CITATION_PATTERN.finditer(text):
        lead = match.group(0).split()[0].rstrip(",")
        if lead in CITATION_LEAD_WORDS:
            continue
        if lead.isupper() and lead not in CITATION_AGENCIES:
            continue
        before = text[:match.start()]
        if before.count("(") <= before.count(")") and not match.group(1):
            continue
        found.append(match.group(0).replace("(", ""))
    return found


def extract_inventory(path):
    document = Document(path)
    relationships = {
        relationship_id: relationship.target_ref
        for relationship_id, relationship in document.part.rels.items()
        if relationship.is_external
    }
    items = []
    for index, paragraph in enumerate(document.element.body.iter(qn("w:p"))):
        text = paragraph_text(paragraph)
        location = f"p{index}"
        if paragraph.getparent().tag == qn("w:tc"):
            location += " (table)"
        for match in NUMBER_PATTERN.finditer(text):
            items.append({"kind": "number", "text": match.group(0), "key": number_key(match.group(0)), "location": location})
        for match in UNIT_PATTERN.finditer(text):
            items.append({"kind": "unit", "text": match.group(0), "key": number_key(match.group(0)), "location": location})
        for span in italic_spans(paragraph):
            name = span.strip(" ,.;:()")
            if LATIN_PATTERN.match(name) and name != "et al":
                items.append({"kind": "latin_name", "text": name, "key": name, "location": location})
        for citation in citations(text):
            items.append({"kind": "citation", "text": citation, "key": citation, "location": location})
        links = paragraph_links(paragraph, relationships)
        links += [url for url in URL_PATTERN.findall(text) if url not in links]
        for link in links:
            items.append({"kind": "hyperlink", "text": link, "key": link.rstrip("/."), "location": location})
    return items


def main():
    parser = argparse.ArgumentParser(description="Build the numerics and entities inventory for Tier 2 documents.")
    parser.add_argument("documents", nargs="+", type=Path)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    for path in args.documents:
        items = extract_inventory(path)
        inventory = {
            "document": path.name,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()[:12],
            "counts": dict(Counter(item["kind"] for item in items)),
            "items": items,
        }
        out_path = args.out_dir / f"{path.stem}_inventory.json"
        out_path.write_text(json.dumps(inventory, ensure_ascii=False, indent=1), encoding="utf-8")
        print(path.name, inventory["counts"], "->", out_path)


if __name__ == "__main__":
    main()
