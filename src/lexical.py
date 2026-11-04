import re
from collections import namedtuple

from src.nlp import _nlp, _spacy_available, lemma as compute_lemma
from src.repositories import TableVariableRepository, TERM_REPOS

Hit = namedtuple("Hit", [
    "category", "source_term", "target_term",
    "alternate", "french_to_avoid", "scientific_name",
    "detail_en", "detail_fr", "guidance_type",
])

_NER_PLACE_TYPES = {"GPE", "LOC"}
_NER_GUARDED_CATEGORIES = {"species", "technical"}

# Technical terms whose French form is broader than the English one, so the
# entry cannot be reversed for a French source: "pêche" means fishing as often
# as fishery, and "adulte" means adult as often as mature. Matched on the
# English term.
_EN_TO_FR_ONLY_TECHNICAL_TERMS = {"fishery", "mature"}


def _entry_applies(category, entry, source_lang):
    if source_lang == "fr" and category == "technical":
        return (entry.en_term or "").lower() not in _EN_TO_FR_ONLY_TECHNICAL_TERMS
    return True

# LaTeX greek command names mapped to the unicode glyph Word renders.
_GREEK_LATEX = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ",
    "epsilon": "ε", "varepsilon": "ε", "zeta": "ζ", "eta": "η",
    "theta": "θ", "vartheta": "ϑ", "iota": "ι", "kappa": "κ",
    "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ", "omicron": "ο",
    "pi": "π", "rho": "ρ", "varrho": "ϱ", "sigma": "σ", "varsigma": "ς",
    "tau": "τ", "upsilon": "υ", "phi": "φ", "varphi": "φ", "chi": "χ",
    "psi": "ψ", "omega": "ω",
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ",
    "Pi": "Π", "Sigma": "Σ", "Upsilon": "Υ", "Phi": "Φ", "Psi": "Ψ",
    "Omega": "Ω",
}

_LATEX_COMMAND = re.compile(r"\\([A-Za-z]+)")


def _latex_to_plain(latex):
    # Word stores table variables as plain runs (italic/sub/superscript are
    # formatting, not characters), so convert the stored LaTeX to the bare
    # text Word would show: greek commands become glyphs, every other command
    # and the {}/_/^ markers are dropped.
    text = _LATEX_COMMAND.sub(lambda m: _GREEK_LATEX.get(m.group(1), ""), latex)
    for ch in ("_", "^", "{", "}", "\\"):
        text = text.replace(ch, "")
    return text.strip()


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


def _collect_table_variable_hits(table_cell_texts, source_lang, db_path,
                                 hits, seen):
    # Table variables only live in tables and Word strips their LaTeX
    # formatting, so match the stored term's plain-text form against the full
    # cell text. A full-cell match (not a substring) avoids short variable
    # names firing inside unrelated words; the LLM disambiguates any remaining
    # formatting-blind collisions from the full LaTeX in the substitution list.
    if not table_cell_texts:
        return
    cells = {t.strip() for t in table_cell_texts if t and t.strip()}
    if not cells:
        return
    
    src_attr, _ = _term_attrs(source_lang)
    plain_index = {}
    for entry in TableVariableRepository(db_path).entries():
        source_term = getattr(entry, src_attr)
        if not source_term:
            continue
        plain = _latex_to_plain(source_term)
        if not plain:
            continue
        plain_index.setdefault(plain, []).append((source_term, entry))
    
    for cell in cells:
        for source_term, entry in plain_index.get(cell, ()):
            key = ("table_variable", entry.id)
            if key not in seen:
                seen.add(key)
                hits.append(
                    _to_hit("table_variable", source_term, entry, source_lang)
                )


def find_hits(source_paragraphs, source_lang, db_path, table_cell_texts=None):
    if source_lang not in ("en", "fr"):
        return []
    
    hits = []
    seen = set()
    _collect_table_variable_hits(
        table_cell_texts, source_lang, db_path, hits, seen,
    )
    
    text = "\n".join(source_paragraphs) if source_paragraphs else ""
    if not text.strip():
        return hits
    
    src_attr, _ = _term_attrs(source_lang)
    
    single_token = []  # (lemma_lower, source_term, category, entry)
    multi_token = []  # (pattern, source_term, category, entry)
    verbatim = []  # (pattern, source_term, category, entry)
    
    for category, repo_cls in TERM_REPOS.items():
        if category == "table_variable":
            continue
        for entry in repo_cls(db_path).entries():
            source_term = getattr(entry, src_attr)
            if not source_term or not _entry_applies(category, entry, source_lang):
                continue
            if category == "acronym":
                # Word-character boundary: DFO matches, DFOX does not.
                pattern = re.compile(rf"\b{re.escape(source_term)}\b")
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


# --- Located instance checklist ----------------------------------------------
#
# The proofreader works a glossary as a checklist: every instance of a glossary
# term in the SOURCE is located by structural position (paragraph index), and —
# because the translation preserves the document skeleton — the same index in
# the TARGET is consulted to confirm the prescribed substitution landed. Items
# whose exact target term is already present are eliminated procedurally; the
# rest are routed to the LLM, which uses context to fix, confirm, or keep each
# one. We deliberately over-include candidates (lemma/fuzzy matching, no NER
# guard): a false positive only costs the LLM a confirmation, a miss is silent.
# The one exception: a single word inside a matched multi-word term (pêche in
# "zone de pêche") is left to the multi-word item, because the single-word
# entry then pushes the model to rewrite the name the multi-word entry covers.

