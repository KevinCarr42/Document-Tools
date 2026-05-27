from functools import cache


_SPACY_MODELS = {"en": "en_core_web_sm", "fr": "fr_core_news_md"}

# Categories whose source_term must not be lemmatised:
# - acronym / abbreviation: case-sensitive exact match (ROADMAP §b.4)
# - table_variable: stores LaTeX-style syntax verbatim; spaCy would mangle it
_NO_LEMMA_CATEGORIES = {"acronym", "abbreviation", "table_variable"}


@cache
def _nlp(lang):
    import spacy
    return spacy.load(_SPACY_MODELS[lang])


def lemma(term, lang, category=None):
    if category in _NO_LEMMA_CATEGORIES:
        return term.lower() if category == "table_variable" else term
    # spaCy is optional at the moment: not all supported Python versions have wheels.
    # Fall back to a lowercased surface form so import can proceed; recompute_lemmas()
    # on the repository can refresh once spaCy is installed.
    if not _spacy_available():
        return term.lower()
    return " ".join(token.lemma_.lower() for token in _nlp(lang)(term))


# Characters that occur in French but not in English text. Used by
# detect_language as a frequency-based language guess — robust at document
# scale, no extra dependency.
_FR_ONLY_DIACRITICS = set("àâäéèêëîïôöùûüÿçÀÂÄÉÈÊËÎÏÔÖÙÛÜŸÇ")


def detect_language(text):
    if not text:
        return None
    sample = text[:5000]
    fr_only = sum(1 for c in sample if c in _FR_ONLY_DIACRITICS)
    if fr_only / len(sample) > 0.005:
        return "fr"
    return "en"


@cache
def _spacy_available():
    import importlib.util
    if importlib.util.find_spec("spacy") is None:
        return False
    if importlib.util.find_spec("en_core_web_sm") is None:
        return False
    if importlib.util.find_spec("fr_core_news_md") is None:
        return False
    return True
