import streamlit as st

# Keys in st.session_state that hold finished result data for each page. When
# the user leaves a page, that page's keys are popped to free memory. Keys
# marked in DOWNLOAD_KEYS represent the "this page has an unused download link"
# state used to drive the confirm-before-leaving popup.
#
# This is the single source of truth: the page scripts (via PageState),
# tab_guard's cross-page cleanup, and the nav guard all read from here.
PAGE_RESULT_KEYS = {
    "translate": [
        "translated_bytes",
        "translated_name",
        "translated_file_id",
        "translate_source_bytes",
        "translate_proofread_result",
    ],
    "proofread": ["proofread_result"],
    "shrink": [
        "shrunk_bytes",
        "shrunk_name",
        "shrunk_file_id",
        "shrunk_original_size",
        "shrunk_target_bytes",
    ],
    "format": [
        "formatted_bytes",
        "formatted_name",
        "formatted_file_id",
        "formatted_pipeline_results",
    ],
    "summary": ["summary_result"],
}

DOWNLOAD_KEYS = {
    "translated_bytes",
    "translate_proofread_result",
    "proofread_result",
    "shrunk_bytes",
    "formatted_bytes",
    "summary_result",
}

# Per-page file_uploader widget keys. On tab change these are released from
# both Streamlit's MemoryUploadedFileManager (which holds the upload bytes)
# and from st.session_state (which holds the UploadedFile that refcounts the
# same bytes). Both refs must drop before Python will reclaim the upload.
PAGE_UPLOADER_KEYS = {
    "translate": ["translate_uploader"],
    "proofread": ["proofread_target_uploader", "proofread_source_uploader"],
    "shrink": ["shrink_uploader"],
    "format": ["format_uploader"],
    "summary": ["summary_uploader"],
}


class PageState:
    def __init__(self, page):
        self.page = page
        self.result_keys = PAGE_RESULT_KEYS[page]
    
    def init(self):
        # First render of the page: every result key starts empty.
        for key in self.result_keys:
            if key not in st.session_state:
                st.session_state[key] = None
    
    def reset(self):
        for key in self.result_keys:
            st.session_state[key] = None
    
    def reset_if_new_upload(self, uploaded, file_id_key):
        # A fresh upload invalidates any result still held from the previous one.
        if uploaded is None:
            return
        if st.session_state.get(file_id_key) != uploaded.file_id:
            self.reset()
