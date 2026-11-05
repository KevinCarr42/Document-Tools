import sys

from src import summary_cli


def test_main_writes_summary_and_emits_progress(tmp_path, monkeypatch, capsys):
    target = tmp_path / "doc.docx"
    target.write_bytes(b"docx-bytes")
    out = tmp_path / "summary.txt"
    
    captured = {}
    
    def fake_summarize(target_bytes, prompt_name, db_path=None, progress_callback=None, model_name=None,
                       model_mode=None):
        captured["target_bytes"] = target_bytes
        captured["prompt_name"] = prompt_name
        progress_callback(1, 1)
        return "CLI SUMMARY TEXT"
    
    monkeypatch.setattr(summary_cli, "summarize_bytes", fake_summarize)
    monkeypatch.setattr(sys, "argv", [
        "summary_cli", str(target),
        "--prompt-name", "summary_plain_language",
        "--summary-out", str(out),
    ])
    
    summary_cli.main()
    
    assert out.read_text(encoding="utf-8") == "CLI SUMMARY TEXT"
    assert captured["target_bytes"] == b"docx-bytes"
    assert captured["prompt_name"] == "summary_plain_language"
    # The progress callback must reach stdout so the parent process can parse it.
    assert "PROGRESS 1/1" in capsys.readouterr().out
