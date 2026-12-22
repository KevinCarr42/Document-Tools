import copy
import io
import json
import re
import sys
from pathlib import Path

import pytest
from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml.ns import qn

from src import format_cli
from src.formatting import rule_types
from src.formatting.definitions import DefinitionRepository, import_bundle, validate
from src.formatting.report import counts, essential_problems, render_text, to_records
from src.formatting.rule_types import RULE_TYPES, RuleType, _replace_in_paragraph, rule_problems
from src.formatting.runner import build_context, run_workflow
from src.i18n import TRANSLATIONS
from tests.test_formatting_layout import (
    CITATION_EN, FILL_EN, LAYOUT, LISTS, ROOT, SEED, _fill, _save, _template,
)

VALID_ISBN = "978-0-660-12345-5"


def _text(value):
    return {"en": value, "fr": value}


def _rule(key, rule_type, settings=None, mode="check", **extra):
    rule = {"key": key, "type": rule_type, "mode": mode, "title": _text(key), "settings": settings or {}}
    rule.update(extra)
    return rule


def _workflow(rules, **stage_extra):
    stage = {"key": "main", "name": _text("Main"), "rules": rules}
    stage.update(stage_extra)
    return {"name": _text("Test workflow"), "second_document": "none", "stages": [stage]}


def _document(lines):
    document = Document()
    for line in lines:
        if line == "<page>":
            document.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        else:
            document.add_paragraph(line)
    return _save(document)


def _check(rule_type, settings, context):
    return RULE_TYPES[rule_type].run(context, settings)


def _messages(result):
    return [finding.message for finding in result.findings]


def _inputs_context(**inputs):
    layout = {"facts": [{"key": key, "method": "user_input"} for key in inputs]}
    return build_context(_document(["A memo."]), layout, inputs=inputs)


@pytest.fixture(scope="module")
def filled_bytes():
    return _fill(_template("en"), FILL_EN, CITATION_EN)


@pytest.fixture(scope="module")
def filled(filled_bytes):
    return build_context(filled_bytes, LAYOUT, LISTS)


@pytest.fixture(scope="module")
def blank():
    return build_context(_template("en"), LAYOUT, LISTS)


@pytest.fixture(scope="module")
def memo():
    return build_context(_document(["Just a memo."]), LAYOUT, LISTS)


SMALL = [
    "TABLE OF CONTENTS", "ABSTRACT\tvi", "INTRODUCTION\t1", "<page>",
    "ABSTRACT", "First line of the abstract.", "Second line of the abstract.",
    "RÉSUMÉ", "Texte du résumé.", "<page>",
    "INTRODUCTION", "Body text.",
]


@pytest.fixture(scope="module")
def small():
    return build_context(_document(SMALL), LAYOUT, LISTS)


class TestTextPresent:
    def test_text_with_a_value_filled_in(self, filled):
        settings = {"region": "abstract", "text": "Can. Tech. Rep. Fish. Aquat. Sci. {report_number_cover}:"}
        assert _check("text_present", settings, filled).status == "pass"

    def test_missing_text_shows_the_closest_line(self, small):
        result = _check("text_present", {"region": "abstract", "text": "First line of the abstracts."}, small)
        assert result.status == "fail"
        assert _messages(result) == ["formatting.text_missing_closest"]
        assert result.findings[0].excerpt == "First line of the abstract."

    def test_missing_text_with_nothing_close(self, small):
        result = _check("text_present", {"region": "abstract", "text": "Zebra crossing"}, small)
        assert _messages(result) == ["formatting.text_missing"]

    def test_text_chosen_by_document_language(self, filled):
        settings = {"region": "colophon_page", "text": {"en": "Correct citation", "fr": "On doit citer"}}
        assert _check("text_present", settings, filled).status == "pass"

    def test_any_of_several_texts(self, small):
        settings = {"region": "abstract", "text": ["Zebra crossing", "Second line"], "require": "any"}
        assert _check("text_present", settings, small).status == "pass"
        settings["require"] = "all"
        assert _check("text_present", settings, small).status == "fail"

    def test_text_from_a_reference_list(self, filled):
        settings = {
            "region": "colophon_page", "list": "secondary_series",
            "where": {"key": "series", "language": "language"}, "column": "issn",
        }
        assert _check("text_present", settings, filled).status == "pass"

    def test_missing_region_and_missing_value_ask_for_a_look(self, memo, blank):
        result = _check("text_present", {"region": "abstract", "text": "x"}, memo)
        assert (result.status, _messages(result)) == ("check_this", ["formatting.region_not_found"])
        result = _check("text_present", {"region": "abstract", "text": "ISBN {isbn}"}, blank)
        assert (result.status, _messages(result)) == ("check_this", ["formatting.fact_not_found"])


