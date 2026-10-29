import csv
import json
import sys

import pytest

from scripts import run_case_bank
from scripts.run_case_bank import normalize, plan_runs, score_run, usage_totals, word_span
from src import proofreader

SEEDED_CASE = {
    "id": "case001", "type": "seeded", "category": "terminology",
    "error": "stabe", "corrections": ["stable"],
}


class TestNormalize:
    def test_folds_nbsp_and_typographic_apostrophe(self):
        assert normalize("l’état : stable  ") == "l'état : stable"


class TestWordSpan:
    def test_returns_word_indices_of_phrase(self):
        assert word_span("the cod stock is stable", "stock is") == (2, 4)

    def test_missing_phrase_returns_none(self):
        assert word_span("the cod stock", "herring") is None


class TestScoreRun:
    def test_fix_in_error_span_is_not_collateral(self):
        scores = score_run(SEEDED_CASE, "the stock is stabe now", "the stock is stable now")
        assert scores["fixed"] is True
        assert scores["edited"] is True
        assert scores["other_edits"] == 0

    def test_edit_outside_error_span_counts_as_collateral(self):
        scores = score_run(SEEDED_CASE, "the stock is stabe now", "a stock is stabe today")
        assert scores["fixed"] is False
        assert scores["other_edits"] == 2
        assert scores["other_edit_words"] == 2

    def test_unmatched_edit_in_error_span_is_flagged(self):
        scores = score_run(SEEDED_CASE, "the stock is stabe now", "the stock is steady now")
        assert scores["fixed"] is False
        assert scores["span_edited"] is True
        assert scores["other_edits"] == 0

    def test_edit_outside_error_span_does_not_flag_span(self):
        scores = score_run(SEEDED_CASE, "the stock is stabe now", "a stock is stabe now")
        assert scores["span_edited"] is False

    def test_fix_with_reworded_context_counts(self):
        case = {"id": "case004", "type": "seeded", "error": "les modifications apportés aux réseaux",
                "corrections": ["les modifications apportées aux réseaux"]}
        scores = score_run(case, "ainsi les modifications apportés aux réseaux des estuaires",
                           "ainsi les modifications apportées aux systèmes estuariens")
        assert scores["fixed"] is True

    def test_single_word_fix_outside_error_span_does_not_count(self):
        case = {"id": "case005", "type": "seeded", "error": "ce qui le place", "corrections": ["ce qui la place"]}
        scores = score_run(case, "la biomasse ce qui le place au rang", "la la biomasse ce qui le place au rang")
        assert scores["fixed"] is False

    def test_restored_omission_with_other_word_order_counts(self):
        case = {"id": "case006", "type": "seeded", "error": "pour la population du lac",
                "corrections": ["pour la seule population du lac"]}
        scores = score_run(case, "visé pour la population du lac", "visé par la seule population du lac")
        assert scores["fixed"] is True

    def test_removed_addition_counts(self):
        case = {"id": "case007", "type": "seeded", "error": "the stock clearly increased",
                "corrections": ["the stock increased"]}
        scores = score_run(case, "since then the stock clearly increased a lot", "since then the stock has increased a lot")
        assert scores["fixed"] is True
        scores = score_run(case, "since then the stock clearly increased a lot", "since then the stock clearly rose a lot")
        assert scores["fixed"] is False

    def test_correction_already_present_elsewhere_is_not_a_fix(self):
        scores = score_run(SEEDED_CASE, "stable trend but stabe stock", "stable trend but stabe stock")
        assert scores["fixed"] is False
        assert scores["edited"] is False

    def test_clean_case_counts_every_edit(self):
        case = {"id": "case002", "type": "clean"}
        scores = score_run(case, "the stock is stable", "the stock remains stable")
        assert scores["fixed"] == ""
        assert scores["span_edited"] == ""
        assert scores["other_edits"] == 1
        assert scores["words"] == 4

    def test_trap_violated_when_protected_term_changes(self):
        case = {"id": "case003", "type": "trap", "protected": "Fisheries Act"}
        scores = score_run(case, "under the Fisheries Act", "under the fisheries law")
        assert scores["trap_violated"] is True

    def test_key_problem_when_error_missing_from_baseline(self):
        scores = score_run(SEEDED_CASE, "the stock is stable", "the stock is stable")
        assert scores["key_problem"] == "error text not in M0 output"


class TestPlanRuns:
    def test_repeat_set_gets_second_run_except_for_m0(self):
        cases = [{"id": "a", "repeat_set": True}, {"id": "b"}]
        runs = plan_runs(cases, ["M0", "M1"], include_repeats=True)
        labels = [(condition, case["id"], repeat) for condition, case, repeat in runs]
        assert labels == [("M0", "a", 1), ("M0", "b", 1), ("M1", "a", 1), ("M1", "a", 2), ("M1", "b", 1)]

    def test_no_repeats(self):
        runs = plan_runs([{"id": "a", "repeat_set": True}], ["M1"], include_repeats=False)
        assert len(runs) == 1


