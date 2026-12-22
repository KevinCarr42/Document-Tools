import pytest

from src.page_state import (
    DOWNLOAD_KEYS,
    JOB_KEYS,
    PAGE_RESULT_KEYS,
    PAGE_UPLOADER_KEYS,
    PageState,
)


class FakeUpload:
    def __init__(self, file_id):
        self.file_id = file_id


class TestInit:
    def test_sets_absent_keys_to_none(self, fake_session_state):
        PageState("shrink").init()
        for key in PAGE_RESULT_KEYS["shrink"]:
            assert fake_session_state[key] is None
    
    def test_keeps_existing_values(self, fake_session_state):
        fake_session_state["shrunk_bytes"] = b"data"
        PageState("shrink").init()
        assert fake_session_state["shrunk_bytes"] == b"data"


class TestReset:
    def test_clears_every_result_key(self, fake_session_state):
        page_state = PageState("format")
        page_state.init()
        fake_session_state["formatted_bytes"] = b"data"
        page_state.reset()
        for key in PAGE_RESULT_KEYS["format"]:
            assert fake_session_state[key] is None


class TestResetIfNewUpload:
    def test_new_file_id_clears_results(self, fake_session_state):
        page_state = PageState("shrink")
        page_state.init()
        fake_session_state["shrunk_bytes"] = b"data"
        fake_session_state["shrunk_file_id"] = "old"
        page_state.reset_if_new_upload(FakeUpload("new"), "shrunk_file_id")
        assert fake_session_state["shrunk_bytes"] is None
    
    def test_same_file_id_keeps_results(self, fake_session_state):
        page_state = PageState("shrink")
        page_state.init()
        fake_session_state["shrunk_bytes"] = b"data"
        fake_session_state["shrunk_file_id"] = "same"
        page_state.reset_if_new_upload(FakeUpload("same"), "shrunk_file_id")
        assert fake_session_state["shrunk_bytes"] == b"data"
    
    def test_a_job_started_after_the_upload_is_kept(self, fake_session_state, monkeypatch):
        # Every rerun checks the upload again, and one of them runs the job.
        monkeypatch.setattr("streamlit.rerun", lambda: None)
        page_state = PageState("translate")
        page_state.init()
        page_state.reset_if_new_upload(FakeUpload("first"), "translated_file_id")
        page_state.start_job("translate")
        page_state.reset_if_new_upload(FakeUpload("first"), "translated_file_id")
        assert page_state.job_running("translate")
    
    def test_no_upload_keeps_results(self, fake_session_state):
        page_state = PageState("shrink")
        page_state.init()
        fake_session_state["shrunk_bytes"] = b"data"
        page_state.reset_if_new_upload(None, "shrunk_file_id")
        assert fake_session_state["shrunk_bytes"] == b"data"


class TestRegistryConsistency:
    # Guards against the kind of drift that left two format keys uncleared.
    def test_download_keys_are_all_declared_result_keys(self):
        declared = {key for keys in PAGE_RESULT_KEYS.values() for key in keys}
        assert DOWNLOAD_KEYS <= declared
    
    def test_job_keys_are_all_declared_result_keys(self):
        # Leaving a page pops its result keys; a job key outside them would
        # leave the page's controls disabled on return.
        declared = {key for keys in PAGE_RESULT_KEYS.values() for key in keys}
        assert JOB_KEYS <= declared
    
    def test_every_uploader_page_has_result_keys(self):
        assert set(PAGE_UPLOADER_KEYS) <= set(PAGE_RESULT_KEYS)


class TestJobs:
    @pytest.fixture
    def reruns(self, monkeypatch):
        calls = []
        monkeypatch.setattr("streamlit.rerun", lambda: calls.append(True))
        return calls
    
    def test_start_records_the_job_and_reruns(self, fake_session_state, reruns):
        page_state = PageState("translate")
        page_state.init()
        assert not page_state.job_running()
        page_state.start_job("proofread")
        assert page_state.job_running()
        assert page_state.job_running("proofread")
        assert not page_state.job_running("translate")
        assert reruns == [True]
    
    def test_finish_clears_the_job_and_reruns(self, fake_session_state, reruns):
        page_state = PageState("summary")
        page_state.init()
        page_state.start_job()
        page_state.finish_job()
        assert not page_state.job_running()
        assert reruns == [True, True]
    
    def test_finish_without_a_job_does_nothing(self, fake_session_state, reruns):
        page_state = PageState("summary")
        page_state.init()
        page_state.finish_job()
        assert reruns == []
    
    def test_the_time_a_job_took_is_kept(self, fake_session_state, reruns, monkeypatch):
        shown = []
        clock = iter([100.0, 142.4, 200.0, 265.0, 300.0, 301.0])
        monkeypatch.setattr("time.time", lambda: next(clock))
        monkeypatch.setattr("streamlit.caption", shown.append)
        fake_session_state["lang"] = "en"
        page_state = PageState("translate")
        page_state.init()
        page_state.show_job_time("translate")
        assert shown == []
        for job in ("translate", "proofread"):
            page_state.start_job(job)
            page_state.finish_job()
        page_state.show_job_time("translate")
        page_state.show_job_time("proofread")
        assert [text.split("Completed in ")[1] for text in shown] == ["42 s", "1 min 5 s"]
        # A job that failed keeps the time of the result still on the page.
        page_state.start_job("translate")
        page_state.report("error", "failed")
        page_state.finish_job()
        page_state.show_job_time("translate")
        assert shown[-1].endswith("42 s")

    def test_messages_wait_for_the_job_to_finish_and_show_once(self, fake_session_state, reruns, monkeypatch):
        shown = []
        monkeypatch.setattr("streamlit.error", shown.append)
        page_state = PageState("proofread")
        page_state.init()
        page_state.start_job()
        page_state.report("error", "failed")
        page_state.show_job_messages()
        assert shown == []
        page_state.finish_job()
        page_state.show_job_messages()
        page_state.show_job_messages()
        assert shown == ["failed"]
