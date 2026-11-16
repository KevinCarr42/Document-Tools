import io

import pytest
from docx import Document
from streamlit.testing.v1 import AppTest

from src.formatting.comments import AUTHOR, add_comments
from src.formatting.definitions import load_workflow, seed_bundle
from src.formatting.report import run_record, to_records
from src.formatting.rule_types import Finding
from src.formatting.runner import Outcome, run_workflow
from src.i18n import TRANSLATIONS
from src.page_state import PAGE_RESULT_KEYS
from src.repositories import FormatRunRepository
from src.views import translate_format
from tests.test_formatting_csas import SEED as CSAS_SEED
from tests.test_formatting_processing import PAGE, SEED, staff_db  # noqa: F401
from tests.test_formatting_rules import _rule, _workflow
from tests.test_formatting_seed import _good_document


def _text(english, french):
    return {"en": english, "fr": french}


def _outcome(status, title, findings):
    rule = {"key": title.lower().replace(" ", "_"), "title": _text(title, title + " (fr)")}
    return Outcome({"key": "main"}, rule, status, findings)


def _document():
    document = Document()
    document.add_paragraph("INTRODUCTION")
    document.add_paragraph("The catch in 2020 was higher than expected:")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Participants of the meeting"
    table.rows[0].cells[1].text = "Role"
    document.add_paragraph()
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _comments(docx_bytes):
    return [(comment.author, comment.text) for comment in Document(io.BytesIO(docx_bytes)).comments]


class TestComments:
    def test_a_finding_is_a_comment_on_its_paragraph(self):
        outcomes = [_outcome("problem", "No punctuation after headings", [
            Finding("formatting.heading_punctuation", {}, "The catch in 2020 was higher than expected:"),
        ])]
        commented, placed, unplaced = add_comments(_document(), outcomes, "en")
        assert (placed, unplaced) == (1, 0)
        assert _comments(commented) == [
            (AUTHOR, "Problem — No punctuation after headings\nThis heading ends with punctuation."),
        ]
        document = Document(io.BytesIO(commented))
        marked = [
            paragraph.text for paragraph in document.paragraphs
            if paragraph._p.xpath(".//w:commentRangeStart")
        ]
        assert marked == ["The catch in 2020 was higher than expected:"]

    def test_french_and_a_paragraph_in_a_table(self):
        outcomes = [_outcome("check_this", "Tables have captions", [
            Finding("formatting.el_table_no_caption", {}, "Participants of the meeting"),
        ])]
        commented, placed, _ = add_comments(_document(), outcomes, "fr")
        assert placed == 1
        assert _comments(commented)[0][1] == "À vérifier — Tables have captions (fr)\nCe tableau n'a pas de légende."

    def test_a_shortened_quote_is_still_placed(self):
        outcomes = [_outcome("problem", "Rule", [Finding("formatting.heading_punctuation", {}, "The catch in 2020 was hig…")])]
        assert add_comments(_document(), outcomes, "en")[1:] == (1, 0)

    def test_what_cannot_be_placed_is_listed_at_the_top(self):
        outcomes = [
            _outcome("problem", "No watermark", [Finding("formatting.doc_watermark", {}, None)]),
            _outcome("problem", "Short quote", [Finding("formatting.heading_punctuation", {}, "2020")]),
            _outcome("check_this", "Not in the document", [Finding("formatting.heading_punctuation", {}, "Nowhere to be found")]),
        ]
        commented, placed, unplaced = add_comments(_document(), outcomes, "en")
        assert (placed, unplaced) == (0, 3)
        (author, text), = _comments(commented)
        assert text.startswith(TRANSLATIONS["en"]["formatting.comments_unplaced"])
        assert "Problem — No watermark\nThe document has a watermark." in text
        assert "Found: Nowhere to be found" in text

    def test_passes_fixes_and_ticks_are_not_comments(self):
        outcomes = [
            _outcome("pass", "Fine", []),
            _outcome("fixed", "Fixed", [Finding("formatting.replaced", {"count": 1, "replace": "x", "region": "y"}, None)]),
            _outcome("manual", "Tick me", []),
            _outcome("skipped", "Skipped", [Finding("formatting.needs_second_document", {}, None)]),
        ]
        document = _document()
        commented, placed, unplaced = add_comments(document, outcomes, "en")
        assert (placed, unplaced) == (0, 0)
        assert _comments(commented) == []

    def test_on_a_real_run(self):
        document = Document()
        document.add_heading("INTRODUCTION", level=1)
        document.add_heading("Methods and materials:", level=2)
        buffer = io.BytesIO()
        document.save(buffer)
        layout = {"regions": [], "facts": []}
        definition = _workflow([_rule("a", "heading_structure", {"no_closing_punctuation": True})])
        checked, outcomes, _ = run_workflow(definition, layout, buffer.getvalue())
        commented, placed, unplaced = add_comments(checked, outcomes, "en")
        assert (placed, unplaced) == (1, 0)
        # The run itself would now report the comments it was given.
        definition = _workflow([_rule("a", "document_property", {"check": "no_comments"})])
        assert run_workflow(definition, layout, commented)[1][0].status == "problem"


def _record_run(db_path, usage_id, name="report.docx", app="staff"):
    definition, layout, lists = load_workflow(db_path, "secondary_author")
    _, outcomes, _ = run_workflow(definition, layout, _good_document(), lists=lists)
    stages = sorted({outcome.stage["key"] for outcome in outcomes})
    return FormatRunRepository(db_path).record(
        "secondary_author", 1, app, stages, name, run_record(to_records(outcomes), True), usage_id=usage_id,
    ), outcomes