class TestTextAbsent:
    def test_placeholders_left_in(self, filled, blank):
        settings = {"region": "colophon_page", "pattern": "X{4}"}
        assert _check("text_absent", settings, filled).status == "pass"
        result = _check("text_absent", settings, blank)
        assert result.status == "fail"
        assert result.findings[0].params == {"found": "XXXX"}

    def test_whole_word(self, small):
        settings = {"region": "abstract", "text": "abstracts", "whole_word": True}
        assert _check("text_absent", settings, small).status == "pass"
        settings["text"] = "abstract"
        assert _check("text_absent", settings, small).status == "fail"

    def test_in_a_value(self):
        context = _inputs_context(authors="Jane Doe and John Roe")
        assert _check("text_absent", {"value": "authors", "text": " and "}, context).status == "fail"
        assert _check("text_absent", {"value": "authors", "text": " et "}, context).status == "pass"

    def test_nothing_to_look_for_is_skipped(self, small):
        assert _check("text_absent", {"region": "abstract"}, small).status == "skipped"


class TestValuesEqual:
    def test_equal(self, filled):
        settings = {"values": ["title_cover", "title_title_page"]}
        assert _check("values_equal", settings, filled).status == "pass"

    def test_different_values_are_all_shown(self):
        context = _inputs_context(one="A Title", two="a title")
        result = _check("values_equal", {"values": ["one", "two"]}, context)
        assert result.status == "fail"
        assert [finding.excerpt for finding in result.findings] == ["A Title", "a title"]
        assert _check("values_equal", {"values": ["one", "two"], "ignore_case": True}, context).status == "pass"

    def test_ignore_punctuation_and_spaces(self):
        context = _inputs_context(one="Doe, J. and Roe, K.", two="Doe J and  Roe K")
        assert _check("values_equal", {"values": ["one", "two"], "ignore_punctuation": True}, context).status == "pass"
        context = _inputs_context(one="Fs 97-6/3245E-PDF", two="Fs97-6/3245E-PDF")
        assert _check("values_equal", {"values": ["one", "two"], "ignore_spaces": True}, context).status == "pass"

    def test_missing_value(self, blank):
        result = _check("values_equal", {"values": ["year_cover", "year_title_page"]}, blank)
        assert (result.status, _messages(result)) == ("check_this", ["formatting.fact_not_found"])


class TestValueIs:
    @pytest.mark.parametrize("value_format, good, bad", [
        ("isbn", VALID_ISBN, "978-0-660-12345-6"),
        ("isbn", "0-306-40615-2", "0-306-40615-3"),
        ("doi", "https://doi.org/10.82785/e9nr-2x91", "doi.org/10.82785/e9nr-2x91"),
        ("year", "2026", "202X"),
        ("number", "3245", "32a5"),
    ])
    def test_formats(self, value_format, good, bad):
        settings = {"value": "thing", "format": value_format}
        assert _check("value_is", settings, _inputs_context(thing=good)).status == "pass"
        result = _check("value_is", settings, _inputs_context(thing=bad))
        assert (result.status, _messages(result)) == ("fail", ["formatting.value_wrong_form"])

    def test_equals_another_value(self, filled):
        assert _check("value_is", {"value": "year_cover", "equals": "{copyright_year}"}, filled).status == "pass"
        result = _check("value_is", {"value": "year_cover", "equals": "1999"}, filled)
        assert result.findings[0].params == {"fact": "year cover", "expected": "1999", "found": "2026"}

    def test_pattern(self, filled):
        assert _check("value_is", {"value": "catalogue_number", "pattern": r"E-PDF$"}, filled).status == "pass"
        assert _check("value_is", {"value": "catalogue_number", "pattern": r"F-PDF$"}, filled).status == "fail"

    def test_when_missing(self, blank):
        assert _check("value_is", {"value": "isbn", "format": "isbn"}, blank).status == "check_this"
        assert _check("value_is", {"value": "isbn", "format": "isbn", "when_missing": "pass"}, blank).status == "pass"
        assert _check("value_is", {"value": "isbn", "format": "isbn", "when_missing": "problem"}, blank).status == "fail"


