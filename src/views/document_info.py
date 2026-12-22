import streamlit as st

from src.helpers import count_docx_pages, count_docx_words
from src.i18n import get_lang, t
from src.utils import mb


# (words, pages) of an upload; either is None when it can't be told. Streamlit
# reruns the page on every interaction, so each upload is counted once.
def document_counts(upload):
    counts = st.session_state.setdefault("_upload_counts", {})
    if upload.file_id not in counts:
        words = count_docx_words(upload)
        counts[upload.file_id] = (words, count_docx_pages(upload, words))
    return counts[upload.file_id]


def _whole_number(count):
    formatted = f"{count:,}"
    if get_lang() == "fr":
        return formatted.replace(",", " ")
    return formatted


# The line under an uploader: the document's name, size, words, and pages. It
# stays on the page while a job runs.
def show_document(upload, name=None, size=None):
    words, pages = document_counts(upload)
    details = [mb(upload.size if size is None else size)]
    if words is not None:
        details.append(t("document.words", count=_whole_number(words)))
    if pages == 1:
        details.append(t("document.page"))
    elif pages is not None:
        details.append(t("document.pages", count=_whole_number(pages)))
    st.write(f"**{name or upload.name}** — {' · '.join(details)}")
