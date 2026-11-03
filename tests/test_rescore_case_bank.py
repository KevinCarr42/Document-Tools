import csv
import json
import sys

import pytest

from scripts import rescore_case_bank
from scripts.run_case_bank import RESULT_FIELDS, build_docx

CASE = {
    "id": "case001", "type": "seeded", "category": "spelling", "direction": "en-fr",
    "source": ["The cod stock is stable."], "target": ["Le stock de morue est stabe."],
    "error": "stabe", "corrections": ["stable"],
}


def write_results(path, rows):
    with path.open("w", encoding="utf-8", newline="") as results_file:
        writer = csv.DictWriter(results_file, fieldnames=RESULT_FIELDS)
        writer.writeheader()
        writer.writerows({field: row.get(field, "") for field in RESULT_FIELDS} for row in rows)


def run_rescore(tmp_path, monkeypatch, cases, rows, outputs):
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    for label, text in outputs.items():
        (out_dir / f"{label}.docx").write_bytes(build_docx([text]))
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(json.dumps(cases), encoding="utf-8")
    results_path = tmp_path / "results.csv"
    write_results(results_path, rows)
    rescored_path = tmp_path / "rescored.csv"
    monkeypatch.setattr(sys, "argv", [
        "rescore_case_bank", "--cases", str(cases_path), "--results", str(results_path),
        "--out-dir", str(out_dir), "--rescored", str(rescored_path),
    ])
    rescore_case_bank.main()
    with rescored_path.open(encoding="utf-8", newline="") as rescored_file:
        return {row["run"]: row for row in csv.DictReader(rescored_file)}


class TestMain:
    def test_added_correction_turns_run_into_a_fix_and_keeps_costs(self, tmp_path, monkeypatch):
        rows = [
            {"run": "M0_case001_r1", "case": "case001", "status": "ok", "fixed": "False"},
            {"run": "M1_case001_r1", "case": "case001", "status": "ok", "fixed": "False",
             "span_edited": "True", "cost_cad": "0.0123"},
        ]
        outputs = {"M0_case001_r1": "Le stock de morue est stabe.",
                   "M1_case001_r1": "Le stock de morue est stable."}
        rescored = run_rescore(tmp_path, monkeypatch, [CASE], rows, outputs)
        assert rescored["M1_case001_r1"]["fixed"] == "True"
        assert rescored["M1_case001_r1"]["cost_cad"] == "0.0123"
        assert rescored["M0_case001_r1"]["fixed"] == "False"

    def test_failed_run_is_copied_unchanged(self, tmp_path, monkeypatch):
        rows = [
            {"run": "M0_case001_r1", "case": "case001", "status": "ok", "fixed": "False"},
            {"run": "M1_case001_r1", "case": "case001", "status": "ValueError", "fixed": ""},
        ]
        rescored = run_rescore(tmp_path, monkeypatch, [CASE], rows, {"M0_case001_r1": "Le stock de morue est stabe."})
        assert rescored["M1_case001_r1"]["status"] == "ValueError"
        assert rescored["M1_case001_r1"]["fixed"] == ""

    def test_refuses_to_overwrite_original_results(self, tmp_path, monkeypatch):
        results_path = tmp_path / "results.csv"
        write_results(results_path, [])
        monkeypatch.setattr(sys, "argv", [
            "rescore_case_bank", "--cases", str(tmp_path / "cases.json"), "--results", str(results_path),
            "--out-dir", str(tmp_path), "--rescored", str(results_path),
        ])
        with pytest.raises(SystemExit, match="must differ"):
            rescore_case_bank.main()