class TestLookupMatch:
    SETTINGS = {
        "value": "issn", "list": "secondary_series",
        "where": {"key": "series", "language": "language"}, "column": "issn",
    }

    def test_matches_the_row_for_this_series_and_language(self, filled):
        assert _check("lookup_match", self.SETTINGS, filled).status == "pass"

    def test_french_document_uses_the_french_row(self):
        context = build_context(_template("fr"), LAYOUT, LISTS)
        assert _check("lookup_match", self.SETTINGS, context).status == "pass"

    def test_value_filled_into_the_list_text(self, filled):
        settings = dict(self.SETTINGS, value="catalogue_number", column="catalogue_number")
        assert _check("lookup_match", settings, filled).status == "pass"

    def test_wrong_value(self, filled):
        lists = copy.deepcopy(LISTS)
        for row in lists["secondary_series"]["rows"]:
            row["issn"] = "0000-0000"
        result = _check("lookup_match", self.SETTINGS, filled._replace(lists=lists))
        assert result.status == "fail"
        assert result.findings[0].params["expected"] == "0000-0000"

    def test_no_row(self, filled):
        lists = {"secondary_series": {"rows": []}}
        result = _check("lookup_match", self.SETTINGS, filled._replace(lists=lists))
        assert (result.status, _messages(result)) == ("check_this", ["formatting.no_list_row"])


class TestRegionPresent:
    def test_present_and_missing(self, filled, memo):
        assert _check("region_present", {"region": "resume"}, filled).status == "pass"
        result = _check("region_present", {"region": "resume"}, memo)
        assert (result.status, _messages(result)) == ("fail", ["formatting.region_not_found"])

    def test_own_page(self, filled, small):
        settings = {"region": "abstract", "separate_from": ["resume", "report_content"]}
        assert _check("region_present", settings, filled).status == "pass"
        result = _check("region_present", settings, small)
        assert _messages(result) == ["formatting.region_shares_page"]
        assert result.findings[0].params["other"] == {"en": "Résumé", "fr": "Résumé"}


class TestOrder:
    def test_regions(self, small):
        assert _check("order", {"regions": ["table_of_contents", "abstract", "resume"]}, small).status == "pass"
        result = _check("order", {"regions": ["resume", "abstract"]}, small)
        assert (result.status, _messages(result)) == ("fail", ["formatting.wrong_order"])

    def test_missing_regions_are_skipped_unless_asked(self, small):
        settings = {"regions": ["abstract", "list_of_tables", "resume"]}
        assert _check("order", settings, small).status == "pass"
        settings["skip_missing"] = False
        assert _check("order", settings, small).status == "check_this"

    def test_facts(self, filled):
        assert _check("order", {"facts": ["catalogue_number", "isbn", "issn"]}, filled).status == "pass"
        assert _check("order", {"facts": ["issn", "catalogue_number"]}, filled).status == "fail"


class TestPageNumbering:
    def test_title_page_counts_but_does_not_show(self, filled):
        assert _check("page_numbering", {"region": "title_page", "shown": False}, filled).status == "pass"
        result = _check("page_numbering", {"region": "title_page", "shown": True}, filled)
        assert _messages(result) == ["formatting.page_number_hidden"]

    def test_front_matter_is_roman(self, filled):
        settings = {"region": "colophon_page", "shown": True, "label": "ii", "format": "roman"}
        assert _check("page_numbering", settings, filled).status == "pass"
        result = _check("page_numbering", {"region": "abstract", "format": "arabic"}, filled)
        assert _messages(result) == ["formatting.page_number_not_arabic"]

    def test_content_starts_at_one(self, filled):
        settings = {"region": "report_content", "shown": True, "label": "1", "format": "arabic", "through_end": True}
        assert _check("page_numbering", settings, filled).status == "pass"
        result = _check("page_numbering", {"region": "report_content", "label": "2", "format": "roman"}, filled)
        assert _messages(result) == ["formatting.page_number_wrong", "formatting.page_number_not_roman"]

    def test_lowercase_roman(self, filled, filled_bytes):
        settings = {"region": "abstract", "format": "lower_roman"}
        assert _check("page_numbering", settings, filled).status == "pass"
        document = Document(io.BytesIO(filled_bytes))
        for section in document.sections:
            number_type = section._sectPr.find(qn("w:pgNumType"))
            if number_type is not None and number_type.get(qn("w:fmt")) == "lowerRoman":
                number_type.set(qn("w:fmt"), "upperRoman")
        buffer = io.BytesIO()
        document.save(buffer)
        upper = build_context(buffer.getvalue(), LAYOUT, LISTS)
        assert _check("page_numbering", {"region": "abstract", "format": "roman"}, upper).status == "pass"
        result = _check("page_numbering", settings, upper)
        assert _messages(result) == ["formatting.page_number_not_lower_roman"]

    def test_continues(self, filled):
        assert _check("page_numbering", {"region": "abstract", "continues": True}, filled).status == "pass"
        result = _check("page_numbering", {"region": "report_content", "continues": True}, filled)
        assert _messages(result) == ["formatting.page_number_restarts"]

    def test_only_if_shown(self, filled):
        settings = {"region": "title_page", "label": "i", "only_if_shown": True}
        assert _check("page_numbering", settings, filled).status == "pass"

    def test_through_end_counts_pages_without_a_number(self, filled):
        result = _check("page_numbering", {"region": "cover_page", "through_end": True}, filled)
        assert result.findings[0].params["count"] == 3


