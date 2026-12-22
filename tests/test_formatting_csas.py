import io
import json
import re
import struct
import zlib
from datetime import date
from pathlib import Path

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from src.doc_styler import apply_format_spec_bytes
from src.formatting import elements
from src.formatting.creating import RULE_STARTS
from src.formatting.definitions import load_workflow, seed_bundle, validate
from src.formatting.editing import trial_bundle
from src.formatting.rule_types import RULE_TYPES
from src.formatting.runner import build_context, run_workflow
from src.formatting.snapshot import build_snapshot
from src.formatting.templates import derive, load_templates
from src.repositories import TemplateRepository
from src.subprocess_helpers import run_format
from tests.test_formatting_rules import _rule, _workflow

ROOT = Path(__file__).resolve().parent.parent
SEED = json.loads((ROOT / "data" / "format_seeds" / "csas.json").read_text(encoding="utf-8"))
LAYOUT = SEED["publication_types"][0]["body"]
LISTS = {item["slug"]: item["body"] for item in SEED["reference_lists"]}
WORKFLOWS = {item["slug"]: item["body"] for item in SEED["workflows"]}
TEMPLATE_DIR = ROOT / "data" / "Templates2026"
SAMPLE_DIR = ROOT / "data" / "documents" / "fsar_docs"
TEMPLATE_FILES = {
    ("sar", "en"): "SAR-AS2026-eng.docx", ("sar", "fr"): "SAR-AS2026-fra.docx",
    ("srr", "en"): "SRR-RS2026-eng.docx", ("srr", "fr"): "SRR-RS2026-fra.docx",
    ("res", "en"): "RES2026-eng.docx", ("res", "fr"): "RES2026-fra.docx",
}
# The templates and the sample reports are not in the repository.
needs_templates = pytest.mark.skipif(not TEMPLATE_DIR.exists(), reason="data/Templates2026 is not present")
needs_samples = pytest.mark.skipif(not (SAMPLE_DIR / "1407_en.docx").exists(), reason="the sample reports are not present")

PLAIN = {"regions": [{"key": "whole_document", "label": {"en": "Whole document", "fr": "Document entier"}, "method": "whole_document"}], "facts": []}


def _png(shade=0):
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))
    pixels = zlib.compress(b"\x00" + bytes([shade, shade, shade]))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def _save(document):
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _run(docx_bytes, rule, layout=PLAIN, **options):
    checked, outcomes, _ = run_workflow(_workflow([rule]), layout, docx_bytes, **options)
    return checked, outcomes[0]


def _messages(outcome):
    return [finding.message for finding in outcome.findings]


def _table(document, rows):
    table = document.add_table(rows=len(rows), cols=len(rows[0]))
    for row, texts in zip(table.rows, rows):
        for cell, text in zip(row.cells, texts):
            cell.text = text
    return table


def _figure(document, width=2):
    paragraph = document.add_paragraph()
    paragraph.add_run().add_picture(io.BytesIO(_png()), width=Inches(width), height=Inches(width))
    return paragraph


class TestHeadingStructure:
    def _document(self):
        document = Document()
        document.add_heading("INTRODUCTION", level=1)
        document.add_heading("Methods:", level=3)
        document.add_heading("", level=2)
        document.add_heading("THIS REPORT IS AVAILABLE FROM THE:", level=2)
        return _save(document)

    def test_reports_skipped_levels_empty_headings_and_punctuation(self):
        _, outcome = _run(self._document(), _rule("a", "heading_structure", {"no_closing_punctuation": True}))
        assert outcome.status == "problem"
        assert _messages(outcome) == [
            "formatting.heading_empty", "formatting.heading_skips_level",
            "formatting.heading_punctuation", "formatting.heading_punctuation",
        ]

    def test_except_leaves_headings_out(self):
        settings = {"no_closing_punctuation": True, "no_skipped_levels": False, "no_empty": False, "except": "AVAILABLE FROM"}
        _, outcome = _run(self._document(), _rule("a", "heading_structure", settings))
        assert [finding.excerpt for finding in outcome.findings] == ["Methods:"]

    def test_uppercase_levels(self):
        settings = {"no_skipped_levels": False, "no_empty": False, "uppercase_levels": "1, 2"}
        document = Document()
        document.add_heading("INTRODUCTION", level=1)
        document.add_heading("Study area", level=2)
        document.add_heading("Sampling", level=3)
        _, outcome = _run(_save(document), _rule("a", "heading_structure", settings))
        assert [finding.excerpt for finding in outcome.findings] == ["Study area"]


