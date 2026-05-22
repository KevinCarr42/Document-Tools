import pytest

from src.pipeline import Step, run_pipeline


def _appending_step(key, suffix, summary):
    # A fake transform: appends `suffix` to the bytes, returns a fixed summary.
    return Step(key, lambda docx_bytes: (docx_bytes + suffix, summary), lambda summary, t: [key])


class TestRunPipeline:
    def test_threads_bytes_through_steps_in_order(self):
        steps = [_appending_step("a", b"-A", {}), _appending_step("b", b"-B", {})]
        result, _ = run_pipeline(b"doc", steps)
        assert result == b"doc-A-B"
    
    def test_collects_step_and_summary_pairs(self):
        steps = [_appending_step("a", b"-A", {"n": 1}), _appending_step("b", b"-B", {"n": 2})]
        _, results = run_pipeline(b"doc", steps)
        assert [(step.key, summary) for step, summary in results] == [("a", {"n": 1}), ("b", {"n": 2})]
    
    def test_empty_steps_returns_input_unchanged(self):
        result, results = run_pipeline(b"doc", [])
        assert result == b"doc"
        assert results == []
    
    def test_each_step_sees_the_previous_step_output(self):
        seen = []
        
        def record(docx_bytes):
            seen.append(docx_bytes)
            return docx_bytes, {}
        
        steps = [_appending_step("a", b"-A", {}), Step("b", record, lambda summary, t: [])]
        run_pipeline(b"doc", steps)
        assert seen == [b"doc-A"]
    
    def test_a_raising_step_aborts_the_run(self):
        def boom(docx_bytes):
            raise RuntimeError("step failed")
        
        steps = [_appending_step("a", b"-A", {}), Step("b", boom, lambda summary, t: [])]
        with pytest.raises(RuntimeError):
            run_pipeline(b"doc", steps)