class TestWordCount:
    def test_limits(self, small):
        assert _check("word_count", {"region": "abstract", "min": 5, "max": 20}, small).status == "pass"
        result = _check("word_count", {"region": "abstract", "max": 5}, small)
        assert result.status == "fail"
        assert result.findings[0].params["count"] == 10

    def test_skip_paragraphs(self, small):
        result = _check("word_count", {"region": "abstract", "max": 2, "skip_paragraphs": 1}, small)
        assert result.findings[0].params["count"] == 5


class TestToc:
    def test_headings_listed(self, small):
        settings = {"region": "table_of_contents", "headings_in": ["abstract", "report_content"]}
        assert _check("toc", settings, small).status == "pass"

    def test_heading_missing_from_contents(self):
        lines = [line for line in SMALL if line != "ABSTRACT\tvi"]
        context = build_context(_document(lines), LAYOUT, LISTS)
        result = _check("toc", {"region": "table_of_contents", "headings_in": ["abstract"]}, context)
        assert (result.status, _messages(result)) == ("fail", ["formatting.toc_heading_missing"])
        assert result.findings[0].excerpt == "ABSTRACT"

    def test_plain_text_entries_are_not_links(self, small):
        result = _check("toc", {"region": "table_of_contents", "linked": True}, small)
        assert _messages(result) == ["formatting.toc_not_linked"]
        assert result.findings[0].params == {"count": 2}

    def test_no_contents_is_skipped(self, memo):
        assert _check("toc", {"region": "table_of_contents"}, memo).status == "skipped"


class TestMatchesReference:
    REFERENCE = "First line of the abstract.\nSecond line of the abstract."

    def _run(self, small, **settings):
        settings = dict({"region": "abstract", "ignore": "^ABSTRACT$"}, **settings)
        return _check("matches_reference", settings, small)

    def test_same_text(self, small):
        assert self._run(small, text=self.REFERENCE).status == "pass"

    def test_spacing_is_ignored_unless_exact(self, small):
        spaced = self.REFERENCE.replace("First line", "First  line")
        assert self._run(small, text=spaced).status == "pass"
        assert self._run(small, text=self.REFERENCE.upper()).status == "fail"
        assert self._run(small, text=self.REFERENCE.upper(), strictness="ignore_case").status == "pass"

    def test_changed_line(self, small):
        result = self._run(small, text=self.REFERENCE.replace("Second", "Other"))
        assert _messages(result) == ["formatting.reference_differs"]
        assert result.findings[0].params == {"expected": "Other line of the abstract."}
        assert result.findings[0].excerpt == "Second line of the abstract."

    def test_missing_and_extra_lines(self, small):
        result = self._run(small, text=self.REFERENCE + "\nThird line.")
        assert _messages(result) == ["formatting.reference_missing"]
        result = self._run(small, text="First line of the abstract.")
        assert _messages(result) == ["formatting.reference_extra"]
        assert self._run(small, text="First line of the abstract.", allow_extra=True).status == "pass"

    def test_heading_is_part_of_the_region(self, small):
        result = _check("matches_reference", {"region": "abstract", "text": self.REFERENCE}, small)
        assert [finding.excerpt for finding in result.findings] == ["ABSTRACT"]


class TestMatchesTemplate:
    REFERENCE = TestMatchesReference.REFERENCE

    def _context(self, templates, inputs=None):
        layout = dict(LAYOUT, facts=[{"key": "kind", "method": "user_input", "input": "kind"}])
        return build_context(_document(SMALL), layout, LISTS, inputs={"kind": "tech"} if inputs is None else inputs,
                             templates=templates)

    def test_the_template_text_is_used_without_the_heading(self):
        context = self._context({"tech": {"en": {"regions": {"abstract": self.REFERENCE}}}})
        assert _check("matches_reference", {"region": "abstract", "template": "kind"}, context).status == "pass"
        changed = {"tech": {"en": {"regions": {"abstract": self.REFERENCE.replace("Second", "Other")}}}}
        result = _check("matches_reference", {"region": "abstract", "template": "kind"}, self._context(changed))
        assert _messages(result) == ["formatting.reference_differs"]

    def test_ignored_lines_are_left_out_of_the_template_too(self):
        context = self._context({"tech": {"en": {"regions": {"abstract": self.REFERENCE + "\n© 2026"}}}})
        settings = {"region": "abstract", "template": "kind", "ignore": "^©"}
        assert _check("matches_reference", settings, context).status == "pass"

    def test_the_text_stands_in_until_a_template_is_uploaded(self):
        settings = {"region": "abstract", "template": "kind", "text": self.REFERENCE, "ignore": "^ABSTRACT$"}
        assert _check("matches_reference", settings, self._context({})).status == "pass"

    def test_no_template_and_nothing_to_stand_in(self):
        result = _check("matches_reference", {"region": "abstract", "template": "kind"}, self._context({}))
        assert result.status == "check_this"
        assert _messages(result) == ["formatting.no_template_text"]
        result = _check("matches_reference", {"region": "abstract", "template": "kind"}, self._context({}, inputs={}))
        assert _messages(result) == ["formatting.fact_not_found"]