class TestListStructure:
    def test_well_formed_lists_pass(self):
        document = Document()
        document.add_paragraph("One", style="List Bullet")
        document.add_paragraph("Nested", style="List Bullet 2")
        document.add_paragraph("Text between two lists.")
        document.add_paragraph("First", style="List Number")
        _, outcome = _run(_save(document), _rule("a", "list_structure"))
        assert outcome.status == "pass"

    def test_skipped_level_and_mixed_list(self):
        document = Document()
        deep = document.add_paragraph("Starts too deep", style="List Bullet")
        # The level of a list item is its w:ilvl; the "List Bullet 2" style
        # indents without changing the level.
        number_properties = OxmlElement("w:numPr")
        level = OxmlElement("w:ilvl")
        level.set(qn("w:val"), "2")
        number_properties.append(level)
        deep._p.get_or_add_pPr().append(number_properties)
        document.add_paragraph("Text between two lists.")
        document.add_paragraph("A bullet", style="List Bullet")
        document.add_paragraph("A number", style="List Number")
        _, outcome = _run(_save(document), _rule("a", "list_structure"))
        assert _messages(outcome) == ["formatting.list_skips_level", "formatting.list_mixed"]

    def test_numbered_headings_are_not_list_items(self):
        document = Document()
        heading = document.add_heading("NUMBERED HEADING", level=2)
        snapshot = build_snapshot(_save(document))
        assert elements.list_item(snapshot.document, snapshot.blocks[0]) is None
        assert heading.style.name == "Heading 2"


class TestTables:
    def _document(self):
        document = Document()
        document.add_paragraph("Table 1. Catch by year.")
        _table(document, [["Year", "Catch"], ["2020", ""], ["2021", "14"]])
        document.add_paragraph("Text.")
        _table(document, [["Name", "Role"], ["A", "B"]])
        document.add_paragraph("Table 2. Participants.")
        document.add_paragraph("Text.")
        _table(document, [["Layout", "table"], ["no", "caption"]])
        return _save(document)

    def _check(self, check):
        _, outcome = _run(self._document(), _rule("a", "element_property", {"check": check}))
        return outcome

    def test_blank_cells(self):
        outcome = self._check("table.no_blank_cells")
        assert [finding.excerpt for finding in outcome.findings] == ["2020 | (blank)"]

    def test_captions(self):
        assert [finding.excerpt for finding in self._check("table.has_caption").findings] == ["Layout"]
        # The table with no caption at all is not also reported as a caption below.
        assert [finding.excerpt for finding in self._check("table.caption_above").findings] == ["Table 2. Participants."]

    def test_header_rows_are_checked_then_set(self):
        assert len(self._check("table.header_row_repeats").findings) == 3
        checked, outcome = _run(self._document(), _rule("a", "set_property", {"change": "table.header_row_repeats"}, mode="fix"))
        assert outcome.status == "fixed"
        assert outcome.findings[0].params == {"count": 3}
        _, outcome = _run(checked, _rule("a", "element_property", {"check": "table.header_row_repeats"}))
        assert outcome.status == "pass"
        _, outcome = _run(checked, _rule("a", "set_property", {"change": "table.header_row_repeats"}, mode="fix"))
        assert outcome.status == "pass"

    def test_wrapping_is_checked_then_set(self):
        document = Document(io.BytesIO(self._document()))
        document.tables[0]._tbl.tblPr.append(OxmlElement("w:tblpPr"))
        wrapped = _save(document)
        _, outcome = _run(wrapped, _rule("a", "element_property", {"check": "table.wrapping_none"}))
        assert _messages(outcome) == ["formatting.el_table_wrapping"]
        checked, outcome = _run(wrapped, _rule("a", "set_property", {"change": "table.wrapping_none"}, mode="fix"))
        assert outcome.status == "fixed"
        _, outcome = _run(checked, _rule("a", "element_property", {"check": "table.wrapping_none"}))
        assert outcome.status == "pass"

    def test_footnote_row(self):
        document = Document()
        table = _table(document, [["Year", "Catch"], ["2020", "12"], ["a Preliminary.", ""]])
        table.rows[2].cells[0].merge(table.rows[2].cells[1])
        _, outcome = _run(_save(document), _rule("a", "element_property", {"check": "table.no_footnote_row"}))
        assert _messages(outcome) == ["formatting.el_table_footnote_row"]

    def test_unknown_check_is_skipped(self):
        _, outcome = _run(self._document(), _rule("a", "element_property", {"check": "table.is_pretty"}))
        assert outcome.status == "skipped"


