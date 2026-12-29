import time

import streamlit as st

from src.i18n import t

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
        "translate_source_language",
        "translate_proofread_result",
        "translate_format_before",
        "translate_format_after",
        "translate_job",
        "translate_job_messages",
        "translate_job_started",
        "translate_job_seconds",
    ],
    "proofread": ["proofread_result", "proofread_job", "proofread_job_messages", "proofread_job_started", "proofread_job_seconds"],
    "shrink": [
        "shrunk_bytes",
        "shrunk_name",
        "shrunk_file_id",
        "shrunk_original_size",
        "shrunk_target_bytes",
        "shrink_job",
        "shrink_job_messages",
        "shrink_job_started",
        "shrink_job_seconds",
    ],
    "format": [
        "formatted_bytes",
        "formatted_name",
        "formatted_file_id",
        "formatted_pipeline_results",
        "formatted_original_texts",
        "format_inputs",
        "format_result",
        "format_job",
        "format_job_messages",
        "format_job_started",
        "format_job_seconds",
    ],
    "summary": ["summary_result", "summary_job", "summary_job_messages", "summary_job_started", "summary_job_seconds"],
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
        "author_job_started",
        "author_job_seconds",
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


# "Completed in 1 min 5 s."
def show_seconds(seconds):
    minutes, rest = divmod(max(1, round(seconds)), 60)
    took = f"{minutes} min {rest} s" if minutes else f"{rest} s"
    st.caption(f":material/timer: {t('common.completed_in', time=took)}")


class PageState:
    def __init__(self, page):
        self.page = page
        self.result_keys = PAGE_RESULT_KEYS[page]
        self.job_key = f"{page}_job"
        self.messages_key = f"{page}_job_messages"
        self.started_key = f"{page}_job_started"
        self.seconds_key = f"{page}_job_seconds"
    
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
        st.session_state[self.started_key] = time.time()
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
        self._keep_seconds()
        st.session_state[self.job_key] = None
        st.rerun()

    # How long each job took, {job: seconds}. A failed job leaves the time of
    # the result that is still on the page.
    def _keep_seconds(self):
        messages = st.session_state.get(self.messages_key) or []
        started = st.session_state.get(self.started_key)
        if started is None or any(kind == "error" for kind, _ in messages):
            return
        seconds = dict(st.session_state.get(self.seconds_key) or {})
        seconds[st.session_state[self.job_key]] = time.time() - started
        st.session_state[self.seconds_key] = seconds

    # Drawn with a job's result, where its timer was while it ran.
    def show_job_time(self, job="run"):
        seconds = (st.session_state.get(self.seconds_key) or {}).get(job)
        if seconds is not None:
            show_seconds(seconds)