class TestReplaceText:
    def test_match_across_runs_keeps_other_text(self):
        document = Document()
        paragraph = document.add_paragraph()
        for text in ("The RES", "UME of", " the report"):
            paragraph.add_run(text)
        count = _replace_in_paragraph(paragraph._p, re.compile("RESUME"), "RÉSUMÉ")
        assert count == 1
        assert [run.text for run in paragraph.runs] == ["The RÉSUMÉ", " of", " the report"]

    def test_several_matches_and_nothing_to_do(self):
        document = Document()
        paragraph = document.add_paragraph("colour and colour")
        assert _replace_in_paragraph(paragraph._p, re.compile("colour"), "color") == 2
        assert paragraph.text == "color and color"
        assert _replace_in_paragraph(paragraph._p, re.compile("color"), "color") == 0

    def test_heading_is_corrected_in_the_document(self):
        lines = ["ABSTRACT", "Text.", "RESUME", "Le resume du rapport."]
        definition = _workflow([
            _rule("accents", "replace_text", {"region": "resume", "find": "RESUME", "replace": "RÉSUMÉ", "in": "heading"}, mode="fix"),
            _rule("heading", "value_is", {"value": "resume_heading", "equals": "RÉSUMÉ"}),
        ])
        docx_bytes, outcomes, context = run_workflow(definition, LAYOUT, _document(lines), lists=LISTS)
        assert [outcome.status for outcome in outcomes] == ["fixed", "pass"]
        assert outcomes[0].findings[0].params["count"] == 1
        paragraphs = [paragraph.text for paragraph in Document(io.BytesIO(docx_bytes)).paragraphs]
        assert paragraphs == ["ABSTRACT", "Text.", "RÉSUMÉ", "Le resume du rapport."]

    def test_nothing_to_replace_passes_and_leaves_the_file_alone(self):
        original = _document(["ABSTRACT", "Text.", "RÉSUMÉ", "Texte."])
        definition = _workflow([
            _rule("accents", "replace_text", {"region": "resume", "find": "RESUME", "replace": "RÉSUMÉ"}, mode="fix"),
        ])
        docx_bytes, outcomes, _ = run_workflow(definition, LAYOUT, original, lists=LISTS)
        assert [outcome.status for outcome in outcomes] == ["pass"]
        assert docx_bytes == original


class TestRunPass:
    def test_changed_document_is_read_again(self, monkeypatch):
        replaced = _document(["ABSTRACT", "Replaced by the pass."])
        monkeypatch.setitem(rule_types.PASSES, "cleanup", lambda context, settings: (replaced, 3))
        definition = _workflow([
            _rule("tidy", "run_pass", {"pass": "cleanup"}, mode="fix"),
            _rule("text", "text_present", {"region": "abstract", "text": "Replaced by the pass."}),
        ])
        docx_bytes, outcomes, _ = run_workflow(definition, LAYOUT, _document(["ABSTRACT", "Original."]), lists=LISTS)
        assert docx_bytes == replaced
        assert [outcome.status for outcome in outcomes] == ["fixed", "pass"]
        assert outcomes[0].findings[0].params == {"count": 3}

    def test_no_changes_passes(self, monkeypatch):
        monkeypatch.setitem(rule_types.PASSES, "cleanup", lambda context, settings: (b"ignored", 0))
        original = _document(["Text."])
        definition = _workflow([_rule("tidy", "run_pass", {"pass": "cleanup"}, mode="fix")])
        docx_bytes, outcomes, _ = run_workflow(definition, LAYOUT, original)
        assert (docx_bytes, outcomes[0].status) == (original, "pass")

    def test_unknown_pass_is_skipped(self):
        definition = _workflow([_rule("tidy", "run_pass", {"pass": "polish"}, mode="fix")])
        _, outcomes, _ = run_workflow(definition, LAYOUT, _document(["Text."]))
        assert outcomes[0].status == "skipped"

    @pytest.mark.parametrize("pass_key", ["cleanup", "localize", "finalize"])
    def test_real_passes_run_on_the_template(self, pass_key):
        definition = _workflow([_rule("tidy", "run_pass", {"pass": pass_key}, mode="fix")])
        docx_bytes, outcomes, context = run_workflow(definition, LAYOUT, _template("en"), lists=LISTS)
        assert outcomes[0].status in ("fixed", "pass")
        assert context.regions["colophon_page"].found
        Document(io.BytesIO(docx_bytes))


