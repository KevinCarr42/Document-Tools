import io
import logging
import re
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

logger = logging.getLogger("doc_tools.finalizer")

_T = qn("w:t")
_RPR = qn("w:rPr")
_LANG = qn("w:lang")
_VAL = qn("w:val")
_HDR = qn("w:hdr")
_FTR = qn("w:ftr")

# The two Canadian proofing locales this tool standardises on.
_PROOFING_LANGUAGE = {"en": "en-CA", "fr": "fr-CA"}

# Word-token matcher: lowercase Latin letters plus the accented range, so a
# French word ("été", "où") tokenises as one unit rather than splitting.
_WORD = re.compile(r"[a-zà-ÿ]+")

# Distinctive, high-frequency stopwords with no overlap between the two lists,
# so a plain tally of token hits cleanly separates English from French text.
_ENGLISH_MARKERS = frozenset((
    "the", "of", "and", "to", "in", "is", "are", "was", "were", "that", "for",
    "with", "this", "from", "be", "an", "has", "have", "which", "not", "they",
    "their", "can", "will", "would", "been", "these", "such", "when", "where",
))
_FRENCH_MARKERS = frozenset((
    "le", "la", "les", "un", "une", "des", "du", "de", "et", "est", "sont",
    "ont", "à", "au", "aux", "dans", "pour", "par", "sur", "avec", "ce", "cet",
    "cette", "ces", "qui", "que", "dont", "où", "plus", "mais", "comme", "ne",
    "pas", "ou", "son", "ses", "leur", "leurs", "nous", "vous", "été", "être",
))

# Settings elements that, per the OOXML schema, follow <w:updateFields> inside
# <w:settings> — used to insert it in a schema-valid position.
_AFTER_UPDATE_FIELDS = (
    "w:hdrShapeDefaults", "w:footnotePr", "w:endnotePr", "w:compat",
    "w:docVars", "w:rsids", "m:mathPr", "w:attachedSchema", "w:themeFontLang",
    "w:clrSchemeMapping", "w:doNotIncludeSubdocsInStats",
    "w:doNotAutoCompressPictures", "w:forceUpgrade", "w:captions",
    "w:readModeInkLockDown", "w:smartTagType", "sl:schemaLibrary",
    "w:shapeDefaults", "w:doNotEmbedSmartTags", "w:decimalSymbol",
    "w:listSeparator",
)

_LANGUAGE_NAMES = {"en": "English (Canada)", "fr": "French (Canada)"}


def detect_language(text):
    # No NLP dependency: tally how many word tokens are distinctively French
    # vs English stopwords and take the larger. Ties and empty documents fall
    # back to English.
    tokens = _WORD.findall(text.lower())
    english = sum(1 for token in tokens if token in _ENGLISH_MARKERS)
    french = sum(1 for token in tokens if token in _FRENCH_MARKERS)
    language = "fr" if french > english else "en"
    return language, {"english": english, "french": french}


def finalize_document_bytes(docx_bytes):
    doc = Document(io.BytesIO(docx_bytes))
    
    language, word_counts = detect_language(_body_text(doc))
    proofing_language = _PROOFING_LANGUAGE[language]
    
    summary = {
        "language": language,
        "proofing_language": proofing_language,
        "word_counts": word_counts,
        "languages_set": _set_proofing_language(doc, proofing_language),
        "fields_flagged": _flag_fields_for_update(doc),
    }
    
    logger.info(
        f"[finalizer] detected {language} "
        f"(en {word_counts['english']}, fr {word_counts['french']}) | "
        f"proofing language {proofing_language} set on "
        f"{summary['languages_set']} tags | "
        f"fields flagged for update: {summary['fields_flagged']}"
    )
    
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue(), summary


def finalize_document(file_path):
    path = Path(file_path)
    finalized, summary = finalize_document_bytes(path.read_bytes())
    output_path = path.with_stem(f"{path.stem}_finalized")
    output_path.write_bytes(finalized)
    report_path = output_path.with_name(f"{output_path.stem}_report.txt")
    report_path.write_text(_render_summary(summary), encoding="utf-8")
    return output_path


def _body_text(doc):
    # Body text only — it carries paragraphs and tables, the representative
    # content for language detection. Headers/footers are short and noisy.
    return " ".join(node.text or "" for node in doc.element.body.iter(_T))


def _header_footer_roots(doc):
    for part in doc.part.package.parts:
        element = getattr(part, "element", None)
        if element is not None and element.tag in (_HDR, _FTR):
            yield element


def _set_proofing_language(doc, proofing_language):
    # The document default is the inheritance root; every existing <w:lang>
    # override in the body, headers/footers and styles is then rewritten so no
    # stale per-run or per-style locale survives.
    count = _set_default_language(doc, proofing_language)
    roots = [doc.element.body, doc.styles.element, *_header_footer_roots(doc)]
    for root in roots:
        for lang in root.iter(_LANG):
            if lang.get(_VAL) != proofing_language:
                lang.set(_VAL, proofing_language)
                count += 1
    return count


def _set_default_language(doc, proofing_language):
    # docDefaults/rPrDefault/rPr/<w:lang>: a run with no <w:lang> of its own,
    # in a style with none either, proofs in this language.
    rPr = _default_run_properties(doc.styles.element)
    lang = rPr.find(_LANG)
    if lang is None:
        lang = OxmlElement("w:lang")
        rPr.append(lang)
    if lang.get(_VAL) == proofing_language:
        return 0
    lang.set(_VAL, proofing_language)
    return 1


def _default_run_properties(styles):
    docDefaults = styles.find(qn("w:docDefaults"))
    if docDefaults is None:
        docDefaults = OxmlElement("w:docDefaults")
        styles.insert(0, docDefaults)
    rPrDefault = docDefaults.find(qn("w:rPrDefault"))
    if rPrDefault is None:
        rPrDefault = OxmlElement("w:rPrDefault")
        docDefaults.insert(0, rPrDefault)
    rPr = rPrDefault.find(_RPR)
    if rPr is None:
        rPr = OxmlElement("w:rPr")
        rPrDefault.append(rPr)
    return rPr


def _flag_fields_for_update(doc):
    # A table of contents / table of figures is a Word field whose entries and
    # page numbers can only be recomputed by Word's layout engine. Setting
    # <w:updateFields/> makes Word refresh every field on the next open.
    settings = doc.settings.element
    updateFields = settings.find(qn("w:updateFields"))
    if updateFields is None:
        updateFields = OxmlElement("w:updateFields")
        settings.insert_element_before(updateFields, *_AFTER_UPDATE_FIELDS)
    updateFields.set(_VAL, "true")
    return True


def _render_summary(summary):
    counts = summary["word_counts"]
    lines = [
        "Recalculation summary",
        "",
        f"Detected language: {_LANGUAGE_NAMES[summary['language']]} "
        f"(English markers {counts['english']}, "
        f"French markers {counts['french']})",
        f"Proofing language set: {summary['proofing_language']} "
        f"on {summary['languages_set']} language tag(s)",
    ]
    if summary["fields_flagged"]:
        lines.append(
            "Calculated fields (table of contents, table of figures, "
            "cross-references) flagged to refresh when opened in Word."
        )
    return "\n".join(lines) + "\n"