class TestFigures:
    def _document(self):
        document = Document()
        _figure(document)
        document.add_paragraph("Figure 1. Map of the study area.")
        _figure(document)
        document.add_paragraph("No caption here.")
        _figure(document, width=0.5)
        return _save(document)

    def test_small_pictures_are_not_figures(self):
        assert len(elements.figures(build_snapshot(self._document()))) == 2

    def test_caption_below(self):
        _, outcome = _run(self._document(), _rule("a", "element_property", {"check": "figure.caption_below"}))
        assert [finding.excerpt for finding in outcome.findings] == ["No caption here."]

    def test_alt_text_is_set_to_the_figure_number(self):
        check = _rule("a", "element_property", {"check": "figure.alt_text_is_number"})
        document = Document(io.BytesIO(self._document()))
        for properties in document.element.body.iter(qn("wp:docPr")):
            properties.set("descr", "A map")
        described = _save(document)
        _, outcome = _run(described, check)
        assert [finding.excerpt for finding in outcome.findings] == ["Figure 1. → A map"]
        checked, outcome = _run(described, _rule("a", "set_property", {"change": "figure.alt_text_from_caption"}, mode="fix"))
        assert outcome.findings[0].params == {"count": 1}
        _, outcome = _run(checked, check)
        assert outcome.status == "pass"

    def test_figures_are_kept_with_their_captions(self):
        checked, outcome = _run(self._document(), _rule("a", "set_property", {"change": "figure.keep_with_caption"}, mode="fix"))
        assert outcome.findings[0].params == {"count": 1}
        first = Document(io.BytesIO(checked)).paragraphs[0]
        assert first.paragraph_format.keep_with_next is True

    def test_inline_and_single_image(self):
        for check in ("figure.inline", "figure.single_image", "figure.no_text_boxes"):
            _, outcome = _run(self._document(), _rule("a", "element_property", {"check": check}))
            assert outcome.status == "pass", check
        document = Document()
        paragraph = _figure(document)
        paragraph.add_run().add_picture(io.BytesIO(_png()), width=Inches(2))
        _, outcome = _run(_save(document), _rule("a", "element_property", {"check": "figure.single_image"}))
        assert _messages(outcome) == ["formatting.el_figure_several_images"]


def _with_link(text, target):
    document = Document()
    paragraph = document.add_paragraph("See ")
    relationship = document.part.relate_to(target, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True)
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), relationship)
    run = OxmlElement("w:r")
    run_text = OxmlElement("w:t")
    run_text.text = text
    run.append(run_text)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)
    return _save(document)


class TestLinks:
    def test_an_address_as_link_text(self):
        rule = _rule("a", "element_property", {"check": "link.meaningful_text"})
        _, outcome = _run(_with_link("https://www.dfo-mpo.gc.ca/csas-sccs/", "https://www.dfo-mpo.gc.ca/csas-sccs/"), rule)
        assert _messages(outcome) == ["formatting.el_link_url_text"]
        _, outcome = _run(_with_link("the CSAS website", "https://www.dfo-mpo.gc.ca/csas-sccs/"), rule)
        assert outcome.status == "pass"

    def test_link_language(self):
        rule = _rule("a", "element_property", {"check": "link.language_matches"})
        layout = dict(PLAIN, facts=[{"key": "language", "method": "user_input", "input": "language"}])
        french_page = _with_link("the schedule", "https://www.dfo-mpo.gc.ca/csas-sccs/index-fra.htm")
        _, outcome = _run(french_page, rule, layout, inputs={"language": "en"})
        assert _messages(outcome) == ["formatting.el_link_language"]
        _, outcome = _run(french_page, rule, layout, inputs={"language": "fr"})
        assert outcome.status == "pass"
        _, outcome = _run(_with_link("a journal", "https://example.org/fra/page"), rule, layout, inputs={"language": "en"})
        assert outcome.status == "pass"


class TestDocumentProperty:
    def _check(self, docx_bytes, check):
        _, outcome = _run(docx_bytes, _rule("a", "document_property", {"check": check}))
        return outcome.status

    def test_tracked_changes_and_comments(self):
        document = Document()
        paragraph = document.add_paragraph("Text")
        assert self._check(_save(document), "no_tracked_changes") == "pass"
        assert self._check(_save(document), "no_comments") == "pass"
        paragraph._p.append(OxmlElement("w:ins"))
        paragraph._p.append(OxmlElement("w:commentRangeStart"))
        assert self._check(_save(document), "no_tracked_changes") == "problem"
        assert self._check(_save(document), "no_comments") == "problem"

    def test_properties(self):
        document = Document()
        document.core_properties.title = "SAR TEMPLATE"
        document.core_properties.author = ""
        assert self._check(_save(document), "title_set") == "problem"
        assert self._check(_save(document), "author_set") == "problem"
        document.core_properties.title = "Stock assessment of cod"
        document.core_properties.author = "DFO"
        assert self._check(_save(document), "title_set") == "pass"
        assert self._check(_save(document), "author_set") == "pass"

    def test_no_watermark(self):
        assert self._check(_save(Document()), "no_watermark") == "pass"

    @needs_samples
    def test_a_draft_watermark_is_found(self):
        assert self._check((SAMPLE_DIR / "1379_fr.docx").read_bytes(), "no_watermark") == "problem"