class TestRunner:
    def test_severity_and_manual(self, memo):
        definition = _workflow([
            _rule("a", "region_present", {"region": "abstract"}),
            _rule("b", "region_present", {"region": "abstract"}, severity="check_this"),
            _rule("c", "manual", mode="manual"),
        ])
        _, outcomes, _ = run_workflow(definition, LAYOUT, memo.docx_bytes, lists=LISTS)
        assert [outcome.status for outcome in outcomes] == ["problem", "check_this", "manual"]

    def test_applies_when(self, filled_bytes):
        definition = _workflow([
            _rule("english", "manual", mode="manual", applies_when={"language": "en"}),
            _rule("french", "manual", mode="manual", applies_when={"language": "fr"}),
            _rule("either", "manual", mode="manual", applies_when={"language": ["en", "fr"]}),
        ])
        _, outcomes, _ = run_workflow(definition, LAYOUT, filled_bytes, lists=LISTS)
        assert [outcome.rule["key"] for outcome in outcomes] == ["english", "either"]

    def test_applies_when_unknown_is_reported(self, memo):
        definition = _workflow([_rule("english", "manual", mode="manual", applies_when={"language": "en"})])
        _, outcomes, _ = run_workflow(definition, LAYOUT, memo.docx_bytes, lists=LISTS)
        assert (outcomes[0].status, outcomes[0].findings[0].message) == ("check_this", "formatting.applies_unknown")

    def test_off_rules_and_unselected_stages_are_left_out(self, memo):
        definition = _workflow([_rule("a", "manual", mode="manual"), _rule("b", "manual", mode="manual", off=True)])
        definition["stages"].append({"key": "other", "name": _text("Other"), "rules": [_rule("c", "manual", mode="manual")]})
        _, outcomes, _ = run_workflow(definition, LAYOUT, memo.docx_bytes)
        assert [outcome.rule["key"] for outcome in outcomes] == ["a", "c"]
        _, outcomes, _ = run_workflow(definition, LAYOUT, memo.docx_bytes, stage_keys=["other"])
        assert [outcome.rule["key"] for outcome in outcomes] == ["c"]

    def test_stage_skipped_when_its_region_is_missing(self, memo):
        definition = _workflow(
            [_rule("a", "word_count", {"region": "abstract", "max": 5})], skip_when_missing="abstract",
        )
        _, outcomes, _ = run_workflow(definition, LAYOUT, memo.docx_bytes)
        assert (outcomes[0].status, outcomes[0].findings[0].message) == ("skipped", "formatting.stage_region_missing")

    def test_stale_rules_are_skipped_not_raised(self, memo):
        definition = _workflow([
            _rule("a", "telepathy"),
            _rule("b", "word_count", mode="fix"),
            _rule("c", "word_count"),
        ])
        _, outcomes, _ = run_workflow(definition, LAYOUT, memo.docx_bytes)
        assert [outcome.findings[0].message for outcome in outcomes] == [
            "formatting.rule_unknown_type", "formatting.rule_wrong_mode", "formatting.rule_incomplete",
        ]
        assert {outcome.status for outcome in outcomes} == {"skipped"}

    def test_rule_that_raises_is_skipped(self, memo, monkeypatch):
        def explode(context, settings):
            raise RuntimeError("boom")
        monkeypatch.setitem(RULE_TYPES, "manual", RuleType("manual", ("manual",), [], set(), explode))
        definition = _workflow([_rule("a", "manual", mode="manual"), _rule("b", "region_present", {"region": "cover_page"})])
        _, outcomes, _ = run_workflow(definition, LAYOUT, memo.docx_bytes)
        assert [outcome.status for outcome in outcomes] == ["skipped", "pass"]
        assert outcomes[0].findings[0].params == {"error": "RuntimeError: boom"}

    def test_fixes_can_be_turned_off(self):
        original = _document(["ABSTRACT", "Text.", "RESUME", "Texte."])
        definition = _workflow([
            _rule("accents", "replace_text", {"region": "resume", "find": "RESUME", "replace": "RÉSUMÉ"}, mode="fix"),
            _rule("heading", "value_is", {"value": "resume_heading", "equals": "RÉSUMÉ"}),
        ])
        docx_bytes, outcomes, _ = run_workflow(definition, LAYOUT, original, lists=LISTS, apply_fixes=False)
        assert docx_bytes == original
        assert [(outcome.rule["key"], outcome.status) for outcome in outcomes] == [("heading", "problem")]

    def test_inputs_reach_the_facts(self):
        layout = {"facts": [{"key": "doi", "method": "user_input"}]}
        definition = _workflow([_rule("doi", "value_is", {"value": "doi", "format": "doi"})])
        _, outcomes, _ = run_workflow(definition, layout, _document(["Text."]), inputs={"doi": "https://doi.org/10.82785/e9nr-2x91"})
        assert outcomes[0].status == "pass"


