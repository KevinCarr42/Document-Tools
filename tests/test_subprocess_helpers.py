import io

from src.subprocess_helpers import (
    _classify_subprocess_failure,
    _parse_progress,
    _write_source,
    release_upload,
)


class TestWriteSource:
    def test_writes_bytes(self, tmp_path):
        out = tmp_path / "out.bin"
        _write_source(b"hello", out)
        assert out.read_bytes() == b"hello"
    
    def test_writes_bytearray(self, tmp_path):
        out = tmp_path / "out.bin"
        _write_source(bytearray(b"hello"), out)
        assert out.read_bytes() == b"hello"
    
    def test_writes_memoryview(self, tmp_path):
        out = tmp_path / "out.bin"
        _write_source(memoryview(b"hello"), out)
        assert out.read_bytes() == b"hello"
    
    def test_writes_file_like_object(self, tmp_path):
        out = tmp_path / "out.bin"
        _write_source(io.BytesIO(b"streamed content"), out)
        assert out.read_bytes() == b"streamed content"
    
    def test_rewinds_file_like_before_copying(self, tmp_path):
        out = tmp_path / "out.bin"
        source = io.BytesIO(b"streamed content")
        source.read()  # advance to end; _write_source must seek(0) first
        _write_source(source, out)
        assert out.read_bytes() == b"streamed content"


class TestReleaseUpload:
    def test_no_op_for_object_without_file_id(self):
        # Plain objects (e.g. bytes) carry no file_id; release_upload returns quietly.
        release_upload(b"not an upload")
    
    def test_no_op_outside_a_streamlit_run(self):
        class FakeUpload:
            file_id = "abc123"
        
        # No active script run context, so the lookup short-circuits without error.
        release_upload(FakeUpload())


class TestParseProgress:
    def test_returns_done_total_for_a_valid_progress_line(self):
        assert _parse_progress("PROGRESS 3/10") == (3, 10)
    
    def test_zero_done_zero_total_is_valid(self):
        # The CLI may emit 0/0 before it knows the real total.
        assert _parse_progress("PROGRESS 0/0") == (0, 0)
    
    def test_returns_none_for_a_non_progress_line(self):
        assert _parse_progress("[info] starting work") is None
    
    def test_returns_none_when_payload_has_no_slash(self):
        assert _parse_progress("PROGRESS 3 of 10") is None
    
    def test_returns_none_when_done_is_non_numeric(self):
        assert _parse_progress("PROGRESS three/10") is None
    
    def test_returns_none_when_total_is_non_numeric(self):
        assert _parse_progress("PROGRESS 3/ten") is None
    
    def test_returns_none_for_an_empty_string(self):
        assert _parse_progress("") is None


class TestClassifySubprocessFailure:
    def test_too_large_message_becomes_value_error(self):
        result = _classify_subprocess_failure(
            "Document too large to proofread (5,200,000 chars; limit 5,000,000)."
        )
        assert isinstance(result, ValueError)
    
    def test_too_large_match_is_case_insensitive(self):
        result = _classify_subprocess_failure("Error: TOO LARGE for this tool")
        assert isinstance(result, ValueError)
    
    def test_other_failures_become_runtime_error(self):
        result = _classify_subprocess_failure("Traceback (most recent call last): ...")
        assert isinstance(result, RuntimeError)
        # ValueError is a subclass-free path here — make sure we didn't widen it.
        assert not isinstance(result, ValueError)
    
    def test_preserves_the_full_stderr_text(self):
        msg = "specific traceback with file paths and line numbers"
        result = _classify_subprocess_failure(msg)
        assert str(result) == msg