class TestCrossDocument:
    LAYOUT = dict(PLAIN, facts=[{"key": "number", "method": "pattern", "pattern": "(\\d{4}/\\d{3})"}])

    def _document(self, number, tables=1):
        document = Document()
        document.add_paragraph(f"Science Advisory Report {number}")
        for _ in range(tables):
            _table(document, [["a", "b"]])
        return _save(document)

    def test_skipped_without_the_second_document(self):
        _, outcome = _run(self._document("2026/001"), _rule("a", "cross_document", {"value": "number"}), self.LAYOUT)
        assert outcome.status == "skipped"
        assert _messages(outcome) == ["formatting.needs_second_document"]

    def test_values_compared(self):
        same = _rule("a", "cross_document", {"value": "number"})
        different = _rule("a", "cross_document", {"value": "number", "expect": "different"})
        first = self._document("2026/001")
        assert _run(first, same, self.LAYOUT, second_bytes=self._document("2026/001"))[1].status == "pass"
        assert _run(first, different, self.LAYOUT, second_bytes=self._document("2026/001"))[1].status == "problem"
        _, outcome = _run(first, same, self.LAYOUT, second_bytes=self._document("2026/002"))
        assert _messages(outcome) == ["formatting.cross_differs"]
        assert outcome.findings[0].params["other"] == "2026/002"

    def test_counts_compared(self):
        rule = _rule("a", "cross_document", {"count": "tables"})
        first = self._document("2026/001", tables=2)
        assert _run(first, rule, self.LAYOUT, second_bytes=self._document("2026/001", tables=2))[1].status == "pass"
        assert _run(first, rule, self.LAYOUT, second_bytes=self._document("2026/001", tables=1))[1].status == "problem"

    def test_a_value_missing_from_the_other_document(self):
        _, outcome = _run(self._document("2026/001"), _rule("a", "cross_document", {"value": "number"}), self.LAYOUT,
                          second_bytes=_save(Document()))
        assert outcome.status == "check_this"

    def test_the_second_document_reaches_a_subprocess_run(self, tmp_path):
        db_path = str(tmp_path / "csas.db")
        seed_bundle(db_path, SEED)
        bundle = trial_bundle(db_path, "csas_final", _workflow([_rule("a", "cross_document", {"count": "tables"})]))
        first = self._document("2026/001")
        _, alone = run_format(first, "en.docx", "csas_final", db_path, bundle=bundle)
        _, together = run_format(first, "en.docx", "csas_final", db_path, bundle=bundle, second=self._document("2026/001", tables=2))
        assert alone["records"][0]["status"] == "skipped"
        assert together["records"][0]["status"] == "problem"


class TestHeaderAndFooterRegions:
    def _document(self):
        document = Document()
        section = document.sections[0]
        section.different_first_page_header_footer = True
        section.first_page_header.paragraphs[0].text = "Canadian Science Advisory Secretariat"
        section.first_page_header.add_paragraph("Pacific Region\tScience Response 2026/nnn")
        section.first_page_footer.paragraphs[0].text = "Release date (Month Year)"
        section.header.paragraphs[0].text = "Pacific Region"
        document.add_paragraph("Body")
        return _save(document)

    def test_cover_and_running_stories(self):
        context = build_context(self._document(), LAYOUT, LISTS)
        assert [block.text for block in context.regions["cover_header"].blocks] == [
            "Canadian Science Advisory Secretariat", "Pacific Region\tScience Response 2026/nnn",
        ]
        assert [block.text for block in context.regions["running_header"].blocks] == ["Pacific Region"]
        assert context.facts["document_type"].value == "srr"
        assert context.facts["language"].value == "en"
        assert context.facts["report_number"].value == "2026/nnn"
        assert context.facts["lead_region_cover"].value == "Pacific Region"
        assert context.facts["release_date"].value == "Release date (Month Year)"

    def test_a_document_without_headers_finds_nothing(self):
        context = build_context(_save(Document()), LAYOUT, LISTS)
        assert not context.regions["cover_header"].found
        assert not context.facts["document_type"].found

    def test_text_is_replaced_in_a_header(self):
        rule = _rule("a", "replace_text", {"region": "cover_header", "pattern": "\\d{4}/nnn", "replace": "{report_number_input}", "in": "blocks"},
                     mode="fix", skip_without="report_number_input")
        checked, outcome = _run(self._document(), rule, LAYOUT, lists=LISTS, inputs={"report_number": "2026/012"})
        assert outcome.status == "fixed"
        assert build_context(checked, LAYOUT, LISTS).facts["report_number"].value == "2026/012"
        # With no number given the rule is left out of the report.
        _, outcomes, _ = run_workflow(_workflow([rule]), LAYOUT, self._document(), lists=LISTS)
        assert outcomes == []

    def test_the_series_name_inside_the_secretariat_name_is_not_the_series(self):
        document = Document()
        section = document.sections[0]
        section.different_first_page_header_footer = True
        section.first_page_header.paragraphs[0].text = "Secrétariat canadien des avis scientifiques"
        section.first_page_header.add_paragraph("Région du Québec\tRéponse des Sciences 2026/nnn")
        context = build_context(_save(document), LAYOUT, LISTS)
        assert context.facts["document_type"].value == "srr"
        assert context.facts["language"].value == "fr"