def _format_page(usage_id="browser-1"):
    page = AppTest.from_file(PAGE, default_timeout=180)
    page.session_state["lang"] = "en"
    page.session_state["usage_id"] = usage_id
    return page.run()


class TestSavedRuns:
    def test_runs_are_listed_for_the_browser_that_made_them(self, staff_db):
        first, _ = _record_run(staff_db, "browser-1", "first.docx")
        second, _ = _record_run(staff_db, "browser-1", "second.docx")
        _record_run(staff_db, "browser-2")
        _record_run(staff_db, "browser-1", app="author")
        runs = FormatRunRepository(staff_db).recent_for("staff", "browser-1")
        assert [run.id for run in runs] == [second, first]
        assert FormatRunRepository(staff_db).recent_for("staff", "nobody") == []

    def test_nothing_is_shown_without_runs(self, staff_db):
        page = _format_page()
        assert not page.exception
        assert not [expander for expander in page.expander if expander.label.startswith("Earlier checks")]

    def test_a_run_is_reopened_with_its_ticks(self, staff_db):
        run_id, outcomes = _record_run(staff_db, "browser-1", "first.docx")
        manual = [outcome.rule["key"] for outcome in outcomes if outcome.status == "manual"]
        assert manual
        FormatRunRepository(staff_db).set_ticked(run_id, {manual[0]})

        page = _format_page()
        assert not page.exception
        assert [expander.label for expander in page.expander if expander.label.startswith("Earlier")] == ["Earlier checks (1)"]
        picker = page.selectbox(key="format_saved_run")
        assert picker.value is None
        picker.set_value(run_id).run()
        assert not page.exception
        boxes = {
            box.key.split("_tick_")[1]: box for box in page.checkbox
            if (box.key or "").startswith(f"format_saved_{run_id}_tick_")
        }
        assert set(boxes) == set(manual)
        assert [key for key, box in boxes.items() if box.value] == [manual[0]]

        boxes[manual[1]].check().run()
        assert set(FormatRunRepository(staff_db).get(run_id).results["ticked"]) == {manual[0], manual[1]}

    def test_another_browser_sees_nothing(self, staff_db):
        _record_run(staff_db, "browser-1")
        page = _format_page("browser-2")
        assert not [expander for expander in page.expander if expander.label.startswith("Earlier checks")]


@pytest.fixture
def translate_db(staff_db, monkeypatch):
    seed_bundle(staff_db, CSAS_SEED)
    monkeypatch.setattr(translate_format, "DB_PATH", staff_db)
    return staff_db


def _translate_check(job):
    import streamlit as st

    from src.page_state import PageState
    from src.views.translate_format import render_format_check

    page_state = PageState("translate")
    page_state.init()
    render_format_check(
        page_state, page_state.job_running(), st.session_state["job_name"],
        lambda: st.session_state["document"], "report.docx", second=st.session_state.get("second"),
    )
    page_state.show_job_messages()
    page_state.finish_job()


def _translate_view(job, **state):
    view = AppTest.from_function(_translate_check, args=(job,), default_timeout=180)
    view.session_state["lang"] = "en"
    view.session_state["job_name"] = job
    for key, value in state.items():
        view.session_state[key] = value
    return view.run()


class TestTranslatePage:
    def test_the_results_are_cleared_with_the_page(self):
        assert "translate_format_before" in PAGE_RESULT_KEYS["translate"]
        assert "translate_format_after" in PAGE_RESULT_KEYS["translate"]

    def test_which_workflows_each_check_offers(self, translate_db):
        before = translate_format._workflows("format_before")
        after = translate_format._workflows("format_after")
        assert "csas_pre_translation" in before and "secondary_author" in before
        assert list(after) == ["csas_final"]
        assert not set(before) & set(after)

    def test_nothing_is_drawn_without_workflows(self, tmp_path, monkeypatch):
        monkeypatch.setattr(translate_format, "DB_PATH", str(tmp_path / "empty.db"))
        view = _translate_view("format_before", document=b"")
        assert not view.exception
        assert not view.expander

    def test_a_check_before_translating(self, translate_db):
        view = _translate_view("format_before", document=_good_document(), translate_format_before_workflow="secondary_author")
        assert not view.exception
        assert view.expander[0].label == "Check the formatting before translating (optional)"
        view.button(key="translate_format_before_button").click().run()
        assert not view.exception
        result = view.session_state["translate_format_before"]
        assert result["slug"] == "secondary_author"
        # Report only: the document comes back as it went in.
        assert not [record for record in result["records"] if record["status"] == "fixed"]
        assert view.button(key="translate_format_before_button").label == "Check again"
        assert FormatRunRepository(translate_db).recent(1)[0].workflow_slug == "secondary_author"

    def test_the_comparison_gets_the_other_language(self, translate_db):
        document = _good_document()
        view = _translate_view("format_after", document=document, second=document)
        view.button(key="translate_format_after_button").click().run()
        assert not view.exception
        records = {record["rule"]: record for record in view.session_state["translate_format_after"]["records"]}
        assert records["ft_tables"]["status"] == "pass"

    def test_wording_exists_in_both_languages(self):
        for key in ("translate.format_before", "translate.format_before_help", "translate.format_after",
                    "translate.format_after_help", "format.download_commented", "format.saved_runs"):
            assert key in TRANSLATIONS["en"] and key in TRANSLATIONS["fr"]