LocatedInstance = namedtuple("LocatedInstance", [
    "item_id", "paragraph_index", "hit", "source_snippet",
])


def _snippet(text, start, end):
    return "…" + text[max(0, start - 22):min(len(text), end + 12)].strip() + "…"


def _located_pattern(term, case_sensitive):
    flags = 0 if case_sensitive else re.IGNORECASE
    return re.compile(
        r"(?<![0-9A-Za-zÀ-ÿ])" + re.escape(term) + r"(?![0-9A-Za-zÀ-ÿ])", flags,
    )


def find_located_instances(source_paragraphs, source_lang, db_path):
    if source_lang not in ("en", "fr") or not source_paragraphs:
        return []
    
    src_attr, _ = _term_attrs(source_lang)
    
    verbatim = []  # (pattern, source_term, category, entry) — acronyms, case-sensitive
    multi = []  # (pattern, source_term, category, entry) — multi-word, case-insensitive
    lemma_index = {}  # lemma_lower -> [(source_term, category, entry)] — single words
    
    for category, repo_cls in TERM_REPOS.items():
        if category == "table_variable":
            continue
        for entry in repo_cls(db_path).entries():
            source_term = getattr(entry, src_attr)
            if not source_term or not _entry_applies(category, entry, source_lang):
                continue
            if category == "acronym":
                verbatim.append((_located_pattern(source_term, True), source_term, category, entry))
            elif " " in source_term or "-" in source_term:
                multi.append((_located_pattern(source_term, False), source_term, category, entry))
            else:
                lem = compute_lemma(source_term, source_lang, category=category).lower()
                lemma_index.setdefault(lem, []).append((source_term, category, entry))
    
    use_spacy = _spacy_available() and bool(lemma_index)
    nlp = _nlp(source_lang) if use_spacy else None
    
    raw = []  # (paragraph_index, category, source_term, entry, snippet)
    for paragraph_index, text in enumerate(source_paragraphs):
        if not text.strip():
            continue
        for pattern, source_term, category, entry in verbatim:
            for m in pattern.finditer(text):
                raw.append((paragraph_index, category, source_term, entry, _snippet(text, m.start(), m.end())))
        multi_spans = []
        for pattern, source_term, category, entry in multi:
            for m in pattern.finditer(text):
                multi_spans.append((m.start(), m.end()))
                raw.append((paragraph_index, category, source_term, entry, _snippet(text, m.start(), m.end())))
        if use_spacy:
            for token in nlp(text):
                if any(start <= token.idx < end for start, end in multi_spans):
                    continue
                for source_term, category, entry in lemma_index.get(token.lemma_.lower(), ()):
                    raw.append((paragraph_index, category, source_term, entry,
                                _snippet(text, token.idx, token.idx + len(token.text))))
        elif lemma_index:
            # No spaCy: fall back to exact lowercased surface matching of each term.
            for lem, candidates in lemma_index.items():
                for m in _located_pattern(lem, False).finditer(text):
                    if any(start <= m.start() < end for start, end in multi_spans):
                        continue
                    for source_term, category, entry in candidates:
                        raw.append((paragraph_index, category, source_term, entry,
                                    _snippet(text, m.start(), m.end())))
    
    raw.sort(key=lambda x: (x[0], x[1], x[2]))
    located = []
    for item_id, (paragraph_index, category, source_term, entry, snippet) in enumerate(raw, start=1):
        located.append(LocatedInstance(
            item_id, paragraph_index,
            _to_hit(category, source_term, entry, source_lang), snippet,
        ))
    return located


def target_satisfied(hit, target_text):
    # A located instance is procedurally satisfied when the exact prescribed
    # target term is already present at its position. Inflected/rephrased forms
    # will not match here and fall through to the LLM by design.
    if not hit.target_term or hit.target_term == hit.source_term:
        return True
    case_sensitive = hit.category == "acronym"
    return _located_pattern(hit.target_term, case_sensitive).search(target_text) is not None


def eliminate_satisfied(located_instances, target_paragraphs):
    pending = []
    checked = []
    for instance in located_instances:
        index = instance.paragraph_index
        target_text = target_paragraphs[index] if index < len(target_paragraphs) else ""
        if target_satisfied(instance.hit, target_text):
            checked.append(instance)
        else:
            pending.append(instance)
    return pending, checked


def _hit_notes(hit, source_lang):
    target_lang = "fr" if source_lang == "en" else "en"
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
    return notes


def format_checklist_item(instance, local_label, source_lang):
    hit = instance.hit
    line = (
        f'- item {instance.item_id} [{local_label}]: '
        f'"{hit.source_term}" -> "{hit.target_term}"'
    )
    notes = _hit_notes(hit, source_lang)
    if notes:
        line += " [" + "; ".join(notes) + "]"
    line += f' (source: {instance.source_snippet})'
    return line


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