class TestSeed:
    def test_everything_validates_and_seeds(self, tmp_path):
        db_path = str(tmp_path / "csas.db")
        assert validate("publication_type", LAYOUT) == []
        added = seed_bundle(db_path, SEED)
        assert {slug for kind, slug, _ in added if kind == "workflow"} == set(WORKFLOWS)
        for slug in WORKFLOWS:
            definition, layout, lists = load_workflow(db_path, slug)
            assert validate("workflow", definition, known_rule_types=set(RULE_TYPES), known_lists=set(lists)) == []
        assert seed_bundle(db_path, SEED) == []

    def test_pre_translation_includes_the_regional_checklist(self, tmp_path):
        db_path = str(tmp_path / "csas.db")
        seed_bundle(db_path, SEED)
        definition, _, _ = load_workflow(db_path, "csas_pre_translation")
        keys = [rule["key"] for stage in definition["stages"] for rule in stage["rules"]]
        assert any(key.endswith("rc_heading_levels") for key in keys)
        additional = next(stage for stage in definition["stages"] if stage["key"] == "additional")
        assert additional["on_by_default"] is True

    def test_every_title_is_bilingual_and_keys_are_unique(self):
        for slug, body in WORKFLOWS.items():
            rules = [rule for stage in body["stages"] for rule in stage["rules"]]
            assert len({rule["key"] for rule in rules}) == len(rules), slug
            for item in rules + body["stages"]:
                text = item.get("title") or item.get("name")
                assert text["en"].strip() and text["fr"].strip(), item["key"]

    def test_final_asks_for_the_other_language_and_the_numbers(self):
        final = WORKFLOWS["csas_final"]
        assert final["second_document"] == "optional"
        assert [item["key"] for item in final["inputs"]] == [
            "document_id", "report_number", "release_date", "isbn", "catalogue_number",
        ]

    def test_no_sign_in_details(self):
        text = (ROOT / "data" / "format_seeds" / "csas.json").read_text(encoding="utf-8").casefold()
        for word in ("password", "mot de passe", "username", "fabrica"):
            assert word not in text

    def test_new_rule_types_are_offered_and_worded(self):
        from src.i18n import TRANSLATIONS
        offered = {rule_type for rule_types in RULE_STARTS.values() for rule_type in rule_types}
        for key in ("heading_structure", "list_structure", "element_property", "set_property",
                    "image_matches", "document_property", "cross_document", "matches_template"):
            assert key in offered
            assert f"fmt.rule.{key}" in TRANSLATIONS["fr"]


FISHERIES_TEMPLATE_FILES = {
    ("fsar", "en"): "FSAR-PAS2026-eng.docx", ("fsar", "fr"): "FSAR-PAS2026-fra.docx",
    ("fsrr", "en"): "FSRR-PRS2026-eng.docx", ("fsrr", "fr"): "FSRR-PRS2026-fra.docx",
}


def _templates():
    files = TEMPLATE_FILES | FISHERIES_TEMPLATE_FILES
    return {
        key: {language: derive((TEMPLATE_DIR / files[(key, language)]).read_bytes(), LAYOUT) for language in ("en", "fr")}
        for key in ("sar", "srr", "res", "fsar", "fsrr")
    }


def _statuses(slug, docx_bytes, tmp_path, **options):
    db_path = str(tmp_path / "csas.db")
    seed_bundle(db_path, SEED)
    definition, layout, lists = load_workflow(db_path, slug)
    checked, outcomes, context = run_workflow(definition, layout, docx_bytes, lists=lists, **options)
    return checked, {outcome.rule["key"].split(".")[-1]: outcome.status for outcome in outcomes}, context