AUTHOR_WORKFLOW = _workflow([
    _rule("accents", "replace_text", {"region": "resume", "find": "RESUME", "replace": "RÉSUMÉ", "in": "heading"}, mode="fix"),
    _rule("titles", "values_equal", {"values": ["title_cover", "title_title_page"]}),
    _rule("isbn", "value_is", {"value": "isbn", "format": "isbn"}, essential=True),
    _rule("issn", "lookup_match", {
        "value": "issn", "list": "secondary_series",
        "where": {"key": "series", "language": "language"}, "column": "issn",
    }),
    _rule("placeholders", "text_absent", {"region": "colophon_page", "pattern": "X{4}"}, severity="check_this"),
    _rule("figures", "manual", mode="manual", help={"en": "Look at every figure.", "fr": "Regardez chaque figure."}),
])


class TestReport:
    @pytest.fixture(scope="class")
    def outcomes(self, filled_bytes):
        _, outcomes, _ = run_workflow(AUTHOR_WORKFLOW, LAYOUT, filled_bytes, lists=LISTS)
        return outcomes

    def test_counts(self, outcomes):
        totals = counts(outcomes)
        assert (totals["pass"], totals["problem"], totals["manual"], totals["check_this"]) == (4, 1, 1, 0)
        assert [outcome.rule["key"] for outcome in essential_problems(outcomes)] == ["isbn"]

    def test_records_are_json(self, outcomes):
        records = json.loads(json.dumps(to_records(outcomes)))
        isbn = next(record for record in records if record["rule"] == "isbn")
        assert (isbn["stage"], isbn["status"], isbn["essential"]) == ("main", "problem", True)
        assert isbn["findings"][0]["message"] == "formatting.value_wrong_form"

    def test_text_report_in_each_language(self, outcomes):
        english = render_text(AUTHOR_WORKFLOW, outcomes, "en")
        assert "4 passed · 0 to check · 1 problems · 1 to confirm by hand" in english
        assert "[PROBLEM] Not met: isbn" in english
        assert "The isbn is not in the expected form." in english
        assert "Found: 978-0-660-12345-6" in english
        assert "Look at every figure." in english
        french = render_text(AUTHOR_WORKFLOW, outcomes, "fr")
        assert "Trouvé : 978-0-660-12345-6" in french
        assert "Regardez chaque figure." in french

    def test_region_labels_follow_the_report_language(self, memo):
        definition = _workflow([_rule("a", "region_present", {"region": "table_of_contents"})])
        _, outcomes, _ = run_workflow(definition, LAYOUT, memo.docx_bytes)
        assert "Could not find the Table of contents." in render_text(definition, outcomes, "en")
        assert "Impossible de trouver : Table des matières." in render_text(definition, outcomes, "fr")


class TestTranslations:
    def _used(self):
        used = set()
        for name in (
                "formatting/rule_types.py", "formatting/runner.py", "formatting/report.py",
                "formatting/comments.py", "formatting/changes.py", "views/format_report.py",
        ):
            source = (ROOT / "src" / name).read_text(encoding="utf-8")
            used.update(re.findall(r"""["'](formatting\.\w+)["']""", source))
        return used

    def test_every_message_exists_in_both_languages_with_the_same_values(self):
        used = self._used()
        assert used
        for key in used:
            english = TRANSLATIONS["en"][key]
            french = TRANSLATIONS["fr"][key]
            assert set(re.findall(r"\{(\w+)\}", english)) == set(re.findall(r"\{(\w+)\}", french)), key

    def test_no_unused_messages(self):
        used = self._used()
        assert [key for key in TRANSLATIONS["en"] if key.startswith("formatting.") and key not in used] == []


