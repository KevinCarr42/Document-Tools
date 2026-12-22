import streamlit as st

from src.i18n import t

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


# The download of a document the app has changed, with a switch to have what
# was changed and what to check written in it as Word comments.
# commented is a function that returns that copy; it is called when the button
# is clicked, in another thread, so it must not use st.session_state.
# has_notes — whether there is anything to write as a comment.
# unchanged — the message when nothing was corrected. There is then no
# corrected copy, but the copy with comments is still offered.
def render_document_download(key, docx, commented, stem, has_notes=True, unchanged=None, comments_default=False,
                             disabled=False):
    if unchanged is not None:
        st.info(unchanged + (f" {t('document.comments_still_offered')}" if has_notes else ""))
    with_comments = False
    if has_notes:
        with_comments = st.toggle(
            t("document.include_comments"),
            value=comments_default,
            help=t("document.include_comments_help"),
            key=f"{key}_with_comments",
            disabled=disabled,
        )
    if unchanged is not None and not with_comments:
        return
    file_name = f"{stem}_with_comments.docx" if with_comments else f"{stem}.docx"
    label = "document.download"
    if with_comments:
        label = "document.download_notes_only" if unchanged is not None else "document.download_commented"
    st.download_button(
        label=t(label, filename=file_name),
        data=commented if with_comments else docx,
        file_name=file_name,
        mime=DOCX_MIME,
        type="primary",
        icon=":material/download:",
        key=f"{key}_document",
        # A rerun would stop a job started elsewhere on the page.
        on_click="ignore",
        disabled=disabled,
    )