@needs_templates
class TestOnTheTemplates:
    @pytest.mark.parametrize("key,language", sorted(TEMPLATE_FILES))
    def test_each_template_is_recognised(self, key, language):
        context = build_context((TEMPLATE_DIR / TEMPLATE_FILES[(key, language)]).read_bytes(), LAYOUT, LISTS)
        assert context.facts["document_type"].value == key
        assert context.facts["language"].value == language
        assert context.facts["report_number"].value == "2026/nnn"
        row = next(row for row in LISTS["csas_document_types"]["rows"] if row["key"] == key and row["language"] == language)
        assert context.facts["issn"].value == row["issn"]
        assert context.facts["catalogue_number"].value.startswith(row["catalogue_prefix"])
        for region in ("cover_header", "cover_footer", "colophon", "references"):
            assert context.regions[region].found, region

    @pytest.mark.parametrize("file_name,template", [
        ("FSAR-PAS2026-eng.docx", "fsar"), ("FSAR-PAS2026-fra.docx", "fsar"),
        ("FSRR-PRS2026-eng.docx", "fsrr"), ("FSRR-PRS2026-fra.docx", "fsrr"),
        ("SAR-AS2026-eng.docx", "sar"), ("SRR-RS2026-fra.docx", "srr"), ("RES2026-eng.docx", "res"),
    ])
    def test_each_template_picks_its_own(self, file_name, template):
        context = build_context((TEMPLATE_DIR / file_name).read_bytes(), LAYOUT, LISTS)
        assert context.facts["template"].value == template

    def test_the_fisheries_templates_are_offered_for_upload(self):
        from src.formatting.templates import template_labels
        keys = template_labels(LAYOUT, LISTS, "en")
        assert keys["fsar"] == "Fisheries Science Advisory Report (FSAR)"
        assert keys["sar"] == "Science Advisory Report"
        assert list(keys)[:3] == ["sar", "srr", "res"]

    @pytest.mark.parametrize("language,old,new,keywords", [
        ("en", "Research Document ", "Proceedings Series ", "Fisheries and Oceans Canada; Canadian Science Advisory Secretariat; Proceedings"),
        ("fr", "Document de recherche ", "Série des comptes rendus ", "Pêches et Océans Canada; Secrétariat canadien des avis scientifiques; Compte rendu"),
    ])
    def test_proceedings_are_recognised(self, tmp_path, language, old, new, keywords):
        document = Document(io.BytesIO((TEMPLATE_DIR / TEMPLATE_FILES[("res", language)]).read_bytes()))
        for header in (document.sections[0].first_page_header, document.sections[0].header):
            for node in header._element.iter(qn("w:t")):
                if node.text == old:
                    node.text = new
        buffer = io.BytesIO()
        document.save(buffer)
        _, statuses, context = _statuses("csas_final", buffer.getvalue(), tmp_path)
        assert context.facts["document_type"].value == "pro"
        assert statuses["md_issn"] == "problem"
        checked, _, _ = _statuses("csas_final", buffer.getvalue(), tmp_path, stage_keys=["accessibility_word"])
        assert Document(io.BytesIO(checked)).core_properties.keywords == keywords
        _, pre_translation, _ = _statuses("csas_pre_translation", buffer.getvalue(), tmp_path)
        assert "pt_roman" in pre_translation
        assert "pt_roman_abstract" not in pre_translation

    def test_a_template_matches_its_own_pictures_and_not_the_other_language(self, tmp_path):
        templates = _templates()
        english = (TEMPLATE_DIR / TEMPLATE_FILES[("sar", "en")]).read_bytes()
        _, statuses, _ = _statuses("csas_pre_translation", english, tmp_path, templates=templates)
        assert statuses["pt_cover_header_images"] == "pass"
        assert statuses["pt_cover_footer_images"] == "pass"
        assert statuses["pt_series_line"] == "pass"
        assert statuses["pt_cover_number"] == "pass"
        swapped = {"sar": {"en": templates["sar"]["fr"]}}
        _, statuses, _ = _statuses("csas_pre_translation", english, tmp_path, templates=swapped)
        assert statuses["pt_cover_header_images"] == "problem"

    @pytest.mark.parametrize("language", ["en", "fr"])
    def test_the_res_foreword_and_published_by_match_the_template(self, tmp_path, language):
        templates = _templates()
        document = (TEMPLATE_DIR / TEMPLATE_FILES[("res", language)]).read_bytes()
        _, statuses, _ = _statuses("csas_pre_translation", document, tmp_path, templates=templates)
        assert statuses["pt_foreword"] == "pass"
        assert statuses["pt_published_by"] == "pass"
        assert statuses["pt_roman"] == "pass"
        assert statuses["pt_roman_abstract"] == "pass"
        _, statuses, _ = _statuses("csas_pre_translation", document, tmp_path)
        assert statuses["pt_foreword"] == "check_this"

    @pytest.mark.parametrize("key,language", sorted(TEMPLATE_FILES))
    def test_each_template_matches_itself(self, tmp_path, key, language):
        document = (TEMPLATE_DIR / TEMPLATE_FILES[(key, language)]).read_bytes()
        _, statuses, _ = _statuses(
            "csas_regional_copyedit", document, tmp_path, templates=_templates(), stage_keys=["template_format"],
        )
        assert statuses["rc_template_pages"] == "pass"
        assert statuses["rc_template_style_look"] == "pass"

    def _template_outcomes(self, tmp_path, docx_bytes, slug="csas_regional_copyedit", templates=None):
        db_path = str(tmp_path / "csas.db")
        seed_bundle(db_path, SEED)
        definition, layout, lists = load_workflow(db_path, slug)
        _, outcomes, _ = run_workflow(
            definition, layout, docx_bytes, lists=lists, stage_keys=["template_format"],
            templates=_templates() if templates is None else templates, inputs={"document_type": "sar", "language": "en"},
        )
        return {outcome.rule["settings"]["check"]: outcome for outcome in outcomes}

    def _details(self, outcome):
        return [finding.params["details"]["en"] for finding in outcome.findings]

    def _edited(self, edit):
        document = Document(io.BytesIO((TEMPLATE_DIR / TEMPLATE_FILES[("sar", "en")]).read_bytes()))
        edit(document)
        return _save(document)

    def test_a_document_that_ignores_the_template(self, tmp_path):
        def edit(document):
            style = document.styles["Body Text"]
            style.font.name = "Comic Sans MS"
            style.font.size = Pt(9)
            document.sections[0].left_margin = Pt(20)
            document.sections[0].page_width = Pt(500)
            document.add_paragraph("Plain text")
            document.add_paragraph("Text in a style of its own", style=document.styles.add_style("My style", 1))

        outcomes = self._template_outcomes(tmp_path, self._edited(edit))
        assert [finding.message for finding in outcomes["template_pages"].findings] == [
            "formatting.template_page_size", "formatting.template_margins",
        ]
        assert outcomes["template_pages"].findings[0].params["found"] == "6.94 × 11"
        look = outcomes["template_style_look"]
        assert look.status == "check_this"
        assert "font Comic Sans MS (template: Arial), size 9 pt (template: 11 pt)" in self._details(look)
        assert look.findings[0].params["details"]["fr"].startswith("police Comic Sans MS (modèle : Arial)")
        used = {finding.params["style"] for finding in outcomes["template_style_use"].findings}
        assert used == {"Normal", "My style"}

    def test_formatting_set_by_hand(self, tmp_path):
        def edit(document):
            for text in ("First by hand", "Second by hand"):
                paragraph = document.add_paragraph(text, style="Body Text")
                paragraph.runs[0].font.name = "Courier New"
                paragraph.alignment = 1
            # The same as the template, black, a near-black, a link, and a symbol are all fine.
            paragraph = document.add_paragraph("", style="Body Text")
            paragraph.add_run("same").font.name = "ArialMT"
            paragraph.add_run("near black").font.color.rgb = RGBColor(0x21, 0x25, 0x29)
            link = paragraph.add_run("link")
            link.font.color.rgb = RGBColor(0, 0, 0xFF)
            link.font.underline = True
            paragraph.add_run("a").font.name = "Symbol"

        outcomes = self._template_outcomes(tmp_path, self._edited(edit))
        fonts = [
            (finding.params["count"], finding.params["details"]["en"], finding.excerpt)
            for finding in outcomes["template_text_by_hand"].findings if finding.params["details"]["en"].startswith("font")
        ]
        assert fonts == [(2, "font Courier New (template: Arial)", "First by hand")]
        assert not [text for text in self._details(outcomes["template_text_by_hand"]) if "0000FF" in text or "212529" in text]
        assert (2, "alignment centred (template: left)") in [
            (finding.params["count"], finding.params["details"]["en"])
            for finding in outcomes["template_paragraphs_by_hand"].findings
        ]

    def test_a_landscape_page_is_the_same_paper(self, tmp_path):
        def edit(document):
            section = document.add_section()
            section.page_width, section.page_height = section.page_height, section.page_width

        assert self._template_outcomes(tmp_path, self._edited(edit))["template_pages"].status == "pass"

    def test_applying_the_template_makes_the_styles_match(self, tmp_path):
        def edit(document):
            document.styles["Body Text"].font.name = "Comic Sans MS"
            document.styles["Heading 2"].font.size = Pt(20)
            document.sections[0].left_margin = Pt(20)

        edited = self._edited(edit)
        assert self._template_outcomes(tmp_path, edited)["template_style_look"].status == "check_this"
        applied, _ = apply_format_spec_bytes(edited, "advisory_response_report")
        outcomes = self._template_outcomes(tmp_path, applied)
        assert outcomes["template_style_look"].status == "pass", outcomes["template_style_look"].findings
        assert outcomes["template_pages"].status == "pass"

    def test_every_csas_checklist_has_the_section(self, tmp_path):
        document = self._edited(lambda document: None)
        assert len(self._template_outcomes(tmp_path, document, "csas_final")) == 5
        _, statuses, _ = _statuses("csas_pre_translation", document, tmp_path, templates=_templates())
        assert statuses["rc_template_pages"] == "pass"

    def test_no_template_in_use_is_said(self, tmp_path):
        outcomes = self._template_outcomes(tmp_path, self._edited(lambda document: None), templates={})
        assert {outcome.status for outcome in outcomes.values()} == {"skipped"}
        assert outcomes["template_pages"].findings[0].message == "formatting.no_template_formatting"

    def test_a_template_read_before_its_formatting_was_kept_is_read_again(self, tmp_path):
        db_path = str(tmp_path / "csas.db")
        seed_bundle(db_path, SEED)
        repository = TemplateRepository(db_path)
        docx_bytes = (TEMPLATE_DIR / TEMPLATE_FILES[("sar", "en")]).read_bytes()
        repository.set_active(repository.add("csas", "sar", "en", "sar.docx", docx_bytes, {"layout_version": 1}, "test"), True)
        assert load_templates(db_path, "csas")["sar"]["en"]["formatting"]["styles"]["bodytext"]["values"]["font"] == "Arial"

    def test_without_a_template_the_pictures_need_a_look(self, tmp_path):
        english = (TEMPLATE_DIR / TEMPLATE_FILES[("sar", "en")]).read_bytes()
        _, statuses, _ = _statuses("csas_pre_translation", english, tmp_path)
        assert statuses["pt_cover_header_images"] == "check_this"

    def test_metadata_is_inserted(self, tmp_path):
        english = (TEMPLATE_DIR / TEMPLATE_FILES[("sar", "en")]).read_bytes()
        inputs = {
            "report_number": "2026/012", "release_date": "June 2026",
            "isbn": "978-0-660-77394-0", "catalogue_number": "Fs70-6/2026-012E-PDF",
        }
        checked, statuses, context = _statuses("csas_final", english, tmp_path, inputs=inputs, stage_keys=["metadata"])
        for key in ("md_cover_number", "md_release_date", "md_isbn", "md_catalogue", "md_citation_number"):
            assert statuses[key] == "fixed", key
        assert context.facts["report_number"].value == "2026/012"
        assert context.facts["release_date"].value == "June 2026"
        assert context.facts["isbn"].value == "978-0-660-77394-0"
        assert context.facts["catalogue_number"].value == "Fs70-6/2026-012E-PDF"
        assert context.facts["citation_number"].value == "2026/012"
        assert statuses["md_isbn_valid"] == "pass"
        assert statuses["md_issn"] == "pass"
        assert statuses["md_copyright"] == "pass"
        assert statuses["md_licence"] == "pass"
        assert statuses["md_copyright_year"] == ("pass" if date.today().year == 2026 else "problem")
        assert not re.search(r"\d{4}/nnn", "\n".join(block.text for block in context.regions["colophon"].blocks))

    def test_without_the_numbers_nothing_is_inserted(self, tmp_path):
        english = (TEMPLATE_DIR / TEMPLATE_FILES[("res", "en")]).read_bytes()
        _, statuses, context = _statuses("csas_final", english, tmp_path, stage_keys=["metadata"])
        assert "md_cover_number" not in statuses
        assert context.facts["report_number"].value == "2026/nnn"

    def test_the_two_language_templates_agree(self, tmp_path):
        english = (TEMPLATE_DIR / TEMPLATE_FILES[("sar", "en")]).read_bytes()
        french = (TEMPLATE_DIR / TEMPLATE_FILES[("sar", "fr")]).read_bytes()
        _, statuses, _ = _statuses("csas_final", english, tmp_path, second_bytes=french)
        assert statuses["md_number_same"] == "pass"
        assert statuses["ft_tables"] == "pass"
        _, statuses, _ = _statuses("csas_final", english, tmp_path)
        assert statuses["md_number_same"] == "skipped"

    def test_templates_are_loaded_for_the_rules(self, tmp_path):
        db_path = str(tmp_path / "csas.db")
        seed_bundle(db_path, SEED)
        docx_bytes = (TEMPLATE_DIR / TEMPLATE_FILES[("srr", "fr")]).read_bytes()
        repository = TemplateRepository(db_path)
        repository.set_active(repository.add("csas", "srr", "fr", "SRR-RS2026-fra.docx", docx_bytes, derive(docx_bytes, LAYOUT), "test"), True)
        templates = load_templates(db_path, "csas")
        assert list(templates) == ["srr"]
        assert templates["srr"]["fr"]["region_images"]["cover_header"]
        _, results = run_format(docx_bytes, "srr.docx", "csas_pre_translation", db_path, stage_keys=["cover"])
        statuses = {record["rule"].split(".")[-1]: record["status"] for record in results["records"]}
        assert statuses["pt_cover_header_images"] == "pass"

    def test_a_template_read_under_an_earlier_layout_is_read_again(self, tmp_path):
        db_path = str(tmp_path / "csas.db")
        seed_bundle(db_path, SEED)
        docx_bytes = (TEMPLATE_DIR / TEMPLATE_FILES[("res", "en")]).read_bytes()
        earlier = dict(LAYOUT, regions=[region for region in LAYOUT["regions"] if region["key"] != "foreword"])
        repository = TemplateRepository(db_path)
        repository.set_active(repository.add("csas", "res", "en", "RES2026-eng.docx", docx_bytes, derive(docx_bytes, earlier), "test"), True)
        templates = load_templates(db_path, "csas")
        assert "foreword" in templates["res"]["en"]["regions"]
        assert repository.list("csas")[0].derived["layout_version"] == 1
        assert load_templates(db_path, "csas") == templates