class TestUsageTotals:
    def test_sums_matching_run_after_offset_and_prices_calls(self, tmp_path):
        log_path = tmp_path / "usage.jsonl"
        old_line = json.dumps({"run": "M1_a_r1", "status": "ok", "model_key": "gpt-6-luna-low",
                               "input_tokens": 999})
        lines = [
            {"run": "M1_a_r1", "status": "ok", "model_key": "gpt-6.1-sol-low", "input_tokens": 1_000_000,
             "cached_input_tokens": 0, "output_tokens": 0, "latency_seconds": 1.5},
            {"run": "M1_a_r1", "status": "max_output_tokens", "model_key": "gpt-6.1-sol-low",
             "input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 1_000_000},
            {"run": "M1_a_r1", "status": "parse_failure"},
            {"run": "M2_a_r1", "status": "ok", "input_tokens": 5},
        ]
        log_text = old_line + "\n" + "".join(json.dumps(line) + "\n" for line in lines)
        log_path.write_bytes(log_text.encode("utf-8"))
        totals = usage_totals(log_path, len(old_line) + 1, "M1_a_r1")
        assert totals["calls"] == 2
        assert totals["failed_calls"] == 2
        assert totals["input_tokens"] == 1_000_000
        assert totals["latency_seconds"] == 1.5
        assert totals["cost_cad"] == pytest.approx(2.84 + 14.17)

    def test_missing_log_gives_zeros(self, tmp_path):
        totals = usage_totals(tmp_path / "absent.jsonl", 0, "M1_a_r1")
        assert totals["calls"] == 0 and totals["cost_cad"] == 0.0


class FakeLLM:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def __call__(self, name, msg, system=None, max_output_tokens=None, **kwargs):
        self.calls.append(name)
        return self.response


class TestMain:
    def _run(self, tmp_path, monkeypatch, seeded_db, extra_args=()):
        cases = [{
            "id": "case001", "type": "seeded", "category": "spelling", "direction": "en-fr",
            "source": ["The cod stock is stable."], "target": ["Le stock de morue est stabe."],
            "error": "stabe", "corrections": ["stable"], "repeat_set": True,
        }]
        cases_path = tmp_path / "cases.json"
        cases_path.write_text(json.dumps(cases), encoding="utf-8")
        results_path = tmp_path / "results.csv"
        monkeypatch.setenv("LLM_USAGE_LOG", str(tmp_path / "usage.jsonl"))
        monkeypatch.setattr(sys, "argv", [
            "run_case_bank", "--cases", str(cases_path), "--results", str(results_path),
            "--conditions", "M0", "M1", "--workflow", "target_only", "--db-path", seeded_db,
            "--out-dir", str(tmp_path / "out"), "--allow-unfrozen", *extra_args,
        ])
        run_case_bank.main()
        with results_path.open(encoding="utf-8", newline="") as results_file:
            return {row["run"]: row for row in csv.DictReader(results_file)}

    def test_scores_each_condition_and_resumes(self, tmp_path, monkeypatch, seeded_db):
        fake = FakeLLM("CHANGED\n[1] Le stock de morue est stable.\nCHANGES\n- stabe -> stable\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)

        rows = self._run(tmp_path, monkeypatch, seeded_db)
        assert set(rows) == {"M0_case001_r1", "M1_case001_r1", "M1_case001_r2"}
        assert rows["M0_case001_r1"]["fixed"] == "False"
        assert rows["M1_case001_r1"]["fixed"] == "True"
        assert rows["M1_case001_r1"]["other_edits"] == "0"
        assert rows["M1_case001_r1"]["model"] == "gpt-6-luna-low"
        assert (tmp_path / "out" / "M1_case001_r2.docx").exists()
        assert set(fake.calls) == {"gpt-6-luna-low"}

        calls_before = len(fake.calls)
        rows = self._run(tmp_path, monkeypatch, seeded_db)
        assert len(rows) == 3
        assert len(fake.calls) == calls_before

    def test_failed_run_is_recorded_not_raised(self, tmp_path, monkeypatch, seeded_db):
        monkeypatch.setattr(proofreader, "chat_with", FakeLLM("no sections here"))
        rows = self._run(tmp_path, monkeypatch, seeded_db, extra_args=["--no-repeats"])
        assert rows["M1_case001_r1"]["status"] == "ValueError"
        assert rows["M1_case001_r1"]["fixed"] == ""
        assert rows["M0_case001_r1"]["status"] == "ok"

    def test_refuses_to_run_without_a_run_manifest(self, tmp_path, monkeypatch, seeded_db):
        cases_path = tmp_path / "cases.json"
        cases_path.write_text(json.dumps([SEEDED_CASE]), encoding="utf-8")
        monkeypatch.setattr(sys, "argv", [
            "run_case_bank", "--cases", str(cases_path), "--results", str(tmp_path / "results.csv"),
            "--conditions", "M0", "--db-path", seeded_db,
        ])
        with pytest.raises(SystemExit, match="no run_manifest.json"):
            run_case_bank.main()
        assert not (tmp_path / "results.csv").exists()
