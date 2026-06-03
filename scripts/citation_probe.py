# Citation token-survival probe.
#
# Strategy 2 (flatten-to-token, pre-translation) hinges on one unknown: does the
# GCTranslate/Azure NMT leave a citation sentinel intact enough to recover it on
# the far side? This tool answers that empirically.
#
#   generate : replace every Mendeley citation SDT in the source with a plain-text
#              token (one probe .docx per candidate format) and write a sidecar
#              backup that maps each token id -> the original citation (full SDT
#              XML + citeproc/override text), so nothing is lost and the citation
#              can be re-implemented later.
#   measure  : given a probe doc AFTER it has been run through GCTranslate, report
#              how many tokens survived exactly / recovered fuzzily / recovered by
#              number only / were lost, plus whether their order was preserved.
#
# Usage:
#   python -m scripts.citation_probe generate
#   python -m scripts.citation_probe measure <translated_probe.docx> <format>
#
# Hard-coded paths are intentional (temporary probing of the 1301 example).
import base64
import json
import re
import sys
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from lxml import etree

from src.translation_qa import (
    _CITATION_ID,
    _HYPERLINK,
    _LEADING_PUNCT,
    _P,
    _TRAILING_PUNCT,
    _WHITESPACE,
    _append_to_preceding_run,
    _citation_key,
    _citation_sdts,
    _make_text_run,
    _prepend_to_following_run,
    _sdt_text,
)
from src.translation_qa import _T as _TEXT

BASE = Path(__file__).resolve().parent.parent / "data" / "documents" / "examples" / "GCTranslate" / "1301_en"
SOURCE = BASE / "1301_en.docx"
PROBE_DIR = BASE / "probe"
BACKUP = PROBE_DIR / "citation_backup.json"

# Each format maps a token id (1..N) to the literal text dropped where the
# citation used to be. The unique integer is the reliable anchor (NMT preserves
# digits); the wrapper varies so we can see what survives.
#   citation : EN/FR cognate word + space + number (the leading candidate)
#   ref      : shorter cognate-ish word + number
#   brackets : the [[N]] baseline, to confirm/deny bracket mangling
FORMATS = {
    "citation": lambda n: f"citation {n}",
    "ref": lambda n: f"ref {n}",
    "brackets": lambda n: f"[[{n}]]",
}


def _decode_blob(sdt):
    from src.translation_qa import _TAG, _VAL, _CITATION_TAG_PREFIX
    tag = sdt.find(".//" + _TAG)
    if tag is None:
        return {}
    value = tag.get(_VAL) or ""
    if _CITATION_TAG_PREFIX not in value:
        return {}
    encoded = value.split(_CITATION_TAG_PREFIX, 1)[1]
    decoded = base64.b64decode(encoded).decode("utf-8", "replace")
    if not decoded.strip():
        return {}
    return json.loads(decoded)


def _context(sdt):
    parent = sdt.getparent()
    before = []
    after = []
    seen = False
    for child in parent:
        if child is sdt:
            seen = True
            continue
        text = "".join(t.text or "" for t in child.iter(_TEXT))
        (after if seen else before).append(text)
    return "".join(before)[-60:], "".join(after)[:60]


def _flatten_sdt(sdt, token):
    parent = sdt.getparent()
    if parent is not None and parent.tag in (_P, _HYPERLINK):
        # Inline citation: move its own edge brackets into the surrounding prose
        # (so the parenthetical stays balanced for the translator), then drop the
        # core and leave the token in its place.
        text = _sdt_text(sdt)
        lead_match = _LEADING_PUNCT.match(text)
        trail_match = _TRAILING_PUNCT.search(text)
        lead = lead_match.group(0) if lead_match else ""
        trail = trail_match.group(0) if trail_match else ""
        lead_punct = _WHITESPACE.sub("", lead)
        trail_punct = _WHITESPACE.sub("", trail)
        if lead_punct:
            _append_to_preceding_run(sdt, lead_punct)
        if trail_punct:
            _prepend_to_following_run(sdt, trail_punct)
        sdt.addprevious(_make_text_run(token))
        parent.remove(sdt)
        return
    
    # Block- or cell-level citation: a run can't be a sibling here, so replace the
    # whole SDT with a paragraph holding the token.
    paragraph = OxmlElement("w:p")
    paragraph.append(_make_text_run(token))
    sdt.addprevious(paragraph)
    parent.remove(sdt)


