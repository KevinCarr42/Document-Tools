from src.page_state import (
    DOWNLOAD_KEYS,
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
    
    def test_every_uploader_page_has_result_keys(self):
        assert set(PAGE_UPLOADER_KEYS) <= set(PAGE_RESULT_KEYS)
