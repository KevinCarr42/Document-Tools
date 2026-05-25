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
