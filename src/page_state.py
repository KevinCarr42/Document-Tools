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
        "translate_format_before",
        "translate_format_after",
        "translate_job",
        "translate_job_messages",
    ],
    "proofread": ["proofread_result", "proofread_job", "proofread_job_messages"],
    "shrink": [
        "shrunk_bytes",
        "shrunk_name",
        "shrunk_file_id",
        "shrunk_original_size",
        "shrunk_target_bytes",
        "shrink_job",
        "shrink_job_messages",
    ],
    "format": [
        "formatted_bytes",
        "formatted_name",
        "formatted_file_id",
        "formatted_pipeline_results",
        "format_inputs",
        "format_result",
        "format_job",
        "format_job_messages",
    ],
    "summary": ["summary_result", "summary_job", "summary_job_messages"],
    # The author app's only page (author_app.py); not a tab of the staff app.
    "author": [
        "author_file_id",
        "author_name",
        "author_original_size",
        "author_shrunk_bytes",
        "author_inputs",
        "author_result",
        "author_job",
        "author_job_messages",
    ],
}

# The job each page is running, if any (see PageState.start_job). Leaving the
# page pops these with the rest of its result keys, which ends the job.
JOB_KEYS = {f"{page}_job" for page in PAGE_RESULT_KEYS}

DOWNLOAD_KEYS = {
    "translated_bytes",
    "translate_proofread_result",
    "proofread_result",
    "shrunk_bytes",
    "formatted_bytes",
    "format_result",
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
    "author": ["author_uploader"],
}


class PageState:
    def __init__(self, page):
        self.page = page
        self.result_keys = PAGE_RESULT_KEYS[page]
        self.job_key = f"{page}_job"
        self.messages_key = f"{page}_job_messages"
    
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
            # Remembered now, not when a result is ready: otherwise every rerun
            # looks like a new upload, and the reset ends the job just started.
            st.session_state[file_id_key] = uploaded.file_id

    
    # A job runs in two passes. start_job() records it and reruns, so the page
    # draws every control disabled; that rerun then runs the job, and
    # finish_job() clears it and reruns to enable the controls again. An enabled
    # control would rerun the page mid-job when clicked, which cancels the job.
    def job_running(self, job=None):
        active = st.session_state.get(self.job_key)
        if job is None:
            return active is not None
        return active == job
    
    def start_job(self, job="run"):
        st.session_state[self.job_key] = job
        st.session_state[self.messages_key] = []
        st.rerun()
    
    def report(self, kind, message):
        # Anything drawn during the job is wiped by finish_job()'s rerun, so
        # messages are kept and drawn by show_job_messages() afterwards.
        st.session_state[self.messages_key].append((kind, message))
    
    def show_job_messages(self):
        if self.job_running():
            return
        messages = st.session_state.get(self.messages_key) or []
        st.session_state[self.messages_key] = None
        for kind, message in messages:
            getattr(st, kind)(message)
    
    def finish_job(self):
        # Also called at the end of each page, so a job whose block was skipped
        # can never leave the controls disabled.
        if not self.job_running():
            return
        st.session_state[self.job_key] = None
        st.rerun()