def generate():
    PROBE_DIR.mkdir(exist_ok=True)
    
    # Backup is format-independent: walk the source once, in document order.
    backup = []
    doc = Document(SOURCE)
    for n, sdt in enumerate(_citation_sdts(doc), start=1):
        blob = _decode_blob(sdt)
        override = blob.get("manualOverride", {}) or {}
        before, after = _context(sdt)
        backup.append({
            "n": n,
            "citation_id": _citation_key(sdt),
            "rendered_text": _sdt_text(sdt),
            "citeproc_text": override.get("citeprocText"),
            "override_text": override.get("manualOverrideText"),
            "is_overridden": override.get("isManuallyOverridden", False),
            "context_before": before,
            "context_after": after,
            "sdt_xml": etree.tostring(sdt).decode("utf-8"),
        })
    BACKUP.write_text(json.dumps(backup, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"backup: {len(backup)} citations -> {BACKUP}")
    
    for name, token_fn in FORMATS.items():
        doc = Document(SOURCE)
        sdts = _citation_sdts(doc)
        for n, sdt in enumerate(sdts, start=1):
            _flatten_sdt(sdt, token_fn(n))
        out = PROBE_DIR / f"probe_{name}.docx"
        doc.save(str(out))
        print(f"probe : {name:9} {len(sdts)} tokens -> {out}")


def _doc_text(path):
    # All paragraphs across every story (body, tables, headers/footers), not just
    # doc.paragraphs — citations live in table cells too.
    from src.ooxml import iter_story_roots
    doc = Document(path)
    parts = []
    for root in iter_story_roots(doc):
        for paragraph in root.iter(_P):
            parts.append("".join(t.text or "" for t in paragraph.iter(_TEXT)))
    return "\n".join(parts)


def _recover(text, fmt, n):
    # Classify one token's fate. Returns (status, position):
    #   exact     - the literal token survived; position is trustworthy
    #   variant   - a single tolerant match (bracket loss / accented word);
    #               position trustworthy
    #   ambiguous - the tolerant pattern matched in >1 place, so we cannot say
    #               which is the token (e.g. "reference" collides with the
    #               document's "point de reference"); position NOT trustworthy
    #   lost      - no plausible match at all
    # No bare-integer fallback: small ids collide with real numbers ("60 %").
    if fmt == "brackets":
        idx = text.find(f"[[{n}]]")
        if idx != -1:
            return "exact", idx
        variant = list(re.finditer(rf"\[\s*\[?\s*{n}\s*\]?\s*\]", text))
        if len(variant) == 1:
            return "variant", variant[0].start()
        if len(variant) > 1:
            return "ambiguous", None
        return "lost", None
    
    word = "citation" if fmt == "citation" else "ref"
    # (?!\d) stops "citation 1" matching inside "citation 12".
    hits = list(re.finditer(rf"{word} {n}(?!\d)", text))
    if len(hits) == 1:
        return "exact", hits[0].start()
    if len(hits) > 1:
        return "ambiguous", None
    # Marker word is real French ("citation"->"reference", "ref"->"ref."), and
    # NMT inserts a non-breaking space before the number, so tolerate both.
    variant = list(re.finditer(rf"(?i)(?:citation|référence|réf|ref)\.?[\s  ]*{n}(?!\d)", text))
    if len(variant) == 1:
        return "variant", variant[0].start()
    if len(variant) > 1:
        return "ambiguous", None
    return "lost", None


def measure(translated_path, fmt, quiet=False):
    backup = json.loads(BACKUP.read_text(encoding="utf-8"))
    text = _doc_text(translated_path)
    
    counts = {"exact": 0, "variant": 0, "ambiguous": 0, "lost": 0}
    positions = []
    lost_ids = []
    ambiguous_ids = []
    for record in backup:
        n = record["n"]
        status, position = _recover(text, fmt, n)
        counts[status] += 1
        if status in ("exact", "variant"):
            positions.append((position, n))
        elif status == "ambiguous":
            ambiguous_ids.append(n)
        else:
            lost_ids.append(n)
    
    ordered = [n for _, n in sorted(positions)]
    inversions = sum(
        1 for i in range(len(ordered)) for j in range(i + 1, len(ordered))
        if ordered[i] > ordered[j]
    )
    
    stats = {
        "format": fmt,
        "path": str(translated_path),
        "total": len(backup),
        "exact": counts["exact"],
        "variant": counts["variant"],
        "ambiguous": counts["ambiguous"],
        "lost": counts["lost"],
        "lost_ids": lost_ids,
        "ambiguous_ids": ambiguous_ids,
        "placed": len(positions),
        "inversions": inversions,
    }
    if not quiet:
        print(f"=== {fmt}  ({translated_path}) ===")
        print(f"total citations         : {stats['total']}")
        print(f"exact                   : {counts['exact']}")
        print(f"variant (bracket/accent): {counts['variant']}")
        print(f"ambiguous (collision)   : {counts['ambiguous']}  ids={ambiguous_ids[:20]}")
        print(f"LOST                    : {counts['lost']}  ids={lost_ids[:20]}")
        print(f"trustworthy placements  : {len(positions)}  order inversions: {inversions}")
    return stats


# Suffixes that mark a translated probe: GCTranslate emits "...-fr-CA.docx",
# the Azure / our pipeline emits "..._translated.docx".
_TRANSLATED_SUFFIXES = ("-fr-ca.docx", "_translated.docx")


def _format_for(name):
    # Infer the token format from the filename via the "probe_<format>" stem we
    # generated, so a translated copy keeps its format regardless of suffix.
    lower = name.lower()
    for fmt in FORMATS:
        if f"probe_{fmt}" in lower:
            return fmt
    return None


def measure_all(directory=None):
    directory = Path(directory) if directory else PROBE_DIR
    files = sorted(
        path for path in directory.glob("*.docx")
        if path.name.lower().endswith(_TRANSLATED_SUFFIXES)
        and not path.name.startswith("~$")
    )
    if not files:
        print(f"no translated probes found in {directory} "
              f"(expected names ending in -fr-CA.docx or _translated.docx)")
        return
    
    results = []
    for path in files:
        fmt = _format_for(path.name)
        if fmt is None:
            print(f"--- skip {path.name}: no 'probe_<format>' marker in name "
                  f"(formats: {', '.join(FORMATS)})")
            continue
        results.append(measure(path, fmt, quiet=True))
    
    if not results:
        return
    print()
    header = (f"{'format':10} {'total':>5} {'exact':>5} {'var':>4} {'ambig':>5} "
              f"{'lost':>5} {'inv':>4}  file")
    print(header)
    print("-" * len(header))
    for r in results:
        print(f"{r['format']:10} {r['total']:>5} {r['exact']:>5} {r['variant']:>4} "
              f"{r['ambiguous']:>5} {r['lost']:>5} {r['inversions']:>4}  {Path(r['path']).name}")


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "generate":
        generate()
    elif len(sys.argv) == 4 and sys.argv[1] == "measure":
        measure(sys.argv[2], sys.argv[3])
    elif len(sys.argv) >= 2 and sys.argv[1] == "measure-all":
        measure_all(sys.argv[2] if len(sys.argv) >= 3 else None)
    else:
        print(__doc__ or "")
        print("commands:\n  generate\n  measure <translated_probe.docx> <format>"
              "\n  measure-all [directory]")
        print(f"formats: {', '.join(FORMATS)}")


if __name__ == "__main__":
    main()
