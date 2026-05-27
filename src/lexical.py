import re
from collections import namedtuple

from src.nlp import _nlp, _spacy_available, lemma as compute_lemma
from src.repositories import (
    AcronymRepository, PlaceNameRepository, SpeciesNameRepository,
    TableVariableRepository, TechnicalTermRepository,
)

Hit = namedtuple("Hit", [
    "category", "source_term", "target_term",
    "alternate", "french_to_avoid", "scientific_name",
    "detail_en", "detail_fr", "guidance_type",
])

_REPO_BY_CATEGORY = {
    "acronym": AcronymRepository,
    "technical": TechnicalTermRepository,
    "place": PlaceNameRepository,
    "species": SpeciesNameRepository,
    "table_variable": TableVariableRepository,
}

_NER_PLACE_TYPES = {"GPE", "LOC"}
_NER_GUARDED_CATEGORIES = {"species", "technical"}


def _term_attrs(source_lang):
    if source_lang == "en":
        return "en_term", "fr_term"
    return "fr_term", "en_term"


def _to_hit(category, source_term, entry, source_lang):
    _, tgt_attr = _term_attrs(source_lang)
    return Hit(
        category=category,
        source_term=source_term,
        target_term=getattr(entry, tgt_attr),
        alternate=getattr(entry, "alternate", None),
        french_to_avoid=getattr(entry, "french_to_avoid", None),
        scientific_name=getattr(entry, "scientific_name", None),
        detail_en=getattr(entry, "detail_en", None),
        detail_fr=getattr(entry, "detail_fr", None),
        guidance_type=getattr(entry, "guidance_type", None),
    )


def find_hits(source_paragraphs, source_lang, db_path):
    if not source_paragraphs or source_lang not in ("en", "fr"):
        return []
    text = "\n".join(source_paragraphs)
    if not text.strip():
        return []
    
    src_attr, _ = _term_attrs(source_lang)
    
    single_token = []  # (lemma_lower, source_term, category, entry)
    multi_token = []  # (pattern, source_term, category, entry)
    verbatim = []  # (pattern, source_term, category, entry)
    
    for category, repo_cls in _REPO_BY_CATEGORY.items():
        for entry in repo_cls(db_path).entries():
            source_term = getattr(entry, src_attr)
            if not source_term:
                continue
            if category == "acronym":
                # Word-character boundary: DFO matches, DFOX does not.
                pattern = re.compile(rf"\b{re.escape(source_term)}\b")
                verbatim.append((pattern, source_term, category, entry))
            elif category == "table_variable":
                # LaTeX-style identifiers start/end with non-word chars
                # (e.g. /pHOS/_{local}); \b would never fire. Anchor on
                # whitespace boundaries instead.
                pattern = re.compile(
                    rf"(?<!\S){re.escape(source_term)}(?!\S)"
                )
                verbatim.append((pattern, source_term, category, entry))
            elif " " in source_term or "-" in source_term:
                pattern = re.compile(
                    rf"\b{re.escape(source_term)}\b", re.IGNORECASE,
                )
                multi_token.append((pattern, source_term, category, entry))
            else:
                lem = compute_lemma(source_term, source_lang, category=category)
                single_token.append((lem.lower(), source_term, category, entry))
    
    multi_token.sort(key=lambda item: -len(item[1]))
    
    lemma_index = {}
    for lem, source_term, category, entry in single_token:
        lemma_index.setdefault(lem, []).append((source_term, category, entry))
    
    hits = []
    seen = set()
    multi_spans = []
    
    for pattern, source_term, category, entry in multi_token:
        match = pattern.search(text)
        if match is None:
            continue
        for m in pattern.finditer(text):
            multi_spans.append((m.start(), m.end()))
        key = (category, entry.id)
        if key not in seen:
            seen.add(key)
            hits.append(_to_hit(category, source_term, entry, source_lang))
    
    for pattern, source_term, category, entry in verbatim:
        if pattern.search(text) is None:
            continue
        key = (category, entry.id)
        if key not in seen:
            seen.add(key)
            hits.append(_to_hit(category, source_term, entry, source_lang))
    
    if not _spacy_available() or not lemma_index:
        return hits
    
    doc = _nlp(source_lang)(text)
    for token in doc:
        if any(start <= token.idx < end for start, end in multi_spans):
            continue
        candidates = lemma_index.get(token.lemma_.lower())
        if not candidates:
            continue
        for source_term, category, entry in candidates:
            if (category in _NER_GUARDED_CATEGORIES
                    and token.ent_type_ in _NER_PLACE_TYPES):
                continue
            key = (category, entry.id)
            if key not in seen:
                seen.add(key)
                hits.append(_to_hit(category, source_term, entry, source_lang))
    
    return hits


def build_substitution_block(hits, source_lang):
    if not hits:
        return ""
    target_lang = "fr" if source_lang == "en" else "en"
    lines = ["MANDATORY SUBSTITUTIONS"]
    for hit in hits:
        line = (
            f'- Where source mentions "{hit.source_term}", '
            f'the target must use "{hit.target_term}"'
        )
        notes = []
        if hit.category == "acronym":
            detail = hit.detail_fr if target_lang == "fr" else hit.detail_en
            if detail:
                notes.append(f"means: {detail}")
        if hit.category == "species" and hit.scientific_name:
            notes.append(f"scientific name: {hit.scientific_name}")
        if hit.category == "place" and hit.guidance_type:
            notes.append(f"guidance: {hit.guidance_type}")
        if target_lang == "fr":
            if hit.alternate:
                notes.append(f"acceptable variants: {hit.alternate}")
            if hit.french_to_avoid:
                notes.append(f"avoid: {hit.french_to_avoid}")
        if notes:
            line += " [" + "; ".join(notes) + "]"
        lines.append(line + ".")
    return "\n".join(lines)