@needs_samples
@needs_templates
class TestOnPublishedReports:
    def test_an_english_advisory_report(self, tmp_path):
        docx_bytes = (SAMPLE_DIR / "1407_en.docx").read_bytes()
        _, statuses, context = _statuses("csas_pre_translation", docx_bytes, tmp_path, templates=_templates())
        assert context.facts["document_type"].value == "sar"
        assert context.facts["report_number"].value == "2025/026"
        assert context.facts["lead_region_cover"].value == "Pacific Region"
        for key in ("pt_cover_header_images", "pt_cover_footer_images", "pt_series_line", "pt_report_number",
                    "pt_running_region", "pt_numbered", "pt_watermark", "rc_heading_levels", "rc_heading_punctuation"):
            assert statuses[key] == "pass", key
        assert statuses["rc_figure_single"] == "problem"

    def test_a_french_science_response(self, tmp_path):
        docx_bytes = (SAMPLE_DIR / "1379_fr.docx").read_bytes()
        _, statuses, context = _statuses("csas_final", docx_bytes, tmp_path, stage_keys=["metadata"])
        assert context.facts["document_type"].value == "srr"
        assert context.facts["language"].value == "fr"
        assert statuses["md_issn"] == "pass"
        assert statuses["md_isbn_valid"] == "pass"
        assert statuses["md_copyright"] == "pass"
        assert statuses["md_licence"] == "pass"