class TestValidation:
    def test_rule_problems(self):
        assert rule_problems(_rule("a", "word_count", {"region": "abstract"})) == []
        assert rule_problems(_rule("a", "telepathy")) == [("formatting.rule_unknown_type", {"type": "telepathy"})]
        assert rule_problems(_rule("a", "manual")) == [("formatting.rule_wrong_mode", {"type": "manual"})]
        assert rule_problems(_rule("a", "lookup_match", {"value": "issn"})) == [
            ("formatting.rule_incomplete", {"setting": "list"}),
            ("formatting.rule_incomplete", {"setting": "where"}),
            ("formatting.rule_incomplete", {"setting": "column"}),
        ]

    def test_workflow_validation_names_the_missing_setting(self):
        problems = validate("workflow", _workflow([_rule("a", "word_count")]), known_rule_types=set(RULE_TYPES))
        assert problems == ["The rule 'a' is missing its 'region' setting."]
        problems = validate("workflow", _workflow([_rule("a", "word_count", {"region": "x"}, mode="fix")]), known_rule_types=set(RULE_TYPES))
        assert problems == ["The rule 'a' can't be used as that kind of item."]

    def test_test_workflow_is_valid(self):
        assert validate("workflow", AUTHOR_WORKFLOW, known_rule_types=set(RULE_TYPES), known_lists=set(LISTS)) == []

    def test_publishing_checks_rule_types_by_default(self):
        repo = DefinitionRepository(":memory:")
        repo.save_draft("workflow", "wf", _workflow([_rule("a", "telepathy")]))
        with pytest.raises(Exception) as raised:
            repo.publish("workflow", "wf", note="x")
        assert "telepathy" in str(raised.value.problems)


def _bundle():
    bundle = copy.deepcopy(SEED)
    bundle["workflows"] = [{
        "slug": "test_author", "audience": "author", "publication_type": "secondary",
        "sort_order": 10, "body": AUTHOR_WORKFLOW,
    }]
    return bundle


class TestCommandLine:
    def _run(self, monkeypatch, arguments):
        monkeypatch.setattr(sys, "argv", ["format_cli"] + [str(argument) for argument in arguments])
        monkeypatch.setattr(format_cli, "configure_logging", lambda: None)
        format_cli.main()

    def test_runs_a_workflow_from_a_bundle(self, tmp_path, monkeypatch, filled_bytes):
        document = Document(io.BytesIO(filled_bytes))
        for paragraph in document.paragraphs:
            if paragraph.text.startswith("RÉSUMÉ"):
                paragraph.runs[0].text = "RESUME"
                for run in paragraph.runs[1:]:
                    run.text = ""
        (tmp_path / "in.docx").write_bytes(_save(document))
        (tmp_path / "bundle.json").write_text(json.dumps(_bundle()), encoding="utf-8")
        self._run(monkeypatch, [
            tmp_path / "in.docx", "--workflow", "test_author", "--bundle", tmp_path / "bundle.json",
            "--output", tmp_path / "out.docx", "--results-out", tmp_path / "results.json",
            "--report-out", tmp_path / "report.txt", "--lang", "fr",
        ])
        records = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))["records"]
        assert [record["status"] for record in records] == ["fixed", "pass", "problem", "pass", "pass", "manual"]
        assert "Regardez chaque figure." in (tmp_path / "report.txt").read_text(encoding="utf-8")
        headings = [paragraph.text for paragraph in Document(str(tmp_path / "out.docx")).paragraphs]
        assert "RÉSUMÉ" in headings and "RESUME" not in headings

    def test_runs_a_published_workflow_from_the_database(self, tmp_path, monkeypatch, filled_bytes):
        db_path = str(tmp_path / "format.db")
        import_bundle(db_path, _bundle(), author="test")
        definitions = DefinitionRepository(db_path)
        definitions.publish("reference_list", "secondary_series", note="test")
        definitions.publish("publication_type", "secondary", note="test")
        definitions.publish("workflow", "test_author", note="test")
        (tmp_path / "in.docx").write_bytes(filled_bytes)
        self._run(monkeypatch, [
            tmp_path / "in.docx", "--workflow", "test_author", "--db", db_path,
            "--stages", "main", "--no-fixes", "--results-out", tmp_path / "results.json",
            "--report-out", tmp_path / "report.txt",
        ])
        records = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))["records"]
        assert [record["rule"] for record in records] == ["titles", "isbn", "issn", "placeholders", "figures"]

    def test_unknown_workflow(self, tmp_path, monkeypatch, filled_bytes):
        (tmp_path / "in.docx").write_bytes(filled_bytes)
        (tmp_path / "bundle.json").write_text(json.dumps(_bundle()), encoding="utf-8")
        with pytest.raises(ValueError):
            self._run(monkeypatch, [tmp_path / "in.docx", "--workflow", "nope", "--bundle", tmp_path / "bundle.json"])
